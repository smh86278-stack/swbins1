# -*- coding: utf-8 -*-
"""phptype.py · phpindex.occ 시험 — 식의 타입을 어디까지 따라가나. 견본은 글로만 읽는다.

견본의 `…->zz(); // A|B` 마다 받는 쪽이 그 클래스들로 풀리는지 본다. `// ?` 는 모름이어야 맞는 것.
"""
import os
import re
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import phpindex  # noqa: E402
import phptype  # noqa: E402

LIB = r"""<?php
namespace L;

class A { public ?B $b = null; public function b(): B {} public function me(): static {} /** @return $this */ public function doc() {} public function put() {} }
class A2 extends A { }
class B { /** @var C[] */ public array $cs = []; public function c(): C {} public static function mk(): self {} }
class C { public function zz() {} }
class Other { public function put() {} }
enum E { case One; }

/**
 * @template TKey of array-key
 * @template TValue
 * @implements \IteratorAggregate<TKey, TValue>
 */
class Coll implements \IteratorAggregate
{
    /** @param array<TKey, TValue> $items */
    public function __construct(array $items = []) {}
    /** @return TValue|null */
    public function first() {}
    /**
     * @param  callable(TValue, TKey): bool  $cb
     * @return static
     */
    public function filter(callable $cb) {}
    /** @return static<int, TValue> */
    public function values() {}
    public function getIterator(): \Traversable {}
}
/** @extends Coll<int, A> */
class AColl extends Coll {}

/** @mixin A */
class Proxy { public function __call($n, $a) {} }

/**
 * @method static \L\B make(string $x)
 * @property-read C $cee
 * @see \L\A
 */
class Face { public static function __callStatic($n, $a) {} }

trait T { private $own; public function t() { $this->zz(); /* T */ } public function ret() { return $this; } }

class Old
{
    use T;
    private $http;
    private $lazy;
    /** @var array{a: A, b?: B} */
    private $shape;
    public function __construct(A $http, $x = null) { $this->http = $http; $this->lazy = new B($x); }
    public function http() { return $this->http; }
    public function mkc() { return new C; }
    public function go() {
        $this->http->zz();       // A
        $this->lazy->zz();       // B
        $this->http()->zz();     // A
        $this->mkc()->zz();      // C
        $this->ret()->zz();      // Old
        $this->shape['b']->zz(); // B
    }
}

/**
 * @template X
 * @param class-string<X> $c
 * @return X
 */
function make(string $c) {}
/**
 * @template K
 * @template V
 * @param iterable<K, V> $i
 * @return Coll<K, V>
 */
function coll($i) {}
/** @return array<int, A> */
function all() {}
/**
 * @template R
 * @param callable(): R $cb
 * @return R
 */
function tx(callable $cb) {}

/* 타입을 하나도 안 적은 옛날식 */
class Legacy
{
    private static $inst;
    static function getInstance() { if (!self::$inst) { self::$inst = new self(); } $r = new static; return $r; }
    function api($kind) { if ($kind == 'a') { $x = new A; } else { $x = new B; } return $x; }
    function list2() { $o = array(); foreach (array(1, 2) as $n) { $o[] = new A; } return $o; }
    function chain() { return $this; }
    function deep() { return $this->api('a')->b(); }
    function loop1($n) { return $n ? $this->loop2($n) : new C; }
    function loop2($n) { return $this->loop1($n); }
    function row() { return array('a' => new A, 'n' => 1); }
    function gen() { $f = function () { return new C; }; return 1; }
}
class Legacy2 extends Legacy {}
class Typed { /** @return A */ function mk() {} }
class Typed2 extends Typed { function mk() { return new B; } }
function factory($k) { switch ($k) { case 1: return new A; case 2: return new B; } return null; }
"""

