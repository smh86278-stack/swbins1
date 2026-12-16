"""작업대 Go 도구 (12-16) — 이 PC 의 go 와 깔려 있는 것만 쓴다(스스로 받지 않음).

  정리     gofmt — .golangci.yml 에 formatters 가 있고 golangci-lint 가 있으면 그 규칙대로. 편집기의 글을 표준 입력으로 주고 결과 글만 받는다
  린트     golangci-lint — 저장된 패키지 하나를 본다(밑줄·고칠 글). 무겁고 플러그인을 쓸 수 있어 화면이 폴더마다 한 번 물은 뒤에만
  시험     go test -json → 나무(ide.TestRun 이 한 줄씩 먹인다) · 시험 ↔ 소스 · 새 시험 틀
  원본     정의로 가기가 표준 라이브러리·받아 둔 모듈로 나갈 때 그 파일을 읽기만
"""
import base64
import json
import os
import re
import shutil
import subprocess
import time

import lsp

NOWIN = 0x08000000 if os.name == "nt" else 0
SKIP = {"node_modules", ".git", "vendor", "testdata", "dist", "build", ".svn", ".idea", ".cache"}
CONF = (".golangci.yml", ".golangci.yaml", ".golangci.toml", ".golangci.json")
FUNC = re.compile(r"^func\s+((?:Test|Example|Fuzz)(?:[^a-z\s(\[][^\s(\[]*)?)\s*\(", re.M)


def exe(name):
    p = shutil.which(name, path=lsp._search_path())
    if not p and name == "gofmt":                              # gofmt 는 go 옆에 있다
        g = exe("go")
        p = shutil.which("gofmt", path=os.path.dirname(os.path.realpath(g))) if g else None
    return p


def _go():
    g = exe("go")
    if not g:
        raise ValueError("go 가 없습니다 — go.dev 에서 받으세요(무료)")
    return g


def _run(av, cwd, text=None, sec=60):
    try:
        return subprocess.run(av, cwd=cwd, input=None if text is None else text.encode("utf-8"), stdin=subprocess.DEVNULL if text is None else None,
                              capture_output=True, timeout=sec, creationflags=NOWIN, env=dict(os.environ, NO_COLOR="1", PATH=lsp._search_path()))
    except subprocess.TimeoutExpired:
        raise ValueError("%d초 안에 끝나지 않았습니다" % sec) from None
    except OSError as e:
        raise ValueError("돌리지 못했습니다: %s" % e) from None


def _say(b):
    return re.sub(r"\x1b\[[0-9;]*m", "", b.decode("utf-8", "replace")).strip()


def _read(p, cap=2000000):
    try:
        with open(p, encoding="utf-8-sig", errors="replace") as f:
            return f.read(cap)
    except OSError:
        return ""


def _full(root, rel):
    return os.path.join(root, *[p for p in rel.split("/") if p not in ("", ".")])


def _dir(path):
    return path.replace("\\", "/").rpartition("/")[0]


def _up(root, d, names):
    """그 폴더부터 작업 폴더까지 올라가며 names 가운데 하나가 있는 첫 폴더(상대) · 없으면 None."""
    while True:
        if any(os.path.isfile(os.path.join(_full(root, d), n)) for n in names):
            return d
        if not d:
            return None
        d = d.rpartition("/")[0]


# ---------------------------------------------------------------- 모듈
def mods(root):
    """[(폴더, 모듈 이름)] — 작업 폴더와 그 아래 세 단계까지."""
    out, st = [], [("", 0)]
    while st and len(out) < 60:
        d, n = st.pop(0)
        m = re.search(r"^module\s+\"?([^\s\"]+)", _read(os.path.join(_full(root, d), "go.mod")), re.M)
        if m:
            out.append((d, m.group(1)))
        if n < 3:
            try:
                st += [(d + "/" + e.name if d else e.name, n + 1) for e in sorted(os.scandir(_full(root, d)), key=lambda e: e.name)
                       if e.is_dir(follow_symlinks=False) and e.name not in SKIP and e.name[0] not in "._"][:80]
            except OSError:
                pass
    return out


