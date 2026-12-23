"""작업대 3차(12-19) — PhpStorm·VS Code 에 견줘 빈 곳 넷. 화면은 ide4.js 끝의 「3차」 절, 요청은 ide4.py do_sa_* · do_at_* · do_mg_* · do_hr_*.

① 모두 찾기의 「심볼」 — 작업 폴더 전체에서 클래스·함수·메서드 이름 (PhpStorm Search Everywhere 의 Symbols, VS Code Ctrl+T)
   git 저장소면 git grep(.gitignore 따름) 한 번, 아니면 폴더를 훑는다. 언어마다 정의 모양 하나씩 — 언어 서버 없이도 된다.
② 고치면 시험 자동 — 저장한 파일과 이어진 시험 찾기 (PhpStorm Toggle auto-test, VS Code Testing continuous run)
③ 3단 병합 — 충돌 파일의 기준·내 것·들어온 것 세 판 읽기, 기준까지 넣은 충돌 모양 다시 만들기, 커밋 전 충돌 표시 검사
④ .http 반복 실행 — CSV·JSON 데이터 파일 읽기 (Postman Collection Runner 의 data file)
"""
import csv
import io
import json
import os
import re
import subprocess
import tempfile

import ide

GREP_TIMEOUT = 30
_GITC = {}


def _in_git(root):
    """git 작업 트리인가 — 60초 담아 둔다(키트판 ide.py 에는 이 도우미가 없어 여기 따로 둔다)."""
    import time
    hit = _GITC.get(root)
    if hit and time.time() - hit[0] < 60:
        return hit[1]
    c, out, _ = _git(root, "rev-parse", "--is-inside-work-tree", timeout=10)
    ok = c == 0 and out.strip() == b"true"
    _GITC[root] = (time.time(), ok)
    return ok


# ------------------------------------------------------------------ ① 심볼
# 이름 앞에 오는 말 → 종류. Go 는 func (r *T) Name, PHP 는 function &name, JS 는 const name = (…) => / function
_DEF = (r"(?:\b(?:abstract\s+|final\s+|export\s+|default\s+|public\s+|private\s+|protected\s+|static\s+|async\s+|pub(?:\([\w:]+\))?\s+|readonly\s+)*"
        r"(class|interface|trait|enum|struct|record|function|def|func|fn|type|object|module|namespace)\s+(?:\([^)]*\)\s*)?[&*]?"
        r"|\b(?:const|let|var)\s+)")
SYM_KIND = {"class": "클래스", "interface": "인터페이스", "trait": "트레이트", "enum": "열거", "struct": "구조체", "record": "레코드",
            "function": "함수", "def": "함수", "func": "함수", "fn": "함수", "type": "타입", "object": "객체", "module": "모듈",
            "namespace": "이름공간", "": "함수"}
_SYM_LINE = re.compile(_DEF + r"([A-Za-z_\x80-\uffff][\w\x80-\uffff]*)")
_ARROW = re.compile(r"\b(?:const|let|var)\s+[\w$]+\s*=\s*(?:async\s+)?(?:function\b|\([^)]*\)\s*(?::\s*[^=]+)?=>|[\w$]+\s*=>)")
_SKIP_PATH = re.compile(r"(^|/)(vendor|node_modules|dist|build|\.min\.)|\.(md|txt|json|lock|ya?ml|xml|css|svg|map)$", re.I)


def _sym_rx(q):
    """git grep -P 에 줄 정규식 — 이름 안에 q 가 들어간 정의 줄만."""
    w = re.escape(q)
    return (r"(?:\b(?:class|interface|trait|enum|struct|record|function|def|func|fn|type|object|module|namespace)\s+(?:\([^)]*\)\s*)?[&*]?"
            r"|\b(?:const|let|var)\s+)[\w]*" + w)


_CODE = ["*.php", "*.inc", "*.py", "*.js", "*.mjs", "*.cjs", "*.jsx", "*.ts", "*.tsx", "*.mts", "*.vue", "*.go", "*.rs", "*.java", "*.kt", "*.cs",
         "*.rb", "*.swift", "*.scala", "*.ps1", "*.sh", "*.html", "*.htm"]


