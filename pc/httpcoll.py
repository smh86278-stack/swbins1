"""작업대 .http — 환경 파일 · OAuth2 토큰 자동 받기·갱신 (12-15, Bruno·PhpStorm HTTP Client 에서 기능만).

환경 파일은 PhpStorm 과 같은 모양 — .http 파일 폴더에서 작업 폴더 맨 위까지 올라가며 가까운 것을 쓴다:
  http-client.env.json          {"dev": {"host": "https://…", "mall": "abc"}, "prod": {…}}
  http-client.private.env.json  같은 모양, 비밀 값(client secret·refresh token) — git 에 올리지 않게(.gitignore 경고)
OAuth2 는 환경 안 "Security": {"Auth": {"<id>": {…}}} 에 적고 요청에서 {{$auth.token("<id>")}} 로 쓴다:
  "Type": "OAuth2", "Grant Type": "Client Credentials" | "Password" | "Authorization Code" | "Refresh Token",
  "Token URL", "Auth URL"(Authorization Code), "Redirect URL"(없으면 http://127.0.0.1:<메신저>/oauth/cb),
  "Client ID", "Client Secret", "Scope", "Username", "Password", "Refresh Token"(처음 한 번 넣는 갱신 토큰),
  "Client Credentials": "basic"(기본) | "in body", "PKCE": true, "Custom Request Parameters": {"키": "값"}
  값 안의 {{변수}} 는 같은 환경 값으로 바꾼다.
받은 토큰은 이 PC 에만(윈도는 DPAPI 로 감싸 LOCALDATA/oauth-tokens.json, 그 밖은 메모리만), 만료 60초 전부터 갱신 토큰으로 새로 받는다.
"""
import base64
import codecs
import hashlib
import http.client
import http.cookiejar
import json
import os
import re
import secrets
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

ENV_FILE, PRIV_FILE = "http-client.env.json", "http-client.private.env.json"
VAR_RE = re.compile(r"\{\{\s*([\w.-]+)\s*\}\}")
EARLY = 60                                    # 만료 이만큼(초) 전부터 새로 받는다
PENDING_TTL = 600


def _read(p):
    try:
        with open(p, encoding="utf-8-sig") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _norm(p):
    return os.path.normcase(os.path.normpath(p))


def env_files(root_path, rel):
    """.http 파일 폴더 → 작업 폴더 맨 위로 올라가며 처음 만나는 env·private 파일 경로(없으면 None)."""
    root = os.path.normpath(root_path)
    d = os.path.normpath(os.path.join(root, os.path.dirname(str(rel or "").replace("/", os.sep))))
    if not (_norm(d) == _norm(root) or _norm(d).startswith(_norm(root) + os.sep)):
        d = root
    pub = priv = None
    while True:
        if not pub and os.path.isfile(os.path.join(d, ENV_FILE)):
            pub = os.path.join(d, ENV_FILE)
        if not priv and os.path.isfile(os.path.join(d, PRIV_FILE)):
            priv = os.path.join(d, PRIV_FILE)
        if _norm(d) == _norm(root) or (pub and priv):
            break
        up = os.path.dirname(d)
        if up == d:
            break
        d = up
    return pub, priv


def _merge(a, b):
    out = dict(a)
    for k, v in b.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def envs(root_path, rel):
    """→ {files:[…], envs:{이름: {변수}}, auth:{이름: [id…]}, warn}. 변수에는 Security 를 뺀다."""
    pub, priv = env_files(root_path, rel)
    a, b = _read(pub) if pub else {}, _read(priv) if priv else {}
    names = [n for n in list(a) + [x for x in b if x not in a] if isinstance(a.get(n, b.get(n)), dict)]
    out, auth = {}, {}
    for n in names:
        e = _merge(a.get(n) or {}, b.get(n) or {}) if isinstance(a.get(n, {}), dict) and isinstance(b.get(n, {}), dict) else {}
        out[n] = {k: v if isinstance(v, str) else json.dumps(v, ensure_ascii=False) for k, v in e.items()
                  if k != "Security" and not isinstance(v, dict)}
        au = ((e.get("Security") or {}).get("Auth") or {}) if isinstance(e.get("Security"), dict) else {}
        auth[n] = [k for k, v in au.items() if isinstance(v, dict)]
    warn = ""
    if priv and _tracked_or_unignored(priv):
        warn = "%s 가 .gitignore 에 없습니다 — 비밀 값이 git 에 올라갈 수 있어요" % PRIV_FILE
    return {"files": [p for p in (pub, priv) if p], "envs": out, "auth": auth, "warn": warn}


