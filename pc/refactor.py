"""Ⓘ8 리팩터링 — 메서드 뽑기 · 변수 뽑기 · 변수 인라인 (PhpStorm Ctrl+Alt+M · V · N).

받을 것 없이 돈다: 파이썬은 내장 ast, PHP 는 이 PC php 의 token_get_all(php 내장)로 읽는다.
한 파일 안에서만 — 화면이 보낸 글(저장 안 한 것 포함)을 고쳐 새 글을 돌려준다. 파일은 건드리지 않는다(저장은 사람이).
못 하는 꼴(return·yield·break 가 든 부분, 여러 번 바뀌는 변수 등)은 고치지 않고 까닭을 말한다.
"""
import ast
import bisect
import json
import re
import shutil
import subprocess

IS_WIN = __import__("os").name == "nt"
_NOWIN = 0x08000000 if IS_WIN else 0
KINDS = ("method", "var", "inline")


class Text:
    """글 하나 — 줄바꿈은 \\n 으로 다루고 돌려줄 때 원래대로."""

    def __init__(self, text):
        self.nl = "\r\n" if "\r\n" in text else "\n"
        self.s = text.replace("\r\n", "\n")
        self.starts = [0] + [i + 1 for i, ch in enumerate(self.s) if ch == "\n"]

    def off(self, line, col):                     # 1 부터 세는 줄·칸 → 글자 위치
        line = max(1, min(int(line), len(self.starts)))
        a = self.starts[line - 1]
        e = self.s.find("\n", a)
        e = len(self.s) if e < 0 else e
        return min(a + max(int(col), 1) - 1, e)

    def line(self, off):                           # 글자 위치 → 줄(1부터)
        return bisect.bisect_right(self.starts, off)

    def lstart(self, line):
        return self.starts[line - 1]

    def lend(self, line):                          # 그 줄 끝(\n 다음) 위치
        return self.starts[line] if line < len(self.starts) else len(self.s)

    def bcol(self, lineno, b):                     # ast 의 바이트 칸 → 글자 위치
        a = self.starts[lineno - 1]
        e = self.s.find("\n", a)
        e = len(self.s) if e < 0 else e
        return a + len(self.s[a:e].encode("utf-8")[:b].decode("utf-8", "ignore"))

    def indent(self, line):
        t = self.s[self.lstart(line):self.lend(line)]
        return t[:len(t) - len(t.lstrip(" \t"))]

    def col(self, off):
        return off - self.starts[self.line(off) - 1] + 1


def _apply(T, edits):
    """[(시작, 끝, 새 글)] — 겹치지 않게 뒤에서부터."""
    s = T.s
    for a, b, t in sorted(edits, key=lambda e: (e[0], e[1]), reverse=True):
        s = s[:a] + t + s[b:]
    return s.replace("\n", T.nl) if T.nl != "\n" else s


def run(kind, lang, text, sl, sc, el, ec, name=""):
    """화면에서 부른다 → {text, cursor:{line,col}, msg}."""
    if kind not in KINDS:
        raise ValueError("모르는 리팩터링입니다: %s" % kind)
    T = Text(str(text or ""))
    a, b = T.off(sl, sc), T.off(el, ec)
    if a > b:
        a, b = b, a
    name = str(name or "").strip()
    if lang == "python":
        fn = {"method": py_method, "var": py_var, "inline": py_inline}[kind]
    elif lang == "php":
        fn = {"method": php_method, "var": php_var, "inline": php_inline}[kind]
    else:
        raise ValueError("파이썬·PHP 파일에서만 됩니다")
    return fn(T, a, b, name)


def suggest(kind, lang, text, sl, sc, el, ec):
    """이름 칸에 미리 넣을 것."""
    T = Text(str(text or ""))
    a, b = sorted((T.off(sl, sc), T.off(el, ec)))
    e = T.s[a:b].strip()
    if kind == "method":
        return "extracted"
    m = re.findall(r"([A-Za-z_]\w*)\s*(?:\(|$)", e)
    w = m[-1] if m else ""
    w = re.sub(r"^(get|fetch|load|read|find|make|build|calc|compute)_?(?=[A-Za-z])", "", w) or w
    w = (w[:1].lower() + w[1:]) if w else "value"
    if not re.match(r"^[A-Za-z_]\w*$", w):
        w = "value"
    return ("$" + w) if lang == "php" else w


# ======================================================================= 파이썬

_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)
_COMPS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)


def _py_parse(T):
    try:
        tree = ast.parse(T.s)
    except SyntaxError as e:
        raise ValueError("파일에 문법 오류가 있어 못 합니다 — %s줄: %s" % (e.lineno, e.msg))
    par = {}
    for n in ast.walk(tree):
        for c in ast.iter_child_nodes(n):
            par[c] = n
    return tree, par


def _py_span(T, n):
    return T.bcol(n.lineno, n.col_offset), T.bcol(n.end_lineno, n.end_col_offset)


def _py_ident(name, what="이름"):
    if not re.match(r"^[^\W\d]\w*$", name or "") or name in ("self", "cls", "None", "True", "False"):
        raise ValueError("%s이 알맞지 않습니다: %s" % (what, name or "(빈칸)"))
    import keyword
    if keyword.iskeyword(name):
        raise ValueError("파이썬 예약어는 이름으로 못 씁니다: %s" % name)


def _py_names(scope):
    """scope 안(안쪽 함수·클래스·람다 몸통 빼고)의 이름 [(id, 'load'|'store'|'both', 줄, 칸)] — 컴프리헨션 변수는 뺀다."""
    out = []

    def walk(n, hide):
        if isinstance(n, _COMPS):
            tg = {x.id for g in n.generators for x in ast.walk(g.target) if isinstance(x, ast.Name)}
            for c in ast.iter_child_nodes(n):
                walk(c, hide | tg)
            return
        if isinstance(n, ast.Name) and n.id not in hide:
            k = "load" if isinstance(n.ctx, ast.Load) else "store"
            out.append([n.id, k, n.lineno, n.col_offset])
        elif isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name):
            out.append([n.target.id, "both", n.target.lineno, n.target.col_offset])
            walk(n.value, hide)
            return
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            for al in n.names:
                out.append([(al.asname or al.name).split(".")[0], "store", n.lineno, n.col_offset])
        elif isinstance(n, ast.ExceptHandler) and n.name:
            out.append([n.name, "store", n.lineno, n.col_offset])
        for c in ast.iter_child_nodes(n):
            if isinstance(c, _SCOPES):
                if isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    out.append([c.name, "store", c.lineno, c.col_offset])
                    for d in getattr(c, "decorator_list", []):
                        walk(d, hide)
                continue
            walk(c, hide)

    body = scope.body if isinstance(scope, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef)) else [scope]
    for st in body:
        if isinstance(st, _SCOPES):
            out.append([st.name, "store", st.lineno, st.col_offset])
            continue
        walk(st, frozenset())
    return out


def _py_scope(n, par):
    p = par.get(n)
    while p is not None and not isinstance(p, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module)):
        p = par.get(p)
    return p


def py_var(T, a, b, name):
    src = T.s[a:b]
    e = src.strip()
    if not e:
        raise ValueError("뽑을 식을 먼저 골라 주세요")
    a += len(src) - len(src.lstrip())
    b = a + len(e)
    try:
        ast.parse("(\n" + e + "\n)", mode="eval")
    except SyntaxError:
        raise ValueError("고른 부분이 완전한 식이 아닙니다 — 식 하나를 골라 주세요")
    name = name or suggest("var", "python", T.s, 1, a + 1, 1, b + 1)
    _py_ident(name)
    tree, par = _py_parse(T)
    best = None
    for n in ast.walk(tree):
        if isinstance(n, ast.stmt):
            na, nb = _py_span(T, n)
            if na <= a and b <= nb and (best is None or nb - na < best[2] - best[1]):
                best = (n, na, nb)
    if not best:
        raise ValueError("문장 안의 식을 골라 주세요")
    st, na, _nb = best
    if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and a < T.bcol(st.body[0].lineno, 0):
        raise ValueError("함수·클래스 머리(기본값·꾸밈)에서는 못 뽑습니다")
    ln = st.lineno
    pre = T.s[T.lstart(ln):na]
    if pre.strip():
        raise ValueError("한 줄에 문장이 여러 개라(;) 못 뽑습니다")
    if T.s[na:na + 4] == "elif":
        raise ValueError("elif 조건에서는 못 뽑습니다 — if 를 나눠 주세요")
    for n in ast.walk(st):                         # 컴프리헨션·람다 안 변수를 쓰는 식은 밖으로 못 뺀다
        if isinstance(n, (ast.Lambda,) + _COMPS):
            sa, sb = _py_span(T, n)
            if sa < a and b < sb:
                raise ValueError("람다·컴프리헨션 안의 식은 못 뽑습니다")
    ind = pre
    edits = [(T.lstart(ln), T.lstart(ln), "%s%s = %s\n" % (ind, name, e)), (a, b, name)]
    return {"text": _apply(T, edits), "cursor": {"line": ln, "col": len(ind) + 1}, "msg": "변수 %s 로 뽑았습니다" % name}


def _py_check_body(roots):
    """뽑을 문장들에 못 가져가는 것이 있나."""
    def walk(n, loop):
        if isinstance(n, (ast.Return,)):
            raise ValueError("return 이 든 부분은 못 뽑습니다")
        if isinstance(n, (ast.Yield, ast.YieldFrom)):
            raise ValueError("yield 가 든 부분은 못 뽑습니다")
        if isinstance(n, (ast.Global, ast.Nonlocal)):
            raise ValueError("global·nonlocal 이 든 부분은 못 뽑습니다")
        if isinstance(n, (ast.Break, ast.Continue)) and not loop:
            raise ValueError("고른 부분 밖의 반복문을 끊는 break·continue 가 있어 못 뽑습니다")
        for c in ast.iter_child_nodes(n):
            if isinstance(c, _SCOPES):
                continue
            walk(c, loop or isinstance(n, (ast.For, ast.AsyncFor, ast.While)))
    aw = False
    for r in roots:
        walk(r, False)
        for n in ast.walk(r):
            if isinstance(n, (ast.Await, ast.AsyncFor, ast.AsyncWith)):
                aw = True
    return aw


