# -*- coding: utf-8 -*-
"""phpindex.py 시험 — 손으로 쓴 작은 PHP 견본을 글로만 읽어 구조·관계·쓰이는 자리를 본다(견본을 돌리지 않는다)."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import phpindex  # noqa: E402

FILES = {
    "src/Shop.php": """<?php
namespace App\\Mall;

use App\\Base\\Client as Http;
use App\\Base\\{Logs, Order};

interface Shop
{
    public function send(Order $o, int $n = 1): bool;
}

abstract class Base implements Shop
{
    use Logs;

    protected ?Http $http = null;
    private $a, $b = [1, 2];
    const LIMIT = 10, MAX = 20;

    public function __construct(protected Order $order, array $opt = [])
    {
    }

    abstract protected function path(string $x, $y);

    public static function make(): static
    {
        return new static(new Order());
    }
}
""",
    "src/Naver.php": """<?php
namespace App\\Mall;

use App\\Base\\Order;

final class Naver extends Base
{
    public function send(Order $o, int $n = 1): bool
    {
        $f = function ($q) use ($o) { return "{$q}"; };
        return $this->http->call($this->path('a', 1)) && $this->order->total() > self::LIMIT;
    }

    protected function path(string $x, $y)
    {
        return $x;
    }
}
""",
    "src/base.php": """<?php
namespace App\\Base;

trait Logs
{
    public function log($m) {}
}

class Client
{
    public function call($p) { return true; }
}

class Order
{
    public function total(): int { return 1; }
}

class Other
{
    public function send() {}
}

function run(\\App\\Mall\\Shop $s, Other $t, $u)
{
    $s->send(new Order());
    $t->send();
    $u->send();
    $n = new \\App\\Mall\\Naver(new Order());
    $n->send(new Order());
    return [$n, 'send'];
}
""",
}


@unittest.skipUnless(phpindex.php_exe(), "php 없음")
class PhpIndexTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp(prefix="phpix")
        cls.root = os.path.join(cls.d, "p")
        for f, s in FILES.items():
            p = os.path.join(cls.root, *f.split("/"))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8", newline="\n") as h:
                h.write(s)
        cls.php = phpindex.Php(os.path.join(cls.d, "store"), lambda *_: None)
        cls.x = cls.php.index(cls.root).refresh()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d, ignore_errors=True)

    def test_structure(self):
        self.assertFalse([f for f, v in self.x.f.items() if v[1].get("bad")])
        b = self.x.get("App\\Mall\\Base")
        self.assertEqual((b["i"], b["t"], b["a"]), (["App\\Mall\\Shop"], ["App\\Base\\Logs"], 1))
        self.assertEqual([p["n"] for p in b["p"]], ["http", "a", "b", "order"])   # 메서드 인자($opt·$x·$y)는 속성이 아니다
        self.assertEqual(b["p"][0]["t"], "?\\App\\Base\\Client")
        self.assertEqual([q["n"] for q in b["q"]], ["LIMIT", "MAX"])
        self.assertEqual([(m["n"], m["v"], m["s"], m["a"], len(m["g"])) for m in b["m"]],
                         [("__construct", "public", 0, 0, 2), ("path", "protected", 0, 1, 2), ("make", "public", 1, 0, 0)])
        n = self.x.get("App\\Mall\\Naver")
        self.assertEqual([p["n"] for p in n["p"]], [])
        self.assertEqual((n["m"][0]["l"], n["m"][0]["e"]), (8, 12))

    def test_impl_and_tree(self):
        r = self.php.impl(self.root, {"def": {"path": "src/Shop.php", "line": 9}})
        self.assertEqual([(p["cls"], p["line"], p["col"]) for p in r["list"]], [("App\\Mall\\Naver", 8, 21)])
        t = self.php.tree(self.root, {"sym": {"cls": "app\\mall\\base", "kind": "c", "name": "Base"}})
        self.assertEqual({(u["cls"], u["how"]) for u in t["up"]}, {("App\\Mall\\Shop", "implements"), ("App\\Base\\Logs", "use")})
        self.assertEqual([u["cls"] for u in t["down"]], ["App\\Mall\\Naver"])
        ls = {(v["name"], v["up"], v["down"]) for v in self.php.lens(self.root, "src/Naver.php")["list"]}
        self.assertEqual(ls, {("send", 1, 0), ("path", 1, 0)})

    def test_uses(self):
        u = self.php.uses(self.root, {"sym": {"cls": "App\\Mall\\Shop", "kind": "m", "name": "send"}})
        got = {(o["path"], o["line"], o["st"]) for o in u["list"]}
        self.assertEqual(got, {("src/Shop.php", 9, "sure"), ("src/Naver.php", 8, "sure"),
                               ("src/base.php", 26, "sure"), ("src/base.php", 30, "sure"), ("src/base.php", 31, "sure"),
                               ("src/base.php", 27, "ask"), ("src/base.php", 28, "ask")})   # 다른 클래스로 적힌 $t · 모르는 $u 는 언어 서버에 묻는다

    def test_uses_property_and_class(self):
        p = self.php.uses(self.root, {"sym": {"cls": "App\\Mall\\Base", "kind": "p", "name": "order"}})
        self.assertEqual({(o["path"], o["line"], o["st"]) for o in p["list"]}, {("src/Shop.php", 20, "sure"), ("src/Naver.php", 11, "sure")})
        c = self.php.uses(self.root, {"sym": {"cls": "App\\Base\\Client", "kind": "c", "name": "App\\Base\\Client"}})
        self.assertEqual({(o["path"], o["line"], o["st"]) for o in c["list"]}, {("src/base.php", 9, "sure"), ("src/Shop.php", 4, "sure")})

    def test_sym(self):
        t = FILES["src/Naver.php"]
        ln = t.split("\n")
        col = lambda n, w: ln[n - 1].index(w) + 2
        f = lambda n, w: (self.php.sym(self.root, {"path": "src/Naver.php", "line": n, "col": col(n, w), "word": w, "text": t}).get("sym") or {})
        self.assertEqual(f(11, "total"), {"cls": "app\\base\\order", "kind": "m", "name": "total"})   # 부모의 승격 속성 타입까지
        self.assertEqual(f(11, "call")["cls"], "app\\base\\client")
        self.assertEqual(f(11, "LIMIT"), {"cls": "app\\mall\\base", "kind": "q", "name": "LIMIT"})
        self.assertEqual(f(8, "Order"), {"cls": "app\\base\\order", "kind": "c", "name": "App\\Base\\Order"})

    def test_calls(self):
        c = self.php.callers(self.root, {"sym": {"cls": "App\\Base\\Order", "kind": "m", "name": "total"}})
        self.assertEqual([(e["cls"], e["fn"], e["sure"], e["sym"]["kind"]) for e in c["list"]], [("App\\Mall\\Naver", "send", True, "m")])
        e = self.php.callees(self.root, {"sym": {"cls": "App\\Mall\\Naver", "kind": "m", "name": "send"}})
        self.assertEqual([(o["name"], o["to"] and o["to"]["cls"]) for o in e["list"]],
                         [("call", "App\\Base\\Client"), ("path", "App\\Mall\\Naver"), ("total", "App\\Base\\Order")])


MOCK = {
    "src/Order.php": """<?php
