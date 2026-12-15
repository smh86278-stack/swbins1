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


class Hooks(unittest.TestCase):                           # ⓑ claude 상태 훅
    def test_settings_and_hook_main(self):
        import json
        import subprocess
        d = tempfile.mkdtemp()
        old, term.STATE_DIR = term.STATE_DIR, d
        try:
            sp, st = term.hook_settings("abc123")
            hooks = json.load(open(sp, encoding="utf-8"))["hooks"]
            self.assertEqual(sorted(hooks), sorted(list(term.HOOK_EVENTS) + ["PermissionRequest"]))
            self.assertEqual(hooks["PermissionRequest"][0]["matcher"], "ExitPlanMode")             # 계획 검토 훅은 ExitPlanMode 에만
            cmd = hooks["Notification"][0]["hooks"][0]["command"]
            self.assertIn("--term-hook", cmd)
            self.assertNotIn("\\", cmd)                                   # bash·cmd 어느 쪽으로 돌아도 — 슬래시 경로
            p = subprocess.run([sys.executable, term.__file__, "--term-hook", st, "waiting"],
                               input=b'{"session_id":"s1","message":"needs permission"}', capture_output=True, timeout=30)
            self.assertEqual(p.returncode, 0)
            v = term.read_state(st)
            self.assertEqual((v["state"], v["session_id"], v["msg"]), ("waiting", "s1", "needs permission"))
            subprocess.run([sys.executable, term.__file__, "--term-hook", st, "done"], input=b"not json", timeout=30)
            self.assertEqual(term.read_state(st)["state"], "done")         # 입력이 깨져도 상태는 쓴다
        finally:
            term.STATE_DIR = old

class PlanReview(unittest.TestCase):                      # ③ 계획 검토 — ExitPlanMode 훅이 작업대 답을 기다린다
    def _run(self, st, payload, answer=None, wait_env=None):
        import json
        import subprocess
        import threading
        pf, af = term.plan_paths(st)

        def answerer():
            for _ in range(200):
                v = term.read_state(pf)
                if v and v.get("id"):
                    self.seen = v
                    term._write_json(af, {"id": v["id"], "decision": answer[0], "feedback": answer[1]})
                    return
                time.sleep(0.05)
        self.seen = None
        th = threading.Thread(target=answerer) if answer else None
        if th:
            th.start()
        p = subprocess.run([sys.executable, term.__file__, "--term-hook", st, "plan"], input=json.dumps(payload).encode("utf-8"),
                           capture_output=True, timeout=60)
        if th:
            th.join()
        self.assertEqual(p.returncode, 0)
        return p.stdout.decode("utf-8")

    def test_approve_revise_and_skip(self):
        import json
        d = tempfile.mkdtemp()
        st = os.path.join(d, "t1.json")
        plan = {"tool_name": "ExitPlanMode", "tool_input": {"plan": "# 계획\n1. 파일 고치기\n2. 시험"}}
        self.assertEqual(self._run(st, plan, ("approve", "")), "")                     # 승인은 평소대로 넘기고 작업대가 질문에 키로 답한다
        self.assertIn("파일 고치기", self.seen["plan"])
        self.assertEqual(term.read_state(st)["state"], "working")
        out = json.loads(self._run(st, plan, ("revise", "- 2번째 줄 → 시험 먼저")))["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PermissionRequest")
        self.assertEqual(out["decision"]["behavior"], "deny")
        self.assertIn("시험 먼저", out["decision"]["message"])
        self.assertEqual(self._run(st, plan, ("terminal", "")), "")                     # 터미널에서 — 평소대로
        self.assertEqual(term.read_state(st)["state"], "waiting")
        self.assertEqual(self._run(st, {"tool_input": {}}), "")                         # 계획 글이 없으면 바로 평소대로
        self.assertFalse(any(os.path.exists(x) for x in term.plan_paths(st)))         # 뒷정리
        self.assertEqual(term.plan_hook(st, plan, wait=0.3, tick=0.05), "")             # 답이 없으면 시간이 지나 평소대로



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
