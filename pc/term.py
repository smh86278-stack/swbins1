# -*- coding: utf-8 -*-
"""D&C 작업대(IDE) 2단계 — 진짜 터미널(PTY) + 표준 라이브러리로 쓴 작은 WebSocket (설계 IDE-DESIGN.md).

- 윈도: pywinpty(MIT, ConPTY) · 맥/리눅스: 표준 pty. pywinpty 가 없으면 터미널만 꺼지고 나머지 작업대는 그대로 돈다.
- 터미널은 창을 닫아도 30분 살려 두고(KEEP_SEC), 다시 붙으면 쌓아 둔 화면(BUF_MAX)을 먼저 보내 준다.
- 보안: 이 모듈은 「이 PC 에서 아무 명령이나 실행」이다. chat.py 가 Host·Origin·토큰·작업대 켜짐을 확인한 요청만 넘긴다.
  cwd 는 chat.py 가 작업 폴더 안인지 검사한 경로만 온다. 사람이 직접 친 명령은 막지 않는다(일반 터미널과 같음).

주고받기(한 글자 머리 + 내용, 모두 텍스트 프레임):
  화면 → 서버  'i'+입력 · 'r'+{"cols","rows"}
  서버 → 화면  'o'+출력 · 'x'+끝난 코드
"""
import base64
import ctypes
import hashlib
import json
import re
import os
import shutil
import struct
import sys
import threading
import time
import uuid

IS_WIN = os.name == "nt"
MAX_TERMS = 8
KEEP_SEC = 30 * 60                       # 아무도 안 보고 있으면 이만큼 뒤에 끈다
DEAD_KEEP = 10 * 60                      # 끝난 터미널은 화면이 안 붙어 있으면 이만큼 뒤 목록에서 뺀다
BUF_MAX = 256 * 1024                     # 다시 붙을 때 보여 줄 화면(글자 수)
WS_MAX = 4 * 1024 * 1024                 # 언어 서버(ⓓ)가 파일 전체(2MB 까지)를 한 통에 보낸다

try:
    if IS_WIN:
        from winpty import PtyProcess    # pywinpty
    else:
        import fcntl
        import pty
        import select
        import signal
        import termios
    HAVE = True
    WHY = ""
except ImportError as _e:               # noqa: N816
    HAVE = False
    WHY = "터미널 모듈(pywinpty)이 없습니다 — pip install pywinpty 뒤 메신저를 다시 띄워 주세요"


def default_shell():
    if IS_WIN:
        return [shutil.which("pwsh") or "powershell.exe", "-NoLogo"]
    return [os.environ.get("SHELL") or ("/bin/zsh" if os.path.exists("/bin/zsh") else "/bin/bash"), "-l"]


def _q_ps(s):
    return "'" + str(s).replace("'", "''") + "'"


def _q_sh(s):
    return "'" + str(s).replace("'", "'\\''") + "'"


def shell_running(cmd):
    """셸 안에서 cmd(목록)를 돌리고 끝나면 셸로 남는 argv."""
    sh = default_shell()
    if IS_WIN:
        line = "& " + " ".join(_q_ps(x) for x in cmd)
        return sh + ["-NoExit", "-Command", line]
    line = " ".join(_q_sh(x) for x in cmd)
    return sh + ["-c", line + "; exec " + _q_sh(sh[0]) + " -l"]


def _env():
    env = dict(os.environ)
    # 메신저를 claude 세션 안에서 띄웠으면 그 흔적이 남는다 — 물려주면 터미널의 claude 가 「자식 세션」으로 알고 기록 저장을 끈다
    for k in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SSE_PORT", "CLAUDE_CODE_CHILD_SESSION"):
        env.pop(k, None)
    env["TERM"] = "xterm-256color"
    if not IS_WIN:
        env.setdefault("LANG", "ko_KR.UTF-8")
    return env


