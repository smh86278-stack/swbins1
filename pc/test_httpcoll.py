""".http 환경 파일 · OAuth2 토큰(httpcoll) 시험 — 가짜 토큰 서버로. python -m unittest test_httpcoll"""
import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import httpcoll  # noqa: E402

SEEN = []


class FakeAuth(BaseHTTPRequestHandler):
    """grant 마다 다른 토큰. refresh_token 'dead' 는 거절. code 'good' 만 받는다(PKCE 면 verifier 확인)."""
    n = 0

    def log_message(self, *a):
        pass

    def do_POST(self):
        form = dict(urllib.parse.parse_qsl(self.rfile.read(int(self.headers["Content-Length"])).decode()))
        SEEN.append({"form": form, "auth": self.headers.get("Authorization")})
        FakeAuth.n += 1
        g = form.get("grant_type")
        if g == "refresh_token" and form.get("refresh_token") == "dead":
            return self._out(400, {"error": "invalid_grant"})
        if g == "authorization_code":
            if form.get("code") != "good":
                return self._out(400, {"error": "bad code"})
            if form.get("code_verifier") is not None:
                FakeAuth.verifier = form["code_verifier"]
        self._out(200, {"access_token": "%s-%d" % (g, FakeAuth.n), "refresh_token": "r%d" % FakeAuth.n,
                        "expires_in": self.server.life, "token_type": "Bearer"})

    def _out(self, code, d):
        b = json.dumps(d).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


class HttpCollTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), FakeAuth)
        cls.srv.life = 3600
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = "http://127.0.0.1:%d/token" % cls.srv.server_port

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        SEEN.clear()
        self.srv.life = 3600
        self.tmp = tempfile.mkdtemp(prefix="hc-")
        self.root = os.path.join(self.tmp, "proj")
        os.makedirs(os.path.join(self.root, "api", "mall"))
        self.write("http-client.env.json", {
            "dev": {"host": "https://dev.example", "mall": "shop1", "Security": {"Auth": {
                "cc": {"Type": "OAuth2", "Grant Type": "Client Credentials", "Token URL": "{{tokenUrl}}", "Client ID": "id-{{mall}}", "Scope": "read"},
                "body": {"Type": "OAuth2", "Grant Type": "Client Credentials", "Token URL": "{{tokenUrl}}", "Client ID": "c", "Client Secret": "s",
                         "Client Credentials": "in body", "Custom Request Parameters": {"audience": "api"}},
                "code": {"Type": "OAuth2", "Grant Type": "Authorization Code", "Token URL": "{{tokenUrl}}", "Auth URL": "https://auth.example/authorize",
                         "Client ID": "c", "PKCE": True},
                "rt": {"Type": "OAuth2", "Grant Type": "Refresh Token", "Token URL": "{{tokenUrl}}", "Client ID": "c"}}}},
            "prod": {"host": "https://prod.example"}})
        self.write("http-client.private.env.json", {"dev": {"tokenUrl": self.url, "Security": {"Auth": {
            "cc": {"Client Secret": "sec"}, "rt": {"Refresh Token": "first"}}}}})
        self.tok = httpcoll.Tokens(os.path.join(self.tmp, "data", "oauth.json"), lambda s: "X" + s, lambda s: s[1:], 8620)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, name, d, sub=""):
        with open(os.path.join(self.root, sub, name), "w", encoding="utf-8") as f:
            json.dump(d, f)

    def cfg(self, aid, env="dev"):
        return httpcoll.auth_cfg(self.root, "api/mall/orders.http", env, aid)

    def test_envs_merge_and_walk_up(self):
        v = httpcoll.envs(self.root, "api/mall/orders.http")
        self.assertEqual(sorted(v["envs"]), ["dev", "prod"])
        self.assertEqual(v["envs"]["dev"]["host"], "https://dev.example")
        self.assertEqual(v["envs"]["dev"]["tokenUrl"], self.url)             # private 값이 합쳐진다
        self.assertNotIn("Security", v["envs"]["dev"])
        self.assertEqual(sorted(v["auth"]["dev"]), ["body", "cc", "code", "rt"])
        self.write("http-client.env.json", {"dev": {"host": "https://near"}}, "api")   # 가까운 파일이 이긴다
        self.assertEqual(httpcoll.envs(self.root, "api/mall/orders.http")["envs"]["dev"]["host"], "https://near")

    def test_gitignore_warning(self):
        subprocess.run(["git", "init", "-q", self.root], check=True)
        self.assertIn(".gitignore", httpcoll.envs(self.root, "x.http")["warn"])
        with open(os.path.join(self.root, ".gitignore"), "w") as f:
            f.write("http-client.private.env.json\n")
        self.assertEqual(httpcoll.envs(self.root, "x.http")["warn"], "")

    def test_client_credentials_cached_and_basic(self):
        c = self.cfg("cc")
        self.assertEqual(c["Client ID"], "id-shop1")                         # {{변수}} 바꿈
        r = self.tok.token("dev", "cc", c)
        self.assertTrue(r["token"].startswith("client_credentials-"))
        self.assertEqual(SEEN[-1]["auth"], "Basic " + base64.b64encode(b"id-shop1:sec").decode())
        self.assertEqual(SEEN[-1]["form"]["scope"], "read")
        self.assertEqual(self.tok.token("dev", "cc", c)["how"], "저장해 둔 토큰")
        self.assertEqual(len(SEEN), 1)
        again = httpcoll.Tokens(self.tok.path, self.tok.protect, self.tok.unprotect)   # 남긴 것(감싼 채)을 다시 읽는다
        self.assertEqual(again.token("dev", "cc", c)["token"], r["token"])
        with open(self.tok.path, encoding="utf-8") as f:
            self.assertTrue(json.load(f)["blob"].startswith("X"))
        self.assertTrue(again.status("dev", "cc", c)["have"])
        again.forget("dev", "cc", c)
        self.assertFalse(again.status("dev", "cc", c)["have"])

    def test_in_body_and_custom_params(self):
        self.tok.token("dev", "body", self.cfg("body"))
        f = SEEN[-1]
        self.assertIsNone(f["auth"])
        self.assertEqual((f["form"]["client_id"], f["form"]["client_secret"], f["form"]["audience"]), ("c", "s", "api"))

    def test_expired_uses_refresh_then_falls_back(self):
        self.srv.life = 10                                                   # 만료 60초 전부터 갱신 → 바로 갱신 대상
        c = self.cfg("cc")
        self.tok.token("dev", "cc", c)
        r = self.tok.token("dev", "cc", c)
        self.assertEqual(r["how"], "갱신 토큰으로 새로 받음")
        self.assertEqual(SEEN[-1]["form"]["grant_type"], "refresh_token")
        k = self.tok.key("dev", "cc", c)
        self.tok.mem[k].update(refresh="dead", exp=0)                        # 갱신 토큰이 죽으면 처음부터
        r = self.tok.token("dev", "cc", c)
        self.assertEqual(r["how"], "새로 받음")

    def test_refresh_token_grant(self):
        r = self.tok.token("dev", "rt", self.cfg("rt"))
        self.assertEqual(SEEN[-1]["form"]["refresh_token"], "first")
        self.assertTrue(r["token"].startswith("refresh_token-"))
        self.tok.mem[self.tok.key("dev", "rt", self.cfg("rt"))]["exp"] = 0
        self.tok.token("dev", "rt", self.cfg("rt"))
        self.assertNotEqual(SEEN[-1]["form"]["refresh_token"], "first")      # 새로 받은 갱신 토큰을 쓴다

    def test_authorization_code_pkce_state_once(self):
        c = self.cfg("code")
        r = self.tok.token("dev", "code", c)
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(r["need_auth"]).query))
        self.assertEqual(q["redirect_uri"], "http://127.0.0.1:8620/oauth/cb")
        self.assertEqual(q["state"], r["state"])
        with self.assertRaises(ValueError):
            self.tok.finish(r["state"], "bad")                               # 틀린 code — state 는 써 버림
        with self.assertRaises(ValueError):
            self.tok.finish(r["state"], "good")
        r = self.tok.token("dev", "code", c)
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(r["need_auth"]).query))
        self.assertTrue(self.tok.finish(r["state"], "good"))
        want = base64.urlsafe_b64encode(hashlib.sha256(FakeAuth.verifier.encode()).digest()).decode().rstrip("=")
        self.assertEqual(q["code_challenge"], want)
        self.assertTrue(self.tok.token("dev", "code", c)["token"].startswith("authorization_code-"))

    def test_errors(self):
        with self.assertRaises(ValueError):
            self.cfg("nope")
        with self.assertRaises(ValueError):
            self.cfg("cc", env="prod")
        with self.assertRaises(ValueError):
            self.tok.token("dev", "x", {"Token URL": "file:///etc/passwd", "Grant Type": "Client Credentials"})


if __name__ == "__main__":
    unittest.main()
