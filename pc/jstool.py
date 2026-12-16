"""작업대 JS·TS 도구 (12-16) — 프로젝트에 깔린 것만 쓴다(스스로 받지 않음).

  정리     Prettier · Biome — 편집기의 글을 표준 입력으로 주고 결과 글만 받는다(파일은 안 건드림)
  ESLint   글을 표준 입력으로 → 밑줄·고칠 글. 설정 파일(eslint.config.js)은 코드라서 화면이 폴더마다 한 번 물은 뒤에만 부른다
  시험     Vitest · Jest — 결과 JSON 을 나무로(ide.TestRun 이 부름) · 시험 ↔ 소스 찾기 · 새 시험 틀
모노레포면 그 파일에서 위로 올라가며 가장 가까운 node_modules 를 쓴다.
"""
import json
import os
import re
import shutil
import subprocess

NOWIN = 0x08000000 if os.name == "nt" else 0
SKIP = {"node_modules", ".git", "dist", "build", "out", ".next", ".nuxt", "coverage", "vendor", ".svn", ".turbo", ".cache"}
JS = re.compile(r"\.([mc]?[jt]sx?|vue)$", re.I)
TEST = re.compile(r"(\.(test|spec)\.[mc]?[jt]sx?$)|(^|/)__tests__/", re.I)
ESL = ("eslint.config.js", "eslint.config.mjs", "eslint.config.cjs", "eslint.config.ts", "eslint.config.mts", "eslint.config.cts",
       ".eslintrc.js", ".eslintrc.cjs", ".eslintrc.json", ".eslintrc.yml", ".eslintrc.yaml", ".eslintrc")
PRE = (".prettierrc", ".prettierrc.json", ".prettierrc.yml", ".prettierrc.yaml", ".prettierrc.js", ".prettierrc.cjs", ".prettierrc.mjs", ".prettierrc.toml", "prettier.config.js", "prettier.config.cjs", "prettier.config.mjs", "prettier.config.ts")

SEP = " › "


def _ups(root, path):
    """그 파일의 폴더부터 작업 폴더까지(절대 경로)."""
    d = path.replace("\\", "/").rpartition("/")[0]
    while True:
        yield os.path.join(root, *d.split("/")) if d else root
        if not d:
            return
        d = d.rpartition("/")[0]


def _json(p):
    try:
        with open(p, encoding="utf-8-sig") as f:
            v = json.load(f)
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def tool(root, path, pkg, cmd):
    """가장 가까운 node_modules 의 그 도구 → (실행할 js, 프로젝트 폴더) · 없으면 None."""
    for d in _ups(root, path):
        b = os.path.join(d, "node_modules", *pkg.split("/"))
        v = _json(os.path.join(b, "package.json")).get("bin")
        v = v.get(cmd) if isinstance(v, dict) else v
        if v and os.path.isfile(os.path.join(b, v)):
            return os.path.join(b, v), d
    return None


def _asked(root, path, pkg, confs, key=""):
    """설정 파일이 있거나 package.json 에 적혀 있나 — 다른 패키지에 딸려 온 것은 쓰지 않는다. → 설정이 있는 폴더"""
    for d in _ups(root, path):
        if any(os.path.isfile(os.path.join(d, c)) for c in confs):
            return d
        pj = _json(os.path.join(d, "package.json"))
        if key and key in pj:
            return d
        if pkg and any(pkg in (pj.get(k) or {}) for k in ("dependencies", "devDependencies")):
            return d
    return ""


def _run(js, args, cwd, text, sec):
    node = shutil.which("node")
    if not node:
        raise ValueError("node 가 없습니다 — nodejs.org 에서 받으세요")
    try:
        return subprocess.run([node, js] + args, cwd=cwd, input=text.encode("utf-8"), capture_output=True, timeout=sec, creationflags=NOWIN,
                              env=dict(os.environ, NO_COLOR="1", FORCE_COLOR="0"))
    except subprocess.TimeoutExpired:
        raise ValueError("%d초 안에 끝나지 않았습니다" % sec) from None


def _say(b):
    return re.sub(r"\x1b\[[0-9;]*m", "", b.decode("utf-8", "replace")).strip()


