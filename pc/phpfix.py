# -*- coding: utf-8 -*-
"""작업대 PHP 고치기(12-15 「PHP 깊이」) — Alt+Enter 에 나오는 것과 코드 만들기, 부르는 자리의 인자 이름. 색인은 phpindex.py.

무료 언어 서버는 「구현이 빠졌다·없는 메서드다·안 쓰는 use 다」 까지 알려 주고 고쳐 주지는 않는다 — 그 고침을 여기서 만든다.
파일을 쓰지 않는다: 고칠 자리(edits)만 돌려주고 화면이 편집기에 넣는다(Ctrl+Z 로 되돌림).
"""
import base64
import re

import phpindex
from phpindex import BUILTIN, low, short

PRIM = {"self", "static", "parent", "array", "string", "int", "float", "bool", "false", "true", "null", "void", "never", "mixed", "object", "iterable", "callable"}
MAGIC = re.compile(r"^__", re.I)
WORD = r"[A-Za-z_\x80-\uffff][\w\x80-\uffff]*"


class Doc:
    """지금 편집기의 글 하나 — 구조·use·넣을 use 모음."""

    def __init__(self, x, path, text):
        self.x, self.path, self.text = x, path, str(text or "").replace("\r\n", "\n")
        r = phpindex._run([{"s": base64.b64encode(self.text.encode("utf-8")).decode(), "u": 1}], x.store)[0]
        if not isinstance(r, dict) or "err" in r:
            raise ValueError("PHP 글을 읽지 못했습니다")
        self.r, self.ns, self.uses = r, r["ns"], r.get("uses") or []
        self.L = self.text.split("\n")
        self.alias = {u[2].lower(): u[1] for u in self.uses if u[0] == "c"}
        self.new = []                                          # 더 넣을 use

    def cls_at(self, line):
        best = None
        for c in self.r["cls"]:
            if c["l"] <= line <= max(c["e"], c["l"]) and (not best or c["l"] >= best["l"]):
                best = c
        return best

    def ups(self, c):
        out = []
        for p in c["t"] + c["x"] + c["i"]:
            for k in [low(p)] + self.x.ups(low(p)):
                if k not in out:
                    out.append(k)
        return out

    def known(self, c):
        return all(k in self.x.cls for k in self.ups(c))

    # ------------------------------------------------------ 이름 쓰기
    def name(self, full):
        """전체 이름 → 이 파일에서 쓸 짧은 이름. 필요하면 use 를 더한다(이름이 겹치면 \\전체)."""
        full = full.lstrip("\\")
        if full.lower() in PRIM:
            return full
        for a, f in list(self.alias.items()):
            if f.lower() == full.lower():
                return next((u[2] for u in self.uses if u[2].lower() == a), full.split("\\")[-1])
        s, ns = full.split("\\")[-1], full.rpartition("\\")[0]
        taken = s.lower() in self.alias or any(c["n"].split("\\")[-1].lower() == s.lower() and c["n"].lower() != full.lower() for c in self.r["cls"] if c["n"])
        if ns.lower() == self.ns.lower():
            return "\\" + full if s.lower() in self.alias else s
        if not ns:
            return "\\" + full                                 # 맨 바깥 클래스(\DateTime)는 use 없이
        if taken:
            return "\\" + full
        self.alias[s.lower()] = full
        self.new.append(full)
        self.uses.append(["c", full, s, 0, 0, 0, 0])
        return s

    def typ(self, t, owner):
        t = re.sub(r"\bself\b", lambda _m: "\\" + owner["n"] if owner["k"] != "trait" else "self", t or "")
        return re.sub(r"\\[A-Za-z_\x80-\uffff][\w\\\x80-\uffff]*", lambda m: self.name(m.group(0)), t)

    def dflt(self, v, owner):
        """기본값 글 — 원래 파일의 이름을 이 파일에 맞게."""
        if owner["file"] == BUILTIN:
            return v if not re.match(r"^[A-Z_]+$", v) or not self.ns else v
        src = None

        def go(m):
            nonlocal src
            n = m.group(1)
            if n.lower() in PRIM:
                return m.group(0)
            if src is None:
                ls, enc = self.x.lines(owner["file"])
                src = Doc(self.x, owner["file"], b"\n".join(ls).decode(enc, "replace"))
            return self.name(resolve(n, src.ns, src.alias)) + "::"
        return re.sub(r"(\\?%s(?:\\%s)*)::" % (WORD, WORD), go, v)

    def use_edits(self):
        """모아 둔 use 를 넣는 자리 — 있는 use 들이 정렬돼 있으면 그 순서에, 아니면 맨 끝에."""
        if not self.new:
            return []
        old = [u for u in self.uses if u[3] and u[0] == "c"]
        out = []
        for full in sorted(set(self.new), key=str.lower):
            line = "use %s;\n" % full
            if old:
                # 묶음 use({ … })는 한 문장이라 그 머리 줄로 센다
                ks = [u[1].lower() for u in old]
                at = next((u for u in old if u[1].lower() > full.lower()), None) if ks == sorted(ks) else None
                if at:
                    n = at[5]
                else:
                    n = self.stmt_end(max(u[5] for u in self.uses if u[3] and u[5])) + 1
                out.append(ins(n, line))
            else:
                n, pre = self.head()
                out.append(ins(n, pre + line + ("\n" if not pre or self.L[n - 1:n] != [""] else "")))
        if not old and len(out) > 1:                           # 처음 넣는 use 여럿은 한 덩어리로
            n = out[0]["line"]
            blank = "" if self.L[n - 1:n] == [""] else "\n"
            out = [ins(n, self.head()[1] + "".join("use %s;\n" % f for f in sorted(set(self.new), key=str.lower)) + blank)]
        one = []                                               # 같은 줄에 들어갈 것은 한 덩어리로(편집기가 순서를 바꾸지 않게)
        for e in out:
            if one and one[-1]["line"] == e["line"]:
                one[-1]["text"] += e["text"]
            else:
                one.append(e)
        return one

    def stmt_end(self, line):
        while line < len(self.L) and ";" not in self.L[line - 1]:
            line += 1
        return line

    def head(self):
        """use 가 하나도 없을 때 넣을 (줄, 앞에 붙일 글) — namespace·declare·<?php 다음."""
        at = 0
        for i, s in enumerate(self.L[:60], 1):
            if re.match(r"\s*(<\?php|declare\s*\(|namespace\s)", s):
                at = i
                if re.match(r"\s*namespace\s", s):
                    break
        return at + 1, "\n"

    # ------------------------------------------------------ 메서드 글
    def indent(self, c):
        ms = [m["h"] for m in c["m"]] + [p["l"] for p in c["p"] if not p["o"]]
        if ms:
            return re.match(r"[ \t]*", self.L[min(ms) - 1]).group(0) or "    "
        return (re.match(r"[ \t]*", self.L[c["l"] - 1]).group(0)) + ("\t" if re.search(r"^\t", self.text, re.M) else "    ")

    def sigtext(self, m, owner):
        ps = []
        for g in m["g"]:
            t = self.typ(g[0], owner)
            ps.append("%s%s%s$%s%s" % (t + " " if t else "", "&" if g[3] else "", "..." if g[4] else "", g[1], " = " + self.dflt(g[2], owner) if g[2] is not None else ""))
        r = self.typ(m["r"], owner)
        return "%s%sfunction %s%s(%s)%s" % (m["v"] + " ", "static " if m["s"] else "", "&" if m.get("rf") else "", m["n"], ", ".join(ps), ": " + r if r else "")

    def body(self, m, over):
        if over:
            call = "parent::%s(%s);" % (m["n"], ", ".join(("..." if g[4] else "") + "$" + g[1] for g in m["g"]))
            return call if m["r"] in ("void", "never") or m["n"].lower() == "__construct" else "return " + call
        return "// TODO: %s() 구현" % m["n"]

    def method(self, c, m, owner, over):
        a = self.indent(c)
        one = a * 2 if a.strip(" ") == "" and len(a) <= 4 or a == "\t" else a + "    "
        return "%s%s\n%s{\n%s%s\n%s}\n" % (a, self.sigtext(m, owner), a, one, self.body(m, over), a)

    def add(self, c, blocks, after=0):
        """클래스 끝(또는 after 줄 다음)에 덩어리들을 — 앞뒤 빈 줄은 하나로."""
        txt = "\n".join(blocks)
        if after:
            return [ins(after + 1, "\n" + txt)]
        e = c["e"]
        s = self.L[e - 1]
        col = len(s) - len(s.rstrip()) and len(s.rstrip()) or len(s)
        if s.strip() == "}":
            prev = self.L[e - 2].strip() if e > 1 else ""
            return [ins(e, ("" if prev in ("{", "") else "\n") + txt)]
        i = s.rfind("}", 0, col)                               # class X {} 처럼 한 줄
        return [{"line": e, "col": u16(s[:i]) + 1, "endLine": e, "endCol": u16(s[:i]) + 1, "text": "\n" + txt}]


