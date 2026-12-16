"""작업대 — Laravel·Symfony 의 「문자열로 부르는 이름」 (12-15): 라우트 · 설정 · 뷰/템플릿 · 번역 · 환경 변수 · 서비스 · 파라미터.

모두 글로만 읽는다(artisan·console 을 돌리지 않는다). .env 는 이름과 줄만 보고 값은 어디에도 넘기지 않는다.
이름이 코드로 만들어지는 곳(변수·패키지)이 있으면 그 종류는 「없다」 고 말하지 않는다.
"""
import difflib
import glob
import json
import os
import re
import time

import phpsql

SKIP = {"vendor", "node_modules", ".git", "storage", "var", "cache"}
RES = {"index": 1, "create": 1, "store": 1, "show": 1, "edit": 1, "update": 1, "destroy": 1}
KO = {"route": "라우트", "config": "설정", "view": "뷰", "page": "화면 파일(Inertia)", "trans": "번역", "env": "환경 변수", "service": "서비스", "param": "파라미터"}
# 부르는 이름 → 종류. (받는 쪽, 이름, 몇째 인자). 받는 쪽: '' 함수 · '->' 아무 객체 · 이름 = 그 클래스(파사드)
LARAVEL = {("", "config", 0): "config", ("config", "*", 0): "config", ("", "route", 0): "route", ("", "to_route", 0): "route", ("->", "route", 0): "route", ("url", "route", 0): "route", ("url", "signedroute", 0): "route",
           ("url", "temporarysignedroute", 0): "route", ("redirect", "route", 0): "route", ("route", "has", 0): "route", ("->", "routeis", 0): "route*", ("", "view", 0): "view", ("view", "make", 0): "view", ("view", "exists", 0): "view?",
           ("route", "view", 1): "view", ("->", "view", 0): "view?", ("", "__", 0): "trans", ("", "trans", 0): "trans", ("", "trans_choice", 0): "trans", ("lang", "get", 0): "trans", ("lang", "has", 0): "trans?", ("", "env", 0): "env", ("env", "get", 0): "env",
           ("inertia", "render", 0): "page", ("", "inertia", 0): "page", ("route", "inertia", 1): "page"}
SYMFONY = {("->", "generateurl", 0): "route", ("->", "redirecttoroute", 0): "route", ("->", "generate", 0): "route?", ("->", "render", 0): "view", ("->", "renderview", 0): "view", ("->", "renderform", 0): "view", ("->", "renderblock", 0): "view",
           ("", "template", 0): "view", ("->", "htmltemplate", 0): "view", ("->", "texttemplate", 0): "view", ("->", "getparameter", 0): "param", ("->", "trans", 0): "trans?", ("->", "get", 0): "service?", ("->", "has", 0): "service?"}
BLADE = [(r"(?<![\w>:$])(?:config)\(\s*", "config"), (r"(?<![\w>:$])(?:route|to_route)\(\s*", "route"), (r"->routeIs\(\s*", "route*"), (r"(?<![\w>:$])view\(\s*", "view"), (r"@(?:include|extends|component|each)\(\s*", "view"), (r"@includeIf\(\s*", "view?"),
         (r"@include(?:When|Unless)\([^,()]*,\s*", "view"), (r"(?:(?<![\w>:$])(?:__|trans|trans_choice)|@lang|@choice)\(\s*", "trans"), (r"(?<![\w>:$])env\(\s*", "env")]
TWIG = [(r"(?<![\w.])(?:path|url)\(\s*", "route"), (r"\{%-?\s*(?:extends|include|embed|import|use)\s+", "view"), (r"\{%-?\s*from\s+", "view"), (r"(?<![\w.])include\(\s*", "view")]


def _read(p):
    try:
        if os.path.getsize(p) > 2_000_000:
            return ""
        with open(p, encoding="utf-8", errors="replace", newline="") as f:
            return f.read()
    except OSError:
        return ""


def _line(s, i):
    return s.count("\n", 0, i) + 1


def _files(root, *pats):
    out = []
    for p in pats:
        out += glob.glob(os.path.join(glob.escape(root), p), recursive=True)
    return [p for p in dict.fromkeys(out) if os.path.isfile(p) and not SKIP & set(os.path.relpath(p, root).replace("\\", "/").split("/")[:-1])]


