# -*- coding: utf-8 -*-
"""메일 없이 쓰기(localbox) — 대화함 모양 · 시작 · 맡기고 답 받기 · 메일을 나중에 연결 · 폴더 열기. 진짜 설정은 건드리지 않는다.

    python -m unittest test_localbox
"""
import os
import shutil
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
for d in (HERE, os.path.join(HERE, "..", "tools", "dispatch-chat")):
    if os.path.isfile(os.path.join(d, "chat.py")):
        sys.path.insert(0, d)

import chat  # noqa: E402
import chat_runner  # noqa: E402
import localbox  # noqa: E402

FAKE = '''import json, sys
p = sys.stdin.buffer.read().decode("utf-8")
print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "답: " + p.strip()[:40], "session_id": "11111111-2222-3333-4444-555555555555", "total_cost_usd": 0.01, "duration_ms": 5}))
'''


class LocalBoxTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.box = localbox.LocalBox(os.path.join(self.tmp, "box"))

    def test_like_imap(self):
        raw = "Subject: #c 안녕\r\nFrom: me@this-pc.local\r\n\r\n본문\r\n\r\n둘째 문단".encode("utf-8")
        self.assertEqual(self.box.uid("SEARCH", "SINCE", "01-Jan-2020")[1], [b""])
        self.assertEqual(self.box.append("INBOX", "", None, raw)[0], "OK")
        self.box.append("INBOX", "", None, raw)
        self.assertEqual(chat.resolve_folders(self.box, ["INBOX"]), ["INBOX"])
        self.assertEqual(self.box.uid("SEARCH", "SINCE", "01-Jan-2020")[1], [b"1 2"])
        self.assertEqual(self.box.uid("SEARCH", "SINCE", "01-Jan-2099")[1], [b""])
        heads = chat_runner._items(self.box.uid("FETCH", "1,2,9", "(UID INTERNALDATE BODY.PEEK[HEADER.FIELDS (SUBJECT)])")[1])
        self.assertEqual(len(heads), 2)
        self.assertNotIn("본문".encode("utf-8"), heads[0][1])
        self.assertAlmostEqual(chat_runner._idate(heads[0][0]), time.time(), delta=5)
        self.assertEqual(self.box.uid("FETCH", "2", "(BODY.PEEK[])")[1][0][1], raw)


class SubjectTest(unittest.TestCase):
    def test_space_kept(self):
        """긴 한글 제목을 접어도 빈칸이 남는다(파이썬 표준 접기는 하나를 잃는다)."""
        import email
        from email.message import EmailMessage
        for n in range(1, 60):
            t = "#c README.md 첫 줄이 뭐야? " + "가 나다 " * n + "답해 줘"
            m = EmailMessage(policy=chat_runner.MAIL_POLICY)
            m["Subject"] = t
            m.set_content("본문")
            self.assertEqual(chat.decode_hdr(email.message_from_bytes(m.as_bytes())["Subject"]), t)