def _work(root):
    """go.work 가 묶은 폴더들 · 없으면 []."""
    s = re.sub(r"//[^\n]*", "", _read(os.path.join(root, "go.work")))
    xs = [x for g in re.findall(r"^use\s*\(([^)]*)\)", s, re.M) for x in g.split()] + re.findall(r"^use\s+([^\s(]+)", s, re.M)
    return [re.sub(r"^\./?", "", x.strip('"').replace("\\", "/")).strip("/") for x in xs]


def hints(root):
    """실행 구성 추천 — main 패키지와 흔한 명령."""
    if not os.path.isfile(os.path.join(root, "go.mod")):
        return []
    out = []
    for d in [""] + ["cmd/" + x for x in _ls(os.path.join(root, "cmd"))]:
        if any(re.search(r"^package main\b", _read(os.path.join(_full(root, d), f), 20000), re.M) for f in _gos(_full(root, d)) if not f.endswith("_test.go")):
            out.append("go run ." + ("/" + d if d else ""))
    return out + ["go build ./...", "go vet ./...", "go mod tidy"]


def _ls(d):
    try:
        return sorted(e.name for e in os.scandir(d) if e.is_dir(follow_symlinks=False))[:20]
    except OSError:
        return []


def _gos(d):
    try:
        return sorted(e.name for e in os.scandir(d) if e.name.endswith(".go") and e.is_file())
    except OSError:
        return []


# ---------------------------------------------------------------- 정리
def fmt(root, path, text):
    """→ {"tool", "text", "same"} · go 가 없으면 {"tool": ""}"""
    d = _dir(path)
    c = _up(root, d, CONF)
    gl = exe("golangci-lint") if c is not None and re.search(r"formatters", "".join(_read(os.path.join(_full(root, c), n)) for n in CONF)) else None
    if gl:
        av, label = [gl, "fmt", "--stdin"], "golangci-lint"
    else:
        g = exe("gofmt")
        if not g:
            return {"tool": ""}
        av, label = [g], "gofmt"
    r = _run(av, _full(root, d), text, 40)
    out = r.stdout.decode("utf-8", "replace").replace("\r\n", "\n")
    if r.returncode or not out and text.strip():
        s = _say(r.stderr or r.stdout)
        m = re.search(r"(?:<standard input>|<stdin>|stdin|[^\s:]+\.go):(\d+):\d+: ([^\n\"]+)", s)
        raise ValueError("문법 오류가 있어 정리하지 못했습니다 — %s · 줄 %s" % (m.group(2).strip(), m.group(1)) if m else "%s 가 돌지 못했습니다: %s" % (label, re.sub(r"\s+", " ", s)[:300] or "출력 없음"))
    return {"tool": label, "text": out, "same": out == text}


# ---------------------------------------------------------------- 린트
def lint_at(root, path):
    c = _up(root, _dir(path), CONF)
    return {"ok": bool(c is not None and exe("golangci-lint") and _up(root, _dir(path), ("go.mod",)) is not None), "conf": c is not None}


class _Pos:
    """파일의 바이트 자리 → [줄, 칸](칸은 편집기처럼 UTF-16 으로)."""
    def __init__(self, full):
        try:
            with open(full, "rb") as f:
                self.b = f.read(4000000)
        except OSError:
            self.b = b""
        self.at = [0] + [m.end() for m in re.finditer(rb"\n", self.b)]

    def col(self, line, n):
        """그 줄의 앞 n 바이트 → 칸."""
        a = self.at[line - 1] if 0 < line <= len(self.at) else len(self.b)
        return len(self.b[a:a + max(0, n)].decode("utf-8", "replace").encode("utf-16-le")) // 2 + 1

    def off(self, o):
        lo, hi = 0, len(self.at)
        while hi - lo > 1:
            mid = (lo + hi) // 2
            lo, hi = (mid, hi) if self.at[mid] <= o else (lo, mid)
        return [lo + 1, self.col(lo + 1, o - self.at[lo])]


