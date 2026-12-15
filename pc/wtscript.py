"""따로 돌리기(git worktree) 준비·실행 스크립트와 작업별 포트 묶음 — 12-15, Conductor 의 setup/run 스크립트·포트 범위에서 기능만.

저장소 맨 위 .dnc-worktree.json (커밋해도 되고 안 해도 됨 — 원래 저장소에서 읽는다):
    {"setup": "composer install --no-interaction", "run": "php -S 127.0.0.1:%DNC_PORT% -t public", "ports": 10}
· setup — 작업 공간을 만든 뒤 claude 가 일을 시작하기 전에 그 공간에서 한 번(.env 복사·vendor 연결은 .worktreeinclude 가 먼저)
· run   — 메신저 「▶ 실행」 단추로 띄우는 개발 서버. 「■ 멈춤」·합치기·버리기 때 끈다
· ports — 작업마다 겹치지 않는 포트 묶음(30000 부터 10개씩). 환경 변수로 넘긴다:
    DNC_PORT(첫 포트)·PORT(같은 값)·DNC_PORTS("30010-30019")·DNC_ROOT_PATH(원래 저장소)·DNC_WORKSPACE(작업 공간)·DNC_BRANCH
안전: 저장소 파일에 적힌 명령이라, 이 PC 에서 그 내용(해시)을 「허락」한 적이 있어야만 돌린다. 내용이 바뀌면 다시 허락.
"""
import hashlib
import json
import os
import socket
import subprocess
import threading
import time

IS_WIN = os.name == "nt"
CONF = ".dnc-worktree.json"
BASE, STEP, MAX_BLOCKS = 30000, 10, 300
SETUP_TIMEOUT = 900
DATA = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "DispatchChat")   # chat.py 가 LOCALDATA 로 바꿔 준다
_LOCK = threading.RLock()
_NOWIN = 0x08000000 if IS_WIN else 0


def _key(p):
    return os.path.normcase(os.path.normpath(str(p or "")))


def _load(name, d):
    try:
        with open(os.path.join(DATA, name), encoding="utf-8") as f:
            v = json.load(f)
        return v if isinstance(v, type(d)) else d
    except (OSError, ValueError):
        return d


def _save(name, v):
    os.makedirs(DATA, exist_ok=True)
    p = os.path.join(DATA, name)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(v, f, ensure_ascii=False)
    os.replace(p + ".tmp", p)