def py_method(T, a, b, name):
    if b > a and T.s[b - 1] == "\n":
        b -= 1
    sl, el = T.line(a), T.line(max(a, b))
    name = name or "extracted"
    _py_ident(name, "메서드 이름")
    tree, par = _py_parse(T)
    stmts = [n for n in ast.walk(tree) if isinstance(n, ast.stmt)]
    sel = [n for n in stmts if n.lineno >= sl and n.end_lineno <= el]
    selset = set(sel)
    roots = [n for n in sel if par.get(n) not in selset]
    if not roots:
        raise ValueError("완전한 문장(줄)을 골라 주세요")
    roots.sort(key=lambda n: (n.lineno, n.col_offset))
    p0 = par[roots[0]]
    if any(par[r] is not p0 for r in roots):
        raise ValueError("같은 블록 안의 문장들만 골라 주세요")
    anc, x = set(), p0
    while x is not None:
        anc.add(x)
        x = par.get(x)
    for n in stmts:                                # 반만 걸친 문장
        if n.lineno <= el and n.end_lineno >= sl and n not in selset and n not in anc:
            raise ValueError("%s줄 문장이 반만 골라졌습니다 — 문장을 통째로 골라 주세요" % n.lineno)
    if isinstance(p0, ast.ClassDef):
        raise ValueError("클래스 몸통 바로 아래 문장은 못 뽑습니다 — 메서드 안에서 골라 주세요")
    is_async = _py_check_body(roots)
    scope = _py_scope(roots[0], par)
    fscope = scope if isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)) else None
    L1, L2 = roots[0].lineno, roots[-1].end_lineno
    names = _py_names(fscope or tree)
    before = set()
    if fscope:
        A = fscope.args
        for x in A.posonlyargs + A.args + A.kwonlyargs + [y for y in (A.vararg, A.kwarg) if y]:
            before.add(x.arg)
    after_load = set()
    used, first = [], {}
    for nm, k, ln, col in names:
        if ln < L1:
            if k in ("store", "both"):
                before.add(nm)
        elif ln > L2:
            if k in ("load", "both"):
                after_load.add(nm)
    ins = sorted([x for x in names if L1 <= x[2] <= L2], key=lambda x: (x[2], x[3]))
    stored_in = set()
    for nm, k, ln, col in ins:
        if nm not in first:
            first[nm] = k
            used.append(nm)
        if k in ("store", "both"):
            stored_in.add(nm)
    # 대입 오른쪽이 먼저 읽힌다 — a = a + 1 은 읽기가 먼저
    for r in roots:
        for n in ast.walk(r):
            if isinstance(n, ast.Assign):
                rd = {x.id for x in ast.walk(n.value) if isinstance(x, ast.Name)}
                for t in n.targets:
                    for x in ast.walk(t):
                        if isinstance(x, ast.Name) and x.id in rd and first.get(x.id) == "store":
                            first[x.id] = "load"
    selfname, deco = None, ""
    if fscope and isinstance(par.get(fscope), ast.ClassDef):
        dn = [d.id if isinstance(d, ast.Name) else getattr(d, "attr", "") for d in fscope.decorator_list]
        if "staticmethod" not in dn and fscope.args.args:
            selfname = fscope.args.args[0].arg
            if "classmethod" in dn:
                deco = "@classmethod"
    params = [n for n in used if first[n] != "store" and n in before and n != selfname]
    outs = [n for n in used if n in stored_in and n in after_load]
    method = bool(selfname)
    unit = "    "
    if fscope:
        bi = T.indent(fscope.body[0].lineno)
        di = T.indent(fscope.lineno)
        unit = bi[len(di):] or "    "
        dind = di
    else:
        dind = ""
        for ln in range(L1, L2 + 1):
            i = T.indent(ln)
            if i and T.s[T.lstart(ln):T.lend(ln)].strip():
                unit = i[len(T.indent(L1)):] or i
                break
    base = T.indent(L1)
    body = []
    for ln in range(L1, L2 + 1):
        t = T.s[T.lstart(ln):T.lend(ln)].rstrip("\n")
        if not t.strip():
            body.append("")
            continue
        t = t[len(base):] if t.startswith(base) else t.lstrip(" \t")
        body.append(dind + unit + t)
    if outs:
        body.append("%s%sreturn %s" % (dind, unit, ", ".join(outs)))
    args = ([selfname] if method else []) + params
    head = ([dind + deco] if deco else []) + ["%s%sdef %s(%s):" % (dind, "async " if is_async else "", name, ", ".join(args))]
    func = "\n".join(head + body) + "\n"
    call = "%s%s%s(%s)" % ("await " if is_async else "", (selfname + ".") if method else "", name, ", ".join(params))
    if outs:
        call = "%s = %s" % (", ".join(outs), call)
    edits = [(T.lstart(L1), T.lend(L2), base + call + "\n")]
    if fscope:
        end = T.lend(fscope.end_lineno)
        gap = "\n" if method else "\n\n"
        pre = "" if T.s[:end].endswith("\n") else "\n"
        edits.append((end, end, pre + gap + func))
        new_line = fscope.end_lineno - (L2 - L1) + len(gap) + 1 + (1 if deco else 0)
    else:
        top = roots[0]
        while par.get(top) is not tree:
            top = par[top]
        tl = min([top.lineno] + [d.lineno for d in getattr(top, "decorator_list", [])])
        tp = T.lstart(tl)
        if tl == L1:
            edits = [(T.lstart(L1), T.lend(L2), func + "\n\n" + base + call + "\n")]
        else:
            edits.append((tp, tp, func + "\n\n"))
        new_line = tl + (1 if deco else 0)
    msg = "%s %s(%s) 로 뽑았습니다" % ("메서드" if method else "함수", name, ", ".join(params))
    if outs:
        msg += " — 돌려주는 값: " + ", ".join(outs)
    return {"text": _apply(T, edits), "cursor": {"line": new_line, "col": len(dind) + 1}, "msg": msg}


_PY_ATOM = (ast.Name, ast.Constant, ast.Call, ast.Attribute, ast.Subscript, ast.List, ast.Dict, ast.Set, ast.JoinedStr) + _COMPS


def py_inline(T, a, b, name):
    tree, par = _py_parse(T)
    hit = None
    for n in ast.walk(tree):
        if isinstance(n, ast.Name):
            na, nb = _py_span(T, n)
            if na <= a <= nb:
                hit = n
                break
    if not hit:
        raise ValueError("인라인할 변수 이름에 커서를 두세요")
    vid = hit.id
    scope = _py_scope(hit, par)
    if isinstance(scope, ast.ClassDef):
        raise ValueError("클래스 속성은 인라인하지 않습니다")
    asg, stores, loads = [], [], []
    for n in ast.walk(scope):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)) and n is not scope:
            for x in ast.walk(n):
                if isinstance(x, ast.Name) and x.id == vid and not isinstance(x.ctx, ast.Load):
                    raise ValueError("안쪽 함수에서도 %s 를 바꿔 인라인하지 않습니다" % vid)
                if isinstance(x, ast.arg) and x.arg == vid:
                    raise ValueError("안쪽 함수 인자 이름과 겹쳐 인라인하지 않습니다")
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) and n.targets[0].id == vid:
            asg.append(n)
        elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.target.id == vid and n.value is not None:
            asg.append(n)
        if isinstance(n, ast.Name) and n.id == vid:
            (loads if isinstance(n.ctx, ast.Load) else stores).append(n)
        if isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name) and n.target.id == vid:
            raise ValueError("%s 는 값이 여러 번 바뀌어(+= 등) 인라인하지 않습니다" % vid)
    if isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
        A = scope.args
        if vid in [x.arg for x in A.posonlyargs + A.args + A.kwonlyargs + [y for y in (A.vararg, A.kwarg) if y]]:
            raise ValueError("함수 인자는 인라인하지 않습니다")
    if len(asg) != 1 or len(stores) != 1:
        raise ValueError("%s 는 값을 넣는 곳이 %d군데라 인라인하지 않습니다 — 한 번만 넣는 변수만" % (vid, len(stores)))
    g = asg[0]
    if not isinstance(par.get(g), (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef)) and any(
            _py_scope(l, par) is scope and not _inside(l, par.get(g), par) for l in loads):
        raise ValueError("%s 는 조건·반복 안에서 넣고 밖에서 써서 인라인하지 않습니다" % vid)
    ga, gb = _py_span(T, g)
    if T.s[T.lstart(g.lineno):ga].strip() or T.s[gb:T.lend(g.end_lineno)].strip(" \t\n").split("#")[0].strip():
        raise ValueError("한 줄에 문장이 여러 개라(;) 인라인하지 않습니다")
    va, vb = _py_span(T, g.value)
    e0 = T.s[va:vb]
    need = not isinstance(g.value, _PY_ATOM) or ("\n" in e0 and isinstance(g.value, (ast.Name, ast.Constant)))
    edits = [(T.lstart(g.lineno), T.lend(g.end_lineno), "")]
    first = None
    for l in loads:
        la, lb = _py_span(T, l)
        if la < ga:
            raise ValueError("%s 를 넣기 전에 쓰는 곳(%s줄)이 있어 인라인하지 않습니다" % (vid, l.lineno))
        p = par.get(l)                         # 괄호가 필요 없는 자리 — 인자 하나·대입 오른쪽·return·목록 원소
        free = (isinstance(p, ast.Call) and l in p.args) or isinstance(p, (ast.keyword, ast.Return, ast.List, ast.Tuple, ast.Set)) or \
            (isinstance(p, (ast.Assign, ast.AnnAssign)) and p.value is l) or (isinstance(p, ast.Expr))
        if isinstance(g.value, (ast.Lambda, ast.NamedExpr, ast.Starred)) or (isinstance(g.value, ast.Tuple) and not e0.startswith("(")):
            free = False
        edits.append((la, lb, "(" + e0 + ")" if need and not free else e0))
        first = first or l
    ln = first.lineno - (g.end_lineno - g.lineno + 1) if first else g.lineno
    return {"text": _apply(T, edits), "cursor": {"line": max(ln, 1), "col": 1},
            "msg": "%s 를 %d곳에 인라인했습니다" % (vid, len(loads)) if loads else "%s 는 쓰는 곳이 없어 넣는 줄만 지웠습니다" % vid}


def _inside(n, blk, par):
    x = n
    while x is not None:
        if x is blk:
            return True
        x = par.get(x)
    return False


# ======================================================================= PHP

_PHP_TOK = (r'$s=stream_get_contents(STDIN);$o=[];foreach(token_get_all($s) as $t){if(is_array($t))$o[]=[token_name($t[0]),$t[1]];'
            r'else $o[]=[$t,$t];}echo json_encode($o,JSON_INVALID_UTF8_SUBSTITUTE);')
_WS = ("T_WHITESPACE", "T_COMMENT", "T_DOC_COMMENT")
_ASSIGN = {"=", "T_PLUS_EQUAL", "T_MINUS_EQUAL", "T_MUL_EQUAL", "T_DIV_EQUAL", "T_CONCAT_EQUAL", "T_MOD_EQUAL", "T_AND_EQUAL",
           "T_OR_EQUAL", "T_XOR_EQUAL", "T_SL_EQUAL", "T_SR_EQUAL", "T_POW_EQUAL", "T_COALESCE_EQUAL"}
_SUPER = {"$this", "$GLOBALS", "$_GET", "$_POST", "$_SERVER", "$_SESSION", "$_COOKIE", "$_FILES", "$_REQUEST", "$_ENV"}
_OPEN = ("{", "T_CURLY_OPEN", "T_DOLLAR_OPEN_CURLY_BRACES")


def _php_toks(T):
    exe = shutil.which("php")
    if not exe:
        raise ValueError("PHP 리팩터링은 php 가 있어야 합니다(PATH)")
    try:
        r = subprocess.run([exe, "-r", _PHP_TOK], input=T.s.encode("utf-8"), capture_output=True, timeout=30, creationflags=_NOWIN)
        raw = json.loads(r.stdout.decode("utf-8", "replace") or "null")
    except (OSError, subprocess.SubprocessError, ValueError):
        raise ValueError("php 로 글을 읽지 못했습니다")
    if not isinstance(raw, list):
        raise ValueError("php 로 글을 읽지 못했습니다")
    toks, p = [], 0
    for ty, tx in raw:
        toks.append({"t": ty, "x": tx, "a": p, "b": p + len(tx), "i": len(toks)})
        p += len(tx)
    if p != len(T.s):
        raise ValueError("글자를 맞추지 못했습니다(인코딩)")
    if not any(t["t"] in ("T_OPEN_TAG", "T_OPEN_TAG_WITH_ECHO") for t in toks):
        raise ValueError("<?php 가 없는 파일입니다")
    return toks


def _sig(toks):
    return [t for t in toks if t["t"] not in _WS]


