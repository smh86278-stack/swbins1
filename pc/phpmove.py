"""작업대 PHP — 클래스를 다른 네임스페이스로 옮기기 · 테스트로 가기·만들기 (12-16). 색인(phpindex)으로 찾고, 바꿀 자리만 돌려준다(쓰기는 화면이 보여 준 뒤).

옮기기: composer.json 의 psr-4 로 새 파일 자리를 정하고, use 줄(묶음 use 도)·온전한 이름·문서 주석·문자열·설정 파일(yaml·neon·xml·json…)의 옛 이름을 새 이름으로,
같은 네임스페이스라 use 없이 쓰던 곳에는 use 를 더한다. 옮긴 파일 안에서도 옛 이웃에 use 를 더한다.
"""
import json
import os
import re

import phpdead
import phpindex
import refactor
from phpindex import BUILTIN, low, vendor

PRIM = {"self", "static", "parent", "true", "false", "null", "int", "float", "string", "bool", "array", "void", "mixed", "never", "object", "iterable", "callable", "__halt_compiler"}
NAME = re.compile(r"^[A-Za-z_\x80-￿][\w\x80-￿]*$")


# ---------------------------------------------------------------- composer psr-4
def psr4(root, path=""):
    """가까운 composer.json 의 psr-4 → [(앞머리 「App\\」, 폴더 「src/」, 개발용?)] — 긴 앞머리부터."""
    d = path.rsplit("/", 1)[0] if "/" in path else ""
    while True:
        try:
            with open(os.path.join(root, d, "composer.json"), encoding="utf-8-sig") as f:
                c = json.load(f)
            out = []
            for k in ("autoload", "autoload-dev"):
                for p, v in ((c.get(k) or {}).get("psr-4") or {}).items():
                    for q in v if isinstance(v, list) else [v]:
                        q = os.path.normpath(os.path.join(d, str(q))).replace("\\", "/").strip("/")
                        out.append((p, "" if q == "." else q + "/", k == "autoload-dev"))
            if out:
                return sorted(out, key=lambda t: (-len(t[0]), t[2]))
        except (OSError, ValueError, AttributeError, TypeError):
            pass
        if not d:
            return []
        d = d.rsplit("/", 1)[0] if "/" in d else ""


def to_path(maps, full):
    for p, d, _dev in maps:
        if low(full).startswith(low(p)):
            return d + full[len(p):].replace("\\", "/") + ".php"
    return ""


def to_name(maps, path):
    for p, d, _dev in sorted(maps, key=lambda t: -len(t[1])):
        if path.lower().startswith(d.lower()):
            return p + path[len(d):].rsplit(".", 1)[0].replace("/", "\\")
    return ""


# ---------------------------------------------------------------- 옮기기
class _Edits:
    def __init__(self, x):
        self.x, self.ls, self.out, self.seen = x, {}, [], set()

    def lines(self, f):
        if f not in self.ls:
            self.ls[f] = [b.decode("utf-8", "replace").rstrip("\r") for b in self.x.lines(f)[0]]
        return self.ls[f]

    def add(self, g, f, line, a, b, text):
        """a·b: 줄 안의 글자 자리(0부터) → 편집기 칸."""
        s = self.lines(f)[line - 1]
        u = lambda i: len(s[:i].encode("utf-16-le")) // 2  # noqa: E731
        k = (f, line, a, b)
        if k not in self.seen:
            self.seen.add(k)
            self.out.append({"g": g, "path": f, "line": line, "col": u(a) + 1, "len": u(b) - u(a), "text": text})


def _at(s, col):
    """편집기 칸(1부터) → 글자 자리."""
    return len(s.encode("utf-16-le")[:(col - 1) * 2].decode("utf-16-le", "replace"))


def _anchor(E, x, f):
    """use 줄을 넣을 자리 (줄, 앞에 붙일 글) — 마지막 use · namespace · declare · <?php 줄 끝. 없으면 None."""
    ls, d = E.lines(f), x.f[f][1]
    ends = [c["l"] for c in d.get("cls") or []] + [m["h"] for m in d.get("fns") or []]
    top, best = min(ends) - 1 if ends else len(ls), None
    i = 0
    while i < min(top, len(ls)):
        s = ls[i]
        if re.match(r"\s*use\s+(function\s+|const\s+)?[\\\w]", s, re.I):
            while ";" not in ls[i] and i + 1 < len(ls):
                i += 1
            best = (i + 1, "\n")
        elif re.match(r"\s*(<\?php\s+)?namespace\s+[\w\\]+\s*;", s, re.I) or re.match(r"\s*declare\s*\(.*\)\s*;", s) and not best:
            best = (i + 1, "\n\n")
        i += 1
    if not best and ls and re.match(r"<\?php\s*$", ls[0]):
        best = (1, "\n\n")
    return best


