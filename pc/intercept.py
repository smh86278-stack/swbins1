"""작업대 HTTP 가로채기 프록시 (12-15, Burp·Fiddler·mitmproxy 에서 기능만) — 내 앱이 바깥 API 와 주고받는 것을 보고, 멈춰서 고쳐 보내기.

127.0.0.1 에만 뜬다. 두 가지로 받는다:
  · 대신 받기(역방향) — 앱의 API 주소를 http://127.0.0.1:포트 로 바꾸면 「넘겨줄 서버」(https 도)로 보내고 오간 것을 모두 남긴다.
    인증서를 깔 필요가 없어 몰 API 연동 확인에 맞다.
  · 앞쪽 프록시 — 앱의 HTTP 프록시(HTTP_PROXY · CURLOPT_PROXY)를 127.0.0.1:포트 로. http 는 다 보이고,
    https 는 CONNECT 터널로 그냥 지나간다(어디로 몇 바이트만 — 풀어 보려면 인증서를 깔아야 해서 하지 않는다).
「멈춤」을 켜면(주소 정규식으로 거를 수 있음) 요청을 붙잡아 두고 작업대에서 고쳐 보내기·그대로·버리기(5분 지나면 그대로).
기록은 메모리에만(인증 헤더가 들어 있을 수 있어 파일로 남기지 않음), 300개.
"""
import base64
import http.server
import json
import os
import re
import select
import socket
import socketserver
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import mock

KEEP = 300
BODY = 256 * 1024
WAIT = 300
BLOCK = {8610, 8611}
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "proxy-connection", "te", "trailers",
       "transfer-encoding", "upgrade", "content-length"}
DEFAULT = {"port": 8702, "target": "", "brk": False, "brk_rx": "", "insecure": False}


def _text(b):
    """본문 → (글, 원본 base64 또는 '')."""
    if not b:
        return "", ""
    cut = b[:BODY]
    try:
        return cut.decode("utf-8"), ""
    except UnicodeDecodeError:
        return "(이진 %d바이트)" % len(b), base64.b64encode(cut).decode("ascii")


def parse_headers(txt):
    out = []
    for ln in str(txt or "").splitlines():
        if ":" in ln:
            k, v = ln.split(":", 1)
            if k.strip():
                out.append((k.strip(), v.strip()))
    return out


