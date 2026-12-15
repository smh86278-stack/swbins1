"""작업대 커버리지 (12-15 4차 ⑤) — 이미 만들어진 보고서를 읽어 편집기 줄에 칠한다. clover(phpunit·jest) · cobertura(coverage.py) · lcov.

테스트를 돌려 보고서를 만드는 건 터미널에서(명령만 추천). 도커·CI 에서 만든 보고서처럼 경로 앞부분이 달라도 뒤쪽이 맞는 파일을 찾아 맞춘다.
"""
import os
import re
import subprocess
import xml.etree.ElementTree as ET

NOWIN = 0x08000000 if os.name == "nt" else 0
NAMES = re.compile(r"^(clover.*\.xml|coverage.*\.xml|cobertura.*\.xml|lcov.*\.info|.*\.lcov)$", re.I)
SKIP = {".git", "node_modules", "vendor", "__pycache__", ".venv", "venv", ".idea"}
MAX = 60 * 1024 * 1024


def reports(root):
    """보고서 후보 → [(상대 경로, 시각)] 새것부터. 폴더 네 단계까지."""
    out = []
    for d, dirs, fs in os.walk(root):
        rel = os.path.relpath(d, root).replace("\\", "/")
        depth = 0 if rel == "." else rel.count("/") + 1
        dirs[:] = [x for x in dirs if x not in SKIP] if depth < 4 else []
        for n in fs:
            if NAMES.match(n):
                p = os.path.join(d, n)
                try:
                    out.append((n if rel == "." else rel + "/" + n, os.path.getmtime(p)))
                except OSError:
                    pass
    return sorted(out, key=lambda x: -x[1])[:30]


def parse(text):
    """보고서 글 → {경로: {줄: 횟수}} + 소스 폴더들."""
    t = text.lstrip("\ufeff \r\n")
    if not t.startswith("<"):
        return _lcov(t), []
    if re.search(r"<!ENTITY", t[:5000], re.I):
        raise ValueError("ENTITY 가 든 XML 은 읽지 않습니다")
    x = ET.fromstring(t)
    out = {}

    def add(path, line, n):
        if path and line > 0:
            d = out.setdefault(path.replace("\\", "/"), {})
            d[line] = max(n, d.get(line, 0))
    if x.find(".//package/classes") is not None or x.find(".//class[@filename]") is not None:      # cobertura
        for c in x.iter("class"):
            for ln in c.iter("line"):
                add(c.get("filename"), int(ln.get("number") or 0), int(ln.get("hits") or 0))
        return out, [s.text.strip() for s in x.iter("source") if s.text and s.text.strip()]
    for f in x.iter("file"):                                                                       # clover
        for ln in f.iter("line"):
            if ln.get("type") in (None, "stmt", "cond"):
                add(f.get("path") or f.get("name"), int(ln.get("num") or 0), int(ln.get("count") or 0))
    return out, []


def _lcov(t):
    out, cur = {}, None
    for ln in t.splitlines():
        if ln.startswith("SF:"):
            cur = out.setdefault(ln[3:].strip().replace("\\", "/"), {})
        elif ln.startswith("DA:") and cur is not None:
            m = re.match(r"DA:(\d+),(-?\d+)", ln)
            if m:
                cur[int(m.group(1))] = max(int(m.group(2)), cur.get(int(m.group(1)), 0))
        elif ln.startswith("end_of_record"):
            cur = None
    return out


def place(root, path, sources=()):
    """보고서의 경로 → 작업 폴더 안 상대 경로('' = 없음). 앞부분이 달라도(도커 /var/www/…) 뒤쪽이 맞는 파일로."""
    rr = os.path.realpath(root)
    for c in [path] + [s.replace("\\", "/").rstrip("/") + "/" + path for s in sources]:
        full = os.path.realpath(c if os.path.isabs(c) else os.path.join(rr, c))
        if os.path.normcase(full).startswith(os.path.normcase(rr) + os.sep) and os.path.isfile(full):
            return os.path.relpath(full, rr).replace("\\", "/")
    parts = [x for x in path.split("/") if x not in ("", ".", "..")]
    for i in range(1, len(parts)):
        if len(parts) - i >= 2 and os.path.isfile(os.path.join(rr, *parts[i:])):
            return "/".join(parts[i:])
    return ""