def lint(root, path):
    """저장된 그 패키지 → {files: {경로: [[줄, 칸, 심각(1·2), 말, 규칙, [[줄, 칸, 끝 줄, 끝 칸, 글]…] | None]]}, dir, err}"""
    d, c, m, gl = _dir(path), _up(root, _dir(path), CONF), _up(root, _dir(path), ("go.mod",)), exe("golangci-lint")
    if c is None or m is None or not gl:
        return {"files": {}, "dir": d, "err": ""}
    cwd = _full(root, m)
    pk = "./" + os.path.relpath(_full(root, d), cwd).replace("\\", "/")
    more = ["--max-same-issues=0", "--max-issues-per-linter=0", "--allow-parallel-runners", pk]
    r = _run([gl, "run", "--output.json.path=stdout", "--show-stats=false"] + more, cwd, None, 240)
    if b"unknown flag" in r.stderr:                            # 1.x
        r = _run([gl, "run", "--out-format=json"] + more, cwd, None, 240)
    v = next((x for x in map(_js, r.stdout.decode("utf-8", "replace").splitlines()) if isinstance(x, dict) and "Issues" in x), None)
    if v is None:
        return {"files": {}, "dir": d, "err": re.sub(r"\s+", " ", _say(r.stderr or r.stdout))[:400] or "golangci-lint 가 돌지 못했습니다"}
    out, pos = {}, {}
    for i in (v["Issues"] or [])[:2000]:
        p = i.get("Pos") or {}
        f = next((q for q in (os.path.join(b, p.get("Filename") or "") for b in (_full(root, c), cwd)) if os.path.isfile(q)), None)
        rel = _rel(root, f) if f else None
        if not rel:
            continue
        ps = pos[rel] = pos.get(rel) or _Pos(f)
        fx = next((s["TextEdits"] for s in i.get("SuggestedFixes") or [] if s.get("TextEdits")), None)
        ln = p.get("Line") or 1
        out.setdefault(rel, []).append([ln, ps.col(ln, (p.get("Column") or 1) - 1), 1 if i.get("Severity") in ("warning", "info", "low") else 2, i.get("Text") or "", i.get("FromLinter") or "",
                                        [ps.off(e["Pos"]) + ps.off(e.get("End") or e["Pos"]) + [base64.b64decode(e.get("NewText") or "").decode("utf-8", "replace")] for e in fx] if fx else None])
    err = str((v.get("Report") or {}).get("Error") or "")
    return {"files": out, "dir": d, "err": "코드에 오류가 있어 다 보지 못했습니다" if "typecheck" in err else re.sub(r"\s+", " ", err)[:400]}


def _js(s):
    try:
        return json.loads(s)
    except ValueError:
        return None


def _rel(root, full):
    try:
        r = os.path.relpath(full, root).replace("\\", "/")
    except ValueError:
        return None
    return None if r.startswith("../") or r == ".." else r


# ---------------------------------------------------------------- 시험
def has(root):
    return bool(mods(root))