# ------------------------------------------------------------------ claude 상태(ⓑ) — 터미널로 띄운 claude 에만 붙이는 훅
# 훅은 Claude Code 의 --settings 로 더한다(사용자 설정·다른 훅은 그대로). 부르는 이벤트는 몇 번 안 되는 것만 —
# 일 시작(UserPromptSubmit) · 허락·입력 기다림(Notification) · 끝(Stop) · 세션 시작(SessionStart). 도구마다 부르는 PreToolUse 는 안 씀(느려짐).
HOOK_EVENTS = {"SessionStart": "idle", "UserPromptSubmit": "working", "Notification": "waiting", "Stop": "done"}
LIMITS = ""                                                  # ⑪ 구독 한도를 남길 파일 — chat.py 가 정한다(상태 줄을 감싸 읽는다, usagemeter.py)
STATE_DIR = ""                                               # chat.py 가 정한다(LOCALDATA/term)
PLAN_WAIT = 1800                                             # ③ 계획 검토를 기다리는 최대 초 — 넘으면 터미널에서 평소대로 묻는다


def plan_paths(state_file):
    b = state_file[:-5] if state_file.endswith(".json") else state_file
    return b + "-plan.json", b + "-plan-answer.json"


def _plan_text(data):
    ti = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else {}
    txt = str(ti.get("plan") or "")
    fp = ti.get("planFilePath") or ti.get("plan_file") or ""
    if not txt.strip() and fp and os.path.isfile(str(fp)):
        try:
            with open(str(fp), encoding="utf-8") as f:
                txt = f.read(200000)
        except OSError:
            pass
    return txt


def plan_hook(state_file, data, wait=None, tick=0.5):
    """ExitPlanMode 훅 — 계획을 파일로 내놓고 작업대의 답을 기다린다. 돌려줄 JSON 글(평소대로면 "")."""
    plan = _plan_text(data)
    if not plan.strip():
        return ""
    pf, af = plan_paths(state_file)
    pid = uuid.uuid4().hex[:10]
    try:
        os.remove(af)
    except OSError:
        pass
    _write_json(pf, {"id": pid, "plan": plan[:200000], "at": time.time(), "cwd": str(data.get("cwd") or "")})
    prev = read_state(state_file) or {}
    _write_json(state_file, dict(prev, state="plan", at=time.time(), msg="계획 검토 기다림", event="ExitPlanMode"))
    ans, end = None, time.time() + (PLAN_WAIT if wait is None else wait)
    while time.time() < end:
        a = read_state(af)
        if a and a.get("id") == pid:
            ans = a
            break
        if not os.path.isfile(pf):                            # 터미널을 닫았거나 작업대가 치웠다
            break
        time.sleep(tick)
    for x in (pf, af):
        try:
            os.remove(x)
        except OSError:
            pass
    d = (ans or {}).get("decision")
    _write_json(state_file, dict(prev, state="waiting" if d not in ("approve", "revise") else "working", at=time.time(),
                                 msg="" if d in ("approve", "revise") else "계획 — 터미널에서 정해 주세요", event="plan:" + str(d or "timeout")))
    # 승인은 훅으로 못 한다 — allow 를 돌려줘도 Claude Code 가 「Would you like to proceed?」 를 그대로 띄운다(12-15 실측, PreToolUse·PermissionRequest 둘 다).
    # 그래서 평소대로 넘기고, 작업대(Term.plan_answer)가 그 질문이 뜨면 「2. Yes, manually approve edits」 를 대신 누른다
    if d == "revise":
        dec = {"behavior": "deny", "message": "계획을 아직 승인하지 않았습니다. 아래 검토 메모대로 계획을 고친 뒤 다시 ExitPlanMode 로 보여 주세요.\n\n"
               + str(ans.get("feedback") or "")[:20000]}
    else:
        return ""
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": dec}}, ensure_ascii=False)


def _write_json(path, v):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(v, f, ensure_ascii=False)
    os.replace(tmp, path)


def new_id():
    return uuid.uuid4().hex[:12]


def _fwd(p):
    return str(p).replace("\\", "/")


def hook_command(state_file, state):
    """훅이 부를 명령 한 줄 — bash·cmd 어느 쪽으로 돌아도 같게 큰따옴표 + 슬래시 경로."""
    if getattr(sys, "frozen", False):                      # exe — 자기 자신을 --term-hook 으로
        head = '"%s" --term-hook' % _fwd(sys.executable)
    else:
        head = '"%s" "%s" --term-hook' % (_fwd(sys.executable), _fwd(os.path.abspath(__file__)))
    return '%s "%s" %s' % (head, _fwd(state_file), state)


