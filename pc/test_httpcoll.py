""".http 환경 파일 · OAuth2 토큰(httpcoll) 시험 — 가짜 토큰 서버로. python -m unittest test_httpcoll"""
import base64
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
from unittest import mock
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import httpcoll  # noqa: E402
import ide  # noqa: E402
import remote  # noqa: E402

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


class Site(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def go(self):
        n = int(self.headers.get("Content-Length") or 0)
        body, p = self.rfile.read(n), self.path
        SEEN.append({"m": self.command, "path": p, "h": self.headers, "body": body})
        code, out, hs = 200, b"{}", [("Content-Type", "application/json")]
        if p == "/login":
            hs.append(("Set-Cookie", "sid=1; Path=/"))
        elif p == "/bomb":
            out, hs = gzip.compress(b"a" * 20_000_000), hs + [("Content-Encoding", "gzip")]
        elif p.startswith("/to/"):
            code, port = int(p.split("/")[2]), self.server.other if p.endswith("/x") else self.server.server_port
            hs.append(("Location", "http://127.0.0.1:%d/end" % port))
        elif p == "/bin":
            out, hs = b"\x89PNG\0" + b"\xff" * 3_000_000, [("Content-Type", "image/png")]
        elif p == "/loop":
            code = 302
            hs.append(("Location", "/loop"))
        elif p == "/slow":
            time.sleep(1)
        self.send_response(code)
        for k, v in hs:
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        try:
            self.wfile.write(out)
        except OSError:                                                     # 받는 쪽이 먼저 끊음(크기 제한·시간 초과 시험)
            pass
    do_GET = do_POST = do_PUT = go


class SendTest(unittest.TestCase):
    """12-23 요청 보내기 — Postman 으로 매일 하는 일과 견줘 고친 것."""
    @classmethod
    def setUpClass(cls):
        cls.a, cls.b = ThreadingHTTPServer(("127.0.0.1", 0), Site), ThreadingHTTPServer(("127.0.0.1", 0), Site)
        cls.a.other, cls.b.other = cls.b.server_port, cls.a.server_port
        for s in (cls.a, cls.b):
            threading.Thread(target=s.serve_forever, daemon=True).start()
        cls.u = "http://127.0.0.1:%d" % cls.a.server_port

    @classmethod
    def tearDownClass(cls):
        for s in (cls.a, cls.b):
            s.shutdown()
            s.server_close()

    def setUp(self):
        SEEN.clear()

    def test_cookies_per_folder(self):
        send, u = httpcoll.send, self.u
        send("POST", u + "/login", cookies=httpcoll.jar("t1"))
        send("GET", u + "/me", cookies=httpcoll.jar("t1"))
        self.assertEqual(SEEN[-1]["h"]["Cookie"], "sid=1")
        send("GET", u + "/me", {"Cookie": "mine=1"}, cookies=httpcoll.jar("t1"))      # 직접 적은 것이 먼저
        self.assertEqual(SEEN[-1]["h"]["Cookie"], "mine=1")
        for j in (httpcoll.jar("t2"), None):                                         # 다른 폴더 · 쿠키 안 씀
            send("GET", u + "/me", cookies=j)
            self.assertIsNone(SEEN[-1]["h"]["Cookie"])
        self.assertEqual(httpcoll.clear_cookies("t1"), 1)
        send("GET", u + "/me", cookies=httpcoll.jar("t1"))
        self.assertIsNone(SEEN[-1]["h"]["Cookie"])

    def test_redirect_method_and_secrets(self):
        hs = {"Authorization": "Bearer s", "Cookie": "c=1", "Content-Type": "text/plain", "X-A": "1"}
        for code, m, end in ((301, "POST", "GET"), (302, "POST", "GET"), (303, "PUT", "GET"), (302, "PUT", "PUT"), (307, "POST", "POST"), (308, "POST", "POST")):
            r = httpcoll.send(m, self.u + "/to/%d/" % code, hs, "본문")
            x = SEEN[-1]
            self.assertEqual((x["path"], x["m"], x["body"].decode()), ("/end", end, "" if end == "GET" else "본문"), code)
            self.assertEqual((x["h"]["Authorization"], x["h"]["X-A"], r["redirects"][0][0]), ("Bearer s", "1", code))
            httpcoll.send(m, self.u + "/to/%d/x" % code, hs, "본문")                    # 다른 서버(포트가 달라도)
            x = SEEN[-1]
            self.assertEqual((x["path"], x["h"]["Authorization"], x["h"]["Cookie"]), ("/end", None, None))
        self.assertEqual(httpcoll.send("GET", self.u + "/to/302/", follow=False)["status"], 302)
        self.assertEqual(SEEN[-1]["path"], "/to/302/")
        self.assertEqual(httpcoll.send("GET", self.u + "/loop")["status"], 302)      # 끝없이 돌면 멈추고 그 응답을

    def test_url(self):
        for a, b in (("/가?q=나 다", "/%EA%B0%80?q=%EB%82%98%20%EB%8B%A4"), ("/a%20b?x=%EA%B0%80&y=1+2", "/a%20b?x=%EA%B0%80&y=1+2"), ("?a[]=1", "?a[]=1")):
            self.assertEqual(httpcoll.ascii_url("http://h" + a), "http://h" + b)
        self.assertEqual(httpcoll.ascii_url("http://한글.kr:81/"), "http://xn--bj0bj06e.kr:81/")
        self.assertEqual(httpcoll.ascii_url("http://h/?j={\"a\"}"), "http://h/?j=%7B%22a%22%7D")

    def test_bomb_is_capped_and_timeout_says_how(self):
        r = httpcoll.send("GET", self.u + "/bomb")
        self.assertEqual((len(r["body"]), r["cut"]), (httpcoll.HTTP_MAX, True))
        with self.assertRaisesRegex(ValueError, "@timeout"):
            httpcoll.send("GET", self.u + "/slow", timeout=0.2)

    def test_decode(self):
        d = httpcoll.decode_body
        self.assertEqual(d("한글".encode("cp949"), "text/plain")[:2], ("한글", "cp949"))
        self.assertEqual(d("뷁한".encode("cp949"), "text/html; charset=EUC-KR")[0], "뷁한")
        self.assertEqual(d(b"<meta charset='euc-kr'>" + "가".encode("cp949"), "text/html")[0][-1], "가")
        self.assertEqual(d("한글".encode()[:-1], "text/plain")[:2], ("한", "utf-8"))    # 2MB 에서 글자가 잘려도
        self.assertEqual(d("가".encode("utf-8-sig"), "")[0], "가")
        self.assertTrue(d(b"\x89PNG\0", "image/png")[2])
        self.assertTrue(d(b"a\0b", "")[2])
        self.assertFalse(d(b"<svg/>", "image/svg+xml")[2])

    def test_upload_bytes_and_crlf(self):
        d = tempfile.mkdtemp(prefix="hs-")
        try:
            with open(os.path.join(d, "a.bin"), "wb") as f:
                f.write(b"\n\x00\xff\n")
            path = lambda p: os.path.join(d, p)                                       # noqa: E731
            parts = [{"text": "--X\n\n"}, {"file": "a.bin"}, {"text": "\n--X--"}]
            httpcoll.send("POST", self.u + "/up", {"Content-Type": "multipart/form-data; boundary=X"}, None, parts, path)
            self.assertEqual(SEEN[-1]["body"], b"--X\r\n\r\n" + b"\n\x00\xff\n" + b"\r\n--X--")
            httpcoll.send("PUT", self.u + "/up", {"Content-Type": "image/png"}, None, [{"file": "a.bin"}], path)
            self.assertEqual(SEEN[-1]["body"], b"\n\x00\xff\n")
            with self.assertRaisesRegex(ValueError, "올릴 파일이 없습니다"):
                httpcoll.send("PUT", self.u + "/up", {}, None, [{"file": "no"}], path)
        finally:
            shutil.rmtree(d, ignore_errors=True)


    def test_same_name_headers(self):
        """같은 이름의 머리말 둘 — 둘 다 가고, 다른 서버로 넘어가면 인증은 둘 다 빠진다."""
        h = [["X-Tag", "a"], ["x-tag", "b"], ["Content-Type", "text/plain"], ["X-한글", "x"], ["X-Name", "가"]]
        httpcoll.send("POST", self.u + "/h", h, "x")
        self.assertEqual(SEEN[-1]["h"].get_all("X-Tag"), ["a", "b"])
        self.assertEqual(SEEN[-1]["h"].get_all("Content-Type"), ["text/plain"])
        self.assertEqual(SEEN[-1]["h"]["X-Name"].encode("latin-1").decode(), "가")
        two = [["Authorization", "a"], ["Authorization", "b"], ["X-Tag", "a"], ["X-Tag", "b"]]
        httpcoll.send("GET", self.u + "/to/302/x", two)
        self.assertEqual((SEEN[-1]["path"], SEEN[-1]["h"].get_all("Authorization"), SEEN[-1]["h"].get_all("X-Tag")), ("/end", None, ["a", "b"]))
        httpcoll.send("GET", self.u + "/to/302/", two)
        self.assertEqual(SEEN[-1]["h"].get_all("Authorization"), ["a", "b"])
        with self.assertRaises(ValueError):                                          # 줄바꿈으로 머리말을 끼워 넣지 못한다
            httpcoll.send("GET", self.u + "/h", [["X-A", "1\r\nX-B: 2"], ["X-A", "3"]])

    def test_save_response(self):
        d = tempfile.mkdtemp(prefix="hv-")
        try:
            put = lambda to, over=False: lambda raw: ide.save_bytes(d, to, raw, over)     # noqa: E731
            r = httpcoll.send("GET", self.u + "/bin", save=put("out/a.png"))
            self.assertEqual((r["saved"], r["cut"]), ({"path": "out/a.png", "size": 3_000_005}, True))      # 화면은 2MB, 파일은 통째로
            self.assertEqual(os.path.getsize(os.path.join(d, "out", "a.png")), 3_000_005)
            self.assertEqual(httpcoll.send("GET", self.u + "/end", save=put("out/a.png"))["saved"]["path"], "out/a-1.png")
            self.assertEqual(httpcoll.send("GET", self.u + "/end", save=put("out/a.png", True))["saved"], {"path": "out/a.png", "size": 2})
            self.assertEqual(httpcoll.send("GET", self.u + "/bomb", save=put("b"))["saved"]["size"], 20_000_000)     # 압축은 풀어서
            self.assertEqual(sorted(os.listdir(os.path.join(d, "out"))), ["a-1.png", "a.png"])
            for bad in ("../x", ".git/config", "out"):
                r = httpcoll.send("GET", self.u + "/end", save=put(bad, True))
                self.assertEqual((r["status"], "saved" in r), (200, False), bad)
                self.assertIn("저장하지 못했습니다", r["save_err"])
            most, httpcoll.SAVE_MAX = httpcoll.SAVE_MAX, 1000
            try:
                for p in ("/bin", "/bomb"):
                    r = httpcoll.send("GET", self.u + p, save=put("big"))
                    self.assertIn("넘어", r["save_err"])
            finally:
                httpcoll.SAVE_MAX = most
            self.assertFalse(os.path.exists(os.path.join(d, "big")))
        finally:
            shutil.rmtree(d, ignore_errors=True)


class FakeSftp:
    """폴더 하나를 서버의 /srv 처럼 — 링크는 links 로 흉내."""
    def __init__(self, base):
        self.base, self.links = base, {}

    def p(self, x):
        return os.path.join(self.base, x.lstrip("/"))

    def normalize(self, x):
        os.stat(self.p(x))
        return self.links.get(x, x)

    def stat(self, x):
        return os.stat(self.p(x))
    lstat = stat

    def open(self, x, mode):
        f = open(self.p(x), mode)

        class F:
            __enter__, __exit__, prefetch, read, write = lambda s: s, lambda s, *a: f.close(), lambda s: None, f.read, f.write
        return F()


class RemoteBytesTest(unittest.TestCase):
    def test_read_and_save(self):
        d = tempfile.mkdtemp(prefix="hr-")
        try:
            os.makedirs(os.path.join(d, "srv", "in"))
            with open(os.path.join(d, "srv", "in", "a.bin"), "wb") as f:
                f.write(b"\x00\xff\r\n")
            sf = FakeSftp(d)
            c = type("C", (), {"sftp": sf, "run": lambda self, fn: fn(self)})()
            sp = {"path": "/srv", "user": "u", "host": "h", "port": 22}
            with mock.patch.object(remote, "conn", lambda s: c), mock.patch.object(remote, "root_url", lambda s: "x"):
                self.assertEqual(remote.read_bytes(sp, "in/a.bin", 10), b"\x00\xff\r\n")
                with self.assertRaisesRegex(ValueError, "너무 큽니다"):
                    remote.read_bytes(sp, "in/a.bin", 3)
                for bad in ("../etc/passwd", ".git/config", "no"):
                    with self.assertRaises(ValueError):
                        remote.read_bytes(sp, bad, 10)
                self.assertEqual(remote.save_bytes(sp, "in/a.bin", b"1")["path"], "in/a-1.bin")
                self.assertEqual(remote.save_bytes(sp, "in/a.bin", b"22", True), {"path": "in/a.bin", "size": 2})
                self.assertEqual(remote.read_bytes(sp, "in/a.bin", 10), b"22")
                with self.assertRaises(ValueError):                                  # 없는 폴더
                    remote.save_bytes(sp, "no/a.bin", b"1")
                sf.links["/srv/in/a.bin"] = "/etc/x"                                 # 폴더 밖을 가리키는 링크
                with self.assertRaises(ValueError):
                    remote.read_bytes(sp, "in/a.bin", 10)
                with self.assertRaises(ValueError):
                    remote.save_bytes(sp, "in/a.bin", b"1", True)
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
