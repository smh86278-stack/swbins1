"""작업대 예약 에이전트 + 검토함 (12-15 4차 ⑦) — 정해 둔 때마다 claude 에게 같은 일을 시키고 결과를 검토함에 모은다.

모드: read = 읽기 도구만(보고만) · edit = 따로 만든 작업 공간(git worktree)에서 고치고 dnc/auto-… 브랜치로 남김(지금 폴더는 안 건드림, 명령은 못 돌림, push 없음).
할 말이 없으면 claude 가 [[없음]] 이라고만 답하게 해서 검토함에 안 쌓는다.
한 번에 하나씩. 구독 5시간 한도를 80% 넘게 썼으면 미룬다. 메신저가 꺼져 있던 동안 지난 것은 켜진 뒤 한 번만(6시간 안쪽만).
"""
import json
import os
import re
import shutil
import subprocess
import threading
import time

import usagemeter

NOWIN = 0x08000000 if os.name == "nt" else 0
NONE = "[[없음]]"
EVERY = ("day", "weekday", "week", "hours")
LATE = 6 * 3600
HOLD_PCT = 80
LIMIT = 1800
PREFIX = "dnc/auto-"
KEEP = 200


def git(root, *a):
    try:
        r = subprocess.run(["git", "-C", root, "-c", "core.quotepath=false"] + list(a), capture_output=True, timeout=180, creationflags=NOWIN)
    except (OSError, subprocess.TimeoutExpired) as e:
        return -1, str(e)
    return r.returncode, (r.stdout if r.returncode == 0 else r.stderr or r.stdout).decode("utf-8", "replace")


def check(t):
    """화면에서 온 것 → 저장할 모양(틀리면 ValueError)."""
    name, prompt = str(t.get("name") or "").strip()[:60], str(t.get("prompt") or "").strip()
    if not name or not prompt:
        raise ValueError("이름과 시킬 일을 적어 주세요")
    if len(prompt) > 8000:
        raise ValueError("시킬 일은 8000자까지입니다")
    ev = t.get("every")
    if ev not in EVERY:
        raise ValueError("얼마나 자주 할지 골라 주세요")
    if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", str(t.get("at") or "")):
        raise ValueError("시각은 09:00 처럼 적어 주세요")
    return {"name": name, "prompt": prompt, "every": ev, "at": t["at"], "dow": max(0, min(6, int(t.get("dow") or 0))), "hours": max(1, min(24, int(t.get("hours") or 6))),
            "mode": "edit" if t.get("mode") == "edit" else "read", "model": "haiku" if t.get("model") == "haiku" else "", "on": t.get("on") is not False}


def next_time(t, after):
    """after(초) 뒤 처음 돌 시각 — 이 PC 시각 기준."""
    hh, mm = map(int, t["at"].split(":"))
    b = time.localtime(after)
    if t["every"] == "hours":                                    # at 에서 시작해 n 시간마다
        x = time.mktime((b.tm_year, b.tm_mon, b.tm_mday - 1, hh, mm, 0, 0, 0, -1))
        while x <= after:
            x += t["hours"] * 3600
        return x
    for d in range(0, 9):
        x = time.mktime((b.tm_year, b.tm_mon, b.tm_mday + d, hh, mm, 0, 0, 0, -1))
        w = time.localtime(x).tm_wday
        if x > after and (t["every"] == "day" or (t["every"] == "weekday" and w < 5) or (t["every"] == "week" and w == t["dow"])):
            return x
    return after + 86400