def fmt(root, path, text):
    """→ {"tool", "text", "same"} · 깔린 것이 없으면 {"tool": ""}"""
    full = os.path.join(root, *path.split("/"))
    for label, pkg, cmd, confs in (("Biome", "@biomejs/biome", "biome", ("biome.json", "biome.jsonc")), ("Prettier", "prettier", "prettier", PRE)):
        d = _asked(root, path, pkg if pkg == "prettier" else "", confs, "prettier" if pkg == "prettier" else "")
        t = tool(root, path, pkg, cmd) if d else None
        if not t:
            continue
        r = _run(t[0], ["format", "--stdin-file-path=" + full] if label == "Biome" else ["--stdin-filepath", full], d, text, 40)
        out = r.stdout.decode("utf-8", "replace").replace("\r\n", "\n")
        if r.returncode or not out and text.strip():
            s = _say(r.stderr or r.stdout)
            m = re.search(r"(SyntaxError: [^\n]*?) \((\d+):\d+\)", s)
            b = re.search(r":(\d+):\d+ parse .*?× ([^\n]+)", s, re.S)
            if b:
                raise ValueError("문법 오류가 있어 정리하지 못했습니다 — %s · 줄 %s" % (b.group(2).strip(), b.group(1)))
            raise ValueError("문법 오류가 있어 정리하지 못했습니다 — %s · 줄 %s" % (m.group(1), m.group(2)) if m else "%s 가 돌지 못했습니다: %s" % (label, re.sub(r"\s+", " ", s)[:300] or "출력 없음"))
        return {"tool": label, "text": out, "same": out == text}
    return {"tool": ""}


def lint_at(root, path):
    """이 파일에 ESLint 를 쓸 수 있나 — 코드를 돌리지 않고 파일만 본다."""
    d = _asked(root, path, "", ESL, "eslintConfig")
    return {"ok": bool(d and tool(root, path, "eslint", "eslint")), "conf": bool(d)}


def lint(root, path, text):
    """→ {list: [[줄, 칸, 끝 줄, 끝 칸, 심각(1·2), 말, 규칙, [시작, 끝, 글] | None]], err}"""
    d, t = _asked(root, path, "", ESL, "eslintConfig"), tool(root, path, "eslint", "eslint")
    if not d or not t:
        return {"list": [], "err": ""}
    r = _run(t[0], ["--stdin", "--stdin-filename", os.path.join(root, *path.split("/")), "--format", "json"], d, text, 60)
    try:
        v = json.loads(r.stdout.decode("utf-8", "replace") or "[]")
    except ValueError:
        v = None
    if v is None or r.returncode not in (0, 1):
        s = _say(r.stderr or r.stdout)
        return {"list": [], "err": re.sub(r"\s+", " ", re.sub(r"^Oops![^\n]*\n+(ESLint: [\d.]+\s*)?", "", s))[:400] or "ESLint 가 돌지 못했습니다"}
    out = []
    for m in (v[0]["messages"] if v else [])[:1000]:
        if not m.get("ruleId") and "ignore" in (m.get("message") or "").lower():
            continue                                           # 무시 목록에 든 파일 · 설정에 안 걸리는 종류
        f = m.get("fix")
        a, b = m.get("line") or 1, m.get("column") or 1
        out.append([a, b, m.get("endLine") or a, m.get("endColumn") or b + 1, m.get("severity") or 2, m.get("message") or "", m.get("ruleId") or "", [f["range"][0], f["range"][1], f["text"]] if f else None])
    return {"list": out, "err": ""}


# ---------------------------------------------------------------- 시험
def kinds(root):
    """돌릴 수 있는 것 — 작업 폴더 바로 아래 두 단계까지 본다(모노레포)."""
    out = []
    for k in ("vitest", "jest"):
        if any(tool(root, p + "/x", k, k) for p in [""] + _pkgs(root)):
            out.append(k)
    return out


def _pkgs(root):
    out = []
    for a in _dirs(root):
        out.append(a)
        out += [a + "/" + b for b in _dirs(os.path.join(root, a))]
    return [p for p in out if os.path.isdir(os.path.join(root, p, "node_modules"))][:30]


