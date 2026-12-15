"""작업대 정적 분석 — PHPStan · Psalm 문제 목록 (12-15 4차 ③).

도구는 작업 폴더의 vendor/bin → PATH → 작업 폴더의 *.phar(+php) 순으로 찾는다. 없으면 설치 안내만(스스로 받지 않음).
돌리기는 뒤에서(스레드) — 화면은 status 로 묻는다. 저장한 파일 하나만 다시 돌리면 그 파일의 결과만 갈아 끼운다.
baseline: 설정이 phpstan-baseline.neon(psalm-baseline.xml)을 포함하면 도구가 알아서 옛 오류를 뺀다 →
「지금 오류를 baseline 으로」는 --generate-baseline(--set-baseline) 명령을 돌려 준다.
"""
import json
import os
import re
import shutil
import subprocess
import threading
import time

NOWIN = 0x08000000 if os.name == "nt" else 0
TIMEOUT = 900
TOOLS = ("phpstan", "psalm")
CONF = {"phpstan": ("phpstan.neon", "phpstan.neon.dist", "phpstan.dist.neon"), "psalm": ("psalm.xml", "psalm.xml.dist")}
BASE = {"phpstan": "phpstan-baseline.neon", "psalm": "psalm-baseline.xml"}
MAXP = 2000                                                     # 화면으로 보낼 문제 수


def config_of(root, tool):
    return next((n for n in CONF[tool] if os.path.isfile(os.path.join(root, n))), "")


def base_used(root, tool):
    """설정 파일이 baseline 을 쓰는지(phpstan: includes, psalm: errorBaseline=)."""
    conf = config_of(root, tool)
    if not conf:
        return False
    try:
        with open(os.path.join(root, conf), encoding="utf-8", errors="replace") as f:
            return BASE[tool] in f.read()
    except OSError:
        return False


def find(root, tool):
    """→ (명령 앞부분 리스트, 화면에 쓸 글) 또는 (None, 이유)."""
    php = shutil.which("php")
    vb = os.path.join(root, "vendor", "bin", tool)
    if os.path.isfile(vb) and php:
        return [php, vb], "vendor/bin/" + tool
    if os.name == "nt" and os.path.isfile(vb + ".bat"):
        return [vb + ".bat"], "vendor/bin/" + tool
    c = shutil.which(tool)
    if c:
        return [c], tool
    phar = os.path.join(root, tool + ".phar")
    if os.path.isfile(phar) and php:
        return [php, phar], "php %s.phar" % tool
    return None, "%s 를 찾지 못했습니다 — 작업 폴더에서 composer require --dev %s 로 넣으세요" % (
        tool, "phpstan/phpstan" if tool == "phpstan" else "vimeo/psalm")


def pick_tool(root, want=""):
    """설정 파일이 있는 쪽 → 설치된 쪽 → phpstan."""
    if want in TOOLS:
        return want
    for t in TOOLS:
        if config_of(root, t):
            return t
    for t in TOOLS:
        if find(root, t)[0]:
            return t
    return "phpstan"


def _json_out(text, open_ch="{"):
    i = str(text or "").find(open_ch)
    if i < 0:
        return None
    try:
        return json.JSONDecoder().raw_decode(text[i:])[0]
    except ValueError:
        return None


def rel(root, path):
    """도구가 준 경로 → 작업 폴더 기준 / 경로(밖이면 그대로)."""
    p = re.sub(r"\s+\(in context of .*\)$", "", str(path or ""))
    try:
        r = os.path.relpath(os.path.realpath(p if os.path.isabs(p) else os.path.join(root, p)), os.path.realpath(root))
    except ValueError:                                          # 다른 드라이브
        return p.replace("\\", "/")
    return p.replace("\\", "/") if r.startswith("..") else r.replace("\\", "/")


def parse_phpstan(text, root):
    """analyse --error-format=json → {problems:[{file,line,col,msg,id,tip,sev}], general:[]} 또는 None."""
    d = _json_out(text)
    if not isinstance(d, dict) or "files" not in d:
        return None
    out = []
    files = d.get("files") or {}
    for path, v in (files.items() if isinstance(files, dict) else []):
        for m in (v or {}).get("messages") or []:
            if isinstance(m, dict):
                out.append({"file": rel(root, path), "line": int(m.get("line") or 1), "col": 0, "msg": str(m.get("message") or ""),
                            "id": m.get("identifier") or "", "tip": str(m.get("tip") or ""), "sev": "error"})
    gen = [str(x) for x in d.get("errors") or [] if x]
    return {"problems": out, "general": gen}


def parse_psalm(text, root):
    """--output-format=json → 같은 모양. psalm 은 배열을 낸다."""
    d = _json_out(text, "[")
    if not isinstance(d, list):
        return None
    out = []
    for m in d:
        if not isinstance(m, dict):
            continue
        out.append({"file": rel(root, m.get("file_path") or m.get("file_name") or ""), "line": int(m.get("line_from") or 1),
                    "col": int(m.get("column_from") or 0), "msg": str(m.get("message") or ""), "id": m.get("type") or "",
                    "tip": str(m.get("link") or ""), "sev": "warning" if m.get("severity") == "info" else "error"})
    return {"problems": out, "general": []}


