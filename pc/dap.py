"""Ⓘ4 디버거 — 작업대 화면 ↔ debugpy(DAP) 다리.

프로그램은 작업대 터미널에서 `python -m debugpy --listen 127.0.0.1:포트 --wait-for-client 파일` 로 뜬다
(출력·입력은 터미널 그대로). 여기는 그 포트에 TCP 로 붙어 DAP 메시지(Content-Length 머리)를 WebSocket 글 프레임으로 옮긴다.
아무 포트에나 붙는 통로가 되지 않게, 이 서버가 나눠 준 포트(10분 안)에만 붙는다.
"""
import os
import shutil
import socket
import subprocess
import sys
import threading
import time

import term

IS_WIN = os.name == "nt"
_NOWIN = 0x08000000 if IS_WIN else 0
MSG_MAX = 16 * 1024 * 1024
_LOCK = threading.Lock()
_PORTS = {}                       # 포트 → 나눠 준 시각
_OK = {"t": 0, "v": None}


def py_exe():
    return shutil.which("python") or shutil.which("python3") or shutil.which("py") or sys.executable


def debugpy_ok():
    """이 PC 의 python 에 debugpy 가 있나 — 1분 동안 기억."""
    if time.time() - _OK["t"] < 60 and _OK["v"] is not None:
        return _OK["v"]
    try:
        r = subprocess.run([py_exe(), "-c", "import debugpy"], capture_output=True, timeout=20, creationflags=_NOWIN)
        v = r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        v = False
    _OK.update(t=time.time(), v=v)
    return v


def install_cmd():
    """「debugpy 설치」 — pip --user (MIT, 무료)."""
    _OK["t"] = 0
    return [py_exe(), "-m", "pip", "install", "--user", "debugpy"], "debugpy"


def new_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    with _LOCK:
        for k in [k for k, t in _PORTS.items() if time.time() - t > 600]:
            _PORTS.pop(k, None)
        _PORTS[port] = time.time()
    return port


def launch_cmd(port, path, args="", mod=""):
    """터미널에 넣을 명령 한 줄 — 셸(PowerShell·bash) 모두에서 그대로 도는 꼴로. mod 가 있으면 파일 대신 python -m mod."""
    exe = "python" if shutil.which("python") else ("python3" if shutil.which("python3") else "py")
    if '"' in path or "\n" in path:
        raise ValueError("파일 이름이 이상합니다")
    args = str(args or "").replace("\n", " ").strip()
    return '%s -m debugpy --listen 127.0.0.1:%d --wait-for-client %s%s' % (exe, port, "-m " + mod if mod else '"%s"' % path, (" " + args) if args else "")


class Session:
    """debugpy 하나에 붙은 TCP 연결 — 프로그램이 뜰 때까지 20초 기다린다."""

    def __init__(self, port):
        with _LOCK:
            t = _PORTS.get(port)
        if not t or time.time() - t > 600:
            raise ValueError("이 서버가 나눠 준 디버그 포트가 아닙니다")
        self.port, self.sock, err = port, None, None
        end = time.time() + 20
        while time.time() < end:
            try:
                self.sock = socket.create_connection(("127.0.0.1", port), timeout=2)
                break
            except OSError as e:
                err = e
                time.sleep(0.3)
        if not self.sock:
            raise ValueError("디버그할 프로그램이 뜨지 않았습니다(20초) — 터미널을 보세요: %s" % err)
        self.conn = self.sock
        self.conn.settimeout(None)
        self.f = self.conn.makefile("rb")
        self.wlock = threading.Lock()

    def write(self, text):
        data = text.encode("utf-8")
        with self.wlock:
            self.conn.sendall(b"Content-Length: %d\r\n\r\n" % len(data) + data)

    def read_loop(self, send):
        f = self.f
        try:
            while True:
                n = None
                while True:
                    line = f.readline()
                    if not line:
                        return
                    line = line.strip()
                    if not line:
                        break
                    k, _, v = line.partition(b":")
                    if k.strip().lower() == b"content-length":
                        n = int(v.strip())
                if n is None or n < 0 or n > MSG_MAX:
                    return
                body = f.read(n)
                if len(body) < n:
                    return
                send(body.decode("utf-8", "replace"))
        except (OSError, ValueError):
            return

    def close(self):
        with _LOCK:
            _PORTS.pop(self.port, None)
        for c in (self.f, self.conn):
            try:
                c.close()
            except OSError:
                pass


def ws_serve(h, sess):
    """연결 하나를 debugpy 하나에 붙여 끊길 때까지(요청 스레드 안에서) — lsp.ws_serve 와 같은 꼴."""
    wlock = threading.Lock()

    def send(msg, op=0x1):
        data = msg.encode("utf-8") if isinstance(msg, str) else msg
        with wlock:
            h.wfile.write(term._frame(op, data))
            h.wfile.flush()

    def pump():
        sess.read_loop(send)
        try:
            send(b"", 0x8)
        except OSError:
            pass

    threading.Thread(target=pump, daemon=True, name="dap-pump").start()
    parts = []
    try:
        while True:
            fin, op, data = term._read_frame(h.rfile)
            if op == 0x8:
                break
            if op == 0x9:
                send(data, 0xA)
                continue
            if op == 0xA:
                continue
            if op in (0x1, 0x2):
                parts = [data]
            elif op == 0x0:
                parts.append(data)
            if not fin:
                continue
            msg = b"".join(parts).decode("utf-8", "replace")
            parts = []
            if msg:
                sess.write(msg)
    except (EOFError, OSError, ValueError):
        pass
    finally:
        sess.close()
        try:
            send(b"", 0x8)
        except OSError:
            pass
