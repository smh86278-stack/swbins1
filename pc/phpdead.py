"""작업대 — 안 쓰는 PHP 코드 찾기 (12-16). 색인(phpindex)의 낱말 목록으로 거르고, 남은 것만 그 파일을 다시 읽어 확인한다.

「안 쓴다」 = 이름이 만든 자리 말고는 어디에도 안 나온다(글·주석·화면 틀·설정·JS 까지 본다). 이름이 같은 다른 것이 쓰이면 말하지 않는다 — 놓치는 쪽을 고른다.
  sure  private — 그 클래스 안에서 안 쓰면 쓸 데가 없다
  maybe 함수 · 메서드 · 클래스 — 이 폴더 밖에서 부르거나 이름을 이어 붙여 부르면 틀릴 수 있다
  look  부모·인터페이스가 프레임워크 것인 클래스 — 이름 없이 찾아 쓰는 일이 많다
  test  시험 코드에서만 쓴다
"""
import os
import re

import phpindex
from phpindex import BUILTIN, vendor

ALSO = (".html", ".htm", ".tpl", ".twig", ".latte", ".ctp", ".theme", ".install", ".skin", ".js", ".ts", ".vue", ".jsx", ".tsx", ".xml", ".yml", ".yaml", ".neon", ".json", ".ini", ".sql", ".conf", ".sh", ".txt", ".htaccess")
NOT = ("composer.lock", "package-lock.json")
WORD = re.compile(r"[A-Za-z_]\w+")
DECL = {"dm", "df", "dc", "dp", "dk", "d"}                     # 만든 자리 · 주석
TEST = re.compile(r"(^|/)(tests?|specs?)/|(Test|TestCase|Cest|Spec)\.php$", re.I)
WEB = re.compile(r"(^|/)(controllers?|migrations?|seeders?|seeds|factories)/", re.I)
CALLED = re.compile(r"^(__|test|scope[A-Z]|action[A-Z]|(get|set).+Attribute$|boot[A-Z]|initialize[A-Z]|(up|down|run|handle|boot|register|main|setUp|tearDown|definition|invoke)$)")
MARK = re.compile(r"#\[|@(Route|test|api|dataProvider|Given|When|Then|before|after|hook|ORM|Assert|usedBy|noinspection)\b", re.I)
KO = {"class": "클래스", "interface": "인터페이스", "trait": "트레이트", "enum": "enum"}
MAXN = 3000


def also(root):
    """PHP 가 아닌 글 파일 — (경로, 글). 이름이 적힐 만한 것만."""
    st, n = [root], 0
    while st and n < 8000:
        try:
            es = list(os.scandir(st.pop()))
        except OSError:
            continue
        for e in es:
            try:
                if e.is_dir(follow_symlinks=False):
                    if e.name not in phpindex.SKIP and e.name != "vendor":
                        st.append(e.path)
                elif e.name.lower().endswith(ALSO) and e.name not in NOT and ".min." not in e.name and e.stat().st_size <= 1_000_000:
                    n += 1
                    with open(e.path, "rb") as f:
                        b = f.read()
                    yield os.path.relpath(e.path, root).replace("\\", "/"), phpindex.utf8(b).decode("utf-8", "replace")
            except OSError:
                continue


def _also(root, want):
    """PHP 가 아닌 파일에 나오는 낱말 가운데 want 에 있는 것."""
    out = set()
    for _p, s in also(root):
        out |= {w.lower() for w in set(WORD.findall(s))} & want
    return out


def _above(ls, h):
    """머리 줄 위에 붙은 주석·속성의 첫 줄(1부터)과 그 글."""
    i = h - 1
    while i > 0:
        s = ls[i - 1].strip()
        if s.startswith((b"#[", b"//", b"*", b"/*")) or s.endswith(b"*/"):
            i -= 1
        else:
            break
    return i + 1, b"\n".join(ls[i:h]).decode("utf-8", "replace")


