"""작업대 의존성 그래프 (12-15 4차 ⑬) — PHP·JS/TS·파이썬 파일이 서로 무엇을 쓰는지 읽어 폴더끼리의 그림·순환·계층 규칙 위반·바꿨을 때 영향을 본다.

받을 것 없이 글만 읽는다(코드를 돌리지 않음). PHP 는 use·new·X::·extends·implements·instanceof·require/include(글자로 적힌 경로),
JS/TS 는 import·require·export from 의 상대 경로, 파이썬은 import. 동적 호출(new $x, include $f)은 알 수 없다.
계층 규칙: 작업 폴더의 .claude/layers.json — {"layers": {"화면": ["src/Controller/**"], …}, "allow": {"화면": ["서비스"], …}}
"""
import fnmatch
import json
import os
import posixpath
import re
import time

RULES = ".claude/layers.json"
SKIP = {".git", "node_modules", "vendor", "__pycache__", ".venv", "venv", ".idea", ".vs", "dist", "build", ".next", "target", "storage", "cache", "coverage"}
PHP, JS, PY = (".php", ".inc"), (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".vue"), (".py",)
MAXF, MAXB, MAXT = 20000, 1024 * 1024, 40
BUILTIN = {"self", "static", "parent", "class", "function", "fn", "array", "string", "int", "float", "bool", "null"}


def files_of(root):
    out, t0 = [], time.time()
    for d, ds, fs in os.walk(root):
        ds[:] = sorted(x for x in ds if x not in SKIP and not os.path.islink(os.path.join(d, x)))
        for f in sorted(fs):
            if f.lower().endswith(PHP + JS + PY) and not f.lower().endswith((".min.js", ".d.ts")):
                p = os.path.join(d, f)
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                if st.st_size <= MAXB:
                    out.append((os.path.relpath(p, root).replace("\\", "/"), p, (st.st_mtime_ns, st.st_size)))
        if len(out) >= MAXF or time.time() - t0 > MAXT:
            return out[:MAXF], True
    return out, False


def _text(p):
    with open(p, "rb") as f:
        b = f.read()
    try:
        return b.decode("utf-8-sig")
    except UnicodeDecodeError:
        return b.decode("cp949", "replace")


