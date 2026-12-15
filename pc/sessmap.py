"""작업대 세션 지도 (12-15 4차 ⑩) — 어느 claude 세션이 어느 파일을 고쳤나 · 같은 파일을 둘이 고치는지 · 작업 공간(worktree)끼리 합치면 부딪치는지.

고친 파일은 Claude Code 세션 기록(~/.claude/projects)의 Edit·Write 도구에서만 읽는다(Bash 로 바꾼 것은 안 보인다).
부딪침은 git merge-tree 로 미리 합쳐 본다 — 작업 파일·브랜치는 건드리지 않는다. 커밋 안 한 것은 git stash create 로 만든 임시 커밋(목록에 안 남음)으로.
"""
import glob
import json
import os
import subprocess
import threading
import time

from sessfind import _text, _ts, SKIP_USER

NOWIN = 0x08000000 if os.name == "nt" else 0
EDITS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
MAX_WT = 10


def git(root, *a):
    try:
        r = subprocess.run(["git", "-C", root, "-c", "core.quotepath=false"] + list(a), capture_output=True, timeout=60, creationflags=NOWIN)
    except (OSError, subprocess.TimeoutExpired):
        return -1, ""
    return r.returncode, r.stdout.decode("utf-8", "replace")


def _n(p):
    return os.path.normcase(os.path.realpath(p))


def worktrees(root):
    """그 저장소의 작업 공간 [(경로, 브랜치)] — git 이 아니면 [(root, '')]. root 가 저장소 안쪽 폴더면 저장소 맨 위로 본다."""
    c, o = git(root, "worktree", "list", "--porcelain")
    out, cur = [], None
    for ln in o.splitlines() if c == 0 else []:
        if ln.startswith("worktree "):
            cur = [os.path.abspath(ln[9:]), ""]
            out.append(cur)
        elif cur and ln.startswith("branch "):
            cur[1] = ln[7:].replace("refs/heads/", "")
        elif cur and ln == "detached":
            cur[1] = "(브랜치 없음)"
    return [(p, b) for p, b in out if os.path.isdir(p)] or [(os.path.abspath(root), "")]