def test_argv(root, targets):
    """→ (명령, cwd). 대상은 폴더 · 파일 · 「폴더::TestX/하위」 · 비우면 모두."""
    ms, wk = mods(root), _work(root)
    if not ms:
        raise ValueError("go.mod 가 없습니다 — 터미널에서 go mod init 을 먼저 하세요")
    av = [_go(), "test", "-json"]
    top = bool(wk) or ms[0][0] == ""
    if not targets:
        if wk:
            return av + ["./" + (d + "/" if d else "") + "..." for d in wk], root
        if not top and len(ms) > 1:
            raise ValueError("Go 모듈이 여러 개입니다 — 대상 칸에 폴더를 적어 주세요: " + ", ".join(d for d, _ in ms[:8]))
        return av + ["./..."], _full(root, ms[0][0])
    dirs, names = {}, []
    for t in targets:
        p, _, n = t.replace("\\", "/").partition("::")
        p = re.sub(r"^\./", "", p).strip("/")
        if n:
            names.append(n)
        elif p.endswith(".go"):
            if p.endswith("_test.go"):
                ns = FUNC.findall(_read(_full(root, p)))
                if not ns:
                    raise ValueError("이 파일에는 시험이 없습니다 — " + p)
                names += [x for x in ns if x != "TestMain"]
            p = _dir(p)
        elif p.endswith("..."):
            p = p[:-3].strip("/")
            dirs[p] = "/..."
            continue
        else:
            dirs[p] = "/..." if not _gos(_full(root, p)) else ""
            continue
        dirs.setdefault("" if p == "." else p, "")
    first = next(iter(dirs))
    d = "" if wk else _up(root, first, ("go.mod",))
    if d is None:
        raise ValueError("이 폴더 위에 go.mod 가 없습니다 — " + (first or "."))
    cwd = _full(root, d)
    if names:
        lv = names[0].split("/") if len(names) == 1 else None  # 하나면 하위 시험까지 집어서, 여럿이면 맨 위 이름으로(하위까지 섞으면 빠지는 것이 생긴다)
        esc = lambda s: re.sub(r"([.*+?^${}()|[\]\\])", r"\\\1", s)  # noqa: E731
        av += ["-run", "/".join("^%s$" % esc(x) for x in lv) if lv else "^(%s)$" % "|".join(map(esc, dict.fromkeys(n.split("/")[0] for n in names)))]
    return av + ["./" + os.path.relpath(_full(root, p), cwd).replace("\\", "/") + sub for p, sub in dirs.items()], cwd


