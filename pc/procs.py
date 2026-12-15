# -*- coding: utf-8 -*-
"""작업대 프로세스 (2026-12-16, PhpStorm 2026.3 의 Processes 탭에서 기능만) — 개발 서버·큐 워커·npm dev 처럼 계속 도는 명령을 한곳에서.

· 목록은 이 PC 의 LOCALDATA/procs.json 에만 — 저장소 파일에 적힌 명령은 「추천」으로 보이기만 하고, 사람이 눌러야 더해지고 돈다.
· 출력은 LOCALDATA/proc-logs/<id>.log. 메신저가 다시 떠도 돌던 것은 pid·시작 시각으로 다시 알아본다(같은 pid 를 쓰는 남의 프로세스를 끄지 않게).
· auto  — 저절로 꺼지면 다시 켠다(2·4·8…60초 간격, 5분에 다섯 번 꺼지면 그만둔다). PC 를 껐다 켠 뒤에는 저절로 켜지 않는다.
· stale — 큐 워커·메신저 소비자처럼 시작할 때 코드를 읽어 두는 명령은, 그 뒤 PHP 코드가 바뀌었으면 알린다(하던 일을 끊을 수 있어 저절로 다시 켜지는 않는다).
"""
import json
import os
import re
import secrets
import subprocess
import threading
import time

import portwatch

IS_WIN = os.name == "nt"
NOWIN = 0x08000000 if IS_WIN else 0
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_]")
ERR = re.compile(r"\b(error|exception|fatal|failed|fail|panic|traceback|unhandled|EADDRINUSE|SQLSTATE)\b|오류|실패", re.I)
NOT_ERR = re.compile(r"\b(0|no) (errors?|fail(ed|ures?)?)\b|\berrors?: 0\b", re.I)
KEEPS_CODE = re.compile(r"\b(queue:work|horizon|reverb:start|octane:start|messenger:consume|websockets:serve)\b")   # queue:listen·serve 는 매번 새로 읽는다
SKIP_DIRS = {"vendor", "node_modules", "storage", "var", "cache", "public", "dist", "build", "tests", "test"}
LOG_MAX = 20 * 1024 * 1024
GIVE_UP, WINDOW = 5, 300


def born(pid):
    """프로세스가 시작한 때(겹치지 않는 값), 없거나 끝났으면 0."""
    try:
        pid = int(pid or 0)
    except (TypeError, ValueError):
        return 0
    if pid <= 0:
        return 0
    if not IS_WIN:
        try:
            r = subprocess.run(["ps", "-o", "lstart=,stat=", "-p", str(pid)], capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.SubprocessError):
            return 0
        s = r.stdout.strip()
        return 0 if not s or s.split()[-1].startswith("Z") else " ".join(s.split()[:-1])
    import ctypes
    from ctypes import wintypes
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = wintypes.HANDLE
    h = k.OpenProcess(0x1000, False, pid)
    if not h:
        return 0
    h = wintypes.HANDLE(h)
    try:
        code = wintypes.DWORD()
        if not k.GetExitCodeProcess(h, ctypes.byref(code)) or code.value != 259:
            return 0
        a, b, c, d = (wintypes.FILETIME() for _ in range(4))
        if not k.GetProcessTimes(h, ctypes.byref(a), ctypes.byref(b), ctypes.byref(c), ctypes.byref(d)):
            return 0
        return (a.dwHighDateTime << 32) | a.dwLowDateTime
    finally:
        k.CloseHandle(h)


def boot_time():
    """PC 가 켜진 때. 윈도우가 아니면 모르므로 지금 — 메신저가 다시 뜬 뒤엔 저절로 켜지 않는 쪽으로."""
    if IS_WIN:
        import ctypes
        f = ctypes.windll.kernel32.GetTickCount64
        f.restype = ctypes.c_ulonglong
        return time.time() - f() / 1000.0
    return time.time()