def _tracked_or_unignored(p):
    d = os.path.dirname(p)
    try:
        r = subprocess.run(["git", "-C", d, "check-ignore", "-q", p], capture_output=True, timeout=10,
                           creationflags=0x08000000 if os.name == "nt" else 0)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 1                       # 0 = 무시됨, 1 = 무시 안 됨, 128 = git 저장소 아님


def auth_cfg(root_path, rel, env, aid):
    pub, priv = env_files(root_path, rel)
    a, b = _read(pub) if pub else {}, _read(priv) if priv else {}
    e = _merge(a.get(env) or {}, b.get(env) or {}) if isinstance(a.get(env, {}), dict) and isinstance(b.get(env, {}), dict) else {}
    if not e:
        raise ValueError("환경 「%s」가 없습니다" % env)
    c = ((e.get("Security") or {}).get("Auth") or {}).get(aid) if isinstance(e.get("Security"), dict) else None
    if not isinstance(c, dict):
        raise ValueError("환경 「%s」의 Security.Auth 에 「%s」가 없습니다" % (env, aid))
    vars_ = {k: v for k, v in e.items() if isinstance(v, str)}
    sub = lambda s: VAR_RE.sub(lambda m: vars_.get(m.group(1), m.group(0)), s) if isinstance(s, str) else s
    c = {k: (sub(v) if not isinstance(v, dict) else {kk: sub(vv) for kk, vv in v.items()}) for k, v in c.items()}
    if str(c.get("Type") or "OAuth2").lower() != "oauth2":
        raise ValueError("「%s」는 OAuth2 가 아닙니다" % aid)
    if not c.get("Token URL"):
        raise ValueError("「%s」에 Token URL 이 없습니다" % aid)
    return c


def _post_form(url, form, basic=None, timeout=30):
    if not re.match(r"^https?://", str(url), re.I):
        raise ValueError("Token URL 은 http(s) 주소여야 합니다")
    data = urllib.parse.urlencode({k: v for k, v in form.items() if v not in (None, "")}).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Content-Type", "application/x-www-form-urlencoded")
    req.add_header("Accept", "application/json")
    if basic:
        req.add_header("Authorization", "Basic " + base64.b64encode(("%s:%s" % basic).encode("utf-8")).decode("ascii"))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read(1024 * 1024).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        body = e.read(64 * 1024).decode("utf-8", "replace")
        raise ValueError("토큰을 받지 못했습니다(HTTP %d): %s" % (e.code, body[:400]))
    except (urllib.error.URLError, OSError) as e:
        raise ValueError("토큰 주소에 닿지 못했습니다: %s" % getattr(e, "reason", e))
    try:
        d = json.loads(body)
    except ValueError:
        d = dict(urllib.parse.parse_qsl(body))                   # 옛 서버는 폼 모양으로 답한다
    if not isinstance(d, dict) or not d.get("access_token"):
        raise ValueError("답에 access_token 이 없습니다: %s" % body[:400])
    return d


