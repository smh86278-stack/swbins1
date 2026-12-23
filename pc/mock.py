"""작업대 Mock API (2차 ③, 12-14) — 127.0.0.1 에만 뜨는 가짜 API 서버.

규칙(메서드·경로 :이름 · * · 조건 글자) → 상태·헤더·본문(틀 {{params.id}} …)·지연·일부러 오류(%)·웹훅.
맞는 규칙이 없으면 「넘겨줄 곳」(진짜 서버)으로 넘기거나 404. 요청은 모두 기록(최근 300).
설정은 chat.py 가 정한 json 파일 하나(규칙 목록·포트·넘겨줄 곳). 메신저를 다시 켜면 꺼진 채로 시작한다.
12-15 웹훅 수신기 — 받은 요청은 log_path(jsonl)에도 남아 다시 켜도 보이고, 「다시 보내기」(내 앱 주소로 그대로) · 서명(HMAC) 확인.
"""
import base64
import collections
import hashlib
import hmac
import http.server
import json
import os
import random
import re
import socketserver
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime

LOG_MAX = 300
KEEP = 64 * 1024                       # 기록에 남기는 본문 크기
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")


def _s(v, n=20000):
    return str(v if v is not None else "")[:n]


def clean_rule(r):
    r = r if isinstance(r, dict) else {}
    m = _s(r.get("method") or "GET", 10).upper()
    path = _s(r.get("path") or "/", 500).strip() or "/"
    if not path.startswith("/") and path != "*":
        path = "/" + path
    try:
        status = max(100, min(599, int(r.get("status") or 200)))
    except (TypeError, ValueError):
        status = 200
    num = lambda k, hi: max(0, min(hi, int(r.get(k) or 0))) if str(r.get(k) or "0").lstrip("-").isdigit() else 0
    wh = r.get("webhook") if isinstance(r.get("webhook"), dict) else {}
    return {"id": _s(r.get("id"), 40) or uuid.uuid4().hex[:8], "on": r.get("on", True) is not False,
            "name": _s(r.get("name"), 80), "method": m if m in METHODS or m == "*" else "GET", "path": path,
            "when": _s(r.get("when"), 200), "status": status, "delay": num("delay", 60000), "fail": num("fail", 100),
            "headers": _s(r.get("headers"), 4000), "body": _s(r.get("body"), 200000),
            "webhook": {"url": _s(wh.get("url"), 500).strip(), "method": (_s(wh.get("method") or "POST", 10).upper()),
                        "body": _s(wh.get("body"), 20000), "delay": max(0, min(60000, int(wh.get("delay") or 0)))
                        if str(wh.get("delay") or "0").isdigit() else 0}}


def clean_conf(c):
    c = c if isinstance(c, dict) else {}
    try:
        port = int(c.get("port") or 8701)
    except (TypeError, ValueError):
        port = 8701
    if not 1024 <= port <= 65535:
        raise ValueError("포트는 1024~65535 사이로")
    proxy = _s(c.get("proxy"), 300).strip().rstrip("/")
    if proxy and not re.match(r"^https?://", proxy):
        raise ValueError("넘겨줄 곳은 http:// 나 https:// 로 시작해야 합니다")
    rules = [clean_rule(r) for r in (c.get("rules") or [])[:200] if isinstance(r, dict)]
    return {"port": port, "proxy": proxy, "cors": c.get("cors", True) is not False, "rules": rules}


def local_origin(origin):
    """내 PC 에서 도는 화면(localhost · 127.0.0.1 · *.localhost · *.test)이 부른 것인가. Origin 이 없으면(curl·앱) True."""
    if not origin:
        return True
    host = (urllib.parse.urlsplit(origin).hostname or "").lower()
    return host in ("localhost", "127.0.0.1", "::1") or host.endswith((".localhost", ".test"))


# ── 경로 맞추기 — /users/:id · /files/* (나머지 전부) · * (아무 경로) ──
def match_path(pat, path):
    if pat in ("*", "/*"):
        return {}
    ps, xs = pat.strip("/").split("/"), path.strip("/").split("/")
    out = {}
    for i, p in enumerate(ps):
        if p == "*" and i == len(ps) - 1:
            out["*"] = "/".join(xs[i:])
            return out
        if i >= len(xs):
            return None
        if p.startswith(":") and len(p) > 1:
            if xs[i] == "":
                return None
            out[p[1:]] = urllib.parse.unquote(xs[i])
        elif p != xs[i]:
            return None
    return out if len(ps) == len(xs) else None


