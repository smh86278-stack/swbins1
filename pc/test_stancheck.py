"""작업대 정적 분석(stancheck) 시험 — 문서의 JSON 모양 · 가짜 phpstan/psalm 으로. python -m unittest test_stancheck"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stancheck as sc  # noqa: E402

FAKE = r'''
import json, os, sys
a = sys.argv[1:]
open("args.txt", "a").write(" ".join(a) + "\n")
root = os.getcwd()
gen = [x for x in a if x.startswith("--generate-baseline=") or x.startswith("--set-baseline=")]
if gen:
    open(gen[0].split("=", 1)[1], "w").write("# baseline\n")
    sys.exit(0)
paths = a[a.index("--") + 1:] if "--" in a else []
if "--output-format=json" in a:                    # psalm
    print(json.dumps([{"severity": "error", "line_from": 3, "column_from": 5, "message": "Undefined variable $x", "type": "UndefinedVariable",
                       "file_path": os.path.join(root, "src", "A.php"), "link": "https://psalm.dev/024"},
                      {"severity": "info", "line_from": 9, "column_from": 1, "message": "Mixed", "type": "MixedAssignment",
                       "file_path": os.path.join(root, "src", "B.php")}]))
    sys.exit(2)
files = {}
if not paths or "src/A.php" in paths or "src" in paths or "." in paths:
    files[os.path.join(root, "src", "A.php")] = {"errors": 1, "messages": [{"message": "Call to undefined method Foo::bar()." if not paths or "src/A.php" not in paths else "fixed one left",
                                                                             "line": 7, "ignorable": True, "identifier": "method.notFound", "tip": "see docs"}]}
if not paths or "src" in paths or "." in paths:
    files[os.path.join(root, "src", "B.php") + " (in context of class Bar)"] = {"errors": 1, "messages": [{"message": "Trait thing", "line": 2, "ignorable": True}]}
print("Note: Using configuration file x.")
print(json.dumps({"totals": {"errors": 1, "file_errors": len(files)}, "files": files, "errors": ["Ignored error pattern was not matched"]}))
sys.exit(1 if files else 0)
'''


def wait(s, root):
    for _ in range(200):
        v = s.view(root)
        if not v["running"]:
            return v
        time.sleep(0.05)
    raise AssertionError("안 끝남")


class StanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="st-"))
        os.makedirs(os.path.join(self.tmp, "src"))
        for n in ("A.php", "B.php"):
            with open(os.path.join(self.tmp, "src", n), "w") as f:
                f.write("<?php\n")
        self.fake = os.path.join(self.tmp, "fake.py")
        with open(self.fake, "w", encoding="utf-8") as f:
            f.write(FAKE)
        self.old = sc.find
        sc.find = lambda root, tool: ([sys.executable, self.fake], tool)

    def tearDown(self):
        sc.find = self.old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def args(self):
        with open(os.path.join(self.tmp, "args.txt")) as f:
            return f.read().splitlines()

    def test_parse(self):
        txt = 'Note\n{"totals":{},"files":{"%s":{"messages":[{"message":"m","line":4,"identifier":"x.y"}]}},"errors":[]}' % (
            os.path.join(self.tmp, "src", "A.php").replace("\\", "\\\\"))
        r = sc.parse_phpstan(txt, self.tmp)
        self.assertEqual(r["problems"], [{"file": "src/A.php", "line": 4, "col": 0, "msg": "m", "id": "x.y", "tip": "", "sev": "error"}])
        self.assertIsNone(sc.parse_phpstan("Fatal error: memory", self.tmp))
        self.assertIsNone(sc.parse_psalm("{}", self.tmp))
        self.assertEqual(sc.rel(self.tmp, os.path.join(self.tmp, "src", "B.php") + " (in context of class Bar)"), "src/B.php")
        self.assertEqual(sc.pick_tool(self.tmp), "phpstan")
        with open(os.path.join(self.tmp, "psalm.xml"), "w") as f:
            f.write("<psalm/>")
        self.assertEqual(sc.pick_tool(self.tmp), "psalm")             # 설정 파일이 있는 쪽
        with self.assertRaises(ValueError):
            sc.safe_paths(self.tmp, ["../x.php"])

    def test_php_env(self):
        """php.ini 없는 윈도 PHP 면 꺼진 확장을 켠 php.ini 를 임시로 — 있으면 손대지 않는다."""
        from unittest import mock
        home = os.path.join(self.tmp, "php")
        os.makedirs(os.path.join(home, "ext"))
        open(os.path.join(home, "ext", "php_mbstring.dll"), "w").close()

        def run(ini):
            sc._PHP.clear()
            out = json.dumps([ini, ["Core", "json"], home]).encode()
            with mock.patch.object(sc.os, "name", "nt"), mock.patch.dict(os.environ), \
                    mock.patch.object(sc.subprocess, "run", return_value=mock.Mock(stdout=out)):
                os.environ.pop("PHPRC", None)
                return sc.php_env("php-x")
        try:
            self.assertEqual(run("C:\\php\\php.ini"), {})
            d = run(False)["PHPRC"]
            with open(os.path.join(d, "php.ini"), encoding="utf-8") as f:
                t = f.read()
            self.assertIn("extension=mbstring", t)
            self.assertNotIn("openssl", t)                           # dll 이 없는 것은 적지 않는다
            shutil.rmtree(d, ignore_errors=True)
        finally:
            sc._PHP.clear()

    def test_temp_conf_skips_vendor(self):
        """설정 없는 옛 프로젝트 — vendor 까지 보면 문제가 수천 개(12-16 진짜 phpstan 2.4 로 실측)."""
        os.makedirs(os.path.join(self.tmp, "vendor"))
        with open(sc.temp_conf(self.tmp), encoding="utf-8") as f:
            t = f.read()
        self.assertIn("/vendor'", t)
        self.assertNotIn("node_modules", t)                          # 없는 폴더를 적으면 phpstan 이 멈춘다
        self.assertIn("inc", t)

    def test_korean_cp949(self):
        """phpstan·rector 는 UTF-8 이 아닌 바이트를 버리고 낸다 → 원본을 읽어 되살린다."""
        src = "<?php\r\n// 한글 주석\r\nclass 상품 {\r\n    private $안씀;\r\n}\r\n"
        with open(os.path.join(self.tmp, "k.php"), "wb") as f:
            f.write(src.encode("cp949"))
        with open(os.path.join(self.tmp, "u.php"), "w", encoding="utf-8") as f:
            f.write(src)
        bad = lambda s: s.encode("cp949").decode("utf-8", "ignore")  # noqa: E731
        k = sc.Korean(self.tmp)
        self.assertEqual(k.text("k.php", "Property %s::$%s is unused." % (bad("상품"), bad("안씀"))), "Property 상품::$안씀 is unused.")
        self.assertEqual(k.text("u.php", "Property 상품 is unused."), "Property 상품 is unused.")
        self.assertEqual(k.text("없음.php", "그대로"), "그대로")
        d = "--- Original\n+++ New\n@@ -1 +1 @@\n %s\n-%s\n+x" % (bad("// 한글 주석"), bad("    private $안씀;"))
        self.assertEqual(k.diff("k.php", d), "--- Original\n+++ New\n@@ -1 +1 @@\n // 한글 주석\n-    private $안씀;\n+x")
        self.assertEqual(sc.decode(b"\x1b[37;41mInvalid\x1b[39;49m"), "Invalid")

    def test_run_merge_baseline(self):
        s = sc.Stan()
        s.start(self.tmp, "phpstan", level=5)
        v = wait(s, self.tmp)
        self.assertEqual(v["err"], "")
        self.assertEqual([(p["file"], p["line"]) for p in v["problems"]], [("src/A.php", 7), ("src/B.php", 2)])
        self.assertEqual(v["general"], ["Ignored error pattern was not matched"])
        self.assertEqual(v["scope"], "all")
        a = self.args()[-1]
        self.assertIn("--error-format=json", a)
        self.assertIn("--level=5", a)                                  # 설정이 없으면 레벨 + src
        self.assertTrue(a.endswith("-- ."))                           # 폴더 전체 — 남의 코드는 임시 설정으로 뺀다
        conf = [x for x in a.split() if x.startswith("--configuration=")][0].split("=", 1)[1]
        self.assertFalse(os.path.realpath(conf).startswith(os.path.realpath(self.tmp)))      # 작업 폴더에 파일을 안 만든다
        s.start(self.tmp, "phpstan", paths=["src/A.php"])              # 저장한 파일 하나만 → 그 파일 결과만 갈아 끼움
        v = wait(s, self.tmp)
        self.assertEqual([p["msg"] for p in v["problems"]], ["fixed one left", "Trait thing"])
        self.assertEqual(v["scope"], "all")
        s.start(self.tmp, "phpstan", baseline=True)
        v = wait(s, self.tmp)
        self.assertTrue(v["baseline"])
        self.assertFalse(v["base_used"])                              # 설정 파일이 없으면 적용 안 됨
        with open(os.path.join(self.tmp, "phpstan.neon"), "w") as f:
            f.write("includes:\n  - phpstan-baseline.neon\n")
        self.assertTrue(s.view(self.tmp)["base_used"])
        os.remove(os.path.join(self.tmp, "phpstan.neon"))
        self.assertIn("phpstan-baseline.neon 를 만들었습니다", v["msg"])
        self.assertIn("--generate-baseline=phpstan-baseline.neon", self.args()[-1])
        s.start(self.tmp, "psalm")                                     # 도구를 바꾸면 결과를 새로
        v = wait(s, self.tmp)
        self.assertEqual([(p["file"], p["line"], p["col"], p["sev"]) for p in v["problems"]], [("src/A.php", 3, 5, "error"), ("src/B.php", 9, 1, "warning")])
        self.assertNotIn("--level", self.args()[-1])
        sc.find = lambda root, tool: (None, "phpstan 를 찾지 못했습니다")
        with self.assertRaises(ValueError):
            s.start(self.tmp, "phpstan")


if __name__ == "__main__":
    unittest.main()
