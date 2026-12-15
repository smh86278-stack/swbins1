"""작업대 미리 보기 칸 프록시(webprev.py) 시험 — python -m unittest test_webprev"""
import http.server
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import webprev  # noqa: E402


class Dev(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002
        pass

    def do_GET(self):
        if self.path == "/go":
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:%d/b" % self.server.server_address[1])
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = ("<html><head><title>t</title></head><body><a href='http://127.0.0.1:%d/b'>b</a>%s</body></html>" % (self.server.server_address[1], self.path)).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class NoFollow(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


class WebPrevTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dev = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Dev)
        cls.port = cls.dev.server_address[1]
        threading.Thread(target=cls.dev.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.dev.shutdown()
        cls.dev.server_close()

    def test_target(self):
        for bad in ("https://example.com/", "ftp://127.0.0.1/", "http://10.0.0.5:3000/", "http://127.0.0.1:8610/", "nothing"):
            with self.assertRaises(ValueError, msg=bad):
                webprev.check_target(bad)
        self.assertEqual(webprev.check_target("http://localhost:3000/x")[2:], (3000, "http://localhost:3000"))
        with self.assertRaises(ValueError):
            webprev.Preview(block=(8620,)).start("http://127.0.0.1:8620/")

    def test_inject(self):
        b = webprev.inject(b"<html><head></head><body>http://127.0.0.1:5/x</body></html>", "text/html", "http://127.0.0.1:5", "http://127.0.0.1:9")
        self.assertIn(b"data-dnc-picker", b)
        self.assertLess(b.index(b"data-dnc-picker"), b.index(b"</head>"))
        self.assertIn(b"http://127.0.0.1:9/x", b)
        self.assertEqual(webprev.inject(b'{"a":1}', "application/json", "x", "y"), b'{"a":1}')
        self.assertTrue(webprev.PICKER.decode("ascii"))               # 어떤 인코딩 문서에도 그대로 넣을 수 있게 ASCII 만

    def test_proxy(self):
        pv = webprev.Preview()
        try:
            r = pv.start("http://127.0.0.1:%d/a?x=1" % self.port)
            self.assertTrue(r["url"].endswith("/a?x=1"))
            with urllib.request.urlopen(r["url"], timeout=10) as res:
                body = res.read()
                self.assertIsNone(res.headers.get("X-Frame-Options"))
                self.assertEqual(res.headers.get("Content-Security-Policy"), "default-src 'self';")
            self.assertIn(b"data-dnc-picker", body)
            self.assertIn(("href='%s/b'" % r["proxy"]).encode(), body)    # 대상 주소 → 프록시 주소
            op = urllib.request.build_opener(NoFollow)
            with self.assertRaises(urllib.error.HTTPError) as cm:
                op.open(r["proxy"] + "/go", timeout=10)
            self.assertEqual(cm.exception.code, 302)
            self.assertEqual(cm.exception.headers.get("Location"), r["proxy"] + "/b")
            rq = urllib.request.Request(r["proxy"] + "/api", data=b'{"n":1}', method="POST", headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(rq, timeout=10) as res:
                self.assertEqual(res.read(), b'{"n":1}')
            pv.start("http://127.0.0.1:1/")                             # 닿지 않는 서버 → 502 안내
            with self.assertRaises(urllib.error.HTTPError) as cm:
                urllib.request.urlopen(r["proxy"] + "/", timeout=10)
            self.assertEqual(cm.exception.code, 502)
        finally:
            pv.stop()
        self.assertFalse(pv.info()["on"])


if __name__ == "__main__":
    unittest.main()