def kill_tree(pid):
    try:
        if IS_WIN:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(int(pid))], capture_output=True, timeout=30, creationflags=NOWIN)
        else:
            import signal
            os.killpg(int(pid), signal.SIGTERM)
    except (OSError, subprocess.SubprocessError, ValueError):
        pass


def _json(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            v = json.load(f)
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def suggest(root):
    """폴더를 보고 추천 [{name, cmd, why}] — 돌리지는 않는다."""
    out = []
    has = lambda *p: os.path.exists(os.path.join(root, *p))                     # noqa: E731
    cj, pj = _json(os.path.join(root, "composer.json")), _json(os.path.join(root, "package.json"))
    req = dict(cj.get("require-dev") or {}, **(cj.get("require") or {})) if isinstance(cj.get("require") or {}, dict) else {}
    if has("artisan"):
        out.append({"name": "웹 서버", "cmd": "php artisan serve", "why": "Laravel"})
        out.append({"name": "큐", "cmd": "php artisan queue:listen --tries=1", "why": "Laravel · 일마다 코드를 새로 읽음"})
        out.append({"name": "스케줄러", "cmd": "php artisan schedule:work", "why": "Laravel"})
        for pkg, nm, cmd in (("laravel/reverb", "Reverb", "php artisan reverb:start"), ("laravel/horizon", "Horizon", "php artisan horizon"),
                             ("laravel/pail", "로그", "php artisan pail --timeout=0")):
            if pkg in req and not (IS_WIN and pkg != "laravel/reverb"):          # horizon·pail 은 pcntl 이 있어야 해 윈도우에서 안 돈다
                out.append({"name": nm, "cmd": cmd, "why": pkg})
    elif has("bin", "console"):
        if has("public", "index.php"):
            out.append({"name": "웹 서버", "cmd": "php -S 127.0.0.1:8000 -t public", "why": "Symfony"})
        if "symfony/messenger" in req:
            out.append({"name": "메시지 소비", "cmd": "php bin/console messenger:consume async -vv", "why": "symfony/messenger"})
    elif has("public", "index.php"):
        out.append({"name": "웹 서버", "cmd": "php -S 127.0.0.1:8000 -t public", "why": "public/index.php"})
    elif has("index.php"):
        out.append({"name": "웹 서버", "cmd": "php -S 127.0.0.1:8000", "why": "index.php"})
    if has("manage.py"):
        out.append({"name": "웹 서버", "cmd": "python manage.py runserver", "why": "Django"})
    pm = "pnpm" if has("pnpm-lock.yaml") else "yarn" if has("yarn.lock") else "npm"
    for k in (pj.get("scripts") or {}) if isinstance(pj.get("scripts") or {}, dict) else {}:
        if re.fullmatch(r"(dev|start|serve|watch)([:\-][\w:\-]+)?", k):
            out.append({"name": "%s %s" % (pm, k), "cmd": "%s run %s" % (pm, k), "why": "package.json"})
    for f in ("compose.yaml", "compose.yml", "docker-compose.yml", "docker-compose.yaml"):
        if has(f):
            out.append({"name": "docker", "cmd": "docker compose up", "why": f})
            break
    return out[:20]


def newest_code(root, limit=20000):
    """PHP 코드·.env 가운데 가장 늦게 바뀐 (시각, 상대 경로) — vendor·storage 는 빼고."""
    best, n = (0.0, ""), 0
    for d, ds, fs in os.walk(root):
        ds[:] = [x for x in ds if x not in SKIP_DIRS and not x.startswith(".")]
        for f in fs:
            if not (f.endswith(".php") or (f == ".env" and d == root)):
                continue
            n += 1
            if n > limit:
                return best
            try:
                m = os.stat(os.path.join(d, f)).st_mtime
            except OSError:
                continue
            if m > best[0]:
                best = (m, os.path.relpath(os.path.join(d, f), root).replace("\\", "/"))
    return best


def clean(b):
    """출력 바이트 → 글(줄마다 UTF-8, 아니면 이 PC 코드 페이지). 색 코드와 한 줄 덮어쓰기(\\r)를 걷는다."""
    out = []
    for ln in b.split(b"\n"):
        try:
            s = ln.decode("utf-8")
        except UnicodeDecodeError:
            s = ln.decode("cp949" if IS_WIN else "latin-1", "replace")
        s = s.rstrip("\r")
        out.append(ANSI.sub("", s.rsplit("\r", 1)[-1]))
    return "\n".join(out)


class Procs:
    def __init__(self, data, log=lambda s: None, blocked=lambda c: False):
        self.path, self.logs = os.path.join(data, "procs.json"), os.path.join(data, "proc-logs")
        self.log, self.blocked = log, blocked
        self.lock = threading.RLock()
        self.ps = {}                                  # id → Popen(끝났는지·종료 코드)
        self.errs = {}                                # id → [읽은 자리, 개수, 마지막 줄]
        self.code = {}                                # 폴더 → (본 때, (시각, 파일))
        self.ports, self.ports_at = {}, 0.0
        self.started = False

    # ---------- 저장
    def _load(self):
        v = _json(self.path)
        return v if isinstance(v.get("items"), list) else {"items": []}

    def _save(self, v):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(v, f, ensure_ascii=False, indent=1)
        os.replace(self.path + ".tmp", self.path)

    @staticmethod
    def _same(a, b):
        return os.path.normcase(os.path.normpath(a or "")) == os.path.normcase(os.path.normpath(b or ""))

    def _item(self, v, pid):
        x = next((i for i in v["items"] if i["id"] == pid), None)
        if not x:
            raise ValueError("그 프로세스가 목록에 없습니다")
        return x

    def put(self, root, d):
        cmd, name = str(d.get("cmd") or "").strip(), str(d.get("name") or "").strip()[:40]
        if not cmd or len(cmd) > 1000 or "\n" in cmd:
            raise ValueError("명령을 한 줄로 적어 주세요")
        if self.blocked(cmd):
            raise ValueError("계속 켜 두는 명령으로 쓸 수 없습니다(지우기·push·되돌리기 등)")
        with self.lock:
            v = self._load()
            x = next((i for i in v["items"] if i["id"] == d.get("id")), None)
            if not x:
                if any(self._same(i["root"], root) and i["cmd"] == cmd for i in v["items"]):
                    raise ValueError("이미 목록에 있는 명령입니다")
                x = {"id": secrets.token_hex(5), "root": root}
                v["items"].append(x)
            x.update(name=name or cmd[:40], cmd=cmd)
            if "auto" in d:
                x["auto"] = bool(d["auto"])
            self._save(v)
            return x["id"]

    def flag(self, pid, auto):
        with self.lock:
            v = self._load()
            self._item(v, pid)["auto"] = bool(auto)
            self._save(v)

    def drop(self, pid):
        self.stop(pid)
        with self.lock:
            v = self._load()
            v["items"] = [i for i in v["items"] if i["id"] != pid]
            self._save(v)
        self.errs.pop(pid, None)
        try:
            os.remove(self._log(pid))
        except OSError:
            pass

    # ---------- 켜기·끄기
    def _log(self, pid):
        if not re.fullmatch(r"[0-9a-f]{10}", str(pid or "")):
            raise ValueError("그 프로세스가 목록에 없습니다")
        return os.path.join(self.logs, pid + ".log")

    def _alive(self, x):
        r = x.get("run") or {}
        p = self.ps.get(x["id"])
        if p is not None and p.pid == r.get("pid"):
            return p.poll() is None
        b = born(r.get("pid"))
        return bool(b) and b == r.get("born")

    def _spawn(self, x, note=""):
        os.makedirs(self.logs, exist_ok=True)
        path = self._log(x["id"])
        fresh = not note                              # 사람이 켜면 새 로그, 저절로 다시 켜면 이어서
        try:
            fresh = fresh or os.path.getsize(path) > LOG_MAX
        except OSError:
            pass
        out = open(path, "wb" if fresh else "ab")
        try:
            out.write(("%s── %s %s\n" % ("" if fresh else "\n", time.strftime("%m-%d %H:%M:%S"), note or x["cmd"])).encode("utf-8"))
            out.flush()
            env = dict(os.environ, PYTHONUNBUFFERED="1")
            kw = {"creationflags": NOWIN | 0x00000200} if IS_WIN else {"start_new_session": True}
            p = subprocess.Popen(x["cmd"], shell=True, cwd=x["root"], stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, env=env, **kw)
        finally:
            out.close()
        if fresh:
            self.errs.pop(x["id"], None)
        self.ps[x["id"]] = p
        x["run"] = {"pid": p.pid, "born": born(p.pid), "at": time.time(), "want": True}
        self.ports_at = 0.0

    def start(self, pid):
        with self.lock:
            v = self._load()
            x = self._item(v, pid)
            if self._alive(x):
                return
            if not os.path.isdir(x["root"]):
                raise ValueError("폴더가 없습니다: %s" % x["root"])
            if self.blocked(x["cmd"]):
                raise ValueError("계속 켜 두는 명령으로 쓸 수 없습니다(지우기·push·되돌리기 등)")
            x["falls"] = []
            self._spawn(x)
            self._save(v)
        self.log("[프로세스] 켬 %s — %s" % (x["name"], x["cmd"]))

    def stop(self, pid):
        with self.lock:
            v = self._load()
            x = self._item(v, pid)
            live = self._alive(x)
            r = x.get("run") or {}
            r["want"] = False
            r.pop("code", None)
            r["off"] = time.time()
            x["run"] = r
            self._save(v)
            if not live:
                return
        kill_tree(r["pid"])
        p = self.ps.get(pid)
        if p is not None:
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                pass
        self.log("[프로세스] 끔 %s" % x["name"])

    def restart(self, pid):
        self.stop(pid)
        self.start(pid)

    def all(self, root, on):
        for x in [i for i in self._load()["items"] if self._same(i["root"], root)]:
            (self.start if on else self.stop)(x["id"])

    # ---------- 지켜보기
    def tick(self, now=None):
        """꺼진 것을 살핀다 — auto 면 다시 켠다. 바뀐 개수."""
        now, n = now or time.time(), 0
        with self.lock:
            v = self._load()
            for x in v["items"]:
                r = x.get("run") or {}
                if not r.get("want") or self._alive(x):
                    continue
                if "code" not in r:                   # 방금 꺼진 것을 봤다
                    p = self.ps.get(x["id"])
                    mine = p is not None and p.pid == r.get("pid")
                    r["code"], r["off"], n = p.returncode if mine else None, now, n + 1
                    x["falls"] = [t for t in x.get("falls") or [] if now - t < WINDOW] + [now]
                    r["lost"] = not mine              # 메신저가 다시 뜬 사이에 꺼짐
                    self.log("[프로세스] 꺼짐 %s (종료 코드 %s)" % (x["name"], r["code"]))
                falls = x.get("falls") or []
                if x.get("auto") and (not r.get("lost") or float(r.get("at") or 0) > boot_time()) and len(falls) < GIVE_UP \
                        and now - r["off"] >= min(60, 2 ** max(1, len(falls))) and os.path.isdir(x["root"]):
                    try:
                        self._spawn(x, "저절로 꺼져서 다시 켬 (종료 코드 %s)" % r["code"])
                        n += 1
                    except OSError as e:
                        self.log("[프로세스] 다시 켜지 못함 %s — %s" % (x["name"], e))
                        r["want"] = False
            if n:
                self._save(v)
        return n

    def loop(self):
        while True:
            try:
                self.tick()
            except Exception as e:
                self.log("[프로세스] 살피기 실패 — %s" % e)
            time.sleep(2)

    def begin(self):
        if not self.started:
            self.started = True
            threading.Thread(target=self.loop, daemon=True, name="procs").start()

    # ---------- 보기
    def _errs(self, pid):
        """로그에 새로 붙은 부분만 읽어 오류처럼 보이는 줄을 센다 → (개수, 마지막 줄)."""
        at, n, last = self.errs.get(pid) or (0, 0, "")
        try:
            with open(self._log(pid), "rb") as f:
                f.seek(0, 2)
                size = f.tell()
                if size < at:
                    at, n, last = 0, 0, ""
                f.seek(max(at, size - 2_000_000))
                b = f.read()
        except OSError:
            return 0, ""
        cut = b.rfind(b"\n") + 1
        for ln in clean(b[:cut]).split("\n"):
            if ERR.search(ln) and not NOT_ERR.search(ln) and not ln.startswith("── "):
                n, last = n + 1, ln.strip()[:300]
        self.errs[pid] = (size - len(b) + cut, n, last)
        return n, last

    def _ports(self, items):
        if time.time() - self.ports_at > 4:
            self.ports_at = time.time()
            roots = {x["id"]: [x["run"]["pid"]] for x in items}
            self.ports = portwatch.ports_for(roots) if roots else {}
        return self.ports

    def _code(self, root):
        at, v = self.code.get(root) or (0, (0.0, ""))
        if time.time() - at > 8:
            v = newest_code(root)
            self.code[root] = (time.time(), v)
        return v

    def view(self, root):
        self.tick()
        with self.lock:
            items = self._load()["items"]
        live = {x["id"] for x in items if self._alive(x)}
        ports, out = self._ports([x for x in items if x["id"] in live]), []
        mine = [x for x in items if self._same(x["root"], root)]
        for x in mine:
            r, on = x.get("run") or {}, x["id"] in live
            n, last = self._errs(x["id"])
            row = {"id": x["id"], "name": x["name"], "cmd": x["cmd"], "auto": bool(x.get("auto")), "errs": n, "err": last,
                   "state": "on" if on else "off" if not r or not r.get("want") else "fell", "at": r.get("at") if on else r.get("off"),
                   "code": r.get("code"), "lost": bool(r.get("lost")), "falls": len(x.get("falls") or []),
                   "gave_up": bool(x.get("auto")) and not on and len(x.get("falls") or []) >= GIVE_UP,
                   "ports": [p["port"] for p in ports.get(x["id"], [])] if on else [], "stale": ""}
            if on and KEEPS_CODE.search(x["cmd"]):
                m, f = self._code(x["root"])
                if m > float(r.get("at") or 0):
                    row["stale"] = f
            out.append(row)
        have = {x["cmd"] for x in mine}
        return {"list": out, "suggest": [s for s in suggest(root) if s["cmd"] not in have],
                "others": [{"root": x["root"], "name": x["name"], "id": x["id"]} for x in items if x["id"] in live and not self._same(x["root"], root)]}

    def count(self):
        """상태 줄용 — {on, fell} (모든 폴더)."""
        items = self._load()["items"]
        live = [x for x in items if self._alive(x)]
        return {"on": len(live), "fell": sum(1 for x in items if (x.get("run") or {}).get("want") and x not in live)}

    def tail(self, pid, at=0, n=200_000):
        """로그의 at 뒤 새 글 → {at, text, reset}. 처음이거나 로그가 새로 시작됐으면 끝 n 바이트부터."""
        try:
            with open(self._log(pid), "rb") as f:
                f.seek(0, 2)
                size, at = f.tell(), int(at or 0)
                reset = at <= 0 or at > size or size - at > n
                start = max(0, size - n) if reset else at
                f.seek(start)
                b = f.read()
        except OSError:
            return {"at": 0, "text": "", "reset": True}
        if len(b) and not b.endswith(b"\n") and b"\n" in b:                      # 덜 온 줄은 다음에 — 글자가 반으로 잘리지 않게
            b = b[:b.rfind(b"\n") + 1]
            size = start + len(b)
        return {"at": size, "text": clean(b), "reset": reset}
