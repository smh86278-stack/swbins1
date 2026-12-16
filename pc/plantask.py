"""작업대 병렬 할 일 (12-15 4차 ⑮) — 계획의 할 일 목록을 하나씩 떨어진 작업 공간(git worktree)의 claude 에게 동시에 시키고, 결과를 하나로 모은다.

- 순서: 할 일 안의 「먼저: 1, 2」 는 그 일들이 끝난 뒤, 그 결과를 합친 자리에서 시작한다.
- 끝난 것끼리 부딪치는지 미리 본다(git merge-tree). 「모으기」 는 새 브랜치 dnc/plan-<id> 하나에 차례로 합친다 — 지금 폴더·브랜치는 건드리지 않는다.
- claude 는 파일 고치기만(명령·웹·MCP 없음, 작업 공간 밖 쓰기 거절 — chat.py ide_ai_run edit). 한 번에 1~4개.
"""
import json
import os
import re
import threading
import time

import gatecheck
import specdoc
from agenttask import HOLD_PCT, git

PREFIX = "dnc/plan-"
LIMIT = 1800
LIVE = ("wait", "run")


def deps_of(detail, n):
    m = re.search(r"(?:먼저|선행|depends(?: on)?)\s*[:：]\s*([^\n]*)", detail, re.I)
    return sorted({int(x) for x in re.findall(r"\d+", m.group(1))} - {n}) if m else []


def files_in(text):
    return sorted({x.strip("./") for x in re.findall(r"[\w.\-/]+\.(?:php|inc|js|jsx|ts|tsx|vue|py|css|scss|html|sql|json|ya?ml|xml|ini|txt|md|sh|twig|blade)\b", text)})


def split(text):
    """글 → 할 일 [{n, title, detail, deps, files, done}] + 주의할 것."""
    ts = [dict(t, deps=deps_of(t["detail"], t["n"]), files=files_in(t["title"] + "\n" + t["detail"])) for t in specdoc.parse_tasks(text)]
    ns, warn = {t["n"] for t in ts}, []
    done = {t["n"] for t in ts if t["done"]}
    for t in ts:
        t["deps"] = [d for d in t["deps"] if d in ns]
    if loop(ts):
        warn.append("「먼저」 가 서로 물려 있습니다: " + ", ".join(map(str, loop(ts))))
    reach = {}
    for t in ts:                                                  # 먼저 할 일을 끝까지 따라가 — 차례가 정해진 둘은 같은 파일이어도 괜찮다
        seen, q = set(), list(t["deps"])
        while q:
            d = q.pop()
            if d not in seen:
                seen.add(d)
                q += next(x["deps"] for x in ts if x["n"] == d)
        reach[t["n"]] = seen
    for i, a in enumerate(ts):
        for b in ts[i + 1:]:
            both = set(a["files"]) & set(b["files"])
            if both and not {a["n"], b["n"]} & done and a["n"] not in reach[b["n"]] and b["n"] not in reach[a["n"]]:
                warn.append("%d번과 %d번이 같은 파일을 고칩니다(%s) — 부딪치면 「먼저: %d」 를 적어 차례로" % (a["n"], b["n"], ", ".join(sorted(both)[:3]), a["n"]))
    return ts, warn[:20]


def loop(ts):
    left = {t["n"]: set(t["deps"]) for t in ts}
    while True:
        free = [n for n, d in left.items() if not d & set(left)]
        if not free:
            return sorted(left)
        for n in free:
            left.pop(n)