class Events:
    """go test -json 의 줄을 먹는다 — feed() 는 화면에 보일 글, cases() 는 나무."""
    CUT = 20000

    def __init__(self):
        self.t, self.pk, self.build, self.raw = {}, {}, {}, []

    def feed(self, line):
        v = _js(line) if line.startswith("{") else None
        if not isinstance(v, dict) or "Action" not in v:
            self.raw.append(line)
            return line
        a, o = v["Action"], v.get("Output") or ""
        if a == "build-output":
            self.build[v.get("ImportPath")] = (self.build.get(v.get("ImportPath"), "") + o)[:self.CUT]
            return o
        p, n = v.get("Package") or "", v.get("Test")
        x = self.t.setdefault((p, n), {"out": [], "len": 0, "st": "", "sec": 0}) if n else self.pk.setdefault(p, {"out": [], "len": 0, "st": "", "sec": 0, "bad": ""})
        if a == "output":
            mark = re.match(r"\s*(=== (RUN|PAUSE|CONT|NAME)\b|--- (PASS|FAIL|SKIP|BENCH):)", o)
            if not mark and x["len"] < self.CUT:
                x["out"].append(o)
                x["len"] += len(o)
            return "" if mark and "===" in mark.group(1) else o
        if a in ("pass", "fail", "skip"):
            x["st"], x["sec"] = a, v.get("Elapsed") or 0
            if not n:
                x["bad"] = v.get("FailedBuild") or ""
        return ""

    def cases(self, root, cwd):
        ms = sorted(((m, d) for d, m in mods(root)), key=lambda x: -len(x[0]))
        out, memo, bad = [], {}, set()
        par = {(p, n.rpartition("/")[0]) for p, n in self.t if "/" in n}
        for p, n in list(par):                                 # 하위의 하위도 부모다
            while "/" in n:
                n = n.rpartition("/")[0]
                par.add((p, n))
        low = {(p, n) for (p, n), x in self.t.items() if x["st"] in ("fail", "")}
        for (p, n), x in self.t.items():
            msg, st = "".join(x["out"]).strip("\n"), {"pass": "pass", "fail": "fail", "skip": "skip"}.get(x["st"], "error")
            if st in ("fail", "error"):
                bad.add(p)
            if (p, n) in par and (st in ("pass", "skip") or any(q == p and k.startswith(n + "/") for q, k in low)):
                continue                                       # 묶음은 하위 시험이 말해 준다 — 스스로 실패했을 때만 남긴다
            d = self._dir(ms, p)
            f, ln = self._func(root, d, n.split("/")[0], memo)
            if st in ("fail", "error"):
                f, ln = self._where(root, _full(root, d), msg) or (f, ln)
            out.append({"suite": d or (ms[-1][0] if ms else p), "name": n, "file": f, "line": ln, "status": st, "time": x["sec"],
                        "msg": ("끝나기 전에 멈췄습니다\n" if st == "error" else "") + msg, "node": (d or ".") + "::" + n})
        for p, x in self.pk.items():
            if x["st"] != "fail" or p in bad:
                continue
            msg = self.build.get(x["bad"]) or next((v for k, v in self.build.items() if k and k.split(" ")[0] == p), "") or "".join(self.raw)[:self.CUT] + "".join(x["out"])
            d = self._dir(ms, p)
            f, ln = self._where(root, cwd, msg) or ("", 0)
            out.append({"suite": d or p, "name": "(빌드하지 못함)" if x["bad"] or "build failed" in "".join(x["out"]) else "(패키지가 실패로 끝남)", "file": f, "line": ln, "status": "error", "time": 0, "msg": msg.strip("\n"), "node": d or "."})
        if out:
            return {"cases": out[:5000]}
        return {"cases": [], "note": "돌린 시험이 없습니다" if self.pk and all(x["st"] in ("pass", "skip") for x in self.pk.values()) else "결과가 없습니다 — 오른쪽 출력을 보세요"}

    @staticmethod
    def _dir(ms, p):
        for m, d in ms:
            if p == m or p.startswith(m + "/"):
                return (d + p[len(m):]).strip("/")
        return ""

    @staticmethod
    def _func(root, d, name, memo):
        if d not in memo:
            memo[d] = {}
            for f in _gos(_full(root, d)):
                if f.endswith("_test.go"):
                    s = _read(os.path.join(_full(root, d), f))
                    for m in FUNC.finditer(s):
                        memo[d].setdefault(m.group(1), ((d + "/" if d else "") + f, s.count("\n", 0, m.start()) + 1))
        return memo[d].get(name, ("", 0))

    @staticmethod
    def _where(root, base, msg):
        """실패 글 속의 첫 「파일.go:줄」 — 작업 폴더 안의 것만, 시험 파일을 먼저."""
        hit = []
        for m in re.finditer(r"^\s*(?:vet: )?([^\n:]*(?::[\\/][^\n:]*)?\.go):(\d+)", msg, re.M):
            q = os.path.join(base, m.group(1).strip())
            rel = _rel(root, q) if os.path.isfile(q) else None
            if rel:
                hit.append((rel, int(m.group(2))))
        return next((h for h in hit if h[0].endswith("_test.go")), hit[0] if hit else None)


# ---------------------------------------------------------------- 시험 ↔ 소스
def test_of(root, path):
    """→ {me, test, list, use, make} — jstool.test_of 와 같은 모양. Go 는 늘 같은 폴더에 둔다."""
    d, n = _dir(path), path.rsplit("/", 1)[-1]
    at = (d + "/" if d else "")
    fs, it = _gos(_full(root, d)), n.endswith("_test.go")
    if it:
        b = n[:-8]
        src = [b + ".go"] if b + ".go" in fs else [x + ".go" for x in (re.sub(r"_(internal|external|unit|integration|bench|fuzz|example)$", "", b),) if x != b and x + ".go" in fs]
        return {"me": n, "test": True, "list": [at + x for x in src], "use": [], "make": ""}
    t = n[:-3] + "_test.go"
    if t in fs:
        return {"me": n, "test": False, "list": [at + t], "use": [], "make": ""}
    names = [x for _, x in _decls(_read(_full(root, path)))] + re.findall(r"^type\s+(\w+)", _read(_full(root, path)), re.M)
    rx = re.compile(r"\b(%s)\b" % "|".join(map(re.escape, names))) if names else None
    use = [at + f for f in fs if f.endswith("_test.go") and rx and rx.search(_read(os.path.join(_full(root, d), f)))]
    return {"me": n, "test": False, "list": [], "use": use[:50], "make": at + t}


