"""창·앱 사용 시간(activity.py) 시험 — python -m unittest test_activity (dispatch-chat 폴더에서)."""
import json
import os
import shutil
import tempfile
import time
import unittest

import activity as A

T0 = time.mktime(time.strptime("2026-12-15 09:00:00", "%Y-%m-%d %H:%M:%S"))
DAY = "2026-12-15"


class ActivityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.dir = os.path.join(self.tmp, "activity")
        self.set = os.path.join(self.tmp, "activity.json")
        self.a = A.Activity(self.dir, self.set, reader=None)
        self.a.edit({"op": "on"})

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def feed(self, start, secs, app, title="", idle=0, todo=None):
        t = start
        while t < start + secs:
            self.a.tick(t, app, title, idle, todo)
            t += A.INTERVAL
        return t

    def test_off_records_nothing(self):
        self.a.edit({"op": "off"})
        self.feed(T0, 60, "chrome", "메일")
        self.assertEqual(self.a.summary(DAY, T0 + 60)["total"], 0)
        self.assertFalse(os.path.exists(os.path.join(self.dir, DAY + ".jsonl")))

    def test_apps_titles_and_switch(self):
        t = self.feed(T0, 600, "phpstorm64", "chat.php")
        t = self.feed(t, 300, "chrome", "Jira")
        s = self.a.summary(DAY, t)
        self.assertEqual([a["app"] for a in s["apps"]], ["phpstorm64", "chrome"])
        self.assertAlmostEqual(s["apps"][0]["sec"], 600, delta=6)
        self.assertAlmostEqual(s["total"], 900, delta=10)
        self.assertEqual(s["apps"][1]["titles"][0]["title"], "Jira")
        self.assertEqual(s["hours"][9].get("chrome") and True, True)
        self.assertEqual(s["line"][0][2], "phpstorm64")

    def test_idle_cuts_back(self):
        t = self.feed(T0, 600, "code", "a.py")
        # 손 뗀 지 200초 — 자리 비움, 그 200초는 빠진다
        self.a.tick(t + 200, "code", "a.py", 200)
        s = self.a.summary(DAY, t + 200)
        self.assertLess(s["total"], 610)
        self.assertGreater(s["total"], 590)

    def test_locked_and_sleep_gap(self):
        t = self.feed(T0, 100, "code", "a.py")
        self.a.tick(t, "LockApp", "", 0)
        t2 = self.feed(t + 3600, 100, "code", "a.py")          # 한 시간 뒤 다시 — 사이는 안 셈
        s = self.a.summary(DAY, t2)
        self.assertLess(s["total"], 220)

    def test_todo_binding(self):
        t = self.feed(T0, 300, "code", "x", todo=("td1", "주문 연동 고치기"))
        t = self.feed(t, 120, "chrome", "y", todo=("td1", "주문 연동 고치기"))
        t = self.feed(t, 60, "slack", "z")
        s = self.a.summary(DAY, t)
        self.assertEqual(len(s["todos"]), 1)
        td = s["todos"][0]
        self.assertEqual(td["title"], "주문 연동 고치기")
        self.assertAlmostEqual(td["sec"], 420, delta=10)
        self.assertEqual([x["app"] for x in td["apps"]], ["code", "chrome"])

    def test_hide_and_skip(self):
        self.feed(T0, 60, "KeePass", "내 금고 - 비밀")
        self.a.edit({"op": "skip", "app": "Spotify"})
        self.feed(T0 + 60, 60, "Spotify", "노래")
        s = self.a.summary(DAY, T0 + 120)
        self.assertEqual([a["app"] for a in s["apps"]], ["KeePass"])
        self.assertEqual(s["apps"][0]["titles"][0]["title"], "")

    def test_midnight_split_and_recover(self):
        late = time.mktime(time.strptime("2026-12-15 23:59:00", "%Y-%m-%d %H:%M:%S"))
        t = self.feed(late, 120, "code", "a")
        self.a._save_cur()
        # 꺼졌다 다시 켜짐 — cur.json 이 기록으로 넘어간다
        b = A.Activity(self.dir, self.set, reader=None)
        s1, s2 = b.summary(DAY, t), b.summary("2026-12-16", t)
        self.assertAlmostEqual(s1["total"], 60, delta=6)
        self.assertGreater(s2["total"], 50)
        self.assertIn(DAY, s1["days"])

    def test_forget_and_prune(self):
        self.feed(T0, 60, "code", "a")
        self.a._flush()
        self.a.edit({"op": "forget", "day": DAY})
        self.assertEqual(self.a.summary(DAY, T0)["total"], 0)
        old = os.path.join(self.dir, "2026-10-01.jsonl")
        with open(old, "w", encoding="utf-8") as f:
            f.write(json.dumps({"s": 1, "e": 2, "app": "x"}) + "\n")
        self.a.prune(T0, 30)
        self.assertFalse(os.path.exists(old))
        self.a.edit({"op": "forget", "day": "../../x.js"})       # 날짜 꼴이 아니면 아무것도 안 함


if __name__ == "__main__":
    unittest.main()