USE = r"""<?php
namespace M;
use L\{A, A2, B, C, E, Coll, AColl, Proxy, Face, Old, Other};
use L\{Legacy, Legacy2, Typed2};
use function L\{make, coll, all, tx, factory};

function branches($q, A $a, ?B $n = null, $u = null)
{
    $n->zz();                                // B
    if ($q) { $x = new A; } else { $x = new B; }
    $x->zz();                                // A|B
    $y = new C;
    if ($q) { $y = new A; $y->zz(); }        // A
    $y->zz();                                // A|C
    if ($q) { $r = new A; return; } else { $r = new B; }
    $r->zz();                                // B
    if ($q) $y = new B;
    $y->zz();                                // A|B|C
    if ($q): $z = new A; elseif ($u): $z = new B; else: $z = new C; endif;
    $z->zz();                                // A|B|C
    switch ($q) { case 1: $s = new A; break; case 2: $s = new B; break; default: throw new \Exception; }
    $s->zz();                                // A|B
    $a = $a->b();
    $a->zz();                                // B
    $a = $a->c()->zz();                      // C
    $t = "{{$q}"; $t2 = "($q";
    $w = $q ? new A : ($u ?? new B);
    $w->zz();                                // A|B
    $m = match (true) { $q => new A, default => new C };
    $m->zz();                                // A|C
    $k = $l = new B;
    $l->zz();                                // B
    $u->zz();                                // ?
    $v ??= new A;
    $v->zz();                                // A
}

function chains(A $a, Old $o)
{
    $a->b->cs[0]->zz();                      // C
    $a->me()->b()->c()->zz();                // C
    (new A2)->doc()->zz();                   // A2
    (clone $a)->zz();                        // A
    B::mk()->c()->zz();                      // C
    E::One->zz();                            // E
    $a?->b?->zz();                           // B
    make(B::class)->zz();                    // B
    (new Proxy)->b()->zz();                  // B
    Face::make('x')->zz();                   // B
    (new Face)->cee->zz();                   // C
    date_create('now')->zz();                // DateTime
}

function items(AColl $ac, array $raw)
{
    foreach (all() as $i => $v) { $v->zz(); }        // A
    foreach ($ac as $v) { $v->zz(); }                // A
    $ac->first()->zz();                              // A
    $ac->filter(fn ($p) => true)->first()->zz();     // A
    $ac->filter(fn ($p) => $p->zz());                // A
    $ac->filter(function ($p, $k) { $p->zz(); });    // A
    coll([new B])->values()->first()->zz();          // B
    (new Coll([new C]))->first()->zz();              // C
    $l = []; $l[] = new A; $l[] = new B;
    foreach ($l as $v) { $v->zz(); }                 // A|B
    $h = ['a' => new A, 'b' => new B];
    $h['b']->zz();                                   // B
    ['a' => $d1, 'b' => $d2] = $h; $d1->zz();        // A
    [$e1, $e2] = all(); $e2->zz();                   // A
    array_values(array_filter(all()))[0]->zz();      // A
    reset($l)->zz();                                 // A|B
    array_map(fn ($p) => $p->zz(), all());           // A
    usort($l, function ($p, $q) { return $q->zz(); }); // A|B
    foreach ($raw as $v) { $v->zz(); }               // ?
    /** @var B $doc */
    $doc = $raw['x'];
    $doc->zz();                                      // B
    /** @var array<string, C> $map */
    foreach ($map as $v) { $v->zz(); }               // C
    /** @var C $v2 */
    foreach ($raw as $v2) { $v2->zz(); }             // C
}

function scopes(A $x, $y, $z)
{
    $f = function ($x) { $x->zz(); };                // ?
    $g = function () use ($x) { $x->zz(); $x = new B; };   // A
    $x->zz();                                        // A
    $h = fn ($y) => $x->zz();                        // A
    $o = new class { public function zz() { $x = new C; $x->zz(); } };   // C
    $x->zz();                                        // A
    if ($y instanceof B) { $y->zz(); }               // B
    $y->zz();                                        // ?
    if ($y instanceof A || $y instanceof B) { $y->zz(); }   // A|B
    $r = $y instanceof C && $y->zz();                // C
    $y->zz();                                        // ?
    if (! $y instanceof C) { return; }
    $y->zz();                                        // C
    if (!($z instanceof B)) throw new \Exception;
    $z->zz();                                        // B
    try { $z = new A; } catch (\LogicException $e) { $e->zz(); }   // LogicException
    $z->zz();                                        // A|B
}
"""

USE += r"""
function legacy($q)
{
    Legacy2::getInstance()->zz();            // Legacy2
    Legacy::getInstance()->api('x')->zz();   // A|B
    $l = new Legacy2;
    foreach ($l->list2() as $v) { $v->zz(); }   // A
    $l->chain()->zz();                       // Legacy2
    $l->deep()->zz();                        // B
    $l->loop2(1)->zz();                      // C
    $l->row()['a']->zz();                    // A
    $l->gen()->zz();                         // ?
    (new Typed2)->mk()->zz();                // A
    factory(1)->zz();                        // A|B
    tx(fn () => new A)->zz();                // A
    tx(function () use ($l) { $z = $l->deep(); if (!$z) { return null; } return $z; })->zz();   // B
    tx(function (): C { return foo(); })->zz();   // C
    $f = function () { return new B; };
    $f()->zz();                              // B
    array_map(fn ($p) => $p->b(), all())[0]->zz();   // B
    coll(array_map(function ($p) { return $p->b()->c(); }, all()))->first()->zz();   // C
}
"""

