# -*- coding: utf-8 -*-
"""작업대 — 문자열·화면에서 부르는 PHP 메서드 (12-16): Laravel 라우트 → 컨트롤러 · Livewire 화면 → 컴포넌트.

· Route::get('/x', [C::class, 'show']) · Route::controller(C::class)->group(… 'show' …) · Route::get('/x', C::class)(__invoke) · Route::resource('x', C::class)(빠진 동작)
· wire:click="save(1)" → 그 화면을 그리는 컴포넌트의 메서드 · wire:model="title" → public 속성
색인(phpindex)이 부모·트레이트까지 다 알 때만 「없다」 고 한다 — vendor 를 안 깔았으면 조용하다. __call 은 부르면 예외를 내는 틀(Laravel Controller·Livewire Component)의 것만 무시한다.
"""
import difflib
import glob
import os
import re

import phpsql

VERBS = {"get", "post", "put", "patch", "delete", "options", "any", "match", "fallback"}
RES = ("index", "create", "store", "show", "edit", "update", "destroy")
THROWS = ("illuminate\\routing\\controller", "livewire\\")
NOACT = {"model", "key", "id", "loading", "ignore", "offline", "dirty", "navigate", "current", "confirm", "transition", "stream", "snapshot", "effects", "show", "text", "cloak", "replace", "ref", "name", "bind", "island", "target", "slot", "class", "style"}
HOOKS = {"render", "mount", "boot", "booted", "hydrate", "dehydrate", "rendering", "rendered", "exception", "placeholder", "rules", "messages", "validationattributes", "listeners", "querystring"}
WIRE = re.compile(r"\bwire:([a-z][\w-]*)((?:[.:][\w.-]+)*)\s*=\s*(['\"])(.*?)\3", re.S)


def uses(ts):
    """→ (네임스페이스, {별칭: 온전한 이름})"""
    ns, al, d, i = "", {}, 0, 0
    while i < len(ts):
        k, x = ts[i][0], ts[i][1]
        if k == "op":
            d += (x == "{") - (x == "}")
        elif x.lower() == "namespace" and i + 1 < len(ts) and ts[i + 1][0] == "w":
            ns, i = ts[i + 1][1], i + 1
            if i + 1 < len(ts) and ts[i + 1][1] == "{":
                d -= 1
        elif x.lower() == "use" and d == 0 and i + 1 < len(ts) and ts[i + 1][0] == "w" and ts[i + 1][1].lower() not in ("function", "const"):
            i += 1
            pre = last = ""
            while i < len(ts) and ts[i][1] != ";":
                if ts[i][1] == "{":
                    pre = ts[i - 1][1].rstrip("\\") + "\\"
                elif ts[i][0] == "w" and ts[i][1].lower() != "as" and i + 1 < len(ts) and ts[i + 1][1] != "{":
                    if ts[i - 1][1].lower() == "as":
                        al[ts[i][1].lower()] = last
                    else:
                        last = (pre + ts[i][1]).lstrip("\\")
                        al[last.rsplit("\\", 1)[-1].lower()] = last
                i += 1
        i += 1
    return ns, al


def full(n, ns, al):
    if n.startswith("\\"):
        return n[1:]
    h, _, r = n.partition("\\")
    if h.lower() in al:
        return al[h.lower()] + ("\\" + r if r else "")
    return (ns + "\\" if ns else "") + n


def _close(ts, i):
    d = 0
    for j in range(i, len(ts)):
        if ts[j][0] == "op":
            d += (ts[j][1] in "([{") - (ts[j][1] in ")]}")
            if d == 0:
                return j
    return len(ts) - 1