def hook_settings(tid):
    """그 터미널용 settings 파일을 만들고 (settings 경로, 상태 파일 경로)."""
    os.makedirs(STATE_DIR, exist_ok=True)
    st = os.path.join(STATE_DIR, "%s.json" % tid)
    hooks = {ev: [{"hooks": [{"type": "command", "command": hook_command(st, s), "timeout": 10}]}] for ev, s in HOOK_EVENTS.items()}
    # 12-15 ③ 계획 검토 — 계획 모드를 끝내자고 물을 때(ExitPlanMode 의 허락 질문)만 불린다. 작업대가 계획을 보여 주고 승인·고쳐서 다시를 기다린다.
    # PreToolUse 의 allow 로는 「Would you like to proceed?」 가 그대로 남아(12-15 실측) 질문 자체에 답하는 PermissionRequest 를 쓴다
    hooks["PermissionRequest"] = [{"matcher": "ExitPlanMode", "hooks": [{"type": "command", "command": hook_command(st, "plan"), "timeout": PLAN_WAIT + 60}]}]
    sp = os.path.join(STATE_DIR, "%s-settings.json" % tid)
    with open(sp, "w", encoding="utf-8") as f:
        json.dump({"hooks": hooks, "permissions": {"allow": ["mcp__dnc"]}, "statusLine": {"type": "command", "command": hook_command(LIMITS, "status")}}, f, ensure_ascii=False)   # 12-15 ④-1 D&C 도구는 읽기만이라 묻지 않게
    return sp, st