class Tokens:
    def __init__(self, path, protect=None, unprotect=None, port=8620):
        self.path, self.protect, self.unprotect, self.port = path, protect, unprotect, port
        self.lock = threading.RLock()
        self.mem = self._load()
        self.pending = {}                  # state → {key, cfg, verifier, at}
        self.done = {}                     # key → 마지막 오류(인가 코드 흐름)

    # ---------- 남기기(윈도 DPAPI 만)
    def _load(self):
        if not (self.path and self.unprotect):
            return {}
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.loads(self.unprotect(json.load(f)["blob"]))
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    def _save(self):
        if not (self.path and self.protect):
            return
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path + ".tmp", "w", encoding="utf-8") as f:
                json.dump({"blob": self.protect(json.dumps(self.mem))}, f)
            os.replace(self.path + ".tmp", self.path)
        except Exception:
            pass

    @staticmethod
    def key(env, aid, c):
        return hashlib.sha1(json.dumps([env, aid, c.get("Token URL"), c.get("Client ID"), c.get("Scope"), c.get("Username")],
                                       ensure_ascii=False).encode("utf-8")).hexdigest()[:20]

    def _store(self, k, d):
        try:
            life = int(float(d.get("expires_in") or 3600))
        except (TypeError, ValueError):
            life = 3600
        exp = int(time.time()) + max(30, life)
        with self.lock:
            old = self.mem.get(k) or {}
            self.mem[k] = {"access": d["access_token"], "refresh": d.get("refresh_token") or old.get("refresh") or "",
                           "exp": exp, "type": d.get("token_type") or "Bearer", "at": int(time.time())}
            self._save()
        return self.mem[k]

    def _client(self, c, form):
        how = str(c.get("Client Credentials") or "basic").lower()
        if how == "in body":
            form.update(client_id=c.get("Client ID"), client_secret=c.get("Client Secret"))
            return None
        if how == "none":
            form.update(client_id=c.get("Client ID"))
            return None
        return (c.get("Client ID") or "", c.get("Client Secret") or "")

    def _extra(self, c, form):
        x = c.get("Custom Request Parameters")
        if isinstance(x, dict):
            form.update({str(k): str(v) for k, v in x.items()})
        return form

    # ---------- 받기
    def token(self, env, aid, c, force=False):
        """→ {token, type, exp, how} 또는 {need_auth: url, state} (인가 코드 흐름에서 처음 받을 때)."""
        k = self.key(env, aid, c)
        cur = (self.mem.get(k) or {}) if not force else {}
        now = int(time.time())
        if cur.get("access") and cur.get("exp", 0) - EARLY > now:
            return {"token": cur["access"], "type": cur["type"], "exp": cur["exp"], "how": "저장해 둔 토큰"}
        refresh = (self.mem.get(k) or {}).get("refresh") or c.get("Refresh Token")
        if refresh:
            try:
                form = self._extra(c, {"grant_type": "refresh_token", "refresh_token": refresh})
                t = self._store(k, _post_form(c["Token URL"], form, self._client(c, form)))
                return {"token": t["access"], "type": t["type"], "exp": t["exp"], "how": "갱신 토큰으로 새로 받음"}
            except ValueError:
                with self.lock:                                       # 갱신 토큰이 죽었으면 버리고 처음부터
                    (self.mem.get(k) or {}).pop("refresh", None)
                if str(c.get("Grant Type") or "").lower() == "refresh token":
                    raise
        g = str(c.get("Grant Type") or "Client Credentials").lower()
        if g == "client credentials":
            form = self._extra(c, {"grant_type": "client_credentials", "scope": c.get("Scope")})
        elif g == "password":
            form = self._extra(c, {"grant_type": "password", "username": c.get("Username"), "password": c.get("Password"), "scope": c.get("Scope")})
        elif g == "authorization code":
            return self.begin(k, c)
        elif g == "refresh token":
            raise ValueError("「Refresh Token」 값이 없습니다 — private 환경 파일에 처음 받은 갱신 토큰을 넣어 주세요")
        else:
            raise ValueError("이 Grant Type 은 아직 못 씁니다: %s" % c.get("Grant Type"))
        t = self._store(k, _post_form(c["Token URL"], form, self._client(c, form)))
        return {"token": t["access"], "type": t["type"], "exp": t["exp"], "how": "새로 받음"}

    def redirect(self, c):
        return c.get("Redirect URL") or "http://127.0.0.1:%d/oauth/cb" % self.port

    def begin(self, k, c):
        if not c.get("Auth URL"):
            raise ValueError("Authorization Code 는 Auth URL 이 있어야 합니다")
        st = secrets.token_urlsafe(24)
        q = {"response_type": "code", "client_id": c.get("Client ID"), "redirect_uri": self.redirect(c), "state": st}
        if c.get("Scope"):
            q["scope"] = c["Scope"]
        ver = None
        if c.get("PKCE") in (True, "true", "S256"):
            ver = secrets.token_urlsafe(48)
            q.update(code_challenge=base64.urlsafe_b64encode(hashlib.sha256(ver.encode()).digest()).decode().rstrip("="), code_challenge_method="S256")
        with self.lock:
            now = time.time()
            for s in [s for s, v in self.pending.items() if now - v["at"] > PENDING_TTL]:
                self.pending.pop(s, None)
            self.pending[st] = {"key": k, "cfg": c, "verifier": ver, "at": now}
            self.done.pop(k, None)
        url = c["Auth URL"] + ("&" if "?" in c["Auth URL"] else "?") + urllib.parse.urlencode(q)
        return {"need_auth": url, "state": st, "redirect": self.redirect(c)}

    def finish(self, state, code):
        """콜백(/oauth/cb) 또는 붙여 넣은 code — state 는 한 번만 쓴다."""
        with self.lock:
            p = self.pending.pop(str(state or ""), None)
        if not p or time.time() - p["at"] > PENDING_TTL:
            raise ValueError("이미 쓴 요청이거나 10분이 지났습니다 — 다시 보내 주세요")
        c = p["cfg"]
        form = self._extra(c, {"grant_type": "authorization_code", "code": code, "redirect_uri": self.redirect(c)})
        if p["verifier"]:
            form["code_verifier"] = p["verifier"]
        try:
            self._store(p["key"], _post_form(c["Token URL"], form, self._client(c, form)))
            self.done[p["key"]] = ""
        except ValueError as e:
            self.done[p["key"]] = str(e)
            raise
        return True

    def status(self, env, aid, c):
        """화면용 — 토큰이 있나·언제 끝나나(토큰 값은 안 준다)."""
        t = self.mem.get(self.key(env, aid, c)) or {}
        return {"have": bool(t.get("access")), "exp": t.get("exp"), "refresh": bool(t.get("refresh") or c.get("Refresh Token")),
                "err": self.done.get(self.key(env, aid, c)) or ""}

    def forget(self, env, aid, c):
        with self.lock:
            self.mem.pop(self.key(env, aid, c), None)
            self._save()


