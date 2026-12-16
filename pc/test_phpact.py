# -*- coding: utf-8 -*-
"""phpact.py(라우트·Livewire 메서드) · phpver.py(PHP 버전 검사) 시험."""
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import phpact  # noqa: E402
import phpindex  # noqa: E402
import phpver  # noqa: E402
from test_phpfw import make  # noqa: E402

APP = {
    "composer.json": '{"require": {"php": "^8.0", "laravel/framework": "^11"}}',
    "vendor/laravel/framework/Controller.php": "<?php\nnamespace Illuminate\\Routing;\nabstract class Controller { public function __call($m, $p) { throw new \\Exception; } }\n",
    "vendor/livewire/livewire/Component.php": "<?php\nnamespace Livewire;\nabstract class Component { public function __call($m, $p) { throw new \\Exception; } public function dispatch() {} }\n",
    "app/Http/Controllers/Controller.php": "<?php\nnamespace App\\Http\\Controllers;\nabstract class Controller extends \\Illuminate\\Routing\\Controller {}\n",
    "app/Http/Controllers/UserController.php": "<?php\nnamespace App\\Http\\Controllers;\nclass UserController extends Controller {\n  public function index() {}\n  public function show() {}\n  protected function secret() {}\n}\n",
    "app/Http/Controllers/Home.php": "<?php\nnamespace App\\Http\\Controllers;\nclass Home extends Controller { public function __invoke() {} }\n",
    "app/Http/Controllers/Odd.php": "<?php\nnamespace App\\Http\\Controllers;\nclass Odd extends \\Not\\Installed { }\n",
    "app/Livewire/Cart/ItemList.php": "<?php\nnamespace App\\Livewire\\Cart;\nuse Livewire\\Component;\nclass ItemList extends Component {\n  public $title = '';\n  protected $hidden = 1;\n  public function save() {}\n  public function updatedTitle() {}\n  public function render() { return 1; }\n}\n",
    "resources/views/livewire/cart/item-list.blade.php": "x",
}
ROUTES = """<?php
use App\\Http\\Controllers\\{UserController, Home};
use App\\Http\\Controllers\\Odd as O;
Route::get('/', Home::class);
Route::get('/bad', UserController::class);
Route::get('/u', [UserController::class, 'index']);
Route::middleware('auth')->post('/u2', [UserController::class, 'indx'])->name('x');
Route::get('/s', [UserController::class, 'secret']);
Route::get('/o', [O::class, 'nothing']);
Route::controller(UserController::class)->prefix('a')->group(function () {
    Route::get('/c', 'show');
    Route::get('/d', 'shw');
});
Route::resource('users', UserController::class);
Route::resource('users2', UserController::class)->only(['index', 'show']);
Route::apiResource('users3', UserController::class, ['except' => ['store', 'update', 'destroy']]);
$client->get('/u', [UserController::class, 'zzz']);
"""


