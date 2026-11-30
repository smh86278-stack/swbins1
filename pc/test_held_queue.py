# -*- coding: utf-8 -*-
"""맡아 둔 말 대기열 — 순서 바꾸기 · 지금 끼워 넣기 · 오류면 멈춤 · 이어서 보내기.  python -m unittest test_held_queue"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chat  # noqa: E402


class HeldQueue(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.old = (chat.HELD_PATH, chat.LOCALDATA, chat.send, chat.BOX.threads)
        chat.HELD_PATH, chat.LOCALDATA = os.path.join(self.tmp, "held.json"), self.tmp
        self.sent, self.status = [], "running"
        chat.send = lambda d: self.sent.append(d) or {"ok": True}
        chat.BOX.threads = lambda: [{"key": "k", "no": 7, "status": self.status}]
        chat.save_held({"k": [{"id": a, "ts": 1, "data": {"text": a}} for a in ("a", "b", "c")]})

    def tearDown(self):
        chat.HELD_PATH, chat.LOCALDATA, chat.send, chat.BOX.threads = self.old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def order(self):
        return [x["id"] for x in chat.load_held()["k"]]

    def test_move(self):
        chat.hold_action({"key": "k", "id": "c", "move": -1})
        self.assertEqual(self.order(), ["a", "c", "b"])
        chat.hold_action({"key": "k", "id": "a", "move": -1})      # 맨 앞은 그대로
        self.assertEqual(self.order(), ["a", "c", "b"])
        chat.hold_action({"key": "k", "id": "a", "move": 1})
        self.assertEqual(self.order(), ["c", "a", "b"])

    def test_jump_stops_running_work(self):
        r = chat.hold_action({"key": "k", "id": "c", "jump": True})
        self.assertTrue(r["stopped"])
        self.assertEqual(self.order(), ["c", "a", "b"])
        self.assertEqual(self.sent, [{"key": "k", "stop": True}])
        self.assertTrue(chat.load_held()["k"][0]["go"])

    def test_jump_when_idle_does_not_stop(self):
        self.status = "done"
        self.assertFalse(chat.hold_action({"key": "k", "id": "b", "jump": True})["stopped"])
        self.assertEqual(self.sent, [])

    def test_error_pauses_queue_until_resume(self):
        self.status = "error"
        self.assertEqual(chat.hold_flush(), 0)
        self.assertTrue(chat.held_paused({"status": "error"}, chat.load_held()["k"]))
        chat.hold_action({"key": "k", "resume": True})
        self.assertEqual(chat.hold_flush(), 1)
        self.assertEqual(self.sent[0]["text"], "a")
        self.assertEqual(self.order(), ["b", "c"])

    def test_cancel(self):
        chat.hold_action({"key": "k", "id": "b"})
        self.assertEqual(self.order(), ["a", "c"])

    def test_limit_retry_not_paused(self):
        self.assertFalse(chat.held_paused({"status": "error"}, [{"id": "x", "limit": True}]))


if __name__ == "__main__":
    unittest.main()
