"""2차 ③ 작업대 Mock API 시험 — python -m unittest test_mock"""
import json
import os
import socket
import tempfile
import time
import unittest
import urllib.error
import urllib.request

import mock


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def call(url, method="GET", body=None, headers=None):
    rq = urllib.request.Request(url, data=body.encode() if body else None, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(rq, timeout=5) as r:
            return r.status, dict(r.getheaders()), r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers.items()), e.read().decode()


class MockTest(unittest.TestCase):
    def test_match_render(self):
        self.assertEqual(mock.match_path("/users/:id", "/users/7"), {"id": "7"})
        self.assertIsNone(mock.match_path("/users/:id", "/users/7/x"))
        self.assertEqual(mock.match_path("/files/*", "/files/a/b"), {"*": "a/b"})
        self.assertEqual(mock.match_path("*", "/아무거나"), {})
        ctx = {"params": {"id": "7"}, "query": {"q": "가"}, "body": {"u": {"n": "민"}, "xs": [1, 2]}, "header": {"X-T": "k"}}
        self.assertEqual(mock.render('{{params.id}}/{{query.q}}/{{body.u.n}}/{{body.xs.1}}/{{header.x-t}}/{{없음}}', ctx),
                         '7/가/민/2/k/{{없음}}')
        self.assertTrue(1 <= int(mock.render("{{rand 1 3}}", ctx)) <= 3)
        with self.assertRaises(ValueError):
            mock.clean_conf({"port": 80})

    def test_server(self):
        tmp = tempfile.mkdtemp()
        p, up = free_port(), free_port()
        m = mock.Mock(os.path.join(tmp, "m.json"))
        m.save({"port": p, "rules": [
            {"method": "GET", "path": "/users/:id", "body": '{"id": {{params.id}}, "q": "{{query.q}}"}', "headers": "X-A: 1"},
            {"method": "POST", "path": "/orders", "when": "urgent", "status": 201, "body": '{"no": "{{body.no}}"}'},
            {"method": "*", "path": "/boom", "fail": 100},
            {"method": "GET", "path": "/off", "on": False}]})
        m.start()
        try:
            b = "http://127.0.0.1:%d" % p
            st, h, tx = call(b + "/users/42?q=%EA%B0%80")
            self.assertEqual((st, json.loads(tx)), (200, {"id": 42, "q": "가"}))
            self.assertEqual(h.get("X-A"), "1")
            self.assertEqual(h.get("Access-Control-Allow-Origin"), "*")
            self.assertEqual(call(b + "/orders", "POST", '{"no": "A1", "t": "urgent"}')[0], 201)
            self.assertEqual(call(b + "/orders", "POST", '{"no": "A1"}')[0], 404)          # 조건 글자 없음
            self.assertEqual(call(b + "/boom", "DELETE")[0], 500)
            self.assertEqual(call(b + "/off")[0], 404)
            self.assertEqual(call(b + "/x", "OPTIONS")[0], 204)
            seen, rep = [], m._reply                                    # 12-23 답을 보낼 땐 이미 기록돼 있다
            m._reply = lambda *k: (seen.append(len(m.log_after(0)["items"])), rep(*k))
            for path in ("/users/7", "/none"):
                call(b + path)
            m._reply = rep
            self.assertEqual(seen, [7, 8])
            items = m.log_after(0)["items"]
            del items[6:]
            self.assertEqual([x["kind"] for x in items], ["req", "req", "miss", "fail", "miss", "cors"])
            self.assertEqual(m.log_after(items[-2]["seq"])["items"][0]["kind"], "cors")
            # 넘겨주기 — 다른 Mock 을 진짜 서버 삼아
            up_m = mock.Mock()
            up_m.save({"port": up, "rules": [{"method": "GET", "path": "/real", "body": "진짜"}]})
            up_m.start()
            try:
                c = m.info()["conf"]
                c["proxy"] = "http://127.0.0.1:%d" % up
                m.save(c)
                self.assertEqual(call(b + "/real")[2], "진짜")
                self.assertEqual(m.log_after(0)["items"][-1]["kind"], "proxy")
            finally:
                up_m.stop()
            # 웹훅 — 받는 쪽도 Mock
            c = m.info()["conf"]
            c["proxy"] = ""
            c["rules"].append({"method": "POST", "path": "/pay", "body": "ok",
                               "webhook": {"url": b + "/hook/{{body.id}}", "body": '{"paid": "{{body.id}}"}'}})
            c["rules"].append({"method": "POST", "path": "/hook/:id", "body": "got"})
            m.save(c)
            self.assertEqual(call(b + "/pay", "POST", '{"id": "P9"}')[2], "ok")
            for _ in range(50):
                if any(x["kind"] == "webhook" for x in m.log_after(0)["items"]):
                    break
                time.sleep(0.05)
            wh = [x for x in m.log_after(0)["items"] if x["kind"] == "webhook"][0]
            self.assertEqual((wh["status"], wh["resp"]), (200, "got"))
            self.assertTrue(any(x["path"] == "/hook/P9" for x in m.log_after(0)["items"]))
            self.assertEqual(mock.Mock(os.path.join(tmp, "m.json")).conf["port"], p)          # 파일에 남음
        finally:
            m.stop()
        self.assertFalse(m.info()["running"])


