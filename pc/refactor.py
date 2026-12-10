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
