# -*- coding: utf-8 -*-
"""작업대 ⓓ 언어 서버 다리 — 찾기·상태·설치 명령·프로세스 주고받기(가짜 언어 서버로)."""
import os
import shutil
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lsp  # noqa: E402

# 받은 JSON-RPC 한 통을 그대로 되돌려 보내는 가짜 언어 서버
ECHO = r'''
import sys
i, o = sys.stdin.buffer, sys.stdout.buffer
while True:
    n = None
    while True:
        line = i.readline()
        if not line:
            sys.exit(0)
        line = line.strip()
        if not line:
            break
        k, _, v = line.partition(b":")
        if k.lower() == b"content-length":
            n = int(v)
    body = i.read(n)
    o.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
    o.flush()
'''


class LspTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.script = os.path.join(self.tmp, "echo_ls.py")
        with open(self.script, "w", encoding="utf-8") as f:
            f.write(ECHO)
        self.saved = dict(lsp.SERVERS)
        lsp.SERVERS["test"] = [{"name": "echo", "cmd": [sys.executable, "-I", self.script], "install": None}]
        lsp.SERVERS["none"] = [{"name": "없는서버", "cmd": ["dnc-no-such-ls-zz"], "install": ["dnc-no-such-tool-zz", "i"]}]

    def tearDown(self):
        lsp.SERVERS.clear()
        lsp.SERVERS.update(self.saved)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_find_and_status(self):
        self.assertEqual(lsp.find("test")["name"], "echo")
        self.assertIsNone(lsp.find("none"))
        self.assertIsNone(lsp.find("모르는 언어"))
        st = lsp.status()
        self.assertTrue(st["test"]["ok"])
        self.assertEqual((st["none"]["ok"], st["none"]["install"]), (False, "dnc-no-such-tool-zz i"))
        self.assertIn("python", st)
        self.assertIn("php", st)
        self.assertIn("ts", st)
        self.assertIn("go", st)

    def test_vue_plugin(self):
        """Vue 는 vtsls 옆에 플러그인까지 있어야 켜진다."""
        exe = os.path.join(self.tmp, "vtsls.cmd")
        with mock.patch.object(lsp.shutil, "which", side_effect=lambda n, path=None: exe if n == "vtsls" else None):
            self.assertEqual((lsp.find("vue"), lsp.status()["vue"]["ok"], lsp.status()["ts"]["vue"]), (None, False, ""))
            p = os.path.join(self.tmp, "node_modules", "@vue", "typescript-plugin")
            os.makedirs(p)
            open(os.path.join(p, "package.json"), "w").close()
            self.assertEqual(lsp.status()["ts"]["vue"], self.tmp.replace("\\", "/"))
            self.assertTrue(lsp.status()["vue"]["ok"])
        with self.assertRaises(ValueError):
            lsp.Session(self.tmp, "vue")                  # 따로 띄우는 서버가 아니다

    def test_watch_tells_outside_changes(self):
        """스스로 디스크를 안 보는 서버(gopls)에게 바깥에서 바뀐 파일을 알려 준다 — initialized 뒤에만."""
        f = os.path.join(self.tmp, "a.go")
        os.makedirs(os.path.join(self.tmp, "vendor"))
        open(os.path.join(self.tmp, "vendor", "v.go"), "w").close()
        was = lsp._stamps(self.tmp, lsp.WATCH["go"])
        self.assertEqual(was, {})
        open(f, "w").close()
        one = lsp._stamps(self.tmp, lsp.WATCH["go"])
        ch = lsp._changes(was, one)
        self.assertEqual([c["type"] for c in ch], [1])
        self.assertTrue(ch[0]["uri"].startswith("file:///") and ch[0]["uri"].endswith("/a.go"))
        self.assertEqual([c["type"] for c in lsp._changes(one, {f: (1, 2)})], [2])
        self.assertEqual([c["type"] for c in lsp._changes(one, {})], [3])
        s = lsp.Session(self.tmp, "test")
        try:
            s.write('{"jsonrpc":"2.0","id":1,"method":"initialize"}')
            self.assertFalse(s.hello)
            s.write('{"jsonrpc":"2.0","method":"initialized","params":{}}')
            self.assertTrue(s.hello)
        finally:
            s.close()

    def test_go_bins(self):
        with mock.patch.dict(os.environ, {"GOBIN": "", "GOPATH": self.tmp, "APPDATA": self.tmp, "HOME": self.tmp}):
            self.assertIn(os.path.join(self.tmp, "bin"), lsp._go_bins())

    def test_install_cmd(self):
        with self.assertRaises(ValueError):
            lsp.install_cmd("test")                       # 설치 명령이 없는 묶음
        with self.assertRaises(ValueError):
            lsp.install_cmd("none")                       # 설치 도구(npm 등)가 없으면 거절
        with self.assertRaises(ValueError):
            lsp.install_cmd("화면이 지어낸 언어")
        self.assertIn("--registry", lsp.SERVERS["python"][0]["install"])   # 사내 npm 저장소 대신 공개 저장소

    def test_session_roundtrip(self):
        s = lsp.Session(self.tmp, "test")
        got, done = [], threading.Event()

        def send(m):
            got.append(m)
            done.set()
        threading.Thread(target=s.read_loop, args=(send,), daemon=True).start()
        s.write('{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"한글":"그대로"}}')
        self.assertTrue(done.wait(10))
        self.assertIn('"한글":"그대로"', got[0])
        s.close()
        s.p.wait(10)
        self.assertIsNotNone(s.p.poll())
        self.assertNotIn(s, lsp._LIVE)

    def test_limit(self):
        with self.assertRaises(ValueError):
            lsp.Session(self.tmp, "none")
        old = lsp.MAX_SESS
        lsp.MAX_SESS = 1
        try:
            a = lsp.Session(self.tmp, "test")
            with self.assertRaises(ValueError):
                lsp.Session(self.tmp, "test")
            a.close()
            lsp.Session(self.tmp, "test").close()         # 닫으면 다시 열 수 있다
        finally:
            lsp.MAX_SESS = old


if __name__ == "__main__":
    unittest.main()