def _dirs(d):
    try:
        return sorted(e.name for e in os.scandir(d) if e.is_dir(follow_symlinks=False) and e.name not in SKIP and e.name[0] != ".")[:60]
    except OSError:
        return []


def test_argv(root, kind, targets, out):
    """→ (명령, cwd). 대상은 파일 경로 또는 「파일::온전한 이름」."""
    fs = list(dict.fromkeys(t.split("::")[0] for t in targets))
    names = [t.split("::", 1)[1] for t in targets if "::" in t]
    first = fs[0] if fs else ""
    t = tool(root, first or "x", kind, kind) or next((v for v in (tool(root, p + "/x", kind, kind) for p in _pkgs(root)) if v), None)
    node = shutil.which("node")
    if not t or not node:
        raise ValueError("%s 을(를) 찾지 못했습니다 — npm install 을 먼저 하세요" % kind if node else "node 가 없습니다")
    js, d = t
    rel = [os.path.relpath(os.path.join(root, *f.split("/")), d).replace("\\", "/") if os.path.exists(os.path.join(root, *f.split("/"))) else f for f in fs]
    esc = lambda n: "( > | )".join(re.sub(r"([.*+?^${}()|[\]\\/])", r"\\\1", x) for x in n.split(SEP))  # noqa: E731 — Jest 는 빈칸, Vitest 는 판마다 다르게 잇는다
    pat = ["-t", "^ ?(" + "|".join(map(esc, names)) + ")$"] if names else []
    if kind == "vitest":
        return [node, js, "run", "--reporter=default", "--reporter=json", "--outputFile.json=" + out, "--includeTaskLocation"] + rel + pat, d
    return [node, js, "--json", "--outputFile=" + out, "--testLocationInResults"] + (["--runTestsByPath"] + rel if rel and all(os.path.isfile(os.path.join(d, f)) for f in rel) else rel) + pat, d


def test_parse(root, path):
    v = _json(path)
    if "testResults" not in v:
        return {"cases": [], "note": "결과 파일이 없습니다 — 아래 출력을 보세요"}
    cases, memo = [], {}
    for s in v["testResults"]:
        try:
            f = os.path.relpath(s.get("name") or "", root).replace("\\", "/")
        except ValueError:
            f = s.get("name") or ""
        if not s.get("assertionResults") and s.get("status") == "failed":
            cases.append({"suite": f, "name": "(파일을 읽지 못함)", "file": f, "line": 1, "status": "error", "time": 0, "msg": _say(str(s.get("message") or "").encode())[:20000], "node": f})
        for a in s.get("assertionResults") or []:
            up = [t for t in a.get("ancestorTitles") or [] if t]
            st = {"passed": "pass", "failed": "fail"}.get(a.get("status"), "skip")
            ln = (a.get("location") or {}).get("line") or _line(root, f, a.get("title") or "", memo)
            cases.append({"suite": f + (" › " + " › ".join(up) if up else ""), "name": a.get("title") or "", "file": f, "line": ln, "status": st, "time": (a.get("duration") or 0) / 1000,
                          "msg": _say("\n".join(a.get("failureMessages") or []).encode("utf-8"))[:20000], "node": f + "::" + SEP.join(up + [a.get("title") or ""])})
    return {"cases": cases[:5000]}


def _line(root, f, title, memo):
    if f not in memo:
        try:
            with open(os.path.join(root, *f.split("/")), encoding="utf-8", errors="replace") as h:
                memo[f] = h.read().split("\n")
        except OSError:
            memo[f] = []
    return next((i for i, s in enumerate(memo[f], 1) if title and title in s), 0)


class Files(list):
    pk = frozenset()                                           # package.json 이 있는 자리


def _up_rel(path):
    d = path.rpartition("/")[0]
    while d:
        yield d
        d = d.rpartition("/")[0]


def _files(root, cap=40000):
    out, st, pk = Files(), [""], set()
    while st and len(out) < cap:
        d = st.pop()
        try:
            es = list(os.scandir(os.path.join(root, d)))
        except OSError:
            continue
        for e in es:
            p = d + "/" + e.name if d else e.name
            if e.is_dir(follow_symlinks=False):
                if e.name not in SKIP:
                    st.append(p)
            elif e.name == "package.json":
                pk.add(p)
            elif JS.search(e.name) and not e.name.endswith(".d.ts"):
                out.append(p)
    out.pk = pk
    return out


