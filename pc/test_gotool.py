"""gotool — Go 정리·golangci-lint·go test 나무·시험 만들기 (진짜 go 는 안 부르고 읽기·고르기만)."""
import base64
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gotool  # noqa: E402
import ide  # noqa: E402

TEST = "package calc\n\nimport \"testing\"\n\nfunc TestAdd(t *testing.T) {}\nfunc Testify() {}\nfunc TestMain(m *testing.M) {}\nfunc ExampleAdd() {}\n"


def ev(action, test="", out="", pkg="ex.com/d/calc", **k):
    return json.dumps(dict({"Action": action, "Package": pkg}, **({"Test": test} if test else {}), **({"Output": out} if out else {}), **k)) + "\n"


class GoTool(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.r = t.name
        p = mock.patch.object(gotool, "exe", side_effect=lambda n: n)
        p.start()
        self.addCleanup(p.stop)

    def put(self, p, s=""):
        q = os.path.join(self.r, *p.split("/"))
        os.makedirs(os.path.dirname(q), exist_ok=True)
        with open(q, "w", encoding="utf-8", newline="\n") as f:
            f.write(s)

    def test_mods_kinds_hints(self):
        self.assertFalse(gotool.has(self.r))
        self.assertNotIn("go", ide.test_kinds(self.r))
        self.put("go.mod", "module ex.com/d\n\ngo 1.27\n")
        self.put("cmd/app/main.go", "// 설명\npackage main\n")
        self.put("tests/x")
        self.put("vendor/v/go.mod", "module no\n")
        self.assertEqual(gotool.mods(self.r), [("", "ex.com/d")])
        self.assertEqual(ide.test_kinds(self.r)[0], "go")
        self.assertEqual(gotool.hints(self.r)[0], "go run ./cmd/app")

    def test_argv(self):
        with self.assertRaisesRegex(ValueError, "go.mod"):
            gotool.test_argv(self.r, [])
        self.put("go.mod", "module ex.com/d\n")
        self.put("calc/calc_test.go", TEST)
        self.put("calc/none_test.go", "package calc\n")
        a = lambda *t: gotool.test_argv(self.r, list(t))  # noqa: E731
        self.assertEqual(a(), (["go", "test", "-json", "./..."], self.r))
        self.assertEqual(a("calc/calc_test.go")[0][3:], ["-run", "^(TestAdd|ExampleAdd)$", "./calc"])
        self.assertEqual(a("calc::TestAdd/a (1)/b")[0][3:], ["-run", r"^TestAdd$/^a \(1\)$/^b$", "./calc"])
        self.assertEqual(a("calc::TestAdd/a", "calc::TestAdd/b", ".::TestX")[0][3:], ["-run", "^(TestAdd|TestX)$", "./calc", "./."])
        self.assertEqual(a("calc")[0][3:], ["./calc"])
        self.assertEqual(a("cmd/...")[0][3:], ["./cmd/..."])
        with self.assertRaisesRegex(ValueError, "시험이 없습니다"):
            a("calc/none_test.go")

    def test_many_modules(self):
        self.put("a/go.mod", "module ex.com/a\n")
        self.put("b/go.mod", "module ex.com/b\n")
        self.put("b/in/x_test.go", TEST)
        with self.assertRaisesRegex(ValueError, "a, b"):
            gotool.test_argv(self.r, [])
        av, cwd = gotool.test_argv(self.r, ["b/in/x_test.go"])
        self.assertEqual((av[-1], os.path.basename(cwd)), ("./in", "b"))
        self.put("go.work", "go 1.27\nuse (\n\t./a // 첫째\n)\nuse ./b\n")
        self.assertEqual(gotool.test_argv(self.r, []), (["go", "test", "-json", "./a/...", "./b/..."], self.r))

    def test_events(self):
        self.put("go.mod", "module ex.com/d\n")
        self.put("calc/calc_test.go", TEST)
        self.put("bad/b.go", "package bad\n")
        e = gotool.Events()
        shown = [e.feed(x) for x in (
            ev("run", "TestAdd"), ev("output", "TestAdd", "=== RUN   TestAdd\n"), ev("run", "TestAdd/가"), ev("output", "TestAdd/가", "    calc_test.go:5: 나쁨\n"),
            ev("output", "TestAdd/가", "--- FAIL: TestAdd/가 (0.00s)\n"), ev("fail", "TestAdd/가", Elapsed=0.5), ev("pass", "TestAdd/나"), ev("fail", "TestAdd"), ev("run", "ExampleAdd"), ev("fail"),
            json.dumps({"ImportPath": "ex.com/d/bad", "Action": "build-output", "Output": "bad" + os.sep + "b.go:1:2: 문법\n"}) + "\n", ev("fail", pkg="ex.com/d/bad", FailedBuild="ex.com/d/bad"), "그냥 글\n")]
        self.assertEqual((shown[1], shown[3], shown[-1]), ("", "    calc_test.go:5: 나쁨\n", "그냥 글\n"))
        cs = {c["name"]: c for c in e.cases(self.r, self.r)["cases"]}
        self.assertEqual(sorted(cs), ["(빌드하지 못함)", "ExampleAdd", "TestAdd/가", "TestAdd/나"])      # 묶음은 하위가 말해 준다
        c = cs["TestAdd/가"]
        self.assertEqual((c["status"], c["file"], c["line"], c["msg"], c["node"], c["time"]), ("fail", "calc/calc_test.go", 5, "    calc_test.go:5: 나쁨", "calc::TestAdd/가", 0.5))
        self.assertEqual((cs["ExampleAdd"]["status"], cs["ExampleAdd"]["line"]), ("error", 8))          # 끝나지 못한 시험
        b = cs["(빌드하지 못함)"]
        self.assertEqual((b["status"], b["file"], b["line"], b["node"]), ("error", "bad/b.go", 1, "bad"))
        e = gotool.Events()
        e.feed(ev("skip"))
        self.assertEqual(e.cases(self.r, self.r)["note"], "돌린 시험이 없습니다")

    def test_fmt(self):
        done = mock.Mock(returncode=0, stdout="package a\r\n".encode(), stderr=b"")
        with mock.patch.object(gotool, "_run", return_value=done) as run:
            self.assertEqual(gotool.fmt(self.r, "a.go", "package  a\n"), {"tool": "gofmt", "text": "package a\n", "same": False})
            self.put(".golangci.yml", "version: '2'\nformatters:\n  enable: [gofumpt]\n")
            self.assertEqual(gotool.fmt(self.r, "x/a.go", "package  a\n")["tool"], "golangci-lint")
            self.assertIn("--stdin", run.call_args[0][0])
        bad = mock.Mock(returncode=2, stdout=b"", stderr=b"<standard input>:2:9: expected ')', found '{'")
        with mock.patch.object(gotool, "_run", return_value=bad), self.assertRaisesRegex(ValueError, "줄 2"):
            gotool.fmt(self.r, "a.go", "x")

    def test_lint(self):
        self.put("go.mod", "module ex.com/d\n")
        self.assertEqual(gotool.lint_at(self.r, "a/a.go"), {"ok": False, "conf": False})
        self.put(".golangci.yml", "version: '2'\n")
        self.assertTrue(gotool.lint_at(self.r, "a/a.go")["ok"])
        s = "package a\n\n// 가😀 recieved\n"
        self.put("a/a.go", s)
        o = s.encode().index(b"recieved")
        v = {"Issues": [{"FromLinter": "misspell", "Text": "틀림", "Severity": "", "Pos": {"Filename": os.path.join("a", "a.go"), "Offset": o, "Line": 3, "Column": o - 11 + 1},
                         "SuggestedFixes": [{"TextEdits": [{"Pos": o, "End": o + 8, "NewText": base64.b64encode(b"received").decode()}]}]}], "Report": {}}
        done = mock.Mock(returncode=1, stdout=json.dumps(v).encode() + b"\n", stderr=b"")
        with mock.patch.object(gotool, "_run", return_value=done) as run:
            r = gotool.lint(self.r, "a/a.go")
        self.assertEqual(r["files"], {"a/a.go": [[3, 8, 2, "틀림", "misspell", [[3, 8, 3, 16, "received"]]]]})          # 바이트가 아니라 편집기 칸으로
        self.assertEqual(run.call_args[0][0][-1], "./a")
        with mock.patch.object(gotool, "_run", return_value=mock.Mock(returncode=3, stdout=b"", stderr=b"boom")):
            self.assertEqual(gotool.lint(self.r, "a/a.go")["err"], "boom")

    def test_go_and_new(self):
        self.put("a/cart.go", "package a\n\ntype Cart[T any] struct{}\n\nfunc (c *Cart[T]) Add(v T) {}\nfunc New() int { return 1 }\nfunc low() {}\n/*\nfunc No() {}\n*/\n")
        v = gotool.test_of(self.r, "a/cart.go")
        self.assertEqual((v["list"], v["use"], v["make"]), ([], [], "a/cart_test.go"))
        self.put("a/all_test.go", "package a_test\n\nfunc TestNew(t *testing.T) { a.New() }\n")
        self.assertEqual(gotool.test_of(self.r, "a/cart.go")["use"], ["a/all_test.go"])
        n = gotool.test_new(self.r, "a/cart.go")
        self.assertTrue(n["text"].startswith("package a_test\n\nimport \"testing\"\n"))                         # 이 폴더가 하던 대로
        self.assertIn("func TestCart_Add(t *testing.T)", n["text"])
        self.assertNotIn("TestNew", n["text"])                                                                 # 이미 있는 이름
        self.assertNotIn("TestNo", n["text"])
        self.put(n["path"], n["text"])
        self.assertEqual(gotool.test_of(self.r, "a/cart.go")["list"], ["a/cart_test.go"])
        self.assertEqual(gotool.test_of(self.r, "a/cart_test.go")["list"], ["a/cart.go"])
        with self.assertRaises(ValueError):
            gotool.test_new(self.r, "a/cart.go")
        self.put("b/b.go", "//go:build linux\n\npackage b\n\nfunc low() {}\n")
        self.assertEqual(gotool.test_new(self.r, "b/b.go")["text"], "//go:build linux\n\npackage b\n\nimport \"testing\"\n\nfunc Test_low(t *testing.T) {\n\tt.Skip(\"TODO\")\n}\n")

    def test_src_only_go_places(self):
        self.put("root/src/fmt/print.go", "package fmt\r\n")
        self.put("root/secret.txt", "x")
        self.put("work/a.go", "package a\n")
        env = mock.Mock(stdout=json.dumps({"GOROOT": os.path.join(self.r, "root"), "GOMODCACHE": os.path.join(self.r, "mod")}).encode())
        w = os.path.join(self.r, "work")
        with mock.patch.object(gotool, "_run", return_value=env):
            self.assertEqual(gotool.src(w, os.path.join(self.r, "root", "src", "fmt", "print.go"))["name"], "print.go")
            for p in ("root/secret.txt", "work/a.go", "root/../work/a.go", "root/src/없음.go"):
                with self.assertRaises(ValueError):
                    gotool.src(w, os.path.join(self.r, *p.split("/")))


if __name__ == "__main__":
    unittest.main()
