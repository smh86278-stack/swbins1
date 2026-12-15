"""작업대 HTTP 가로채기(intercept.py) 시험 — python -m unittest test_intercept"""
import http.server
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import intercept  # noqa: E402


class Api(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002
        pass

    def _r(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self._r(200, {"path": self.path, "auth": self.headers.get("Authorization")})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        self._r(201, {"got": self.rfile.read(n).decode(), "path": self.path, "x": self.headers.get("X-Test")})


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def call(url, data=None, headers=None, proxy=None):
    hs = [urllib.request.ProxyHandler({"http": proxy} if proxy else {})]
    rq = urllib.request.Request(url, data=data, headers=headers or {}, method="POST" if data else "GET")
    try:
        with urllib.request.build_opener(*hs).open(rq, timeout=20) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


class InterceptTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Api)
        cls.api_url = "http://127.0.0.1:%d" % cls.api.server_address[1]
        threading.Thread(target=cls.api.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.api.shutdown()
        cls.api.server_close()

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="icpt-")
        self.ic = intercept.Intercept(os.path.join(self.tmp, "c.json"), block=(8620,))
        self.port = free_port()
        self.ic.save({"port": self.port, "target": self.api_url})
        self.ic.start()
        self.me = "http://127.0.0.1:%d" % self.port

    def tearDown(self):
        self.ic.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_settings(self):
        for bad in ({"port": 8610}, {"port": 80}, {"target": "ftp://x"}, {"target": "https://a.com/path"}, {"brk_rx": "("}):
            with self.assertRaises(ValueError, msg=bad):
                self.ic.save(bad)
        with open(os.path.join(self.tmp, "c.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["target"], self.api_url)

    def test_reverse_and_forward(self):
        st, body = call(self.me + "/orders?d=1", headers={"Authorization": "Bearer k"})
        self.assertEqual((st, body["path"], body["auth"]), (200, "/orders?d=1", "Bearer k"))
        st, body = call("http://127.0.0.1:%d/x" % self.api.server_address[1], data=b'{"a":1}', proxy=self.me)    # 앞쪽 프록시
        self.assertEqual((st, body["got"]), (201, '{"a":1}'))
        log = self.ic.log_after(0)["log"]
        self.assertEqual([(x["kind"], x["state"], x["status"]) for x in log], [("reverse", "done", 200), ("proxy", "done", 201)])
        rec = self.ic.get(log[0]["seq"])
        self.assertIn(("Authorization", "Bearer k"), [tuple(h) for h in rec["req_headers"]])
        self.assertIn('"/orders?d=1"', rec["resp_body"])
        cu = intercept.curl_of(rec)
        self.assertTrue(cu.startswith('curl -X GET "%s/orders?d=1"' % self.api_url))
        self.assertIn('-H "Authorization: Bearer k"', cu)
        st, _ = call("http://127.0.0.1:8610/api", proxy=self.me)                                                  # 허브로는 안 넘김
        self.assertEqual(st, 403)
        self.ic.clear()
        self.assertEqual(self.ic.log_after(0)["log"], [])

    def test_break_edit_drop(self):
        self.ic.save({"brk": True, "brk_rx": "^POST"})
        out = {}

        def go(key, data):
            out[key] = call(self.me + "/pay", data=data, headers={"Content-Type": "application/json"})
        st, _ = call(self.me + "/free")                                 # GET 은 조건에 안 맞아 그냥 지나감
        self.assertEqual(st, 200)
        th = threading.Thread(target=go, args=("a", b'{"amt":1}'))
        th.start()
        seq = self._wait_paused()
        self.ic.answer(seq, "send", "POST", self.api_url + "/pay2", "Content-Type: application/json\nX-Test: yes", '{"amt":999}')
        th.join(20)
        self.assertEqual(out["a"][0], 201)
        self.assertEqual((out["a"][1]["got"], out["a"][1]["path"], out["a"][1]["x"]), ('{"amt":999}', "/pay2", "yes"))
        self.assertTrue(self.ic.get(seq)["edited"])
        th = threading.Thread(target=go, args=("b", b'{}'))
        th.start()
        seq = self._wait_paused()
        self.ic.answer(seq, "drop")
        th.join(20)
        self.assertEqual(out["b"][0], 502)
        self.assertEqual(self.ic.get(seq)["state"], "drop")
        th = threading.Thread(target=go, args=("c", b'{}'))             # 멈춤을 끄면 붙잡힌 것은 그대로 보낸다
        th.start()
        self._wait_paused()
        self.ic.save({"brk": False})
        th.join(20)
        self.assertEqual(out["c"][0], 201)
        with self.assertRaises(ValueError):
            self.ic.answer(seq, "pass")

    def _wait_paused(self):
        for _ in range(100):
            w = self.ic.info()["waiting"]
            if w:
                return w[0]
            time.sleep(0.05)
        self.fail("멈추지 않음")

    def test_tunnel(self):
        s = socket.create_connection(("127.0.0.1", self.port), timeout=10)
        try:
            ap = self.api.server_address[1]
            s.sendall(("CONNECT 127.0.0.1:%d HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n\r\n" % (ap, ap)).encode())
            self.assertIn(b"200", s.recv(1024))
            s.sendall(b"GET /t HTTP/1.0\r\nHost: x\r\n\r\n")             # 터널 안으로 그냥 지나감(여기선 평문으로 확인)
            got = b""
            while True:
                d = s.recv(4096)
                if not d:
                    break
                got += d
            self.assertIn(b'"/t"', got)
        finally:
            s.close()
        time.sleep(0.2)
        rec = [x for x in self.ic.log_after(0)["log"] if x["kind"] == "tunnel"][0]
        self.assertEqual(rec["state"], "tunnel")
        self.assertGreater(rec["size"], 0)


if __name__ == "__main__":
    unittest.main()