class PhpActTest(unittest.TestCase):
    def setUp(self):
        self.d = make(tempfile.mkdtemp(prefix="pact-"), APP)
        self.ix = phpindex.Php(os.path.join(self.d, "_ix"), lambda *a: None).index(self.d)
        for _ in range(100):
            self.ix.refresh()
            if self.ix.state == "on":
                break
            time.sleep(0.1)
        self.live = phpact.Live()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_routes(self):
        v = phpact.scan(self.d, "routes/web.php", ROUTES, self.ix, self.live)
        bad = {ROUTES[a:b]: (m, f) for a, b, m, f in v["probs"]}
        self.assertEqual(bad["indx"][1], "index")
        self.assertIn("protected", bad["secret"][0])
        self.assertEqual(bad["shw"][1], "show")
        self.assertIn("__invoke", [m for a, b, m, f in v["probs"] if ROUTES[a:b] == "UserController::class"][0])
        self.assertIn("create, store, edit, update, destroy", [m for a, b, m, f in v["probs"] if "동작" in m][0])
        self.assertEqual(len([1 for x in v["probs"] if "동작" in x[2]]), 1)
        self.assertNotIn("nothing", bad)                        # 부모를 모르면 말하지 않는다
        self.assertNotIn("zzz", bad)                            # Route 가 아니다
        links = {ROUTES[x[0]:x[1]]: x for x in v["links"]}
        self.assertEqual((links["index"][2], links["index"][3]), ("app/Http/Controllers/UserController.php", 4))
        self.assertIn("Home::class", links)

    def test_livewire(self):
        p = "resources/views/livewire/cart/item-list.blade.php"
        t = '가 <form wire:submit="save"><a wire:click.prevent="sav(1)"></a><b wire:click="$refresh"></b><i wire:click="hid(\'x\')" wire:key="nope">\n<input wire:model.live="title"><input wire:model="titel"><input wire:model="hidden"><u wire:click="{{ $x }}"></u>'
        v = phpact.scan(self.d, p, t, self.ix, self.live)
        bad = {t[a:b]: f for a, b, m, f in v["probs"]}
        self.assertEqual(bad["sav"], "save")
        self.assertEqual(bad["titel"], "title")
        self.assertIn("hid", bad)
        self.assertIn("hidden", bad)
        self.assertEqual(len(bad), 4)
        self.assertEqual({t[x[0]:x[1]] for x in v["links"]}, {"save", "title", "hidden"})
        t2 = '<a wire:click="sa"></a>'
        c = phpact.complete(self.d, p, t2, t2.index('sa"') + 2, self.ix, self.live)
        self.assertEqual([x["l"] for x in c["list"]], ["save"])
        self.assertEqual(phpact.scan(self.d, "resources/views/other.blade.php", t, self.ix, self.live)["probs"], [])


def rules(s, lo="7.4", hi="8.6", **k):
    return {(x[3], x[4]) for x in phpver.scan("<?php\n" + s, lo, hi, **k)}


