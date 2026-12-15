"""작업대 이벤트 훅 (12-15 4차 ⑧) — 저장 · 커밋 · claude 일 끝에 정해 둔 명령을 뒤에서 돌린다.

설정은 이 PC 의 LOCALDATA/ide-hooks.json 에만 둔다 — 저장소 파일에 두면 남의 저장소를 여는 것만으로 명령이 돌 수 있다.
명령의 {file} 은 작업 폴더 기준 경로(큰따옴표로 감싸 줌). 셸이 특별하게 읽는 글자가 든 파일 이름은 돌리지 않는다.
지우기·push 같은 명령은 막는다(메신저의 시작 명령과 같은 규칙).
"""
import fnmatch
import json
import os
import re
import subprocess
import threading
import time

NOWIN = 0x08000000 if os.name == "nt" else 0
EVENTS = {"save": "파일 저장", "commit": "커밋한 뒤", "claude_done": "claude 일 끝"}
TIMEOUT = 180
ODD = re.compile(r'["\'`$%!&|<>^;\r\n*?]')


def _kill(p):
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, creationflags=NOWIN)
    else:
        p.kill()


class Hooks:
    def __init__(self, path, blocked=None, log=lambda s: None):
        self.path, self.blocked, self.log = path, blocked or (lambda c: False), log
        self.lock = threading.Lock()
        self.runs, self.seq, self.busy, self.again = [], 0, set(), {}

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                v = json.load(f)
            return v if isinstance(v, dict) else {}
        except (OSError, ValueError):
            return {}

    @staticmethod
    def key(root):
        return os.path.normcase(os.path.realpath(root))

    def list(self, root):
        return [h for h in self._load().get(self.key(root), []) if isinstance(h, dict)]

    def check(self, h):
        ev, cmd, glob = str(h.get("event") or ""), str(h.get("cmd") or "").strip(), str(h.get("glob") or "").strip()
        if ev not in EVENTS:
            raise ValueError("언제 돌릴지 골라 주세요")
        if not cmd or len(cmd) > 500 or "\n" in cmd:
            raise ValueError("명령은 한 줄(500자까지)로 적어 주세요")
        if self.blocked(cmd):
            raise ValueError("훅으로 쓸 수 없는 명령입니다(지우기·push·되돌리기 등)")
        if "{file}" in cmd and ev != "save":
            raise ValueError("{file} 은 「파일 저장」에서만 쓸 수 있습니다")
        return {"id": str(h.get("id") or "%x" % time.time_ns()), "event": ev, "cmd": cmd, "glob": glob[:200] if ev == "save" else "", "on": h.get("on") is not False}

    def save(self, root, hooks):
        out = [self.check(h) for h in hooks][:30]
        with self.lock:
            d = self._load()
            d[self.key(root)] = out
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
        return out

    @staticmethod
    def match(glob, path):
        """비우면 모두. 쉼표로 여럿, / 가 없으면 파일 이름에만, ** 도 됨."""
        pats = [g.strip() for g in glob.split(",") if g.strip()]
        name = path.rsplit("/", 1)[-1]
        return not pats or any(fnmatch.fnmatch(path if "/" in g else name, g.replace("**/", "*").replace("**", "*")) for g in pats)

    def fire(self, root, event, path=""):
        """맞는 훅을 뒤에서 돌린다 → 시작한 실행 번호들. 같은 훅이 돌고 있으면 끝난 뒤 마지막 것 한 번만 더."""
        ids = []
        for h in self.list(root):
            if not h.get("on") or h.get("event") != event or (event == "save" and not self.match(h.get("glob") or "", path)):
                continue
            k = (self.key(root), h["id"], path if "{file}" in h["cmd"] else "")
            with self.lock:
                if k in self.busy:
                    self.again[k] = True
                    continue
                self.busy.add(k)
            ids.append(self._start(root, h, path, k))
        return ids

    def _start(self, root, h, path, k):
        with self.lock:
            self.seq += 1
            r = {"seq": self.seq, "root": self.key(root), "hook": h["id"], "event": h["event"], "cmd": h["cmd"], "path": path, "t": time.time(),
                 "state": "running", "code": None, "ms": 0, "out": ""}
            self.runs = (self.runs + [r])[-60:]
        threading.Thread(target=self._go, args=(root, h, path, k, r), daemon=True, name="ide-hook").start()
        return r["seq"]

    def _go(self, root, h, path, k, r):
        t0 = time.time()
        try:
            cmd = h["cmd"]
            if self.blocked(cmd):                                # 설정 파일을 손으로 고쳤을 때도
                raise ValueError("막힌 명령입니다(지우기·push 등)")
            if "{file}" in cmd:
                if not path or ODD.search(path) or path.startswith("-"):
                    raise ValueError("파일 이름에 셸이 특별하게 읽는 글자가 있어 돌리지 않았습니다")
                cmd = cmd.replace('"{file}"', "{file}").replace("{file}", '"%s"' % path)
            env = dict(os.environ, DNC_HOOK=h["event"], DNC_FILE=path, PYTHONIOENCODING="utf-8")
            p = subprocess.Popen(cmd, shell=True, cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=NOWIN)
            try:
                out = p.communicate(timeout=TIMEOUT)[0]
                r["code"] = p.returncode
            except subprocess.TimeoutExpired:
                _kill(p)
                out = p.communicate()[0] + ("\n%d초를 넘겨 끊었습니다" % TIMEOUT).encode()
                r["code"] = -1
            try:
                txt = out.decode("utf-8")
            except UnicodeDecodeError:
                txt = out.decode("cp949", "replace")
            r["out"] = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", txt)[-8000:]
        except (OSError, ValueError) as e:
            r["code"], r["out"] = -1, str(e)
        r["ms"] = int((time.time() - t0) * 1000)
        r["state"] = "ok" if r["code"] == 0 else "fail"
        self.log("[작업대] 훅 %s %s → %s" % (h["event"], h["cmd"][:60], r["code"]))
        with self.lock:
            more = self.again.pop(k, False)
            if not more:
                self.busy.discard(k)
        if more:
            self._start(root, h, path, k)

    def view(self, root):
        k = self.key(root)
        return {"hooks": self.list(root), "runs": [r for r in self.runs if r["root"] == k][::-1][:40], "events": EVENTS}