# ── 요청 보내기 (12-23 Postman 과 견줘 고침) ─────────────────────────────────────────────
# 쿠키 이어 가기 · 넘겨주기(307·308 은 그대로, 다른 서버면 인증 빼기) · 한글 주소 · 압축 풀기 · 글자표 알아내기 · 파일 올리기

HTTP_MAX = 2 * 1024 * 1024                    # 응답은 여기까지만 보여 준다
UPLOAD_MAX = SAVE_MAX = 100 * 1024 * 1024      # 올릴 파일 · 「>> 파일」 로 받아 둘 응답
TIMEOUT, TIMEOUT_MAX = 60, 600                # 초 — 요청 위에 「# @timeout 120」
JARS, JARS_LOCK = {}, threading.Lock()        # 작업 폴더 → 쿠키(메모리에만, 메신저를 다시 켜면 비움)


def jar(key):
    with JARS_LOCK:
        return JARS.setdefault(str(key or ""), http.cookiejar.CookieJar())


def clear_cookies(key):
    j = jar(key)
    n = len(list(j))
    j.clear()
    return n


def ascii_url(url):
    """한글·빈칸이 든 주소 → 보낼 수 있는 주소. 이미 %XX 로 적은 것은 그대로 둔다."""
    p = urllib.parse.urlsplit(url)
    host = p.netloc
    if not host.isascii():
        at = host.rfind("@") + 1
        name, sep, port = host[at:].partition(":")
        host = host[:at] + name.encode("idna").decode("ascii") + sep + port
    q = lambda x: urllib.parse.quote(x, safe="%/:=&?~#+!$,;'@()*[]{}|^`\\\"<>-._").translate(BAD)    # noqa: E731
    return urllib.parse.urlunsplit((p.scheme, host, q(p.path), q(p.query), ""))