def command(root, tool, base, paths=(), level=None, baseline=False):
    conf = config_of(root, tool)
    if tool == "phpstan":
        cmd = base + ["analyse", "--error-format=json", "--no-progress", "--no-interaction", "--memory-limit=1G"]
        if not conf:
            cmd.append("--level=%d" % max(0, min(int(level if level is not None else 0), 10)))
        if baseline:
            cmd = base + ["analyse", "--no-progress", "--no-interaction", "--memory-limit=1G", "--generate-baseline=" + BASE[tool]]
            if not conf:
                cmd.append("--level=%d" % max(0, min(int(level if level is not None else 0), 10)))
    else:
        cmd = base + (["--set-baseline=" + BASE[tool], "--no-progress"] if baseline else ["--output-format=json", "--no-progress", "--no-cache"])
    if not paths and not conf and tool == "phpstan":            # 설정이 없으면 phpstan 은 경로가 꼭 있어야
        paths = [p for p in ("src", "app", "lib") if os.path.isdir(os.path.join(root, p))] or ["."]
    return cmd + ["--"] + list(paths) if paths else cmd


def safe_paths(root, paths):
    out = []
    rr = os.path.realpath(root)
    for p in paths or []:
        p = str(p or "").replace("\\", "/").lstrip("/")
        full = os.path.realpath(os.path.join(root, p))
        if not p or (full != rr and not full.startswith(rr + os.sep)) or not os.path.exists(full):
            raise ValueError("작업 폴더 안의 있는 파일만 됩니다: %s" % p)
        out.append(p)
    return out[:50]


def _run(cmd, root):
    try:
        r = subprocess.run(cmd, cwd=root, capture_output=True, timeout=TIMEOUT, creationflags=NOWIN)
    except subprocess.TimeoutExpired:
        return None, "%d초를 넘겨 끊었습니다" % TIMEOUT, -1
    except OSError as e:
        return None, str(e), -1
    dec = lambda b: b.decode("utf-8", "replace")  # noqa: E731
    return dec(r.stdout), dec(r.stderr).strip()[-1500:], r.returncode


class Stan:
    """작업 폴더마다 마지막 결과 하나 + 돌고 있는 것 하나."""

    def __init__(self):
        self.lock = threading.Lock()
        self.st = {}                                            # root → {tool, how, running, started, ms, result, err, seq, conf, baseline, scope}

    def view(self, root):
        with self.lock:
            s = dict(self.st.get(root) or {})
        tool = s.get("tool") or pick_tool(root)
        res = s.get("result") or {"problems": [], "general": []}
        return {"tool": tool, "how": s.get("how", ""), "running": bool(s.get("running")), "started": s.get("started", 0), "ms": s.get("ms", 0),
                "err": s.get("err", ""), "seq": s.get("seq", 0), "scope": s.get("scope", ""), "done": s.get("done", 0), "msg": s.get("msg", ""),
                "conf": config_of(root, tool), "baseline": os.path.isfile(os.path.join(root, BASE[tool])), "base_used": base_used(root, tool),
                "found": {t: find(root, t)[1] if find(root, t)[0] else "" for t in TOOLS},
                "problems": res["problems"][:MAXP], "total": len(res["problems"]), "general": res["general"][:50]}

    def start(self, root, tool="", paths=(), level=None, baseline=False):
        tool = pick_tool(root, tool)
        base, how = find(root, tool)
        if not base:
            raise ValueError(how)
        paths = safe_paths(root, paths)
        with self.lock:
            s = self.st.setdefault(root, {"seq": 0})
            if s.get("running"):
                raise ValueError("이미 돌고 있습니다 — 끝나면 다시")
            if s.get("tool") and s["tool"] != tool:
                s["result"] = None                              # 도구를 바꾸면 결과를 비움
            s.update(tool=tool, how=how, running=True, started=time.time(), err="", msg="")
        cmd = command(root, tool, base, paths, level, baseline)
        threading.Thread(target=self._go, args=(root, tool, cmd, paths, baseline), daemon=True).start()
        return self.view(root)

    def _go(self, root, tool, cmd, paths, baseline):
        t0 = time.time()
        so, se, code = _run(cmd, root)
        r, err, msg = None, "", ""
        if baseline:
            if code in (0, 1) and os.path.isfile(os.path.join(root, BASE[tool])):
                msg = "%s 를 만들었습니다" % BASE[tool]
                conf = config_of(root, tool)
                if tool == "phpstan" and conf:
                    with open(os.path.join(root, conf), encoding="utf-8", errors="replace") as f:
                        if BASE[tool] not in f.read():
                            msg += " — %s 의 includes: 에 - %s 를 넣어야 옛 오류가 빠집니다" % (conf, BASE[tool])
                elif tool == "phpstan":
                    msg += " — phpstan.neon 을 만들어 includes: 에 넣어야 옛 오류가 빠집니다"
            else:
                err = "baseline 을 만들지 못했습니다: %s" % (se or so or "출력 없음")[-800:]
        elif so is not None:
            r = (parse_phpstan if tool == "phpstan" else parse_psalm)(so, root)
            if r is None:
                err = "%s 결과를 읽지 못했습니다: %s" % (tool, (se or so or "출력 없음")[-800:])
        else:
            err = se
        with self.lock:
            s = self.st.setdefault(root, {"seq": 0})
            s.update(running=False, ms=int((time.time() - t0) * 1000), err=err, msg=msg, done=time.time(), seq=s.get("seq", 0) + 1)
            if r is not None:
                if paths and s.get("result") and s.get("scope") == "all":   # 파일 몇 개만 다시 → 그 파일들 결과만 갈아 끼움
                    keep = [p for p in s["result"]["problems"] if not any(p["file"] == x or p["file"].startswith(x.rstrip("/") + "/") for x in paths)]
                    s["result"] = {"problems": keep + r["problems"], "general": r["general"] or s["result"]["general"]}
                else:
                    s["result"] = r
                    s["scope"] = "paths" if paths else "all"
                s["result"]["problems"].sort(key=lambda p: (p["file"], p["line"]))