def u16(s):
    return len(s.encode("utf-16-le")) // 2


def ins(line, text):
    return {"line": line, "col": 1, "endLine": line, "endCol": 1, "text": text}


def resolve(n, ns, alias):
    if n.startswith("\\"):
        return n[1:]
    h, _, rest = n.partition("\\")
    if h.lower() in alias:
        return alias[h.lower()] + ("\\" + rest if rest else "")
    return (ns + "\\" if ns else "") + n


def missing(d, c):
    """아직 구현 안 한 추상 메서드 [(클래스, 메서드)]."""
    if c["k"] == "interface" or c["k"] == "trait" or c["a"]:
        return []
    have, need = {m["n"].lower() for m in c["m"]}, {}
    ks = d.ups(c)
    for k in ks:
        for u in d.x.cls.get(k, [])[:1]:
            if u["k"] != "interface":
                have |= {m["n"].lower() for m in u["m"] if not m["a"]}
    for k in ks:
        for u in d.x.cls.get(k, [])[:1]:
            if c["k"] == "enum" and u["n"] in ("UnitEnum", "BackedEnum"):
                continue
            for m in u["m"]:
                if (m["a"] or u["k"] == "interface") and m["n"].lower() not in have:
                    need.setdefault(m["n"].lower(), (u, m))
    return list(need.values())


