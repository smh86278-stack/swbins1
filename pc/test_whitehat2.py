# -*- coding: utf-8 -*-
"""화이트 해커 2차 점검(2026-12-29) — 임시 폴더와 이 시험이 띄운 127.0.0.1 서버만 쓴다.

    python -X utf8 -m unittest test_whitehat2
"""
import http.client
import http.server
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest

CHAT = os.path.dirname(os.path.abspath(__file__))
if CHAT not in sys.path:
    sys.path.insert(0, CHAT)
import ide                      # noqa: E402
import intercept                # noqa: E402
import mock as mockapi          # noqa: E402  (dispatch-chat/mock.py)


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class GitFolder(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        subprocess.run(['git', 'init', '-q', self.d], check=True, capture_output=True)

    def test_git_inside_is_closed(self):
        """「>> 파일」 응답 저장이 .GIT·.git. 로 git 설정을 바꾸면 다음 git 명령에서 프로그램이 돈다."""
        for rel in ('.git/x', '.GIT/x', '.Git/x', '.git./x', '.git /x', 'sub/.GIT/x', 'GIT~1/x', '.git::$INDEX_ALLOCATION/x'):
            with self.assertRaises(ValueError, msg=rel):
                ide.resolve(self.d, rel)
            with self.assertRaises(ValueError, msg=rel):
                ide.save_bytes(self.d, rel, b'x', True)
        self.assertFalse(os.path.exists(os.path.join(self.d, '.git', 'x')))
        for rel in ('.gitignore', '.github/a.yml', 'a.git/x', 'git/x'):
            ide.resolve(self.d, rel)

    def test_folder_config_does_not_run(self):
        """압축으로 받은 폴더의 .git/config 에 든 파일 감시 명령이, 작업대로 열기만 해도 돌았다."""
        mark = os.path.join(self.d, 'ran.txt').replace('\\', '/')
        hook = os.path.join(self.d, 'fs.sh').replace('\\', '/')
        with open(hook, 'w', newline='\n') as f:
            f.write('#!/bin/sh\necho 1 > "%s"\n' % mark)
        subprocess.run(['git', '-C', self.d, 'config', 'core.fsmonitor', hook], check=True, capture_output=True)
        ide._GIT.clear()
        ide.git_status(self.d)
        self.assertFalse(os.path.exists(mark))


class LocalProxy(unittest.TestCase):
    """이 PC 의 중계 포트를 남의 웹페이지가 쓰지 못하게 — Host 가 남의 이름이면 DNS 를 바꿔치기한 페이지다."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.seen = seen = []

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.path)
                self.send_response(200)
                self.send_header('Content-Length', '2')
                self.end_headers()
                self.wfile.write(b'ok')

            def log_message(self, *a):
                pass
        self.up = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
        threading.Thread(target=self.up.serve_forever, daemon=True).start()
        self.addCleanup(self.up.server_close)
        self.addCleanup(self.up.shutdown)
        self.target = 'http://127.0.0.1:%d' % self.up.server_port
        self.port = free_port()

    def ask(self, host, origin=None, path='/a'):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=8)
        c.putrequest('GET', path, skip_host=True)
        c.putheader('Host', host)
        if origin:
            c.putheader('Origin', origin)
        c.endheaders()
        r = c.getresponse()
        r.read()
        c.close()
        return r.status

    def check(self):
        for host, origin in (('evil.example:%d' % self.port, None), ('evil.example', None),
                             ('127.0.0.1:%d' % self.port, 'https://evil.example')):
            self.assertEqual(self.ask(host, origin), 403, (host, origin))
        self.assertEqual(self.seen, [])
        for host, origin in (('127.0.0.1:%d' % self.port, None), ('localhost:%d' % self.port, 'http://localhost:3000'),
                             ('shop.test:%d' % self.port, None)):
            self.assertEqual(self.ask(host, origin), 200, (host, origin))
        self.assertEqual(len(self.seen), 3)

    def test_mock(self):
        m = mockapi.Mock(os.path.join(self.d, 'm.json'))
        m.save({'port': self.port, 'proxy': self.target, 'rules': []})
        m.start()
        self.addCleanup(m.stop)
        self.check()

    def test_intercept(self):
        m = intercept.Intercept(os.path.join(self.d, 'i.json'))
        m.save({'port': self.port, 'target': self.target})
        m.start()
        self.addCleanup(m.stop)
        self.check()
        n = len(self.seen)                                    # HTTP 프록시로 쓸 때는 Host 가 가려는 서버라 그대로 된다
        self.assertEqual(self.ask('127.0.0.1:%d' % self.up.server_port, path=self.target + '/p'), 200)
        self.assertEqual(len(self.seen), n + 1)


class FakeBot(unittest.TestCase):
    """봇 표식(X-Dispatch)은 누구나 붙일 수 있다 — 남이 보낸 것이면 누를 단추를 주지 않는다."""

    def parse(self, frm, extra=""):
        import base64
        import json
        import chat
        ask = base64.b64encode(json.dumps({"options": ["실행", "취소"]}).encode()).decode()
        raw = ("%s%sTo: me@corp.example\r\nSubject: Re: #c [T5] hi\r\nMessage-ID: <a@b>\r\nX-Dispatch: bot\r\nX-Dispatch-Kind: confirm\r\n"
               "X-Dispatch-Thread: 5\r\nX-Dispatch-Ask: %s\r\n\r\nrun it?" % (extra, frm, ask)).encode()
        tags = {"command_tags": ["#c"], "tags": ["#c"], "user": "me@corp.example", "own_addrs": ["me@corp.example", "me@mail.example"]}
        m = chat.parse_message(raw, tags)
        self.assertTrue(m and m["bot"], m)
        return m

    def test_only_mine_has_buttons(self):
        for ok in ("From: me@corp.example\r\n", "From: Bot <ME@mail.example>\r\n"):
            m = self.parse(ok)
            self.assertEqual((m["kind"], (m["ask"] or {}).get("options")), ("confirm", ["실행", "취소"]))
        for bad in ("From: evil@x.example\r\n", "", "From: me@corp.example <evil@x.example>\r\n", "From: me@corp.example\r\nFrom: evil@x.example\r\n"):
            m = self.parse(bad)
            self.assertEqual((m["kind"], m["ask"]), ("reply", None), bad)
            self.assertIn("믿지 마세요", m["text"])
        self.assertIsNone(self.parse("From: me@corp.example\r\n", "Authentication-Results: mx; dmarc=fail\r\n")["ask"])


class ReplyScript(unittest.TestCase):
    """받은 .http 의 응답 스크립트가 응답(토큰이 들었을 수 있다)을 바깥으로 보내지 못한다. 전용 브라우저가 없으면 건너뛴다."""

    def test_no_way_out(self):
        import http.server
        import threading
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("playwright 없음")
        src = open(os.path.join(CHAT, "ide.html"), encoding="utf-8").read()
        i = src.index("const HS_SRC = `")
        code = src[i:src.index("async function httpAfter2", i)] + ";window.httpScript=httpScript"
        hits = []

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path.startswith("/leak"):
                    hits.append(self.path)
                self.send_response(200)
                self.send_header("Content-Type", "text/html" if self.path == "/" else "text/javascript")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()

            def log_message(self, *a):
                pass

        srv = [http.server.ThreadingHTTPServer(("127.0.0.1", 0), H) for _ in "12"]
        for s in srv:
            threading.Thread(target=s.serve_forever, daemon=True).start()
            self.addCleanup(s.server_close)
            self.addCleanup(s.shutdown)
        out = "http://127.0.0.1:%d/leak" % srv[1].server_port
        with sync_playwright() as p:
            try:
                br = p.chromium.launch()
            except Exception:
                self.skipTest("전용 브라우저 없음")
            pg = br.new_page()
            pg.goto("http://127.0.0.1:%d/" % srv[0].server_port)
            pg.add_script_tag(content=code)

            def run(c):
                return pg.evaluate("c => httpScript(c, {status: 200, headers: [], body: 'x', type: 'application/json'}, {t: 'tok'}, {})", c)
            r = run("client.test('a', () => client.assert(response.body.t === 'tok')); client.global.set('k', 'v')")
            self.assertEqual((r["tests"][0]["ok"], r["globals"], r["err"]), (True, {"k": "v"}, ""))
            for c in ("import('%s?' + response.body.t)" % out, "import('data:text/javascript,import(\"%s\")')" % out):
                run(c + "; const e = Date.now() + 400; while (Date.now() < e);")
                pg.wait_for_timeout(300)
            br.close()
        self.assertEqual(hits, [])


if __name__ == '__main__':
    unittest.main()