def vues(root, path):
    """같은 패키지의 .vue 파일 — 템플릿에서 아직 import 안 한 컴포넌트를 고르게."""
    fs = _files(root)
    pk = next((p for p in _up_rel(path) if p + "/package.json" in fs.pk), "")
    xs = [p for p in fs if p.lower().endswith(".vue") and p != path and (not pk or p.startswith(pk + "/"))]
    return {"list": xs[:2000], "ts": any(p.endswith(".ts") and (not pk or p.startswith(pk + "/")) for p in fs)}


def _base(p):
    return re.sub(r"(\.(test|spec))?\.([mc]?[jt]sx?|vue)$", "", p.rsplit("/", 1)[-1], flags=re.I)


def test_of(root, path):
    """→ {me, test, list: 갈 곳, use: 이 파일을 쓰는 시험, make}"""
    fs, b = _files(root), _base(path)
    key = b.lower() if b.lower() != "index" else ""
    near = lambda p: (-len(os.path.commonprefix([p.split("/"), path.split("/")])), len(p), p)  # noqa: E731
    it = bool(TEST.search(path))
    hit = sorted((p for p in fs if p != path and key and _base(p).lower() == key and bool(TEST.search(p)) != it), key=near)
    if it and len(hit) > 1 and near(hit[0])[0] < near(hit[1])[0]:
        hit = hit[:1]
    use = []
    if not it:
        rx = re.compile(r"""['"][^'"]*\b""" + re.escape(b) + r"""(\.([mc]?[jt]sx?|vue))?['"]""")
        for p in fs:
            if TEST.search(p) and p not in hit:
                try:
                    with open(os.path.join(root, *p.split("/")), encoding="utf-8", errors="replace") as h:
                        if rx.search(h.read(200000)):
                            use.append(p)
                except OSError:
                    pass
    return {"me": path.rsplit("/", 1)[-1], "test": it, "list": hit[:50], "use": use[:50], "make": "" if it or hit else _spot(fs, path)}


def _spot(fs, path):
    """새 시험 자리 — 이 프로젝트가 하던 대로: 옆에(.test·.spec) · __tests__ · tests 폴더."""
    pk = next((p for p in _up_rel(path) if p and p + "/package.json" in fs.pk), "")     # 모노레포 — 그 패키지 안에서만 본다
    if pk:
        sub = Files(p[len(pk) + 1:] for p in fs if p.startswith(pk + "/"))
        return pk + "/" + _spot(sub, path[len(pk) + 1:])
    d, _, n = path.rpartition("/")
    ext, b = n[n.rindex("."):], _base(path)
    if ext.lower() == ".vue":
        ext = ".ts" if any(p.endswith(".ts") for p in fs) else ".js"
    ts = [p for p in fs if TEST.search(p) and re.search(r"\.(test|spec)\.", p)]
    kind = ".spec" if sum(".spec." in p for p in ts) * 2 > len(ts) else ".test"
    low = {re.sub(r"\.([mc]?[jt]sx?|vue)$", "", p, flags=re.I) for p in fs}
    side = sum(re.sub(r"\.(test|spec)\.[mc]?[jt]sx?$", "", p, flags=re.I) in low for p in ts)
    if ts and side * 2 < len(ts):
        if sum("/__tests__/" in "/" + p for p in ts) * 2 >= len(ts):
            return (d + "/" if d else "") + "__tests__/" + b + kind + ext
        top = max({p.split("/")[0] for p in ts}, key=lambda t: sum(p.startswith(t + "/") for p in ts))
        if top not in ("src", "lib", "app", "packages"):
            return top + "/" + re.sub(r"^(src|lib|app)/", "", (d + "/") if d else "") + b + kind + ext
    return (d + "/" if d else "") + b + kind + ext