def hook_main(args):
    """claude 훅이 부른다: <상태 파일> <상태> — 표준 입력(훅 JSON)에서 세션 id·알림 글을 읽어 상태 파일에 쓴다. 늘 0 으로 끝(claude 를 막지 않게)."""
    try:
        path, state = args[0], args[1]
        if state == "status":                                # ⑪ 상태 줄 — 한도만 남기고 사용자의 원래 상태 줄을 그대로 낸다
            import usagemeter
            raw, b = b"", b"1"
            while b:
                b = os.read(0, 1 << 16)
                raw += b
            os.write(1, usagemeter.status_main(path, raw))
            return 0
        try:                                                 # 창 모드 exe 는 sys.stdin 이 None — 그때는 fd 0 을 바로 읽는다
            raw = sys.stdin.read() if sys.stdin else os.read(0, 1 << 20).decode("utf-8", "replace")
            data = json.loads(raw or "{}")
            data = data if isinstance(data, dict) else {}
        except Exception:                                    # noqa: BLE001 — 못 읽어도 상태는 쓴다
            data = {}
        if state == "plan":                                  # ③ 계획 검토 — 답을 기다렸다가 JSON 으로 돌려준다
            out = plan_hook(path, data)
            if out:                                          # Claude Code 는 UTF-8 로 읽는다(윈도 콘솔 cp949 말고) · 창 모드 exe 는 stdout 이 없어 fd 1
                os.write(1, out.encode("utf-8"))
            return 0
        v = {"state": state, "at": time.time(), "session_id": str(data.get("session_id") or ""),
             "msg": str(data.get("message") or "")[:200], "event": str(data.get("hook_event_name") or "")}
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(v, f, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:                                        # noqa: BLE001
        pass
    return 0


def read_state(path):
    try:
        with open(path, encoding="utf-8") as f:
            v = json.load(f)
        return v if isinstance(v, dict) else None
    except (OSError, ValueError):
        return None


class Term:
    def __init__(self, cwd, argv, title, cols=100, rows=30, root="", tid="", state_file=""):
        self.id = tid or new_id()
        self.state_file = state_file                          # claude 터미널이면 훅 상태 파일
        self.cwd, self.argv, self.title, self.root = cwd, argv, title, root
        self.auto = title                                     # 처음 이름 — 이름을 비우면 이것으로 돌아간다
        self.cols, self.rows = max(20, int(cols or 100)), max(5, int(rows or 30))
        self.created = self.seen = time.time()
        self.alive, self.code = True, None
        self.buf, self.buflen = [], 0
        self.subs = []
        self.lock = threading.Lock()
        self.proc = self.fd = self.pid = None
        self._spawn()
        threading.Thread(target=self._read_loop, daemon=True, name="term-" + self.id).start()

    # --- 띄우기·읽기 -------------------------------------------------
    def _spawn(self):
        if IS_WIN:
            # 12-23 허브가 메신저를 「새 프로세스 그룹」 으로 띄우면 Ctrl+C 무시가 자식에게 물려져, 터미널에서 ^C 로 프로그램이 안 멈췄다 — 열기 전에 지운다
            ctypes.windll.kernel32.SetConsoleCtrlHandler(None, False)
            self.proc = PtyProcess.spawn(self.argv, cwd=self.cwd, env=_env(), dimensions=(self.rows, self.cols))
            self.pid = self.proc.pid
            return
        pid, fd = pty.fork()
        if pid == 0:                                       # 자식
            try:
                os.chdir(self.cwd)
                os.execvpe(self.argv[0], self.argv, _env())
            finally:
                os._exit(127)
        self.pid, self.fd = pid, fd
        self._winsize()

    def _winsize(self):
        if IS_WIN:
            self.proc.setwinsize(self.rows, self.cols)
        else:
            fcntl.ioctl(self.fd, termios.TIOCSWINSZ, struct.pack("HHHH", self.rows, self.cols, 0, 0))

    def _read_once(self):
        if IS_WIN:
            try:
                return self.proc.read(8192)
            except EOFError:
                return None
        r, _, _ = select.select([self.fd], [], [], 1.0)
        if not r:
            return ""
        try:
            data = os.read(self.fd, 8192)
        except OSError:
            return None
        return data.decode("utf-8", "replace") if data else None

    def _read_loop(self):
        while True:
            try:
                s = self._read_once()
            except Exception:                              # noqa: BLE001 — PTY 가 어떤 식으로 깨져도 끝난 걸로
                s = None
            if s is None:
                break
            if s:
                self._out("o" + s, s)
        self.alive = False
        self.code = self._exitcode()
        note = "\r\n\x1b[2m[끝났습니다%s — 닫거나 새 터미널을 여세요]\x1b[0m\r\n" % ("" if self.code in (None, 0) else " · 코드 %s" % self.code)
        self._out("o" + note, note)
        self._out("x%s" % ("" if self.code is None else self.code), "")
        self.seen = time.time()

    def _exitcode(self):
        try:
            if IS_WIN:
                return self.proc.exitstatus
            _, st = os.waitpid(self.pid, 0)
            return os.waitstatus_to_exitcode(st) if hasattr(os, "waitstatus_to_exitcode") else st
        except Exception:                                  # noqa: BLE001
            return None

    def _out(self, msg, text):
        with self.lock:
            if text:
                self.buf.append(text)
                self.buflen += len(text)
                while self.buflen > BUF_MAX and len(self.buf) > 1:
                    self.buflen -= len(self.buf.pop(0))
            subs = list(self.subs)
        for send in subs:
            try:
                send(msg)
            except Exception:                              # noqa: BLE001 — 끊긴 화면은 뺀다
                self.detach(send)

    # --- 화면 붙이기 ---------------------------------------------------
    def attach(self, send):
        with self.lock:
            replay = "".join(self.buf)
            self.subs.append(send)
            self.seen = time.time()
        if replay:
            send("o" + replay)
        if not self.alive:
            send("x%s" % ("" if self.code is None else self.code))

    def detach(self, send):
        with self.lock:
            if send in self.subs:
                self.subs.remove(send)
            self.seen = time.time()

    # --- 입력·크기·끄기 -------------------------------------------------
    def write(self, s):
        if not self.alive or not s:
            return
        if self.state_file and "\r" in s:                    # 사람이 답했으면(Enter) 「답 기다림」 을 풀어 둔다 — 다음 훅이 바로잡는다
            st = read_state(self.state_file)
            if st and st.get("state") == "waiting":
                self._set_state(dict(st, state="working", at=time.time(), event="input"))
        if IS_WIN:
            self.proc.write(s)
        else:
            os.write(self.fd, s.encode("utf-8"))

    def resize(self, cols, rows):
        try:
            c, r = max(20, min(500, int(cols))), max(5, min(200, int(rows)))
        except (TypeError, ValueError):
            return
        if (c, r) == (self.cols, self.rows) or not self.alive:
            return
        self.cols, self.rows = c, r
        try:
            self._winsize()
        except Exception:                                  # noqa: BLE001
            pass

    def _set_state(self, v):
        try:
            tmp = self.state_file + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(v, f, ensure_ascii=False)
            os.replace(tmp, self.state_file)
        except OSError:
            pass

    def claude(self):
        """claude 터미널이면 {state: idle|working|waiting|done, at, msg, session_id} — 끝난 터미널은 exited."""
        if not self.state_file:
            return None
        st = read_state(self.state_file) or {"state": "starting", "at": self.created}
        if not self.alive:
            st = dict(st, state="exited")
        v = {k: st.get(k) for k in ("state", "at", "msg", "session_id")}
        pl = read_state(plan_paths(self.state_file)[0]) if self.alive else None
        if pl and pl.get("id"):
            v["plan"] = {"id": pl["id"], "at": pl.get("at"), "len": len(str(pl.get("plan") or ""))}
        return v

    def plan(self):
        """③ 기다리는 계획 {id, plan, at} 또는 None."""
        return read_state(plan_paths(self.state_file)[0]) if self.state_file else None

    def plan_answer(self, pid, decision, feedback=""):
        if decision not in ("approve", "revise", "terminal"):
            raise ValueError("모르는 답입니다")
        pl = self.plan()
        if not pl or pl.get("id") != pid:
            raise ValueError("그 계획은 이미 끝났습니다")
        _write_json(plan_paths(self.state_file)[1], {"id": pid, "decision": decision, "feedback": str(feedback or "")[:20000], "at": time.time()})
        if decision == "approve":
            threading.Thread(target=self._press_plan_yes, daemon=True, name="plan-yes").start()
        return {"ok": True}

    def _tail(self, n=8000):
        with self.lock:
            return "".join(self.buf)[-n:]

    def _press_plan_yes(self, wait=25):
        """③ 승인 — 계획 질문(훅이 도는 동안 이미 그려져 있다)에서 「2. Yes, manually approve edits」(편집마다 묻기) 를 고른다. 질문이 안 보이면 아무것도 안 함."""
        end = time.time() + wait
        while time.time() < end and self.alive:
            flat = re.sub(r"\x1b\[[0-9;?<>]*[A-Za-z~]|\x1b\][^\x07\x1b]*(\x07|\x1b\\)|\s", "", self._tail())
            if "proceed?" in flat and "manuallyapproveedits" in flat:
                time.sleep(0.4)                              # 질문 그리기가 끝나 키를 받을 때까지 잠깐
                self.write("2")
                return True
            time.sleep(0.3)
        return False

    def kill(self):
        for p in (self.state_file, self.state_file.replace(".json", "-settings.json") if self.state_file else "") + (plan_paths(self.state_file) if self.state_file else ()):
            if p:
                try:
                    os.remove(p)
                except OSError:
                    pass
        try:
            if IS_WIN:
                if self.proc.isalive():
                    self.proc.terminate(force=True)
            else:
                os.kill(self.pid, signal.SIGHUP)
                try:
                    os.close(self.fd)
                except OSError:
                    pass
        except Exception:                                  # noqa: BLE001
            pass
        self.alive = False

    def info(self):
        return {"id": self.id, "title": self.title, "cwd": self.cwd, "root": self.root, "alive": self.alive, "code": self.code,
                "created": int(self.created), "watching": len(self.subs), "claude": self.claude(), "ai": bool(self.state_file)}


class Manager:
    def __init__(self):
        self.terms = {}
        self.lock = threading.Lock()
        threading.Thread(target=self._reap, daemon=True, name="term-reap").start()

    def open(self, cwd, argv, title, cols, rows, root="", tid="", state_file=""):
        if not HAVE:
            raise ValueError(WHY)
        with self.lock:
            live = [t for t in self.terms.values() if t.alive]
            if len(live) >= MAX_TERMS:
                raise ValueError("터미널은 한 번에 %d개까지입니다 — 안 쓰는 것을 닫아 주세요" % MAX_TERMS)
        try:
            t = Term(cwd, argv, title, cols, rows, root, tid, state_file)
        except Exception as e:                             # noqa: BLE001
            raise ValueError("터미널을 열지 못했습니다: %s" % e)
        with self.lock:
            self.terms[t.id] = t
        return t

    def get(self, tid):
        return self.terms.get(str(tid or ""))

    def rename(self, tid, title):
        """탭 이름 바꾸기 — 비우면 처음 이름으로."""
        t = self.get(tid)
        if not t:
            raise ValueError("그 터미널이 없습니다")
        t.title = re.sub(r"[\x00-\x1f\x7f\s]+", " ", str(title or "")).strip()[:40].strip() or t.auto
        return t.info()

    def close(self, tid):
        t = self.terms.pop(str(tid or ""), None)
        if t:
            t.kill()
        return {"ok": True}

    def close_all(self):
        for tid in list(self.terms):
            self.close(tid)

    def list(self):
        return sorted((t.info() for t in self.terms.values()), key=lambda x: x["created"])

    def _reap(self):
        while True:
            time.sleep(60)
            now = time.time()
            for t in list(self.terms.values()):
                if t.subs:
                    continue
                if (t.alive and now - t.seen > KEEP_SEC) or (not t.alive and now - t.seen > DEAD_KEEP):
                    self.close(t.id)


# ------------------------------------------------------------------ WebSocket (RFC 6455, 서버 쪽 최소한)

_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def ws_handshake(h, protocol):
    """BaseHTTPRequestHandler 에서 101 로 넘어간다. 화면이 보낸 하위 프로토콜(토큰 실은 것)을 그대로 돌려준다."""
    key = h.headers.get("Sec-WebSocket-Key", "")
    acc = base64.b64encode(hashlib.sha1((key + _GUID).encode("ascii")).digest()).decode("ascii")
    h.wfile.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                   "Sec-WebSocket-Accept: %s\r\nSec-WebSocket-Protocol: %s\r\n\r\n" % (acc, protocol)).encode("ascii"))
    h.wfile.flush()
    h.close_connection = True