def _close(ts, i):
    """여는 괄호 자리 → 짝이 되는 닫는 자리."""
    d = 0
    for j in range(i, len(ts)):
        if ts[j][0] == "op":
            d += (ts[j][1] in "([{") - (ts[j][1] in ")]}")
            if d == 0:
                return j
    return len(ts) - 1


# ---------------------------------------------------------------- 이름 모으기
def php_keys(s, pre):
    """return [ … ] 의 열쇠들 → [(a.b.c, 자리)]. 값이 배열이 아니면 거기까지."""
    ts = phpsql.php_tokens(s)
    i = next((j for j, t in enumerate(ts) if t[1] == "return" and j + 1 < len(ts) and ts[j + 1][1] in ("[", "array")), None)
    out = []

    def walk(i, pre):
        e = _close(ts, i)
        i += 1
        while i < e:
            if ts[i][0] == "str" and i + 1 < e and ts[i + 1][1] == "=>":
                k = pre + "." + ts[i][1]
                out.append((k, ts[i][2]))
                i += 2
                if i < e and ts[i][1] == "array" and ts[i + 1][1] == "(":
                    i += 1
                    i = walk(i, k) + 1
                elif i < e and ts[i][1] == "[":
                    i = walk(i, k) + 1
            while i < e and ts[i][1] != ",":
                i = _close(ts, i) + 1 if ts[i][0] == "op" and ts[i][1] in ("(", "[", "{") else i + 1
            i += 1
        return e
    if i is not None:
        i += 1
        out.append((pre, 0))
        walk(i + 1 if ts[i][1] == "array" else i, pre)
    return out


def yaml_keys(s):
    """들여쓰기로만 보는 YAML 열쇠 → [(길, 자리)] — 길은 튜플."""
    out, st, at = [], [], 0
    for l in s.split("\n"):
        m = re.match(r"^( *)(?:'([^']+)'|\"([^\"]+)\"|([^\s#'\"\-{\[][^:#]*|_[^:#]*))\s*:(?:\s|$)", l)
        if m:
            n = len(m.group(1))
            while st and st[-1][0] >= n:
                st.pop()
            st.append((n, m.group(2) or m.group(3) or m.group(4).strip()))
            out.append((tuple(k for _n, k in st), at + n))
        at += len(l) + 1
    return out


