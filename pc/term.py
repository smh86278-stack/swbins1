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
import hashlib
import json
import os
import shutil
import struct
import threading
import time
import uuid

IS_WIN = os.name == "nt"
MAX_TERMS = 8
KEEP_SEC = 30 * 60                       # 아무도 안 보고 있으면 이만큼 뒤에 끈다
DEAD_KEEP = 10 * 60                      # 끝난 터미널은 화면이 안 붙어 있으면 이만큼 뒤 목록에서 뺀다
BUF_MAX = 256 * 1024                     # 다시 붙을 때 보여 줄 화면(글자 수)
WS_MAX = 1024 * 1024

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


class Term:
    def __init__(self, cwd, argv, title, cols=100, rows=30, root=""):
        self.id = uuid.uuid4().hex[:12]
        self.cwd, self.argv, self.title, self.root = cwd, argv, title, root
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

    def kill(self):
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
                "created": int(self.created), "watching": len(self.subs)}


class Manager:
    def __init__(self):
        self.terms = {}
        self.lock = threading.Lock()
        threading.Thread(target=self._reap, daemon=True, name="term-reap").start()

    def open(self, cwd, argv, title, cols, rows, root=""):
        if not HAVE:
            raise ValueError(WHY)
        with self.lock:
            live = [t for t in self.terms.values() if t.alive]
            if len(live) >= MAX_TERMS:
                raise ValueError("터미널은 한 번에 %d개까지입니다 — 안 쓰는 것을 닫아 주세요" % MAX_TERMS)
        try:
            t = Term(cwd, argv, title, cols, rows, root)
        except Exception as e:                             # noqa: BLE001
            raise ValueError("터미널을 열지 못했습니다: %s" % e)
        with self.lock:
            self.terms[t.id] = t
        return t

    def get(self, tid):
        return self.terms.get(str(tid or ""))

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
