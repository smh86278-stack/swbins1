# -*- coding: utf-8 -*-
"""작업대 .http — WebSocket 클라이언트 (12-16, RFC 6455). 남의 패키지 없이 표준 라이브러리만.

브라우저의 WebSocket 은 머리말(Authorization 같은)을 못 붙여서 메신저가 대신 잇는다. 대화는 뒤에서 이어지고 화면이 물어본다.
steps: [{"send": 글} | {"wait": n}] — wait 는 서버가 n 개 더 보낼 때까지. proto 「graphql-transport-ws」 면 connection_init → ack → 보내기를 알아서 한다.
"""
import base64
import hashlib
import json
import os
import re
import socket
import ssl
import struct
import threading
import time
import uuid
from urllib.parse import urlsplit

KEEP, MSG_MAX, OPEN_MAX = 2000, 1024 * 1024, 12
GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def _mask(b, key):
    n = len(b)
    if not n:
        return b
    k = (key * (n // 4 + 1))[:n]
    return (int.from_bytes(b, "big") ^ int.from_bytes(k, "big")).to_bytes(n, "big")


def frame(op, data, mask=True):
    n, m = len(data), 0x80 if mask else 0
    h = bytes([0x80 | op]) + (bytes([m | n]) if n < 126 else bytes([m | 126]) + struct.pack("!H", n) if n < 65536 else bytes([m | 127]) + struct.pack("!Q", n))
    if not mask:
        return h + data
    k = os.urandom(4)
    return h + k + _mask(data, k)


def read_frame(f):
    h = f.read(2)
    if len(h) < 2:
        raise EOFError
    n = h[1] & 127
    if n == 126:
        n = struct.unpack("!H", f.read(2))[0]
    elif n == 127:
        n = struct.unpack("!Q", f.read(8))[0]
    if n > 32 * 1024 * 1024:
        raise ValueError("메시지가 너무 큽니다(32MB 넘음)")
    k = f.read(4) if h[1] & 128 else b""
    d = f.read(n)
    if len(d) < n:
        raise EOFError
    return h[0] & 128, h[0] & 15, _mask(d, k) if k else d


class Conn:
    def __init__(self, url, headers=None, steps=None, proto="", init=None, timeout=15):
        u = urlsplit(str(url or "").strip())
        if u.scheme not in ("ws", "wss") or not u.hostname:
            raise ValueError("ws:// 나 wss:// 로 시작하는 주소만 됩니다")
        self.id, self.url, self.msgs, self.n, self.state, self.why = uuid.uuid4().hex[:12], u.geturl(), [], 0, "open", ""
        self.lock, self.cv, self.wl, self.got, self.t0, self.proto, self.seen = threading.Lock(), threading.Condition(), threading.Lock(), 0, time.time(), proto, time.time()
        tls = u.scheme == "wss"
        port = u.port or (443 if tls else 80)
        try:
            s = socket.create_connection((u.hostname, port), timeout)
            if tls:
                s = ssl.create_default_context().wrap_socket(s, server_hostname=u.hostname)
        except (OSError, ssl.SSLError) as e:
            raise ValueError("잇지 못했습니다: %s" % e)
        self.s, self.f = s, s.makefile("rb")
        try:
            self._shake(u, port, tls, headers or {})
        except BaseException:
            s.close()
            raise
        s.settimeout(None)
        self.th = threading.Thread(target=self._read, daemon=True, name="ws-read")
        self.th.start()
        self.done = not steps
        if steps or proto:
            threading.Thread(target=self._steps, args=(list(steps or []), init), daemon=True, name="ws-steps").start()

    def _shake(self, u, port, tls, headers):
        key = base64.b64encode(os.urandom(16)).decode()
        host = ("[%s]" % u.hostname if ":" in u.hostname else u.hostname) + ("" if port == (443 if tls else 80) else ":%d" % port)
        hs = {"Host": host, "Upgrade": "websocket", "Connection": "Upgrade", "Sec-WebSocket-Key": key, "Sec-WebSocket-Version": "13"}
        if self.proto:
            hs["Sec-WebSocket-Protocol"] = self.proto
        for k, v in headers.items():
            if re.fullmatch(r"[\w-]{1,100}", str(k)) and str(k).lower() not in ("host", "upgrade", "connection", "content-type", "content-length") and not str(k).lower().startswith("sec-websocket-key"):
                hs[str(k)] = re.sub(r"[\r\n]", " ", str(v))[:8000]
        self.s.sendall(("GET %s HTTP/1.1\r\n%s\r\n\r\n" % ((u.path or "/") + ("?" + u.query if u.query else ""), "\r\n".join("%s: %s" % x for x in hs.items()))).encode("utf-8"))
        try:
            st = self.f.readline(8192).decode("latin-1").strip()
            self.headers = []
            while True:
                ln = self.f.readline(16384).decode("latin-1")
                if ln in ("\r\n", "\n", ""):
                    break
                a, _, b = ln.partition(":")
                self.headers.append([a.strip(), b.strip()])
        except OSError as e:
            raise ValueError("답이 없습니다: %s" % e)
        m = re.match(r"HTTP/\S+ (\d+)\s*(.*)", st)
        low = {k.lower(): v for k, v in self.headers}
        if not m or m.group(1) != "101":
            n = min(int(low.get("content-length") or 0) if (low.get("content-length") or "0").isdigit() else 0, 2000)
            raise ValueError("서버가 WebSocket 으로 바꿔 주지 않았습니다 — %s%s" % (st or "답 없음", "\n" + self.f.read(n).decode("utf-8", "replace") if n else ""))
        if low.get("sec-websocket-accept") != base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode():
            raise ValueError("서버의 Sec-WebSocket-Accept 가 맞지 않습니다")

    def _put(self, d, text, size=None):
        with self.lock:
            self.n += 1
            self.msgs.append({"n": self.n, "d": d, "t": round(time.time() - self.t0, 3), "text": text[:MSG_MAX], "size": len(text) if size is None else size})
            del self.msgs[:-KEEP]
        if d == "in":
            with self.cv:
                self.got += 1
                self.cv.notify_all()

    def _read(self):
        buf, op0 = b"", 0
        try:
            while True:
                fin, op, d = read_frame(self.f)
                if op == 8:
                    self.why = "서버가 닫음%s" % (" %d %s" % (struct.unpack("!H", d[:2])[0], d[2:].decode("utf-8", "replace")) if len(d) > 1 else "")
                    self._raw(8, d[:2])
                    break
                if op == 9:
                    self._raw(10, d)
                elif op in (0, 1, 2):
                    buf, op0 = (buf + d, op0) if op == 0 else (d, op)
                    if fin:
                        self._put("in", buf.decode("utf-8", "replace") if op0 == 1 else "(이진 %dB) %s" % (len(buf), buf[:200].hex(" ")), len(buf))
                        buf = b""
        except (EOFError, OSError, ValueError, struct.error) as e:
            if self.state == "open":
                self.why = self.why or ("끊겼습니다" + (": %s" % e if str(e) else ""))
        self.state = "closed"
        try:
            self.s.close()
        except OSError:
            pass
        with self.cv:
            self.cv.notify_all()

    def _raw(self, op, data):
        try:
            with self.wl:
                self.s.sendall(frame(op, data))
        except OSError as e:
            if op < 8:
                raise ValueError("보내지 못했습니다: %s" % e)

    def send(self, text):
        if self.state != "open":
            raise ValueError("닫힌 연결입니다")
        self._put("out", str(text))                           # 보내기 전에 적는다 — 답이 빨리 오면 목록에 답이 먼저 찍혔다
        n = self.n
        try:
            self._raw(1, str(text).encode("utf-8"))
        except ValueError:
            with self.lock:
                self.msgs[:] = [m for m in self.msgs if m["n"] != n]
            raise

    def _wait(self, want, sec):
        with self.cv:
            return self.cv.wait_for(lambda: self.got >= want or self.state != "open", sec) and self.got >= want

    def _steps(self, steps, init):
        try:
            if self.proto == "graphql-transport-ws":
                self.send(json.dumps({"type": "connection_init", "payload": init or {}}, ensure_ascii=False))
                if not self._wait(1, 15):
                    self.why = self.why or "connection_ack 가 오지 않았습니다"
                    self.done = True
                    return
            base = self.got
            for x in steps:
                if "wait" in x:
                    base += int(x["wait"])
                    if not self._wait(base, 60):
                        self._put("note", "서버 말을 기다리다 그만뒀습니다(60초)")
                        break
                else:
                    self.send(x["send"])
        except ValueError as e:
            self._put("note", str(e))
        self.done = True

    def close(self):
        if self.state == "open":
            self.why = "내가 닫음"
            self._raw(8, struct.pack("!H", 1000))
            time.sleep(0.05)
            self.state = "closed"
            try:
                self.s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


class Hub:
    """열어 둔 연결들 — 화면이 10분 안 물으면 닫는다."""

    def __init__(self):
        self.c = {}

    def _sweep(self):
        now = time.time()
        for k, c in list(self.c.items()):
            if now - c.seen > 600 or c.state != "open" and now - c.seen > 120:
                c.close()
                self.c.pop(k, None)

    def open(self, d):
        self._sweep()
        if sum(c.state == "open" for c in self.c.values()) >= OPEN_MAX:
            raise ValueError("열어 둔 WebSocket 이 %d개입니다 — 안 쓰는 것을 닫으세요" % OPEN_MAX)
        c = Conn(d.get("url"), d.get("headers"), d.get("steps"), str(d.get("proto") or ""), d.get("init"))
        self.c[c.id] = c
        return {"id": c.id, "headers": c.headers}

    def get(self, cid):
        c = self.c.get(str(cid or ""))
        if not c:
            raise ValueError("없는 연결입니다 — 다시 이으세요")
        c.seen = time.time()
        return c

    def view(self, cid, since=0):
        c = self.get(cid)
        with c.lock:
            return {"state": c.state, "why": c.why, "list": [m for m in c.msgs if m["n"] > int(since or 0)][:500]}

    def once(self, d, sec=15):
        """묶음 보내기용 — 적힌 것을 다 보내고 답을 모아 닫는다. 적은 대기가 없으면 조용해질 때까지(1초, 첫 답은 5초)."""
        t0 = time.time()
        c = Conn(d.get("url"), d.get("headers"), d.get("steps"), str(d.get("proto") or ""), d.get("init"))
        waits = any("wait" in x for x in d.get("steps") or [])
        last, at = -1, time.time()
        while time.time() - t0 < sec and c.state == "open":
            if c.got != last:
                last, at = c.got, time.time()
            if c.done and (waits or time.time() - at > (1 if c.got else 5)):
                break
            time.sleep(0.03)
        c.close()
        got = [m["text"] for m in c.msgs if m["d"] == "in"]
        try:
            body, typ = json.dumps([json.loads(x) for x in got], ensure_ascii=False), "application/json"
        except ValueError:
            body, typ = "\n".join(got), "text/plain"
        return {"status": 101, "reason": "Switching Protocols" if c.done else "대기 시간 넘음", "headers": c.headers, "body": body, "ms": int((time.time() - t0) * 1000), "size": len(body.encode("utf-8")), "cut": False, "type": typ}
