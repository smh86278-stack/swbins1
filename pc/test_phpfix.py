# -*- coding: utf-8 -*-
"""phpfix.py 시험 — 고친 글이 바라는 모양인지, 그리고 php -l(문법만) 을 통과하는지."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import phpfix  # noqa: E402
import phpindex  # noqa: E402

BASE = """<?php
namespace App\\Base;

use App\\Dto\\Order;
use App\\Dto\\Level;

interface Shop
{
    public function send(Order $o, ?self $next = null, int $lv = Level::HIGH): ?Order;
}

abstract class Api
{
    public function __construct(protected string $key, int $retry = 3)
    {
    }

    abstract protected function path(string ...$parts): string;

    protected function log(string $msg): void
    {
    }

    final public function done()
    {
    }
}
"""
DTO = """<?php
namespace App\\Dto;

class Order
{
}

class Level
{
    const HIGH = 2;
}
"""
MINE = """<?php
namespace App\\Mall;

use App\\Base\\Api;
use App\\Base\\Shop;
use App\\Zed\\Unused;

class Naver extends Api implements Shop
{
    private int $count = 0;
    /** @var Order[] */
    private $list;
    private bool $on;

    public function go(int $n)
    {
        $o = new Order();
        $this->sync($o, 'x', 3);
        $this->last = $n;
        str_replace('a', 'b', $n);
    }
}
"""


def apply(text, edits):
    ls = text.split("\n")
    off = lambda l, c: sum(len(s) + 1 for s in ls[:l - 1]) + c - 1  # noqa: E731
    for e in sorted(edits, key=lambda e: (e["line"], e["col"]), reverse=True):
        a, b = off(e["line"], e["col"]), min(len(text), off(e["endLine"], e["endCol"]))
        text = text[:a] + e["text"] + text[b:]
    return text


@unittest.skipUnless(phpindex.php_exe(), "php 없음")
class PhpFixTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp(prefix="phpfx")
        cls.root = os.path.join(cls.d, "p")
        os.makedirs(cls.root)
        for f, s in (("base.php", BASE), ("dto.php", DTO), ("mine.php", MINE)):
            with open(os.path.join(cls.root, f), "w", encoding="utf-8", newline="\n") as h:
                h.write(s)
        cls.fix = phpfix.Fix(phpindex.Php(os.path.join(cls.d, "store"), lambda *_: None))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d, ignore_errors=True)

    def lint(self, text):
        r = subprocess.run([phpindex.php_exe(), "-n", "-l"], input=text.encode(), capture_output=True)
        self.assertEqual(r.returncode, 0, r.stdout.decode("utf-8", "replace") + text)

    def q(self, word, text=MINE, n=None):
        line = n or next(i for i, s in enumerate(text.split("\n"), 1) if word in s)
        return {"path": "mine.php", "text": text, "line": line, "col": text.split("\n")[line - 1].index(word) + 2, "word": word.lstrip("$")}

    def make(self, d, **k):
        t = apply(d["text"], self.fix.make(self.root, dict(d, **k))["edits"])
        self.lint(t)
        return t

    def test_import(self):
        a = self.fix.actions(self.root, self.q("Order", n=17))["list"]
        self.assertEqual(a[0]["title"], "use App\\Dto\\Order; 넣기")
        t = apply(MINE, a[0]["edits"])
        self.assertIn("use App\\Base\\Shop;\nuse App\\Dto\\Order;\nuse App\\Zed\\Unused;\n", t)   # 정렬 자리에
        self.lint(t)
        self.assertIn("\nuse App\\Dto\\Order;\n\nclass A", apply("<?php\nnamespace A;\n\nclass A { function f() { new Order(); } }\n", self.fix.actions(
            self.root, self.q("Order", "<?php\nnamespace A;\n\nclass A { function f() { new Order(); } }\n"))["list"][0]["edits"]))

    def test_implement(self):
        d = self.q("Naver")
        self.assertIn("빠진 메서드 2개 구현 — path, send", [a["title"] for a in self.fix.actions(self.root, d)["list"]])
        t = self.make(d, act="implement")
        self.assertIn("    protected function path(string ...$parts): string\n    {\n        // TODO: path() 구현\n    }\n", t)
        self.assertIn("public function send(Order $o, ?Shop $next = null, int $lv = Level::HIGH): ?Order\n", t)   # self → 그 인터페이스
        self.assertIn("use App\\Dto\\Level;\nuse App\\Dto\\Order;\n", t)
        self.assertEqual(self.fix.actions(self.root, self.q("Naver", t))["list"][0].get("act"), None)   # 다시 묻지 않는다

    def test_override_and_access(self):
        d = self.q("Naver")
        v = [c["id"] for c in self.fix.choices(self.root, dict(d, ask="override"))["list"]]
        self.assertEqual(sorted(v), ["__construct", "log", "path", "send"])                             # final done() 은 빠진다
        t = self.make(d, act="override", picks=["log"])
        self.assertIn("protected function log(string $msg): void\n    {\n        parent::log($msg);\n    }", t)
        v = [c["label"] for c in self.fix.choices(self.root, dict(d, ask="access"))["list"]]
        self.assertEqual(v, ["getCount()", "setCount()", "getList()", "setList()", "isOn()", "setOn()"])
        t = self.make(d, act="access", picks=["get:count", "set:list"])
        self.assertIn("public function getCount(): int\n    {\n        return $this->count;\n    }", t)
        self.assertIn("public function setList(array $list): void\n", t)

    def test_ctor(self):
        t = self.make(self.q("Naver"), act="ctor", picks=["count", "on"])
        self.assertIn("    private bool $on;\n\n    public function __construct(string $key, int $count, bool $on, int $retry = 3)\n    {\n"
                      "        parent::__construct($key, $retry);\n        $this->count = $count;\n        $this->on = $on;\n    }\n\n    public function go", t)

    def test_create(self):
        d = self.q("sync")
        self.assertIn("메서드 sync() 만들기", [a["title"] for a in self.fix.actions(self.root, d)["list"]])
        t = self.make(d, act="method")
        self.assertIn("    private function sync($o, string $arg2, int $arg3)\n", t)
        d = self.q("last")
        self.assertIn("속성 $last 만들기", [a["title"] for a in self.fix.actions(self.root, d)["list"]])
        self.assertIn("    private bool $on;\n    private $last;\n", self.make(d, act="prop"))

    def test_uses_doc_hints(self):
        t = self.make(self.q("Naver"), act="uses")
        self.assertNotIn("Unused", t)
        self.assertIn("use App\\Base\\Api;\nuse App\\Base\\Shop;\n\nclass", t)
        a = [a for a in self.fix.actions(self.root, self.q("go"))["list"] if a["title"] == "PHPDoc 달기"][0]
        self.assertIn("    /**\n     * \n     *\n     * @param int $n\n     * @return mixed\n     */\n    public function go", apply(MINE, a["edits"]))
        h = self.fix.hints(self.root, {"path": "mine.php", "text": MINE})["list"]
        self.assertEqual([x[2] for x in h], ["search", "replace", "subject"])


if __name__ == "__main__":
    unittest.main()
