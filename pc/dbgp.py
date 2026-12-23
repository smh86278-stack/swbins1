"""Ⓘ6 PHP 디버거 — 작업대 화면(DAP) ↔ Xdebug(DBGp) 통역.

Xdebug 는 IDE 쪽으로 「거꾸로」 붙는다. 그래서 /api/ide/debug 때 이 서버가 나눠 준 포트를 먼저 열어 두고(listen),
작업대 터미널에서 `php -d zend_extension=… -d xdebug.mode=debug -d xdebug.client_port=포트 파일.php` 로 띄우면
Xdebug 가 그 포트로 붙는다(php.ini 는 건드리지 않는다). 화면의 디버그 칸은 Python(debugpy)과 같은 DAP 를 쓰고,
여기서 DAP 요청을 DBGp 명령으로, DBGp 응답을 DAP 응답·이벤트로 바꾼다 — dap.Session 과 같은 꼴(write · read_loop · close).

Xdebug 는 도는 동안엔 명령을 읽지 않는다 → 도는 동안 바꾼 중단점은 다음에 멈출 때 건다, 「잠깐 멈추기」는 못 한다.
Xdebug 받기: 윈도에서 이 PC 의 php 판·TS/NTS·컴파일러에 맞는 DLL 을 xdebug.org 에서 받아 LOCALDATA/xdebug 에 둔다(사람이 확인 창에서 고른 뒤).
"""
import base64
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

import dap

IS_WIN = os.name == "nt"
_NOWIN = 0x08000000 if IS_WIN else 0
_LOCK = threading.Lock()
_LISTEN = {}                      # 포트 → (소켓, 연 시각)
_INFO = {"t": 0, "v": None}
DIR = ""                          # chat.py 가 LOCALDATA/xdebug 로 채운다
NS = "{urn:debugger_protocol_v1}"
XNS = "{https://xdebug.org/dbgp/xdebug}"


def php_exe():
    return shutil.which("php")


def php_info():
    """{php, ver '8.3', ts, arch, vs, loaded(이미 ini 로 켜짐), dll(받아 둔 것)} — 1분 기억. php 가 없으면 None."""
    if time.time() - _INFO["t"] < 60 and _INFO["v"] is not None:
        return _INFO["v"] or None
    exe, v = php_exe(), False
    if exe:
        try:
            r = subprocess.run([exe, "-r", 'echo PHP_MAJOR_VERSION.".".PHP_MINOR_VERSION," ",PHP_ZTS?"ts":"nts"," ",PHP_INT_SIZE*8,"\\n";'
                                ' echo extension_loaded("xdebug")?"1":"0","\\n"; ob_start(); phpinfo(INFO_GENERAL); $i=ob_get_clean();'
                                ' echo preg_match("/Compiler => Visual C\\+\\+ (\\d{4})/",$i,$m)?$m[1]:"","\\n";'],
                               capture_output=True, timeout=20, creationflags=_NOWIN)
            ln = r.stdout.decode("utf-8", "replace").splitlines() + ["", "", ""]
            ver, ts, bits = (ln[0].split() + ["", "", ""])[:3]
            vs = {"2019": "vs16", "2022": "vs17", "2017": "vs15"}.get(ln[2].strip(), "vs16" if ver < "8.4" else "vs17")
            v = {"php": exe, "ver": ver, "ts": ts, "arch": "x86_64" if bits == "64" else "x86", "vs": vs, "loaded": ln[1].strip() == "1"}
            v["dll"] = _dll(v)
        except (OSError, subprocess.SubprocessError, IndexError):
            v = False
    _INFO.update(t=time.time(), v=v)
    return v or None


def _dll(v):
    if not DIR or not os.path.isdir(DIR):
        return ""
    pat = re.compile(r"^php_xdebug-[\d.]+-%s-%s-%s-%s\.dll$" % (re.escape(v["ver"]), v["ts"], v["vs"], v["arch"]))
    got = sorted((f for f in os.listdir(DIR) if pat.match(f)), key=lambda f: [int(x) for x in f.split("-")[1].split(".") if x.isdigit()])
    return os.path.join(DIR, got[-1]) if got else ""


def need():
    """디버그 전에 모자란 것 — None 이면 됨. 아니면 {need, msg, can_get}."""
    v = php_info()
    if not v:
        return {"need": "php", "msg": "php 를 찾지 못했습니다(PATH)", "can_get": False}
    if v["loaded"] or v["dll"]:
        return None
    if not IS_WIN:
        return {"need": "xdebug", "msg": "Xdebug 가 없습니다 — 터미널에서 「pecl install xdebug」 뒤 다시 시작하세요", "can_get": False}
    return {"need": "xdebug", "can_get": True,
            "msg": "PHP 디버거 Xdebug(무료)가 이 PC 에 없습니다.\nxdebug.org 에서 PHP %s %s %s %s 용 DLL 하나를 받아 작업대 데이터 폴더에 둘까요?\n(php.ini 는 건드리지 않고, 디버그할 때만 씁니다)"
                   % (v["ver"], v["ts"].upper(), v["vs"], v["arch"])}