class WebhookTest(unittest.TestCase):                      # 12-15 웹훅 수신기 — 남는 기록 · 다시 보내기 · 서명 확인
    def test_log_replay_verify(self):
        import base64
        import hashlib
        import hmac
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        tmp = tempfile.mkdtemp()
        p, app = free_port(), free_port()
        got = []

        class App(BaseHTTPRequestHandler):                  # 「내 앱」 — 다시 보낸 요청을 받는다
            def log_message(self, *a):
                pass

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                got.append((self.path, self.headers.get("X-Shop-Hmac"), self.rfile.read(n)))
                self.send_response(202)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"ok")
        srv = HTTPServer(("127.0.0.1", app), App)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        log = os.path.join(tmp, "log.jsonl")
        m = mock.Mock(os.path.join(tmp, "m.json"), log)
        m.save({"port": p, "rules": [{"method": "POST", "path": "/hook", "status": 200, "body": "{}"}]})
        m.start()
        try:
            body = '{"order": 7, "name": "주문"}'
            sig = base64.b64encode(hmac.new(b"s3cret", body.encode(), hashlib.sha256).digest()).decode()
            gh = "sha256=" + hmac.new(b"s3cret", body.encode(), hashlib.sha256).hexdigest()
            call("http://127.0.0.1:%d/hook" % p, "POST", body, {"X-Shop-Hmac": sig, "X-Hub-Signature-256": gh, "Content-Type": "application/json"})
            seq = m.log_after(0)["items"][-1]["seq"]
            self.assertTrue(m.verify(seq, "s3cret", "x-shop-hmac", "base64")["ok"])
            self.assertTrue(m.verify(seq, "s3cret", "X-Hub-Signature-256", "hex")["ok"])
            self.assertFalse(m.verify(seq, "wrong", "X-Shop-Hmac", "base64")["ok"])
            with self.assertRaises(ValueError):
                m.verify(seq, "s3cret", "X-None", "hex")
            r = m.replay(seq, "http://127.0.0.1:%d/webhooks/shop" % app)
            self.assertEqual((r["status"], r["resp"]), (202, "ok"))
            self.assertEqual(got[0], ("/webhooks/shop", sig, body.encode()))              # 헤더·본문 그대로
            with self.assertRaises(ValueError):
                m.replay(seq, "file:///etc/passwd")
            m2 = mock.Mock(os.path.join(tmp, "m.json"), log)                              # 다시 켜도 기록이 남는다
            kinds = [x["kind"] for x in m2.log_after(0)["items"]]
            self.assertEqual(kinds, ["req", "replay"])
            self.assertEqual(m2.seq, m.seq)
            m2.clear()
            self.assertFalse(os.path.exists(log))
        finally:
            m.stop()
            srv.shutdown()


if __name__ == "__main__":
    unittest.main()