def overridable(d, c):
    have, out = {m["n"].lower() for m in c["m"]}, {}
    for k in d.ups(c):
        for u in d.x.cls.get(k, [])[:1]:
            for m in u["m"]:
                n = m["n"].lower()
                if n not in have and n not in out and not m["f"] and (m["v"] != "private" or u["k"] == "trait"):
                    out[n] = (u, m)
    return list(out.values())


def unused(d):
    """안 쓰는 use — 글자로 본다(주석의 타입도 쓰는 것으로 친다)."""
    ls = list(d.L)
    for u in d.uses:
        for i in range(u[5], d.stmt_end(u[5]) + 1):
            ls[i - 1] = ""
    txt = "\n".join(ls)
    return [u for u in d.uses if not re.search(r"(?<![\w$\\\x80-\uffff])(?<!->)(?<!::)%s(?![\w\x80-\uffff])" % re.escape(u[2]), txt, 0 if u[0] == "k" else re.I)]


def tidy_uses(d):
    """안 쓰는 use 빼고 정렬 — use 줄들 전체를 새 글로. 사이에 주석·다른 글이 있으면 안 쓰는 줄만 지운다."""
    bad = {(u[0], u[1], u[2]) for u in unused(d)}
    if not d.uses:
        return [], 0
    a, b = min(u[5] for u in d.uses), max(d.stmt_end(u[5]) for u in d.uses)
    heads = sorted({u[5] for u in d.uses})
    covered = {i for h in heads for i in range(h, d.stmt_end(h) + 1)}
    plain = all(i in covered or not d.L[i - 1].strip() for i in range(a, b + 1)) and len(re.findall(r"\bnamespace\s+[\w\\]+\s*[;{]", d.text)) < 2
    keep = [u for u in d.uses if (u[0], u[1], u[2]) not in bad]
    if not plain or re.search(r"\{", "\n".join(d.L[a - 1:b])):   # 묶음 use 는 손대지 않고 통째로 안 쓰는 문장만
        out = []
        for h in heads:
            us = [u for u in d.uses if u[5] == h]
            if all((u[0], u[1], u[2]) in bad for u in us):
                out.append({"line": h, "col": 1, "endLine": d.stmt_end(h) + 1, "endCol": 1, "text": ""})
        return out, len(bad)
    rows = []
    for k, w in (("c", ""), ("f", "function "), ("k", "const ")):
        g = sorted({(u[1], u[2] if u[6] else "") for u in keep if u[0] == k}, key=lambda t: t[0].lower())
        if g:
            rows.append("".join("use %s%s%s;\n" % (w, f, " as " + al if al else "") for f, al in g))
    new = "\n".join(rows)
    if new == "\n".join(d.L[a - 1:b]) + "\n":
        return [], 0
    e = b + 1
    if not new and e <= len(d.L) and not d.L[e - 1].strip():
        e += 1
    return [{"line": a, "col": 1, "endLine": e, "endCol": 1, "text": new}], len(bad)