def download():
    """xdebug.org 받기 쪽에서 이 php 에 맞는 가장 새 DLL 을 받아 확인까지 — 받은 경로."""
    try:
        return _download()
    except (OSError, subprocess.SubprocessError) as e:
        raise ValueError("Xdebug 를 받지 못했습니다: %s" % e)


def _download():
    v = php_info()
    if not v or not IS_WIN:
        raise ValueError("윈도 php 에서만 받습니다")
    req = lambda u: urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (D&C)"}), timeout=60).read()
    page = req("https://xdebug.org/download").decode("utf-8", "replace")
    pat = r"php_xdebug-[\d.]+-%s-%s-%s-%s\.dll" % (re.escape(v["ver"]), v["ts"], v["vs"], v["arch"])
    names = re.findall(r"/files/(%s)" % pat, page)
    if not names:
        raise ValueError("xdebug.org 에 이 PHP(%s %s %s %s) 용 파일이 없습니다" % (v["ver"], v["ts"], v["vs"], v["arch"]))
    name = sorted(set(names), key=lambda f: [int(x) for x in f.split("-")[1].split(".") if x.isdigit()])[-1]
    data = req("https://xdebug.org/files/" + name)
    if data[:2] != b"MZ" or len(data) < 50000:
        raise ValueError("받은 파일이 DLL 이 아닙니다")
    os.makedirs(DIR, exist_ok=True)
    path = os.path.join(DIR, name)
    with open(path + ".part", "wb") as f:
        f.write(data)
    os.replace(path + ".part", path)
    r = subprocess.run([v["php"], "-d", "zend_extension=" + path, "-m"], capture_output=True, timeout=30, creationflags=_NOWIN)
    if b"Xdebug" not in r.stdout:
        os.remove(path)
        raise ValueError("받은 Xdebug 를 php 가 읽지 못했습니다: " + r.stderr.decode("utf-8", "replace")[-300:])
    _INFO["t"] = 0
    return path


def listen():
    """디버그 하나의 포트를 열어 둔다(Xdebug 가 붙어 올 곳) — dap.new_port 로 받은 번호."""
    port = dap.new_port()
    s = socket.socket()
    s.bind(("127.0.0.1", port))
    s.listen(1)
    with _LOCK:
        for k in [k for k, (so, t) in _LISTEN.items() if time.time() - t > 600]:
            try:
                _LISTEN.pop(k)[0].close()
            except OSError:
                pass
        _LISTEN[port] = (s, time.time())
    return port


def has(port):
    with _LOCK:
        return port in _LISTEN


def launch_cmd(port, path, args=""):
    v = php_info() or {}
    if '"' in path or "\n" in path:
        raise ValueError("파일 이름이 이상합니다")
    ext = "" if v.get("loaded") else '-d zend_extension="%s" ' % v.get("dll", "")
    args = str(args or "").replace("\n", " ").strip()
    return ('php %s-d xdebug.mode=debug -d xdebug.start_with_request=yes -d xdebug.client_host=127.0.0.1 -d xdebug.client_port=%d '
            '-d xdebug.log_level=0 "%s"%s' % (ext, port, path, (" " + args) if args else ""))


def _uri(path):
    p = os.path.abspath(path).replace("\\", "/")
    return "file:///" + urllib.parse.quote(p.lstrip("/"), safe="/:")


def _path(uri):
    u = urllib.parse.unquote(str(uri or ""))
    if u.startswith("file://"):
        u = u[7:]
        if IS_WIN and re.match(r"^/[A-Za-z]:", u):
            u = u[1:]
    return os.path.normpath(u) if u else ""


# ---- Ⓘ7 경로 맞추기 — 도커·원격 서버의 경로(/var/www/html) ↔ 이 PC 폴더. maps = [(서버 경로, 이 PC 경로)]
def _rpath(uri):
    u = urllib.parse.unquote(str(uri or ""))
    return u[7:] if u.startswith("file://") else u


def _under(p, base, win):
    a, b = (p.lower(), base.lower()) if win else (p, base)
    b = b.rstrip("/\\")
    return a == b or (a.startswith(b) and a[len(b)] in "/\\")


def to_remote(path, maps=None):
    lp = os.path.abspath(path)
    for r, l in maps or []:
        l = os.path.abspath(l)
        if _under(lp, l, IS_WIN):
            rest = lp[len(l.rstrip("/\\")):].replace("\\", "/").lstrip("/")
            rp = r.rstrip("/") + ("/" + rest if rest else "")
            if not rp.startswith("/"):
                rp = "/" + rp                   # C:/x → /C:/x
            return "file://" + urllib.parse.quote(rp, safe="/:")
    return _uri(path)