def find_rule(rules, method, path, raw_q, body):
    for r in rules:
        if not r.get("on", True):
            continue
        if r["method"] != "*" and r["method"] != method:
            continue
        p = match_path(r["path"], path)
        if p is None:
            continue
        if r.get("when") and r["when"] not in (urllib.parse.unquote_plus(raw_q) + "\n" + body):
            continue
        return r, p
    return None, None


# ── 틀 — {{params.id}} {{query.page}} {{body.user.name}} {{header.X-Token}} {{now}} {{ts}} {{uuid}} {{rand 1 100}} {{seq}} {{method}} {{path}} ──
def _dig(obj, keys):
    for k in keys:
        if isinstance(obj, dict) and k in obj:
            obj = obj[k]
        elif isinstance(obj, list) and k.isdigit() and int(k) < len(obj):
            obj = obj[int(k)]
        else:
            return None
    return obj


def render(tpl, ctx):
    def one(m):
        e = m.group(1).strip()
        if e == "now":
            return datetime.now().isoformat(timespec="seconds")
        if e == "ts":
            return str(int(time.time() * 1000))
        if e == "uuid":
            return str(uuid.uuid4())
        if e in ("seq", "method", "path"):
            return str(ctx.get(e, ""))
        r = re.match(r"rand\s+(-?\d+)\s+(-?\d+)$", e)
        if r:
            a, b = int(r.group(1)), int(r.group(2))
            return str(random.randint(min(a, b), max(a, b)))
        head, _, rest = e.partition(".")
        if head in ("params", "query", "body", "header") and rest:
            src = ctx.get(head) or {}
            if head == "header":
                v = next((val for k, val in src.items() if k.lower() == rest.lower()), None)
            else:
                v = _dig(src, rest.split("."))
            if v is None:
                return ""
            return json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)
        return m.group(0)
    return re.sub(r"\{\{([^{}]+)\}\}", one, tpl or "")


def parse_headers(text):
    out = []
    for ln in (text or "").splitlines():
        k, sep, v = ln.partition(":")
        if sep and k.strip() and re.match(r"^[\w-]+$", k.strip()):
            out.append((k.strip(), v.strip()))
    return out