def plan(x, sym_cls, target):
    """→ {old, new, edits, move, notes} · target 이 비었으면 {old} 만."""
    c = x.get(sym_cls)
    if not c or not c["n"]:
        raise ValueError("클래스 이름 위나 클래스 안에서 불러 주세요")
    f, old = c["file"], c["n"]
    if f == BUILTIN or vendor(f):
        raise ValueError("vendor·PHP 내장 클래스는 옮기지 않습니다")
    maps = psr4(x.root, f)
    if not target:
        return {"old": old, "path": f}
    ns, n = old.rpartition("\\")[0], old.rpartition("\\")[2]
    t = target.strip().strip("\\/")
    if "/" in t or t.lower().endswith(".php"):
        new = to_name(maps, t if t.lower().endswith(".php") else t + "/" + n + ".php")
        if not new:
            raise ValueError("composer.json 의 psr-4 에 그 폴더가 없습니다 — 네임스페이스로 적어 주세요(예: App\\Domain\\%s)" % n)
    else:
        new = re.sub(r"\\+", r"\\", t)
    ns2, n2 = new.rpartition("\\")[0], new.rpartition("\\")[2]
    if low(n2) != low(n):
        ns2, new = new, new + "\\" + n                         # 네임스페이스만 적었다
    if not ns2 or not all(NAME.match(p) for p in new.split("\\")):
        raise ValueError("네임스페이스가 이상합니다: " + new)
    if low(new) == low(old):
        raise ValueError("지금과 같은 이름입니다")
    if x.get(new):
        raise ValueError("이미 있는 클래스입니다 — %s (%s)" % (new, x.get(new)["file"]))
    d = x.f[f][1]
    if len([k for k in d["cls"] if k["n"]]) > 1 or d.get("fns"):
        raise ValueError("이 파일에는 다른 클래스나 함수도 있습니다 — 먼저 「다른 파일로 옮기기」(F6)로 %s 만 떼어 내세요" % n)
    E, notes = _Edits(x), []
    src = "\n".join(E.lines(f))
    info = refactor._php_file(refactor.Text(src))              # 중괄호 namespace 는 여기서 거절된다
    ln = next((i for i, s in enumerate(E.lines(f)) if re.match(r"\s*(<\?php\s+)?namespace\s+[\w\\]+\s*;", s, re.I)), -1)
    need = _needs(x, info, src, ns, n)
    if ns:
        m = re.search(r"(namespace\s+)([\w\\]+)", E.lines(f)[ln], re.I)
        E.add("sure", f, ln + 1, m.start(2), m.end(2), ns2)
    else:
        a = _anchor(E, x, f)
        head = 1 if E.lines(f) and re.match(r"<\?php\s*$", E.lines(f)[0]) else 0
        if not head:
            raise ValueError("파일이 <?php 줄로 시작하지 않아 네임스페이스를 넣지 못합니다")
        while head < len(E.lines(f)) and re.match(r"\s*(declare\s*\(.*\)\s*;|$)", E.lines(f)[head]) and a:
            head += 1
        while head > 1 and not E.lines(f)[head - 1].strip():
            head -= 1
        e = len(E.lines(f)[head - 1])
        use = "".join("\n" + u for u in need) if not any(re.match(r"\s*use\s", s, re.I) for s in E.lines(f)[head:c["l"] - 1]) else ""
        E.add("sure", f, head, e, e, "\n\nnamespace %s;%s" % (ns2, "\n" + use if use else ""))
        need = [] if use else need
    if need:
        a = _anchor(E, x, f)
        e = len(E.lines(f)[a[0] - 1])
        E.add("sure", f, a[0], e, e, a[1] + "\n".join(need))
    nsrx = re.compile(r"(?<![\w\\])(\\{0,2})" + r"(\\{1,2})".join(re.escape(p) for p in ns.split("\\")) + r"(\\{1,2})$", re.I) if ns else None
    for g, os_ in x.occ([n]).items():
        if vendor(g):
            continue
        _file(x, E, g, os_, f, (old, new, ns, ns2, n), nsrx, notes)
    _others(x, E, ns, ns2, n)
    to = to_path(maps, new)
    if to and os.path.exists(os.path.join(x.root, to)) and low(to) != low(f):
        raise ValueError("이미 있는 파일입니다 — " + to)
    if not to:
        notes.append("composer.json 의 psr-4 에 %s 자리가 없어 파일은 옮기지 않습니다(이름만 바꿈)" % ns2)
    elif not to_path(maps, old) or low(to_path(maps, old)) != low(f):
        notes.append("지금 파일 자리가 psr-4 규칙과 달랐습니다 — 새 자리는 규칙대로 " + to)
    if re.search(r"__DIR__|__FILE__|\b(include|require)(_once)?\b", src) and to and os.path.dirname(to) != os.path.dirname(f):
        notes.append("이 파일이 __DIR__·include 를 씁니다 — 옮긴 자리에서 길이 맞는지 보세요")
    try:
        with open(os.path.join(x.root, "vendor", "composer", "autoload_classmap.php"), encoding="utf-8", errors="replace") as h:
            if low(old).replace("\\", "\\\\") in h.read().lower():
                notes.append("클래스 지도를 쓰고 있어 옮긴 뒤 composer dump-autoload 를 돌려야 합니다")
    except OSError:
        pass
    E.out.sort(key=lambda e: (e["path"] != f, e["path"], e["line"], e["col"]))
    return {"old": old, "new": new, "path": f, "edits": E.out, "move": to if to and to != f else "", "notes": notes}