class Agents:
    def __init__(self, base, ai, log, limits=None):
        self.base, self.ai, self.log = base, ai, log
        self.limits = limits or (lambda: usagemeter.view()["wins"])
        self.lock = threading.RLock()
        self.now = None                                          # 도는 중 {task, run, ar}
        self.queue = []

    # ------------------------------------------------------ 저장
    def _p(self, n):
        return os.path.join(self.base, n)

    def _load(self, n):
        try:
            with open(self._p(n), encoding="utf-8") as f:
                v = json.load(f)
            return v if isinstance(v, list) else []
        except (OSError, ValueError):
            return []

    def _save(self, n, v):
        os.makedirs(self.base, exist_ok=True)
        with open(self._p(n) + ".tmp", "w", encoding="utf-8") as f:
            json.dump(v, f, ensure_ascii=False, indent=1)
        os.replace(self._p(n) + ".tmp", self._p(n))

    def put(self, root, t, tid=""):
        v = check(t)
        if v["mode"] == "edit" and git(root, "rev-parse", "HEAD")[0] != 0:
            raise ValueError("「고치기」는 커밋이 있는 git 폴더에서만 됩니다")
        with self.lock:
            ts = self._load("tasks.json")
            old = next((x for x in ts if x["id"] == tid), None)
            if tid and not old:
                raise ValueError("그 작업이 없습니다")
            if not old:
                if len(ts) >= 30:
                    raise ValueError("30개까지입니다")
                old = {"id": "%x" % time.time_ns(), "root": root}
                ts.append(old)
            old.update(v, next=next_time(v, time.time()))
            self._save("tasks.json", ts)
        return old

    def drop(self, tid):
        with self.lock:
            self._save("tasks.json", [t for t in self._load("tasks.json") if t["id"] != tid])

    def toggle(self, tid, on):
        with self.lock:
            ts = self._load("tasks.json")
            for t in ts:
                if t["id"] == tid:
                    t.update(on=bool(on), next=next_time(t, time.time()))
            self._save("tasks.json", ts)

    def view(self):
        with self.lock:
            n = self.now
            runs = self._load("runs.json")
            return {"tasks": self._load("tasks.json"), "runs": runs[::-1], "new": sum(1 for r in runs if r["state"] == "new"),
                    "now": dict(n["run"], tools=list(n["ar"].tools) if n.get("ar") else []) if n else None, "queue": [q["id"] for q in self.queue], "hold": self.held()}

    def mark(self, rid, state):
        if state not in ("new", "done"):
            raise ValueError("모르는 상태입니다")
        with self.lock:
            rs = self._load("runs.json")
            for r in rs:
                if r["id"] == rid or rid == "*":
                    r["state"] = state if r["state"] in ("new", "done") else r["state"]
            self._save("runs.json", rs)

    def _run_of(self, rid):
        r = next((x for x in self._load("runs.json") if x["id"] == rid), None)
        if not r:
            raise ValueError("그 결과가 없습니다")
        return r

    def diff(self, rid):
        r = self._run_of(rid)
        if not r.get("branch"):
            return {"diff": ""}
        c, o = git(r["root"], "diff", "--no-color", "--no-ext-diff", r["base"] + ".." + r["branch"])
        return {"diff": o[:400000] if c == 0 else "브랜치가 없습니다(지웠거나 이미 합침)"}

    def discard(self, rid):
        """고친 브랜치 버리기 — dnc/auto- 로 만든 것만."""
        r = self._run_of(rid)
        if str(r.get("branch") or "").startswith(PREFIX):
            c, o = git(r["root"], "branch", "-D", "--", r["branch"])
            if c != 0 and "not found" not in o:
                raise ValueError(o[-400:])
        with self.lock:
            rs = self._load("runs.json")
            for x in rs:
                if x["id"] == rid:
                    x.update(branch="", dropped=True, state="done")
            self._save("runs.json", rs)

    # ------------------------------------------------------ 돌리기
    def held(self):
        """구독 5시간 한도를 많이 썼으면 그 %(미룸), 아니면 0."""
        w = next((w for w in self.limits() if w["id"] == "five_hour"), None)
        return w["pct"] if w and w["pct"] >= HOLD_PCT else 0

    def run_now(self, tid):
        with self.lock:
            t = next((x for x in self._load("tasks.json") if x["id"] == tid), None)
            if not t:
                raise ValueError("그 작업이 없습니다")
            if any(q["id"] == tid for q in self.queue) or (self.now and self.now["run"]["task"] == tid):
                raise ValueError("이미 돌고 있거나 차례를 기다립니다")
            self.queue.append(t)

    def stop(self):
        n = self.now
        if n and n.get("ar"):
            n["ar"].stop()

    def tick(self, now=None):
        """때가 된 것을 줄에 넣고, 쉬고 있으면 하나 시작한다."""
        now = now or time.time()
        with self.lock:
            ts, ch = self._load("tasks.json"), False
            for t in ts:
                if not t["on"] or t.get("next", 0) > now:
                    continue
                if now - t["next"] <= LATE and not any(q["id"] == t["id"] for q in self.queue) and not (self.now and self.now["run"]["task"] == t["id"]):
                    self.queue.append(dict(t, auto=True))
                t["next"], ch = next_time(t, now), True
            if ch:
                self._save("tasks.json", ts)
            if self.now or not self.queue:
                return
            i = next((i for i, q in enumerate(self.queue) if not q.get("auto")), 0)
            if self.queue[i].get("auto") and self.held():       # 한도를 많이 썼으면 예약은 미룬다(「지금 돌리기」는 그대로)
                return
            t = self.queue.pop(i)
            self.now = {"run": {"id": "%x" % time.time_ns(), "task": t["id"], "name": t["name"], "root": t["root"], "mode": t["mode"], "t": now}}
        threading.Thread(target=self._go, args=(t, self.now["run"]), daemon=True, name="agent-task").start()

    def _go(self, t, run):
        wt = ""
        try:
            cwd = t["root"]
            if not os.path.isdir(cwd):
                raise ValueError("폴더가 없습니다: %s" % cwd)
            if t["mode"] == "edit":
                wt = cwd = self._worktree(t, run)
            ar = self.ai(self._prompt(t), cwd, "agent", model=t["model"], edit=t["mode"] == "edit")
            ar.limit = LIMIT
            self.now["ar"] = ar
            while ar.state == "running":
                time.sleep(0.5)
            if ar.err:
                raise ValueError(ar.err)
            txt = (ar.final or "").strip()
            changed = self._commit(t, run, wt) if wt else False
            quiet = not changed and txt.replace("`", "").strip().endswith(NONE) and len(txt) < 200
            run.update(text=txt[:60000], state="quiet" if quiet else "new", ok=True)
        except Exception as e:  # noqa: BLE001 — 무엇이 잘못됐든 검토함에 남긴다
            run.update(text="안 됨 — %s" % e, state="new", ok=False)
        finally:
            if wt:
                self._drop_wt(t["root"], wt, run)
        run["ms"] = int((time.time() - run["t"]) * 1000)
        with self.lock:
            self._save("runs.json", (self._load("runs.json") + [run])[-KEEP:])
            self.now = None
        self.log("[작업대] 예약 에이전트 「%s」 — %s" % (t["name"], "할 말 없음" if run["state"] == "quiet" else "검토함에" if run["ok"] else "안 됨"))

    @staticmethod
    def _prompt(t):
        return ("정해 둔 때마다 자동으로 도는 일입니다. 사람이 옆에 없으니 되묻지 말고 끝까지 한 뒤 결과를 한국어로 짧게 보고하세요(중요한 것 먼저, 파일은 경로:줄).\n%s"
                "알릴 것이 하나도 없으면 다른 말 없이 %s 이라고만 답하세요.\n\n[할 일 — %s]\n%s"
                % ("이 폴더는 따로 만든 작업 공간입니다. 파일을 고쳐도 되지만 명령은 돌릴 수 없고, 고친 것은 사람이 검토한 뒤 합칩니다. 무엇을 왜 고쳤는지 적어 주세요.\n" if t["mode"] == "edit"
                   else "읽기만 할 수 있습니다. 파일은 고치지 마세요.\n", NONE, t["name"], t["prompt"]))

    def _worktree(self, t, run):
        c, top = git(t["root"], "rev-parse", "--show-toplevel")
        c2, head = git(t["root"], "rev-parse", "HEAD")
        if c or c2:
            raise ValueError("git 폴더가 아니거나 커밋이 없습니다")
        wt = os.path.join(self.base, "wt", run["id"])
        os.makedirs(os.path.dirname(wt), exist_ok=True)
        slug = re.sub(r"[^0-9A-Za-z가-힣]+", "-", t["name"]).strip("-")[:30] or "task"
        br = "%s%s-%s" % (PREFIX, slug, time.strftime("%m%d-%H%M%S"))
        c, o = git(top.strip(), "worktree", "add", "-q", "-b", br, wt, head.strip())
        if c:
            raise ValueError("작업 공간을 만들지 못했습니다: %s" % o[-400:])
        run.update(branch=br, base=head.strip())
        sub = os.path.relpath(os.path.realpath(t["root"]), os.path.realpath(top.strip()))
        return wt if sub == "." else os.path.join(wt, sub)

    def _commit(self, t, run, wt):
        if not git(wt, "status", "--porcelain")[1].strip():
            return False
        git(wt, "add", "-A")
        c, o = git(wt, "commit", "-q", "-m", "자동: " + t["name"])
        if c:
            raise ValueError("고친 것을 커밋하지 못했습니다(작업 공간은 남겨 둡니다: %s)\n%s" % (wt, o[-600:]))
        run["stat"] = git(wt, "diff", "--stat", run["base"], "HEAD")[1][-1500:]
        return True

    def _drop_wt(self, root, wt, run):
        dirty = git(wt, "status", "--porcelain")
        if dirty[0] != 0 or dirty[1].strip():
            return                                               # 커밋 못 한 것이 있으면 지우지 않는다
        top = git(wt, "rev-parse", "--show-toplevel")[1].strip()
        git(root, "worktree", "remove", top)
        if os.path.isdir(top) and not os.listdir(top):
            shutil.rmtree(top, ignore_errors=True)
        if run.get("branch") and not run.get("stat"):            # 아무것도 안 고쳤으면 빈 브랜치는 치운다
            git(root, "branch", "-D", "--", run["branch"])
            run["branch"] = ""

    def loop(self, on):
        while True:
            time.sleep(5)
            try:
                if on():
                    self.tick()
            except Exception as e:  # noqa: BLE001
                self.log("[작업대] 예약 에이전트 시계 — %s" % e)
