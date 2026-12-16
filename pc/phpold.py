"""작업대 — include 경로와 WordPress·CodeIgniter·CakePHP·Yii 의 「문자열로 부르는 이름」 (12-16). 글로만 읽는다(PHP 를 돌리지 않는다).

include/require 'a.php' · __DIR__ . '/a.php' · dirname(__FILE__) · $_SERVER['DOCUMENT_ROOT'] · define 한 상수까지 풀어 그 파일로 잇는다.
「없다」 고 말하는 것은 자리가 확실할 때만 — 변수가 끼었거나, file_exists 로 먼저 보거나, @ 를 붙였으면 말하지 않는다.
윈도·맥에서는 되지만 리눅스 서버에서 멈추는 「대소문자만 다른 파일」 은 따로 알린다.
"""
import difflib
import json
import os
import re
import threading
import time

import phpsql

SKIP = {"vendor", "node_modules", ".git", ".svn", "storage", "cache"}
INC = ("include", "include_once", "require", "require_once")
LABEL = {"wp": "WordPress", "ci": "CodeIgniter", "cake": "CakePHP", "yii": "Yii"}
DOCROOT = ("", "public", "public_html", "www", "html", "htdocs", "web", "webroot", "httpdocs")
MAXF = 20000
_DEF = re.compile(r"\bdefine\(\s*(['\"])(\w+)\1\s*,\s*([^;\n]{1,300}?)\)\s*(?:;|\n|\|\|)")
_FUN = re.compile(r"(?<![\w$>:])(?<!public )(?<!private )(?<!protected )(?<!static )function\s+&?(\w+)\s*\(")
_HOOK = re.compile(r"\b(?:do_action|apply_filters)(?:_ref_array|_deprecated)?\(\s*(['\"])([^'\"$]+)\1\s*[,)]")
_SC = re.compile(r"\badd_shortcode\(\s*(['\"])([^'\"$]+)\1")