PHP_TOK = re.compile(r"/\*.*?\*/|//[^\n]*|#(?!\[)[^\n]*|<<<\s*['\"]?(\w+)['\"]?\n.*?\n\s*\1\b|'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"", re.S)


def _blank(m):
    return re.sub(r"[^\n]", " ", m.group(0))


def scan_php(src):
    """→ {defs:[이름], refs:[(이름, 줄)], inc:[(경로 글, 줄)]}. 이름은 네임스페이스까지 푼 것(소문자 아님)."""
    inc = []
    nocom = PHP_TOK.sub(lambda m: m.group(0) if m.group(0)[0] in "'\"" else _blank(m), src)
    for m in re.finditer(r"\b(?:require|include)(?:_once)?\b([^;]{1,400});", nocom):
        ss = re.findall(r"'([^']*)'|\"([^\"$]*)\"", m.group(1))
        s = "".join(a or b for a, b in ss)
        up = re.search(r"dirname\(\s*(?:__FILE__|__DIR__)\s*(?:,\s*(\d))?", m.group(1))
        if s.lower().endswith(PHP):
            here = bool(re.search(r"__DIR__|__FILE__", m.group(1)))
            n = 0
            if up:
                n = int(up.group(1) or 1) - (1 if "__FILE__" in up.group(0) else 0)
            inc.append(((("./" + "../" * n) if here else "") + s.lstrip("/"), src.count("\n", 0, m.start()) + 1))
    t = PHP_TOK.sub(_blank, src)
    ns = re.search(r"(?:^|[\s;>])namespace\s+([\w\\]+)\s*[;{]", t)
    ns = ns.group(1) if ns else ""
    cls = re.search(r"\b(?:class|interface|trait|enum)\s+[A-Za-z_]\w*", t)
    head = t[:cls.start()] if cls else t
    use = {}
    refs = []
    line = lambda i: src.count("\n", 0, i) + 1  # noqa: E731
    for m in re.finditer(r"(?:^|[;}>\s])use\s+(?!function\b|const\b)([\w\\]+(?:\s+as\s+\w+)?(?:\s*\\?\s*\{[^}]*\})?(?:\s*,\s*[\w\\]+(?:\s+as\s+\w+)?)*)\s*;", head):
        body = m.group(1)
        g = re.match(r"([\w\\]+?)\\?\s*\{([^}]*)\}", body)
        items = [g.group(1).rstrip("\\") + "\\" + x.strip() for x in g.group(2).split(",") if x.strip()] if g else [x.strip() for x in body.split(",")]
        for it in items:
            a = re.split(r"\s+as\s+", it)
            fqn = a[0].strip("\\ ")
            use[(a[1] if len(a) > 1 else fqn.split("\\")[-1]).lower()] = fqn
            refs.append((fqn, line(m.start(1))))

    def full(n):
        if n.startswith("\\"):
            return n[1:]
        h, _, rest = n.partition("\\")
        if h.lower() in use:
            return use[h.lower()] + ("\\" + rest if rest else "")
        return ns + "\\" + n if ns else n
    defs = [(ns + "\\" if ns else "") + m.group(1) for m in re.finditer(r"(?<![:\w$>])(?:class|interface|trait|enum)\s+([A-Za-z_]\w*)\s*(?=[\s{:])", t)]
    names = [(m.group(1), m.start()) for m in re.finditer(r"\b(?:new|instanceof)\s+(\\?[A-Za-z_][\w\\]*)", t)]
    names += [(m.group(1), m.start()) for m in re.finditer(r"(?<![\w$\\>])(\\?[A-Za-z_][\w\\]*)\s*::", t)]
    for m in re.finditer(r"\b(?:extends|implements)\s+([\w\\,\s]+?)(?=\{|\bimplements\b)", t):
        names += [(x.strip(), m.start()) for x in m.group(1).split(",") if x.strip()]
    if cls:
        for m in re.finditer(r"(?:^|[;{}])\s*use\s+([\w\\,\s]+?)\s*[;{]", t[cls.start():]):
            names += [(x.strip(), cls.start() + m.start(1)) for x in m.group(1).split(",") if x.strip()]
    for n, i in names:
        if n.lower() not in BUILTIN:
            refs.append((full(n), line(i)))
    return {"defs": defs, "refs": refs, "inc": inc}


def scan_js(src):
    t = re.sub(r"/\*.*?\*/|(?<![:'\"\w])//[^\n]*", _blank, src, flags=re.S)
    out = []
    for m in re.finditer(r"(?:\bfrom\s*|\bimport\s*\(?\s*|\brequire\s*\(\s*)(['\"])(\.{1,2}/[^'\"]+|@/[^'\"]+|\.{1,2})\1", t):
        out.append((m.group(2), t.count("\n", 0, m.start()) + 1))
    return {"imp": out}


def scan_py(src):
    out = []
    for m in re.finditer(r"^[ \t]*(?:from[ \t]+(\.*[\w.]*)[ \t]+import[ \t]+(\([^)]*\)|[^\n#]+)|import[ \t]+([\w., \t]+))", src, re.M):
        ln = src.count("\n", 0, m.start()) + 1
        if m.group(3):
            out += [(x.split(" as ")[0].strip(), "", ln) for x in m.group(3).split(",") if x.strip()]
        else:
            for x in m.group(2).strip("()").split(","):
                x = x.split(" as ")[0].strip()
                if x:
                    out.append((m.group(1), x, ln))
    return {"py": out}


class Graph:
    """작업 폴더마다 파일별 읽은 결과를 기억 — 바뀐 파일만 다시 읽는다."""

    def __init__(self):
        self.cache = {}

    def build(self, root):
        fs, cut = files_of(root)
        old, new = self.cache.get(root) or {}, {}
        for rel, p, sig in fs:
            c = old.get(rel)
            if not c or c[0] != sig:
                try:
                    s, low = _text(p), rel.lower()
                    c = (sig, scan_php(s) if low.endswith(PHP) else scan_js(s) if low.endswith(JS) else scan_py(s))
                except OSError:
                    continue
            new[rel] = c
        self.cache[root] = new
        return link({k: v[1] for k, v in new.items()}), cut


def link(data):
    """파일별 읽은 것 → {파일: {쓰는 파일: 줄}}."""
    cls, base, edges = {}, {}, {f: {} for f in data}
    for f, d in data.items():
        base.setdefault(f.rsplit("/", 1)[-1].lower(), []).append(f)
        for n in d.get("defs") or []:
            cls.setdefault(n.lower(), []).append(f)
    low = {f.lower(): f for f in data}

    def add(a, b, ln):
        if b and b != a:
            edges[a].setdefault(b, ln)

    def path(f, p):
        d = posixpath.dirname(f)
        for c in ((posixpath.join(d, p),) if p.startswith("./") else (posixpath.join(d, p), p)):
            x = low.get(posixpath.normpath(c).lower())
            if x:
                return x
        tail = "/" + posixpath.normpath(p).lstrip("./").lower()        # 상수·include_path 로 앞이 가려진 것 — 하나뿐일 때만
        m = [x for x in base.get(tail.rsplit("/", 1)[-1], []) if ("/" + x.lower()).endswith(tail)]
        return m[0] if len(m) == 1 else None
    for f, d in data.items():
        for n, ln in d.get("refs") or []:
            t = cls.get(n.lower()) or []
            if len(t) == 1:                                            # 같은 이름이 여럿이면 어느 것인지 몰라 잇지 않는다
                add(f, t[0], ln)
        for p, ln in d.get("inc") or []:
            add(f, path(f, p), ln)
        for p, ln in d.get("imp") or []:
            b = "src/" + p[2:] if p.startswith("@/") else posixpath.join(posixpath.dirname(f), p)
            b = posixpath.normpath(b).lower()
            for c in [b] + [b + e for e in JS] + [b + "/index" + e for e in JS] + ([b[:-3] + ".ts", b[:-3] + ".tsx"] if b.endswith(".js") else []):
                if c in low:
                    add(f, low[c], ln)
                    break
        for mod, name, ln in d.get("py") or []:
            dots = len(mod) - len(mod.lstrip("."))
            ps = mod.lstrip(".").replace(".", "/")
            here = posixpath.dirname(f)
            if dots:
                for _ in range(dots - 1):
                    here = posixpath.dirname(here)
                bs = [posixpath.join(here, ps)]
            else:
                bs = [ps, posixpath.join(here, ps)]
            for b in bs:
                hit = next((low[c] for c in [(posixpath.join(b, name) + ".py").lower() if name else "", (b + ".py").lower(), posixpath.join(b, "__init__.py").lower()] if c in low), None)
                if hit:
                    add(f, hit, ln)
                    break
    return edges


def sccs(edges):
    """서로 도는 묶음(둘 이상) — 큰 것부터. 재귀 없이."""
    idx, low, on, st, out, n = {}, {}, set(), [], [], 0
    for s in edges:
        if s in idx:
            continue
        work = [(s, iter(edges[s]))]
        idx[s] = low[s] = n
        n += 1
        st.append(s)
        on.add(s)
        while work:
            v, it = work[-1]
            for w in it:
                if w not in edges:
                    continue
                if w not in idx:
                    idx[w] = low[w] = n
                    n += 1
                    st.append(w)
                    on.add(w)
                    work.append((w, iter(edges[w])))
                    break
                if w in on:
                    low[v] = min(low[v], idx[w])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[v])
                if low[v] == idx[v]:
                    c = []
                    while True:
                        w = st.pop()
                        on.discard(w)
                        c.append(w)
                        if w == v:
                            break
                    if len(c) > 1:
                        out.append(sorted(c))
    return sorted(out, key=lambda c: (-len(c), c))