class Plans:
    def __init__(self, base, ai, log, limits):
        self.base, self.ai, self.log, self.limits = base, ai, log, limits
        self.lock = threading.RLock()
        self.live = {}                                            # (계획 id, 번호) → AiRun
        self.ps = self._load()
        for p in self.ps:
            for t in p["items"]:
                if t["state"] == "run":                           # 메신저가 다시 뜨면 하던 것은 끊긴 것
                    t.update(state="err", text="메신저가 다시 떠서 끊겼습니다 — 「다시」 를 눌러 주세요")

    def _p(self):
        return os.path.join(self.base, "plans.json")

    def _load(self):
        try:
            with open(self._p(), encoding="utf-8") as f:
                v = json.load(f)
            return v if isinstance(v, list) else []
        except (OSError, ValueError):
            return []

    def _save(self):
        os.makedirs(self.base, exist_ok=True)
        with open(self._p() + ".tmp", "w", encoding="utf-8") as f:
            json.dump(self.ps[-30:], f, ensure_ascii=False)
        os.replace(self._p() + ".tmp", self._p())

    def _get(self, pid):
        p = next((x for x in self.ps if x["id"] == pid), None)
        if not p:
            raise ValueError("그 계획이 없습니다")
        return p

    @staticmethod
    def _item(p, n):
        t = next((x for x in p["items"] if x["n"] == n), None)
        if not t:
            raise ValueError("그 할 일이 없습니다")
        return t

    def held(self):
        w = next((w for w in self.limits() if w["id"] == "five_hour"), None)
        return w["pct"] if w and w["pct"] >= HOLD_PCT else 0

    def view(self, root=None):
        with self.lock:
            out = []
            for p in self.ps[::-1]:
                if root and p["root"] != root:
                    continue
                q = dict(p, items=[dict(t) for t in p["items"]])
                for t in q["items"]:
                    ar = self.live.get((p["id"], t["n"]))
                    if ar is not None:
                        t["tools"], t["sec"] = list(ar.tools)[-1:], int(time.time() - ar.t0)
                out.append(q)
            return {"list": out, "hold": self.held()}

    # ------------------------------------------------------ 시작
    def start(self, root, title, text, picks=None, par=2, model="", extra="", check=None):
        ts, _w = split(text)
        ts = [t for t in ts if (t["n"] in picks if picks else not t["done"])]
        if not ts:
            raise ValueError("시킬 할 일이 없습니다 — 「- [ ] 할 일」 이나 「1. 할 일」 목록이 있어야 합니다")
        if len(ts) > 20:
            raise ValueError("한 번에 20개까지입니다")
        ns = {t["n"] for t in ts}
        for t in ts:
            t["deps"] = [d for d in t["deps"] if d in ns]
        if loop(ts):
            raise ValueError("「먼저」 가 서로 물려 있어 시작할 수 없습니다: %s" % ", ".join(map(str, loop(ts))))
        c, head = git(root, "rev-parse", "HEAD")
        c2, top = git(root, "rev-parse", "--show-toplevel")
        if c or c2:
            raise ValueError("git 폴더가 아니거나 커밋이 없습니다")
        dirty = len(git(root, "status", "--porcelain")[1].splitlines())
        pid = time.strftime("%m%d-%H%M%S")
        with self.lock:
            while any(p["id"] == pid for p in self.ps):
                pid += "a"
            p = {"id": pid, "root": root, "top": top.strip(), "base": head.strip(), "title": str(title or "").strip()[:80] or ts[0]["title"][:80], "t": int(time.time()), "par": max(1, min(4, int(par or 2))),
                 "model": "haiku" if model == "haiku" else "", "extra": str(extra or "")[:4000], "check": {"cmd": str(check.get("cmd") or "").strip()[:500], "model": check.get("model") if check.get("model") in ("haiku", "sonnet", "opus") else ""} if isinstance(check, dict) else None, "dirty": dirty, "sum": None,
                 "items": [{"n": t["n"], "title": t["title"], "detail": t["detail"], "deps": t["deps"], "state": "wait", "branch": "", "text": "", "stat": "", "note": ""} for t in ts]}
            self.ps.append(p)
            self._save()
        self.tick()
        return pid

    def tick(self):
        with self.lock:
            if self.held():
                return
            for p in self.ps:
                by = {t["n"]: t for t in p["items"]}
                n = sum(t["state"] == "run" for t in p["items"])
                for t in p["items"]:
                    if t["state"] != "wait":
                        continue
                    st = [by[d]["state"] for d in t["deps"]]
                    if any(s in ("err", "stop", "skip", "bad") for s in st):
                        t.update(state="skip", text="먼저 할 일이 안 끝나 건너뜀 — 그 일을 다시 한 뒤 「다시」")
                        continue
                    if n < p["par"] and all(s in ("ok", "none") for s in st):
                        t.update(state="run", t0=int(time.time()), text="", stat="", branch="%s%s-%d" % (PREFIX, p["id"], t["n"]))
                        n += 1
                        threading.Thread(target=self._go, args=(p, t), daemon=True, name="plan-task").start()
            self._save()

    def _wt(self, p, name):
        return os.path.join(self.base, "wt", "%s-%s" % (p["id"], name))

    def _make_wt(self, p, name, branch):
        wt = self._wt(p, name)
        os.makedirs(os.path.dirname(wt), exist_ok=True)
        self._drop_wt(p, wt)
        git(p["top"], "branch", "-D", "--", branch)               # 다시 할 때 — dnc/plan- 으로 우리가 만든 것만
        c, o = git(p["top"], "worktree", "add", "-q", "-b", branch, wt, p["base"])
        if c:
            raise ValueError("작업 공간을 만들지 못했습니다: %s" % o[-400:])
        return wt

    @staticmethod
    def _drop_wt(p, wt):
        if os.path.isdir(wt):
            for d in {wt, Plans._cwd(p, wt)}:
                if os.path.isdir(d):
                    gatecheck.unlink_deps(d)                          # 시험하다 꺼졌으면 연결이 남아 있을 수 있다
            git(p["top"], "worktree", "remove", "--force", wt)
        git(p["top"], "worktree", "prune")

    @staticmethod
    def _cwd(p, wt):
        sub = os.path.relpath(os.path.realpath(p["root"]), os.path.realpath(p["top"]))
        return wt if sub == "." else os.path.join(wt, sub)

    def _merge_in(self, wt, branch, msg):
        """→ 부딪친 파일 목록(잘 합쳐졌으면 빈 목록). 부딪치면 되돌린다."""
        c, o = git(wt, "merge", "--no-ff", "--no-edit", "-m", msg, branch)
        if c == 0:
            return []
        bad = [x for x in git(wt, "diff", "--name-only", "--diff-filter=U")[1].splitlines() if x]
        git(wt, "merge", "--abort")
        return bad or [o.strip()[-200:]]

    def _go(self, p, t):
        wt, key = "", (p["id"], t["n"])
        try:
            wt = self._make_wt(p, t["n"], t["branch"])
            for d in t["deps"]:
                x = self._item(p, d)
                if x["state"] == "ok":
                    bad = self._merge_in(wt, x["branch"], "%d번 결과 가져옴" % d)
                    if bad:
                        raise ValueError("먼저 한 %d번의 결과를 합치다 부딪쳤습니다: %s" % (d, ", ".join(bad[:5])))
            start = git(wt, "rev-parse", "HEAD")[1].strip()
            cwd, back, t["gate"] = self._cwd(p, wt), "", None
            for k in range(gatecheck.TRIES + 1):
                if t["state"] != "run":
                    raise ValueError("멈췄습니다")
                t["phase"] = "고치는 중" if k else ""
                ar = self.ai(self._prompt(p, t) + back, cwd, "plan", model=p["model"], edit=True)
                ar.limit = LIMIT
                self.live[key] = ar
                while ar.state == "running":
                    time.sleep(0.3)
                if ar.err:
                    raise ValueError(ar.err)
                git(wt, "add", "-A")
                if git(wt, "diff", "--cached", "--quiet")[0] != 0:
                    c, o = git(wt, "commit", "-q", "-m", "%s (%d번%s)" % (t["title"], t["n"], " · 검수 뒤 고침" if k else ""))
                    if c:
                        raise ValueError("커밋하지 못했습니다: %s" % o[-600:])
                changed = git(wt, "diff", "--quiet", start, "HEAD")[0] != 0
                t.update(text=(ar.final or "").strip()[:30000], stat=git(wt, "diff", "--stat", start, "HEAD")[1][-1500:] if changed else "", from_=start)
                if not changed or not p.get("check"):
                    break
                t["phase"] = "검수 중"
                r = gatecheck.look(self.ai, cwd, self._want(p, t), gatecheck.selfrev.git(wt, "diff", "--no-color", "--no-ext-diff", "-U6", start, "HEAD")[1], p["check"]["cmd"], p["check"]["model"], lambda a: self.live.__setitem__(key, a), p["root"])
                git(wt, "checkout", "-q", "--", ".")                        # 시험이 남긴 파일이 다음 커밋에 섞이지 않게 — 고친 것은 이미 커밋돼 있다
                git(wt, "clean", "-fdq")
                if t["state"] != "run":
                    raise ValueError("멈췄습니다")
                t["gate"] = dict(r, n=k + 1, brief=gatecheck.brief(r))
                if r["pass"] or r["err"]:
                    break
                back = "\n\n" + gatecheck.feedback(r) + "\n(고친 것은 이 작업 공간에 이미 들어 있습니다 — 처음부터 다시 하지 말고 이어서 고치세요)"
            t["state"] = "none" if not changed else "ok" if not t["gate"] or t["gate"]["pass"] else "bad"
        except Exception as e:  # noqa: BLE001 — 무엇이 잘못됐든 카드에 남긴다
            t.update(text=str(e)[:3000], state="stop" if t["state"] == "stop" else "err")
        finally:
            self.live.pop(key, None)
            if wt:
                self._drop_wt(p, wt)
            t["phase"] = ""
            if t["state"] not in ("ok", "bad") and t["branch"]:
                git(p["top"], "branch", "-D", "--", t["branch"])
                t["branch"] = ""
        t["ms"] = int((time.time() - t["t0"]) * 1000)
        self.log("[작업대] 병렬 할 일 %s-%d %s" % (p["id"], t["n"], t["state"]))
        self.tick()

    @staticmethod
    def _want(p, t):
        """검수하는 쪽이 볼 맡긴 일 — 만든 쪽의 보고는 넣지 않는다."""
        return "%s\n%s%s%s" % (t["title"], t["detail"], "\n\n[같이 지킬 것]\n" + p["extra"] if p["extra"] else "", "\n\n[사람이 덧붙인 말]\n" + t["note"] if t["note"] else "")

    def accept(self, pid, n):
        """검수에 걸렸지만 사람이 보고 받기로 함."""
        with self.lock:
            t = self._item(self._get(pid), n)
            if t["state"] != "bad":
                raise ValueError("검수에 걸린 일이 아닙니다")
            t.update(state="ok", byhand=True)
            for x in self._get(pid)["items"]:
                if x["state"] == "skip":
                    x["state"] = "wait"
        self.tick()

    @staticmethod
    def _prompt(p, t):
        rest = "\n".join("%s%d. %s" % ("▶ " if x["n"] == t["n"] else "  ", x["n"], x["title"]) for x in p["items"])
        return ("계획 「%s」 의 할 일 중 %d번만 합니다. 다른 번호는 다른 사람이 지금 동시에 하고 있으니 건드리지 마세요 — 맡은 일에 꼭 필요한 파일만, 필요한 만큼만 고칩니다.\n"
                "여기는 따로 만든 작업 공간입니다. 파일 고치기만 되고 명령은 못 돌립니다(돌려 볼 것은 보고에 적어 주세요). 되묻지 말고 끝까지 한 뒤 무엇을 왜 바꿨는지 한국어로 짧게 보고하세요.\n\n"
                "[전체 할 일 — 참고만]\n%s\n\n[맡은 일 — %d번]\n%s\n%s%s%s"
                % (p["title"], t["n"], rest, t["n"], t["title"], t["detail"], "\n\n[같이 지킬 것]\n" + p["extra"] if p["extra"] else "", "\n\n[지난번 결과를 보고 사람이 덧붙인 말]\n" + t["note"] if t["note"] else ""))

    # ------------------------------------------------------ 끝난 뒤
    def again(self, pid, n, note=""):
        with self.lock:
            p = self._get(pid)
            t = self._item(p, n)
            if t["state"] in LIVE:
                raise ValueError("아직 하고 있습니다")
            t.update(state="wait", gate=None, byhand=False, note=str(note or "").strip()[:4000])
            for x in p["items"]:
                if x["state"] == "skip":
                    x["state"] = "wait"
            p["sum"] = None
        self.tick()

    def stop(self, pid, n=0):
        with self.lock:
            p = self._get(pid)
            for t in p["items"]:
                if (not n or t["n"] == n) and t["state"] in LIVE:
                    was, t["state"] = t["state"], "stop"
                    if was == "wait":
                        t["text"] = "멈췄습니다"
                    ar = self.live.get((pid, t["n"]))
                    if ar is not None:
                        ar.stop()
            self._save()

    def diff(self, pid, n):
        p = self._get(pid)
        if not n:
            s = p.get("sum") or {}
            c, o = git(p["top"], "diff", "--no-color", "--no-ext-diff", p["base"] + ".." + str(s.get("branch") or ""))
        else:
            t = self._item(p, n)
            c, o = git(p["top"], "diff", "--no-color", "--no-ext-diff", t.get("from_") or p["base"], t["branch"])
        return {"diff": o[:400000] if c == 0 else "브랜치가 없습니다(이미 치웠거나 합침)"}

    def clash(self, pid):
        """끝난 것끼리 — [{a, b, files}]."""
        p, out = self._get(pid), []
        ok = [t for t in p["items"] if t["state"] == "ok"]
        for i, a in enumerate(ok):
            for b in ok[i + 1:]:
                if a["n"] in b["deps"] or b["n"] in a["deps"]:
                    continue
                c, o = git_out(p["top"], "merge-tree", "--write-tree", "--name-only", "--no-messages", a["branch"], b["branch"])
                if c == 1:
                    out.append({"a": a["n"], "b": b["n"], "files": [x for x in o.splitlines()[1:] if x][:20]})
        return out

    def gather(self, pid):
        """끝난 것을 새 브랜치 하나로 — 부딪치는 것은 빼고 알린다."""
        p = self._get(pid)
        if any(t["state"] in LIVE for t in p["items"]):
            raise ValueError("아직 하고 있는 일이 있습니다")
        ok = [t for t in p["items"] if t["state"] == "ok"]
        if not ok:
            raise ValueError("모을 결과가 없습니다")
        br = PREFIX + p["id"]
        wt = self._make_wt(p, "sum", br)
        got, bad = [], []
        try:
            left = list(ok)
            while left:                                            # 먼저 할 일부터
                t = next(x for x in left if not {y["n"] for y in left} & set(x["deps"]))
                left.remove(t)
                b = self._merge_in(wt, t["branch"], "%d번: %s" % (t["n"], t["title"]))
                if b:
                    bad.append({"n": t["n"], "files": b[:20]})
                else:
                    got.append(t["n"])
            stat = git(wt, "diff", "--stat", p["base"], "HEAD")[1][-3000:]
        finally:
            self._drop_wt(p, wt)
        with self.lock:
            p["sum"] = {"branch": br, "got": got, "bad": bad, "stat": stat, "t": int(time.time())}
            self._save()
        return p["sum"]

    def drop(self, pid):
        """계획과 우리가 만든 dnc/plan-<id> 브랜치를 치운다."""
        with self.lock:
            p = self._get(pid)
            if any(t["state"] in LIVE for t in p["items"]):
                raise ValueError("아직 하고 있습니다 — 먼저 멈추세요")
            for b in [t["branch"] for t in p["items"]] + [(p.get("sum") or {}).get("branch")]:
                if b and b.startswith(PREFIX + p["id"]):
                    git(p["top"], "branch", "-D", "--", b)
            self.ps = [x for x in self.ps if x is not p]
            self._save()


def git_out(root, *a):
    """git() 은 실패하면 stderr 를 주므로 — merge-tree 는 부딪치면 1 로 끝나며 stdout 에 파일을 적는다."""
    import subprocess
    r = subprocess.run(["git", "-C", root, "-c", "core.quotepath=false"] + list(a), capture_output=True, timeout=120, creationflags=0x08000000 if os.name == "nt" else 0)
    return r.returncode, r.stdout.decode("utf-8", "replace")
