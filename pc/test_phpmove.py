"""phpmove.py 시험 — 클래스 옮기기(옮긴 결과를 진짜 php 로 돌려 봄) · 테스트로 가기·만들기."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import phpindex  # noqa: E402
import phpmove  # noqa: E402

LOAD = """<?php
spl_autoload_register(function ($c) { foreach (['App\\\\' => 'src/', 'Tests\\\\' => 'tests/'] as $p => $d) if (strpos($c, $p) === 0) { require_once __DIR__ . '/' . $d . str_replace('\\\\', '/', substr($c, strlen($p))) . '.php'; } });
require __DIR__ . '/src/fns.php';
"""
SRC = {
    "composer.json": '{"autoload": {"psr-4": {"App\\\\": "src/"}}, "autoload-dev": {"psr-4": {"Tests\\\\": "tests/"}}}',
    "load.php": LOAD,
    "src/fns.php": "<?php\nnamespace App\\Models;\nfunction won($n) { return $n . '원'; }\n",
    "src/Models/Order.php": "<?php\n\nnamespace App\\Models;\n\nuse App\\Util\\Clock;\n\n/**\n * @property Item $first\n */\nclass Order extends Base\n{\n    /** @var Item[] */\n    public $items = [];\n    public function add(Item $i): self { $this->items[] = $i; return $this; }\n    public function total() { return won(Clock::one() + count($this->items)) . Sub\\Deep::X . self::class; }\n}\n",
    "src/Models/Base.php": "<?php\nnamespace App\\Models;\nabstract class Base { public function made(): Order { return new Order; } }\n",
    "src/Models/Item.php": "<?php\nnamespace App\\Models;\n\nclass Item { /** @return Order|null */ public function o() { return null; } }\n",
    "src/Models/Sub/Deep.php": "<?php\nnamespace App\\Models\\Sub;\nclass Deep { const X = '깊'; }\n",
    "src/Util/Clock.php": "<?php\nnamespace App\\Util;\nclass Clock { static function one() { return 1; } }\n",
    "src/Web/A.php": "<?php\n\nnamespace App\\Web;\n\nuse App\\Models\\Order;\nuse App\\Models\\Item;\n\nclass A { function go() { return (new Order)->add(new Item)->total(); } }\n",
    "src/Web/B.php": "<?php\nnamespace App\\Web;\nuse App\\Models\\{Item, Order as O};\nclass B { function go() { return (new O)->add(new Item)->total() . \\App\\Models\\Order::class; } }\n",
    "src/Web/C.php": "<?php\nnamespace App\\Web;\nuse App\\Models;\n// 한글 App\\Models\\Order 설명\nclass C { function go() { $c = 'App\\\\Models\\\\Order'; $d = \"App\\Models\\Order\"; return get_class(new Models\\Order) . $c . $d . get_class((new $c)->made()); } }\n",
    "conf/services.yaml": "services:\n  App\\Models\\Order: ~\n  x: { class: \"App\\\\Models\\\\Order\" }\n  App\\Models\\OrderLine: ~\n",
    "run.php": "<?php\nrequire 'load.php';\necho (new App\\Web\\A)->go(), \"\\n\", (new App\\Web\\B)->go(), \"\\n\", (new App\\Web\\C)->go(), \"\\n\";\n",
}


def apply(root, v):
    by = {}
    for e in v["edits"]:
        by.setdefault(e["path"], []).append(e)
    for p, es in by.items():
        with open(os.path.join(root, p), encoding="utf-8", newline="") as f:
            ls = f.read().split("\n")
        for e in sorted(es, key=lambda e: (e["line"], e["col"]), reverse=True):
            s = ls[e["line"] - 1].encode("utf-16-le")
            a = (e["col"] - 1) * 2
            ls[e["line"] - 1] = (s[:a] + e["text"].encode("utf-16-le") + s[a + e["len"] * 2:]).decode("utf-16-le")
        with open(os.path.join(root, p), "w", encoding="utf-8", newline="") as f:
            f.write("\n".join(ls))
    if v["move"]:
        os.makedirs(os.path.dirname(os.path.join(root, v["move"])), exist_ok=True)
        os.rename(os.path.join(root, v["path"]), os.path.join(root, v["move"]))


@unittest.skipUnless(phpindex.php_exe(), "php 가 없음")
class MoveTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="mv")
        os.makedirs(self.d + "/.git")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def make(self, src):
        for p, s in src.items():
            os.makedirs(os.path.dirname(os.path.join(self.d, p)), exist_ok=True)
            with open(os.path.join(self.d, p), "w", encoding="utf-8", newline="\n") as f:
                f.write(s)
        return phpindex.Index(self.d, self.d + "/.git").refresh()

    def read(self, p):
        with open(os.path.join(self.d, p), encoding="utf-8") as f:
            return f.read()

    def php(self):
        r = subprocess.run([phpindex.php_exe(), "run.php"], cwd=self.d, capture_output=True)
        return (r.stdout + r.stderr).decode("utf-8", "replace")

    def test_move(self):
        x = self.make(SRC)
        was = self.php()
        self.assertIn("2원깊App\\Models\\Order", was)
        v = phpmove.plan(x, "App\\Models\\Order", "App\\Domain\\Shop")
        self.assertEqual((v["new"], v["move"]), ("App\\Domain\\Shop\\Order", "src/Domain/Shop/Order.php"))
        apply(self.d, v)
        self.assertEqual(self.php(), was.replace("App\\Models\\Order", "App\\Domain\\Shop\\Order"))
        o = self.read("src/Domain/Shop/Order.php")
        self.assertIn("namespace App\\Domain\\Shop;\n\nuse App\\Util\\Clock;\nuse App\\Models\\Base;\nuse App\\Models\\Item;\nuse App\\Models\\Sub;\nuse function App\\Models\\won;\n\n/**", o)
        self.assertIn("use App\\Domain\\Shop\\Order;\nuse App\\Models\\Item;\n", self.read("src/Web/A.php"))
        self.assertIn("\nuse App\\Domain\\Shop\\Order as O;\nuse App\\Models\\{Item};\n", self.read("src/Web/B.php"))
        self.assertIn("namespace App\\Models;\n\nuse App\\Domain\\Shop\\Order;\n", self.read("src/Models/Item.php"))      # 문서 주석에만 있어도
        self.assertIn("// 한글 App\\Domain\\Shop\\Order 설명", self.read("src/Web/C.php"))
        self.assertEqual(self.read("conf/services.yaml"), "services:\n  App\\Domain\\Shop\\Order: ~\n  x: { class: \"App\\\\Domain\\\\Shop\\\\Order\" }\n  App\\Models\\OrderLine: ~\n")

    def test_folder_and_refuse(self):
        x = self.make(SRC)
        self.assertEqual(phpmove.plan(x, "app\\models\\item", "src/Web")["new"], "App\\Web\\Item")
        for t, w in (("App\\Models", "같은"), ("App\\2x", "이상"), ("lib/x", "psr-4")):
            with self.assertRaisesRegex(ValueError, w):
                phpmove.plan(x, "App\\Models\\Item", t)
        v = phpmove.plan(x, "App\\Models\\Item", "Other\\Place")
        self.assertEqual(v["move"], "")
        self.assertIn("옮기지 않습니다", v["notes"][0])

    def test_global(self):
        x = self.make({"composer.json": SRC["composer.json"], "load.php": LOAD.replace("require __DIR__", "//"), "lib/Old.php": "<?php\nclass Old extends Exception\n{\n    function t() { return new DateTime('2020-01-01'); }\n}\n",
                       "view.php": "<b>한</b> <?= get_class(new Old) ?>\n", "run.php": "<?php\nrequire 'load.php';\nrequire_once 'src/Lib/Old.php';\necho get_class((new Old)->t()); include 'view.php';\n"})
        v = phpmove.plan(x, "Old", "App\\Lib")
        apply(self.d, v)
        self.assertEqual(self.php().strip(), "DateTime<b>한</b> App\\Lib\\Old")
        self.assertIn("<?php\n\nnamespace App\\Lib;\n\nuse DateTime;\nuse Exception;\nclass Old", self.read("src/Lib/Old.php"))

    def test_tests(self):
        s = dict(SRC)
        s["tests/Unit/Models/ItemTest.php"] = "<?php\ndeclare(strict_types=1);\nnamespace Tests\\Unit\\Models;\nuse PHPUnit\\Framework\\TestCase;\nuse App\\Models\\{Item, Order};\nclass ItemTest extends TestCase { public function testO(): void { new Item; new Order; } }\n"
        x = self.make(s)
        self.assertEqual([p["path"] for p in phpmove.test_of(x, {"path": "src/Models/Item.php", "line": 4})["list"]], ["tests/Unit/Models/ItemTest.php"])
        self.assertEqual([p["path"] for p in phpmove.test_of(x, {"path": "tests/Unit/Models/ItemTest.php", "line": 6})["list"]], ["src/Models/Item.php"])
        v = phpmove.test_of(x, {"path": "src/Models/Order.php", "line": 14})
        self.assertEqual((v["list"], v["use"], v["make"]), ([], ["tests/Unit/Models/ItemTest.php"], "tests/Unit/Models/OrderTest.php"))
        n = phpmove.test_new(x, {"path": "src/Models/Order.php", "line": 14})
        self.assertEqual(n["text"], """<?php

declare(strict_types=1);

namespace Tests\\Unit\\Models;

use App\\Models\\Order;
use PHPUnit\\Framework\\TestCase;

class OrderTest extends TestCase
{
    public function testAdd(): void
    {
        $it = new Order();

        $this->markTestIncomplete();
    }

    public function testTotal(): void
    {
        $it = new Order();

        $this->markTestIncomplete();
    }
}
""")


if __name__ == "__main__":
    unittest.main()