def _needs(x, info, src, ns, n):
    """옮긴 파일에 새로 필요한 use 줄 — 옛 네임스페이스라 그냥 쓰던 이웃."""
    al = {u["alias"].lower() for u in info["uses"] if u["kind"] == "class"}
    fal = {u["alias"].lower() for u in info["uses"] if u["kind"] != "class"}
    pre, out = ns + "\\" if ns else "", set()
    refs = refactor._php_refs(info, 0, len(src), info["skip"])
    docs = [w for s in re.findall(r"^\s*(?:/\*)?\*.*@.*$", src, re.M) for w in re.findall(r"(?<![\\\w$@-])([A-Za-z_]\w*)(?![\w\\])", s)]
    cons = {low(k["n"]) for _s, d in x.f.values() for k in d.get("cons") or []} if ns else set()
    for nm, call in refs + [(w, None) for w in docs]:
        h = nm.split("\\")[0]
        if nm.startswith("\\") or h.lower() in al or h.lower() in PRIM or low(nm) == low(n):
            continue
        if low(pre + nm) in x.cls and (not call or "\\" in nm):
            real = x.cls[low(pre + nm)][0]["n"][len(pre):].split("\\")[0]
            if call is not None or real == h:                  # 주석의 token 은 낱말일 뿐, Token 이 클래스
                out.add("use %s%s;" % (pre, real))
        elif call and ns and h.lower() not in fal and low(pre + nm) in x.fns:
            out.add("use function %s%s;" % (pre, h))
        elif not call and ns and h.lower() not in fal and low(pre + nm) in cons:
            out.add("use const %s%s;" % (pre, h))
    return sorted(out, key=lambda s: (s.count(" "), s.lower()))


def _file(x, E, g, os_, me, names, nsrx, notes):
    """한 파일의 자리들."""
    old, new, ns, ns2, n = names
    ls, bare, has = E.lines(g), [], False
    own = (x.f[g][1].get("ns") or "").lower()
    for o in os_:
        k, line, recv = o[0], o[1], o[4] or ""
        if line > len(ls):
            continue
        s = ls[line - 1]
        a = _at(s, o[2])
        b = _at(s, o[2] + o[3])
        pre = re.search(r"[\w\\\x80-￿]*$", s[:a]).group(0)
        if k == "s":
            m = nsrx.search(s[:a]) if nsrx else None
            if m:
                sep = m.group(m.lastindex)
                st = m.start() + len(m.group(1))
                E.add("str", g, line, st, a, ns2.replace("\\", sep) + sep)
            continue
        if k == "d" and ns and low(pre.strip("\\")) == low(ns):     # 주석엔 앞의 \\ 없이도 온전한 이름을 적는다
            E.add("doc", g, line, a - len(pre), a, pre[:len(pre) - len(pre.lstrip("\\"))] + ns2 + "\\")
            continue
        if k not in ("u", "c", "d") or low(recv) != low(old):
            continue
        if k == "u":
            if re.match(r"\s*use\s+(function|const)\s", s, re.I):
                continue
            has = True
            if low(pre.strip("\\")) == low(ns):
                E.add("sure", g, line, a - len(pre), a, ns2 + "\\")
            else:                                              # use App\{A, B}; — 묶음에서 빼고 따로 한 줄
                i = line
                while i > 0 and not re.match(r"\s*use\s", ls[i - 1], re.I):
                    i -= 1
                if not i:
                    notes.append("%s:%d 묶음 use 는 직접 고쳐 주세요" % (g, line))
                    continue
                m = re.match(r"\s+as\s+\w+", s[b:], re.I)
                e = b + (m.end() if m else 0)
                st, rest = a - len(pre), re.match(r"\s*,[ \t]*", s[e:])
                if rest:
                    e2 = e + rest.end()
                else:
                    e2 = e
                    q = re.search(r",\s*$", s[:st])
                    st = q.start() if q else st
                E.add("sure", g, line, st, e2, "")
                E.add("sure", g, i, 0, 0, "use %s%s;\n" % (new, m.group(0) if m else ""))
        elif pre:
            E.add("sure" if k == "c" else "doc", g, line, a - len(pre), a, "\\" + ns2 + "\\")
        elif k == "c" or "@" in s:
            bare.append((line, a, b, k))
    if g == me or not bare or own == low(ns2):
        return
    if not has and own == low(ns):                             # use 없이 이웃으로 쓰던 곳
        # 별칭으로 들어온 것이 아니라면 use 한 줄
        at = _anchor(E, x, g)
        if at:
            e = len(ls[at[0] - 1])
            E.add("sure", g, at[0], e, e, at[1] + "use %s;" % new)
        else:
            for line, a, b, k in bare:
                E.add("sure" if k == "c" else "doc", g, line, a, b, "\\" + new)