class Names:
    """한 폴더의 이름들 — {종류: {이름: (파일, 줄, 설명)}}. open: 코드로 만들어지는 이름이 있어 빠진 것을 말할 수 없는 종류."""

    def __init__(self, root):
        self.root, self.kind, self.n, self.open = root, "", {k: {} for k in KO}, set()
        req = {}
        try:
            c = json.loads(_read(os.path.join(root, "composer.json")) or "{}")
            for k in ("require", "require-dev"):
                if isinstance(c.get(k), dict):
                    req.update(c[k])
        except (ValueError, AttributeError):
            pass
        if os.path.isfile(os.path.join(root, "artisan")) or "laravel/framework" in req or "laravel/lumen-framework" in req:
            self.kind = "laravel"
            self._laravel()
        elif "symfony/framework-bundle" in req or os.path.isfile(os.path.join(root, "config", "bundles.php")):
            self.kind = "symfony"
            self._symfony()

    def put(self, kind, name, p, line, note="", weak=False):
        d = self.n[kind]
        if not (weak and name in d) and len(d) < 30000:
            d.setdefault(name, (os.path.relpath(p, self.root).replace("\\", "/"), line, note))

    # ---- Laravel
    def _laravel(self):
        r = self.root
        for base, weak in ((os.path.join(r, "config"), False), (os.path.join(r, "vendor", "laravel", "framework", "config"), True)):   # 11 부터는 안 적은 것도 기본값이 있다
            for p in glob.glob(os.path.join(glob.escape(base), "**", "*.php"), recursive=True):
                s = _read(p)
                for k, at in php_keys(s, os.path.relpath(p, base).replace("\\", "/")[:-4].replace("/", ".")):
                    self.put("config", k, p, _line(s, at), "기본값(vendor)" if weak else "", weak)
        for p in _files(r, "routes/**/*.php", "**/routes/*.php", "**/Routes/*.php", "**/routes.php"):
            self._routes(p)
        vb = os.path.join(r, "resources", "views")
        for p in glob.glob(os.path.join(glob.escape(vb), "**", "*.*"), recursive=True):
            m = re.match(r"(.+?)\.(?:blade\.php|php|html|css)$", os.path.relpath(p, vb).replace("\\", "/"))
            if m:
                self.put("view", m.group(1).replace("/", "."), p, 1)
        js = os.path.join(r, "resources", "js")                            # Inertia — 컨트롤러가 부르는 Vue·React·Svelte 화면
        for pb in [os.path.join(js, d) for d in (os.listdir(js) if os.path.isdir(js) else []) if d.lower() == "pages"]:
            for p in glob.glob(os.path.join(glob.escape(pb), "**", "*.*"), recursive=True):
                m = re.match(r"(.+)\.(?:vue|[jt]sx|svelte)$", os.path.relpath(p, pb).replace("\\", "/"))
                if m and not re.search(r"\.(test|spec)$", m.group(1)):
                    self.put("page", m.group(1), p, 1)
        for base in (os.path.join(r, "lang"), os.path.join(r, "resources", "lang")):
            for p in glob.glob(os.path.join(glob.escape(base), "*", "**", "*.php"), recursive=True):
                f = os.path.relpath(p, base).replace("\\", "/").split("/")
                if f[0] == "vendor":
                    continue
                s = _read(p)
                for k, at in php_keys(s, "/".join(f[1:])[:-4]):
                    self.put("trans", k, p, _line(s, at), f[0])
            for p in glob.glob(os.path.join(glob.escape(base), "*.json")):
                s = _read(p)
                for m in re.finditer(r'[{,]\s*("(?:[^"\\]|\\.)+")\s*:', s):
                    try:
                        self.put("trans", json.loads(m.group(1)), p, _line(s, m.start(1)), os.path.basename(p)[:-5])
                    except ValueError:
                        pass
        self._env()

    def _env(self):
        for f in (".env.example", ".env", ".env.local", ".env.dist"):     # 이름과 줄만
            s = _read(os.path.join(self.root, f))
            for m in re.finditer(r"^[ \t]*(?:export[ \t]+)?([A-Za-z_]\w*)[ \t]*=", s, re.M):
                self.put("env", m.group(1), os.path.join(self.root, f), _line(s, m.start(1)), f)

    def _routes(self, p):
        s = _read(p)
        ts = phpsql.php_tokens(s)
        groups = []                                                        # (시작, 끝, 앞 이름)
        n = len(ts)

        def stmt(i):
            """그 부름이 든 문장의 처음 — 같은 깊이에서 ; { } [ , 까지."""
            d = 0
            while i > 0:
                x = ts[i - 1]
                if x[0] == "op":
                    if x[1] in ")]}" and not (d == 0 and x[1] == "}"):
                        d += 1
                    elif x[1] in "([{":
                        if d == 0:
                            return i
                        d -= 1
                    elif d == 0 and x[1] in (";", "}", "=>"):
                        return i
                i -= 1
            return i

        def prefix(a, b):
            out, i = "", a
            while i < b:
                if ts[i][1] in ("name", "as") and i + 2 < b and ts[i + 1][1] == "(" and ts[i - 1][1] in ("->", "::"):
                    if ts[i + 2][0] != "str":
                        return None
                    out += ts[i + 2][1]
                elif ts[i][0] == "str" and ts[i][1] == "as" and i + 2 < n and ts[i + 1][1] == "=>" and ts[i + 2][0] == "str":
                    out += ts[i + 2][1]
                i += 1
            return out
        for i in range(n - 1):
            if ts[i][1] == "group" and ts[i + 1][1] == "(":
                e = _close(ts, i + 1)
                a = stmt(i)
                cb = next((j for j in range(i + 2, e) if ts[j][0] == "w" and ts[j][1] in ("function", "fn", "static")), e)
                pre = prefix(a, cb)
                groups.append((cb, e, pre))
                if pre is None:
                    self.open.add("route")

        def full(i, name):
            for a, b, pre in groups:
                if a <= i < b:
                    if pre is None:
                        return None
            return "".join(pre for a, b, pre in groups if a <= i < b) + name
        for i in range(n - 2):
            w, nx = ts[i][1], ts[i + 2]
            if ts[i][0] != "w" or ts[i + 1][1] != "(" or i == 0 or ts[i - 1][1] not in ("->", "::"):
                continue
            if w == "name":
                a, e = stmt(i), _close(ts, i + 1)
                j, grp = e + 1, False
                while j + 1 < n and ts[j][1] == "->":                      # Route::name('admin.')->group(…) 은 앞 이름
                    grp = grp or ts[j + 1][1] == "group"
                    j = _close(ts, j + 2) + 1 if j + 2 < n and ts[j + 2][1] == "(" else j + 2
                if grp:
                    continue
                res = next((x[1] for x in ts[a:i] if x[1] in ("resource", "apiResource", "singleton")), "")
                if nx[0] != "str" or nx[3]:
                    self.open.add("route")
                elif not res:
                    k = full(i, nx[1])
                    uri = next((ts[x + 2][1] for x in range(a, i) if ts[x][1] in ("get", "post", "put", "patch", "delete", "any", "view", "redirect", "options") and ts[x + 1][1] == "(" and ts[x + 2][0] == "str"), "")
                    if k:
                        self.put("route", k, p, _line(s, nx[2]), uri)
            elif w in ("resource", "apiResource", "singleton", "apiSingleton") and nx[0] == "str":
                e, j = _close(ts, i + 1), i
                end = next((x for x in range(e, n) if ts[x][1] == ";"), n - 1)
                opt = {}
                for j in range(e, end):
                    if ts[j][1] in ("only", "except", "names", "name") and ts[j + 1][1] == "(":
                        opt[ts[j][1]] = [t for t in ts[j + 2:_close(ts, j + 1)]]
                acts = [a for a in RES if not (w.startswith("api") and a in ("create", "edit")) and not ("ingleton" in w and a in ("index", "create", "store", "destroy"))]
                for k in ("only", "except"):
                    if k in opt:
                        got = {t[1] for t in opt[k] if t[0] == "str"}
                        acts = [a for a in acts if (a in got) == (k == "only")]
                base = nx[1].strip("/").replace("/", ".")
                own = {}
                nm = opt.get("names") or []
                if len(nm) == 1 and nm[0][0] == "str":
                    base = nm[0][1]
                for a, b, c in zip(nm, nm[1:], nm[2:]):
                    if a[0] == "str" and b[1] == "=>" and c[0] == "str":
                        own[a[1]] = c[1]
                for a in acts:
                    k = full(i, own.get(a) or base + "." + a)
                    if k:
                        self.put("route", k, p, _line(s, nx[2]), nx[1] + " · " + a)
            elif w in ("resources", "apiResources", "auth", "routes"):
                self.open.add("route")

    # ---- Symfony
    def _symfony(self):
        r = self.root
        for p in _files(r, "src/**/*.php"):
            s = _read(p)
            if "Route" in s:
                self._attrs(s, p)
        for p in _files(r, "config/**/*.yaml", "config/**/*.yml"):
            s = _read(p)
            rel = os.path.relpath(p, r).replace("\\", "/")
            ks = yaml_keys(s)
            routes = "/routes" in rel or rel.endswith("routing.yml")
            for k, at in ks:
                if routes and len(k) == 1 and not k[0].startswith("when@"):
                    if any(x[:1] == k and x[1:] == ("resource",) for x, _a in ks):
                        if any(x[:1] == k and x[1:2] == ("name_prefix",) for x, _a in ks) or "attribute" not in s and "annotation" not in s:
                            self.open.add("route")
                    else:
                        self.put("route", k[0], p, _line(s, at))
                elif len(k) == 2 and k[0] == "services" and not k[1].startswith("_"):
                    self.put("service", k[1], p, _line(s, at))
                elif len(k) == 2 and k[0] == "parameters":
                    self.put("param", k[1], p, _line(s, at))
            if re.search(r"^\s*-?\s*resource\s*:", s, re.M) and not routes:
                self.open.add("param")
        tb = os.path.join(r, "templates")
        for p in glob.glob(os.path.join(glob.escape(tb), "**", "*.twig"), recursive=True):
            self.put("view", os.path.relpath(p, tb).replace("\\", "/"), p, 1)
        for p in _files(r, "translations/*.yaml", "translations/*.yml"):
            s = _read(p)
            for k, at in yaml_keys(s):
                self.put("trans", ".".join(k), p, _line(s, at), os.path.basename(p))
        self._env()

    def _attrs(self, s, p):
        """#[Route('/x', name: 'a')] · @Route("/x", name="a") — 클래스에 적힌 것은 앞 이름."""
        ms = [(m, next((g for g in m.groups() if g), "")) for m in re.finditer(r"(?:#\[|,\s*|\*\s*@|\\)Route\(((?:[^()'\"]|'[^']*'|\"[^\"]*\"|\((?:[^()]|\([^()]*\))*\))*)\)", s)]
        pre = ""
        cls = re.search(r"^(?:(?:final|abstract|readonly)\s+)*class\s+(\w+)", s, re.M)
        for m, a in ms:
            n = re.search(r"\bname\s*[:=]\s*(['\"])(.*?)\1", a)
            u = re.search(r"^\s*(?:path\s*[:=]\s*)?(['\"])(.*?)\1", a)
            if cls and m.start() < cls.start():
                pre = n.group(2) if n else ""
            elif n:
                self.put("route", pre + n.group(2), p, _line(s, m.start()), u.group(2) if u else "")
            else:                                                          # 이름을 안 적으면 symfony 가 짓는다 — 짓는 법이 설정마다 달라 「없다」 고 하지 않는다
                self.open.add("route")