class Seen:
    """한 파일의 결과 모으기 — links [(시작, 끝, 파일, 줄, 설명)] · probs [(시작, 끝, 말, 고칠 이름)]"""

    def __init__(self, ix):
        self.ix, self.links, self.probs = ix, [], []

    def key(self, n):
        k = n.lower()
        return k if k in self.ix.cls else ""

    def sure(self, k, kind):
        """없다고 말해도 되나."""
        if not self.ix.known(k):
            return False
        for m in (("__call", "__callStatic") if kind == "m" else ("__get", "__set")):
            r = self.ix.find(k, "m", m)
            if r and not self.ix.key(r[0]).startswith(THROWS):
                return False
        return not any(c.get("mx") and not self.ix.key(c).startswith(THROWS) for x in [k] + self.ix.ups(k) for c in self.ix.cls.get(x, [])[:1])

    def to(self, a, b, r, note=""):
        c, m = r
        self.links.append((a, b, c["file"], m["l"], "%s::%s%s — %s:%d%s" % (c["n"] or "컴포넌트", m["n"], "()" if "g" in m else "", c["file"], m["l"], note)))

    def names(self, k, kind):
        out = {}
        for x in [k] + self.ix.ups(k):
            for c in self.ix.cls.get(x, [])[:1]:
                for m in c[kind]:
                    if m["v"] == "public" and not m["n"].startswith("__"):
                        out.setdefault(m["n"], c)
        return out

    def check(self, a, b, ks, kind, name, what):
        """ks 가운데 하나라도 있으면 잇고, 모두 확실히 없을 때만 말한다."""
        rs = [self.ix.find(k, kind, name) for k in ks]
        ok = next((r for r in rs if r), None)
        if ok:
            if ok[1]["v"] != "public" and len(ks) == 1:
                self.probs.append((a, b, "%s::%s 은(는) %s(이)라 여기서 부를 수 없습니다" % (ok[0]["n"], ok[1]["n"], ok[1]["v"]), ""))
            self.to(a, b, ok)
        elif ks and all(self.sure(k, kind) for k in ks):
            near = difflib.get_close_matches(name, [n for k in ks for n in self.names(k, kind)], 1, 0.7)
            cn = self.ix.cls[ks[0]][0]["n"] or "이 컴포넌트"
            self.probs.append((a, b, "%s 에 없는 %s입니다: %s" % (cn.rsplit("\\", 1)[-1], what, name), near[0] if near else ""))