def _others(x, E, ns, ns2, n):
    """PHP 가 아닌 파일(설정·화면 틀)에 온전히 적힌 이름."""
    if not ns:
        return
    rx = re.compile((r"(?<![\w])" + r"(\\{1,2})".join(re.escape(p) for p in ns.split("\\")) + r"(\\{1,2})(?=" + re.escape(n) + r"(?!\w))"), re.I)
    for rel, text in phpdead.also(x.root):
        if n.lower() not in text.lower():
            continue
        E.ls[rel] = [s.rstrip("\r") for s in text.split("\n")]
        for i, s in enumerate(E.ls[rel]):
            for m in rx.finditer(s):
                sep = m.group(m.lastindex)
                E.add("str", rel, i + 1, m.start(), m.end(), ns2.replace("\\", sep) + sep)


# ---------------------------------------------------------------- 테스트로 가기 · 만들기
def _cls(x, d):
    s = x.encl(str(d.get("path") or ""), int(d.get("line") or 0), True)
    c = x.get(s["cls"]) if s else None
    if not c:
        cs = [k for k in (x.f.get(str(d.get("path") or "")) or [0, {}])[1].get("cls") or [] if k["n"]]
        c = cs[0] if cs else None
    if not c or not c["n"]:
        raise ValueError("클래스가 있는 파일에서 불러 주세요")
    return c


def test_of(x, d):
    """→ {me, test: 지금 파일이 시험인가, list: 갈 곳, use: 이 클래스를 쓰는 시험들, make: 새로 만들 파일}"""
    c = _cls(x, d)
    n, f = c["n"].split("\\")[-1], c["file"]
    if phpdead.TEST.search(f):
        b = re.sub(r"(Integration|Unit|Feature|Functional)?(Test|TestCase|Cest|Spec)$", "", n)
        hit = [k for ks in x.cls.values() for k in ks[:1] if k["n"].split("\\")[-1].lower() in (b.lower(), re.sub("Test$", "", n).lower()) and k is not c and not vendor(k["file"]) and k["file"] != BUILTIN]
        return {"me": n, "test": True, "list": [x.place(k) for k in sorted(hit, key=lambda k: -_near(k["file"], f))], "use": [], "make": ""}
    names, rx = [], re.compile(re.escape(n) + r"(Integration|Unit|Feature|Functional)?(Test|TestCase|Cest|Spec)$", re.I)
    for ks in x.cls.values():
        for k in ks[:1]:
            if rx.fullmatch(k["n"].split("\\")[-1]) and not vendor(k["file"]):
                names.append(k)
    got = {k["file"] for k in names}
    uses = [g for g, v in x.f.items() if g not in got and g != f and not vendor(g) and phpdead.TEST.search(g) and " %s " % n.lower() in (v[1].get("names") or "")]
    names.sort(key=lambda k: -_near(k["file"], f))
    return {"me": n, "test": False, "list": [x.place(k) for k in names], "use": sorted(uses)[:100], "make": "" if c["k"] == "interface" else _spot(x, c)[0]}