ELO = r"""<?php
namespace Illuminate\Support {
    /** @template TKey of array-key
     *  @template TValue */
    class Collection implements \IteratorAggregate { /** @return TValue|null */ public function first() {} /** @return \ArrayIterator<TKey, TValue> */ public function getIterator(): \Traversable {} }
}
namespace Illuminate\Database\Query { class Builder { /** @return $this */ public function orderBy($c) {} public function zzq() {} } }
namespace Illuminate\Database\Eloquent {
    abstract class Model {
        public function __call($m, $p) {}
        public static function __callStatic($m, $p) {}
        public function save() {}
        /** @template T of Model
         *  @param class-string<T> $r
         *  @return Relations\HasMany<T, $this> */
        public function hasMany($r) {}
        /** @template T of Model
         *  @param class-string<T> $r
         *  @return Relations\BelongsTo<T, $this> */
        public function belongsTo($r) {}
    }
    /** @template TModel of Model
     *  @mixin \Illuminate\Database\Query\Builder */
    class Builder {
        public function __call($m, $p) {}
        /** @return $this */ public function where($a) {}
        /** @return TModel|null */ public function first() {}
        /** @return \Illuminate\Support\Collection<int, TModel> */ public function get() {}
    }
}
namespace Illuminate\Database\Eloquent\Relations {
    use Illuminate\Database\Eloquent\{Model, Builder};
    /** @template TRel of Model
     *  @template TDecl of Model
     *  @template TResult
     *  @mixin Builder<TRel> */
    abstract class Relation { public function __call($m, $p) {} }
    /** @template TRel of Model
     *  @template TDecl of Model
     *  @extends Relation<TRel, TDecl, \Illuminate\Support\Collection<int, TRel>> */
    class HasMany extends Relation {}
    /** @template TRel of Model
     *  @template TDecl of Model
     *  @extends Relation<TRel, TDecl, TRel|null> */
    class BelongsTo extends Relation {}
}
namespace App\Models {
    use Illuminate\Database\Eloquent\Model;
    class User extends Model {
        public function posts() { return $this->hasMany(Post::class); }
        public function scopeActive($q) { return $q->where('a'); }
        public function getLastPostAttribute(): Post {}
        public function plain() { return 1; }
    }
    class Post extends Model {
        public function user() { return $this->belongsTo(User::class); }
        public function scopeHot($q) { $q->where('hot'); }
    }
    function e(User $u) {
        User::where('x')->first()->zz();              // User
        User::where('x')->active()->first()->zz();    // User
        User::active()->orderBy('a')->zz();           // Builder
        User::where('x')->nothing()->zz();            // ?
        $u->posts->zz();                              // Collection
        $u->posts->first()->zz();                     // Post
        foreach ($u->posts as $p) { $p->zz(); }       // Post
        foreach ($u->posts as $p) { $p->user->zz(); } // User
        $u->posts()->hot()->first()->zz();            // Post
        $u->posts()->where('a')->first()->user->zz(); // User
        $u->last_post->zz();                          // Post
        $u->plain->zz();                              // ?
        $u->none->zz();                               // ?
        foreach (Post::hot()->get() as $q) { $q->zz(); }   // Post
    }
}
"""

DROP = r"""<?php
namespace M;
use L\{A, A2, Other, Face, Proxy};
function d($q, Other $o, $m)
{
    $x = new A;
    if ($q) { $x = new Other; }
    $x->put();
    $y = new Other;
    while ($q) { $y->put(); $y = new A; }
    (new Other)->put();
    $o->put();
    $m->put();
    Face::put();
    (new Proxy)->put();
}
"""