def changed(root):
    """아직 커밋 안 한 것 중 더하거나 바꾼 줄 {상대 경로: 줄 모음}. 새 파일(추적 안 함)은 None(모든 줄)."""
    def git(*a):
        try:
            r = subprocess.run(["git", "-C", root, "-c", "core.quotepath=false"] + list(a), capture_output=True, timeout=30, creationflags=NOWIN)
        except (OSError, subprocess.TimeoutExpired):
            return ""
        return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else ""
    out, cur = {}, None
    for ln in git("diff", "-U0", "--relative", "--no-ext-diff", "--no-color", "HEAD").splitlines():
        if ln.startswith("+++ "):
            cur = ln[6:].strip().strip('"') if ln.startswith("+++ b/") else None
        m = re.match(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@", ln)
        if m and cur:
            a, n = int(m.group(1)), int(m.group(2) if m.group(2) is not None else 1)
            out.setdefault(cur, set()).update(range(a, a + n))
    for p in git("ls-files", "-o", "--exclude-standard").splitlines():
        out[p.strip('"')] = None
    return out


def load(root, name=""):
    reps = reports(root)
    if not reps:
        return {"reports": [], "name": "", "files": [], "hints": hints(root)}
    name = name if name in [r[0] for r in reps] else reps[0][0]
    p = os.path.join(root, *name.split("/"))
    if os.path.getsize(p) > MAX:
        raise ValueError("보고서가 너무 큽니다(60MB 까지)")
    with open(p, encoding="utf-8", errors="replace") as f:
        try:
            data, src = parse(f.read())
        except ET.ParseError as e:
            raise ValueError("보고서를 읽지 못했습니다: %s" % e)
    at, chg, files, lost = os.path.getmtime(p), changed(root), [], 0
    for path, lines in data.items():
        rel = place(root, path, src)
        if not rel:
            lost += 1
            continue
        hit = sorted(n for n, c in lines.items() if c > 0)
        miss = sorted(n for n, c in lines.items() if c <= 0)
        c = chg.get(rel, set())
        new = miss if c is None else [n for n in miss if n in c]
        files.append({"path": rel, "hit": hit, "miss": miss, "new": new, "stale": os.path.getmtime(os.path.join(root, *rel.split("/"))) > at + 1})
    files.sort(key=lambda f: (-len(f["new"]), len(f["hit"]) / max(1, len(f["hit"]) + len(f["miss"])), f["path"]))
    return {"reports": [r[0] for r in reps], "name": name, "at": at, "files": files, "lost": lost, "hints": hints(root)}


def hints(root):
    """보고서를 만드는 명령 추천 [(이름, 명령)]."""
    has = lambda *n: any(os.path.exists(os.path.join(root, *x.split("/"))) for x in n)  # noqa: E731
    out = []
    if has("vendor/bin/phpunit"):
        out.append(("phpunit", "php -d xdebug.mode=coverage vendor/bin/phpunit --coverage-clover coverage/clover.xml"))
    if has("package.json"):
        try:
            with open(os.path.join(root, "package.json"), encoding="utf-8") as f:
                s = f.read()
        except OSError:
            s = ""
        if '"vitest"' in s:
            out.append(("vitest", "npx vitest run --coverage --coverage.reporter=lcov"))
        elif '"jest"' in s:
            out.append(("jest", "npx jest --coverage --coverageReporters=lcov"))
    if has("pytest.ini", "pyproject.toml", "conftest.py", "tests/conftest.py"):
        out.append(("pytest", "python -m pytest --cov --cov-report=xml:coverage/coverage.xml"))
    return [{"name": a, "cmd": b} for a, b in out]