# ---------------------------------------------------------------- 부르는 자리
def sites(text, kind, path=""):
    """[(종류, 값, 시작, 끝, 온전한가)] — 종류 뒤의 ? 는 「맞으면 잇기만」, * 는 별표를 쓰는 이름."""
    out = []
    low = path.lower()
    pats = BLADE if low.endswith(".blade.php") else TWIG if low.endswith(".twig") else None
    if pats:
        for rx, k in pats:
            for m in re.finditer(rx + r"(['\"])((?:[^'\"\\\n{}]|\\.)*)(\1)?", text):
                nx = text[m.end():m.end() + 40].lstrip()[:1]
                out.append((k, m.group(2), m.start(2), m.end(2), bool(m.group(3)) and nx not in ("~", ".")))
        return sorted(out, key=lambda x: x[2])
    tab = LARAVEL if kind == "laravel" else SYMFONY
    ts = phpsql.php_tokens(text)
    st = []                                                                # 열린 괄호 (부른 것, 인자 번째)
    for i, (k, x, at, holes) in enumerate(ts):
        if k == "op":
            if x in ("(", "[", "{"):
                fn = ""
                if x == "(" and i and ts[i - 1][0] == "w" and not ts[i - 1][1].startswith("$"):
                    n = ts[i - 1][1].lower().rsplit("\\", 1)[-1]
                    b = ts[i - 2][1] if i > 1 else ""
                    if b in ("->", "?->"):
                        o = ts[i - 3][1] if i > 2 else ""
                        if o == ")":                                       # config()->get( · redirect()->route(
                            d, j = 0, i - 3
                            while j >= 0:
                                d += (ts[j][1] == ")" and ts[j][0] == "op") - (ts[j][1] == "(" and ts[j][0] == "op")
                                if d == 0:
                                    break
                                j -= 1
                            o = ts[j - 1][1].lower() if j > 0 and (j < 2 or ts[j - 2][1] not in ("->", "::")) else ""
                        fn = (o if o in ("config", "redirect", "view", "url") else "->", n)
                    elif b == "::":
                        fn = (ts[i - 3][1].lower().rsplit("\\", 1)[-1] if i > 2 else "", n)
                    elif b not in ("function", "new") or n in ("template",):
                        fn = ("", n)
                st.append([fn, 0])
            elif x in (")", "]", "}") and st:
                st.pop()
            elif x == "," and st:
                st[-1][1] += 1
            continue
        if k != "str" or holes or not st or not st[-1][0] or ts[i - 1][1] not in ("(", ",", ":"):
            continue
        (o, n), a = st[-1]
        w = tab.get((o, n, a)) or (tab.get((o, "*", a)) if n in ("get", "has", "set", "string", "integer", "boolean", "array", "float", "prepend", "push") else None) or (tab.get(("->", n, a)) if o not in ("", "->") and (o, n) == ("redirect", "route") else None)
        if o == "" and a == 0 and ts[i - 1][1] == ":" and ts[i - 2][1] not in ("template",):
            w = None
        if w:
            nx = ts[i + 1][1] if i + 1 < len(ts) else ""
            out.append((w, x, at, at + len(x), nx in (")", ",")))
    return out