BAD = {ord(c): "%%%02X" % ord(c) for c in '"<>\\^`{|}'}


def _origin(url):
    p = urllib.parse.urlsplit(url)
    return p.scheme.lower(), (p.hostname or "").lower(), p.port or (443 if p.scheme.lower() == "https" else 80)


class _Redirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, follow=True):
        self.follow, self.chain = follow, []

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not self.follow or not re.match(r"^https?://", newurl, re.I) or len(self.chain) >= 10:
            return None                                                     # 그 응답을 그대로 보여 준다
        newurl, m, data = ascii_url(newurl), req.get_method(), req.data
        if (code == 303 and m != "HEAD") or (code in (301, 302) and m == "POST"):
            m, data = "GET", None
        hs = dict(req.headers)
        if data is None:
            hs = {k: v for k, v in hs.items() if k.lower() not in ("content-length", "content-type", "content-encoding", "transfer-encoding")}
        hs = {k: v for k, v in hs.items() if k.lower() != "host"}
        if _origin(req.full_url) != _origin(newurl):                        # 다른 서버에 토큰·쿠키를 넘기지 않는다(curl·브라우저와 같게)
            hs = {k: v for k, v in hs.items() if k.lower() not in ("authorization", "cookie", "proxy-authorization")}
        self.chain.append([code, newurl])
        return urllib.request.Request(newurl, data=data, headers=hs, method=m, origin_req_host=req.origin_req_host, unverifiable=True)

    http_error_308 = urllib.request.HTTPRedirectHandler.http_error_302      # 파이썬 3.10 에는 308 이 없다


class Many(str):
    """같은 이름의 머리말 여러 줄 — urllib 는 이름마다 값 하나뿐이라, 값 하나처럼 넘기고 보낼 때 줄마다 나눈다."""
    vals = ()


def _many(cls):
    class Conn(cls):
        def putheader(self, header, *values):
            for v in getattr(values[0], "vals", None) or values[:1]:
                if isinstance(v, str) and not v.isascii():
                    v = v.encode("utf-8")                                   # 한글 값 — http.client 는 latin-1 만 받는다
                super().putheader(header, v)
    return Conn


class _Http(urllib.request.HTTPHandler):
    def do_open(self, http_class, req, **kw):
        return super().do_open(_many(http_class), req, **kw)


class _Https(urllib.request.HTTPSHandler):
    def do_open(self, http_class, req, **kw):
        return super().do_open(_many(http_class), req, **kw)


def head_dict(headers):
    """{이름: 값} 또는 [[이름, 값]…] → {이름: 값 | Many}. 이름은 대소문자를 안 가리고 합친다."""
    seen = {}
    for k, v in headers.items() if isinstance(headers, dict) else (h for h in headers or [] if isinstance(h, (list, tuple)) and len(h) == 2):
        if re.match(r"^[\w-]{1,100}$", str(k), re.A):
            seen.setdefault(str(k).lower(), [str(k), []])[1].append(str(v)[:8000])
    hs = {}
    for name, vals in seen.values():
        hs[name] = vals[0]
        if len(vals) > 1:
            hs[name] = Many(", ".join(vals))
            hs[name].vals = tuple(vals)
    return hs


