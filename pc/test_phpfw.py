# -*- coding: utf-8 -*-
"""phpfw.py 시험 — Laravel·Symfony 의 문자열 이름 모으기 · 잇기 · 없는 이름 · 자동 완성."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import phpfw  # noqa: E402

LARA = {
    "composer.json": '{"require": {"laravel/framework": "^11"}}',
    "config/app.php": "<?php\nreturn [\n  'name' => env('APP_NAME', 'x'),\n  'nested' => ['a' => ['b' => 1], 'made' => array_merge(['q' => 1], [])],\n  'list' => array('k' => 2),\n];\n",
    "config/shop/pay.php": "<?php return ['key' => 1];",
    "vendor/laravel/framework/config/app.php": "<?php return ['name' => 1, 'timezone' => 'UTC'];",
    "routes/web.php": """<?php
Route::get('/', fn () => view('home'))->name('home');
Route::prefix('admin')->name('admin.')->middleware(['auth'])->group(function () {
    Route::get('users', [U::class, 'index'])->name('users.index');
    Route::group(['prefix' => 'x', 'as' => 'x.'], function () { Route::post('go', 'X@go')->name('go'); });
    Route::resource('photos', P::class)->only(['index', 'show']);
});
Route::apiResource('posts', Q::class)->except('destroy');
Route::resource('a/b', Q::class)->names('ab')->only('index');
Route::resource('c', Q::class)->names(['index' => 'c.list'])->only(['index']);
""",
    "resources/views/home.blade.php": "x", "resources/views/admin/user/list.blade.php": "x",
    "lang/ko/messages.php": "<?php return ['hi' => '안녕', 'a' => ['b' => 'c']];", "lang/ko.json": '{"Hello :name": "안녕 :name"}',
    ".env": "APP_KEY=base64:secretvalue\n# NO=1\nDB_HOST=localhost\n",
}
SYM = {
    "composer.json": '{"require": {"symfony/framework-bundle": "^7"}}',
    "src/Controller/ShopController.php": """<?php