def _php_struct(toks):
    """함수·클래스 자리 — [{kind, name, a(머리 시작), body(a,b), cls, static, closure}]."""
    S = _sig(toks)
    out, stack = [], []           # stack: (여는 위치 i, 레코드 또는 None)
    pend = None
    for k, t in enumerate(S):
        ty = t["t"]
        if ty in ("T_CLASS", "T_TRAIT", "T_INTERFACE", "T_ENUM") and not (k and S[k - 1]["t"] == "T_DOUBLE_COLON"):
            pend = {"kind": "class", "a": t["a"], "name": S[k + 1]["x"] if k + 1 < len(S) else ""}
        elif ty == "T_FUNCTION":
            j = k + 1
            if j < len(S) and S[j]["x"] == "&":
                j += 1
            named = j < len(S) and S[j]["x"] != "("
            m = k - 1
            static, hs = False, t["a"]
            while m >= 0 and S[m]["t"] in ("T_PUBLIC", "T_PRIVATE", "T_PROTECTED", "T_STATIC", "T_FINAL", "T_ABSTRACT", "T_READONLY"):
                static = static or S[m]["t"] == "T_STATIC"
                hs = S[m]["a"]
                m -= 1
            pend = {"kind": "fn", "a": hs, "fa": t["a"], "name": S[j]["x"] if named else "", "closure": not named, "static": static, "depth": 0}
        elif pend and pend["kind"] == "fn" and ty == ";" and pend.get("depth", 0) == 0:
            pend = None                            # 몸통 없는(추상·인터페이스) 함수
        elif pend and pend["kind"] == "fn" and ty in ("(", "["):
            pend["depth"] += 1
        elif pend and pend["kind"] == "fn" and ty in (")", "]"):
            pend["depth"] -= 1
        if ty in _OPEN:
            rec = None
            if pend and ty == "{" and pend.get("depth", 0) == 0:
                rec, pend = pend, None
                rec["ba"] = t["a"]
                out.append(rec)
            stack.append((k, rec))
        elif ty == "}":
            if stack:
                _i, rec = stack.pop()
                if rec:
                    rec["bb"] = t["b"]
    for r in out:
        r.setdefault("bb", len(toks) and toks[-1]["b"])
        if r["kind"] == "fn":
            par = [c for c in out if c is not r and c["ba"] < r["a"] and r["bb"] <= c["bb"]]
            inner = max(par, key=lambda c: c["ba"]) if par else None
            r["cls"] = inner if inner and inner["kind"] == "class" else None
            r["infn"] = bool(inner and inner["kind"] == "fn")
    return out


def _php_fn_at(struct, a, b):
    fs = [r for r in struct if r["kind"] == "fn" and r["ba"] < a and b <= r["bb"]]
    return max(fs, key=lambda r: r["ba"]) if fs else None


def _php_scope_toks(toks, struct, fn):
    """그 함수(없으면 맨 바깥) 변수 범위의 토큰 — 안쪽 함수 몸통은 뺀다(클로저 use 는 남는다)."""
    lo, hi = (fn["fa"], fn["bb"]) if fn else (0, len(toks) and toks[-1]["b"])
    inner = [r for r in struct if r["kind"] == "fn" and r is not fn and lo <= r["a"] and r["bb"] <= hi]
    out = []
    for t in toks:
        if t["a"] < lo or t["b"] > hi:
            continue
        if any(r["ba"] <= t["a"] and t["b"] <= r["bb"] for r in inner):
            continue
        out.append(t)
    return out


def _php_vars(stoks):
    """[(이름, 위치, 'load'|'store'|'both', 문자열 안?)]"""
    S = _sig(stoks)
    out, instr = [], False
    for k, t in enumerate(S):
        if t["x"] == '"' and t["t"] == '"':
            instr = not instr
        elif t["t"] in ("T_START_HEREDOC", "T_END_HEREDOC"):
            instr = t["t"] == "T_START_HEREDOC"
        if t["t"] != "T_VARIABLE":
            continue
        j = k + 1
        while j < len(S) and S[j]["x"] == "[":                     # $a[...] = … 도 그 배열을 바꾼다
            d, j = 1, j + 1
            while j < len(S) and d:
                d += {"[": 1, "]": -1}.get(S[j]["x"], 0)
                j += 1
        nx = S[j]["t"] if j < len(S) else ""
        pv = S[k - 1]["t"] if k else ""
        if nx == "=" and j == k + 1:
            kind = "store"
        elif nx in _ASSIGN or nx in ("T_INC", "T_DEC") or pv in ("T_INC", "T_DEC") or pv == "&":
            kind = "both"
        elif pv in ("T_AS", "T_DOUBLE_ARROW") and _in_foreach(S, k):
            kind = "store"
        else:
            kind = "load"
        out.append((t["x"], t["a"], kind, instr))
    return out


def _in_foreach(S, k):
    d = 0
    for m in range(k - 1, -1, -1):
        x = S[m]["x"]
        if x == ")":
            d += 1
        elif x == "(":
            if d == 0:
                return m and S[m - 1]["t"] == "T_FOREACH"
            d -= 1
    return False


def _bal(S):
    d = 0
    for t in S:
        if t["x"] in ("(", "[") or t["t"] in _OPEN:
            d += 1
        elif t["x"] in (")", "]", "}"):
            d -= 1
            if d < 0:
                return False
    return d == 0


def _php_name(name, var):
    if var:
        name = name if name.startswith("$") else "$" + name
        if not re.match(r"^\$[^\W\d]\w*$", name) or name in _SUPER:
            raise ValueError("변수 이름이 알맞지 않습니다: %s" % name)
    elif not re.match(r"^[^\W\d]\w*$", name or ""):
        raise ValueError("메서드 이름이 알맞지 않습니다: %s" % (name or "(빈칸)"))
    return name


def php_var(T, a, b, name):
    src = T.s[a:b]
    e = src.strip()
    if not e:
        raise ValueError("뽑을 식을 먼저 골라 주세요")
    a += len(src) - len(src.lstrip())
    b = a + len(e)
    name = _php_name(name or suggest("var", "php", T.s, 1, a + 1, 1, b + 1), True)
    toks = _php_toks(T)
    if any(t["a"] < a < t["b"] or t["a"] < b < t["b"] for t in toks if t["t"] not in _WS):
        raise ValueError("낱말 중간에서 고르지 말고 식을 통째로 골라 주세요")
    inside = _sig([t for t in toks if a <= t["a"] and t["b"] <= b])
    if not inside or not _bal(inside) or any(t["x"] == ";" for t in inside):
        raise ValueError("고른 부분이 완전한 식이 아닙니다 — 식 하나를 골라 주세요")
    if inside[0]["x"] in ("=",) or inside[-1]["x"] in ("=", ",", "->"):
        raise ValueError("고른 부분이 완전한 식이 아닙니다")
    S = _sig(toks)
    k = next(i for i, t in enumerate(S) if t["a"] >= a)
    depth, pd, st = 0, 0, None
    m = k - 1
    while m >= 0:
        x, ty = S[m]["x"], S[m]["t"]
        if x in (")", "]"):
            depth += 1
        elif x in ("(", "["):
            if depth:
                depth -= 1
            else:
                pd += 1
        elif x == "}":
            if S[m + 1]["t"] in ("T_ELSEIF", "T_ELSE", "T_CATCH", "T_FINALLY", "T_WHILE"):
                st = S[m + 1]                      # } elseif (…) — 문장 경계
                break
            if pd or depth:                       # 같은 문장 안 클로저 — 짝 { 까지 건너뛴다
                d = 1
                m -= 1
                while m >= 0 and d:
                    d += {"}": 1}.get(S[m]["x"], 0) - (1 if S[m]["t"] in _OPEN else 0)
                    m -= 1
                continue
            st = S[m + 1]
            break
        elif ty in _OPEN or ty in ("T_OPEN_TAG",) or (x == ";" and not pd) or (x == ":" and not pd and not depth and _php_label(S, m)):
            st = S[m + 1]
            break
        m -= 1
    if st is None:
        raise ValueError("문장의 시작을 찾지 못했습니다")
    if st["t"] in ("T_ELSEIF", "T_ELSE", "T_CASE", "T_DEFAULT", "T_CATCH", "T_FINALLY"):
        raise ValueError("elseif·case 같은 곳의 조건에서는 못 뽑습니다")
    if st["t"] == "T_WHILE" and m >= 0 and S[m]["x"] == "}":
        raise ValueError("do … while 조건에서는 못 뽑습니다")
    if st["t"] in ("T_FUNCTION", "T_FN", "T_PUBLIC", "T_PRIVATE", "T_PROTECTED", "T_CONST", "T_CLASS"):
        raise ValueError("함수·클래스 머리에서는 못 뽑습니다")
    ln = T.line(st["a"])
    pre = T.s[T.lstart(ln):st["a"]]
    if pre.strip():
        raise ValueError("한 줄에 문장이 여러 개라 못 뽑습니다")
    edits = [(T.lstart(ln), T.lstart(ln), "%s%s = %s;\n" % (pre, name, e)), (a, b, name)]
    return {"text": _apply(T, edits), "cursor": {"line": ln, "col": len(pre) + 1}, "msg": "변수 %s 로 뽑았습니다" % name}


def _php_label(S, m):
    """: 가 case·default 꼬리인가(삼항 : 이 아니라)."""
    for j in range(m - 1, max(m - 40, -1), -1):
        if S[j]["t"] in ("T_CASE", "T_DEFAULT"):
            return True
        if S[j]["x"] in (";", "{", "}", "?"):
            return False
    return False