class LocalModeTest(unittest.TestCase):
    """설정이 하나도 없는 PC — 폴더 하나로 시작해 맡기고 답을 받는다."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.work = os.path.join(self.tmp, "일할 폴더")
        os.makedirs(self.work)
        names = [n for n in ("OWN_CFG", "GATEWAY_CFG", "KIT_CFG", "LOCAL_DIR", "LOG_PATH", "HIDDEN_PATH", "CLEARED_PATH", "URGENT_PATH",
                             "LOCALDATA", "INBOX", "JOBS_DIR", "RUNNER", "BOX", "IDE_TASKS") if hasattr(chat, n)]
        for n in names:
            self.addCleanup(setattr, chat, n, getattr(chat, n))
        chat.GATEWAY_CFG = chat.INBOX = chat.JOBS_DIR = chat.KIT_CFG = ""
        chat.LOCALDATA = self.tmp
        for n, f in (("OWN_CFG", "own.json"), ("LOCAL_DIR", "localbox"), ("LOG_PATH", "chat.log"), ("HIDDEN_PATH", "hidden.json"),
                     ("CLEARED_PATH", "cleared.json"), ("URGENT_PATH", "urgent.json"), ("IDE_TASKS", "tasks.json")):
            setattr(chat, n, os.path.join(self.tmp, f))
        chat.BOX = chat.Box()
        chat.RUNNER = self.r = chat_runner.Runner(chat, os.path.join(self.tmp, "runner"))
        fake = os.path.join(self.tmp, "fake.py")
        with open(fake, "w", encoding="utf-8") as f:
            f.write(FAKE)
        self.r.gateway_here = lambda: ""
        self.r.claude_cmd = lambda: [sys.executable, "-X", "utf8", fake]

    def test_start_and_answer(self):
        chat.BOX.poll()
        self.assertEqual(chat.BOX.error, "setup")
        self.assertEqual(chat.local_why(), "")
        with self.assertRaises(ValueError):
            chat.setup_local({"workdir": os.path.join(self.tmp, "없음")})
        chat.setup_local({"workdir": self.work})
        cfg, src = chat.load_cfg()
        self.assertEqual((cfg["mail_via"], src, cfg["send_mode"]), ("local", "own", "append"))
        chat.send({"text": "고쳐 줘", "mode": "write"})
        self.r.cycle()
        jobs = list(self.r.iter_jobs())
        self.assertEqual([j["status"] for j in jobs], ["queued"])                       # 이 화면에서만 맡길 수 있으니 다시 묻지 않는다
        self.assertTrue(self.r.run_next())
        chat.BOX.poll()
        t = chat.BOX.threads()
        self.assertEqual((len(t), t[0]["status"]), (1, "done"))
        self.assertIn("답: ", t[0]["msgs"][-1]["text"])
        self.assertEqual(chat.BOX.error, "")
        chat.send({"key": t[0]["key"], "text": "이어서"})                                 # 같은 대화로 이어진다
        self.r.cycle()
        self.r.run_next()
        chat.BOX.poll()
        self.assertEqual(len(chat.BOX.threads()), 1)
        self.assertEqual(len(list(self.r.iter_jobs())), 2)

    def test_mail_later_keeps_talk(self):
        chat.setup_local({"workdir": self.work})
        chat.send({"text": "안녕", "mode": "read"})
        own = chat.read_json(chat.OWN_CFG)
        chat.write_json(chat.OWN_CFG, dict(own, run_since=1.0))
        mail = localbox.LocalBox(os.path.join(self.tmp, "mail"))                        # 가짜 메일 서버
        real = chat.imap_connect
        self.addCleanup(setattr, chat, "imap_connect", real)
        self.addCleanup(setattr, chat, "protect_secret", chat.protect_secret)
        self.addCleanup(setattr, chat, "unprotect_secret", chat.unprotect_secret)
        chat.protect_secret = lambda s, *a: "x"
        chat.unprotect_secret = lambda s, *a: "pw"
        chat.imap_connect = lambda cfg, pw: mail
        chat.save_setup({"user": "me@x.test", "password": "pw", "imap_host": "h", "smtp_host": "h"})
        self.assertGreater(chat.read_json(chat.OWN_CFG)["run_since"], 1.0)              # 메일함에 전부터 있던 지시를 새 일로 돌리지 않게
        self.assertEqual(chat.load_cfg()[0]["user"], "me@x.test")
        chat.BOX = chat.Box()
        chat.BOX.poll()
        self.assertEqual([t["title"] for t in chat.BOX.threads()], ["안녕"])

    def test_folders(self):
        chat.setup_local({"workdir": self.work})
        a = os.path.join(self.tmp, "my-app")
        os.makedirs(a)
        r = chat.folder_action({"act": "add", "path": a})
        self.assertEqual(r["key"], "my_app")
        self.assertTrue(chat.folder_action({"act": "add", "path": a})["already"])
        self.assertEqual([(x["path"], bool(x.get("mine"))) for x in chat.ide_roots() if x["kind"] == "folder"], [(self.work, False), (a, True)])
        chat.folder_action({"act": "remove", "path": a})
        self.assertEqual([x["path"] for x in chat.ide_roots() if x["kind"] == "folder"], [self.work])
        self.assertTrue(os.path.isdir(a))
        with self.assertRaises(ValueError):
            chat.folder_action({"act": "add", "path": os.path.join(self.tmp, "없음")})

    def test_ide_default_on(self):
        self.assertTrue(chat.ide_on())
        chat.write_json(chat.OWN_CFG, {"ide_on": False})                                # 끈 사람은 그대로
        self.assertFalse(chat.ide_on())

    def test_gateway_pc_not_allowed(self):
        self.r.gateway_here = lambda: r"C:\gw"
        self.assertIn("게이트웨이", chat.local_why())
        with self.assertRaises(ValueError):
            chat.setup_local({"workdir": self.work})

    @unittest.skipUnless(hasattr(chat, "KIT_CFG"), "키트 판만")
    def test_kit_mail_for_alerts_only(self):
        """키트에 알림용 메일만 적어 두고 「메일로 일 맡기기」를 안 켠 PC — 그 메일함을 쓰지 않고 혼자 시작할 수 있다."""
        chat.KIT_CFG = os.path.join(self.tmp, "kit.json")
        chat.write_json(chat.KIT_CFG, {"mail": {"user": "me@x.test", "password_enc": "x"}, "dispatch": {"enabled": False}})
        self.assertEqual(chat.local_why(), "")
        chat.setup_local({"workdir": self.work})
        self.assertEqual(chat.load_cfg()[0]["mail_via"], "local")


if __name__ == "__main__":
    unittest.main()