def to_local(uri, maps=None):
    rp = _rpath(uri)
    for r, l in maps or []:
        r2 = r if r.startswith("/") else "/" + r
        if _under(rp, r2, bool(re.match(r"^/[A-Za-z]:", r2))):
            rest = rp[len(r2.rstrip("/")):].lstrip("/")
            return os.path.normpath(os.path.join(l, *rest.split("/"))) if rest else os.path.normpath(l)
    return _path(uri)


def guess_map(remote, root, limit=30000):
    """서버 파일 경로 하나와 작업 폴더로 짝을 추측 — 이름이 같은 파일 중 뒤쪽 폴더가 가장 많이 맞는 것."""
    parts = [x for x in _rpath(remote).replace("\\", "/").split("/") if x]
    if not parts or not os.path.isdir(root):
        return None
    name, best, n = parts[-1], None, 0
    for d, dirs, fs in os.walk(root):
        dirs[:] = [x for x in dirs if x not in (".git", "node_modules", ".idea", ".venv", "__pycache__")]
        n += len(fs)
        if n > limit:
            break
        if name not in fs:
            continue
        lp = os.path.relpath(os.path.join(d, name), root).replace("\\", "/").split("/")
        k = 0
        while k < min(len(lp), len(parts)) and lp[-1 - k] == parts[-1 - k]:
            k += 1
        if not best or k > best[0]:
            best = (k, lp)
    if not best:
        return None
    k, lp = best
    rbase = "/" + "/".join(parts[:len(parts) - k])
    lbase = os.path.normpath(os.path.join(root, *lp[:len(lp) - k])) if len(lp) > k else os.path.normpath(root)
    return {"remote": rbase, "local": lbase}


def _b64(s):
    return base64.b64encode(str(s).encode("utf-8")).decode("ascii")