def _frame(op, data):
    n = len(data)
    if n < 126:
        head = struct.pack("!BB", 0x80 | op, n)
    elif n < 65536:
        head = struct.pack("!BBH", 0x80 | op, 126, n)
    else:
        head = struct.pack("!BBQ", 0x80 | op, 127, n)
    return head + data


def _read_exact(f, n):
    out = b""
    while len(out) < n:
        chunk = f.read(n - len(out))
        if not chunk:
            raise EOFError
        out += chunk
    return out


def _read_frame(f):
    b1, b2 = _read_exact(f, 2)
    fin, op, masked, n = b1 & 0x80, b1 & 0x0F, b2 & 0x80, b2 & 0x7F
    if n == 126:
        n = struct.unpack("!H", _read_exact(f, 2))[0]
    elif n == 127:
        n = struct.unpack("!Q", _read_exact(f, 8))[0]
    if n > WS_MAX:
        raise EOFError
    mask = _read_exact(f, 4) if masked else b""
    data = _read_exact(f, n)
    if masked:
        data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
    return bool(fin), op, data


def ws_serve(h, t):
    """연결 하나를 터미널 t 에 붙여 끊길 때까지 돈다(요청 스레드 안에서)."""
    wlock = threading.Lock()

    def send(msg, op=0x1):
        data = msg.encode("utf-8") if isinstance(msg, str) else msg
        with wlock:
            h.wfile.write(_frame(op, data))
            h.wfile.flush()

    t.attach(send)
    parts, first_op = [], 0
    try:
        while True:
            fin, op, data = _read_frame(h.rfile)
            if op == 0x8:                                 # 닫기
                break
            if op == 0x9:                                 # 핑 → 퐁
                send(data, 0xA)
                continue
            if op == 0xA:
                continue
            if op in (0x1, 0x2):
                parts, first_op = [data], op
            elif op == 0x0:
                parts.append(data)
            if not fin:
                continue
            msg = b"".join(parts).decode("utf-8", "replace")
            parts = []
            if msg[:1] == "i":
                t.write(msg[1:])
            elif msg[:1] == "r":
                try:
                    j = json.loads(msg[1:])
                    t.resize(j.get("cols"), j.get("rows"))
                except ValueError:
                    pass
    except (EOFError, OSError, ValueError):
        pass
    finally:
        t.detach(send)
        try:
            send(b"", 0x8)
        except OSError:
            pass


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "--term-hook":   # claude 훅(소스로 돌 때)
    sys.exit(hook_main(sys.argv[2:]))
