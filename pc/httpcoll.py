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
import hashlib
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