# ---------- 설정
def config(repo):
    """원래 저장소의 .dnc-worktree.json → {setup, run, ports, hash} 또는 None."""
    try:
        with open(os.path.join(repo, CONF), "rb") as f:
            raw = f.read(64 * 1024)
        d = json.loads(raw.decode("utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict):
        return None
    s = lambda k: str(d.get(k) or "").strip()[:2000] if isinstance(d.get(k), str) else ""
    try:
        n = int(d.get("ports") or 10)
    except (TypeError, ValueError):
        n = 10
    c = {"setup": s("setup"), "run": s("run"), "ports": max(1, min(STEP, n))}
    c["hash"] = hashlib.sha256(json.dumps([c["setup"], c["run"]], ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
    return c


def approved(repo, c=None):
    c = c or config(repo)
    return bool(c) and _load("wt-approved.json", {}).get(_key(repo)) == c["hash"]


def approve(repo):
    c = config(repo)
    if not c:
        raise ValueError("이 저장소엔 %s 가 없습니다" % CONF)
    with _LOCK:
        a = _load("wt-approved.json", {})
        a[_key(repo)] = c["hash"]
        _save("wt-approved.json", a)
    return c


# ---------- 포트
def _free(port):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def ports(path, n=STEP):
    """그 작업 공간의 포트 묶음 [첫, 끝] — 없으면 비어 있는 묶음을 새로 잡는다(지난 작업 공간이 사라졌으면 그 묶음은 돌려받음)."""
    k = _key(path)
    with _LOCK:
        st = _load("wt-ports.json", {})
        for kk in list(st):
            if not os.path.isdir(kk) and not _alive((st[kk] or {}).get("pid")):
                st.pop(kk, None)
        if (st.get(k) or {}).get("base"):
            b = st[k]["base"]
        else:
            used = {(v or {}).get("base") for v in st.values()}
            b = None
            for i in range(1, MAX_BLOCKS):
                cand = BASE + i * STEP
                if cand not in used and all(_free(cand + j) for j in range(min(n, STEP))):
                    b = cand
                    break
            if b is None:
                return None
            st.setdefault(k, {})["base"] = b
        _save("wt-ports.json", st)
    return [b, b + min(n, STEP) - 1]


def env(wt, rng=None):
    rng = rng or ports(wt["path"])
    e = {"DNC_ROOT_PATH": str(wt.get("repo") or ""), "DNC_WORKSPACE": str(wt.get("path") or ""), "DNC_BRANCH": str(wt.get("branch") or "")}
    if rng:
        e.update(DNC_PORT=str(rng[0]), PORT=str(rng[0]), DNC_PORTS="%d-%d" % (rng[0], rng[1]))
    return e


# ---------- 실행
def _log(wt, kind):
    d = os.path.join(DATA, "wt-logs")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "%s-%s.log" % (os.path.basename(os.path.normpath(wt["path"])), kind))


def _shell(cmd, cwd, e, out, wait):
    e = dict(os.environ, **e)
    if IS_WIN:                                                        # 새 프로세스 그룹 — 묶어서 끈다
        return subprocess.Popen(cmd, shell=True, cwd=cwd, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                env=e, creationflags=_NOWIN | 0x00000200)
    return subprocess.Popen(cmd, shell=True, cwd=cwd, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                            env=e, start_new_session=True)


def _kill_tree(pid):
    if not pid:
        return
    try:
        if IS_WIN:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(int(pid))], capture_output=True, timeout=30, creationflags=_NOWIN)
        else:
            import signal
            os.killpg(int(pid), signal.SIGTERM)
    except (OSError, subprocess.SubprocessError, ValueError):
        pass


def _alive(pid):
    if not pid:
        return False
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if IS_WIN:
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
        if not h:
            return False
        try:
            code = ctypes.c_ulong()
            ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
            return code.value == 259                                  # STILL_ACTIVE
        finally:
            ctypes.windll.kernel32.CloseHandle(h)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def setup(wt, blocked=None):
    """준비 스크립트 — 허락한 설정만. → 답 꼬리에 붙일 한 줄('' = 할 것 없음). 결과는 wt-ports.json 에도 남긴다."""
    c = config(wt.get("repo") or "")
    if not c or not c["setup"]:
        return ""
    short = c["setup"] if len(c["setup"]) <= 60 else c["setup"][:57] + "…"
    if not approved(wt["repo"], c):
        _note(wt, setup={"ok": False, "why": "허락 전"})
        return "준비 스크립트 `%s` — 아직 허락 전이라 건너뜀(메신저 「따로 해 보기」 칸에서 허락)" % short
    if blocked and blocked(c["setup"]):
        return "준비 스크립트 `%s` — 막음(지우기·push 같은 명령은 못 씁니다)" % short
    t0 = time.time()
    with open(_log(wt, "setup"), "wb") as out:
        try:
            p = _shell(c["setup"], wt["path"], env(wt), out, True)
        except OSError as e:
            return "준비 스크립트 `%s` — 실행 못 함: %s" % (short, e)
        try:
            p.wait(timeout=SETUP_TIMEOUT)
        except subprocess.TimeoutExpired:
            _kill_tree(p.pid)
            _note(wt, setup={"ok": False, "why": "시간 넘김", "s": int(time.time() - t0)})
            return "준비 스크립트 `%s` — %d초를 넘겨 끊음(작업은 그대로 진행)" % (short, SETUP_TIMEOUT)
    ok, sec = p.returncode == 0, int(time.time() - t0)
    _note(wt, setup={"ok": ok, "code": p.returncode, "s": sec})
    return "준비 스크립트 `%s` — %s(%d초)" % (short, "성공" if ok else "실패(%d) — 로그는 「따로 해 보기」 칸" % p.returncode, sec)


def _note(wt, **kv):
    k = _key(wt["path"])
    with _LOCK:
        st = _load("wt-ports.json", {})
        st.setdefault(k, {}).update(kv)
        _save("wt-ports.json", st)


def run(wt):
    """▶ 실행 — run 스크립트를 그 작업 공간에서 띄운다(이미 떠 있으면 그대로)."""
    c = config(wt.get("repo") or "")
    if not c or not c["run"]:
        raise ValueError("%s 에 run 이 없습니다" % CONF)
    if not approved(wt["repo"], c):
        raise ValueError("실행 스크립트를 아직 허락하지 않았습니다")
    if not os.path.isdir(wt.get("path") or ""):
        raise ValueError("작업 공간이 없습니다(이미 합쳤거나 버렸습니다)")
    s = status(wt)
    if s.get("running"):
        return s
    rng = ports(wt["path"], c["ports"])
    out = open(_log(wt, "run"), "wb")
    try:
        p = _shell(c["run"], wt["path"], env(wt, rng), out, False)
    finally:
        out.close()                                                   # 자식이 핸들을 물려받았다
    _note(wt, pid=p.pid, run_at=time.strftime("%H:%M:%S"))
    return status(wt)


def stop(wt):
    k = _key(wt["path"])
    with _LOCK:
        st = _load("wt-ports.json", {})
        pid = (st.get(k) or {}).pop("pid", None)
        _save("wt-ports.json", st)
    _kill_tree(pid)
    return status(wt)


def release(path):
    """합치기·버리기 — 띄운 서버를 끄고 포트 묶음을 돌려받는다."""
    k = _key(path)
    with _LOCK:
        st = _load("wt-ports.json", {})
        v = st.pop(k, None) or {}
        _save("wt-ports.json", st)
    _kill_tree(v.get("pid"))


def tail(wt, kind="run", n=6000):
    try:
        with open(_log(wt, "setup" if kind == "setup" else "run"), "rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - n))
            b = f.read()
    except OSError:
        return ""
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return b.decode("mbcs" if IS_WIN else "latin-1", "replace")


def status(wt):
    """화면용 — {conf, setup_cmd, run_cmd, approved, ports:[a,b], setup:{ok,…}, running, url}."""
    c = config(wt.get("repo") or "") if wt else None
    if not c:
        return {"conf": False}
    st = _load("wt-ports.json", {}).get(_key(wt["path"])) or {}
    running = _alive(st.get("pid"))
    b = st.get("base")
    return {"conf": True, "setup_cmd": c["setup"], "run_cmd": c["run"], "approved": approved(wt["repo"], c),
            "ports": [b, b + c["ports"] - 1] if b else None, "setup": st.get("setup"), "running": running,
            "run_at": st.get("run_at") if running else None, "url": "http://127.0.0.1:%d/" % b if (running and b) else None}