@unittest.skipUnless(phpindex.php_exe(), "php 없음")
class PhpTypeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp(prefix="phpty")
        cls.root = os.path.join(cls.d, "p")
        os.makedirs(cls.root)
        cls.src = {"lib.php": LIB, "use.php": USE, "drop.php": DROP, "elo.php": ELO}
        for f, s in cls.src.items():
            with open(os.path.join(cls.root, f), "w", encoding="utf-8", newline="\n") as h:
                h.write(s)
        cls.php = phpindex.Php(os.path.join(cls.d, "store"), lambda *_: None)
        cls.x = cls.php.index(cls.root).refresh()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d, ignore_errors=True)

    def test_probes(self):
        n, bad = 0, []
        for f in ("lib.php", "use.php", "elo.php"):
            got = {}
            for o in self.x.occ(["zz"], [f])[f]:
                if o[0] == "m":
                    got[o[1]] = "|".join(sorted(k.rsplit("\\", 1)[-1] for k in self.x.type_of(o[4]))) or "?"
            for i, l in enumerate(self.src[f].split("\n"), 1):
                m = re.search(r"//\s*([\w|?]+)\s*$", l)
                if m and "->zz" in l:
                    n += 1
                    if got.get(i) != m.group(1).lower():
                        bad.append((i, l.strip(), got.get(i)))
        self.assertEqual(bad, [])
        self.assertGreater(n, 94)

    def test_never_dropped_silently(self):
        """이름 바꾸기에서 조용히 빠지면 안 되는 자리 — 변수·매직은 「아니다」 라고 하지 않는다."""
        v = self.php.uses(self.root, {"sym": {"cls": "L\\A", "kind": "m", "name": "put"}})
        got = {o["line"]: (o["st"], o["far"]) for o in v["list"] if o["path"] == "drop.php"}
        ln = {l.strip(): i for i, l in enumerate(DROP.split("\n"), 1)}
        self.assertEqual(got, {ln["$x->put();"]: ("sure", 0),
                               ln["while ($q) { $y->put(); $y = new A; }"]: ("ask", 1),      # 돌고 나면 A — 보여 주되 다른 클래스로 보인다고
                               ln["$o->put();"]: ("ask", 1), ln["$m->put();"]: ("ask", 0),
                               ln["Face::put();"]: ("sure", 0), ln["(new Proxy)->put();"]: ("sure", 0)})   # (new Other)->put() 만 뺀다

    def test_eloquent_rename(self):
        """User::where() 처럼 모델이 넘겨주는 부름 — Builder 의 메서드를 바꾸면 확정으로 잡힌다."""
        v = self.php.uses(self.root, {"sym": {"cls": "Illuminate\\Database\\Eloquent\\Builder", "kind": "m", "name": "where"}})
        ln = {o["line"]: o["st"] for o in v["list"] if o["path"] == "elo.php" and not o["decl"]}
        at = [i for i, l in enumerate(ELO.split("\n"), 1) if "User::where(" in l or "posts()->where(" in l]
        self.assertEqual([ln.get(i) for i in at], ["sure"] * len(at))

    def test_eloquent_alias(self):
        """관계·scope·접근자의 이름을 바꾸면 다르게 적힌 자리도."""
        ls = ELO.split("\n")

        def see(name, cls="User"):
            v = self.php.uses(self.root, {"sym": {"cls": "App\\Models\\" + cls, "kind": "m", "name": name}})
            return {(ls[o["line"] - 1].split("//")[0].strip(), o["got"]): (o["st"], o["far"]) for o in v["list"] if o["via"] and o["path"] == "elo.php"}
        self.assertEqual(see("posts"), {(t, "posts"): ("sure", 0) for t in ("$u->posts->zz();", "$u->posts->first()->zz();", "foreach ($u->posts as $p) { $p->zz(); }", "foreach ($u->posts as $p) { $p->user->zz(); }")})
        self.assertEqual(see("scopeActive"), {(t, "active"): ("sure", 0) for t in ("User::where('x')->active()->first()->zz();", "User::active()->orderBy('a')->zz();")})
        self.assertEqual(see("scopeHot", "Post"), {(t, "hot"): ("sure", 0) for t in ("$u->posts()->hot()->first()->zz();", "foreach (Post::hot()->get() as $q) { $q->zz(); }")})
        self.assertEqual(see("getLastPostAttribute"), {("$u->last_post->zz();", "last_post"): ("sure", 0)})
        self.assertEqual(see("plain"), {})                                    # 관계가 아닌 메서드는 속성으로 안 불린다

        def sym(line, word):
            i = next(i for i, l in enumerate(ls, 1) if line in l)
            return (self.php.sym(self.root, {"path": "elo.php", "line": i, "col": ls[i - 1].index(word) + 1, "word": word})["sym"] or {}).get("name")
        self.assertEqual([sym("where('x')->active()", "active"), sym("$u->posts->zz()", "posts"), sym("$u->last_post", "last_post"), sym("$u->none", "none")], ["scopeActive", "posts", "getLastPostAttribute", None])

    def test_parse(self):
        p = phptype.parse
        c = lambda n, *a: ("c", n, a)
        self.assertEqual(p("?\\A|\\B"), (c("a"), c("b")))
        self.assertEqual(p("array<int, \\A|\\B>"), (("a", (c("a"), c("b"))),))
        self.assertEqual(p("(\\A|null)[]"), (("a", (c("a"),)),))
        self.assertEqual(p("array{\\N\\x: \\A, y?: list<\\B>}"), (("h", (("x", (c("a"),)), ("y", (("a", (c("b"),)),)))),))
        self.assertEqual(p("\\Closure(\\A, int $n=): \\B"), (("f", ((c("a"),), ()), (c("b"),)),))
        self.assertEqual(p("($x is class-string<\\T> ? \\T : mixed)"), (c("t"),))
        self.assertEqual(p("int<0, max>|non-empty-string|'a|b'|\\A::X_*"), ())
        for bad in ("", "<", "array<", "\\A<\\B", "(((", "array{a:", "callable(", "|", "\\A|", "?", "[]", ">>"):   # 덜 적힌 문서에도 멈추거나 터지지 않는다
            p(bad)


if __name__ == "__main__":
    unittest.main()