class Session:
    """Xdebug 연결 하나 — 붙어 올 때까지 20초 기다린다. write(DAP 글) · read_loop(send) · close."""

    def __init__(self, port=None, conn=None):
        if conn is not None:                  # 웹 요청 — WEB 이 받은 연결(화면이 나중에 넘겨받는다)
            self.port, self.lsock, self.conn = None, None, conn
        else:
            with _LOCK:
                it = _LISTEN.get(port)
            if not it:
                raise ValueError("이 서버가 연 PHP 디버그 포트가 아닙니다")
            self.port, self.lsock = port, it[0]
            self.lsock.settimeout(20)
            try:
                self.conn, _ = self.lsock.accept()
            except OSError:
                raise ValueError("PHP 가 디버거에 붙지 않았습니다(20초) — 터미널을 보세요")
        self.conn.settimeout(None)
        self.reading, self.done = False, threading.Event()
        self.on_park, self.parked, self.adopted = None, None, False
        self.wlock, self.tid, self.wait = threading.Lock(), 0, {}
        self.send_ok, self.init_ok = threading.Event(), threading.Event()
        self.send = None
        self.state, self.last = "starting", "run"
        self.bps = {}                 # 파일 경로 → [Xdebug 중단점 id]
        self.logs = {}                # (경로, 줄) → 남길 글 — 로그 중단점(멈추지 않고 적기만)
        self.bp_later = {}            # 도는 동안 바뀐 중단점 — 다음에 멈출 때
        self.exc, self.exc_ids, self.exc_later = [], [], None
        self.refs, self.frames, self.dseq = {}, {}, 0
        self.kids = {}                # (부모 ref, 이름) → fullname — 값 고치기(setVariable)
        self.maps = []                # Ⓘ7 경로 맞추기(웹 요청만)
        self.closed = False

    # ---- DBGp 보내기·받기
    def _cmd(self, name, args="", data=None, cb=None, timeout=15):
        with self.wlock:
            self.tid += 1
            tid = self.tid
            ev = threading.Event()
            self.wait[tid] = cb or ev
            line = "%s -i %d%s%s\0" % (name, tid, (" " + args) if args else "", (" -- " + _b64(data)) if data is not None else "")
            self.conn.sendall(line.encode("utf-8"))
        if cb:
            return None
        if not ev.wait(timeout):
            self.wait.pop(tid, None)
            raise ValueError("Xdebug 가 답하지 않습니다(%s)" % name)
        r = ev.result
        err = r.find(NS + "error")
        if err is not None:
            m = err.find(NS + "message")
            raise ValueError((m.text if m is not None and m.text else "Xdebug 오류 %s" % err.get("code")))
        return r

    def _packets(self):
        buf = b""
        while True:
            while b"\0" not in buf:
                d = self.conn.recv(65536)
                if not d:
                    return
                buf += d
            n, _, buf = buf.partition(b"\0")
            n = int(n or 0)
            while len(buf) < n + 1:
                d = self.conn.recv(max(65536, n + 1 - len(buf)))
                if not d:
                    return
                buf += d
            body, buf = buf[:n], buf[n + 1:]
            body = re.sub(rb'^(<\?xml[^>]*?encoding=")[^"]*"', rb'\1utf-8"', body, count=1)   # Xdebug 는 iso-8859-1 이라 적고 UTF-8 을 보낸다
            try:
                yield ET.fromstring(body)
            except ET.ParseError:
                continue

    def read_loop(self, send):
        if self.reading:                      # 웹 요청을 넘겨받을 때 — 이미 읽고 있으니 보낼 곳만 바꾸고 끝날 때까지 기다린다
            self.send = send
            self.send_ok.set()
            self.done.wait()
            return
        self.reading = True
        self.send = send
        self.send_ok.set()
        try:
            for x in self._packets():
                tag = x.tag.replace(NS, "")
                if tag == "init":
                    self.fileuri = x.get("fileuri")
                    self.init_ok.set()
                    continue
                if tag == "stream":
                    self._event("output", {"category": "stdout" if x.get("type") == "stdout" else "stderr", "output": base64.b64decode(x.text or "").decode("utf-8", "replace")})
                    continue
                if tag == "notify":
                    continue
                if tag != "response":
                    continue
                w = self.wait.pop(int(x.get("transaction_id") or 0), None)
                if isinstance(w, threading.Event):
                    w.result = x
                    w.set()
                elif w:                              # 멈춘 뒤 처리는 명령을 더 보내고 답을 기다리므로 읽는 스레드 밖에서
                    threading.Thread(target=self._cb, args=(w, x), daemon=True).start()
        except (OSError, ValueError):
            pass
        finally:
            for w in list(self.wait.values()):
                if isinstance(w, threading.Event):
                    w.result = ET.fromstring('<response xmlns="urn:debugger_protocol_v1"><error code="999"><message>연결이 끊겼습니다</message></error></response>')
                    w.set()
            self.wait.clear()
            self.done.set()
            WEB.forget(self)
            if not self.closed:
                self._event("exited", {"exitCode": 0})
                self._event("terminated", {})

    def _cb(self, w, x):
        try:
            w(x)
        except (OSError, ValueError) as e:
            self._event("output", {"category": "stderr", "output": "%s\n" % e})

    # ---- DAP 쪽
    def _out(self, obj):
        self.send_ok.wait(10)
        self.dseq += 1
        obj["seq"] = self.dseq
        try:
            self.send(json.dumps(obj, ensure_ascii=False))
        except (OSError, TypeError):
            pass

    def _event(self, name, body):
        self._out({"type": "event", "event": name, "body": body})

    def _reply(self, req, body=None, err=None):
        r = {"type": "response", "request_seq": req.get("seq"), "command": req.get("command"), "success": err is None}
        if err is not None:
            r["message"] = str(err)
        if body is not None:
            r["body"] = body
        self._out(r)

    def write(self, text):
        try:
            req = json.loads(text)
        except ValueError:
            return
        if req.get("type") != "request":
            return
        c, a = req.get("command"), req.get("arguments") or {}
        try:
            fn = getattr(self, "do_" + str(c), None)
            if not fn:
                return self._reply(req, err="PHP 디버거가 모르는 요청입니다: %s" % c)
            body = fn(a)
            if body is not False:
                self._reply(req, body if isinstance(body, dict) else {})
        except (ValueError, OSError) as e:
            self._reply(req, err=e)

    def do_initialize(self, a):
        return {"supportsConfigurationDoneRequest": True, "supportsConditionalBreakpoints": True, "supportsEvaluateForHovers": True, "supportsSetVariable": True,
                "exceptionBreakpointFilters": [{"filter": "uncaught", "label": "처리 안 된 예외·치명 오류", "default": False},
                                               {"filter": "raised", "label": "모든 예외", "default": False}]}

    def do_attach(self, a):
        if not self.init_ok.wait(20):
            raise ValueError("Xdebug 가 인사(init)를 보내지 않았습니다")
        for k, v in (("max_depth", 1), ("max_children", 200), ("max_data", 8192), ("resolved_breakpoints", 1), ("extended_properties", 0)):
            try:
                self._cmd("feature_set", "-n %s -v %s" % (k, v))
            except ValueError:
                pass
        if self.state != "stopped":
            self.state = "config"
        threading.Timer(0.05, lambda: self._event("initialized", {})).start()
        return {}

    do_launch = do_attach

    def _set_bps(self, path, items):
        key = os.path.normcase(os.path.normpath(path)) if path else ""
        self.logs = {k: v for k, v in self.logs.items() if k[0] != key}
        for i in self.bps.pop(path, []):
            try:
                self._cmd("breakpoint_remove", "-d %s" % i)
            except ValueError:
                pass
        ids, out = [], []
        for b in items:
            ln = int(b.get("line") or 0)
            cond = str(b.get("condition") or "").strip()
            hit = re.sub(r"\D", "", str(b.get("hitCondition") or ""))
            if b.get("logMessage"):
                self.logs[(key, ln)] = str(b["logMessage"])
            try:
                r = self._cmd("breakpoint_set", "-t %s -f %s -n %d%s" % ("conditional" if cond else "line", to_remote(path, self.maps), ln, " -h %s -o >=" % hit if hit else ""), cond if cond else None)
                ids.append(r.get("id"))
                out.append({"verified": r.get("resolved") != "unresolved", "line": ln})
            except ValueError as e:
                out.append({"verified": False, "line": ln, "message": str(e)})
        self.bps[path] = ids
        return out

    def do_setBreakpoints(self, a):
        path = (a.get("source") or {}).get("path") or ""
        items = a.get("breakpoints") or [{"line": n} for n in (a.get("lines") or [])]
        if self.state == "running":           # Xdebug 는 도는 동안 명령을 안 읽는다 — 다음에 멈출 때 건다
            self.bp_later[path] = items
            return {"breakpoints": [{"verified": True, "line": int(b.get("line") or 0)} for b in items]}
        return {"breakpoints": self._set_bps(path, items)}

    def _set_exc(self, filters):
        for i in self.exc_ids:
            try:
                self._cmd("breakpoint_remove", "-d %s" % i)
            except ValueError:
                pass
        self.exc_ids = []
        names = ["*"] if filters else []        # 던지는 곳에서 멈춘다 — Xdebug 는 잡힐지 모르고, 「처리 안 됨」 치명 오류 때는 이미 스택이 풀려 볼 것이 없다
        for n in names:
            try:
                self.exc_ids.append(self._cmd("breakpoint_set", '-t exception -x "%s"' % n).get("id"))
            except ValueError:
                pass

    def do_setExceptionBreakpoints(self, a):
        f = list(a.get("filters") or [])
        if self.state == "running":
            self.exc_later = f
        else:
            self._set_exc(f)
        return {}

    def do_configurationDone(self, a):
        if self.parked:                       # 넘겨받은 웹 요청 — 이미 멈춰 있다
            body, self.parked = self.parked, None
            threading.Timer(0.05, lambda: self._event("stopped", body)).start()
        else:
            self._go("run")
        return {}

    def _stopped(self, body):
        if self.on_park and not self.adopted:
            self.parked = body
            self.on_park(self)
        else:
            self._event("stopped", body)

    def _go(self, how):
        self.state, self.last, self.refs, self.frames, self.kids = "running", how, {}, {}, {}
        self._cmd(how, cb=self._after_go)

    def _after_go(self, x):
        st = x.get("status")
        if st == "break":
            self.state = "stopped"
            if self.bp_later:
                for p, items in list(self.bp_later.items()):
                    self._set_bps(p, items)
                self.bp_later = {}
            if self.exc_later is not None:
                self._set_exc(self.exc_later)
                self.exc_later = None
            m = x.find(XNS + "message")
            exc = m.get("exception") if m is not None else None
            if not exc and self.logs and self.last == "run" and self._logpoint(m):
                return self._go("run")
            if exc:
                self._stopped({"reason": "exception", "threadId": 1, "allThreadsStopped": True, "text": "%s: %s" % (exc, (m.text or "").strip())})
            else:
                self._stopped({"reason": "step" if self.last.startswith("step") else "breakpoint", "threadId": 1, "allThreadsStopped": True})
        elif st in ("stopping", "stopped"):
            self.state = "ended"
            try:
                self._cmd("stop", cb=lambda _x: None)
            except OSError:
                pass

    def _logpoint(self, m):
        """지금 멈춘 줄이 로그 중단점이면 글을 적고 True — {$식} 은 값으로."""
        f, ln = (m.get("filename"), m.get("lineno")) if m is not None else (None, None)
        if not f:
            st = self._cmd("stack_get", "-d 0").find(NS + "stack")
            f, ln = (st.get("filename"), st.get("lineno")) if st is not None else ("", 0)
        msg = self.logs.get((os.path.normcase(os.path.normpath(to_local(f, self.maps) or ".")), int(ln or 0)))
        if msg is None:
            return False

        def val(x):
            try:
                r = self.do_evaluate({"expression": x.group(1)})
                return json.loads(r["result"]) if r.get("type") == "string" else str(r["result"])
            except (ValueError, OSError) as e:
                return "<%s>" % e
        s = re.sub(r"\{([^{}]+)\}", val, msg)
        if self.on_park and not self.adopted:                 # 웹 요청 — 아직 화면이 안 붙었다
            WEB.logs = (WEB.logs + [time.strftime("%H:%M:%S ") + s])[-50:]
        else:
            self._event("output", {"category": "console", "output": s + "\n"})
        return True

    def do_threads(self, a):
        return {"threads": [{"id": 1, "name": "PHP"}]}

    def do_stackTrace(self, a):
        r = self._cmd("stack_get")
        out = []
        for s in r.findall(NS + "stack"):
            lv = int(s.get("level") or 0)
            p = to_local(s.get("filename"), self.maps)
            fid = lv + 1
            self.frames[fid] = lv
            out.append({"id": fid, "name": s.get("where") or "{main}", "line": int(s.get("lineno") or 0), "column": 1,
                        "source": {"path": p, "name": os.path.basename(p)} if p and not p.startswith("dbgp:") else {"name": s.get("filename")}})
        return {"stackFrames": out, "totalFrames": len(out)}

    def _ref(self, depth, ctx, full):
        for k, v in self.refs.items():          # 같은 것은 같은 번호 — 값을 고친 뒤 다시 읽어도 펼친 채로
            if v == (depth, ctx, full):
                return k
        n = len(self.refs) + 1
        self.refs[n] = (depth, ctx, full)
        return n

    def do_scopes(self, a):
        depth = self.frames.get(a.get("frameId"), 0)
        r = self._cmd("context_names", "-d %d" % depth)
        out = []
        for c in r.findall(NS + "context"):
            cid = int(c.get("id") or 0)
            name = {0: "지역 변수", 1: "전역(슈퍼글로벌)", 2: "상수"}.get(cid, c.get("name"))
            out.append({"name": name, "variablesReference": self._ref(depth, cid, None), "expensive": cid != 0})
        return {"scopes": out}

    def _val(self, p):
        t, cls = p.get("type") or "", p.get("classname")
        if p.get("children") == "1" or t in ("array", "object"):
            n = p.get("numchildren") or "0"
            return ("%s{%s}" % (cls, n) if t == "object" else "array(%s)" % n), t if t != "object" else cls or "object"
        raw = p.text or ""
        if p.get("encoding") == "base64":
            try:
                raw = base64.b64decode(raw).decode("utf-8", "replace")
            except ValueError:
                pass
        if t == "string":
            return json.dumps(raw, ensure_ascii=False), t
        if t == "null" or t == "uninitialized":
            return t, t
        return raw, t

    def _var(self, p, depth, ctx):
        val, t = self._val(p)
        full = p.get("fullname") or p.get("name")
        kids = p.get("children") == "1" and int(p.get("numchildren") or 0) > 0
        return {"name": p.get("name") or "?", "value": val, "type": t, "evaluateName": full,
                "variablesReference": self._ref(depth, ctx, full) if kids else 0}

    def do_variables(self, a):
        depth, ctx, full = self.refs.get(int(a.get("variablesReference") or 0), (0, 0, None))
        if full is None:
            r = self._cmd("context_get", "-d %d -c %d" % (depth, ctx))
            ps = r.findall(NS + "property")
        else:
            out = []
            for page in range(0, 10):
                r = self._cmd("property_get", '-d %d -c %d -p %d -n "%s"' % (depth, ctx, page, full.replace("\\", "\\\\").replace('"', '\\"')))
                top = r.find(NS + "property")
                if top is None:
                    break
                got = top.findall(NS + "property")
                out += got
                if len(out) >= int(top.get("numchildren") or 0) or not got:
                    break
            ps = out
        ref = int(a.get("variablesReference") or 0)
        out = [self._var(p, depth, ctx) for p in ps[:2000]]
        for v in out:
            self.kids[(ref, v["name"])] = v["evaluateName"]
        return {"variables": out}

    def do_setVariable(self, a):
        ref = int(a.get("variablesReference") or 0)
        depth, ctx, _full = self.refs.get(ref, (0, 0, None))
        full = self.kids.get((ref, str(a.get("name"))))
        if not full:
            raise ValueError("그 변수를 찾지 못했습니다 — 변수 칸을 다시 펼쳐 주세요")
        if ctx == 2:
            raise ValueError("상수는 바꿀 수 없습니다")
        val = str(a.get("value") or "")
        if not val.strip():
            raise ValueError('새 값을 적어 주세요 (PHP 식 — 예: 42 · "글" · [1, 2] · null)')
        q = full.replace("\\", "\\\\").replace('"', '\\"')
        r = self._cmd("property_set", '-d %d -c %d -n "%s"' % (depth, ctx, q), val)
        if r.get("success") == "0":
            raise ValueError("바꾸지 못했습니다 — PHP 식이 맞는지 보세요 (글은 따옴표로)")
        p = self._cmd("property_get", '-d %d -c %d -n "%s"' % (depth, ctx, q)).find(NS + "property")
        if p is None:
            return {"value": val}
        v = self._var(p, depth, ctx)
        return {"value": v["value"], "type": v["type"], "variablesReference": v["variablesReference"]}

    def do_evaluate(self, a):
        expr = str(a.get("expression") or "").strip()
        depth = self.frames.get(a.get("frameId"), 0)
        if a.get("context") == "hover" and re.match(r"^[A-Za-z_]\w*$", expr):
            expr = "$" + expr
        if re.match(r"^\$[A-Za-z_][\w\[\]'\"\->:$]*$", expr):
            try:
                r = self._cmd("property_get", '-d %d -n "%s"' % (depth, expr.replace("\\", "\\\\").replace('"', '\\"')))
                p = r.find(NS + "property")
                if p is not None:
                    v = self._var(p, depth, 0)
                    return {"result": v["value"], "type": v["type"], "variablesReference": v["variablesReference"]}
            except ValueError:
                if a.get("context") == "hover":
                    raise
        r = self._cmd("eval", "", expr)
        p = r.find(NS + "property")
        if p is None:
            return {"result": "(값 없음)", "variablesReference": 0}
        val, t = self._val(p)
        return {"result": val, "type": t, "variablesReference": 0}

    def do_continue(self, a):
        self._go("run")
        return {"allThreadsContinued": True}

    def do_next(self, a):
        self._go("step_over")
        return {}

    def do_stepIn(self, a):
        self._go("step_into")
        return {}

    def do_stepOut(self, a):
        self._go("step_out")
        return {}

    def do_pause(self, a):
        raise ValueError("PHP(Xdebug)는 도는 중에 잠깐 멈추기를 못 합니다 — 중단점을 걸어 주세요")

    def do_disconnect(self, a):
        try:
            if self.state != "ended":
                self._cmd("stop", timeout=2)
        except (ValueError, OSError):
            pass
        return {}

    do_terminate = do_disconnect

    def close(self):
        self.closed = True
        with _LOCK:
            it = _LISTEN.pop(self.port, None)
        for c in (self.conn, it[0] if it else None):
            try:
                if c:
                    c.close()
            except OSError:
                pass