namespace App;

interface Priced { public function total(): int; }
class Order implements Priced { public function total(): int { return 1; } }
class Other { public function total(): int { return 2; } }
""",
    "tests/OrderTest.php": """<?php
namespace App\\Tests;

use App\\Order;
use App\\Other;
use PHPUnit\\Framework\\TestCase;

class OrderTest extends TestCase
{
    public function testMock(): void
    {
        $m = $this->createMock(Order::class);
        $m->method('total')->willReturn(3);
        $m->expects($this->once())->method('total');
        $o = $this->createStub(Other::class);
        $o->method('total');
        $r = make();
        $this->assertInstanceOf(Order::class, $r);
        $r->total();
        $q = make();
        $this->assertTrue($q instanceof Order);
        $q->total();
    }
}
""",
}


@unittest.skipUnless(phpindex.php_exe(), "php 없음")
class PhpMockTest(unittest.TestCase):
    """12-19 실제 프로젝트(league/commonmark) 이름 바꾸기에서 빠졌던 것 — 시험 대역의 ->method('이름') · assertInstanceOf 뒤의 변수."""
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp(prefix="phpmk")
        cls.root = os.path.join(cls.d, "p")
        for f, s in MOCK.items():
            p = os.path.join(cls.root, *f.split("/"))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8", newline="\n") as h:
                h.write(s)
        cls.php = phpindex.Php(os.path.join(cls.d, "store"), lambda *_: None)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d, ignore_errors=True)

    def test_mock_and_assert_instance(self):
        u = self.php.uses(self.root, {"sym": {"cls": "App\\Priced", "kind": "m", "name": "total"}})
        got = {(o["line"], o["st"]) for o in u["list"] if o["path"] == "tests/OrderTest.php"}
        self.assertEqual(got, {(13, "sure"), (14, "sure"), (16, "text"), (19, "sure"), (22, "sure")})   # Other 대역은 글자만 · assertInstanceOf · assertTrue(… instanceof …) 뒤 변수는 Order


if __name__ == "__main__":
    unittest.main()