def test_new(root, path):
    """→ {path, text} — 내보내는 이름마다 빈 시험 하나."""
    fs = _files(root)
    to = _spot(fs, path)
    if os.path.exists(os.path.join(root, *to.split("/"))):
        raise ValueError("이미 있는 파일입니다 — " + to)
    with open(os.path.join(root, *path.split("/")), encoding="utf-8", errors="replace") as h:
        s = h.read()
    if path.lower().endswith(".vue"):
        rel = os.path.relpath(path, os.path.dirname(to) or ".").replace("\\", "/")
        n = re.sub(r"\W", "", _base(path)) or "Comp"
        n = n[0].upper() + n[1:]
        need = re.search(r"defineProps|^\s+props\s*:", s, re.M)            # 받는 값이 있으면 빈 채로 그리다 멈출 수 있다 — 자리만
        tu = any(os.path.isdir(os.path.join(d, "node_modules", "@vue", "test-utils")) for d in _ups(root, path))
        head = (["import { mount } from '@vue/test-utils';"] if tu else []) + (["import { describe, expect, it } from 'vitest';"] if tool(root, path, "vitest", "vitest") else [])
        head.append("import %s from '%s';" % (n, rel if rel.startswith(".") else "./" + rel))
        body = "  it('그려진다', () => {\n    const w = mount(%s, { props: {} });   // 꼭 있어야 하는 props 를 넣으세요\n    expect(w.exists()).toBe(true);\n  });" % n if tu and not need else ("  // const w = mount(%s, { props: { … } });\n" % n if tu else "") + "  it.todo('works');"
        head = head if tu and not need else [h.replace("describe, expect, it", "describe, it") for h in head]
        return {"path": to, "text": "\n".join(head) + "\n\ndescribe('%s', () => {\n%s\n});\n" % (n, body)}
    names = re.findall(r"^export\s+(?:async\s+)?(?:function\*?|class|const|let|enum|abstract\s+class)\s+([A-Za-z_$][\w$]*)", s, re.M)
    for g in re.findall(r"^export\s*\{([^}]*)\}(?!\s*from)", s, re.M):
        names += [x.split(" as ")[-1].strip() for x in g.split(",") if x.strip() and not x.strip().startswith("type ")]
    names = [n for n in dict.fromkeys(names) if n != "default"]
    dm = re.search(r"^export\s+default\s+(?:async\s+)?(?:function\*?\s*|class\s+)?([A-Za-z_$][\w$]*)?", s, re.M)
    dn = (dm.group(1) if dm and dm.group(1) not in (None, "async", "function", "class", "new") else re.sub(r"\W", "", _base(path)) or "it") if dm else ""
    cjs = not names and not dm and re.search(r"\bmodule\.exports\b|^exports\.", s, re.M)
    if cjs:
        g = re.search(r"module\.exports\s*=\s*\{([^}]*)\}", s)
        names = [m for m in re.findall(r"(?:^|[,{\s])([A-Za-z_$][\w$]*)\s*(?=[,:}]|$)", g.group(1))] if g else re.findall(r"^exports\.([\w$]+)", s, re.M)
        names = list(dict.fromkeys(names))
    rel = os.path.relpath(path, os.path.dirname(to) or ".").replace("\\", "/")
    rel = rel if rel.startswith(".") else "./" + rel
    rel = rel if cjs or re.search(r"\.m[jt]s$", path) else re.sub(r"\.[jt]sx?$", "", rel)
    rel = re.sub(r"\.mts$", ".mjs", rel)
    v = tool(root, path, "vitest", "vitest")
    head = ["import { describe, expect, it } from 'vitest';"] if v else []
    if cjs:
        head.append("const %s = require('%s');" % ("{ " + ", ".join(names) + " }" if names else re.sub(r"\W", "", _base(path)), rel))
    elif names or dn:
        head.append("import %s from '%s';" % (", ".join(([dn] if dn else []) + (["{ " + ", ".join(names) + " }"] if names else [])), rel))
    blocks = ["describe('%s', () => {\n  it.todo('works');\n});" % n for n in ([dn] if dn else []) + names] or ["it.todo('works');"]
    if head and v and "expect" in head[0]:
        head[0] = "import { describe, it } from 'vitest';" if names or dn else "import { it } from 'vitest';"
    return {"path": to, "text": "\n".join(head) + ("\n\n" if head else "") + "\n\n".join(blocks) + "\n"}