def doc_block(d, m):
    a = re.match(r"[ \t]*", d.L[m["h"] - 1]).group(0)
    rows = [short(g[0]) or "mixed" for g in m["g"]]
    w = max([len(r) for r in rows] or [0])
    ls = ["%s * @param %s $%s" % (a, r.ljust(w), ("..." if g[4] else "") + g[1]) for r, g in zip(rows, m["g"])]
    if m["n"].lower() not in ("__construct", "__destruct") and m["r"] != "void":
        ls.append("%s * @return %s" % (a, short(m["r"]) or "mixed"))
    return [ins(m["h"], "%s/**\n%s * \n%s%s */\n" % (a, a, ("%s *\n" % a + "\n".join(ls) + "\n") if ls else "", a))]


def args_of(text, at):
    """( 다음부터 짝 ) 까지 쉼표로 나눈 인자 글들."""
    out, cur, dep, q, i = [], "", 0, "", at
    while i < len(text):
        ch = text[i]
        if q:
            cur += ch
            if ch == "\\":
                cur += text[i + 1:i + 2]
                i += 1
            elif ch == q:
                q = ""
        elif ch in "'\"":
            q = ch
            cur += ch
        elif ch in ")]}" and dep == 0:
            break
        elif ch == "," and dep == 0:
            out.append(cur.strip())
            cur = ""
        else:
            dep += (ch in "([{") - (ch in ")]}")
            cur += ch
        i += 1
    return [a for a in out + [cur.strip()] if a]


def guess(a, i):
    m = re.match(r"^\$(\w+)$", a) or re.search(r"(?:->|::\$?)(\w+)(?:\(\))?$", a)
    t = "string" if a[:1] in "'\"" else "int" if re.match(r"^-?\d+$", a) else "float" if re.match(r"^-?\d*\.\d+$", a) else "bool" if a.lower() in ("true", "false") else "array" if a[:1] == "[" else ""
    n = re.sub(r"^get(?=[A-Z])", "", m.group(1)) if m else "arg%d" % (i + 1)
    n = n[:1].lower() + n[1:]
    return t, n if n != "this" else "arg%d" % (i + 1)