def _near(a, b):
    return len(set(a.lower().split("/")) & set(b.lower().split("/")))


def _spot(x, c):
    """새 시험 파일 자리와 네임스페이스."""
    maps, n, f = psr4(x.root, c["file"]), c["n"].split("\\")[-1], c["file"]
    rel = next((c["n"][len(p):] for p, _d, dev in maps if not dev and p and low(c["n"]).startswith(low(p))), c["n"] if maps else n)
    sub = rel.replace("\\", "/").rpartition("/")[0]
    dev = next(((p, d) for p, d, v in maps if v and re.search(r"(^|/)tests?/", d, re.I)), None) or next(((p, d) for p, d, v in maps if v), None)
    tests = [g for g in x.f if phpdead.TEST.search(g) and not vendor(g)]
    base = dev[1] if dev else next((t + "/" for t in ("tests", "test", "Tests") if os.path.isdir(os.path.join(x.root, t))), "tests/")
    for u in ("Unit/", "unit/"):
        if os.path.isdir(os.path.join(x.root, base + u)) or any(g.startswith(base + u) for g in tests):
            base2, uns = base + u, u.strip("/")
            break
    else:
        base2, uns = base, ""
    path = base2 + (sub + "/" if sub else "") + n + "Test.php"
    ns = (dev[0].rstrip("\\") + ("\\" + uns if uns else "") + ("\\" + sub.replace("/", "\\") if sub else "")).strip("\\") if dev else ""
    return path, ns, f


def test_new(x, d):
    """→ {path, text} — 공개 메서드마다 빈 시험 하나. 쓰기는 화면이."""
    c = _cls(x, d)
    path, ns, _f = _spot(x, c)
    if os.path.exists(os.path.join(x.root, path)):
        raise ValueError("이미 있는 파일입니다 — " + path)
    n = c["n"].split("\\")[-1]
    ms = [m for m in c["m"] if m["v"] == "public" and not m["n"].startswith("__")]
    ctor = x.find(x.key(c), "m", "__construct")
    easy = c["k"] == "class" and not c["a"] and (not ctor or ctor[1]["v"] == "public" and all(p[2] is not None or p[4] for p in ctor[1]["g"]))
    try:
        with open(os.path.join(x.root, "composer.json"), encoding="utf-8-sig") as h:
            cj = h.read()
    except OSError:
        cj = ""
    full = "\\" not in c["n"] and not ns
    use = [] if full else ["use %s;" % c["n"]]
    head = "<?php\n\n" + ("namespace %s;\n\n" % ns if ns else "")
    if "pestphp/pest" in cj:
        body = "\n".join("test('%s', function () {\n%s})->todo();\n" % (m["n"], "    $it = new %s();\n" % n if easy and not m["s"] else "") for m in ms) or "test('%s', function () {\n})->todo();\n" % n
        return {"path": path, "text": head + "\n".join(use) + ("\n\n" if use else "") + body}
    old = "phpunit_framework_testcase" in x.cls and "phpunit\\framework\\testcase" not in x.cls
    near = [k for ks in x.cls.values() for k in ks[:1] if k["n"].lower().endswith("test") and k["x"] and not vendor(k["file"]) and phpdead.TEST.search(k["file"])]
    void = not near or sum(m["r"] == "void" for k in near for m in k["m"]) * 2 >= sum(len(k["m"]) for k in near)
    strict = "declare(strict_types=1);\n\n" if near and all(_strict(x, k["file"]) for k in near[:5]) else ""
    if not old:
        use.append("use PHPUnit\\Framework\\TestCase;")
    out = [head.replace("<?php\n\n", "<?php\n\n" + strict, 1) + "\n".join(sorted(use, key=str.lower)) + ("\n\n" if use else "") + "class %sTest extends %s\n{" % (n, "PHPUnit_Framework_TestCase" if old else "TestCase")]
    seen = []
    for m in ms or [{"n": "works", "s": 1}]:
        t = "test" + m["n"][:1].upper() + m["n"][1:]
        if t.lower() in seen:
            continue
        seen.append(t.lower())
        mk = "        $it = new %s();\n\n" % n if easy and not m["s"] else ""
        out.append("    public function %s()%s\n    {\n%s        $this->markTestIncomplete();\n    }\n" % (t, ": void" if void and not old else "", mk))
    return {"path": path, "text": out[0] + "\n" + "\n".join(out[1:]).rstrip("\n") + "\n}\n"}


def _strict(x, f):
    try:
        return b"strict_types=1" in b"\n".join(x.lines(f)[0][:15])
    except OSError:
        return False