class Mock:
    def __init__(self, conf_path=None, log_path=None):
        self.conf_path = conf_path
        self.log_path = log_path
        self.lock = threading.Lock()
        self.srv = None
        self.err = ""
        self.seq = 0
        self.hits = collections.Counter()
        self.reqs = collections.deque(maxlen=LOG_MAX)
        self.conf = clean_conf({})
        if conf_path and os.path.isfile(conf_path):
            try:
                with open(conf_path, encoding="utf-8") as f:
                    self.conf = clean_conf(json.load(f))
            except (OSError, ValueError):
                pass
        self._load_log()

    def _load_log(self):
        """남겨 둔 기록 — 마지막 LOG_MAX 개만 읽고, 파일이 너무 길면 그만큼으로 줄여 다시 쓴다."""
        if not self.log_path or not os.path.isfile(self.log_path):
            return
        items = []
        try:
            with open(self.log_path, encoding="utf-8") as f:
                lines = f.readlines()
            for ln in lines[-LOG_MAX:]:
                try:
                    v = json.loads(ln)
                except ValueError:
                    continue
                if isinstance(v, dict) and isinstance(v.get("seq"), int):
                    items.append(v)
            if len(lines) > LOG_MAX * 2:
                self._rewrite_log(items)
        except OSError:
            return
        self.reqs.extend(items)
        self.seq = max([x["seq"] for x in items] + [0])

    def _rewrite_log(self, items):
        tmp = self.log_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            for x in items:
                f.write(json.dumps(x, ensure_ascii=False) + "\n")
        os.replace(tmp, self.log_path)

    # ── 설정 ──
    def save(self, conf):
        c = clean_conf(conf)
        with self.lock:
            moved = self.srv and c["port"] != self.conf["port"]
            self.conf = c
        if self.conf_path:
            tmp = self.conf_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(c, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.conf_path)
        if moved:                                   # 포트를 바꾸면 다시 띄운다
            self.stop()
            self.start()
        return self.info()

    def info(self):
        with self.lock:
            c = json.loads(json.dumps(self.conf))
        for r in c["rules"]:
            r["hits"] = self.hits.get(r["id"], 0)
        return {"conf": c, "running": bool(self.srv), "err": self.err,
                "url": "http://127.0.0.1:%d" % c["port"] if self.srv else "", "seq": self.seq}

    # ── 켜기·끄기 ──
    def start(self):
        if self.srv:
            return self.info()
        mock = self

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _any(self):
                try:
                    mock.handle(self)
                except (ConnectionError, OSError):
                    pass
            do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = _any

        class S(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True
            allow_reuse_address = False

        try:
            srv = S(("127.0.0.1", self.conf["port"]), H)          # 이 PC 에서만 — LAN 으로 열지 않는다
        except OSError as e:
            self.err = "포트 %d 를 열지 못했습니다 — %s" % (self.conf["port"], e)
            raise ValueError(self.err)
        self.err = ""
        self.srv = srv
        threading.Thread(target=srv.serve_forever, daemon=True, name="mock-api").start()
        return self.info()

    def stop(self):
        s, self.srv = self.srv, None
        if s:
            s.shutdown()
            s.server_close()
        return self.info()

    def clear(self):
        with self.lock:
            self.reqs.clear()
            self.hits.clear()
            if self.log_path and os.path.isfile(self.log_path):
                try:
                    os.remove(self.log_path)
                except OSError:
                    pass
        return {"ok": True}

    def log_after(self, after=0):
        with self.lock:
            return {"items": [x for x in self.reqs if x["seq"] > after], "seq": self.seq}

    def _rec(self, item):
        """기록은 답을 보내기 전에 — 답을 받자마자 봐도 있고, 상대가 받다 끊어도 남는다(12-23)."""
        with self.lock:
            self.seq += 1
            item["seq"] = self.seq
            item["t"] = time.time()
            self.reqs.append(item)
            if self.log_path:
                try:
                    os.makedirs(os.path.dirname(self.log_path) or ".", exist_ok=True)
                    with open(self.log_path, "a", encoding="utf-8") as f:
                        f.write(json.dumps(item, ensure_ascii=False) + "\n")
                except (OSError, TypeError, ValueError):
                    pass

    # ── 요청 하나 ──
    def handle(self, h):
        t0 = time.time()
        u = urllib.parse.urlsplit(h.path)
        n = int(h.headers.get("Content-Length") or 0)
        raw = h.rfile.read(min(n, 10 * 1024 * 1024)) if n > 0 else b""
        body = raw.decode("utf-8", "replace")
        method, path = h.command, u.path or "/"
        hdrs = [(k, v) for k, v in h.headers.items()]
        with self.lock:
            conf = self.conf
        rule, params = find_rule(conf["rules"], method, path, u.query, body)
        rec = {"method": method, "path": path, "query": u.query, "headers": hdrs, "body": body[:KEEP],
               "rule": "", "rule_name": "", "kind": "req", "size": len(raw)}
        if raw and len(raw) <= KEEP and body.encode("utf-8") != raw:          # 글로 그대로 안 돌아가는 본문(이진·다른 인코딩) — 서명 확인·다시 보내기용 원본
            rec["raw_b64"] = base64.b64encode(raw).decode("ascii")
        cors = [("Access-Control-Allow-Origin", "*"), ("Access-Control-Allow-Headers", "*"),
                ("Access-Control-Allow-Methods", ", ".join(METHODS))] if conf["cors"] else []

        if rule:
            self.hits[rule["id"]] += 1
            rec.update(rule=rule["id"], rule_name=rule["name"] or rule["method"] + " " + rule["path"])
            try:
                jb = json.loads(body) if body.strip()[:1] in ("{", "[") else {}
            except ValueError:
                jb = {}
            ctx = {"params": params, "query": {k: v[0] if len(v) == 1 else v for k, v in urllib.parse.parse_qs(u.query).items()},
                   "body": jb, "header": dict(hdrs), "seq": self.seq + 1, "method": method, "path": path}
            if rule["delay"]:
                time.sleep(rule["delay"] / 1000.0)
            if rule["fail"] and random.random() * 100 < rule["fail"]:
                status, out_h, out = 500, [("Content-Type", "application/json; charset=utf-8")], \
                    json.dumps({"error": "Mock 일부러 낸 오류(%d%%)" % rule["fail"]}, ensure_ascii=False)
                rec["kind"] = "fail"
            else:
                status, out_h = rule["status"], parse_headers(render(rule["headers"], ctx))
                out = render(rule["body"], ctx)
                if not any(k.lower() == "content-type" for k, _ in out_h):
                    out_h.append(("Content-Type", "application/json; charset=utf-8" if out.strip()[:1] in ("{", "[")
                                  else "text/plain; charset=utf-8"))
            rec.update(status=status, resp=out[:KEEP], resp_headers=out_h, ms=int((time.time() - t0) * 1000))
            self._rec(rec)
            self._reply(h, status, out_h + cors, out.encode("utf-8"))
            wh = rule.get("webhook") or {}
            if wh.get("url") and rec["kind"] != "fail":
                threading.Thread(target=self._webhook, args=(wh, ctx, rec.get("rule_name")), daemon=True).start()
            return

        # 넘겨줄 곳은 사내·개발 서버일 수 있다 — 열어 둔 아무 웹사이트가 이 PC 를 거쳐 그 응답을 읽지 못하게
        if conf["proxy"] and not local_origin(h.headers.get("Origin")):
            out = json.dumps({"error": "다른 웹사이트에서 온 요청은 진짜 서버로 넘기지 않습니다"}, ensure_ascii=False)
            rec.update(status=403, resp=out, kind="miss", ms=0)
            self._rec(rec)
            self._reply(h, 403, [("Content-Type", "application/json; charset=utf-8")], out.encode("utf-8"))
            return

        if method == "OPTIONS" and conf["cors"]:                   # 브라우저 사전 요청은 그냥 통과
            rec.update(status=204, resp="", kind="cors", ms=0)
            self._rec(rec)
            self._reply(h, 204, cors, b"")
            return

        if conf["proxy"]:                                          # 맞는 규칙 없음 → 진짜 서버로
            url = conf["proxy"] + h.path
            skip = {"host", "content-length", "connection", "accept-encoding"}
            rq = urllib.request.Request(url, data=raw if method not in ("GET", "HEAD") else None, method=method,
                                        headers={k: v for k, v in hdrs if k.lower() not in skip})
            try:
                with urllib.request.urlopen(rq, timeout=30) as r:
                    status, rh, data = r.status, list(r.getheaders()), r.read(20 * 1024 * 1024)
            except urllib.error.HTTPError as e:
                status, rh, data = e.code, list(e.headers.items()), e.read(20 * 1024 * 1024)
            except (OSError, ValueError) as e:
                status, rh, data = 502, [("Content-Type", "text/plain; charset=utf-8")], ("Mock 넘겨주기 실패 — %s" % e).encode("utf-8")
            drop = {"transfer-encoding", "connection", "content-length", "content-encoding"}
            rh = [(k, v) for k, v in rh if k.lower() not in drop]
            rec.update(status=status, resp=data[:KEEP].decode("utf-8", "replace"), resp_headers=rh, kind="proxy",
                       ms=int((time.time() - t0) * 1000))
            self._rec(rec)
            self._reply(h, status, rh + [x for x in cors if x[0].lower() not in {k.lower() for k, _ in rh}], data)
            return

        out = json.dumps({"error": "Mock 에 맞는 규칙이 없습니다", "method": method, "path": path}, ensure_ascii=False)
        rec.update(status=404, resp=out, kind="miss", ms=int((time.time() - t0) * 1000))
        self._rec(rec)
        self._reply(h, 404, [("Content-Type", "application/json; charset=utf-8")] + cors, out.encode("utf-8"))

    # ── 12-15 웹훅 수신기 ──
    def _item(self, seq):
        with self.lock:
            x = next((y for y in self.reqs if y.get("seq") == seq), None)
        if not x:
            raise ValueError("그 기록이 없습니다(비웠거나 오래돼 빠짐)")
        return x

    @staticmethod
    def raw_of(x):
        return base64.b64decode(x["raw_b64"]) if x.get("raw_b64") else str(x.get("body") or "").encode("utf-8")

    def replay(self, seq, url):
        """받은 요청을 url 로 그대로(메서드·헤더·본문) 다시 보낸다 — 결과도 기록(kind replay)."""
        x = self._item(int(seq))
        url = str(url or "").strip()
        if not re.match(r"^https?://[^\s]+$", url):
            raise ValueError("보낼 주소는 http:// 나 https:// 로")
        if x.get("size", 0) > KEEP:
            raise ValueError("본문이 %dKB 를 넘어 앞부분만 남아 있어 그대로 보낼 수 없습니다" % (KEEP // 1024))
        skip = {"host", "content-length", "connection", "accept-encoding", "transfer-encoding", "keep-alive"}
        hd = {k: v for k, v in x.get("headers") or [] if k.lower() not in skip}
        data = self.raw_of(x) if x["method"] not in ("GET", "HEAD") else None
        t0 = time.time()
        rq = urllib.request.Request(url, data=data, method=x["method"], headers=hd)
        try:
            with urllib.request.urlopen(rq, timeout=30) as r:
                status, rh, out = r.status, list(r.getheaders()), r.read(KEEP)
        except urllib.error.HTTPError as e:
            status, rh, out = e.code, list(e.headers.items()), e.read(KEEP)
        except (OSError, ValueError) as e:
            status, rh, out = 0, [], ("보내지 못했습니다 — %s" % e).encode("utf-8")
        rec = {"method": x["method"], "path": url, "query": "", "headers": list(hd.items()), "body": x.get("body", ""),
               "rule": "", "rule_name": "다시 보내기 ← #%d" % x["seq"], "kind": "replay", "status": status,
               "resp": out.decode("utf-8", "replace"), "resp_headers": rh, "ms": int((time.time() - t0) * 1000)}
        self._rec(rec)
        return {"status": status, "ms": rec["ms"], "resp": rec["resp"][:4000], "seq": rec["seq"]}

    def verify(self, seq, secret, header, scheme="hex", algo="sha256"):
        """서명 확인 — 기록한 원본 본문을 secret 으로 HMAC 해 header 값과 견준다. secret 은 남기지 않는다.
        scheme: hex(GitHub sha256=… 도) · base64(Shopify·카페24 류) · stripe(t=…,v1=… — 「t.본문」 을 서명)."""
        x = self._item(int(seq))
        if not secret:
            raise ValueError("비밀 키(secret)를 넣어 주세요")
        if algo not in ("sha256", "sha1", "sha512"):
            raise ValueError("알고리즘은 sha256·sha1·sha512")
        got = next((v for k, v in x.get("headers") or [] if k.lower() == str(header or "").strip().lower()), None)
        if got is None:
            raise ValueError("그 헤더가 이 요청에 없습니다: %s" % header)
        body, key, dig = self.raw_of(x), str(secret).encode("utf-8"), getattr(hashlib, algo)
        if x.get("size", 0) > KEEP:
            raise ValueError("본문이 %dKB 를 넘어 앞부분만 남아 있어 확인할 수 없습니다" % (KEEP // 1024))
        if scheme == "stripe":
            parts = dict(p.split("=", 1) for p in got.split(",") if "=" in p)
            t, sig = parts.get("t", ""), parts.get("v1", "")
            want = hmac.new(key, t.encode() + b"." + body, dig).hexdigest()
            ok = bool(sig) and hmac.compare_digest(want, sig)
            return {"ok": ok, "expected": want, "got": sig, "note": "t=%s" % t}
        mac = hmac.new(key, body, dig).digest()
        want = base64.b64encode(mac).decode() if scheme == "base64" else mac.hex()
        g = got.strip()
        if scheme != "base64" and "=" in g and g.split("=", 1)[0].lower() in ("sha1", "sha256", "sha512"):
            g = g.split("=", 1)[1]                                # GitHub 「sha256=…」
        ok = hmac.compare_digest(want.lower() if scheme != "base64" else want, g.lower() if scheme != "base64" else g)
        return {"ok": ok, "expected": want, "got": g}

    @staticmethod
    def _reply(h, status, headers, data):
        h.send_response(status)
        for k, v in headers:
            h.send_header(k, v)
        h.send_header("Content-Length", str(len(data)))
        h.end_headers()
        if h.command != "HEAD" and data:
            h.wfile.write(data)

    def _webhook(self, wh, ctx, name):
        if wh.get("delay"):
            time.sleep(wh["delay"] / 1000.0)
        t0, url = time.time(), render(wh["url"], ctx)
        body = render(wh.get("body") or "", ctx)
        rec = {"method": wh.get("method") or "POST", "path": url, "query": "", "headers": [], "body": body[:KEEP],
               "rule": "", "rule_name": "웹훅 ← " + (name or ""), "kind": "webhook"}
        if not re.match(r"^https?://", url):
            rec.update(status=0, resp="웹훅 주소는 http:// 나 https:// 로", ms=0)
            return self._rec(rec)
        ct = "application/json; charset=utf-8" if body.strip()[:1] in ("{", "[") else "text/plain; charset=utf-8"
        rq = urllib.request.Request(url, data=body.encode("utf-8") if rec["method"] not in ("GET", "HEAD") else None,
                                    method=rec["method"], headers={"Content-Type": ct, "User-Agent": "DnC-Mock"})
        try:
            with urllib.request.urlopen(rq, timeout=20) as r:
                rec.update(status=r.status, resp=r.read(KEEP).decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            rec.update(status=e.code, resp=e.read(KEEP).decode("utf-8", "replace"))
        except (OSError, ValueError) as e:
            rec.update(status=0, resp="보내지 못했습니다 — %s" % e)
        rec["ms"] = int((time.time() - t0) * 1000)
        self._rec(rec)