def _git_defs(root, pat, globs, vendor=False, cap=1500):
    """git grep -P 로 정의 줄 → {items, more} · git 이 못 하면 None. globs 에 든 코드 파일만(무늬가 많으면 느려서 vendor 는 결과에서 거른다).
    서브모듈 저장소(회사 link-workspace 꼴)는 안까지 본다(--untracked 와 같이 못 씀)."""
    sub = os.path.isfile(os.path.join(root, ".gitmodules"))
    cut = False
    try:
        p = subprocess.run(["git", "-c", "core.quotepath=off", "grep", "--recurse-submodules" if sub else "--untracked", "-n", "--column", "-I", "-z", "-i", "-P",
                            "--no-color", "-e", pat, "--", *globs], cwd=root, capture_output=True, timeout=GREP_TIMEOUT, creationflags=ide._NOWIN)
        raw = p.stdout
    except subprocess.TimeoutExpired as e:                        # 12-22 큰 저장소의 첫 찾기(디스크를 처음 읽음)는 30초를 넘기도 한다 — 그때까지 찾은 것은 보인다(예전엔 0건)
        raw, cut = e.stdout or b"", True
    except OSError:
        return None
    if not cut and p.returncode not in (0, 1):
        return None
    items = []
    for ln in raw.split(b"\n"):
        parts = ln.split(b"\0", 3)
        if len(parts) < 4:
            continue
        try:
            text = parts[3].decode("utf-8")
        except UnicodeDecodeError:
            text = parts[3].decode("cp949", "replace")
        items.append({"path": parts[0].decode("utf-8", "replace"), "line": int(parts[1]), "col": int(parts[2]), "text": text.strip()[:300]})
        if len(items) >= cap:
            return {"items": items, "more": True}
    return {"items": items, "more": cut}


PHP_KIND = {"class": "클래스", "interface": "인터페이스", "trait": "트레이트", "enum": "열거"}


def php_symbols(x, q, vendor=False, cap=3000):
    """PHP 색인(phpindex.Index, 이미 만든 것)에서 — 클래스·함수·메서드. 메서드는 「클래스::이름」 으로 보인다."""
    ql, out = q.lower(), []
    with x.lock:
        cls, fns = x.cls, x.fns
    for cs in list(cls.values()):
        for c in cs:
            f = c.get("file") or ""
            if f.startswith("<") or (not vendor and _SKIP_PATH.search(f)):
                continue
            short = (c["n"] or "").rsplit("\\", 1)[-1]
            if ql in short.lower():
                out.append({"name": short, "kind": PHP_KIND.get(c.get("k"), "클래스"), "path": f, "line": c.get("l") or 1, "col": 1, "text": c["n"]})
            for m in c.get("m") or []:
                if ql in (m.get("n") or "").lower():
                    out.append({"name": m["n"], "kind": "메서드", "path": f, "line": m.get("l") or 1, "col": 1, "text": short + "::" + m["n"] + "()", "in": short})
            if len(out) > cap:
                return out
    for k, ms in list(fns.items()):
        if ql not in k:
            continue
        for m in ms:
            f = m.get("file") or ""
            if f.startswith("<") or (not vendor and _SKIP_PATH.search(f)):
                continue
            out.append({"name": m["n"].rsplit("\\", 1)[-1], "kind": "함수", "path": f, "line": m.get("l") or 1, "col": 1, "text": m["n"] + "()"})
    return out


def symbols(root, q, limit=60, vendor=False, php=None, part="all"):
    """→ {items: [{name, kind, path, line, col, text}], ms, more, via} — 이름이 q 와 같으면 맨 앞, 앞이 같으면 다음, 들어 있으면 그다음.
    php: 다 만든 PHP 색인이 있으면 PHP 는 거기서(아주 큰 회사 저장소에서 git grep 은 2~15초, 색인은 0.1초), 나머지 언어만 git grep.
    part: "php" 면 색인 것만(바로 답), "grep" 이면 git grep 것만 — 화면이 둘을 따로 불러 빠른 쪽을 먼저 보인다."""
    import time
    q = str(q or "").strip().lstrip("#@").strip()
    if len(q) < 2 or not re.fullmatch(r"[\w\x80-\uffff$]+", q):
        return {"items": [], "ms": 0, "more": False}
    t0 = time.time()
    out, via = [], []
    globs = list(_CODE)
    if php is not None:
        if part != "grep":
            out = php_symbols(php, q, vendor)
            via.append("PHP 색인")
        globs = [g for g in globs if g not in ("*.php", "*.inc")]
    if part == "php":
        r = {"items": []}
    else:
        r = _git_defs(root, _sym_rx(q), globs, vendor) if _in_git(root) else None
        if r is None:
            r = ide.find(root, _sym_rx(q), mode="text", regex=True)
            via.append("폴더 훑기")
        else:
            via.append("git grep")
    ql, seen = q.lower(), {(s["path"], s["line"], s["name"]) for s in out}
    for it in r.get("items") or []:
        p = it["path"]
        if not vendor and _SKIP_PATH.search(p):
            continue
        line = it.get("text") or ""
        for m in _SYM_LINE.finditer(line):
            kw, name = m.group(1) or "", m.group(2)
            if ql not in name.lower():
                continue
            if not kw and not _ARROW.search(line[m.start():]):          # const x = 1 은 심볼이 아니다 — 함수만
                continue
            k = (p, it["line"], name)
            if k in seen:
                continue
            seen.add(k)
            out.append({"name": name, "kind": SYM_KIND.get(kw, "함수"), "path": p, "line": it["line"], "col": (it.get("col") or 1),
                        "text": line[:160]})
    n = lambda s: s["name"].lower()  # noqa: E731
    out.sort(key=lambda s: (n(s) != ql, not n(s).startswith(ql), s["kind"] not in ("클래스", "인터페이스", "트레이트", "열거"),
                            len(s["name"]), s["path"].count("/"), s["path"]))
    return {"items": out[:limit], "ms": int((time.time() - t0) * 1000), "more": len(out) > limit or bool(r.get("more")), "via": " + ".join(via)}