def _read(p, cap=2_000_000):
    try:
        if os.path.getsize(p) > cap:
            return ""
        with open(p, "rb") as f:
            b = f.read()
    except OSError:
        return ""
    for enc in ("utf-8", "cp949"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            pass
    return b.decode("utf-8", "replace")


def norm(p):
    """a/./b/../c → a/c. 작업 폴더 밖으로 나가면 None."""
    out = []
    for x in p.replace("\\", "/").split("/"):
        if x in ("", "."):
            continue
        if x == "..":
            if not out:
                return None
            out.pop()
        else:
            out.append(x)
    return "/".join(out)


class Facts:
    """한 폴더의 파일 목록과 이름들. 파일은 (고친 때, 크기) 가 같으면 다시 읽지 않는다."""

    def __init__(self, root):
        self.root, self.memo, self.t = root, {}, 0
        self.files, self.low, self.dirs = set(), {}, set()
        self.kind, self.core, self.const, self.n = "", False, {}, {}
        self.tail, self.lock = {}, threading.Lock()

    def refresh(self):
        if time.time() - self.t < 5:
            return self
        files, dirs, memo = set(), set(), {}
        for p, ds, fs in os.walk(self.root):
            ds[:] = [d for d in ds if d not in SKIP]
            rel = os.path.relpath(p, self.root).replace("\\", "/")
            rel = "" if rel == "." else rel + "/"
            dirs.add(rel.rstrip("/"))
            files.update(rel + f for f in fs)
            if len(files) > MAXF * 3:
                break
        for f in sorted(files):
            if not f.lower().endswith((".php", ".inc", ".module", ".theme")) or len(memo) >= MAXF:
                continue
            try:
                st = os.stat(os.path.join(self.root, f))
            except OSError:
                continue
            k = (st.st_mtime_ns, st.st_size)
            old = self.memo.get(f)
            memo[f] = old if old and old[0] == k else (k, self._facts(os.path.join(self.root, f)))
        changed = files != self.files or any(self.memo.get(f) is not v for f, v in memo.items()) or len(memo) != len(self.memo)
        self.files, self.dirs, self.memo = files, dirs, memo
        if changed:
            self.low = {f.lower(): f for f in files}
            self.tail = {}
            for f in files:
                self.tail.setdefault(f.rsplit("/", 1)[-1].lower(), []).append(f)
            self._link()
        self.t = time.time()
        return self

    @staticmethod
    def _facts(p):
        s = _read(p)
        ln = lambda i: s.count("\n", 0, i) + 1  # noqa: E731
        return {"def": [(m.group(2), m.group(3).strip(), ln(m.start())) for m in _DEF.finditer(s)] if "define(" in s else [],
                "fun": [(m.group(1), ln(m.start())) for m in _FUN.finditer(s)],
                "hook": [(m.group(2), ln(m.start())) for m in _HOOK.finditer(s)] if "do_action" in s or "apply_filters" in s else [],
                "sc": [(m.group(2), ln(m.start())) for m in _SC.finditer(s)] if "add_shortcode" in s else []}

    def _link(self):
        req = {}
        try:
            c = json.loads(_read(os.path.join(self.root, "composer.json")) or "{}")
            for k in ("require", "require-dev"):
                if isinstance(c.get(k), dict):
                    req.update(c[k])
        except (ValueError, AttributeError):
            pass
        F, D = self.files, self.dirs
        self.core = "wp-includes/version.php" in F
        top = [f for f in F if f.count("/") == 0 and f.endswith(".php")]
        self.kind = ""
        if self.core or "style.css" in F and "Theme Name:" in _read(os.path.join(self.root, "style.css"))[:3000] or any("Plugin Name:" in _read(os.path.join(self.root, f))[:3000] for f in top[:40]):
            self.kind = "wp"
        elif "application/config/config.php" in F or "spark" in F and "app/Config/App.php" in F:
            self.kind = "ci"
        elif "cakephp/cakephp" in req or "app/Config/core.php" in F or "lib/Cake/bootstrap.php" in F:
            self.kind = "cake"
        elif "yiisoft/yii2" in req or "yii" in F and "config/web.php" in F:
            self.kind = "yii"
        self.n = {"hook": {}, "fun": {}, "sc": {}}
        raw = {}
        for f, (_k, v) in self.memo.items():
            for nm, ex, ln in v["def"]:
                raw.setdefault(nm, (f, ex, ln))
            if self.kind == "wp":
                for k in ("hook", "fun", "sc"):
                    for nm, ln in v[k]:
                        if nm not in self.n[k] or not f.startswith("wp-") and k == "fun":
                            self.n[k][nm] = (f, ln)
        self.const = {"DIRECTORY_SEPARATOR": "/", "DS": "/"}
        for nm, d, v in (("ABSPATH", "", "/"), ("WPINC", "wp-includes", "wp-includes"), ("WP_CONTENT_DIR", "wp-content", "/wp-content"), ("WP_PLUGIN_DIR", "wp-content/plugins", "/wp-content/plugins"),
                         ("FCPATH", "", "/"), ("APPPATH", "application", "/application/"), ("APPPATH", "app/Config", "/app/"), ("BASEPATH", "system", "/system/"), ("VIEWPATH", "application/views", "/application/views/")):
            if self.kind == ("wp" if "WP" in nm or nm == "ABSPATH" else "ci") and (not d or d in D):
                self.const[nm] = v
        for _ in range(4):                                                # 상수가 상수를 쓰는 것
            more = False
            for nm, (f, ex, _ln) in raw.items():
                if nm not in self.const and ("/" in ex or "__" in ex or "'" in ex or '"' in ex or "." in ex):
                    v = value(phpsql.php_tokens("<?php " + ex + ";")[3:-1], f, self)      # 앞의 < ? php 셋을 뺀다
                    if v is not None:
                        self.const[nm] = v
                        more = True
            if not more:
                break

    # ---- 파일 찾기
    def exact(self, p):
        """→ (진짜 이름, 대소문자까지 같은가) 또는 None."""
        if p is None:
            return None
        if p in self.files:
            return p, True
        q = self.low.get(p.lower())
        return (q, False) if q else None


def value(ts, path, x):
    """경로 식 → '/작업폴더기준/…'(앞의 / = 자리가 확실) · 'a/b.php'(기준 없음) · None(모름). 작업 폴더를 / 로 친다."""
    out, i, n = "", 0, len(ts)
    if not n:
        return None
    here = "/" + path
    while i < n:
        k, t = ts[i][0], ts[i][1]
        if i:
            if t != "." or k != "op":
                return None
            i += 1
            if i >= n:
                return None
            k, t = ts[i][0], ts[i][1]
        if k == "str":
            if ts[i][3]:
                return None
            v = t.replace("\\\\", "/").replace("\\", "/")
            i += 1
        elif k == "w" and t.upper() == "__DIR__":
            v = here.rsplit("/", 1)[0]
            i += 1
        elif k == "w" and t.upper() == "__FILE__":
            v = here
            i += 1
        elif k == "w" and t.lower().lstrip("\\") in ("dirname", "realpath", "plugin_dir_path", "get_template_directory", "get_stylesheet_directory") and i + 1 < n and ts[i + 1][1] == "(":
            d, j = 0, i + 1
            while j < n:
                if ts[j][0] == "op":
                    d += (ts[j][1] in ("(", "[", "{")) - (ts[j][1] in (")", "]", "}"))
                    if d == 0:
                        break
                j += 1
            if j >= n:
                return None
            fn, arg = t.lower().lstrip("\\"), ts[i + 2:j]
            if fn.startswith("get_"):
                v = "" if "style.css" in x.files else None                # 작업 폴더가 테마일 때
                if v is None:
                    return None
            else:
                up = 1
                if fn == "dirname" and len(arg) > 2 and arg[-2][1] == "," and arg[-1][1].isdigit():
                    up, arg = int(arg[-1][1]), arg[:-2]
                v = value(arg, path, x)
                if v is None:
                    return None
                if fn in ("dirname", "plugin_dir_path"):
                    for _ in range(up):
                        if "/" not in v:
                            return None
                        v = v.rstrip("/").rsplit("/", 1)[0]
                    v += "/" if fn == "plugin_dir_path" else ""
            i = j + 1
        elif k == "w" and t == "$_SERVER" and i + 3 < n + 1 and ts[i + 1][1] == "[" and ts[i + 2][1] == "DOCUMENT_ROOT":
            v = "//"                                                      # 웹 뿌리 — 어느 폴더인지는 resolve 가 찾는다
            i += 4
        elif k == "w" and re.fullmatch(r"\\?[A-Z_][A-Z0-9_]*", t) and t.lstrip("\\") in x.const:
            v = x.const[t.lstrip("\\")]
            i += 1
        else:
            return None
        out += v if not out or not v.startswith("//") else v[1:]
    return out                                                             # 빈 글 = 작업 폴더 그 자체(dirname(__FILE__))


def resolve(v, path, x):
    """→ (진짜 파일, 대소문자 같은가, 확실한가) 또는 (None, 찾아볼 첫 자리, 확실한가)."""
    if v.startswith("//"):                                                # DOCUMENT_ROOT
        tries, sure = [norm(b + "/" + v[2:]) for b in DOCROOT if not b or b in x.dirs], True
    elif v.startswith("/"):
        tries, sure = [norm(v[1:])], True
    elif re.match(r"^[A-Za-z]:/", v):
        return None, None, False
    else:
        tries, sure = [], False
        d = path.rsplit("/", 1)[0] if "/" in path else ""
        while True:                                                       # 부르는 파일 옆 → 위 폴더들(들어오는 파일이 위에 있는 꼴)
            p = norm(d + "/" + v)
            if p:
                tries.append(p)
            if not d:
                break
            d = d.rsplit("/", 1)[0] if "/" in d else ""
    for p in tries:
        r = x.exact(p)
        if r:
            return r[0], r[1], sure
    if not sure:
        t = norm(v.lstrip("./")) or ""
        same = [f for f in x.tail.get(t.rsplit("/", 1)[-1].lower(), ()) if ("/" + f.lower()).endswith("/" + t.lower())]
        if len(same) == 1:
            return same[0], same[0].endswith(t), False
        if same:
            return None, None, False                                      # 여럿 — 어느 것인지는 돌려 봐야 안다
    return None, next((p for p in tries if p), None), sure


def guess(ts, path, x):
    """$root_path . 'includes/a.' . $phpEx 처럼 변수로 시작하는 식 — 변수를 떼고 남은 길이 한 파일만 가리키면 그것. 잇기만 하고 없다고는 하지 않는다."""
    if len(ts) < 3 or ts[0][0] != "w" or not ts[0][1].startswith("$"):
        return None
    i = next((j for j, t in enumerate(ts) if t[1] == "." and t[0] == "op"), None)
    if i is None or any(t[0] == "str" and "/" in t[1] for t in ts[:i]):
        return None
    rest = list(ts[i + 1:])
    if len(rest) > 2 and re.fullmatch(r"\$\w*(?:ex|ext|suffix)", rest[-1][1], re.I) and rest[-3][0] == "str" and rest[-3][1].endswith("."):
        rest[-1] = ("str", "php", rest[-1][2], ())
    v = value(rest, path, x)
    v = v.lstrip("/") if v else ""
    if "/" not in v or not re.search(r"\.\w+$", v):
        return None
    f, same, _s = resolve(v, path, x)
    return f if f and same else None


def includes(ts):
    """[(식의 토막들)] — include 다음부터 ; 나 그 괄호까지. 앞에 @ 가 있으면 빠져도 되는 것."""
    for i, t in enumerate(ts):
        if t[0] != "w" or t[1].lower() not in INC or i and ts[i - 1][1] in ("->", "::", "function"):
            continue
        j, d = i + 1, 0
        while j < len(ts):
            if ts[j][0] == "op":
                if ts[j][1] in (";",) and d == 0:
                    break
                d += (ts[j][1] in ("(", "[", "{")) - (ts[j][1] in (")", "]", "}"))
                if d < 0:
                    break
            j += 1
        e = ts[i + 1:j]
        while len(e) > 1 and e[0][1] == "(" and e[0][0] == "op" and e[-1][1] == ")":
            e = e[1:-1]
        yield i, e, bool(i and ts[i - 1][1] == "@")


def calls(ts):
    """문자열을 곧바로 받는 부름 → (받는 쪽, 함수, 몇째 인자, 그 글의 자리 번호)."""
    st = []
    for i, (k, t, _a, _h) in enumerate(ts):
        if k == "op":
            if t in ("(", "[", "{"):
                fn = None
                if t == "(" and i and ts[i - 1][0] == "w":
                    b = ts[i - 2][1] if i > 1 else ""
                    if b not in ("function", "new"):
                        fn = (ts[i - 3][1] if b in ("->", "?->", "::") and i > 2 else "", ts[i - 1][1])
                st.append([fn, 0])
            elif t in (")", "]", "}") and st:
                st.pop()
            elif t == "," and st:
                st[-1][1] += 1
        elif k == "str" and st and st[-1][0] and ts[i - 1][1] in ("(", ","):
            nx = ts[i + 1][1] if i + 1 < len(ts) else ""
            yield st[-1][0][0], st[-1][0][1], st[-1][1], i, nx in (")", ",") and not ts[i][3]


def _views(x, path, recv, fn, arg, v):
    """틀마다 화면·모델 파일 → (찾을 곳 [작업폴더 기준], 무엇, 없다고 말해도 되나)."""
    if arg or not v or v.startswith(("http", "@vendor")):
        return [], "", False
    ext = "" if re.search(r"\.\w{2,4}$", v) else ".php"
    if x.kind == "ci":
        if recv == "load" and fn in ("view", "model", "library", "helper", "config", "language"):
            d = {"view": "views", "model": "models", "library": "libraries", "helper": "helpers", "config": "config", "language": "language"}[fn]
            b = v + ("_helper" if fn == "helper" and not v.endswith("_helper") else "") + (ext if fn == "view" else ".php")
            if fn in ("model", "library"):                                # 파일 이름은 첫 글자가 크다(3) · 작다(2)
                h, _, t = b.rpartition("/")
                bs = [(h + "/" if h else "") + t[:1].upper() + t[1:], b]
            else:
                bs = [b]
            out = ["application/%s/%s" % (d, y) for y in bs]
            mods = sorted(y for y in x.dirs if re.fullmatch(r"application/modules/[^/]+/" + d, y))
            h, _, t = v.partition("/")
            out += ["application/modules/%s/%s/%s" % (h, d, t + ext)] if t else []
            out += ["%s/%s" % (m, y) for m in mods for y in bs]
            return out, {"view": "뷰", "model": "모델", "library": "라이브러리", "helper": "헬퍼"}.get(fn, fn), fn in ("view", "model") and not mods and not any(y.startswith("application/third_party/") for y in x.dirs)
        if recv == "" and fn == "view" and "app/Views" in x.dirs and "\\" not in v:
            return ["app/Views/" + v + ext], "뷰", True
        return [], "", False
    m = re.search(r"(?:^|/)(?:[Cc]ontrollers?)/(?:(.+)/)?(\w+?)Controller\.php$", path)
    if x.kind == "yii" and fn in ("render", "renderPartial", "renderAjax", "renderFile") and recv in ("$this", "view"):
        if v.startswith("@app/"):
            return [v[5:] + ext], "뷰", True
        if v.startswith(("@", "//")) or v.startswith("/"):
            return (["views/" + v.strip("/") + ext], "뷰", False) if v.startswith("/") else ([], "", False)
        if m:
            base = path[: m.start()].strip("/")
            cid = re.sub(r"(?<!^)(?=[A-Z])", "-", m.group(2)).lower()
            return [norm("%s/views/%s%s/%s" % (base, m.group(1) + "/" if m.group(1) else "", cid, v + ext))], "뷰", True
        if "/views/" in "/" + path:
            return [norm(path.rsplit("/", 1)[0] + "/" + v + ext)], "뷰", False
    if x.kind == "cake":
        roots = [r for r in ("templates", "src/Template", "app/View", "app/views") if r in x.dirs]
        if fn == "render" and recv == "$this" and m:
            name = v.strip("/") if v.startswith("/") else (m.group(1) + "/" if m.group(1) else "") + m.group(2) + "/" + v
            return [r + "/" + name + e for r in roots for e in (".php", ".ctp")], "뷰", False
        if fn == "element" and recv == "$this":
            return [r + "/" + d + "/" + v + e for r in roots for d in ("element", "Element", "Elements", "elements") for e in (".php", ".ctp")], "조각", False
        if fn in ("fetchTable", "loadModel", "get") and re.fullmatch(r"\w+", v) and (fn != "get" or recv in ("TableRegistry", "getTableLocator")):
            return ["src/Model/Table/%sTable.php" % v, "app/Model/%s.php" % v], "모델", False
    return [], "", False


WP_HOOK = ("add_action", "add_filter", "remove_action", "remove_filter", "has_action", "has_filter", "do_action", "apply_filters", "did_action", "do_action_ref_array", "apply_filters_ref_array")
WP_CB = {("add_action", 1), ("add_filter", 1), ("remove_action", 1), ("remove_filter", 1), ("add_shortcode", 1), ("register_activation_hook", 1), ("register_deactivation_hook", 1), ("add_menu_page", 4), ("add_submenu_page", 5), ("add_meta_box", 2), ("call_user_func", 0), ("call_user_func_array", 0)}


class Old:
    def __init__(self):
        self.c, self.lock = {}, threading.Lock()

    def facts(self, root):
        with self.lock:
            x = self.c.setdefault(root, None) or Facts(root)
            self.c[root] = x
        with x.lock:
            return x.refresh()

    def scan(self, root, path, text):
        """→ {kind, links, probs} — phpfw.Fw.scan 과 같은 모양."""
        path = path.replace("\\", "/")
        if len(text) > 3_000_000 or "<?" not in text:
            return {"kind": "", "links": [], "probs": []}
        x = self.facts(root)
        ts, u, links, probs = phpsql.php_tokens(text), phpsql._U16(text), [], []

        def bad(a, b, say, to=""):
            probs.append([u.out(a), u.out(b), say, to])
        for i, e, soft in includes(ts):
            if not e:
                continue
            v = value(e, path, x)
            strs = [t for t in e if t[0] == "str"]
            if not strs:
                continue
            if v is None:
                f = guess(e, path, x)
                if f:
                    links.append([u.out(strs[-1][2]), u.out(strs[-1][2] + len(strs[-1][1])), f, 1, "파일 — %s · 변수를 빼고 짐작한 것입니다" % f])
                continue
            if not re.search(r"\.\w+$", v):
                continue
            a, b = strs[-1][2], strs[-1][2] + len(strs[-1][1])
            f, same, sure = resolve(v, path, x)
            if f:
                links.append([u.out(a), u.out(b), f, 1, "파일 — %s%s" % (f, "" if sure else " · 불러오는 쪽에 따라 달라질 수 있습니다")])
                if not same:
                    n = len(strs[-1][1].rsplit("/", 1)[-1])
                    good = f[-len(strs[-1][1].lstrip("./")):] if strs[-1][1].lstrip("./") else ""
                    to = strs[-1][1][: len(strs[-1][1]) - len(good)] + good if good.lower() == strs[-1][1].lstrip("./").lower() and n else ""
                    bad(a, b, "대소문자가 다릅니다 — 진짜 이름은 %s. 윈도·맥에서는 되지만 리눅스 서버에서는 멈춥니다" % f, to)
                continue
            near = text[max(0, ts[i][2] - 260):ts[i][2]]
            if soft or "/vendor/" in "/" + v or re.search(r"\b(?:file_exists|is_file|is_readable|stream_resolve_include_path)\s*\(", near) or v.startswith("//") or "/cache/" in v or same is None or x.core and path.startswith(("wp-admin/", "wp-includes/")):
                continue
            want = same or v
            d = want.rsplit("/", 1)[0] if "/" in want else ""
            here = [y.rsplit("/", 1)[-1] for y in x.files if (y.rsplit("/", 1)[0] if "/" in y else "") == d]
            m = difflib.get_close_matches(want.rsplit("/", 1)[-1], here, 1, 0.8)
            cut = strs[-1][1].rsplit("/", 1)
            bad(a, b, "없는 파일입니다: %s" % want, (cut[0] + "/" if len(cut) > 1 else "") + m[0] if m else "")
        if x.kind:
            self._names(x, path, ts, u, links, bad)
        links.sort(key=lambda l: l[0])
        return {"kind": x.kind or "php", "links": links, "probs": probs[:300]}

    @staticmethod
    def _names(x, path, ts, u, links, bad):
        for recv, fn, arg, i, whole in calls(ts):
            v, a = ts[i][1], ts[i][2]
            b = a + len(v)
            if not whole or not v:
                continue
            if x.kind == "wp":
                if recv:
                    continue
                if fn in WP_HOOK and arg == 0:
                    r = x.n["hook"].get(v)
                    if r and r != (path, 0):
                        links.append([u.out(a), u.out(b), r[0], r[1], "훅 — 부르는 곳 %s:%d" % r])
                elif (fn, arg) in WP_CB and re.fullmatch(r"\w+", v):
                    r = x.n["fun"].get(v)
                    if r:
                        links.append([u.out(a), u.out(b), r[0], r[1], "함수 — %s:%d" % r])
                    elif x.core:
                        to = difflib.get_close_matches(v, list(x.n["fun"]), 1, 0.85)
                        if to:
                            bad(a, b, "없는 함수입니다: %s" % v, to[0])
                elif fn in ("get_template_part", "locate_template") and arg == 0:
                    sub = ts[i + 2][1] if i + 2 < len(ts) and ts[i + 1][1] == "," and ts[i + 2][0] == "str" else ""
                    th = re.match(r"(?:.*/)?themes/[^/]+/", path)
                    pre = th.group(0) if th else ""
                    tries = [pre + v + "-" + sub + ".php"] if sub else []
                    r = next((y for y in (x.exact(p) for p in tries + [pre + v + ".php", pre + v]) if y), None)
                    if r:
                        links.append([u.out(a), u.out(b), r[0], 1, "템플릿 — " + r[0]])
                continue
            tries, what, sure = _views(x, path, recv, fn, arg, v)
            r = next((y for y in (x.exact(p) for p in tries) if y), None)
            if r:
                links.append([u.out(a), u.out(b), r[0], 1, "%s — %s" % (what, r[0])])
                if not r[1] and what == "뷰":
                    bad(a, b, "대소문자가 다릅니다 — 진짜 이름은 %s. 리눅스 서버에서는 못 찾습니다" % r[0])
            elif sure and tries and tries[0]:
                d, ext = tries[0].rsplit("/", 1)[0], os.path.splitext(tries[0])[1]
                m = difflib.get_close_matches(tries[0].rsplit("/", 1)[-1], [y.rsplit("/", 1)[-1] for y in x.files if y.startswith(d + "/") and y.count("/") == d.count("/") + 1], 1, 0.75)
                to = (v.rsplit("/", 1)[0] + "/" if "/" in v else "") + (m[0][: -len(ext)] if ext and not v.endswith(ext) else m[0]) if m else ""
                bad(a, b, "없는 %s입니다: %s" % (what, tries[0]), to)

    def complete(self, root, path, text, off):
        path = path.replace("\\", "/")
        u = phpsql._U16(text)
        o = u.inn(off)
        ts = phpsql.php_tokens(text)
        x = self.facts(root)
        inside = lambda t: t[0] == "str" and t[2] <= o <= t[2] + len(t[1])  # noqa: E731
        for _i, e, _s in includes(ts):
            k = next((j for j, t in enumerate(e) if inside(t)), None)
            if k is None:
                continue
            t = e[k]
            typed = text[t[2]:o].replace("\\", "/")
            pre = value(e[: k - 1], path, x) if k > 1 else ""
            if k > 1 and pre is None:
                return {"list": []}
            head = typed.rsplit("/", 1)[0] + "/" if "/" in typed else ""
            full = (pre or "") + head
            if full.startswith("//"):
                bases = [norm(b + "/" + full[2:]) for b in DOCROOT if not b or b in x.dirs]
            elif full.startswith("/"):
                bases = [norm(full[1:])]
            else:
                bases = [norm((path.rsplit("/", 1)[0] if "/" in path else "") + "/" + full), norm(full)]
            out = {}
            for b in bases:
                if b is None or b not in x.dirs:
                    continue
                n = b + "/" if b else ""
                for d in x.dirs:
                    if d and d.startswith(n) and "/" not in d[len(n):] and d != b:
                        out.setdefault(d[len(n):] + "/", "폴더")
                for f in x.files:
                    if f.startswith(n) and "/" not in f[len(n):] and f != path and f.lower().endswith((".php", ".inc", ".html", ".phtml", ".tpl")):
                        out.setdefault(f[len(n):], f)
            a = t[2] + len(typed) - len(typed.rsplit("/", 1)[-1])
            return {"from": u.out(a), "to": u.out(max(o, t[2] + len(t[1]))) if "\n" not in t[1] else off, "list": [{"l": k2, "d": d} for k2, d in sorted(out.items(), key=lambda y: (y[1] == "폴더", y[0]))[:2000]]}
        if not x.kind:
            return {"list": []}
        for recv, fn, arg, i, _w in calls(ts):
            if not inside(ts[i]):
                continue
            out = {}
            if x.kind == "wp" and not recv:
                k = "hook" if fn in WP_HOOK and arg == 0 else "fun" if (fn, arg) in WP_CB else "sc" if fn in ("shortcode_exists", "remove_shortcode") else ""
                out = {n: "%s:%d" % r for n, r in x.n.get(k, {}).items()}
            elif arg == 0:
                tries, _what, _s = _views(x, path, recv, fn, 0, "\x01")
                for p in tries:
                    d, _, tail = (p or "").partition("\x01")
                    for f in x.files:
                        if d and f.startswith(d) and f.endswith(tail or ".php"):
                            out.setdefault(f[len(d):-len(tail)] if tail else f[len(d):], f)
            return {"from": u.out(ts[i][2]), "to": u.out(ts[i][2] + len(ts[i][1])) if "\n" not in ts[i][1] else off, "list": [{"l": n, "d": d} for n, d in sorted(out.items())[:5000]]}
        return {"list": []}