class Fix:
    def __init__(self, php):
        self.php = php

    def doc(self, root, d):
        x = self.php.index(root).refresh()
        return x, Doc(x, str(d.get("path") or ""), d.get("text"))

    def actions(self, root, d):
        """커서 자리에서 할 수 있는 것 [{title, edits, fix}] · ask 가 있으면 화면이 고르기 창을 띄운다."""
        x, o = self.doc(root, d)
        line, col, word, out = int(d.get("line") or 0), int(d.get("col") or 0), str(d.get("word") or "").lstrip("$"), []
        s = o.L[line - 1] if 0 < line <= len(o.L) else ""
        c = o.cls_at(line)
        occ = None
        if word:
            for q in x.occ([word], [o.path], {o.path: o.text}).get(o.path) or []:
                if q[1] == line and q[2] - 1 <= col <= q[2] + q[3]:
                    occ = q
                    break
        if occ and occ[0] == "c" and low(occ[4]) not in x.cls and not any(low(k["n"]) == low(occ[4]) for k in o.r["cls"]) and word.lower() not in PRIM:
            cs = [v[0] for k, v in x.cls.items() if k.split("\\")[-1] == word.lower() and not k.startswith("@")]
            for k in sorted(cs, key=lambda k: (phpindex.vendor(k["file"]), k["file"] == BUILTIN, k["n"]))[:8]:
                z = Doc.__new__(Doc)
                z.__dict__.update(o.__dict__, alias=dict(o.alias), uses=list(o.uses), new=[])
                n = z.name(k["n"])
                e = z.use_edits()
                if not e or n != word:                         # 이름이 겹치거나 맨 바깥 클래스 — 그 자리에 쓸 이름으로
                    e.append({"line": line, "col": occ[2], "endLine": line, "endCol": occ[2] + occ[3], "text": n})
                out.append({"title": ("use %s; 넣기" if z.new else "%s 로 쓰기") % (k["n"] if z.new else n), "edits": e, "fix": 1})
        if c:
            on_head = c["l"] <= line <= max(c["b"], c["l"])
            miss = missing(o, c)
            if miss and (on_head or not s.strip()):
                out.append({"title": "빠진 메서드 %d개 구현 — %s" % (len(miss), ", ".join(m["n"] for _u, m in miss[:4]) + (" …" if len(miss) > 4 else "")), "act": "implement", "fix": 1})
            if occ and occ[0] in ("m", "sm", "p", "sp") and occ[4] == "C:" + c["n"] and not any(m["n"].lower() == word.lower() for m in c["m"]) and o.known(c):
                if occ[0] in ("m", "sm") and not any(x.own(k, "m", word) for k in o.ups(c)):
                    out.append({"title": "메서드 %s() 만들기" % word, "act": "method", "fix": 1})
                if occ[0] in ("p", "sp") and not any(p["n"] == word for p in c["p"]) and not any(x.own(k, "p", word) for k in o.ups(c)):
                    out.append({"title": "속성 $%s 만들기" % word, "act": "prop", "fix": 1})
            props = [p for p in c["p"] if not p["s"]]
            on_prop = any(p["l"] == line for p in props)
            if (on_head or on_prop or not s.strip()) and c["k"] != "interface":
                if props and not any(m["n"].lower() == "__construct" for m in c["m"]) and c["k"] == "class":
                    out.append({"title": "생성자 만들기…", "ask": "ctor"})
                if props:
                    out.append({"title": "getter · setter 만들기…", "ask": "access"})
                if c["x"] or c["t"]:
                    out.append({"title": "부모 메서드 다시 적기…", "ask": "override"})
            for m in c["m"]:
                if m["l"] == line and not self._has_doc(o, m):
                    out.append({"title": "PHPDoc 달기", "edits": doc_block(o, m)})
        if re.match(r"\s*use\s", s) and (not c or line < c["l"]):
            e, n = tidy_uses(o)
            if e:
                out.append({"title": "use 정리" + (" — 안 쓰는 %d개 빼고 정렬" % n if n else " — 정렬"), "edits": e, "fix": 1 if n else 0})
        return {"list": out}

    @staticmethod
    def _has_doc(o, m):
        i = m["h"] - 2
        while i >= 0 and not o.L[i].strip():
            i -= 1
        return i >= 0 and o.L[i].strip().endswith("*/")

    def choices(self, root, d):
        """고르기 창에 올릴 것."""
        _x, o = self.doc(root, d)
        c = o.cls_at(int(d.get("line") or 0))
        if not c:
            raise ValueError("클래스 안에 커서를 두고 불러 주세요")
        ask = d.get("ask")
        if ask == "override":
            ls = [{"id": m["n"], "label": m["n"] + phpindex.sig(m), "sub": u["n"] + (" · 추상" if m["a"] else ""), "on": 0} for u, m in overridable(o, c)]
        elif ask == "ctor":
            ls = [{"id": p["n"], "label": "$" + p["n"], "sub": short(p["t"]), "on": 1} for p in c["p"] if not p["s"] and not p["o"]]
        elif ask == "access":
            ms, ls = {m["n"].lower() for m in c["m"]}, []
            for p in c["p"]:
                u = p["n"][:1].upper() + p["n"][1:]
                u = "".join(w[:1].upper() + w[1:] for w in u.split("_"))
                g = ("is" if p["t"].lstrip("?") == "bool" else "get") + u
                ls += [{"id": k + ":" + p["n"], "label": n + "()", "sub": short(p["t"]), "on": 1 if k == "get" and p["l"] == int(d.get("line") or 0) else 0}
                       for k, n in (("get", g), ("set", "set" + u)) if n.lower() not in ms and not (k == "set" and p.get("ro"))]
        else:
            raise ValueError("모르는 요청입니다")
        return {"list": ls, "cls": c["n"]}

    def make(self, root, d):
        """고른 것으로 글을 만든다 → {edits}."""
        x, o = self.doc(root, d)
        line, act, picks = int(d.get("line") or 0), d.get("act"), [str(p) for p in d.get("picks") or []]
        if act == "uses":
            e, n = tidy_uses(o)
            return {"edits": e, "n": n}
        c = o.cls_at(line)
        if not c:
            raise ValueError("클래스 안에 커서를 두고 불러 주세요")
        a, after = o.indent(c), 0
        in2 = a + ("\t" if "\t" in a else " " * (len(a) if 0 < len(a) <= 4 else 4))
        if act in ("implement", "override"):
            src = missing(o, c) if act == "implement" else [t for t in overridable(o, c) if t[1]["n"] in picks]
            blocks = []
            for u, m in src:
                m2 = dict(m, v="public" if u["k"] == "interface" else m["v"])
                blocks.append(o.method(c, m2, u, act == "override" and not m["a"] and u["k"] != "trait"))
        elif act == "ctor":
            ps = [p for p in c["p"] if p["n"] in picks]
            par = next((x.find(low(k), "m", "__construct") for k in c["x"] if x.find(low(k), "m", "__construct")), None)
            own = dict(c, file=o.path)
            args, sets, rows = [], [], []
            if par and par[1]["g"]:
                args += [(g[0], g[1], g[2], par[0]) for g in par[1]["g"]]
            if par and par[1]["v"] != "private":
                sets.append("parent::__construct(%s);" % ", ".join("$" + g[1] for g in par[1]["g"]))
            args += [(p["t"], p["n"], None, own) for p in ps if p["n"] not in [z[1] for z in args]]
            args.sort(key=lambda z: z[2] is not None)
            sets += ["$this->%s = $%s;" % (p["n"], p["n"]) for p in ps]
            for t, n, v, ow in args:
                t = o.typ(t, ow)
                t = "array" if t.endswith("[]") or t.startswith("array<") else "" if re.search(r"[<>\[\]]", t) else t
                rows.append("%s$%s%s" % (t + " " if t else "", n, " = " + o.dflt(v, ow) if v is not None else ""))
            blocks = ["%spublic function __construct(%s)\n%s{\n%s%s}\n" % (a, ", ".join(rows), a, "".join(in2 + q + "\n" for q in sets), a)]
            after = max([p["l"] for p in c["p"] if not p["o"]] + [q["l"] for q in c["q"]] or [0]) if c["m"] else 0
            while after and after < len(o.L) and ";" not in o.L[after - 1]:
                after += 1
        elif act == "access":
            blocks, own = [], dict(c, file=o.path)
            for t in self.choices(root, dict(d, ask="access"))["list"]:
                if t["id"] not in picks:
                    continue
                k, _, n = t["id"].partition(":")
                p = next(p for p in c["p"] if p["n"] == n)
                ty = o.typ(p["t"], own)
                ty = "array" if ty.endswith("[]") or ty.startswith("array<") else "" if re.search(r"[<>\[\]]", ty) else ty
                st, ref = "static " if p["s"] else "", ("self::$" if p["s"] else "$this->") + n
                if k == "get":
                    blocks.append("%spublic %sfunction %s%s\n%s{\n%sreturn %s;\n%s}\n" % (a, st, t["label"], ": " + ty if ty else "", a, in2, ref, a))
                else:
                    blocks.append("%spublic %sfunction %s(%s$%s): void\n%s{\n%s%s = $%s;\n%s}\n" % (a, st, t["label"][:-2], ty + " " if ty else "", n, a, in2, ref, n, a))
        elif act in ("method", "prop"):
            w = str(d.get("word") or "").lstrip("$")
            if not re.match(r"^%s$" % WORD, w):
                raise ValueError("이름이 이상합니다")
            s = o.L[line - 1]
            m0 = next((m for m in c["m"] if m["h"] <= line <= m["e"]), None)
            if act == "prop":
                ps = [p["l"] for p in c["p"] if not p["o"]]
                blocks, n = ["%sprivate $%s;\n" % (a, w)], max(ps) if ps else c["b"]
                return {"edits": [ins(n + 1, blocks[0] + ("" if ps or not o.L[n:n + 1] or o.L[n].strip() in ("", "}") else "\n"))]}
            st = bool(re.search(r"(?:self|static)::%s\s*\(" % re.escape(w), s))
            at = re.search(r"(?:->|::)%s\s*\(" % re.escape(w), s)
            full = "\n".join(o.L[line - 1:line + 60])
            args, seen = [], set()
            for i, g in enumerate(args_of(full, at.end()) if at else []):
                t, n = guess(g, i)
                while n in seen:
                    n += "2"
                seen.add(n)
                args.append((t + " " if t else "") + "$" + n)
            blocks = ["%sprivate %sfunction %s(%s)\n%s{\n%s// TODO: %s() 구현\n%s}\n" % (a, "static " if st else "", w, ", ".join(args), a, in2, w, a)]
            after = m0["e"] if m0 else 0
        else:
            raise ValueError("모르는 요청입니다")
        if not blocks:
            return {"edits": []}
        return {"edits": o.use_edits() + o.add(c, blocks, after)}

    def hints(self, root, d):
        """부르는 자리의 인자 이름 [[줄, 칸, 이름]] — 이미 이름이 같은 변수·이름 붙인 인자·...$a 는 뺀다."""
        x = self.php.index(root).refresh()
        path, text = str(d.get("path") or ""), str(d.get("text") or "").replace("\r\n", "\n")
        b = base64.b64encode(text.encode("utf-8")).decode()
        calls = phpindex._run([{"s": b, "calls": 1}], x.store)[0]
        if not isinstance(calls, list) or not calls:
            return {"list": []}
        a, z = int(d.get("from") or 1), int(d.get("to") or 10 ** 9)
        calls = [c for c in calls if a <= c[0] <= z]
        ls = text.encode("utf-8").split(b"\n")
        occ = {(o[1], o[2]): o for o in x.occ({c[2] for c in calls}, [path], {path: text}).get(path) or []} if calls else {}
        out = []
        for ln, col, word, new, args in calls:
            o = occ.get((ln, x.col(ls, "utf-8", ln, col)))
            if not o:
                continue
            k, recv, m = o[0], o[4], None
            if new and k == "c":
                r = x.find(low(recv), "m", "__construct")
                m = r and r[1]
            elif k in ("m", "sm"):
                for t in x.type_of(recv):
                    r = x.find(t, "m", word)
                    if r:
                        m = r[1]
                        break
            elif k == "f":
                f = x.fns.get(low(recv)) or x.fns.get(word.lower())
                m = f and f[0]
            g = m and m.get("g")
            if not g:
                continue
            for i, (al, ac, kind, nm) in enumerate(args):
                if i >= len(g) or g[i][4] or kind in ("named", "spread"):
                    break
                p = g[i][1]
                if nm and re.sub(r"_", "", nm).lower() == re.sub(r"_", "", p).lower() or kind != "lit" and len(g) == 1:
                    continue
                if kind != "lit" and nm:                       # 다른 이름의 변수 — 뜻이 통하게 끝이 같으면 뺀다
                    if nm.lower().endswith(p.lower()) or p.lower().endswith(nm.lower()):
                        continue
                out.append([al, x.col(ls, "utf-8", al, ac), p])
        return {"list": out[:2000]}
