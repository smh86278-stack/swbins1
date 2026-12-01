# -*- coding: utf-8 -*-
"""작업대 2단계(term.py) — WebSocket 프레임 · 핸드셰이크 키 · PTY 입출력(한글)·크기·끝남.  python -m unittest test_term"""
import base64
import hashlib
import io
import os
import struct
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import term  # noqa: E402


def masked(op, data):
    mask = b"\x01\x02\x03\x04"
    n = len(data)
    head = struct.pack("!BB", 0x80 | op, 0x80 | n) if n < 126 else struct.pack("!BBH", 0x80 | op, 0x80 | 126, n)
    return head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data))


class Frames(unittest.TestCase):
    def test_accept_key_rfc_sample(self):                # RFC 6455 1.3 의 예 — GUID 를 잘못 적은 적이 있다(12-01)
        k = "dGhlIHNhbXBsZSBub25jZQ=="
        self.assertEqual(base64.b64encode(hashlib.sha1((k + term._GUID).encode()).digest()).decode(), "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=")

    def test_masked_roundtrip(self):
        for size in (5, 300, 70000):
            data = ("가" * size).encode("utf-8")[:size * 3]
            raw = masked(0x1, data) if len(data) < 65536 else None
            if raw is None:
                continue
            fin, op, got = term._read_frame(io.BytesIO(raw))
            self.assertTrue(fin)
            self.assertEqual(op, 0x1)
            self.assertEqual(got, data)

    def test_server_frame_lengths(self):
        for n in (0, 125, 126, 65535, 65536):
            f = term._frame(0x1, b"x" * n)
            fin, op, got = term._read_frame(io.BytesIO(f))
            self.assertEqual(len(got), n)

    def test_too_big_rejected(self):
        f = struct.pack("!BBQ", 0x81, 127, term.WS_MAX + 1)
        with self.assertRaises(EOFError):
            term._read_frame(io.BytesIO(f))


@unittest.skipUnless(term.HAVE, "pywinpty 없음")
class Pty(unittest.TestCase):
    def test_echo_resize_exit(self):
        tmp = tempfile.mkdtemp()
        m = term.Manager()
        t = m.open(tmp, term.default_shell(), "t", 100, 30)
        got = []
        t.attach(got.append)
        time.sleep(2.5)
        t.resize(120, 40)
        t.write("echo 작업대-ok\r" if not term.IS_WIN else "Write-Output ('작업대-' + 'ok')\r")
        deadline = time.time() + 15
        while time.time() < deadline and "작업대-ok" not in "".join(got):
            time.sleep(0.2)
        self.assertIn("작업대-ok", "".join(got))
        self.assertEqual((t.cols, t.rows), (120, 40))
        t.write("exit\r")
        deadline = time.time() + 15
        while time.time() < deadline and t.alive:
            time.sleep(0.2)
        self.assertFalse(t.alive)
        self.assertTrue(any(x.startswith("x") for x in got))
        m.close(t.id)
        self.assertEqual(m.list(), [])

    def test_limit(self):
        m = term.Manager()
        old = term.MAX_TERMS
        term.MAX_TERMS = 1
        try:
            a = m.open(tempfile.gettempdir(), term.default_shell(), "a", 80, 24)
            with self.assertRaises(ValueError):
                m.open(tempfile.gettempdir(), term.default_shell(), "b", 80, 24)
        finally:
            term.MAX_TERMS = old
            m.close_all()
        self.assertFalse(a.alive)


if __name__ == "__main__":
    unittest.main()