def ring(edges, comp):
    """묶음 안의 가장 짧은 고리 하나 — 어디를 끊을지 보이게."""
    cs, best = set(comp), None
    for s in comp[:60]:
        prev, q = {s: None}, [s]
        for v in q:
            hit = False
            for w in edges[v]:
                if w == s:
                    p = [v]
                    while prev[p[-1]] is not None:
                        p.append(prev[p[-1]])
                    p = p[::-1] + [s]
                    best = p if not best or len(p) < len(best) else best
                    hit = True
                    break
                if w in cs and w not in prev:
                    prev[w] = v
                    q.append(w)
            if hit:
                break
        if best and len(best) == 3:
            break
    return [{"from": a, "to": b, "line": edges[a][b]} for a, b in zip(best or [], (best or [])[1:])]


def group(f, depth):
    p = f.split("/")[:-1]
    return "/".join(p[:depth]) or "(맨 위)"


def rules(root):
    """→ (규칙 또는 None, 오류 글)."""
    try:
        with open(os.path.join(root, *RULES.split("/")), encoding="utf-8-sig") as f:
            v = json.load(f)
    except FileNotFoundError:
        return None, ""
    except (OSError, ValueError) as e:
        return None, "%s 를 읽지 못했습니다: %s" % (RULES, e)
    ls, al = (v.get("layers"), v.get("allow")) if isinstance(v, dict) else (None, None)
    if not isinstance(ls, dict) or not isinstance(al, dict) or not all(isinstance(x, list) for x in list(ls.values()) + list(al.values())):
        return None, RULES + " 모양이 다릅니다 — {\"layers\": {이름: [경로]}, \"allow\": {이름: [쓸 수 있는 이름]}}"
    bad = [x for a, b in al.items() for x in [a] + b if x not in ls]
    return ({"layers": ls, "allow": al}, "") if not bad else (None, "layers 에 없는 이름: " + ", ".join(map(str, bad)))