# ------------------------------------------------------------------ ② 이어진 시험
_TEST_FILE = re.compile(r"(^|/)test_[^/]+\.py$|_test\.(py|go)$|(Test|TestCase|Cest)\.php$|\.(test|spec)\.[mc]?[jt]sx?$|(^|/)__tests__/.+\.[mc]?[jt]sx?$", re.I)


def _files(root):
    """작업 폴더 파일 목록(상대 경로, /) — git 이면 ls-files, 아니면 훑기(6만 개까지)."""
    if _in_git(root):
        try:
            p = subprocess.run(["git", "-c", "core.quotepath=off", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=root,
                               capture_output=True, timeout=30, creationflags=ide._NOWIN)
            if p.returncode == 0:
                return [x for x in p.stdout.decode("utf-8", "replace").split("\0") if x]
        except (OSError, subprocess.SubprocessError):
            pass
    return [rp for rp, _f in ide._walk(root)]


def _read(root, rel, cap=400000):
    try:
        with open(os.path.join(root, *rel.split("/")), "rb") as f:
            return f.read(cap).decode("utf-8", "replace")
    except OSError:
        return ""


def _target(kind, rel):
    """시험 파일 → 그 도구의 대상 글자."""
    if kind == "unittest":
        return re.sub(r"\.py$", "", rel).replace("/", ".")
    if kind == "phpunit":
        return rel.rsplit("/", 1)[-1][:-4]
    return rel                                                            # pytest·vitest·jest — 파일 경로


def related_tests(root, kind, paths, limit=30):
    """저장한 파일들 → 먼저 돌릴 시험 {targets, files, why}. 못 찾으면 targets 가 비어 있다(부른 쪽이 「모두」로).
    ① 시험 파일 자신 ② 이름 짝(a.py ↔ test_a.py · Foo.php ↔ FooTest.php · x.ts ↔ x.test.ts) ③ 그 모듈·클래스를 부르는 시험."""
    kind = str(kind or "")
    ext = {"pytest": (".py",), "unittest": (".py",), "phpunit": (".php",), "vitest": (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts", ".vue"),
           "jest": (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts", ".vue")}.get(kind)
    if not ext:
        return {"targets": [], "files": [], "why": ["이 도구(%s)는 이어진 시험을 고르지 않고 모두 돌립니다" % kind]}
    paths = [str(p).replace("\\", "/").strip("/") for p in (paths or []) if str(p).strip()][:20]
    allf = [f for f in _files(root) if f.lower().endswith(ext)]
    tests = [f for f in allf if _TEST_FILE.search(f) and not re.search(r"(^|/)(vendor|node_modules)/", f)]
    got, why = [], []

    def add(f, w):
        if f not in got:
            got.append(f)
            why.append("%s — %s" % (f, w))
    for p in paths:
        if not p.lower().endswith(ext):
            continue
        base = p.rsplit("/", 1)[-1]
        stem = re.sub(r"\.[^.]+$", "", base)
        if p in tests:
            add(p, "고친 파일이 시험")
            continue
        low = stem.lower()
        pair = {"test_" + low + ".py", low + "_test.py", low + "test.php", low + ".test", low + ".spec"}
        for t in tests:
            tb = t.rsplit("/", 1)[-1].lower()
            if tb in pair or re.sub(r"\.[mc]?[jt]sx?$", "", tb) in pair or re.sub(r"(integration|unit|feature|functional)?test\.php$", "test.php", tb) in pair:
                add(t, "이름 짝(%s)" % base)
        # 부르는 시험 — 파이썬 import·PHP 클래스 이름·JS import 경로
        if kind in ("pytest", "unittest"):
            mod = re.sub(r"\.py$", "", p).replace("/", ".")
            pats = [re.compile(r"^\s*(?:from\s+[\w.]*\b%s\b\s+import|import\s+[\w.]*\b%s\b)" % (re.escape(stem), re.escape(stem)), re.M)]
            if "." in mod:
                pats.append(re.compile(r"\b%s\b" % re.escape(mod)))
        elif kind == "phpunit":
            cls = re.search(r"^\s*(?:abstract\s+|final\s+|readonly\s+)*(?:class|interface|trait|enum)\s+(\w+)", _read(root, p), re.M)
            pats = [re.compile(r"\b%s\b" % re.escape(cls.group(1) if cls else stem))]
        else:
            pats = [re.compile(r"""(?:from|require\(|import\()\s*['"][^'"]*[/'"]%s(?:\.[mc]?[jt]sx?|\.vue)?['"]""" % re.escape(stem))]
        for t in tests:
            if t in got or len(got) >= limit:
                continue
            s = _read(root, t)
            if any(x.search(s) for x in pats):
                add(t, "%s 을(를) 부름" % base)
    got = got[:limit]
    return {"targets": list(dict.fromkeys(_target(kind, f) for f in got)), "files": got, "why": why[:limit]}


# ------------------------------------------------------------------ ③ 3단 병합
MARK_A, MARK_B = re.compile(r"^<{7}(?: |$)", re.M), re.compile(r"^>{7}(?: |$)", re.M)


def _git(root, *args, data=None, timeout=60):
    try:
        p = subprocess.run(["git", "-c", "core.quotepath=off", "-C", root, *args], input=data, capture_output=True, timeout=timeout, creationflags=ide._NOWIN)
    except (OSError, subprocess.SubprocessError) as e:
        return 1, b"", str(e)
    return p.returncode, p.stdout, p.stderr.decode("utf-8", "replace").strip()


def unmerged(root):
    """충돌이 남은 파일(git 이 U 로 보는 것) — 작업 폴더 기준 경로."""
    c, out, _ = _git(root, "diff", "--name-only", "--diff-filter=U", "--relative", "-z")
    return sorted({x for x in out.decode("utf-8", "replace").split("\0") if x}) if c == 0 else []


def has_markers(text):
    return bool(MARK_A.search(text) and MARK_B.search(text))


def marked(root, paths, index=()):
    """고른 파일 중 충돌 표시(<<<<<<< … >>>>>>>)가 남은 것 — 파일은 작업 트리, index 에 든 경로는 받은 판(:경로)을 본다."""
    bad = []
    for p in list(paths or [])[:3000]:
        if p in index:
            c, raw, _ = _git(root, "show", ":" + p)
            raw = raw if c == 0 else b""
        else:
            try:
                full = ide.resolve(root, p)
                if not os.path.isfile(full) or os.path.getsize(full) > 4 * 1024 * 1024:
                    continue
                with open(full, "rb") as f:
                    raw = f.read()
            except (OSError, ValueError):
                continue
        if b"\0" in raw[:8000]:
            continue
        if has_markers(raw.decode("utf-8", "replace")):
            bad.append(p)
    return bad


def merge_load(root, rel):
    """충돌 파일 → {base, ours, theirs (글 또는 None), labels, diff3 (기준까지 넣은 충돌 모양), busy}"""
    rel = str(rel or "").replace("\\", "/").strip("/")
    ide.resolve(root, rel)                                                # 작업 폴더 밖 막기
    c, pre, _ = _git(root, "rev-parse", "--show-prefix")
    full = pre.decode("utf-8", "replace").strip() + rel
    texts = {}
    for n, k in ((1, "base"), (2, "ours"), (3, "theirs")):
        c, raw, _ = _git(root, "show", ":%d:%s" % (n, full))
        texts[k] = None if c != 0 else ({"binary": True} if b"\0" in raw[:8000] else ide.decode(raw))
    if not texts["ours"] and not texts["theirs"]:
        raise ValueError("git 이 이 파일을 충돌로 보지 않습니다(이미 해결 표시했거나 합치는 중이 아님)")
    binary = any(isinstance(v, dict) and v.get("binary") for v in texts.values())
    labels = {"ours": "내 것(HEAD)", "theirs": "들어온 것"}
    for f, what in (("MERGE_HEAD", "합치는 브랜치"), ("CHERRY_PICK_HEAD", "체리픽 커밋"), ("REVERT_HEAD", "되돌리는 커밋"), ("REBASE_HEAD", "리베이스 중인 커밋")):
        c, out, _ = _git(root, "rev-parse", "--short", f)
        if c == 0:
            nm = _git(root, "name-rev", "--name-only", "--no-undefined", f)[1].decode("utf-8", "replace").strip()
            labels["theirs"] = "%s %s%s" % (what, out.decode().strip(), " (" + nm + ")" if nm and not nm.startswith(out.decode().strip()) else "")
            if f == "REBASE_HEAD":                                       # 리베이스는 내 것·들어온 것이 거꾸로다(git 이 말하는 ours = 올라탈 쪽)
                labels = {"ours": "올라탈 쪽(upstream)", "theirs": "내 커밋 " + out.decode().strip()}
            break
    if binary or not texts["ours"] or not texts["theirs"]:                 # 이진이거나 한쪽이 지운 파일 — 줄로는 못 합친다, 한쪽을 고른다
        return {"path": rel, "pick": True, "binary": binary, "gone": "" if texts["ours"] and texts["theirs"] else "theirs" if texts["ours"] else "ours", "labels": labels}
    g = lambda k: texts[k]["text"] if texts[k] else ""  # noqa: E731
    return {"path": rel, "base": g("base") if texts["base"] else None, "ours": g("ours"), "theirs": g("theirs"), "labels": labels,
            "diff3": diff3(g("ours"), g("base"), g("theirs"), labels)}


def diff3(ours, base, theirs, labels=None):
    """세 판 → 기준까지 넣은 충돌 모양(git merge-file --diff3). 겹치지 않는 고침은 git 이 이미 합친다."""
    labels = labels or {}
    d = tempfile.mkdtemp(prefix="dnc-merge-")
    try:
        ps = []
        for n, t in (("o", ours), ("b", base or ""), ("t", theirs)):
            p = os.path.join(d, n)
            with open(p, "wb") as f:
                f.write(t.encode("utf-8"))
            ps.append(p)
        c, out, err = _git(d, "merge-file", "-p", "--diff3", "-L", labels.get("ours", "내 것"), "-L", "기준", "-L", labels.get("theirs", "들어온 것"), *ps)
        if c < 0 or (c > 0 and not out):
            raise ValueError("git merge-file 실패: " + err[-200:])
        return out.decode("utf-8", "replace")
    finally:
        import shutil
        shutil.rmtree(d, ignore_errors=True)


# ------------------------------------------------------------------ ④ 데이터 파일
DATA_MAX_ROWS = 1000


def read_data(root, rel):
    """CSV(첫 줄 = 변수 이름) · JSON(객체 배열) → {cols, rows: [{이름: 값}], cut}. Postman 데이터 파일과 같은 모양."""
    rel = str(rel or "").replace("\\", "/").strip("/")
    full = ide.resolve(root, rel)
    if not os.path.isfile(full):
        raise ValueError("데이터 파일이 없습니다: %s" % rel)
    if os.path.getsize(full) > 5 * 1024 * 1024:
        raise ValueError("데이터 파일이 너무 큽니다(5MB 까지)")
    with open(full, "rb") as f:
        dec = ide.decode(f.read())
    if dec.get("binary"):
        raise ValueError("글 파일이 아닙니다 — CSV 나 JSON 을 고르세요")
    text = dec["text"]
    if rel.lower().endswith(".json") or text.lstrip()[:1] in ("[", "{"):
        try:
            v = json.loads(text)
        except ValueError as e:
            raise ValueError("JSON 을 읽지 못했습니다 — %s" % e)
        if isinstance(v, dict):
            v = [v]
        if not isinstance(v, list) or not all(isinstance(x, dict) for x in v):
            raise ValueError("JSON 데이터는 [{\"이름\": 값, …}, …] 모양이어야 합니다")
        rows = [{str(k): (x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)) for k, x in r.items()} for r in v]
    else:
        sample = text[:4096]
        try:
            dia = csv.Sniffer().sniff(sample, delimiters=",;\t")
        except csv.Error:
            dia = csv.excel
        rd = csv.reader(io.StringIO(text), dia)
        head = next(rd, None)
        if not head:
            raise ValueError("CSV 첫 줄(변수 이름)이 없습니다")
        head = [h.strip() for h in head]
        rows = [{head[i]: c for i, c in enumerate(r) if i < len(head) and head[i]} for r in rd if any(x.strip() for x in r)]
    cols = list(dict.fromkeys(k for r in rows for k in r))
    return {"cols": cols, "rows": rows[:DATA_MAX_ROWS], "cut": len(rows) > DATA_MAX_ROWS, "n": len(rows)}