class PhpVerTest(unittest.TestCase):
    def test_low(self):
        for con, lo in (("^8.1", "8.1"), (">=7.4 <8.4", "7.4"), ("^7.4 || ^8.0", "7.4"), ("^7.4|^8.0", "7.4"), ("~8.2.0", "8.2"), ("8.3.*", "8.3"), (">=8.0.2", "8.0"), ("", ""), ("*", "")):
            self.assertEqual(phpver.low_of(con), lo, con)

    def test_new(self):
        self.assertIn(("8.0", "str_contains()"), rules("str_contains($a, 'b');"))
        self.assertEqual(rules("str_contains($a, 'b');", lo="8.0"), set())
        self.assertEqual(rules("str_contains($a, 'b');", lo=""), set())                         # 버전을 모르면 말하지 않는다
        self.assertEqual(rules("str_contains($a, 'b');", poly={"8.0"}), set())
        self.assertEqual(rules("str_contains($a, 'b');", mine=lambda n: n == "str_contains"), set())
        self.assertEqual(rules("if (function_exists('array_first')) array_first($x);"), set())
        self.assertEqual(rules("$o->array_find(1); X::clamp(1); function clamp() {} new Clamp();"), set())
        want = {"8.0 match": "$x = match($a) { 1 => 2 };", "8.0 ?->": "$a?->b;", "8.1 enum": "enum A: int { case X = 1; }", "8.1 readonly 속성": "class A { public readonly int $x; }", "8.2 readonly class": "final readonly class A {}",
                "8.3 타입 적은 상수": "class A { const string X = 'a'; }", "8.4 private(set)": "class A { public private(set) int $x; }", "8.4 속성 훅 { get; set; }": "class A { public string $x { get => 1; } }", "8.4 new X()->…": "$a = new A()->b();",
                "8.5 파이프 |>": "$a |> trim(...);", "8.5 (void)": "(void) f();", "8.6 일부만 채운 부름 foo(?, 1)": "$f = foo(?, 1);", "8.1 foo(...)": "$f = foo(...);"}
        for k, s in want.items():
            v, n = k.split(" ", 1)
            self.assertIn((v, "문법 — " + n), rules(s), s)
        self.assertEqual(rules("$a = (new A())->b(); $c = $x ? 1 : 2; foo($x ? 1 : 2); class B { const X = 'a', Y = 2; } $a = [$b, $c ?: 1]; $enum = 1; \"$a[b] {$c}\";"), set())

    def test_dep(self):
        t = lambda s: {r for v, r in rules(s, lo="8.0")}                  # noqa: E731
        self.assertEqual(t("is_long($a); (integer) $b; $x = (boolean)$c;"), {"is_long()", "(integer) 캐스트", "(boolean) 캐스트"})
        self.assertEqual(t("function f(Foo $a = null, ?Foo $b = null, $c = null, Foo|null $d = null, mixed $e = null, int $f = 1, A|B $g = null) {}"), {"? 없는 = null 인자"})
        self.assertEqual(len([1 for x in phpver.scan("<?php function f(Foo $a = null, ?Foo $b = null, A|B $g = null, array &$h = null) {}", "8.0", "8.6") if "null" in x[4]]), 3)
        self.assertEqual(t("switch ($a) { case 1; break; case 2: break; }"), {"case …;"})
        self.assertEqual(t("enum S { case A; case B; }") - {"문법 — enum"}, set())
        self.assertEqual(t("try {} finally { return 1; }"), {"finally 안 return"})
        self.assertEqual(t("try {} finally { $f = function () { return 1; }; }"), set())
        self.assertEqual(t("fputcsv($f, $r); fputcsv($f, $r, ',', '\"', ''); fputcsv($f, $r, escape: ''); fputcsv(...$a);"), {"fputcsv() 인자"})
        self.assertEqual(t("$x = \"${a} {$b}\";"), {'"${이름}"'})
        self.assertEqual(t("$a = `it's $x`; is_long($a); `x`;"), {"백틱 명령", "is_long()"})
        self.assertEqual(t("mysql_query('x');"), {"mysql_query()"})
        self.assertEqual(rules("is_long($a); strftime('x');", lo="8.0", hi="8.4"), {("8.1", "strftime()")})

    def test_folder_and_fix(self):
        d = tempfile.mkdtemp(prefix="pver-")
        try:
            make(d, {"composer.json": '{"require": {"php": "^8.1"}}', "a.php": "<?php\r\n$a = (integer) $b; // 한글\r\nis_long($a);\r\nfunction f(A $x = null) {}\r\n", "vendor/x.php": "<?php is_long(1);"})
            with open(os.path.join(d, "old.php"), "wb") as f:
                f.write("<?php\r\n// 한글 주석\r\nis_long($가);\r\n".encode("cp949"))
            c = phpver.Check()
            c.start(d, "8.6")
            for _ in range(100):
                if c.view(d)["state"] != "running":
                    break
                time.sleep(0.05)
            v = c.view(d)
            self.assertEqual(v["state"], "done", v)
            g = {x["rule"]: x for x in v["list"]}
            self.assertEqual(g["is_long()"]["n"], 2)
            self.assertEqual(c.fix(d, "is_long()", os.path.join(d, "_b")), {"files": 2, "n": 2})
            self.assertEqual(c.fix(d, "? 없는 = null 인자", os.path.join(d, "_b"))["n"], 1)
            with open(os.path.join(d, "old.php"), "rb") as f:
                self.assertEqual(f.read(), "<?php\r\n// 한글 주석\r\nis_int($가);\r\n".encode("cp949"))
            with open(os.path.join(d, "a.php"), "rb") as f:
                s = f.read()
            self.assertIn("is_int($a);\r\nfunction f(?A $x = null)".encode(), s)
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