def find(x):
    """→ {items: [{g, kind, name, path, line, from, to}], files, more}"""
    fs = {f: d for f, (_, d) in x.f.items() if f != BUILTIN and not vendor(f)}
    made, c_ = {}, []                                          # 이름 → 만든 파일들 · 후보 (묶음, 종류, 이름, 파일, 줄, 끝 줄, 머리 줄, 클래스)
    add = lambda n, f: made.setdefault(n.lower(), set()).add(f)  # noqa: E731
    for f, d in fs.items():
        tst = bool(TEST.search(f))
        for m in d.get("fns") or []:
            n = m["n"].split("\\")[-1]
            add(n, f)
            if not tst and n != "__autoload":
                c_.append(("maybe", "함수", n, f, m, None))
        for c in d.get("cls") or []:
            n = c["n"].split("\\")[-1]
            if n:
                add(n, f)
            k, known = x.key(c), None
            for m in c["m"]:
                add(m["n"], f)
                if tst or m["n"].startswith("__") or m["n"].lower() == n.lower():      # 옛 생성자(클래스와 같은 이름)
                    continue
                if m["v"] == "private" and c["k"] != "trait":
                    c_.append(("sure", "private 메서드", m["n"], f, m, c))
                    continue
                if CALLED.match(m["n"]) or WEB.search(f) or re.search("Controller$", n) or not n:
                    continue
                if known is None:
                    known = x.known(k)
                if known and not any(x.own(u, "m", m["n"]) and x.cls[u][0]["file"] not in fs for u in x.ups(k)):
                    c_.append(("maybe", "메서드", m["n"], f, m, c))
            for kind, w in (("p", "private 속성"), ("q", "private 상수")):
                for m in c[kind]:
                    add(m["n"], f)
                    if m["v"] == "private" and c["k"] != "trait" and not tst and not (kind == "p" and m.get("o")):
                        c_.append(("sure", w, m["n"], f, m, c))
            if n and not tst and not WEB.search(f):
                lib = any(u not in x.cls or x.cls[u][0]["file"] not in fs for u in x.ups(k))
                c_.append(("look" if lib else "maybe", KO[c["k"]], n, f, c, None))
    want = {c[2].lower() for c in c_}
    at, heads, tails = {}, set(), set()                        # 낱말 → 나오는 파일들 · 'cfgm_' . $이름 · $이름 . '_handle' 로 부르는 앞머리·뒷머리
    for f, d in fs.items():
        ws = set((d.get("names") or "").split())
        heads |= {w for w in ws if w.endswith("_") and len(w) > 2}
        tails |= {w for w in ws if w[0] == "_" and len(w) > 4 and w not in made}
        for w in ws & want:
            at.setdefault(w, set()).add(f)
    also, heads, tails = _also(x.root, want), tuple(heads), tuple(tails)
    left, ask = [], {}
    for c in c_:
        n, f = c[2].lower(), c[3]
        if c[0] != "sure":
            if n in also or n.startswith(heads) or n.endswith(tails):
                continue
            out = at.get(n, set()) - made[n]
            if any(not TEST.search(o) for o in out):
                continue
            if out:
                c = ("test",) + c[1:]
        for o in [f] if c[0] == "sure" else made[n]:
            ask.setdefault(o, set()).add(n)
        left.append(c)
    used = {}                                                  # (파일, 이름) → 만든 자리 말고 쓰인 곳이 있나
    if ask:
        for f, os_ in x.occ(ask).items():
            for o in os_:
                n = o[3] and _name(o, ask[f], x, f)
                if n and o[0] not in DECL and o[0] != "v" and (o[6] or "").lower() != n:      # v: 같은 이름의 지역 변수 · 자기 자신만 부르는 것
                    w = o[0] == "p" and bool(re.match(r"\s*=[^=>]", _rest(o, x)))                # 넣기만 하는 자리
                    used[f, n] = used.get((f, n), True) and w
    items, text, dyn = [], {}, {}
    for g, kind, name, f, m, c in left:
        n = name.lower()
        wr = [used[o, n] for o in ([f] if g == "sure" else made[n]) if (o, n) in used]
        if wr and not (kind == "private 속성" and all(wr)):
            continue
        if f not in text:
            try:
                text[f] = x.lines(f)[0]
            except OSError:
                continue
        ls = text[f]
        if c is not None and g == "sure":                      # $this->$이름 · get_object_vars — 이름 없이 닿을 수 있다
            k = (f, c["l"])
            if k not in dyn:
                s = b"\n".join(ls[c["l"] - 1:c["e"]])
                dyn[k] = bool(re.search(rb"->\s*[${]|::\s*(\$\w+\s*\(|\{)", s)), bool(re.search(rb"get_object_vars|\(array\)|foreach\s*\(\s*\$this\s+as|compact\(|__get\b|JsonSerializable|serialize", s))
            if dyn[k][0] or dyn[k][1] and "속성" in kind:
                g = "maybe"
        a, top = _above(ls, m.get("h") or m["l"])
        if MARK.search(top) or b"#[" in ls[m["l"] - 1]:
            continue
        if wr:
            g, kind = "maybe", "private 속성 — 넣기만 하고 안 읽음"
        o = {"g": g, "kind": kind, "name": (c["n"].split("\\")[-1] + "::" if c is not None else "") + name, "path": f, "line": m["l"], "n": 1, "src": ls[m["l"] - 1].decode("utf-8", "replace").strip()[:200]}
        if "g" in m and "h" in m:
            o["n"] = m["e"] - m["h"] + 1
            h, e = ls[m["h"] - 1].strip(), ls[m["e"] - 1].strip()
            if _whole(h, e):
                o["from"], o["to"] = a, m["e"]
        elif "e" in m:
            o["n"] = m["e"] - m["l"] + 1
        items.append(o)
    items.sort(key=lambda o: (("sure", "maybe", "test", "look").index(o["g"]), o["path"], o["line"]))
    return {"items": items[:MAXN], "more": max(0, len(items) - MAXN), "files": len(fs), "lines": sum(o["n"] for o in items if o["g"] != "look")}


def _whole(h, e):
    """머리 줄이 선언으로 시작하고 끝 줄이 그것만으로 끝나면 — 줄째 지워도 되는 모양."""
    if not re.match(rb"(?i)(public|private|protected|static|final|abstract|function)\b", h):
        return False
    return e == b"}" or e == h and h.endswith((b"}", b";")) and h.count(b"function") == 1


def _name(o, ws, x, f):
    """그 자리의 글자 — occ 는 이름을 돌려주지 않아 줄에서 읽는다."""
    if f not in x.__dict__.setdefault("_dl", {}):
        x._dl.clear()
        x._dl[f] = [b.decode("utf-8", "replace").encode("utf-16-le") for b in x.lines(f)[0]]
    b = x._dl[f][o[1] - 1] if o[1] <= len(x._dl[f]) else b""
    w = b[(o[2] - 1) * 2:(o[2] - 1 + o[3]) * 2].decode("utf-16-le", "replace").lower().lstrip("$")
    return w if w in ws else next((n for n in ws if n == w.split("\\")[-1]), "")


def _rest(o, x):
    b = next(iter(x._dl.values()))[o[1] - 1]
    return b[(o[2] - 1 + o[3]) * 2:].decode("utf-16-le", "replace")