# ---------- 웹 요청 디버그 — PhpStorm 의 「PHP 디버그 연결 기다리기」 ----------
# 9003(Xdebug 기본)을 계속 열어 두고, 붙어 오는 요청마다 화면이 보내 둔 중단점을 걸어 돌린다.
# 중단점·예외에 걸린 요청만 「멈춘 요청」으로 들고 있다가 화면이 넘겨받는다(/ws/dap?web=id). 안 걸린 요청은 그냥 끝난다.
# 90초 안에 아무도 안 받으면 detach — 웹 요청은 이어서 끝난다.
PARK_SEC = 90


class Web:
    def __init__(self):
        self.sock, self.port, self.seen, self.n, self.moved = None, 0, 0, 0, ""
        self.bps, self.exc, self.parked, self.live = {}, [], {}, set()
        self.logs = []                           # 로그 중단점이 적은 글(마지막 50줄)
        self.maps, self.last = [], None          # Ⓘ7 경로 맞추기 · 마지막으로 붙어 온 요청의 파일
        self.lock = threading.Lock()

    def on(self, port=9003):
        if self.sock:
            return self.info()
        s, err, self.moved = None, None, ""
        tries = [int(port)] + ([9013, 9023, 9033] if int(port) == 9003 else [])   # 9003 은 PhpStorm·VS Code 가 쥐고 있기 쉽다 — 내장 서버는 아무 포트나 되니 옆으로
        for pt in tries:
            s = socket.socket()
            try:
                s.bind(("127.0.0.1", pt))
                s.listen(16)
                break
            except OSError as e:
                s.close()
                s, err = None, e
        if not s:
            raise ValueError("포트 %s 를 열지 못했습니다 — 다른 IDE(PhpStorm·VS Code)가 이미 듣고 있을 수 있습니다: %s" % (port, err))
        if pt != int(port):
            self.moved = "%d 은 다른 프로그램(PhpStorm 등)이 쓰는 중이라 %d 으로 열었습니다" % (int(port), pt)
        self.sock, self.port = s, pt
        threading.Thread(target=self._loop, args=(s,), daemon=True, name="xdebug-web").start()
        return self.info()

    def off(self):
        s, self.sock = self.sock, None
        if s:
            try:
                s.close()
            except OSError:
                pass
        with self.lock:
            ps, self.parked = list(self.parked.values()), {}
        for x in ps:
            self._let_go(x)
        return self.info()

    def _loop(self, s):
        while self.sock is s:
            try:
                c, _ = s.accept()
            except OSError:
                return
            threading.Thread(target=self._handle, args=(c,), daemon=True, name="xdebug-req").start()

    def _handle(self, c):
        self.seen += 1
        x = Session(conn=c)
        x.on_park = self._park
        x.maps = self.maps
        with self.lock:
            self.live.add(x)
        threading.Thread(target=x.read_loop, args=(lambda m: None,), daemon=True).start()
        try:
            if not x.init_ok.wait(10):
                raise ValueError("init 없음")
            fu = getattr(x, "fileuri", "") or ""
            if fu.startswith("file://"):              # 마지막 요청 파일 — 화면이 작업 폴더 밖이면 경로 맞추기를 권한다(도커·원격)
                self.last = {"remote": _rpath(fu), "local": to_local(fu, x.maps), "exists": os.path.exists(to_local(fu, x.maps))}
            for k, v in (("max_depth", 1), ("max_children", 200), ("max_data", 8192), ("resolved_breakpoints", 1)):
                try:
                    x._cmd("feature_set", "-n %s -v %s" % (k, v))
                except ValueError:
                    pass
            for p, items in list(self.bps.items()):
                x._set_bps(p, items)
            x._set_exc(self.exc)
            x._go("run")
        except (ValueError, OSError):
            x.close()

    def _park(self, x):
        try:
            st = x._cmd("stack_get", "-d 0").find(NS + "stack")
            x.where = (to_local(st.get("filename"), x.maps), int(st.get("lineno") or 0)) if st is not None else ("", 0)
        except (ValueError, OSError):
            x.where = ("", 0)
        try:
            p = x._cmd("eval", "", "($_SERVER['REQUEST_METHOD'] ?? 'CLI') . ' ' . ($_SERVER['REQUEST_URI'] ?? '')").find(NS + "property")
            x.req = base64.b64decode(p.text or "").decode("utf-8", "replace") if p is not None and p.get("encoding") == "base64" else (p.text if p is not None else "")
        except (ValueError, OSError):
            x.req = ""
        with self.lock:
            self.n += 1
            x.web_id, x.parked_at = str(self.n), time.time()
            self.parked[x.web_id] = x
        threading.Timer(PARK_SEC, self._expire, args=(x.web_id,)).start()

    def _let_go(self, x):
        try:
            x._cmd("detach", timeout=2)
        except (ValueError, OSError):
            pass
        x.close()

    def _expire(self, wid):
        with self.lock:
            x = self.parked.pop(wid, None)
        if x:
            self._let_go(x)

    def take(self, wid):
        with self.lock:
            x = self.parked.pop(str(wid), None)
        if not x:
            raise ValueError("그 웹 요청은 이미 끝났거나 넘겨받았습니다")
        x.adopted = True
        return x

    def forget(self, x):
        with self.lock:
            self.live.discard(x)
            if getattr(x, "web_id", None) in self.parked and self.parked[x.web_id] is x:
                self.parked.pop(x.web_id, None)

    def set_maps(self, maps):
        out = []
        for m in maps or []:
            r, l = str(m.get("remote") or "").strip().replace("\\", "/"), str(m.get("local") or "").strip()
            if r and l and "\n" not in r + l:
                out.append((r, l))
        out.sort(key=lambda m: -len(m[0]))      # 긴 것 먼저
        self.maps = out
        return out

    def set_bps(self, items, exc=None):
        bps = {}
        for b in items or []:
            p = str(b.get("path") or "")
            if p.lower().endswith(".php"):
                bps.setdefault(p, []).append({"line": int(b.get("line") or 0), "condition": str(b.get("cond") or ""), "hitCondition": str(b.get("hit") or ""), "logMessage": str(b.get("log") or "")})
        self.bps = bps
        if exc is not None:
            self.exc = list(exc)
        return {"ok": True, "n": sum(len(v) for v in bps.values())}

    def info(self):
        with self.lock:
            ps = [{"id": k, "file": x.where[0], "line": x.where[1], "req": x.req, "sec": round(time.time() - x.parked_at)} for k, x in self.parked.items()]
        return {"on": bool(self.sock), "port": self.port, "moved": self.moved, "seen": self.seen, "parked": ps, "bps": sum(len(v) for v in self.bps.values()),
                "maps": [{"remote": r, "local": l} for r, l in self.maps], "last": self.last, "logs": self.logs}