#[Route('/shop', name: 'shop_')]
final class ShopController extends AbstractController {
    #[Route('/list/{page<\\d+>}', name: 'list', methods: ['GET'])]
    public function list() { return $this->render('shop/list.html.twig'); }
    /** @Route("/old", name="old") */
    public function old() {}
}
""",
    "config/routes.yaml": "controllers:\n    resource: ../src/Controller/\n    type: attribute\nhealth:\n    path: /health\n",
    "config/services.yaml": "parameters:\n    app.dir: '%kernel.project_dir%'\nservices:\n    _defaults:\n        autowire: true\n    App\\Mailer:\n        arguments: []\n    app.clock: '@x'\n",
    "templates/shop/list.html.twig": "x", "templates/base.html.twig": "x",
    "translations/messages.ko.yaml": "shop:\n    title: 가게\n",
}


def make(d, files):
    for f, s in files.items():
        p = os.path.join(d, f)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as h:
            h.write(s)
    return d


class PhpFwTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="phpfw")
        self.fw = phpfw.Fw()

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def see(self, root, text, path="a.php"):
        r = self.fw.scan(root, path, text)
        return {text[a:b]: "%s:%d" % (f, n) for a, b, f, n, _t in r["links"]}, [(text[a:b], to) for a, b, _m, to in r["probs"]]

    def test_laravel_names(self):
        x = phpfw.Names(make(self.d, LARA))
        self.assertEqual((x.kind, x.open), ("laravel", set()))
        self.assertEqual(sorted(x.n["route"]), ["ab.index", "admin.photos.index", "admin.photos.show", "admin.users.index", "admin.x.go", "c.list", "home", "posts.index", "posts.show", "posts.store", "posts.update"])
        self.assertEqual(x.n["route"]["admin.users.index"][1:], (4, "users"))
        self.assertEqual(sorted(x.n["config"]), ["app", "app.list", "app.list.k", "app.name", "app.nested", "app.nested.a", "app.nested.a.b", "app.nested.made", "app.timezone", "shop.pay", "shop.pay.key"])
        self.assertEqual(x.n["config"]["app.name"], ("config/app.php", 3, ""))
        self.assertEqual(sorted(x.n["view"]), ["admin.user.list", "home"])
        self.assertEqual(sorted(x.n["trans"]), ["Hello :name", "messages", "messages.a", "messages.a.b", "messages.hi"])
        self.assertEqual(sorted(x.n["env"]), ["APP_KEY", "DB_HOST"])
        self.assertNotIn("secretvalue", json.dumps(x.n))                                # 값은 어디에도 없다

    def test_laravel_sites(self):
        make(self.d, LARA)
        links, probs = self.see(self.d, """<?php
        config('app.name'); Config::get('app.timezone'); config()->get('shop.pay.key'); \\config('app.nmae'); config('app.name.x'); config('app.nested.made.q'); config('horizon.x'); config(['app.zz' => 1]);
        route('home'); to_route('admin.x.go'); redirect()->route('posts.show', 1); route('admin.users.indx'); route('horizon.index'); route('home' . $x); route("posts.$x"); $r->routeIs('admin.*'); Route::has('posts.index');
        view('admin/user/list'); view('hom'); view('pkg::x'); View::make('home'); Route::view('/a', 'nope.nope'); $notroute->name('zzz');
        __('messages.hi'); __('messages.nope'); __('Just text.'); __('Hello :name'); env('DB_HOST'); env('NOPE'); // route('comment')
        $s = "route('str')"; function route($a = 'home2') {} """)
        self.assertEqual(sorted(links), sorted(["app.name", "app.timezone", "shop.pay.key", "home", "admin.x.go", "posts.show", "posts.index", "admin/user/list", "messages.hi", "Hello :name", "DB_HOST"]))
        self.assertEqual(probs, [("app.nmae", "app.name"), ("admin.users.indx", "admin.users.index"), ("hom", "home"), ("nope.nope", ""), ("messages.nope", "")])
        links, probs = self.see(self.d, "@extends('home')\n<a href=\"{{ route('admin.x.go') }}\">{{ __('messages.hi') }}</a> @include('nope') {{ config('app.name') }} {{ $x->route('zz') }}", "resources/views/a.blade.php")
        self.assertEqual((sorted(links), probs), (["admin.x.go", "app.name", "home", "messages.hi"], [("nope", "")]))

    def test_dynamic_is_quiet(self):
        """코드로 만든 이름이 있으면 없다고 하지 않는다."""
        make(self.d, dict(LARA, **{"routes/api.php": "<?php Route::get('/x', 'X')->name($p . 'x');"}))
        self.assertEqual(self.see(self.d, "<?php route('admin.users.indx'); view('hom');")[1], [("hom", "home")])

    def test_inertia(self):
        make(self.d, dict(LARA, **{"resources/js/Pages/Users/Index.vue": "x", "resources/js/Pages/Home.tsx": "x"}))
        links, probs = self.see(self.d, "<?php\nInertia::render('Users/Index', ['a' => 'Home']); inertia('Home'); Route::inertia('/x', 'Users/Indx');")
        self.assertEqual(links, {"Users/Index": "resources/js/Pages/Users/Index.vue:1", "Home": "resources/js/Pages/Home.tsx:1"})
        self.assertEqual(probs, [("Users/Indx", "Users/Index")])

    def test_symfony(self):
        make(self.d, SYM)
        x = self.fw.names(self.d)
        self.assertEqual((x.kind, x.open), ("symfony", set()))
        self.assertEqual({k: v[1:] for k, v in x.n["route"].items()}, {"shop_list": (4, "/list/{page<\\d+>}"), "shop_old": (6, "/old"), "health": (4, "")})
        self.assertEqual((sorted(x.n["service"]), sorted(x.n["param"]), sorted(x.n["view"])), (["App\\Mailer", "app.clock"], ["app.dir"], ["base.html.twig", "shop/list.html.twig"]))
        links, probs = self.see(self.d, "<?php $this->generateUrl('shop_list'); $this->redirectToRoute('shop_lst'); $this->render('shop/lst.html.twig'); $this->getParameter('app.dir'); $c->get('app.clock'); $r->get('other'); $t->trans('shop.title'); $u->generate('nope'); $this->render('@Pkg/x.html.twig');")
        self.assertEqual(sorted(links), ["app.clock", "app.dir", "shop.title", "shop_list"])
        self.assertEqual(probs, [("shop_lst", "shop_list"), ("shop/lst.html.twig", "shop/list.html.twig")])
        links, probs = self.see(self.d, "{% extends 'base.html.twig' %}{{ path('health') }}{% include 'x.twig' %}{{ path('shop_' ~ a) }}", "templates/a.html.twig")
        self.assertEqual((sorted(links), probs), (["base.html.twig", "health"], [("x.twig", "")]))

    def test_complete(self):
        make(self.d, LARA)
        for t, want in (("<?php route('|');", "admin.users.index"), ("<?php $a = config('app.n|", "app.nested.a"), ("<?php view('ad|min')", "admin.user.list"), ("<?php env('|')", "APP_KEY")):
            i = t.index("|")
            r = self.fw.complete(self.d, "a.php", t.replace("|", ""), i)
            self.assertIn(want, [o["l"] for o in r["list"]], t)
            self.assertNotIn("secretvalue", json.dumps(r))
        self.assertEqual(self.fw.complete(self.d, "a.php", "<?php foo('');", 11)["list"], [])
        r = self.fw.complete(self.d, "b.blade.php", "{{ route('ho", 12)
        self.assertEqual((r["from"], "home" in [o["l"] for o in r["list"]]), (10, True))

    def test_other_project_and_change(self):
        make(self.d, {"composer.json": "{bad", "a.php": "x"})
        self.assertEqual(self.fw.scan(self.d, "a.php", "<?php config('x.y');"), {"kind": "", "links": [], "probs": []})
        make(self.d, LARA)
        self.fw.c[self.d][0] = 0                                                         # 3초가 지난 셈
        self.assertEqual(self.see(self.d, "<?php view('hom');")[1], [("hom", "home")])
        make(self.d, {"resources/views/hom.blade.php": "x"})
        self.fw.c[self.d][0] = 0
        self.assertEqual(self.see(self.d, "<?php view('hom');")[1], [])

    def test_broken(self):
        make(self.d, dict(LARA, **{"routes/web.php": "<?php Route::name('a')->group(function () { Route::get('x'", "config/app.php": "<?php return ['a' => ['b' =>", "lang/ko.json": "{"}))
        for t in ("<?php route(", "<?php route('", "<?php )]}route('a'", "<?php config(config(config('a", "route('x')"):
            self.fw.scan(self.d, "a.php", t)
            self.fw.complete(self.d, "a.php", t, len(t))


if __name__ == "__main__":
    unittest.main()