class SessionMap:
    def __init__(self, base=None):
        self.base = base or os.path.join(os.path.expanduser("~"), ".claude", "projects")
        self.cache = {}                                           # 파일 → {pos, title, cwd, edits:{경로: [횟수, 마지막]}, last}
        self.lock = threading.Lock()

    def _read(self, p):
        c = self.cache.setdefault(p, {"pos": 0, "title": "", "cwd": "", "edits": {}, "last": 0})
        size = os.path.getsize(p)
        if size < c["pos"]:
            c.update(pos=0, title="", cwd="", edits={}, last=0)
        if size == c["pos"]:
            return c
        with open(p, "rb") as f:
            f.seek(c["pos"])
            raw = f.read()
        end = raw.rfind(b"\n") + 1                                # 쓰는 중인 마지막 줄은 다음에
        c["pos"] += end
        for ln in raw[:end].split(b"\n"):
            user = b'"user"' in ln and not c["title"]
            if not user and not (b'"tool_use"' in ln and b'file_path' in ln or b'notebook_path' in ln):
                continue
            try:
                ev = json.loads(ln)
            except ValueError:
                continue
            if not isinstance(ev, dict) or ev.get("type") not in ("user", "assistant"):
                continue
            c["cwd"] = c["cwd"] or str(ev.get("cwd") or "")
            ct = (ev.get("message") or {}).get("content")
            if ev["type"] == "user":
                s = _text(ct).strip()
                if s and not s.startswith(SKIP_USER):
                    c["title"] = " ".join(s.split())[:120]
                continue
            t = _ts(ev.get("timestamp")) or int(os.path.getmtime(p))
            for b in ct if isinstance(ct, list) else []:
                if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") in EDITS:
                    inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                    fp = str(inp.get("file_path") or inp.get("notebook_path") or "")
                    if fp and os.path.isabs(fp):
                        e = c["edits"].setdefault(os.path.normpath(fp), [0, 0])
                        e[0], e[1] = e[0] + 1, max(e[1], t)
                        c["last"] = max(c["last"], t)
        return c

    def view(self, root, hours=24):
        """→ {trees:[{path,branch}], sessions:[{id,title,tree,last,files:[{path,n,t}]}], shared:[{path,who:[세션 번호]}]}"""
        cut, trees = time.time() - hours * 3600, worktrees(root)
        norm = sorted(((_n(p), i) for i, (p, _) in enumerate(trees)), key=lambda x: -len(x[0]))
        sess = []
        with self.lock:
            for p in glob.glob(os.path.join(self.base, "*", "*.jsonl")):
                if os.path.basename(p).startswith("agent-"):
                    continue
                try:
                    if os.path.getmtime(p) < cut:
                        continue
                    c = self._read(p)
                except OSError:
                    continue
                files = []
                for fp, (n, t) in c["edits"].items():
                    if t < cut:
                        continue
                    k = os.path.normcase(fp)
                    hit = next((i for b, i in norm if k.startswith(b + os.sep)), None)
                    if hit is not None:
                        files.append({"tree": hit, "path": os.path.relpath(fp, trees[hit][0]).replace("\\", "/"), "n": n, "t": t})
                if files:
                    files.sort(key=lambda f: -f["t"])
                    sess.append({"id": os.path.basename(p)[:-6], "title": c["title"] or "(제목 없음)", "cwd": c["cwd"], "last": files[0]["t"],
                                 "live": time.time() - os.path.getmtime(p) < 300, "files": files})
        sess.sort(key=lambda s: -s["last"])
        who = {}
        for i, s in enumerate(sess):
            for f in s["files"]:
                who.setdefault(f["path"], []).append({"s": i, "tree": f["tree"], "n": f["n"], "t": f["t"]})
        shared = [{"path": p, "who": w, "same_tree": len({x["tree"] for x in w}) < len(w)} for p, w in who.items() if len(w) > 1]
        shared.sort(key=lambda x: (not x["same_tree"], -max(w["t"] for w in x["who"])))
        return {"trees": [{"path": p, "branch": b, "name": os.path.basename(p)} for p, b in trees], "sessions": sess, "shared": shared}


def clashes(root):
    """작업 공간 둘씩 미리 합쳐 본다 → {pairs:[{a,b,files,error}], n}. 가장 최근에 쓴 10개까지."""
    trees = worktrees(root)
    if len(trees) < 2:
        return {"pairs": [], "n": len(trees), "cut": False}
    cut = len(trees) > MAX_WT
    heads = []
    for p, b in trees[:MAX_WT]:
        c, o = git(p, "stash", "create")                          # 커밋 안 한 것까지(추적하는 파일만) — 작업 파일은 그대로
        sha = o.strip() if c == 0 and o.strip() else git(p, "rev-parse", "HEAD")[1].strip()
        _, nf = git(p, "ls-files", "-o", "--exclude-standard")
        heads.append((b or os.path.basename(p), sha, set(nf.splitlines())))
    out = []
    for i in range(len(heads)):
        for j in range(i + 1, len(heads)):
            (a, sa, na), (b, sb, nb) = heads[i], heads[j]
            if not sa or not sb:
                continue
            c, o = git(root, "merge-tree", "--write-tree", "--name-only", "--no-messages", sa, sb)
            fs = [x for x in o.splitlines()[1:] if x.strip()] if c == 1 else []
            both = sorted(na & nb)                                # 양쪽에서 새로 만든(커밋 전) 같은 이름
            if c not in (0, 1) or fs or both:
                out.append({"a": a, "b": b, "files": fs, "new": both, "error": "" if c in (0, 1) else "합쳐 보지 못했습니다(git 2.38 이상이어야 함)"})
    return {"pairs": out, "n": len(trees), "cut": cut}