def routes(text, ix):
    s, ts = Seen(ix), phpsql.php_tokens(text)
    ns, al = uses(ts)
    n = len(ts)

    def cls(i):
        """ts[i] 가 X::class 면 클래스 열쇠(색인에 없으면 '')."""
        return s.key(full(ts[i][1], ns, al)) if i + 2 < n and ts[i][0] == "w" and ts[i + 1][1] == "::" and ts[i + 2][1] == "class" else None
    ctl = []                                                               # Route::controller(X::class)->…->group( 의 (시작, 끝, 클래스)
    for i in range(n - 3):
        if ts[i][1] == "controller" and ts[i + 1][1] == "(" and ts[i - 1][1] in ("::", "->"):
            k = cls(i + 2)
            j = _close(ts, i + 1) + 1
            while j + 2 < n and ts[j][1] == "->":
                e = _close(ts, j + 2) if ts[j + 2][1] == "(" else j + 1
                if ts[j + 1][1] == "group" and k:
                    ctl.append((j, e, k))
                j = e + 1
    for i in range(1, n - 2):
        w = ts[i][1]
        if ts[i][0] != "w" or ts[i + 1][1] != "(" or ts[i - 1][1] not in ("::", "->"):
            continue
        root = i - 2
        while root > 1 and ts[root][1] == ")":                             # Route::middleware(…)->get( 의 맨 앞
            d = 0
            while root > 0:
                d += (ts[root][1] == ")" and ts[root][0] == "op") - (ts[root][1] == "(" and ts[root][0] == "op")
                if d == 0:
                    break
                root -= 1
            root -= 3
        if root < 0 or ts[root][1].rsplit("\\", 1)[-1] != "Route":
            continue
        e = _close(ts, i + 1)
        if w in VERBS:
            args, d, a = [], 0, i + 2
            for j in range(i + 2, e + 1):
                if ts[j][0] == "op":
                    if d == 0 and (ts[j][1] == "," or j == e):
                        args.append((a, j))
                        a = j + 1
                    d += (ts[j][1] in "([{") - (ts[j][1] in ")]}")
            at = {"match": 2, "fallback": 0}.get(w, 1)
            if len(args) <= at:
                continue
            a, b = args[at]
            if ts[a][1] == "[" and b - a >= 7 and ts[a + 4][1] == "," and ts[a + 5][0] == "str" and not ts[a + 5][3]:
                k, t = cls(a + 1), ts[a + 5]
                if k:
                    s.check(t[2], t[2] + len(t[1]), [k], "m", t[1], "메서드")
            elif b - a == 3 and cls(a):
                t, u = ts[a], ts[a + 2]
                s.check(t[2], u[2] + 5, [cls(a)], "m", "__invoke", "메서드")
            elif b - a == 1 and ts[a][0] == "str" and not ts[a][3] and re.fullmatch(r"\w+", ts[a][1]):
                k = next((c for x, y, c in reversed(ctl) if x < i < y), "")
                if k:
                    s.check(ts[a][2], ts[a][2] + len(ts[a][1]), [k], "m", ts[a][1], "메서드")
        elif w in ("resource", "apiResource", "singleton", "apiSingleton") and ts[i + 2][0] == "str" and ts[i + 3][1] == "," and cls(i + 4):
            k = cls(i + 4)
            acts = [x for x in RES if not (w.startswith("api") and x in ("create", "edit")) and not ("ingleton" in w and x not in ("show", "edit", "update"))]
            opt, j = {}, e + 1
            for q in range(i + 7, e):                                      # 셋째 인자 ['only' => […]]
                if ts[q][0] == "str" and ts[q][1] in ("only", "except") and q + 2 < e and ts[q + 1][1] == "=>":
                    opt[ts[q][1]] = ts[q + 2:_close(ts, q + 2) + 1] if ts[q + 2][1] == "[" else [ts[q + 2]]
            while j + 2 < n and ts[j][1] == "->" and ts[j + 2][1] == "(":
                q = _close(ts, j + 2)
                opt[ts[j + 1][1]] = ts[j + 3:q]
                j = q + 1
            if "creatable" in opt:
                acts += ["create", "store", "destroy"]
            if "destroyable" in opt:
                acts.append("destroy")
            dyn = False
            for o in ("only", "except"):
                if o in opt:
                    dyn = dyn or any(t[0] == "w" for t in opt[o])
                    got = {t[1] for t in opt[o] if t[0] == "str"}
                    acts = [x for x in acts if (x in got) == (o == "only")]
            t, u = ts[i + 4], ts[i + 6]
            s.links.append((t[2], u[2] + 5, ix.cls[k][0]["file"], ix.cls[k][0]["l"], "%s — %s" % (ix.cls[k][0]["n"], ", ".join(acts))))
            if not dyn and s.sure(k, "m"):
                miss = [x for x in acts if not (ix.find(k, "m", x) or (0, {"v": ""}))[1]["v"] == "public"]
                if miss:
                    s.probs.append((t[2], u[2] + 5, "%s 에 없는 동작입니다: %s — 만들거나 ->only([…]) 로 줄이세요" % (ix.cls[k][0]["n"].rsplit("\\", 1)[-1], ", ".join(miss)), ""))
    return s