WEB = Web()


def serve_cmd(root, http_port=8000, dbg_port=9003):
    """PHP 내장 웹 서버를 Xdebug 와 같이 — 모든 요청이 WEB 으로 붙는다(start_with_request=yes, php.ini 그대로)."""
    v = php_info() or {}
    if '"' in root or "\n" in root:
        raise ValueError("폴더 이름이 이상합니다")
    ext = "" if v.get("loaded") else '-d zend_extension="%s" ' % v.get("dll", "")
    return ('php %s-d xdebug.mode=debug -d xdebug.start_with_request=yes -d xdebug.client_host=127.0.0.1 -d xdebug.client_port=%d '
            '-d xdebug.log_level=0 -S 127.0.0.1:%d -t "%s"' % (ext, int(dbg_port), int(http_port), root))


def ini_lines(dbg_port=9003):
    """Apache·php-cgi 등 이미 있는 웹 서버용 — php.ini 에 넣을 줄(사람이 직접)."""
    v = php_info() or {}
    dll = "" if v.get("loaded") else (v.get("dll") or "php_xdebug.dll")
    return "\n".join(([] if v.get("loaded") else ['zend_extension="%s"' % dll]) +
                     ["xdebug.mode=debug", "xdebug.start_with_request=trigger", "xdebug.client_host=127.0.0.1", "xdebug.client_port=%d" % int(dbg_port)])