class Fw:
    """폴더마다 이름 표를 하나씩 — 파일이 바뀌면 다시(3초마다 한 번만 살핀다)."""

    def __init__(self):
        self.c = {}                                                        # root → [본 때, 지문, Names]

    def _sig(self, root):
        t = []
        for d in ("", "config", "routes", "lang", "resources", "src", "templates", "translations", "app"):
            b = os.path.join(root, d) if d else root
            if not d:
                for f in ("composer.json", "artisan", ".env", ".env.example"):
                    t.append(self._mt(os.path.join(b, f)))
                continue
            for p, ds, fs in os.walk(b):
                ds[:] = [x for x in ds if x not in SKIP]
                t.append((p, len(fs), self._mt(p)))
                if d in ("config", "routes", "lang", "translations") or d == "src" and "Controller" in p or os.path.basename(p).lower() == "routes":
                    t += [self._mt(os.path.join(p, f)) for f in fs]
                if len(t) > 40000:
                    break
        return hash(tuple(t))

    @staticmethod
    def _mt(p):
        try:
            return os.stat(p).st_mtime_ns
        except OSError:
            return 0

    def names(self, root):
        e = self.c.get(root)
        if e and time.time() - e[0] < 3:
            return e[2]
        s = self._sig(root)
        if not e or e[1] != s:
            e = [0, s, Names(root)]
        e[0] = time.time()
        self.c[root] = e
        return e[2]

    def scan(self, root, path, text):
        """→ {kind, links: [[시작, 끝, 파일, 줄, 설명]], probs: [[시작, 끝, 말, 고칠 이름]]}."""
        x = self.names(root)
        if not x.kind or len(text) > 3_000_000:
            return {"kind": x.kind, "links": [], "probs": []}
        u, links, probs = phpsql._U16(text), [], []
        for k, v, a, b, whole in sites(text, x.kind, path):
            base = k.rstrip("?*")
            d = x.n[base]
            r = d.get(v) or (d.get(v.replace("/", ".")) if base == "view" and x.kind == "laravel" else None)
            if r:
                links.append([u.out(a), u.out(b), r[0], r[1], "%s — %s:%d%s" % (KO[base], r[0], r[1], " · " + r[2] if r[2] else "")])
            elif whole and v and k == base and self.missing(x, base, v):
                to = difflib.get_close_matches(v, list(d), 1, 0.8)
                probs.append([u.out(a), u.out(b), "없는 %s입니다: %s" % ({"route": "라우트 이름", "config": "설정", "view": "뷰" if x.kind == "laravel" else "템플릿", "page": "Inertia 화면 파일", "trans": "번역 열쇠", "env": "환경 변수", "param": "파라미터"}.get(base, base), v), to[0] if to else ""])
        return {"kind": x.kind, "links": links, "probs": probs[:300]}

    @staticmethod
    def missing(x, kind, v):
        """없다고 말해도 되나 — 패키지·코드가 만들 수 있는 것은 말하지 않는다."""
        d = x.n[kind]
        if not d or kind in x.open or "::" in v or "@" in v[:1] or re.search(r"[*\s{}]", v):
            return False
        head = re.split(r"[./]", v)[0]
        if kind == "config":                                               # 파일이 있는데 그 안에 없을 때만, 위가 배열이 아닌 값(코드로 만든 값)이면 모름
            ps = v.split(".")
            up = [".".join(ps[:i]) for i in range(1, len(ps))]
            return head in d and v != head and not any(q in d and not any(y.startswith(q + ".") for y in d) for q in up)
        if kind == "trans":                                                # 글 자체를 열쇠로 쓰는 방식과 헷갈리지 않게 — 「파일.열쇠」 만
            return x.kind == "laravel" and "." in v and head in d
        if kind == "route":                                                # 패키지가 더하는 라우트 — 앞부분이 이 폴더에 있을 때만
            return any(re.split(r"[._]", y)[0] == re.split(r"[._]", v)[0] for y in d) or bool(difflib.get_close_matches(v, list(d), 1, 0.8))
        if kind == "env":
            return False
        return True

    def complete(self, root, path, text, off):
        x = self.names(root)
        if not x.kind:
            return {"list": []}
        u = phpsql._U16(text)
        o = u.inn(off)
        s = next((s for s in sites(text, x.kind, path) if s[2] <= o <= s[3]), None)
        if not s:
            return {"list": []}
        k = s[0].rstrip("?*")
        return {"from": u.out(s[2]), "to": u.out(s[3]) if "\n" not in s[1] else u.out(o), "list": [{"l": n, "d": (r[2] + " · " if r[2] else "") + r[0]} for n, r in sorted(x.n[k].items())[:5000]]}