# ---------------------------------------------------------------- Livewire
class Live:
    """화면 파일 → 컴포넌트 클래스들. 파일이 바뀌면 다시."""

    def __init__(self):
        self.c = {}

    def comps(self, root, ix):
        fs = [p for d in ("app/Livewire", "app/Http/Livewire") for p in glob.glob(os.path.join(glob.escape(os.path.join(root, *d.split("/"))), "**", "*.php"), recursive=True)]
        sig = []
        for p in fs:
            try:
                sig.append((p, os.stat(p).st_mtime_ns))
            except OSError:
                pass
        old = self.c.get(root)
        if old and old[0] == sig and old[1] == ix.gen:
            return old[2]
        out = {}
        for p, _m in sig:
            rel = os.path.relpath(p, root).replace("\\", "/")
            ks = [ix.key(c) for c in ((ix.f.get(rel) or [0, {}])[1].get("cls") or []) if c["n"]]
            if not ks:
                continue
            try:
                with open(p, encoding="utf-8", errors="replace") as f:
                    s = f.read()
            except OSError:
                continue
            vs = re.findall(r"\bview\(\s*['\"]([\w./:-]+)['\"]", s)
            if not vs:
                part = re.sub(r"^app/(?:Http/)?Livewire/|\.php$", "", rel).split("/")
                vs = ["livewire." + ".".join(re.sub(r"(?<!^)(?=[A-Z])", "-", x).lower() for x in part)]
            for v in vs:
                out.setdefault(v.replace("/", "."), []).append(ks[0])
        self.c[root] = (sig, ix.gen, out)
        return out

    def of(self, root, ix, path):
        """화면 파일의 컴포넌트 열쇠들 — 클래스 파일 · 한 파일짜리(new class extends Component) · 폴더짜리(foo/foo.php)."""
        near = [path, re.sub(r"\.blade\.php$", ".php", path)]
        for f in near:
            for c in (ix.f.get(f) or [0, {}])[1].get("cls") or []:
                if not c["n"] and any("livewire" in p.lower() for p in c["x"]):
                    return [ix.key(c)]
        m = re.match(r"resources/views/(.+)\.blade\.php$", path)
        return list(dict.fromkeys(self.comps(root, ix).get(m.group(1).replace("/", "."), []))) if m else []


def wires(text, ix, ks):
    s = Seen(ix)
    for m in WIRE.finditer(text):
        a, v = m.start(4), m.group(4)
        if m.group(1) == "model":
            q = re.match(r"\s*([A-Za-z_]\w*)\s*(?=[.\s]|$)", v)
            if q:
                s.check(a + q.start(1), a + q.end(1), ks, "p", q.group(1), "public 속성")
        elif m.group(1) not in NOACT:
            q = re.match(r"\s*(?:await\s+)?([A-Za-z_]\w*)\s*(\(|;|$)", v)
            if q and q.group(1) not in ("true", "false", "return", "if", "let", "const"):
                s.check(a + q.start(1), a + q.end(1), ks, "m", q.group(1), "메서드")
    return s


def scan(root, path, text, ix, live):
    """→ {links: [[시작, 끝, 파일, 줄, 설명]], probs: [[시작, 끝, 말, 고칠 이름]]} — 자리는 UTF-16."""
    s = None
    if path.lower().endswith(".blade.php"):
        if "wire:" in text:
            ks = live.of(root, ix, path)
            s = wires(text, ix, ks) if ks else None
    elif "Route::" in text:
        s = routes(text, ix)
    if not s:
        return {"links": [], "probs": []}
    u = phpsql._U16(text)
    return {"links": [[u.out(x[0]), u.out(x[1])] + list(x[2:]) for x in s.links], "probs": [[u.out(x[0]), u.out(x[1])] + list(x[2:]) for x in s.probs[:300]]}


def complete(root, path, text, off, ix, live):
    """wire:click=" 안이면 메서드, wire:model=" 안이면 public 속성 → {from, to, list} 또는 None."""
    u = phpsql._U16(text)
    o = u.inn(off)
    m = re.search(r"\bwire:([a-z][\w-]*)(?:[.:][\w.-]+)*\s*=\s*['\"](\w*)$", text[max(0, o - 200):o])
    ks = live.of(root, ix, path) if m and path.lower().endswith(".blade.php") and (m.group(1) == "model" or m.group(1) not in NOACT) else []
    if not ks:
        return None
    kind, s, out = "p" if m.group(1) == "model" else "m", Seen(ix), []
    for n, c in s.names(ks[0], kind).items():
        own = not ix.key(c).startswith(THROWS)
        if own and n.lower() not in HOOKS and not re.match(r"(?:updated|updating|hydrate|dehydrate|boot|mount)[A-Z]", n):
            out.append({"l": n, "d": (c["n"] or "이 컴포넌트").rsplit("\\", 1)[-1]})
    e = re.match(r"\w*", text[o:]).end()
    return {"from": u.out(o - len(m.group(2))), "to": u.out(o + e), "list": out}