def layer(r, f):
    for n, ps in r["layers"].items():
        for p in ps:
            p = str(p)
            if fnmatch.fnmatchcase(f, p.replace("**", "*")) or f.startswith(p.rstrip("*/") + "/") and p.endswith(("/", "/**")):
                return n
    return ""


def violations(r, edges):
    out, lay = [], {f: layer(r, f) for f in edges}
    for a, ts in edges.items():
        for b, ln in ts.items():
            x, y = lay[a], lay.get(b, "")
            if x and y and x != y and y not in r["allow"].get(x, []):
                out.append({"from": a, "to": b, "line": ln, "a": x, "b": y})
    return sorted(out, key=lambda v: (v["a"], v["b"], v["from"]))


def summary(root, edges, cut, depth=2):
    gs, ge, used = {}, {}, {f: 0 for f in edges}
    for f in edges:
        gs.setdefault(group(f, depth), {"files": 0, "out": 0, "in": 0})["files"] += 1
    for a, ts in edges.items():
        ga = group(a, depth)
        for b in ts:
            used[b] += 1
            gb = group(b, depth)
            if gb != ga:
                ge[(ga, gb)] = ge.get((ga, gb), 0) + 1
    for (a, b), n in ge.items():
        gs[a]["out"] += n
        gs[b]["in"] += n
    cyc = sccs(edges)
    adj = {g: {} for g in gs}
    for a, b in ge:
        adj[a][b] = 1
    r, err = rules(root)
    vio = violations(r, edges) if r else []
    return {"files": len(edges), "links": sum(map(len, edges.values())), "cut": cut, "depth": depth,
            "groups": [dict(v, name=g) for g, v in sorted(gs.items(), key=lambda x: -(x[1]["in"] + x[1]["out"]))][:60], "gmore": max(0, len(gs) - 60),
            "gedges": [[a, b, n] for (a, b), n in sorted(ge.items(), key=lambda x: -x[1])][:1500],
            "gcycles": sccs(adj), "cycles": [{"files": c[:60], "n": len(c), "ring": ring(edges, c)} for c in cyc[:60]], "ncycles": len(cyc),
            "top": [[f, n, len(edges[f])] for f, n in sorted(used.items(), key=lambda x: (-x[1], x[0]))[:30] if n],
            "rules": bool(r), "ruleerr": err, "vio": vio[:500], "nvio": len(vio)}


def pair(edges, a, b, depth):
    """폴더 a 가 폴더 b 를 쓰는 자리."""
    return [{"from": f, "to": t, "line": ln} for f, ts in sorted(edges.items()) if group(f, depth) == a for t, ln in sorted(ts.items()) if group(t, depth) == b][:500]


def inside(edges, g, depth):
    back = {}
    for a, ts in edges.items():
        for b in ts:
            back[b] = back.get(b, 0) + 1
    return [[f, back.get(f, 0), len(ts)] for f, ts in sorted(edges.items()) if group(f, depth) == g][:1000]


def impact(edges, starts):
    """이 파일들을 바꾸면 영향받을 수 있는 파일 — 거리순 [{path, d, via}] (via: 어느 파일을 거쳐)."""
    back = {}
    for a, ts in edges.items():
        for b in ts:
            back.setdefault(b, []).append(a)
    seen, q = {s: (0, "") for s in starts if s in edges}, [s for s in starts if s in edges]
    for v in q:
        for w in sorted(back.get(v, [])):
            if w not in seen:
                seen[w] = (seen[v][0] + 1, v)
                q.append(w)
    return [{"path": f, "d": seen[f][0], "via": seen[f][1], "test": bool(re.search(r"(^|/)tests?/|test[_.]|_test\.|Test\.php$|\.(spec|test)\.", f))} for f in q if seen[f][0]]


def make_rules(root, edges):
    """견본 — 지금 폴더(두 단계)로 층을, 지금 쓰는 방향을 허용으로 적어 둔다(여기서 줄여 나가게)."""
    p = os.path.join(root, *RULES.split("/"))
    if not os.path.exists(p):
        gs, al = {}, {}
        for a in edges:
            g = group(a, 2)
            if g != "(맨 위)":
                gs.setdefault(g, [g + "/**"])
                al.setdefault(g, set())
        for a, ts in edges.items():
            g = group(a, 2)
            if g in al:
                al[g] |= {group(b, 2) for b in ts} - {g, "(맨 위)"}
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            json.dump({"layers": dict(sorted(gs.items(), key=lambda x: -len(x[0]))), "allow": {k: sorted(v) for k, v in sorted(al.items())}}, f, ensure_ascii=False, indent=2)
            f.write("\n")
    return RULES
