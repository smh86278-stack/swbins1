"""작업대 PHP 타입 풀기 (12-15) — phpindex.py 의 php 쪽이 적어 준 식([R,[C,X],메서드] …)이 어느 클래스인지 색인으로 푼다.

타입 하나 = 조각들의 튜플. 조각: ("c", 클래스 열쇠, 인자들) · ("a", 원소 타입) 배열 · ("h", ((열쇠, 타입), …)) 열쇠 있는 배열
· ("f", 인자 타입들, 돌려주는 타입) 콜백 · ("k", 타입) class-string · ("static", 인자들?) · ("self", 인자들?). 모르는 것은 빈 튜플.
문서의 제네릭(@template · @extends X<A> · array<K, V> · list<V> · X[] · class-string<T>)을 부모까지 대입해 따라간다. 코드를 돌리지 않는다.
"""
import functools
import re

TOK = re.compile(r"\\[^\W\d][\w\\]*(?:::[\w*\\]+)?|[^\W\d][\w-]*(?:::[\w*\\]+)?|\$\w+|\.\.\.|'[^']*'|\"[^\"]*\"|-?\d+|\S")
ARRAYS = {"array", "iterable", "list", "non-empty-array", "non-empty-list", "associative-array"}
KV = [("tkey", ()), ("tvalue", ())]
ITER = {k: KV for k in ("traversable", "iterator", "iteratoraggregate", "arrayaccess", "generator", "outeriterator", "seekableiterator", "arrayiterator", "arrayobject",
                        "iteratoriterator", "splobjectstorage", "weakmap", "spldoublylinkedlist", "splqueue", "splstack", "splfixedarray", "splpriorityqueue")}
SAME = {"array_values", "array_filter", "array_reverse", "array_slice", "array_splice", "array_unique", "array_merge", "array_replace", "array_diff", "array_diff_key", "array_diff_assoc",
        "array_udiff", "array_intersect", "array_intersect_key", "array_uintersect", "array_pad", "array_merge_recursive", "iterator_to_array"}
ITEM = {"reset", "end", "current", "next", "prev", "array_pop", "array_shift", "array_find"}
CALLBACK = {"array_map": (0, 1), "array_filter": (1, 0), "usort": (1, 0), "uasort": (1, 0), "array_walk": (1, 0), "array_find": (1, 0), "array_any": (1, 0), "array_all": (1, 0)}
MAKERS = {"make", "get", "resolve", "app", "build"}


class _P:
    """타입 글 읽기."""

    def __init__(self, s):
        self.t, self.i = TOK.findall(s), 0

    def see(self, k=0):
        return self.t[self.i + k] if self.i + k < len(self.t) else ""

    def eat(self, w):
        if self.see() == w:
            self.i += 1
            return True
        return False

    def union(self):
        out = self.atom()
        while self.see() in ("|", "&") and self.see(1) not in ("", "...") and self.see(1)[0] != "$":
            self.i += 1
            out += self.atom()
        return tuple(dict.fromkeys(out))

    def seq(self, end):
        out = []
        while self.see() and not self.eat(end):
            n = self.i
            out.append(self.union())
            while self.see() and self.see() not in (",", end):        # 콜백 인자의 이름 · & · … · =
                self.i += 1
            self.eat(",")
            if self.i == n:
                self.i += 1
        return tuple(out)

    def shape(self):
        out, n = [], 0
        while self.see() and not self.eat("}"):
            k, at = self.see(), self.i
            if self.see(1) == ":" or self.see(1) == "?" and self.see(2) == ":":
                self.i += 2 if self.see(1) == ":" else 3
                k = k.strip("'\"").rsplit("\\", 1)[-1]
            else:
                k, n = str(n), n + 1
            out.append((k, self.union()))
            self.eat(",")
            if self.i == at:
                self.i += 1
        return (("h", tuple(out)),)

    def atom(self):
        t = self.see()
        self.i += 1
        if t == "?":
            return self.atom()
        if t == "(":
            o = self.union()
            if self.eat("is"):                                       # ($x is 무엇 ? A : B)
                self.eat("not")
                self.union()
                o = ()
                if self.eat("?"):
                    o = self.union()
                    if self.eat(":"):
                        o += self.union()
            self.eat(")")
        elif t[:1] == "\\":
            k = t[1:].lower()
            if "::" in k:
                o = ()
            elif self.see() == "(":
                o = self.func()
            else:
                o = (("c", k, self.seq(">") if self.eat("<") else ()),)
        elif t in ARRAYS:
            if self.eat("<"):
                a = self.seq(">")
                o = (("a", a[min(1, len(a) - 1)]),) if a and a[min(1, len(a) - 1)] else (("a", ()),)
            else:
                o = self.shape() if self.eat("{") else (("a", ()),)
        elif t in ("static", "self"):
            a = self.seq(">") if self.eat("<") else ()
            o = ((t, a) if a else (t,),)
        elif t in ("class-string", "interface-string"):
            a = self.seq(">") if self.eat("<") else ()
            o = (("k", a[0]),) if a else ()
        else:
            o = ()
            if self.eat("<"):
                self.seq(">")
            elif self.eat("{"):
                self.shape()
            elif t.endswith("callable") and self.see() == "(":
                o = self.func()
        while self.see() == "[":
            self.i += 1
            if self.eat("]"):
                o = (("a", o),)
            else:                                                    # T[K] — 모름
                self.seq("]")
                o = ()
        return o

    def func(self):
        self.i += 1
        a = self.seq(")")
        return (("f", a, self.union() if self.eat(":") else ()),)