def _inflate(raw, enc, most=HTTP_MAX):
    """gzip·deflate 풀기 — most+1 까지만(작은 응답이 크게 부푸는 것 막기). 못 풀면 그대로."""
    for wb in {"gzip": (31,), "x-gzip": (31,), "deflate": (15, -15)}.get(enc, ()):
        try:
            return zlib.decompressobj(wb).decompress(raw, most + 1), True
        except zlib.error:
            pass
    return raw, False


def _try(raw, cs):
    try:
        return codecs.getincrementaldecoder(cs)("strict").decode(raw)       # 끝이 잘린 글자는 틀린 것으로 안 친다
    except (UnicodeDecodeError, LookupError):
        return None


def decode_body(raw, ctype):
    """응답 → (글, 글자표, 이진인가). 머리말 charset → BOM → XML·HTML 안의 표시 → UTF-8 → CP949 차례."""
    kind = ctype.split(";")[0].strip().lower()
    if re.match(r"^(image/(?!svg)|audio/|video/|font/)|^application/(pdf|zip|gzip|x-7z|x-rar|vnd\.(ms-|openxml))", kind) or (b"\0" in raw[:4096] and raw[:2] not in (b"\xff\xfe", b"\xfe\xff")
                                                                                                                      and not re.search(r"utf-?(16|32)", ctype, re.I)):
        return "", "", True
    m = re.search(r"charset=[\"']?([\w-]+)", ctype, re.I)
    cands = [m.group(1)] if m else []
    cands += ["utf-8-sig"] if raw[:3] == b"\xef\xbb\xbf" else ["utf-16"] if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else []
    d = re.search(rb"<\?xml[^>]*encoding=[\"']([\w-]+)|<meta[^>]*charset=[\"']?([\w-]+)", raw[:2048], re.I)
    if d and not m:
        cands.append((d.group(1) or d.group(2)).decode("ascii"))
    for c in cands + ["utf-8", "cp949"]:
        c = "cp949" if c.lower().replace("_", "-") in ("euc-kr", "ks-c-5601-1987", "ksc5601", "x-windows-949", "ms949") else c      # EUC-KR 이라 적고 CP949 를 보내는 곳이 많다
        t = _try(raw, c)
        if t is not None:
            return t, c, False
    try:
        return raw.decode(cands[0] if cands else "utf-8", "replace"), "", False
    except LookupError:
        return raw.decode("utf-8", "replace"), "", False


def build_body(body, parts, path_of, crlf=False):
    """parts: [{text} | {file: 작업 폴더 기준 경로}] → bytes. 파일은 바이트 그대로. crlf 면 글 부분의 줄바꿈을 CRLF 로(multipart 규격)."""
    if not parts:
        return body.encode("utf-8") if isinstance(body, str) and body != "" else None
    out, size = [], 0
    for p in parts:
        if p.get("file") is not None:
            full = path_of(str(p["file"]))
            if isinstance(full, bytes):                                      # 원격(SSH) 폴더 — 이미 읽어 온 것
                size += len(full)
                if size > UPLOAD_MAX:
                    raise ValueError("올릴 파일이 너무 큽니다(100MB 까지)")
                out.append(full)
                continue
            if not os.path.isfile(full):
                raise ValueError("올릴 파일이 없습니다: %s" % p["file"])
            size += os.path.getsize(full)
            if size > UPLOAD_MAX:
                raise ValueError("올릴 파일이 너무 큽니다(100MB 까지)")
            with open(full, "rb") as f:
                out.append(f.read())
        else:
            t = str(p.get("text") or "").replace("\r\n", "\n")
            out.append((t.replace("\n", "\r\n") if crlf else t).encode("utf-8"))
    return b"".join(out)