def php_method(T, a, b, name):
    if b > a and T.s[b - 1] == "\n":
        b -= 1
    sl, el = T.line(a), T.line(max(a, b))
    while sl < el and not T.s[T.lstart(sl):T.lend(sl)].strip():
        sl += 1
    while el > sl and not T.s[T.lstart(el):T.lend(el)].strip():
        el -= 1
    a, b = T.lstart(sl), T.lend(el)
    name = _php_name(name or "extracted", False)
    toks = _php_toks(T)
    inside = [t for t in toks if a <= t["a"] and t["b"] <= b]
    cut = [t for t in toks if (t["a"] < a < t["b"] or t["a"] < b < t["b"]) and t["t"] not in _WS]
    if cut:
        raise ValueError("%s줄에서 글이 이어져 있습니다 — 문장을 통째로 골라 주세요" % T.line(cut[0]["a"]))
    S = _sig(inside)
    if not S or not _bal(S) or S[-1]["x"] not in (";", "}"):
        raise ValueError("완전한 문장(줄)을 골라 주세요 — ; 나 } 로 끝나야 합니다")
    struct = _php_struct(toks)
    fn = _php_fn_at(struct, a, b)
    if fn and fn["closure"]:
        raise ValueError("클로저 안에서는 아직 못 뽑습니다")
    if any(r["kind"] == "class" and r["ba"] < a and b <= r["bb"] for r in struct) and not fn:
        raise ValueError("클래스 몸통 바로 아래는 못 뽑습니다 — 메서드 안에서 골라 주세요")
    inner = [r for r in struct if r["kind"] == "fn" and a <= r["a"] and r["bb"] <= b]
    if any(r["kind"] == "fn" and not r["closure"] for r in inner):
        raise ValueError("함수 선언이 든 부분은 못 뽑습니다")
    loops = False
    for t in S:
        if any(r["ba"] <= t["a"] and t["b"] <= r["bb"] for r in inner):
            continue
        ty = t["t"]
        if ty in ("T_FOR", "T_FOREACH", "T_WHILE", "T_DO", "T_SWITCH"):
            loops = True
        if ty == "T_RETURN":
            raise ValueError("return 이 든 부분은 못 뽑습니다")
        if ty in ("T_YIELD", "T_YIELD_FROM"):
            raise ValueError("yield 가 든 부분은 못 뽑습니다")
        if ty in ("T_GLOBAL", "T_GOTO"):
            raise ValueError("global·goto 가 든 부분은 못 뽑습니다")
        if ty in ("T_BREAK", "T_CONTINUE") and not loops:
            raise ValueError("고른 부분 밖의 반복문을 끊는 break·continue 가 있어 못 뽑습니다")
        if ty == "T_STATIC" and S[S.index(t) + 1]["t"] == "T_VARIABLE":
            raise ValueError("static 변수가 든 부분은 못 뽑습니다")
    vs = _php_vars(_php_scope_toks(toks, struct, fn))
    before, after, first, used, stored = set(), set(), {}, [], set()
    if fn:
        for nm, p, k, _s in vs:
            if p < fn["ba"]:
                before.add(nm)                     # 인자
    for nm, p, k, _s in vs:
        if p < a:
            before.add(nm)
        elif p >= b:
            after.add(nm)
        else:
            if nm not in first:
                first[nm] = k
                used.append(nm)
            if k in ("store", "both"):
                stored.add(nm)
    # $a = $a + 1 — 같은 문장 오른쪽에서 읽으면 읽기가 먼저
    for nm, p, k, _s in vs:
        if a <= p < b and first.get(nm) == "store":
            e = T.s.find(";", p)
            if re.search(re.escape(nm) + r"\b", T.s[T.s.find("=", p) + 1:e if e > 0 else b]):
                first[nm] = "load"
    uses_this = "$this" in used
    used = [n for n in used if n not in _SUPER]
    params = [n for n in used if first[n] != "store" and n in before]
    outs = [n for n in used if n in stored and n in after]
    selfish = any(t["t"] in ("T_STRING", "T_STATIC") and t["x"].lower() in ("self", "static", "parent") for t in S)
    in_cls = bool(fn and fn["cls"])
    if (uses_this or selfish) and not in_cls:
        raise ValueError("$this·self 를 쓰는데 클래스 메서드 안이 아닙니다")
    static = bool(fn and fn["static"])
    base = T.indent(sl)
    if fn:
        fl = T.line(fn["a"])
        dind = T.indent(fl)
        bl = next((ln for ln in range(T.line(fn["ba"]) + 1, T.line(fn["bb"]) + 1) if T.s[T.lstart(ln):T.lend(ln)].strip()), fl + 1)
        unit = T.indent(bl)[len(dind):] or "    "
    else:
        dind, unit = base, "    "
    body = []
    for ln in range(sl, el + 1):
        t = T.s[T.lstart(ln):T.lend(ln)].rstrip("\n")
        if not t.strip():
            body.append("")
            continue
        t = t[len(base):] if t.startswith(base) else t.lstrip(" \t")
        body.append(dind + unit + t)
    if len(outs) == 1:
        body.append("%s%sreturn %s;" % (dind, unit, outs[0]))
    elif outs:
        body.append("%s%sreturn [%s];" % (dind, unit, ", ".join(outs)))
    mod = ("private static function " if static else "private function ") if in_cls else "function "
    func = "\n".join(["%s%s%s(%s)" % (dind, mod, name, ", ".join(params)), dind + "{"] + body + [dind + "}"]) + "\n"
    call = "%s%s(%s)" % (("self::" if static else "$this->") if in_cls else "", name, ", ".join(params))
    if len(outs) == 1:
        call = "%s = %s" % (outs[0], call)
    elif outs:
        call = "[%s] = %s" % (", ".join(outs), call)
    edits = [(a, b, base + call + ";\n")]
    if fn:
        end = T.lend(T.line(fn["bb"]))
        pre = "" if T.s[:end].endswith("\n") else "\n"
        edits.append((end, end, pre + "\n" + func))
        new_line = T.line(fn["bb"]) - (el - sl) + 2
    else:
        edits = [(a, b, func + "\n" + base + call + ";\n")]
        new_line = sl
    msg = "%s %s(%s) 로 뽑았습니다" % ("메서드" if in_cls else "함수", name, ", ".join(params))
    if outs:
        msg += " — 돌려주는 값: " + ", ".join(outs)
    return {"text": _apply(T, edits), "cursor": {"line": new_line, "col": len(dind) + 1}, "msg": msg}


def php_inline(T, a, b, name):
    toks = _php_toks(T)
    hit = next((t for t in toks if t["t"] == "T_VARIABLE" and t["a"] <= a <= t["b"]), None)
    if not hit:
        raise ValueError("인라인할 $변수 에 커서를 두세요")
    vid = hit["x"]
    if vid in _SUPER:
        raise ValueError("%s 는 인라인하지 않습니다" % vid)
    struct = _php_struct(toks)
    fn = _php_fn_at(struct, hit["a"], hit["b"])
    if fn and hit["a"] < fn["ba"]:
        raise ValueError("함수 인자는 인라인하지 않습니다")
    stoks = _php_scope_toks(toks, struct, fn)
    vs = [v for v in _php_vars(stoks) if v[0] == vid]
    if fn and any(p < fn["ba"] for _n, p, _k, _s in vs):
        raise ValueError("함수 인자는 인라인하지 않습니다")
    inner = [r for r in struct if r["kind"] == "fn" and r is not fn and (not fn or (fn["ba"] < r["a"] and r["bb"] <= fn["bb"]))]
    for r in inner:
        if any(t["t"] == "T_VARIABLE" and t["x"] == vid and r["a"] <= t["a"] < r["ba"] for t in toks):
            raise ValueError("클로저 use 에서도 %s 를 써 인라인하지 않습니다" % vid)
    if any(s for _n, _p, _k, s in vs):
        raise ValueError("문자열 안(\"…$x…\")에서도 써 인라인하지 않습니다")
    st = [v for v in vs if v[2] != "load"]
    if len(st) != 1 or st[0][2] != "store":
        raise ValueError("%s 는 값을 넣는 곳이 %d군데라 인라인하지 않습니다 — 한 번만 넣는 변수만" % (vid, len(st)))
    S = _sig(toks)
    k = next(i for i, t in enumerate(S) if t["a"] == st[0][1])
    if k and S[k - 1]["x"] not in (";", "{", "}") and S[k - 1]["t"] not in ("T_OPEN_TAG",):
        raise ValueError("$x = … 로 시작하는 문장만 인라인합니다")
    d, j = 0, k + 2
    while j < len(S):
        x = S[j]["x"]
        if x in ("(", "[") or S[j]["t"] in _OPEN:
            d += 1
        elif x in (")", "]", "}"):
            d -= 1
        elif x == ";" and d == 0:
            break
        j += 1
    if j >= len(S):
        raise ValueError("문장의 끝(;)을 찾지 못했습니다")
    ea, eb = S[k + 2]["a"], S[j - 1]["b"]
    e = T.s[ea:eb]
    ex = S[k + 2:j]
    simple = len(ex) == 1 or all(t["t"] in ("T_STRING", "T_VARIABLE", "T_NAME_QUALIFIED", "T_NAME_FULLY_QUALIFIED", "T_NS_SEPARATOR",
                                            "T_OBJECT_OPERATOR", "T_NULLSAFE_OBJECT_OPERATOR", "T_DOUBLE_COLON", "T_LNUMBER",
                                            "T_DNUMBER", "T_CONSTANT_ENCAPSED_STRING", "(", ")", "[", "]", ",", "T_ARRAY")
                                 or t["x"] in ("(", ")", "[", "]", ",") for t in _top(ex))
    sa, sb = S[k]["a"], S[j]["b"]
    l1, l2 = T.line(sa), T.line(sb)
    if T.s[T.lstart(l1):sa].strip() or T.s[sb:T.lend(l2)].strip():
        raise ValueError("한 줄에 문장이 여러 개라 인라인하지 않습니다")
    edits = [(T.lstart(l1), T.lend(l2), "")]
    n, first = 0, None
    for nm, p, kd, _s in vs:
        if kd != "load":
            continue
        if p < sa:
            raise ValueError("%s 를 넣기 전에 쓰는 곳(%s줄)이 있어 인라인하지 않습니다" % (vid, T.line(p)))
        if p < sb:
            raise ValueError("넣는 식 안에서 %s 를 써 인라인하지 않습니다" % vid)
        pi = next(i for i, t in enumerate(S) if t["a"] == p)
        pv, nx = S[pi - 1], S[pi + 1] if pi + 1 < len(S) else {"x": "", "t": ""}
        free = (pv["x"] in ("(", ",", "=", "[") or pv["t"] in ("T_RETURN", "T_ECHO", "T_DOUBLE_ARROW")) and nx["x"] in (")", ",", ";", "]")
        edits.append((p, p + len(vid), e if simple or free else "(" + e + ")"))
        n += 1
        first = first or p
    ln = T.line(first) - (l2 - l1 + 1) if first else l1
    return {"text": _apply(T, edits), "cursor": {"line": max(ln, 1), "col": 1},
            "msg": "%s 를 %d곳에 인라인했습니다" % (vid, n) if n else "%s 는 쓰는 곳이 없어 넣는 줄만 지웠습니다" % vid}


def _top(ex):
    """괄호 밖(깊이 0) 토큰만 — 연산자가 있나 볼 때."""
    d, out = 0, []
    for t in ex:
        if t["x"] in ("(", "["):
            if d == 0:
                out.append(t)
            d += 1
        elif t["x"] in (")", "]"):
            d -= 1
            if d == 0:
                out.append(t)
        elif d == 0:
            out.append(t)
    return out


# ======================================================================= Ⓘ9 인자 바꾸기 (Ctrl+F6)
# 새 인자 목록을 글로 받는다: 순서 바꾸기·지우기·더하기. 새 인자는 「이름=기본값」 또는 「이름 := 부르는 곳에 넣을 값」.
# 부르는 곳(이 파일 + 작업 폴더의 같은 언어 파일)의 인자를 새 순서로 다시 쓴다 — *args·**kw·...$a 로 넘기는 곳은 건드리지 않고 알려 준다.

import hashlib  # noqa: E402

SIG_FILES = 300