class Intercept:
    def __init__(self, conf_path, block=()):
        self.path = conf_path
        self.block = set(BLOCK) | set(block)
        self.conf = dict(DEFAULT)
        try:
            with open(conf_path, encoding="utf-8") as f:
                self.conf.update({k: v for k, v in json.load(f).items() if k in DEFAULT})
        except (OSError, ValueError):
            pass
        self.srv = None
        self.err = ""
        self.log = []
        self.seq = 0
        self.waits = {}                                   # seq → [Event, 답]
        self.on_done = None                               # 12-15 ④-2 응답 모양 지켜보기 — fn(method, url, status, body_bytes, content_type)
        self.lock = threading.Lock()

    # ---- 설정·켜고 끄기 ----
    def info(self):
        return {"conf": self.conf, "running": bool(self.srv), "url": "http://127.0.0.1:%d" % self.conf["port"] if self.srv else "", "err": self.err,
                "waiting": sorted(self.waits)}

    def save(self, conf):
        c = dict(self.conf)
        for k in DEFAULT:
            if isinstance(conf, dict) and k in conf:
                c[k] = conf[k]
        c["port"] = int(c["port"] or 8702)
        if not 1024 <= c["port"] <= 65535 or c["port"] in self.block:
            raise ValueError("포트는 1024~65535, 허브·메신저 포트는 안 됩니다")
        t = str(c["target"] or "").strip().rstrip("/")
        if t and not re.match(r"^https?://[^/\s]+$", t):
            raise ValueError("넘겨줄 서버는 https://api.example.com 처럼(경로 없이)")
        c["target"] = t
        if c["brk_rx"]:
            try:
                re.compile(c["brk_rx"])
            except re.error as e:
                raise ValueError("멈춤 조건 정규식 오류: %s" % e)
        c["brk"], c["insecure"] = bool(c["brk"]), bool(c["insecure"])
        restart = self.srv and c["port"] != self.conf["port"]
        self.conf = c
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(c, f, ensure_ascii=False, indent=1)
        if not c["brk"]:
            self.release_all()
        if restart:
            self.stop()
            self.start()
        return self.info()

    def start(self):
        if self.srv:
            return self.info()
        ic = self

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format, *args):  # noqa: A002 — 조용히
                pass

            def _any(self):
                try:
                    ic._handle(self)
                except (ConnectionError, OSError):
                    self.close_connection = True

            def do_CONNECT(self):
                try:
                    ic._tunnel(self)
                except (ConnectionError, OSError):
                    pass
                self.close_connection = True
            do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = _any

        class S(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True
            allow_reuse_address = False

        try:
            self.srv = S(("127.0.0.1", self.conf["port"]), H)
        except OSError as e:
            self.err = "포트 %d 를 열지 못했습니다 — %s" % (self.conf["port"], e)
            raise ValueError(self.err)
        self.err = ""
        threading.Thread(target=self.srv.serve_forever, daemon=True, name="intercept").start()
        return self.info()

    def stop(self):
        s, self.srv = self.srv, None
        self.release_all()
        if s:
            s.shutdown()
            s.server_close()
        return self.info()

    def clear(self):
        with self.lock:
            self.log = [x for x in self.log if x["seq"] in self.waits]
        return {"ok": True}

    # ---- 기록 ----
    def _add(self, rec):
        with self.lock:
            self.seq += 1
            rec["seq"] = self.seq
            self.log.append(rec)
            if len(self.log) > KEEP:
                drop = [x for x in self.log[:len(self.log) - KEEP] if x["seq"] not in self.waits]
                self.log = [x for x in self.log if x not in drop]
        return rec

    @staticmethod
    def _light(x):
        return {k: x.get(k) for k in ("seq", "t", "method", "url", "status", "ms", "state", "kind", "size", "edited", "err", "shape")}

    def log_after(self, after=0):
        with self.lock:
            rows = [self._light(x) for x in self.log if x["seq"] > after]
            alive = [x["seq"] for x in self.log]
        return dict(self.info(), log=rows, alive=alive)

    def get(self, seq):
        with self.lock:
            for x in self.log:
                if x["seq"] == int(seq):
                    return dict(x)
        raise ValueError("기록이 없습니다(지워졌거나 오래돼 밀림)")

    # ---- 멈춤 ----
    def answer(self, seq, act, method="", url="", headers="", body=None):
        w = self.waits.get(int(seq))
        if not w:
            raise ValueError("멈춰 있는 요청이 아닙니다 — 이미 보냈거나 시간이 지났습니다")
        if act == "send":
            if not re.match(r"^https?://", str(url or "")):
                raise ValueError("주소는 http(s):// 로")
            w[1] = {"act": "send", "method": str(method or "GET").upper()[:16], "url": str(url), "headers": parse_headers(headers),
                    "body": None if body is None else str(body).encode("utf-8")}
        else:
            w[1] = {"act": "drop" if act == "drop" else "pass"}
        w[0].set()
        return {"ok": True}

    def release_all(self):
        for w in list(self.waits.values()):
            if w[1] is None:
                w[1] = {"act": "pass"}
            w[0].set()

    def _should_break(self, method, url):
        if not self.conf.get("brk"):
            return False
        rx = self.conf.get("brk_rx") or ""
        return not rx or bool(re.search(rx, method + " " + url, re.I))

    # ---- 받기 ----
    def _handle(self, h):
        t0 = time.time()
        raw = h.path
        if re.match(r"^https?://", raw, re.I):
            url, kind = raw, "proxy"
        elif self.conf.get("target"):
            url, kind = self.conf["target"] + raw, "reverse"
            if not (mock.local_host(h.headers.get("Host")) and mock.local_origin(h.headers.get("Origin"))):     # 열어 둔 웹사이트가 이 포트로 사내·개발 서버를 읽지 못하게
                return self._reply(h, 403, [("Content-Type", "text/plain; charset=utf-8")], "다른 웹사이트에서 온 요청은 넘기지 않습니다".encode("utf-8"))
        else:
            return self._reply(h, 400, [("Content-Type", "text/plain; charset=utf-8")],
                               "넘겨줄 서버가 없습니다 — 작업대 「가로채기」에서 넘겨줄 서버를 정하거나 이 주소를 HTTP 프록시로 쓰세요".encode("utf-8"))
        u = urllib.parse.urlsplit(url)
        if (u.hostname or "").lower() in ("127.0.0.1", "localhost", "::1") and (u.port or 80) in self.block | {self.conf["port"]}:
            return self._reply(h, 403, [("Content-Type", "text/plain; charset=utf-8")], "허브·메신저·자기 자신으로는 넘기지 않습니다".encode("utf-8"))
        n = int(h.headers.get("Content-Length") or 0)
        body = h.rfile.read(n) if n > 0 else b""
        hd = [(k, v) for k, v in h.headers.items() if k.lower() not in HOP and k.lower() != "host"]
        rb, rb64 = _text(body)
        rec = self._add({"t": time.time(), "kind": kind, "method": h.command, "url": url, "req_headers": hd, "req_body": rb, "req_b64": rb64,
                         "state": "wait" if self._should_break(h.command, url) else "go", "status": 0, "ms": 0, "size": 0})
        method = h.command
        if rec["state"] == "wait":
            ev = threading.Event()
            self.waits[rec["seq"]] = [ev, None]
            try:
                ev.wait(WAIT)
                ans = self.waits[rec["seq"]][1] or {"act": "pass"}
            finally:
                self.waits.pop(rec["seq"], None)
            if ans["act"] == "drop":
                rec.update(state="drop", ms=int((time.time() - t0) * 1000))
                return self._reply(h, 502, [("Content-Type", "text/plain; charset=utf-8")], "작업대에서 버린 요청입니다".encode("utf-8"))
            if ans["act"] == "send":
                method, url, hd = ans["method"], ans["url"], ans["headers"]
                if ans["body"] is not None:
                    body = ans["body"]
                eb, eb64 = _text(body)
                rec.update(edited=True, method=method, url=url, req_headers=hd, req_body=eb, req_b64=eb64)
            rec["state"] = "go"
        send_h = {k: v for k, v in hd if k.lower() not in ("accept-encoding", "content-length")}
        send_h["Accept-Encoding"] = "identity"
        ctx = ssl._create_unverified_context() if self.conf.get("insecure") else ssl.create_default_context()  # noqa: S323 — 켜야만(자체 서명 개발 서버)
        op = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx), _NoRedirect, urllib.request.ProxyHandler({}))
        rq = urllib.request.Request(url, data=body if body or method in ("POST", "PUT", "PATCH") else None, method=method, headers=send_h)
        try:
            with op.open(rq, timeout=60) as r:
                status, rh, out = r.status, list(r.getheaders()), r.read()
        except urllib.error.HTTPError as e:
            status, rh, out = e.code, list(e.headers.items()), e.read()
        except (OSError, ValueError) as e:
            rec.update(state="error", err=str(e)[:300], ms=int((time.time() - t0) * 1000))
            return self._reply(h, 502, [("Content-Type", "text/plain; charset=utf-8")], ("넘겨줄 서버에 닿지 못했습니다 — %s" % e).encode("utf-8"))
        ob, ob64 = _text(out)
        rec.update(state="done", status=status, resp_headers=[(k, v) for k, v in rh], resp_body=ob, resp_b64=ob64, size=len(out), ms=int((time.time() - t0) * 1000))
        if self.on_done:
            try:
                rec["shape"] = self.on_done(method, url, status, out, next((v for k, v in rh if k.lower() == "content-type"), "")) or []
            except Exception:                             # noqa: BLE001 — 지켜보기가 실패해도 넘겨주기는 그대로
                pass
        if kind == "reverse":
            tgt = self.conf["target"]
            rh = [(k, v.replace(tgt, "http://127.0.0.1:%d" % self.conf["port"]) if k.lower() == "location" else v) for k, v in rh]
        return self._reply(h, status, rh, out)

    @staticmethod
    def _reply(h, status, headers, body):
        h.send_response(status)
        for k, v in headers:
            if k.lower() not in HOP:
                h.send_header(k, v)
        h.send_header("Content-Length", str(len(body)))
        h.end_headers()
        if h.command != "HEAD":
            h.wfile.write(body)

    def _tunnel(self, h):
        """https — 풀지 않고 이어만 준다(어디로·몇 바이트만 남김)."""
        t0 = time.time()
        host, _, port = h.path.rpartition(":")
        port = int(port or 443) if port.isdigit() else 443
        host = host.strip("[]")
        rec = self._add({"t": t0, "kind": "tunnel", "method": "CONNECT", "url": "https://%s:%d" % (host, port), "state": "go", "status": 0, "ms": 0, "size": 0})
        if host.lower() in ("127.0.0.1", "localhost", "::1") and port in self.block:
            rec.update(state="error", err="허브·메신저 포트")
            h.send_error(403)
            return
        try:
            up = socket.create_connection((host, port), timeout=15)
        except OSError as e:
            rec.update(state="error", err=str(e)[:300])
            h.send_error(502)
            return
        h.send_response(200, "Connection Established")
        h.end_headers()
        a, total = h.connection, 0
        try:
            up.settimeout(None)
            while True:
                r, _, _ = select.select([a, up], [], [], 120)
                if not r:
                    break
                done = False
                for s in r:
                    data = s.recv(65536)
                    if not data:
                        done = True
                        break
                    (up if s is a else a).sendall(data)
                    total += len(data)
                if done:
                    break
        finally:
            up.close()
            rec.update(state="tunnel", status=200, size=total, ms=int((time.time() - t0) * 1000))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def curl_of(rec):
    """기록 → curl 한 줄(윈도 cmd 에서도 되게 큰따옴표)."""
    q = lambda s: '"' + str(s).replace('\\', '\\\\').replace('"', '\\"') + '"'  # noqa: E731
    parts = ["curl", "-X", rec.get("method") or "GET", q(rec.get("url") or "")]
    for k, v in rec.get("req_headers") or []:
        parts += ["-H", q("%s: %s" % (k, v))]
    if rec.get("req_body") and not rec.get("req_b64"):
        parts += ["--data-raw", q(rec["req_body"])]
    return " ".join(parts)