@functools.lru_cache(maxsize=30000)
def parse(s):
    """타입 글 → 조각들."""
    return _P(s).union() if s else ()


def uniq(ts):
    return tuple(dict.fromkeys(ts))[:24]


def classes(t):
    return [a for a in t if a[0] == "c"]


def rich(t):
    """원소·인자까지 적힌 타입인가."""
    return any(a[0] in "hfk" or a[0] == "a" and a[1] or a[0] == "c" and a[2] for a in t)


MODEL = "illuminate\\database\\eloquent\\model"
BUILDER = "illuminate\\database\\eloquent\\builder"
RELATION = "illuminate\\database\\eloquent\\relations\\relation"


class Types:
    """Index 에 섞여 들어가는 타입 풀기 — cls·own·ups·fns 를 쓴다. self.memo 는 색인이 바뀔 때마다 비운다."""

    memo = {}

    def type_of(self, recv):
        """받는 쪽 식 → 클래스 열쇠들(모르면 [])."""
        if not recv:
            return []
        try:
            return list(dict.fromkeys(a[1] for a in classes(self.ev(recv))))
        except RecursionError:
            return []

    def magic(self, k, kind):
        """적혀 있지 않은 것도 받는 클래스인가 — __call · __get · @mixin."""
        ns = ("__call", "__callStatic") if kind == "m" else ("__get",) if kind == "p" else ()
        return any(self.find(k, "m", n) for n in ns) or any(c.get("mx") for x in [k] + self.ups(k) for c in self.cls.get(x, [])[:1])

    def behind(self, k):
        """적혀 있지 않은 부름이 넘어가는 클래스들 — @mixin · 파사드(__callStatic)의 @see."""
        out = [a[1] for a in self.mixins(k, ())]
        if self.find(k, "m", "__callStatic"):
            out += [s.lower() for c in self.cls.get(k, [])[:1] for s in c.get("se") or [] if s.lower() in self.cls]
        if self.is_model(k):                                         # User::where() → Builder → Query\\Builder
            out += [BUILDER] + [a[1] for a in self.mixins(BUILDER, ())]
        return [y for y in dict.fromkeys(out) if y != k]

    # ------------------------------------------------------ Laravel Eloquent — 이름 규칙으로만 이어지는 것
    def is_model(self, k):
        return BUILDER in self.cls and k != MODEL and MODEL in self.ups(k)

    def eloquent(self, atom, kind, name, args, d):
        """모델의 scope·관계 속성·접근자, 모델이 모르는 부름은 Builder<모델> 로."""
        _c, k, ar = atom
        if k == BUILDER:                                             # ->active() → 모델의 scopeActive
            ms = classes(ar[0]) if ar and kind == "R" else ()
            return (atom,) if any(self.find(m[1], "m", "scope" + name) for m in ms) else ()
        if not self.is_model(k):
            return ()
        if kind == "R":
            b = ("c", BUILDER, ((atom,),))
            if self.find(k, "m", "scope" + name):
                return (b,)
            return self.decl(b, "R", name, args, d + 1)
        if self.find(k, "m", name):                                  # $user->posts — 관계가 내는 것(TResult)
            out = ()
            for a in classes(self.decl(atom, "R", name, (), d + 1)):
                env = next((e for n, e in self.supers(a[1], a[2]) if n == RELATION), {})
                out += next((t for x, t in env.items() if x.rsplit("\\", 1)[-1] == "tresult"), ())
            return uniq(out)
        return self.decl(atom, "R", "get%sAttribute" % name.replace("_", ""), (), d + 1) if self.find(k, "m", "get%sAttribute" % name.replace("_", "")) else ()

    def elo_alias(self, k, name):
        """모델 메서드가 다른 모양으로 불리는 이름 — {글자: 어떻게}. rel: ->posts · scope: ->active() · attr: ->last_post."""
        if not self.is_model(k):
            return {}
        m = re.fullmatch(r"scope([A-Za-z_]\w*)", name, re.I)
        if m:
            return {m.group(1)[0].lower() + m.group(1)[1:]: "scope"}
        m = re.fullmatch(r"[gs]et(\w+)Attribute", name, re.I)
        if m:
            c = m.group(1)[0].lower() + m.group(1)[1:]
            return {c: "attr", re.sub(r"(.)(?=[A-Z])", r"\1_", c).lower(): "attr"}
        rel = any(a[1] == RELATION or RELATION in self.ups(a[1]) for a in classes(self.decl(("c", k, ()), "R", name)))
        return {name: "rel"} if rel else {}

    def elo_models(self, recv, how):
        """그 자리의 받는 쪽이 어느 모델인가 → (모델들, 다 알아냈나)."""
        out, sure = [], True
        for a in classes(self.ev(recv)) if recv else ():
            if self.is_model(a[1]):
                out.append(a[1])
                continue
            bs = [b for b in [a] + list(self.mixins(a[1], a[2])) if b[1] == BUILDER] if how == "scope" else []
            ms = [m[1] for b in bs for m in classes(b[2][0] if b[2] else ())]
            out += [m for m in ms if m != MODEL]
            if a[1] == MODEL or bs and not ms or MODEL in ms or not bs and (not self.known(a[1]) or self.magic(a[1], "m" if how == "scope" else "p")):
                sure = False
        return out, sure

    def elo_name(self, recv, kind, word):
        """->active() · $user->posts · ->last_post 에서 → 모델의 (클래스, 메서드)."""
        how = "scope" if kind == "m" else "rel"
        for k in self.elo_models(recv, how)[0] if kind in "mp" else ():
            for n in (("scope" + word,) if kind == "m" else (word, "get%sAttribute" % word.replace("_", ""), "set%sAttribute" % word.replace("_", ""))):
                r = self.find(k, "m", n)
                if r and any(w.lower() == word.lower() for w in self.elo_alias(k, r[1]["n"])):
                    return r
        return None

    # ------------------------------------------------------ 대입
    def sub(self, t, env, me=(), own=()):
        out = ()
        for a in t:
            k = a[0]
            if k == "c":
                out += env[a[1]] if a[1] in env else (("c", a[1], tuple(self.sub(x, env, me, own) for x in a[2])),) if a[2] else (a,)
            elif k in "ak":
                out += ((k, self.sub(a[1], env, me, own)),)
            elif k == "h":
                out += (("h", tuple((n, self.sub(x, env, me, own)) for n, x in a[1])),)
            elif k == "f":
                out += (("f", tuple(self.sub(x, env, me, own) for x in a[1]), self.sub(a[2], env, me, own)),)
            else:
                w = me if k == "static" else own
                out += tuple(("c", b[1], tuple(self.sub(x, env, me, own) for x in a[1])) for b in w) if len(a) > 1 else w
        return uniq(out)

    def supers(self, k, args=()):
        """자기와 위쪽 전부 — (열쇠, 템플릿 대입표). 가까운 것부터, ups() 와 같은 차례."""
        m = self.memo.get((k, args))
        if m is not None:
            return m
        out, q, seen = [], [(k, args)], {k}
        while q and len(out) < 300:
            n, ar = q.pop(0)
            c = (self.cls.get(n) or [None])[0]
            tp = ITER.get(n) or [(x[0].lstrip("\\").lower(), parse(x[1])) for x in (c or {}).get("tp") or []]
            ar = ar[:len(tp)]
            env = dict(tp)                                           # 안 정해진 템플릿은 of 뒤의 타입, 그것도 없으면 모름
            at = 1 if len(ar) == 1 and len(tp) == 2 and "key" in tp[0][0].rsplit("\\", 1)[-1] else 0   # Collection<값> 처럼 하나만 적으면 값
            env.update({x: b for (x, _), b in zip(tp[at:], ar) if b})
            out.append((n, env))
            if not c:
                continue
            gx = {a[1]: a[2] for s in c.get("gx") or [] for a in classes(parse(s))}
            for p in c["t"] + c["x"] + c["i"]:
                p = p.lower().lstrip("\\")
                if p not in seen:
                    seen.add(p)
                    q.append((p, tuple(self.sub(x, env) for x in gx[p]) if p in gx else ar if n in ITER and p in ITER else ()))
        self.memo[(k, args)] = out
        return out

    def mixins(self, k, args):
        for n, env in self.supers(k, args):
            for c in self.cls.get(n, [])[:1]:
                for s in c.get("mx") or []:
                    yield from classes(self.sub(parse(s), env))

    @staticmethod
    def pick(nat, doc):
        """적힌 타입과 문서 타입 — 문서가 더 자세하면 문서 쪽."""
        if not doc:
            return nat
        if not nat or rich(doc) or not classes(nat) or not classes(doc):
            return doc
        return uniq(doc + nat)

    def decl(self, atom, kind, name, args=(), d=0):
        """클래스 조각의 속성·메서드가 내는 타입."""
        _c, k, ar = atom
        me = (atom,)
        sup = self.supers(k, ar)
        hit, late = False, []
        for n, env in sup:
            r = self.own(n, "p" if kind == "P" else "m", name)
            if not r or n != k and r[1]["v"] == "private" and r[0]["k"] != "trait":
                continue
            hit, m = True, r[1]
            own = me if r[0]["k"] == "trait" else (("c", n, ()),)
            if kind == "P":
                t = self.sub(self.pick(parse(m.get("t") or ""), parse(m.get("dt") or "")), env, me, own)
            else:
                t = self.ret(m, env, me, own, args, d)
            if t:
                return t
            if kind == "R" and m.get("ri"):
                late.append((m, n))
        for m, n in late:                                            # 적힌 타입이 위에도 없으면 return 식으로
            t = self.infer(m, n, me)
            if t:
                return t
        for n, env in sup:                                           # @property · @method · 생성자에서 넣은 것
            for c in self.cls.get(n, [])[:1]:
                own = (("c", n, ()),)
                if kind == "P":
                    t = (c.get("dq") or {}).get(name)
                    t = [t] if t else (c.get("pt") or {}).get(name) or []
                else:
                    t = (c.get("dm") or {}).get(name.lower())
                    t = [t] if t else []
                t = self.sub(uniq(sum((parse(x) for x in t), ())), env, me, own)
                if t:
                    return t
        if not hit and d < 4:
            for a in self.mixins(k, ar):
                if a[1] != k:
                    t = self.decl(a, kind, name, args, d + 1)
                    if t:
                        return me if t == (a,) else t                # 섞인 것이 자기를 돌려주면 부른 쪽이 이어 받는다
            return self.eloquent(atom, kind, name, args, d)
        return ()

    def ret(self, m, env, me, own, args, d):
        """함수·메서드가 돌려주는 타입 — 인자에서 정해지는 템플릿까지."""
        env = self.bind(m, env, args)
        t = self.sub(self.pick(parse(m.get("r") or ""), parse(m.get("dr") or "")), env, me, own)
        if not classes(t) and m["n"].rsplit("\\", 1)[-1].lower() in MAKERS and args and args[0]:   # 컨테이너 — make(X::class)
            t = uniq(t + sum((a[1] for a in self.ev(args[0], d + 1) if a[0] == "k"), ()))
        return t

    def infer(self, m, where, me=()):
        """타입을 안 적은 함수 — 색인할 때 적어 둔 return 식들로. 서로 부르며 도는 것은 모름으로 끊는다."""
        k = ("ri", where, m["l"], m["c"], me)
        if k not in self.memo:
            self.memo[k] = ()
            put = lambda e: e if not isinstance(e, list) else ["=", me] if e == ["S"] else [put(x) for x in e]  # noqa: E731
            self.memo[k] = uniq(sum((self.ev(put(e)) for e in m["ri"]), ()))
        return self.memo[k]

    def bind(self, m, env, args):
        tp = m.get("tp")
        if not tp:
            return env
        env = dict(env)
        names = {x[0].lstrip("\\").lower(): x[1] for x in tp}
        got = {}
        for g, e in zip(m["g"], args):
            p = parse((m.get("dp") or {}).get(g[1]) or g[0] or "")
            if e and p:
                self.unify(p, self.ev(e), names, got)
        for n, b in names.items():
            env[n] = got.get(n) or parse(b)
        return env

    def unify(self, p, v, names, got, d=0):
        if d > 5 or not v:
            return
        ks = [a for a in v if a[0] == "k"]
        for a in p:
            if a[0] == "k":
                for b in ks:
                    self.unify(a[1], b[1], names, got, d + 1)
            elif a[0] == "c" and a[1] in names:
                w = tuple(b for b in v if b[0] != "k")
                if w:
                    got[a[1]] = uniq(got.get(a[1], ()) + w)
            elif a[0] == "a":
                self.unify(a[1], self.item(v), names, got, d + 1)
            elif a[0] == "f":
                self.unify(a[2], uniq(sum((b[2] for b in v if b[0] == "f"), ())), names, got, d + 1)
            elif a[0] == "c" and a[2]:
                for b in classes(v):
                    env = next((e for n, e in self.supers(b[1], b[2]) if n == a[1]), None)
                    c = (self.cls.get(a[1]) or [{}])[0]
                    tp = ITER.get(a[1]) or [(x[0].lstrip("\\").lower(), ()) for x in c.get("tp") or []]
                    for (n, _), x in zip(tp, a[2]) if env else ():
                        self.unify(x, env.get(n, ()), names, got, d + 1)

    def item(self, t, key=None):
        """배열·모음의 원소 타입."""
        out = ()
        for a in t:
            if a[0] == "a":
                out += a[1]
            elif a[0] == "h":
                hit = [x for n, x in a[1] if n == key]
                out += hit[0] if hit else sum((x for _, x in a[1]), ()) if key is None else ()
            elif a[0] == "c":
                r = next((e["tvalue"] for n, e in self.supers(a[1], a[2]) if n in ITER and e.get("tvalue")), ())
                for n in ("offsetGet", "current") if not r else ():
                    r = r or self.decl(a, "R", n, (), 3)
                if not r:
                    g = self.own(a[1], "m", "getIterator")
                    w = self.decl(a, "R", "getIterator", (), 3) if g else ()
                    r = self.item(w) if w and a not in w else ()
                out += r
        return uniq(out)

    # ------------------------------------------------------ 식
    def ev(self, e, d=0):
        if not e or d > 60:
            return ()
        k = e[0]
        if k == "C":
            n = e[1] if e[1][:1] == "@" else e[1].lower().lstrip("\\")
            return (("c", n, self.made(n, e[2:]) if len(e) > 2 else ()),) if n else ()
        if k == "V":
            return self.ev(e[1], d + 1)
        if k == "|":
            return uniq(sum((self.ev(x, d + 1) for x in e[1:]), ()))
        if k == "T":
            return tuple(a for a in self.pick(parse(e[1]), parse(e[2]) if len(e) > 2 else ()) if a[0] not in ("static", "self"))
        if k == "U":
            n = e[1] if e[1][:1] == "@" else e[1].lower()
            sup = {x: env for x, env in self.supers(n)}
            out = ()
            for p in (self.cls.get(n) or [{"x": []}])[0]["x"]:
                p = p.lower().lstrip("\\")
                c = (self.cls.get(p) or [{}])[0]
                out += (("c", p, tuple(sup.get(p, {}).get(x[0].lstrip("\\").lower(), ()) for x in c.get("tp") or [])),)
            return out
        if k in "PR":
            return uniq(sum((self.decl(a, k, e[2], e[3:]) for a in classes(self.ev(e[1], d + 1))), ()))
        if k == "Q":                                                 # 열거형의 하나
            return tuple(a for a in classes(self.ev(e[1], d + 1)) if (self.own(a[1], "q", e[2]) or (0, {}))[1].get("o"))
        if k == "=":
            return e[1]
        if k == "L":
            return (("f", (), self.ev(e[1], d + 1)),)
        if k == "X":
            return uniq(sum((a[2] for a in self.ev(e[1], d + 1) if a[0] == "f"), ()))
        if k == "K":
            return (("k", self.ev(e[1], d + 1)),)
        if k == "A":
            return (("a", self.ev(e[1], d + 1)),)
        if k == "H":
            return (("h", tuple((e[i], self.ev(e[i + 1], d + 1)) for i in range(1, len(e) - 1, 2))),)
        if k == "I":
            return self.item(self.ev(e[1], d + 1), e[2] if len(e) > 2 else None)
        if k == "F":
            return self.call(e[1], e[2:], d + 1)
        if k == "B":
            return self.param(e, d + 1)
        return ()

    def made(self, n, args):
        """new X(인자…) 의 템플릿 — 생성자 문서에서."""
        tp = (self.cls.get(n) or [{}])[0].get("tp")
        r = self.find(n, "m", "__construct") if tp else None
        if not r or self.key(r[0]) != n:
            return ()
        got, names = {}, {x[0].lstrip("\\").lower(): x[1] for x in tp}
        for g, e in zip(r[1]["g"], args):
            self.unify(parse((r[1].get("dp") or {}).get(g[1]) or g[0] or ""), self.ev(e) if e else (), names, got)
        return tuple(got.get(k, ()) for k in names) if got else ()

    def func(self, n):
        n = n.lower().lstrip("\\")
        v = self.fns.get(n) or self.fns.get(n.rsplit("\\", 1)[-1])
        return v[0] if v else None

    def call(self, name, args, d):
        n = name.lower().rsplit("\\", 1)[-1]
        a = self.ev(args[0], d) if args else ()
        if n in SAME:
            t = uniq(a + (self.ev(args[1], d) if n in ("array_merge", "array_replace") and len(args) > 1 else ()))
            return (("a", self.item(t)),) if n == "iterator_to_array" else t
        if n in ITEM:
            return self.item(a)
        if n == "array_map":
            return (("a", uniq(sum((b[2] for b in a if b[0] == "f"), ()))),)
        if n == "array_chunk":
            return (("a", a),)
        if n == "array_column":
            return ()
        m = self.func(name)
        return self.ret(m, {}, (), (), args, d) or (self.infer(m, m["file"]) if m.get("ri") else ()) if m else ()

    def param(self, e, d):
        """콜백 인자의 타입 — 부르는 쪽 문서의 callable(A, B) 에서."""
        _b, recv, name, ai, pi = e[:5]
        args = e[5:]
        n = name.lower().rsplit("\\", 1)[-1]
        if not recv:
            if n in CALLBACK:
                w = CALLBACK[n]
                at = 1 + pi if n == "array_map" else w[1]
                return self.item(self.ev(args[at], d)) if ai == w[0] and at < len(args) and (pi == 0 or n in ("array_map", "usort", "uasort")) else ()
            m = self.func(name)
            return self._cb(m, self.bind(m, {}, args), (), (), ai, pi) if m else ()
        out = ()
        for a in classes(self.ev(recv, d)):
            for c in [a] + list(self.mixins(a[1], a[2])):
                t = ()
                for k, env in self.supers(c[1], c[2]):
                    r = self.own(k, "m", name)
                    if r:
                        t = self._cb(r[1], self.bind(r[1], env, ()), (a,), (("c", k, ()),), ai, pi)
                        if t:
                            break
                if t:
                    out += t
                    break
        return uniq(out)

    def _cb(self, m, env, me, own, ai, pi):
        if ai >= len(m["g"]):
            return ()
        g = m["g"][ai]
        out = ()
        for a in self.sub(parse((m.get("dp") or {}).get(g[1]) or ""), env, me, own):
            if a[0] == "f" and pi < len(a[1]):
                out += a[1][pi]
        return out