def _decls(s):
    """맨 바깥 함수 — [(받는 타입 | "", 이름)]."""
    s = re.sub(r"/\*.*?\*/|`[^`]*`", lambda m: "\n" * m.group(0).count("\n"), s, flags=re.S)
    return [(re.sub(r"\[.*", "", r).strip("* "), n) for r, n in re.findall(r"^func\s+(?:\(\s*(?:\w+\s+)?([^)]+)\)\s*)?(\w+)\s*[\[(]", s, re.M)]


def test_new(root, path):
    """→ {path, text} — 내보내는 함수·메서드마다 빈 시험 하나(없으면 안 내보내는 것)."""
    d, to = _dir(path), path[:-3] + "_test.go"
    if os.path.exists(_full(root, to)):
        raise ValueError("이미 있는 파일입니다 — " + to)
    s = _read(_full(root, path))
    m = re.search(r"^package\s+(\w+)", s, re.M)
    if not m:
        raise ValueError("package 줄을 찾지 못했습니다")
    pk = m.group(1)
    ts = [re.search(r"^package\s+(\w+)", _read(os.path.join(_full(root, d), f)), re.M) for f in _gos(_full(root, d)) if f.endswith("_test.go")]
    ext = [t.group(1) == pk + "_test" for t in ts if t]
    ds = [(r, n) for r, n in _decls(s) if n not in ("main", "init", "_")]
    pub = [(r, n) for r, n in ds if n[0].isupper() and (not r or r[0].isupper())]
    names = []
    for r, n in pub or ds:
        x = (r + "_" if r else "") + n
        names.append("Test" + ("" if x[0].isupper() else "_") + x)
    have = {x for f in _gos(_full(root, d)) if f.endswith("_test.go") for x in FUNC.findall(_read(os.path.join(_full(root, d), f)))}
    names = [n for n in dict.fromkeys(names) if n not in have]
    if not names:                                              # 남은 것이 없으면 파일 이름으로 하나
        b = "Test_" + (re.sub(r"\W", "", path.rsplit("/", 1)[-1][:-3]) or "it")
        names = [b if b not in have else b + "2"]
    con = re.search(r"\A(?:\s*//[^\n]*\n|\s*\n)*?(//go:build [^\n]+)\n", s)
    return {"path": to, "text": (con.group(1) + "\n\n" if con else "") + "package " + pk + ("_test" if ext and sum(ext) * 2 > len(ext) and pk != "main" else "")
            + "\n\nimport \"testing\"\n" + "".join("\nfunc %s(t *testing.T) {\n\tt.Skip(\"TODO\")\n}\n" % n for n in names)}


# ---------------------------------------------------------------- 원본
_ENV = {}


def src(root, full):
    """표준 라이브러리(GOROOT)·받아 둔 모듈(GOMODCACHE) 안의 .go 파일만 읽는다."""
    k = os.path.normcase(root)
    if k not in _ENV or time.time() - _ENV[k][0] > 600:
        v = _js(_run([_go(), "env", "-json", "GOROOT", "GOMODCACHE"], root, None, 30).stdout.decode("utf-8", "replace")) or {}
        _ENV[k] = (time.time(), [x for x in (v.get("GOROOT"), v.get("GOMODCACHE")) if x])
    q = os.path.normcase(os.path.realpath(full))
    ok = any(q.startswith(os.path.normcase(os.path.realpath(b)).rstrip("\\/") + os.sep) for b in _ENV[k][1])
    if not ok or not q.endswith(".go") or not os.path.isfile(full) or os.path.getsize(full) > 4000000:
        raise ValueError("Go 표준 라이브러리나 받아 둔 모듈의 파일이 아니라 열지 않습니다")
    return {"text": _read(full, 4000000).replace("\r\n", "\n"), "name": os.path.basename(full)}
