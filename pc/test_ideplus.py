# -*- coding: utf-8 -*-
"""작업대 3차(12-19) ideplus — 심볼 찾기 · 이어진 시험 · 3단 병합 · 커밋 막기 · 데이터 파일.  python -m unittest test_ideplus"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import commitpick  # noqa: E402
import ide  # noqa: E402
import ideplus  # noqa: E402


def put(root, rel, text, enc="utf-8"):
    p = os.path.join(root, *rel.split("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(text.encode(enc))


def git(root, *a):
    return subprocess.run(["git", "-C", root, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.autocrlf=false", *a],
                          capture_output=True, check=False)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = os.path.join(self.tmp, "p")
        os.makedirs(self.root)
        git(self.root, "init", "-q", "-b", "main")
        ideplus._GITC.clear()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class Symbols(Base):
    def test_kinds_and_rank(self):
        put(self.root, "src/OrderService.php", "<?php\nclass OrderService {\n  public function getOrder($id) {}\n}\nfunction order_total() {}\n")
        put(self.root, "app/util.py", "def get_order_list():\n    pass\n\nclass OrderRow:\n    pass\n")
        put(self.root, "web/a.ts", "export const loadOrder = async (id: number) => id\nconst ORDER_MAX = 3\nexport function orderView() {}\n")
        put(self.root, "go/x.go", "package x\nfunc (s *Svc) OrderNow() {}\n")
        put(self.root, "vendor/lib/Order.php", "<?php class Order {}\n")
        put(self.root, "README.md", "class OrderDoc\n")
        r = ideplus.symbols(self.root, "order")
        names = {(x["name"], x["kind"]) for x in r["items"]}
        for want in [("OrderService", "클래스"), ("getOrder", "함수"), ("order_total", "함수"), ("get_order_list", "함수"), ("OrderRow", "클래스"),
                     ("loadOrder", "함수"), ("orderView", "함수"), ("OrderNow", "함수")]:
            self.assertIn(want, names)
        self.assertNotIn("ORDER_MAX", {n for n, _ in names})            # 함수가 아닌 상수
        self.assertNotIn("Order", {n for n, _ in names})                # vendor 는 뺀다
        self.assertNotIn("OrderDoc", {n for n, _ in names})             # 코드 파일만
        r = ideplus.symbols(self.root, "getOrder")
        self.assertEqual(r["items"][0]["name"], "getOrder")             # 이름이 같은 것이 맨 앞
        self.assertEqual(r["items"][0]["line"], 3)

    def test_not_git_and_short(self):
        shutil.rmtree(os.path.join(self.root, ".git"))
        ideplus._GITC.clear()
        put(self.root, "a.py", "def hello_world():\n    pass\n")
        self.assertEqual(ideplus.symbols(self.root, "hello")["items"][0]["name"], "hello_world")
        self.assertEqual(ideplus.symbols(self.root, "h")["items"], [])
        self.assertEqual(ideplus.symbols(self.root, "a|b")["items"], [])   # 정규식 글자는 받지 않는다

    def test_cp949(self):
        put(self.root, "old.inc", "<?php\n// 주문\nfunction 주문합계() {}\nfunction setResult() {}\n", "cp949")
        r = ideplus.symbols(self.root, "setResult")
        self.assertEqual([x["name"] for x in r["items"]], ["setResult"])


class Related(Base):
    def test_python(self):
        put(self.root, "app/calc.py", "def add(a, b): return a + b\n")
        put(self.root, "tests/test_calc.py", "from app.calc import add\n")
        put(self.root, "tests/test_other.py", "import app.calc as c\n")
        put(self.root, "tests/test_none.py", "import os\n")
        r = ideplus.related_tests(self.root, "pytest", ["app/calc.py"])
        self.assertEqual(sorted(r["targets"]), ["tests/test_calc.py", "tests/test_other.py"])
        r = ideplus.related_tests(self.root, "unittest", ["app/calc.py"])
        self.assertIn("tests.test_calc", r["targets"])
        r = ideplus.related_tests(self.root, "unittest", ["tests/test_none.py"])
        self.assertEqual(r["targets"], ["tests.test_none"])               # 시험 파일 자신

    def test_php_and_js(self):
        put(self.root, "src/Cart.php", "<?php\nnamespace App;\nfinal class Cart {}\n")
        put(self.root, "tests/CartTest.php", "<?php class CartTest {}\n")
        put(self.root, "tests/CheckoutTest.php", "<?php use App\\Cart; class CheckoutTest { function t() { new Cart(); } }\n")
        put(self.root, "tests/OtherTest.php", "<?php class OtherTest {}\n")
        r = ideplus.related_tests(self.root, "phpunit", ["src/Cart.php"])
        self.assertEqual(sorted(r["targets"]), ["CartTest", "CheckoutTest"])
        put(self.root, "web/sum.ts", "export const sum = (a, b) => a + b\n")
        put(self.root, "web/sum.test.ts", "import { sum } from './sum'\n")
        put(self.root, "web/__tests__/page.test.tsx", "import { sum } from '../sum.ts'\n")
        put(self.root, "web/x.test.ts", "import { y } from './summary'\n")
        r = ideplus.related_tests(self.root, "vitest", ["web/sum.ts"])
        self.assertEqual(sorted(r["targets"]), ["web/__tests__/page.test.tsx", "web/sum.test.ts"])
        self.assertEqual(ideplus.related_tests(self.root, "go", ["a.go"])["targets"], [])


class Merge(Base):
    def setUp(self):
        super().setUp()
        put(self.root, "a.txt", "one\ntwo\nthree\nfour\n")
        git(self.root, "add", "a.txt")
        git(self.root, "commit", "-q", "-m", "base")
        git(self.root, "checkout", "-q", "-b", "feat")
        put(self.root, "a.txt", "one\nTWO-feat\nthree\nfour\n")
        git(self.root, "commit", "-q", "-am", "feat")
        git(self.root, "checkout", "-q", "main")
        put(self.root, "a.txt", "one\nTWO-main\nthree\nFOUR\n")
        git(self.root, "commit", "-q", "-am", "main")
        git(self.root, "merge", "feat")                                 # 충돌

    def test_load_and_block(self):
        self.assertEqual(ideplus.unmerged(self.root), ["a.txt"])
        v = ideplus.merge_load(self.root, "a.txt")
        self.assertEqual(v["base"], "one\ntwo\nthree\nfour\n")
        self.assertIn("TWO-main", v["ours"])
        self.assertIn("TWO-feat", v["theirs"])
        self.assertIn("합치는 브랜치", v["labels"]["theirs"])
        self.assertIn("||||||| 기준\ntwo\n", v["diff3"])                 # 기준 줄까지
        self.assertIn("FOUR", v["diff3"])                                 # 겹치지 않는 고침은 합쳐져 있다
        self.assertEqual(ideplus.marked(self.root, ["a.txt"]), ["a.txt"])
        with self.assertRaises(ValueError) as e:                          # 합치는 중 커밋(add -A) — 충돌 표시가 남아 막힘
            commitpick.commit(self.root, "m", [{"path": "a.txt"}])
        self.assertIn("충돌 표시", str(e.exception))
        put(self.root, "a.txt", "one\nTWO\nthree\nFOUR\n")
        self.assertEqual(ideplus.marked(self.root, ["a.txt"]), [])
        r = commitpick.commit(self.root, "merged", [{"path": "a.txt"}])
        self.assertTrue(r["ok"])
        self.assertEqual(ideplus.unmerged(self.root), [])
        with self.assertRaises(ValueError):
            ideplus.merge_load(self.root, "a.txt")

    def test_outside(self):
        with self.assertRaises(ValueError):
            ideplus.merge_load(self.root, "../x")


class CommitBlock(Base):
    def test_marker_file_not_committed(self):
        put(self.root, "a.txt", "x\n")
        git(self.root, "add", "a.txt")
        git(self.root, "commit", "-q", "-m", "a")
        put(self.root, "b.txt", "<<<<<<< HEAD\nx\n=======\ny\n>>>>>>> other\n")
        put(self.root, "c.md", "제목\n=======\n")                         # ======= 만 있는 글은 괜찮다
        with self.assertRaises(ValueError):
            commitpick.commit(self.root, "b", [{"path": "b.txt"}])
        self.assertTrue(commitpick.commit(self.root, "c", [{"path": "c.md"}])["ok"])
        with self.assertRaises(ValueError):
            ide.git_commit(self.root, "all")


class Data(Base):
    def test_csv_json(self):
        put(self.root, "d.csv", "id,name\n1,가\n2,\"b,c\"\n\n")
        v = ideplus.read_data(self.root, "d.csv")
        self.assertEqual(v["cols"], ["id", "name"])
        self.assertEqual(v["rows"], [{"id": "1", "name": "가"}, {"id": "2", "name": "b,c"}])
        put(self.root, "d2.csv", "id;name\n1;x\n", "cp949")
        self.assertEqual(ideplus.read_data(self.root, "d2.csv")["rows"], [{"id": "1", "name": "x"}])
        put(self.root, "d.json", json.dumps([{"id": 1, "tags": ["a"]}, {"id": 2, "ok": True}]))
        v = ideplus.read_data(self.root, "d.json")
        self.assertEqual(v["rows"][0], {"id": "1", "tags": '["a"]'})
        self.assertEqual(v["cols"], ["id", "tags", "ok"])
        put(self.root, "bad.json", "[1,2]")
        with self.assertRaises(ValueError):
            ideplus.read_data(self.root, "bad.json")
        with self.assertRaises(ValueError):
            ideplus.read_data(self.root, "../d.csv")


class CutShort(unittest.TestCase):
    def test_timeout_keeps_found(self):
        # 시간이 넘어 끊겨도 그때까지 찾은 것은 남긴다 — 마지막 줄은 잘렸을 수 있어도 죽지 않는다
        from unittest import mock
        out = b"a.py\x002\x005\x00def order_total(x):\nb.py\x003"
        with mock.patch.object(ideplus.subprocess, "run", side_effect=subprocess.TimeoutExpired("git", 30, output=out)):
            r = ideplus._git_defs(tempfile.gettempdir(), "x", ["*.py"])
        self.assertEqual([(i["path"], i["line"]) for i in r["items"]], [("a.py", 2)])
        self.assertTrue(r["more"])


class NamesExist(unittest.TestCase):
    def test_module_names(self):
        # ide4.py 가 부르는 ide.*·ideplus.* 가 이 판에 다 있는지 — 세 벌(swbins2·swbins1·키트)의 ide.py 가 조금씩 달라 키트에만 없는 이름을 부른 적이 있다(12-22 _in_git)
        import re
        with open(os.path.join(os.path.dirname(os.path.abspath(ide.__file__)), "ide4.py"), encoding="utf-8") as f:
            src = f.read()
        for name, mod in (("ide", ide), ("ideplus", ideplus)):
            for a in set(re.findall(r"(?<![\w./\"'])%s\.([A-Za-z_]\w*)\(" % name, src)):
                self.assertTrue(hasattr(mod, a), "%s.%s" % (name, a))


if __name__ == "__main__":
    unittest.main()
