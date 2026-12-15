# -*- coding: utf-8 -*-
"""도는 작업에 말 걸기 — 훅이 한 번만 전함 · 하위 에이전트엔 안 전함 · 전해져야 대기열에서 빠짐 · 못 전하면 이어서 보냄.
python -m unittest test_steer"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import chat  # noqa: E402
import chat_runner  # noqa: E402
import steer  # noqa: E402

NODE = shutil.which("node")
HOOK = os.path.join(HERE, "say-hook.js")


@unittest.skipUnless(NODE, "node 없음")
class Hook(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)

    def fire(self, event, **kw):
        p = subprocess.run([NODE, HOOK, os.path.join(self.d, "j1")], input=json.dumps(dict({"hook_event_name": event}, **kw)).encode(),
                           capture_output=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout.decode("utf-8")) if p.stdout.strip() else None

    def test_tool_end_delivers_once(self):
        self.assertIsNone(self.fire("PostToolUse"))
        a, b = steer.put(self.d, "j1", "aa", "테이블 이름은 \"주문\" 으로"), steer.put(self.d, "j1", "bb", "둘째 말")
        steer.put(self.d, "j10", "cc", "남의 작업 말")                    # 이름이 비슷한 다른 작업
        r = self.fire("PostToolUse", tool_name="Read")["hookSpecificOutput"]
        self.assertEqual(r["hookEventName"], "PostToolUse")
        self.assertIn("테이블 이름은 \"주문\" 으로\n\n둘째 말", r["additionalContext"])
        self.assertNotIn("남의 작업", r["additionalContext"])
        self.assertEqual([steer.state(self.d, "j1", x) for x in (a, b)], ["said", "said"])
        self.assertIsNone(self.fire("PostToolUse"))

    def test_stop_keeps_working(self):
        steer.put(self.d, "j1", "aa", "하나 더")
        r = self.fire("Stop")
        self.assertEqual(r["decision"], "block")
        self.assertIn("하나 더", r["reason"])
        self.assertIsNone(self.fire("Stop"))                              # 다음엔 그냥 끝난다

    def test_subagent_does_not_take_it(self):
        n = steer.put(self.d, "j1", "aa", "본 작업에게")
        self.assertIsNone(self.fire("PostToolUse", agent_id="x1"))
        self.assertEqual(steer.state(self.d, "j1", n), "wait")

    def test_bad_input_is_quiet(self):
        p = subprocess.run([NODE, HOOK, os.path.join(self.d, "j1")], input=b"{", capture_output=True, timeout=30)
        self.assertEqual((p.returncode, p.stdout), (0, b""))


class Queue(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.old = (chat.HELD_PATH, chat.SAID_PATH, chat.LOCALDATA, chat.JOBS_DIR, chat.send, chat.BOX.threads)
        chat.HELD_PATH, chat.SAID_PATH = os.path.join(self.d, "held.json"), os.path.join(self.d, "said.json")
        chat.LOCALDATA = chat.JOBS_DIR = self.d
        self.sent, self.th = [], {"key": "k", "no": 7, "status": "running", "job": "j1", "msgs": []}
        chat.send = lambda d: self.sent.append(d) or {"ok": True}
        chat.BOX.threads = lambda: [self.th]
        self.job("running")
        chat.save_held({"k": [{"id": "aa", "ts": 1, "data": {"text": "바로"}}, {"id": "bb", "ts": 2, "data": {"text": "그림", "files": [1]}}]})

    def tearDown(self):
        chat.HELD_PATH, chat.SAID_PATH, chat.LOCALDATA, chat.JOBS_DIR, chat.send, chat.BOX.threads = self.old

    def job(self, status, ok=True):
        with open(os.path.join(self.d, "j1.json"), "w", encoding="utf-8") as f:
            json.dump({"id": "j1", "status": status, "say_ok": ok}, f)

    def ids(self):
        return [x["id"] for x in chat.load_held().get("k", [])]

    def say(self):
        chat.hold_action({"key": "k", "id": "aa", "say": True})
        return chat.load_held()["k"][0]["say"]["name"]

    def deliver(self, name):
        os.rename(os.path.join(self.d, "j1.say-" + name), os.path.join(self.d, "j1.said-" + name))

    def test_delivered_leaves_queue_and_is_logged(self):
        name = self.say()
        self.assertEqual(chat.hold_flush(), 0)
        self.assertEqual(self.ids(), ["aa", "bb"])                        # 전해지기 전엔 그대로
        self.deliver(name)
        chat.hold_flush()
        self.assertEqual(self.ids(), ["bb"])
        self.assertEqual([x["text"] for x in steer.load_log(chat.SAID_PATH)["k"]], ["바로"])
        self.assertEqual(self.sent, [])
        self.assertFalse([n for n in os.listdir(self.d) if ".said-" in n])

    def test_job_ends_first_then_sent_normally(self):
        name = self.say()
        self.job("done")
        self.th["status"] = "done"
        self.assertEqual(chat.hold_flush(), 1)
        self.assertEqual(self.sent[0]["text"], "바로")
        self.assertEqual(steer.state(self.d, "j1", name), "")             # 늦게 전해지지 않게 거뒀다

    def test_delivered_at_the_very_end_is_not_sent_twice(self):
        name = self.say()
        self.deliver(name)
        self.job("done")
        self.th["status"] = "done"
        chat.hold_flush()
        self.assertNotIn("바로", [x.get("text") for x in self.sent])

    def test_cancel_and_jump(self):
        name = self.say()
        chat.hold_action({"key": "k", "id": "aa"})
        self.assertEqual((self.ids(), steer.state(self.d, "j1", name)), (["bb"], ""))
        chat.save_held({"k": [{"id": "aa", "ts": 1, "data": {"text": "바로"}}]})
        self.deliver(self.say())
        with self.assertRaises(ValueError):
            chat.hold_action({"key": "k", "id": "aa", "jump": True})

    def test_refuses(self):
        with self.assertRaises(ValueError):                               # 파일 붙은 말
            chat.hold_action({"key": "k", "id": "bb", "say": True})
        self.job("running", ok=False)                                     # 훅이 안 붙은 작업
        with self.assertRaises(ValueError):
            chat.hold_action({"key": "k", "id": "aa", "say": True})
        with self.assertRaises(ValueError):
            steer.put(self.d, "../x", "aa", "길")

    def test_settings(self):
        base = os.path.join(self.d, "logs-j1")
        self.assertEqual(chat_runner.guard_settings(["Edit"], base, chat), "")
        if not chat_runner.say_ready(chat):
            self.skipTest("node 없음")
        h = chat.read_json(chat_runner.guard_settings(["Edit"], base, chat, say=os.path.join(self.d, "j1")))["hooks"]
        self.assertEqual(sorted(h), ["PostToolUse", "Stop"])
        self.assertTrue(h["Stop"][0]["hooks"][0]["command"].endswith('/j1"'))


if __name__ == "__main__":
    unittest.main()