def send(method, url, headers=None, body=None, parts=None, path_of=None, timeout=None, cookies=None, follow=True, save=None):
    """요청 하나 — http·https 만, 응답은 2MB 까지. cookies 는 CookieJar(None 이면 쿠키를 이어 가지 않는다).
    save(bytes) → 저장 결과 — 있으면 응답을 100MB 까지 통째로 받아 넘긴다(결과는 saved, 못 하면 save_err)."""
    method = str(method or "GET").upper()
    if not re.match(r"^[A-Z]{3,10}$", method):
        raise ValueError("메서드가 이상합니다")
    url = str(url or "").strip()
    if not re.match(r"^https?://", url, re.I):
        raise ValueError("http:// 나 https:// 로 시작하는 주소만 보냅니다")
    try:
        url = ascii_url(url)
        timeout = min(max(float(timeout or TIMEOUT), 0.1), TIMEOUT_MAX)
    except ValueError as e:                                                  # UnicodeError 도 ValueError
        raise ValueError("주소나 시간 제한을 읽지 못했습니다: %s" % e)
    hs, most = head_dict(headers), SAVE_MAX if save else HTTP_MAX
    for k in list(hs):
        if k.lower() == "accept-encoding":                                   # br·zstd 는 여기서 못 푼다 — 풀 수 있는 것만 달라고 한다
            ok = [x.strip() for x in hs[k].split(",") if x.split(";")[0].strip().lower() in ("gzip", "x-gzip", "deflate", "identity")]
            hs[k] = ", ".join(ok) or "identity"
    ct = next((v for k, v in hs.items() if k.lower() == "content-type"), "")
    data = build_body(body, parts, path_of, crlf=ct.lower().startswith("multipart/"))
    red = _Redirect(follow)
    op = urllib.request.build_opener(red, _Http(), _Https(), *([urllib.request.HTTPCookieProcessor(cookies)] if cookies is not None else []))
    t0 = time.time()
    try:
        req = urllib.request.Request(url, data=data, headers=hs, method=method)
        try:
            resp = op.open(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            resp = e
        with resp:
            code, reason = resp.status if hasattr(resp, "status") and resp.status else resp.code, resp.reason
            rh = list(resp.headers.items()) if resp.headers else []
            raw = resp.read(most + 1)
    except TimeoutError:
        raise ValueError("%g초 안에 답이 없습니다 — 요청 위에 「# @timeout 초」로 늘릴 수 있습니다(%d초까지)" % (timeout, TIMEOUT_MAX))
    except (urllib.error.URLError, OSError, ValueError, http.client.HTTPException) as e:
        why = getattr(e, "reason", e)
        if isinstance(why, TimeoutError):
            raise ValueError("%g초 안에 답이 없습니다 — 요청 위에 「# @timeout 초」로 늘릴 수 있습니다(%d초까지)" % (timeout, TIMEOUT_MAX))
        raise ValueError("보내지 못했습니다: %s" % (why or type(e).__name__))
    ms = int((time.time() - t0) * 1000)
    size, cut = len(raw), len(raw) > HTTP_MAX
    head = lambda n: next((v for k, v in rh if k.lower() == n), "")         # noqa: E731
    whole = size <= most
    raw, _ = _inflate(raw, head("content-encoding").strip().lower(), most)
    cut = cut or len(raw) > HTTP_MAX
    ctype = head("content-type")
    text, cs, binary = decode_body(raw[:HTTP_MAX], ctype)
    more = {}
    if save:
        try:
            if not whole or len(raw) > most:
                raise ValueError("응답이 100MB 를 넘어 저장하지 않았습니다")
            more["saved"] = save(raw)
        except (OSError, ValueError) as e:                                   # 요청은 이미 갔다 — 응답은 보여 주고 저장만 안 됐다고 알린다
            more["save_err"] = "응답을 저장하지 못했습니다: %s" % e
    return {**more, "status": code, "reason": str(reason or ""), "headers": [[k, v] for k, v in rh][:200], "body": text, "ms": ms, "size": size,
            "cut": cut, "type": ctype, "charset": cs, "binary": binary, "redirects": red.chain}