def _sha(s):
    return hashlib.sha1(s.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def _split_top(s):
    """글을 맨 바깥 쉼표로 — 괄호·따옴표 안 쉼표는 그대로."""
    out, d, q, cur, i = [], 0, "", "", 0
    while i < len(s):
        ch = s[i]
        if q:
            cur += ch
            if ch == "\\" and i + 1 < len(s):
                cur += s[i + 1]
                i += 1
            elif ch == q:
                q = ""
        elif ch in "'\"":
            q = ch
            cur += ch
        elif ch in "([{":
            d += 1
            cur += ch
        elif ch in ")]}":
            d -= 1
            cur += ch
        elif ch == "," and d == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
        i += 1
    if cur.strip():
        out.append(cur)
    elif out:
        pass
    return [x.strip() for x in out]


def _take_callval(items):
    """「이름 := 값」 → (깨끗한 항목들, {i: 값})."""
    clean, cv = [], {}
    for i, it in enumerate(items):
        m = re.match(r"^(.*?)\s*:=\s*(.+)$", it, re.S)
        if m:
            clean.append(m.group(1).strip())
            cv[i] = m.group(2).strip()
        else:
            clean.append(it)
    return clean, cv


def _sig_new(old, new):
    """새 인자마다 new 표시·검사."""
    on = {p["name"] for p in old}
    for p in new:
        p["new"] = p["name"] not in on
        if not p["new"] and p.get("callval") is not None:
            raise ValueError("이미 있는 인자 %s 엔 「:= 값」을 못 씁니다 — 새 인자에만" % p["name"])
        if p["new"] and p.get("callval") is None and not p["default"]:
            raise ValueError("새 인자 %s 는 부르는 곳에 넣을 값이 필요합니다 — 「%s := 값」 또는 「%s=기본값」" % (p["name"], p["name"], p["name"]))
    gone = [p["name"] for p in old if p["name"] not in {q["name"] for q in new}]
    return gone


class _Calls:
    """한 글 안의 부르는 곳들 — call: {lp, rp(닫는 괄호 위치), args:[{a,b,va,kw,star}], line} · 바꾼 글을 안쪽부터 끼워 넣는다."""

    def __init__(self, T, calls, old, new, kwfmt):
        self.T, self.calls, self.old, self.new, self.kwfmt = T, sorted(calls, key=lambda c: c["lp"]), old, new, kwfmt
        self.skipped, self.done = [], 0
        self.memo = {}

    def splice(self, a, b):
        s, out, p = self.T.s, [], a
        for c in self.calls:
            if c["lp"] < p or c["rp"] >= b:
                continue
            out.append(s[p:c["lp"]])
            out.append(self.gen(c))
            p = c["rp"] + 1
        out.append(s[p:b])
        return "".join(out)

    def gen(self, c):
        k = id(c)
        if k in self.memo:
            return self.memo[k]
        r = self._gen(c)
        self.memo[k] = r
        return r

    def _gen(self, c):
        orig = lambda: "(" + self.splice(c["lp"] + 1, c["rp"]) + ")"  # noqa: E731
        bound, pi = {}, 0
        opos = [p for p in self.old if p["kind"] == "pos"]
        names = {p["name"] for p in self.old}
        for x in c["args"]:
            if x["star"]:
                self.skipped.append(c["line"])
                return orig()
            if x["kw"] is not None:
                if x["kw"] not in names or x["kw"] in bound:
                    self.skipped.append(c["line"])
                    return orig()
                bound[x["kw"]] = (self.splice(x["va"], x["b"]), "kw", self.splice(x["a"], x["b"]))
            else:
                if pi >= len(opos):
                    self.skipped.append(c["line"])
                    return orig()
                bound[opos[pi]["name"]] = (self.splice(x["a"], x["b"]), "pos", None)
                pi += 1
        out, positional = [], True
        for p in self.new:
            if not p["new"] and p["name"] in bound:
                v, form, full = bound[p["name"]]
            elif p["new"] and p.get("callval") is not None:
                v, form, full = p["callval"], "pos", None
            else:
                positional = False
                continue
            if positional and p["kind"] == "pos" and form == "pos":
                out.append(v)
            else:
                positional = False
                out.append(full if form == "kw" else self.kwfmt(p["name"], v))
        if out == [self.splice(x["a"], x["b"]) for x in c["args"]]:
            return orig()
        self.done += 1
        return "(" + ", ".join(out) + ")"

    def edits(self):
        res, p = [], -1
        for c in self.calls:
            if c["lp"] < p:
                continue                                   # 바깥 부르는 곳 안에 든 것 — 바깥 것이 끼워 넣는다
            g = self.gen(c)
            if g != self.T.s[c["lp"]:c["rp"] + 1]:
                res.append((c["lp"], c["rp"] + 1, g))
            p = c["rp"] + 1
        return res


def signature(lang, text, line, col, params=None, others=None, cur_path=""):
    """params 가 None 이면 {params, name} 만(이름 칸 기본값). 아니면 {text, cursor, msg, files:[{path, hash, text}], skipped}.
    others(name, ext) → [(상대 경로, 글)] — 작업 폴더에서 같은 언어 파일 중 그 이름이 든 것."""
    T = Text(str(text or ""))
    a = T.off(line, col)
    if lang == "python":
        return _py_sig(T, a, params, others, cur_path)
    if lang == "php":
        return _php_sig(T, a, params, others, cur_path)
    raise ValueError("파이썬·PHP 파일에서만 됩니다")


def _one(s):
    return re.sub(r"\s*\n\s*", " ", s).strip()


def _sig_msg(name, here, files, skipped):
    n_o = sum(x[1] for x in files)
    m = "%s 인자를 바꿨습니다 — 이 파일 %d곳" % (name, here)
    if files:
        m += " · 다른 파일 %d개 %d곳(열어 두었으니 보고 저장)" % (len(files), n_o)
    if skipped:
        m += " · 못 바꾼 곳 %d(풀어서 넘기는 등): %s" % (len(skipped), ", ".join(skipped[:6]))
    return m


# ---------------------------------------------------------------- 파이썬

def _py_def_at(tree, T, a):
    best = None
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            s = T.bcol(n.lineno, n.col_offset)
            e = T.bcol(n.body[0].lineno, n.body[0].col_offset) if n.body else s
            if s <= a <= e and (best is None or s > best[0]):
                best = (s, n)
    return best[1] if best else None


def _py_params(args, skip_first):
    if args.posonlyargs or args.vararg or args.kwarg:
        raise ValueError("/ · *args · **kwargs 가 있는 함수는 아직 못 바꿉니다")
    pos = list(args.args)[1 if skip_first else 0:]
    nd = len(args.defaults)
    allpos = list(args.args)
    out = []
    for p in pos:
        i = allpos.index(p)
        out.append({"name": p.arg, "kind": "pos", "default": i >= len(allpos) - nd, "node": p})
    for p, d in zip(args.kwonlyargs, args.kw_defaults):
        out.append({"name": p.arg, "kind": "kw", "default": d is not None, "node": p})
    return out


def _py_calls(T, tree, name, method, cls_name, mod=None):
    """이 이름을 부르는 곳 — method 면 x.name(…), 아니면 name(…) (mod 가 있으면 mod.name(…) 도)."""
    out = []
    for n in ast.walk(tree):
        if not isinstance(n, ast.Call):
            continue
        f = n.func
        if method:
            if not (isinstance(f, ast.Attribute) and f.attr == name):
                continue
            if cls_name and isinstance(f.value, ast.Name) and f.value.id == cls_name and method == "inst":
                continue                                   # Class.method(obj, …) — 첫 인자가 self 라 건너뜀
        else:
            ok = (isinstance(f, ast.Name) and f.id == name) or (mod and isinstance(f, ast.Attribute) and f.attr == name
                                                                 and isinstance(f.value, ast.Name) and f.value.id == mod)
            if not ok:
                continue
        fb = T.bcol(f.end_lineno, f.end_col_offset)
        lp = T.s.find("(", fb)
        rp = T.bcol(n.end_lineno, n.end_col_offset) - 1
        if lp < 0 or T.s[rp] != ")":
            continue
        args = []
        for x in n.args:
            s, e = _py_span(T, x)
            args.append({"a": s, "b": e, "va": s, "kw": None, "star": isinstance(x, ast.Starred)})
        for k in n.keywords:
            s, e = T.bcol(k.lineno, k.col_offset), T.bcol(k.end_lineno, k.end_col_offset)
            vs, _ = _py_span(T, k.value)
            args.append({"a": s, "b": e, "va": vs, "kw": k.arg, "star": k.arg is None})
        if len(n.args) == 1 and isinstance(n.args[0], ast.GeneratorExp) and not n.keywords:
            args[0]["star"] = True                         # f(x for x in y) — 괄호를 같이 쓴다
        args.sort(key=lambda x: x["a"])
        out.append({"lp": lp, "rp": rp, "args": args, "line": "%d" % n.lineno})
    return out


def _py_sig(T, a, params, others, cur_path):
    tree, par = _py_parse(T)
    fn = _py_def_at(tree, T, a)
    if not fn:
        raise ValueError("함수 머리(def 줄)에 커서를 두고 불러 주세요")
    deco = {d.id for d in fn.decorator_list if isinstance(d, ast.Name)}
    owner = par.get(fn)
    in_cls = isinstance(owner, ast.ClassDef)
    first = fn.args.args[0].arg if fn.args.args else ""
    method = None
    if in_cls and "staticmethod" not in deco:
        method = "cls" if "classmethod" in deco else "inst"
        if not fn.args.args:
            raise ValueError("self 가 없는 메서드입니다")
    elif in_cls:
        method = "static"
    old = _py_params(fn.args, method in ("inst", "cls"))
    hidden = fn.args.args[0] if method in ("inst", "cls") else None
    # 고칠 자리
    lp = T.s.find("(", T.bcol(fn.lineno, fn.col_offset) + len("def"))
    ends = [_py_span(T, p["node"])[1] for p in old] + [_py_span(T, d)[1] for d in fn.args.defaults] + \
           [_py_span(T, d)[1] for d in fn.args.kw_defaults if d is not None]
    if hidden is not None:
        ra = _py_span(T, hidden)[1]
        hd = fn.args.defaults and len(fn.args.args) == len(fn.args.defaults)
        if hd:
            ra = _py_span(T, fn.args.defaults[0])[1]
    elif old:
        ra = _py_span(T, old[0]["node"])[0]
        if old[0]["kind"] == "kw":
            ra = T.s.rfind("*", lp, ra)
    else:
        ra = lp + 1
    rb = max(ends) if old else ra
    cur_txt = _one(T.s[ra:rb].lstrip(", ") if hidden is not None else T.s[ra:rb])
    if params is None:
        return {"params": cur_txt, "name": fn.name}
    items, cv = _take_callval(_split_top(str(params)))
    clean = ", ".join(items)
    try:
        nf = ast.parse("def _f(%s%s): pass" % ("self, " if hidden is not None else "", clean)).body[0]
    except SyntaxError as e:
        raise ValueError("새 인자 목록에 문법 오류가 있습니다: %s" % e.msg)
    new = _py_params(nf.args, hidden is not None)
    idx = [i for i, it in enumerate(items) if it != "*"]
    if len(new) != len(idx):
        raise ValueError("인자 하나에 하나씩 써 주세요(쉼표로)")
    for i, p in zip(idx, new):
        p["callval"] = cv.get(i)
        p.pop("node", None)
    gone = _sig_new(old, new)
    kwf = lambda n, v: "%s=%s" % (n, v)  # noqa: E731
    cls_name = owner.name if in_cls else None
    C = _Calls(T, _py_calls(T, tree, fn.name, method if method in ("inst", "cls") else (method and "static"), cls_name), old, new, kwf)
    edits = C.edits()
    edits.append((ra, rb, (", " + clean if clean else "") if hidden is not None else clean))
    files = []
    if others:
        stem = (cur_path.replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[0]) if cur_path else ""
        for rp_, txt in others(fn.name, ".py")[:SIG_FILES]:
            try:
                T2 = Text(txt)
                t2 = ast.parse(T2.s)
            except (SyntaxError, ValueError):
                continue
            if method:
                calls = _py_calls(T2, t2, fn.name, method, cls_name)
            else:
                imp = any(isinstance(x, ast.ImportFrom) and any(al.name == fn.name and not al.asname for al in x.names) for x in ast.walk(t2))
                if imp:
                    calls = _py_calls(T2, t2, fn.name, None, None, stem or None)
                elif stem:
                    calls = [c for c in _py_calls(T2, t2, fn.name, None, None, stem)]
                    calls = [c for c in calls if T2.s[:c["lp"]].rstrip().endswith(stem + "." + fn.name)]
                else:
                    calls = []
            if not calls:
                continue
            C2 = _Calls(T2, calls, old, new, kwf)
            e2 = C2.edits()
            C.skipped += ["%s:%s" % (rp_, x) for x in C2.skipped]
            if e2:
                files.append((rp_, C2.done, {"path": rp_, "hash": _sha(txt), "text": _apply(T2, e2)}))
    here_skip = [("%s줄" % x) for x in C.skipped if ":" not in x] + [x for x in C.skipped if ":" in x]
    msg = _sig_msg(fn.name, C.done, [(f[0], f[1]) for f in files], here_skip)
    if gone:
        msg += " · 뺀 인자: " + ", ".join(gone) + "(몸통에서 쓰던 곳은 직접)"
    return {"text": _apply(T, edits), "cursor": {"line": fn.lineno, "col": 1}, "msg": msg,
            "files": [f[2] for f in files], "skipped": here_skip}


# ---------------------------------------------------------------- PHP

_PHP_CALLOP = ("T_OBJECT_OPERATOR", "T_NULLSAFE_OBJECT_OPERATOR", "T_DOUBLE_COLON")


def _php_match(S, k):
    """S[k] 가 ( 일 때 짝 ) 의 S 번호."""
    d = 0
    for j in range(k, len(S)):
        x = S[j]["x"]
        if x in ("(", "[") or S[j]["t"] in _OPEN:
            d += 1
        elif x in (")", "]", "}"):
            d -= 1
            if d == 0:
                return j
    return -1


def _php_parts(S, k, j):
    """( S[k] … S[j] ) 안을 맨 바깥 쉼표로 → [(첫 S 번호, 끝 S 번호)]."""
    out, d, st = [], 0, k + 1
    for m in range(k + 1, j):
        x = S[m]["x"]
        if x in ("(", "[") or S[m]["t"] in _OPEN:
            d += 1
        elif x in (")", "]", "}"):
            d -= 1
        elif x == "," and d == 0:
            out.append((st, m - 1))
            st = m + 1
    if st <= j - 1:
        out.append((st, j - 1))
    return [(a, b) for a, b in out if a <= b]


def _php_calls(T, toks, name, method):
    S = _sig(toks)
    ln, out = name.lower(), []
    for k, t in enumerate(S):
        if t["t"] not in ("T_STRING", "T_NAME_QUALIFIED", "T_NAME_FULLY_QUALIFIED"):
            continue
        if t["x"].lower().rsplit("\\", 1)[-1] != ln or k + 1 >= len(S) or S[k + 1]["x"] != "(":
            continue
        pv = S[k - 1]["t"] if k else ""
        if method and pv not in _PHP_CALLOP:
            continue
        if not method and (pv in _PHP_CALLOP or pv in ("T_FUNCTION", "T_NEW", "T_CONST") or (pv == "&" and k > 1 and S[k - 2]["t"] == "T_FUNCTION")):
            continue
        if method and pv == "T_FUNCTION":
            continue
        j = _php_match(S, k + 1)
        if j < 0:
            continue
        args = []
        for a_, b_ in _php_parts(S, k + 1, j):
            f = S[a_]
            kw = None
            va = f["a"]
            if a_ + 1 <= b_ and S[a_ + 1]["x"] == ":" and re.match(r"^[A-Za-z_\x80-￿][\w\x80-￿]*$", f["x"]):
                kw = "$" + f["x"]
                va = S[a_ + 2]["a"] if a_ + 2 <= b_ else S[a_ + 1]["b"]
            args.append({"a": f["a"], "b": S[b_]["b"], "va": va, "kw": kw, "star": f["t"] == "T_ELLIPSIS"})
        out.append({"lp": S[k + 1]["a"], "rp": S[j]["a"], "args": args, "line": "%d" % T.line(t["a"])})
    return out


def _php_param_list(items):
    out = []
    for it in items:
        m = re.search(r"\$([A-Za-z_\x80-￿][\w\x80-￿]*)", it)
        if not m:
            raise ValueError("인자에 $이름 이 없습니다: %s" % it)
        if "..." in it[:m.start()]:
            raise ValueError("...$가변 인자가 있는 함수는 아직 못 바꿉니다")
        rest = it[m.end():]
        out.append({"name": "$" + m.group(1), "kind": "pos", "default": bool(re.match(r"\s*=(?!=)", rest))})
    if len({p["name"] for p in out}) != len(out):
        raise ValueError("같은 이름 인자가 둘입니다")
    return out


def _php_sig(T, a, params, others, cur_path):
    toks = _php_toks(T)
    st = _php_struct(toks)
    fs = [r for r in st if r["kind"] == "fn" and not r["closure"] and r["a"] <= a <= r["ba"]]
    if not fs:
        raise ValueError("함수 머리(function 줄)에 커서를 두고 불러 주세요")
    fn = max(fs, key=lambda r: r["a"])
    S = _sig(toks)
    k = next(i for i, t in enumerate(S) if t["a"] >= fn["fa"] and t["x"] == "(")
    j = _php_match(S, k)
    lp, rp = S[k]["b"], S[j]["a"]
    cur_txt = _one(T.s[lp:rp]).rstrip(",").strip()
    if params is None:
        return {"params": cur_txt, "name": fn["name"]}
    old = _php_param_list([_one(T.s[S[x]["a"]:S[y]["b"]]) for x, y in _php_parts(S, k, j)])
    items, cv = _take_callval(_split_top(str(params)))
    new = _php_param_list(items)
    for i, p in enumerate(new):
        p["callval"] = cv.get(i)
        if i and new[i - 1]["default"] and not p["default"]:
            raise ValueError("기본값 있는 인자(%s) 뒤에 기본값 없는 인자(%s)를 둘 수 없습니다" % (new[i - 1]["name"], p["name"]))
    gone = _sig_new(old, new)
    kwf = lambda n, v: "%s: %s" % (n[1:], v)  # noqa: E731
    method = bool(fn.get("cls"))
    C = _Calls(T, [c for c in _php_calls(T, toks, fn["name"], method) if not (lp <= c["lp"] < rp)], old, new, kwf)
    edits = C.edits()
    edits.append((lp, rp, ", ".join(items)))
    files = []
    if others:
        for rp_, txt in others(fn["name"], ".php")[:SIG_FILES]:
            T2 = Text(txt)
            try:
                t2 = _php_toks(T2)
            except ValueError:
                continue
            calls = _php_calls(T2, t2, fn["name"], method)
            if not calls:
                continue
            C2 = _Calls(T2, calls, old, new, kwf)
            e2 = C2.edits()
            C.skipped += ["%s:%s" % (rp_, x) for x in C2.skipped]
            if e2:
                files.append((rp_, C2.done, {"path": rp_, "hash": _sha(txt), "text": _apply(T2, e2)}))
    here_skip = [("%s줄" % x) for x in C.skipped if ":" not in x] + [x for x in C.skipped if ":" in x]
    msg = _sig_msg(fn["name"], C.done, [(f[0], f[1]) for f in files], here_skip)
    if gone:
        msg += " · 뺀 인자: " + ", ".join(gone) + "(몸통에서 쓰던 곳은 직접)"
    return {"text": _apply(T, edits), "cursor": {"line": T.line(fn["fa"]), "col": 1}, "msg": msg,
            "files": [f[2] for f in files], "skipped": here_skip}


# ======================================================================= Ⓘ9 다른 파일로 옮기기 (F6, 파이썬)
# 맨 바깥 함수·클래스 하나를 다른 .py 로 — 쓰는 import 는 따라가고, 원래 파일의 것을 쓰면 「from 원래 import …」,
# 원래 파일이 여전히 쓰면 원래 파일에 「from 새 import 이름」, 작업 폴더의 「from 원래 import 이름」 은 새 모듈로 고친다.

import os.path as _osp  # noqa: E402


def _modname(rel, importer_rel):
    """rel 파일을 importer 가 부를 때 쓸 모듈 이름 — 같은 폴더면 파일 이름, 아니면 작업 폴더 기준 점 경로."""
    rel = rel.replace("\\", "/")
    d, fn = _osp.dirname(rel), _osp.basename(rel)
    stem = fn[:-3] if fn.endswith(".py") else fn
    if d == _osp.dirname(importer_rel.replace("\\", "/")):
        return stem
    parts = [x for x in d.split("/") if x] + ([] if stem == "__init__" else [stem])
    return ".".join(parts)


def _py_top(tree, T, a):
    ln = T.line(a)
    for n in tree.body:
        s = n.decorator_list[0].lineno if getattr(n, "decorator_list", None) else n.lineno
        if s <= ln <= n.end_lineno:
            return n
    return None


def _imp_line(node, alias):
    if isinstance(node, ast.Import):
        return "import %s%s" % (alias.name, " as " + alias.asname if alias.asname else "")
    return "from %s%s import %s%s" % ("." * node.level, node.module or "", alias.name, " as " + alias.asname if alias.asname else "")


def _imp_insert_at(T, tree):
    """import 를 넣을 줄(그 줄 앞에) — 마지막 맨 바깥 import 다음, 없으면 독스트링·__future__ 다음."""
    last = 0
    for i, n in enumerate(tree.body):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            last = n.end_lineno
        elif i == 0 and isinstance(n, ast.Expr) and isinstance(getattr(n, "value", None), ast.Constant) and isinstance(n.value.value, str):
            last = n.end_lineno
        else:
            break
    return last + 1


def _add_imports(T, tree, lines):
    """없는 import 줄만 더한 새 글."""
    have = set(x.strip() for x in T.s.split("\n"))
    add = [x for x in lines if x not in have]
    if not add:
        return T.s, 0
    ln = _imp_insert_at(T, tree)
    at = T.lstart(ln) if ln <= len(T.starts) else len(T.s)
    pre = T.s[:at]
    if pre and not pre.endswith("\n"):
        pre += "\n"
    rest = T.s[at:]
    blank = "\n" if rest.strip() and not rest.startswith(("\n", "import ", "from ")) else ""
    return pre + "\n".join(add) + "\n" + blank + rest, len(add)


def _rest_names(tree, n):
    out = set()
    for x in tree.body:
        if x is not n:
            out |= {y.id for y in ast.walk(x) if isinstance(y, ast.Name)}
    return out


def move(lang, text, line, col, target, cur_path, others=None, read_target=None):
    """→ {text, cursor, msg, files:[{path, hash|None, text, create}]} · target 이 None 이면 {name, target(추천)}."""
    if lang == "php":
        return php_move(text, line, col, target, cur_path, others, read_target)
    if lang != "python":
        raise ValueError("다른 파일로 옮기기는 파이썬(.py)·PHP(.php)만 됩니다")
    T = Text(str(text or ""))
    tree, par = _py_parse(T)
    n = _py_top(tree, T, T.off(line, col))
    if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        raise ValueError("맨 바깥 함수·클래스 머리에 커서를 두고 불러 주세요")
    name, cur_path = n.name, (cur_path or "").replace("\\", "/")
    d = _osp.dirname(cur_path)
    if target is None:
        return {"name": name, "target": (d + "/" if d else "") + name.lower() + ".py"}
    target = str(target).strip().replace("\\", "/").strip("/")
    if "/" not in target and d:
        target = d + "/" + target
    if not target.endswith(".py"):
        target += ".py"
    if target == cur_path:
        raise ValueError("같은 파일입니다")
    # 옮길 줄 — 바로 위에 붙은 주석 줄까지
    s_ln = n.decorator_list[0].lineno if n.decorator_list else n.lineno
    while s_ln > 1 and T.s[T.lstart(s_ln - 1):T.lend(s_ln - 1)].lstrip().startswith("#"):
        s_ln -= 1
    a, b = T.lstart(s_ln), T.lend(n.end_lineno)
    block = T.s[a:b].rstrip("\n") + "\n"
    # 원래 파일 맨 바깥 이름
    imps, defs = {}, set()
    for x in tree.body:
        if isinstance(x, (ast.Import, ast.ImportFrom)):
            for al in x.names:
                if al.name != "*":
                    imps[(al.asname or al.name).split(".")[0]] = (x, al)
        elif isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            defs.add(x.name)
        elif isinstance(x, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            for t in (x.targets if isinstance(x, ast.Assign) else [x.target]):
                for nm in ast.walk(t):
                    if isinstance(nm, ast.Name):
                        defs.add(nm.id)
    used_in = {x.id for x in ast.walk(n) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Load)}
    rest_used = set()
    for x in tree.body:
        if x is n:
            continue
        rest_used |= {y.id for y in ast.walk(x) if isinstance(y, ast.Name)}
    notes = []
    tmod_from_src = _modname(target, cur_path)
    smod_from_tgt = _modname(cur_path, target)
    # 새 파일에 넣을 import
    need, rel_warn = [], False
    for nm in sorted(used_in & set(imps)):
        node, al = imps[nm]
        if isinstance(node, ast.ImportFrom) and node.level and _osp.dirname(target) != d:
            rel_warn = True
        need.append(_imp_line(node, al))
    back = sorted((used_in & defs) - {name})
    if back and name in _rest_names(tree, n):
        raise ValueError("%s 가 %s 를 쓰고 원래 파일도 %s 를 써서 두 파일이 서로 import 하게 됩니다(순환) — %s 를 먼저 옮기거나 따로 두세요"
                         % (name, ", ".join(back), name, ", ".join(back)))
    if back:
        need.append("from %s import %s" % (smod_from_tgt, ", ".join(back)))
    # 원래 파일: 덩어리 빼고, 아직 쓰면 import, 이제 안 쓰는 import 한 줄짜리는 지움
    edits = [(a, b, "")]
    for nm, (node, al) in imps.items():
        if nm in used_in and nm not in rest_used and len(node.names) == 1 and node.lineno == node.end_lineno and node.col_offset == 0:
            edits.append((T.lstart(node.lineno), T.lend(node.lineno), ""))
    src = _apply(Text(T.s), [(x, y, z) for x, y, z in edits]).replace("\r\n", "\n")
    src = re.sub(r"\n{4,}", "\n\n\n", src)
    still = name in rest_used
    if still:
        T2 = Text(src)
        try:
            src, _ = _add_imports(T2, ast.parse(T2.s), ["from %s import %s" % (tmod_from_src, name)])
        except SyntaxError:
            raise ValueError("옮긴 뒤 원래 파일을 읽지 못했습니다")
    # 새 파일
    files = []
    tgt_txt = read_target(target) if read_target else None
    if tgt_txt is None:
        head = "\n".join(need) + "\n\n\n" if need else ""
        files.append({"path": target, "hash": None, "create": True, "text": head + block})
    else:
        TT = Text(tgt_txt)
        try:
            tt = ast.parse(TT.s)
        except SyntaxError:
            raise ValueError("%s 에 문법 오류가 있어 못 합니다" % target)
        if any(isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and x.name == name for x in tt.body):
            raise ValueError("%s 에 이미 %s 가 있습니다" % (target, name))
        body, _ = _add_imports(TT, tt, need)
        body = body.rstrip("\n") + ("\n\n\n" if body.strip() else "") + block
        files.append({"path": target, "hash": _sha(tgt_txt), "create": False, "text": body.replace("\n", TT.nl) if TT.nl != "\n" else body})
    # 다른 파일의 from 원래 import 이름
    n_other = 0
    if others:
        for rp_, txt in others(name, ".py")[:SIG_FILES]:
            if rp_ in (target, cur_path):
                continue
            Tx = Text(txt)
            try:
                tx = ast.parse(Tx.s)
            except SyntaxError:
                continue
            smod = _modname(cur_path, rp_)
            ed = []
            for x in ast.walk(tx):
                if not (isinstance(x, ast.ImportFrom) and any(al.name == name for al in x.names)):
                    continue
                if x.level or x.module not in (smod, _modname(cur_path, "")):
                    if x.level:
                        notes.append("%s:%d 상대 import 는 직접" % (rp_, x.lineno))
                    continue
                if x.lineno != x.end_lineno:
                    notes.append("%s:%d 여러 줄 import 는 직접" % (rp_, x.lineno))
                    continue
                ind = Tx.s[Tx.lstart(x.lineno):Tx.bcol(x.lineno, x.col_offset)]
                mine = [al for al in x.names if al.name == name]
                left = [al for al in x.names if al.name != name]
                new_mod = _modname(target, rp_)
                lines = []
                if left:
                    lines.append(ind + _imp_line(x, left[0]).split(" import ")[0] + " import " + ", ".join(al.name + (" as " + al.asname if al.asname else "") for al in left))
                lines.append(ind + "from %s import %s" % (new_mod, ", ".join(al.name + (" as " + al.asname if al.asname else "") for al in mine)))
                ed.append((Tx.bcol(x.lineno, x.col_offset) - len(ind), Tx.bcol(x.end_lineno, x.end_col_offset), "\n".join(lines)))
            if any(isinstance(y, ast.Attribute) and y.attr == name and isinstance(y.value, ast.Name) and y.value.id == smod.split(".")[-1] for y in ast.walk(tx)):
                notes.append("%s 의 %s.%s 는 직접" % (rp_, smod.split(".")[-1], name))
            if ed:
                files.append({"path": rp_, "hash": _sha(txt), "create": False, "text": _apply(Tx, ed)})
                n_other += 1
    src = re.sub(r"\n{4,}", "\n\n\n", src)
    if rel_warn:
        notes.append("상대 import 를 그대로 옮겼으니 확인")
    msg = "%s 를 %s 로 옮겼습니다%s%s" % (name, target, " · import 고친 파일 %d개" % n_other if n_other else "", " · " + " · ".join(notes[:5]) if notes else "")
    out = src.replace("\n", T.nl) if T.nl != "\n" else src
    cl = min(s_ln, out.count(T.nl) + 1)
    return {"text": out, "cursor": {"line": max(cl, 1), "col": 1}, "msg": msg, "files": files, "notes": notes}


# ---------------------------------------------------------------- PHP 옮기기
# 맨 바깥 함수·클래스(인터페이스·트레이트·enum) 하나를 다른 .php 로 — 앞에 붙은 /** */·#[속성]·final/abstract 까지.
# 쓰는 use 줄은 따라가고, 원래 파일이 여전히 쓰면 네임스페이스가 다를 때 use 를, 함수거나 네임스페이스 없는 파일이면
# require_once __DIR__ . '/…' 를 더한다. 네임스페이스가 바뀌면 작업 폴더의 「use 옛NS\이름;」 을 새 이름으로 고친다.

_PHP_NAME = ("T_STRING", "T_NAME_QUALIFIED", "T_NAME_FULLY_QUALIFIED", "T_NAME_RELATIVE")
_PHP_NOTREF = ("T_OBJECT_OPERATOR", "T_NULLSAFE_OBJECT_OPERATOR", "T_DOUBLE_COLON", "T_FUNCTION", "T_CLASS", "T_INTERFACE",
               "T_TRAIT", "T_ENUM", "T_CONST", "T_NAMESPACE", "T_GOTO", "T_AS", "T_INSTEADOF")


def _php_file(T):
    """맨 바깥 모양 — {toks, S, ns, ns_b, uses:[{alias, kind, full, a, b, n}], use_b, open_b, tops, consts, skip:[(a,b)]}."""
    toks = _php_toks(T)
    S = _sig(toks)
    info = {"toks": toks, "S": S, "ns": "", "ns_b": None, "uses": [], "use_b": None, "req_b": None, "open_b": None, "consts": set(), "skip": []}
    for t in toks:
        if t["t"] in ("T_OPEN_TAG", "T_OPEN_TAG_WITH_ECHO"):
            info["open_b"] = t["b"]
            break
    depth, k, seen_ns, seen_def = 0, 0, False, False
    while k < len(S):
        t = S[k]
        ty = t["t"]
        if depth == 0 and ty == "T_NAMESPACE" and k + 1 < len(S) and S[k + 1]["t"] != "T_NS_SEPARATOR":
            j, nm = k + 1, ""
            while j < len(S) and S[j]["x"] not in (";", "{"):
                nm += S[j]["x"]
                j += 1
            if j < len(S) and S[j]["x"] == "{":
                raise ValueError("중괄호 namespace { } 파일은 아직 못 옮깁니다")
            if seen_ns:
                raise ValueError("namespace 가 여러 개인 파일은 아직 못 옮깁니다")
            seen_ns, info["ns"] = True, nm.strip("\\")
            info["ns_b"] = S[j]["b"] if j < len(S) else t["b"]
            info["skip"].append((t["a"], info["ns_b"]))
            k = j + 1
            continue
        if depth == 0 and ty == "T_USE":
            j = k + 1
            while j < len(S) and S[j]["x"] != ";":
                j += 1
            part = S[k + 1:j]
            kind = "class"
            if part and part[0]["t"] in ("T_FUNCTION", "T_CONST"):
                kind = "function" if part[0]["t"] == "T_FUNCTION" else "const"
                part = part[1:]
            body = re.sub(r"\s*\\\s*", "\\\\", " ".join(x["x"] for x in part))
            if "{" in body:
                pre, inner = body.split("{", 1)
                items = [pre.strip() + i.strip() for i in inner.rstrip("} ").split(",") if i.strip()]
            else:
                items = [i.strip() for i in body.split(",") if i.strip()]
            b = S[j]["b"] if j < len(S) else S[-1]["b"]
            for it in items:
                m = re.match(r"^\\?([\w\\]+?)(?:\s+as\s+(\w+))?$", it, re.I)
                if m:
                    full = m.group(1)
                    info["uses"].append({"alias": m.group(2) or full.split("\\")[-1], "kind": kind, "full": full,
                                         "a": t["a"], "b": b, "n": len(items)})
            info["use_b"], k = b, j + 1
            info["skip"].append((t["a"], b))
            continue
        if depth == 0 and ty in ("T_REQUIRE_ONCE", "T_REQUIRE", "T_INCLUDE", "T_INCLUDE_ONCE") and not seen_def:
            j = k + 1
            while j < len(S) and S[j]["x"] != ";":
                j += 1
            if j < len(S):
                info["req_b"] = S[j]["b"]
        if depth == 0 and ty in ("T_FUNCTION", "T_CLASS", "T_INTERFACE", "T_TRAIT", "T_ENUM"):
            seen_def = True
        if depth == 0 and ty == "T_CONST" and k + 1 < len(S):
            info["consts"].add(S[k + 1]["x"])
        if ty in _OPEN:
            depth += 1
        elif ty == "}":
            depth = max(depth - 1, 0)
        k += 1
    struct = _php_struct(toks)
    info["tops"] = [r for r in struct if re.match(r"^[A-Za-z_\x80-￿][\w\x80-￿]*$", r.get("name") or "")
                    and not r.get("closure") and not any(o is not r and o["ba"] < r["a"] and r["bb"] <= o["bb"] for o in struct)]
    return info


def _php_head(info, r):
    """그 정의가 시작하는 글자 위치 — final·abstract·readonly, #[속성], 바로 위 /** */ 까지."""
    S = info["S"]
    k = next(i for i, t in enumerate(S) if t["a"] >= r["a"])
    while k > 0 and S[k - 1]["t"] in ("T_FINAL", "T_ABSTRACT", "T_READONLY"):
        k -= 1
    while k > 0 and S[k - 1]["x"] == "]":                 # #[...] 를 거슬러
        j, d = k - 1, 0
        while j >= 0:
            if S[j]["x"] == "]":
                d += 1
            elif S[j]["x"] == "[" or S[j]["t"] == "T_ATTRIBUTE":
                d -= 1
                if d == 0:
                    break
            j -= 1
        if j < 0 or S[j]["t"] != "T_ATTRIBUTE":
            break
        k = j
    a = S[k]["a"]
    toks = info["toks"]
    i = S[k]["i"] - 1
    while i >= 0 and toks[i]["t"] == "T_WHITESPACE" and toks[i]["x"].count("\n") <= 1:
        i -= 1
    if i >= 0 and toks[i]["t"] == "T_DOC_COMMENT":
        a = toks[i]["a"]
    return a


def _php_refs(info, lo, hi, skip=()):
    """lo~hi 사이에서 이름으로 쓰인 것 → [(이름, 함수 부르기?)] — ->x·::x·정의 이름·use 줄은 뺀다."""
    S, out = info["S"], []
    for k, t in enumerate(S):
        if t["a"] < lo or t["b"] > hi or t["t"] not in _PHP_NAME:
            continue
        if any(a <= t["a"] < b for a, b in skip):
            continue
        if k and S[k - 1]["t"] in _PHP_NOTREF:
            continue
        if k + 1 < len(S) and S[k + 1]["x"] == ":" and t["t"] == "T_STRING":   # 이름 붙인 인자·goto 표지
            continue
        call = k + 1 < len(S) and S[k + 1]["x"] == "(" and not (k and S[k - 1]["t"] == "T_NEW")
        out.append((t["x"], call))
    return out


def _php_lines_at(T, info, lines, pad_after=True):
    """use·require 줄을 넣을 (위치, 글) — 마지막 맨 바깥 use 다음, 없으면 namespace 다음, 없으면 <?php 다음."""
    have = set(x.strip() for x in T.s.split("\n"))
    add = [x for x in lines if x not in have]
    if not add:
        return None
    anchor = max([x for x in (info["use_b"], info["req_b"]) if x is not None] or [-1])
    if anchor >= 0:
        at, pre = T.lend(T.line(anchor - 1)), ""
    elif info["ns_b"] is not None:
        at, pre = T.lend(T.line(info["ns_b"] - 1)), "\n"
    else:
        ob = info["open_b"] or 0
        at = ob if T.s[ob - 1:ob] == "\n" else T.lend(T.line(max(ob - 1, 0)))
        pre = "\n"
    nxt = T.s[at:at + 1]
    post = "\n" if pad_after and nxt and nxt != "\n" else ""
    return at, pre + "\n".join(add) + "\n" + post


def _php_use_line(kind, full, alias=None):
    k = "" if kind == "class" else kind + " "
    tail = " as " + alias if alias and alias.lower() != full.split("\\")[-1].lower() else ""
    return "use %s%s%s;" % (k, full, tail)


def _php_rel(frm, to):
    import posixpath
    r = posixpath.relpath(to, posixpath.dirname(frm) or ".")
    return "require_once __DIR__ . '/%s';" % r


def php_move(text, line, col, target, cur_path, others=None, read_target=None):
    T = Text(str(text or ""))
    info = _php_file(T)
    at = T.off(line, col)
    n = None
    for r in info["tops"]:
        if _php_head(info, r) <= at <= r["bb"] or T.lstart(T.line(_php_head(info, r))) <= at < T.lend(T.line(r["bb"] - 1)):
            n = r
            break
    if not n:
        raise ValueError("맨 바깥 함수·클래스 안에 커서를 두고 불러 주세요")
    name, isfn = n["name"], n["kind"] == "fn"
    cur_path = (cur_path or "").replace("\\", "/")
    d = _osp.dirname(cur_path)
    if target is None:
        return {"name": name, "target": (d + "/" if d else "") + name + ".php"}
    target = str(target).strip().replace("\\", "/").strip("/")
    if "/" not in target and d:
        target = d + "/" + target
    if not target.lower().endswith(".php"):
        target += ".php"
    if target == cur_path:
        raise ValueError("같은 파일입니다")
    ns, low = info["ns"], name.lower()
    # 옮길 덩어리 — 머리 줄 처음부터 끝 } 줄 끝까지, 뒤따르는 빈 줄도 같이 빼서 빈 줄이 겹치지 않게
    h = _php_head(info, n)
    a, b = T.lstart(T.line(h)), T.lend(T.line(n["bb"] - 1))
    if T.s[T.lstart(T.line(h)):h].strip() or T.s[n["bb"]:b].strip():
        raise ValueError("그 정의와 같은 줄에 다른 글이 있어 못 옮깁니다 — 줄을 나눈 뒤 해 주세요")
    block = T.s[a:b].rstrip("\n") + "\n"
    prev_blank = T.s[max(a - 2, 0):a] == "\n\n"
    while prev_blank and b < len(T.s) and T.s[b] == "\n":
        b += 1
    # 덩어리가 쓰는 것 · 나머지가 쓰는 것
    used = _php_refs(info, a, b)
    rest = _php_refs(info, 0, a, info["skip"]) + _php_refs(info, b, len(T.s), info["skip"])
    first = lambda nm: nm.lstrip("\\").split("\\")[0].lower() if not nm.startswith("\\") else None  # noqa: E731

    def hits(refs, u):
        for nm, call in refs:
            f = first(nm)
            if f is None:
                continue
            if u["kind"] == "const":
                if nm.split("\\")[0] == u["alias"] and not call:
                    return True
            elif u["kind"] == "function":
                if f == u["alias"].lower() and call and "\\" not in nm:
                    return True
            elif f == u["alias"].lower() and ("\\" in nm or not call):
                return True
        return False
    need = [_php_use_line(u["kind"], u["full"], u["alias"]) for u in info["uses"] if hits(used, u)]
    dead = [u for u in info["uses"] if hits(used, u) and not hits(rest, u) and u["n"] == 1]
    defs = {r["name"].lower(): r["kind"] for r in info["tops"] if r is not n}
    back = sorted({nm for nm, call in used if "\\" not in nm and nm.lower() in defs}, key=str.lower)
    back_c = sorted({nm for nm, call in used if "\\" not in nm and not call and nm in info["consts"]})
    still = any(nm.lower() == low and (call if isfn else not call) for nm, call in rest if "\\" not in nm.lstrip("\\") or nm.lower().endswith("\\" + low))
    notes = []
    # 옮겨 갈 파일
    tgt_txt = read_target(target) if read_target else None
    t_ns = ns
    files = []
    if tgt_txt is not None:
        TT = Text(tgt_txt)
        ti = _php_file(TT)
        t_ns = ti["ns"]
        if any(r["name"].lower() == low for r in ti["tops"]):
            raise ValueError("%s 에 이미 %s 가 있습니다" % (target, name))
    diff_ns = t_ns != ns
    if diff_ns:
        for nm in back:
            if ns:
                need.append(_php_use_line("function" if defs[nm.lower()] == "fn" else "class", ns + "\\" + nm))
            elif defs[nm.lower()] != "fn":
                need.append("use %s;" % nm)
        for nm in back_c:
            if ns:
                need.append(_php_use_line("const", ns + "\\" + nm))
        notes.append("네임스페이스가 %s → %s 로 바뀌니 같은 네임스페이스 이름은 확인" % (ns or "(없음)", t_ns or "(없음)"))
    fn_back = [nm for nm in back if defs[nm.lower()] == "fn"]
    if fn_back and not diff_ns:
        notes.append("원래 파일의 함수 %s 를 쓰니 불러오기(require) 확인" % ", ".join(fn_back[:3]))
    if back_c and not diff_ns:
        notes.append("원래 파일의 상수 %s 를 쓰니 확인" % ", ".join(back_c[:3]))
    if tgt_txt is None:
        head = "<?php\n\n" + ("namespace %s;\n\n" % t_ns if t_ns else "")
        files.append({"path": target, "hash": None, "create": True, "text": head + ("\n".join(dict.fromkeys(need)) + "\n\n" if need else "") + block})
    else:
        ed = []
        ins = _php_lines_at(TT, ti, list(dict.fromkeys(need)))
        if ins:
            ed.append((ins[0], ins[0], ins[1]))
        last = ti["S"][-1] if ti["S"] else None
        if last and last["t"] == "T_CLOSE_TAG":
            p = TT.lstart(TT.line(last["a"]))
            if TT.s[p:last["a"]].strip():
                raise ValueError("%s 끝의 ?> 앞 줄에 다른 글이 있어 못 넣습니다" % target)
            ed.append((p, p, "\n" + block))
        else:
            tail = TT.s.rstrip("\n")
            ed.append((len(tail), len(TT.s), "\n\n" + block))
        files.append({"path": target, "hash": _sha(tgt_txt), "create": False, "text": _apply(TT, ed)})
    # 원래 파일
    edits = [(a, b, "")]
    for u in dead:
        la, lb = T.lstart(T.line(u["a"])), T.lend(T.line(u["b"] - 1))
        if not T.s[la:u["a"]].strip() and not T.s[u["b"]:lb].strip():
            edits.append((la, lb, ""))
    if still:
        add = []
        if diff_ns:
            if t_ns:
                add.append(_php_use_line("function" if isfn else "class", t_ns + "\\" + name))
            elif not isfn:
                add.append("use %s;" % name)
        if isfn or not ns:
            if _osp.basename(target).lower() not in T.s.lower():
                add.append(_php_rel(cur_path, target))
        elif not diff_ns:
            notes.append("원래 파일이 %s 를 계속 씁니다 — 자동 불러오기(autoload) 확인" % name)
        ins = _php_lines_at(T, info, add)
        if ins and not any(x < ins[0] < y for x, y, _ in edits):
            edits.append((ins[0], ins[0], ins[1]))
    src = _apply(Text(T.s), edits).replace("\r\n", "\n")
    if "\n\n\n" not in T.s:                       # 원래 빈 줄 두 개짜리가 없던 파일이면 지운 자리 빈 줄을 하나로
        src = re.sub(r"\n{3,}", "\n\n", src)
    # 작업 폴더의 use 옛NS\이름 → 새 이름
    n_other = 0
    if others and diff_ns and ns:
        pat = re.compile(r"^([ \t]*use[ \t]+(?:function[ \t]+)?)\\?" + re.escape(ns + "\\" + name) + r"(?=[ \t]*(?:;|[ \t]as[ \t]|,))",
                         re.I | re.M)
        new_full = (t_ns + "\\" if t_ns else "") + name
        for rp_, txt in others(name, ".php")[:SIG_FILES]:
            if rp_ in (target, cur_path):
                continue
            new = pat.sub(lambda m: m.group(1) + new_full, txt)
            if new != txt:
                files.append({"path": rp_, "hash": _sha(txt), "create": False, "text": new})
                n_other += 1
    elif others and (isfn or not ns):
        k = sum(1 for rp_, txt in others(name, ".php")[:SIG_FILES] if rp_ not in (target, cur_path)
                and re.search(r"(?<![\w$>:])" + re.escape(name) + r"\s*(\(|::)", txt, re.I))
        if k:
            notes.append("다른 파일 %d곳이 %s 를 씁니다 — require 확인" % (k, name))
    msg = "%s 를 %s 로 옮겼습니다%s%s" % (name, target, " · use 고친 파일 %d개" % n_other if n_other else "", " · " + " · ".join(notes[:5]) if notes else "")
    out = src.replace("\n", T.nl) if T.nl != "\n" else src
    cl = min(T.line(a), out.count(T.nl) + 1)
    return {"text": out, "cursor": {"line": max(cl, 1), "col": 1}, "msg": msg, "files": files, "notes": notes}
