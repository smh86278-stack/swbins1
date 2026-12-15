"""작업대 예약 에이전트(agenttask) 시험 — claude 대신 가짜로. python -m unittest test_agenttask"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import agenttask as at  # noqa: E402

T = {"name": "아침 점검", "prompt": "봐 줘", "every": "weekday", "at": "09:00"}


class FakeAi:
    def __init__(self, test, text, edit=None):
        self.test, self.text, self.fn, self.calls = test, text, edit, []

    def __call__(self, prompt, cwd, kind, model="", edit=False):
        self.calls.append((prompt, cwd, edit))
        if self.fn:
            self.fn(cwd)

        class R:
            state, err, final, tools = "done", "", self.text, []
        return R()


class AgentTest(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="at-"))
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(self.repo)
        self.g("init", "-q", "-b", "main")
        self.g("config", "user.name", "t"), self.g("config", "user.email", "t@example.com")
        with open(os.path.join(self.repo, "a.txt"), "w") as f:
            f.write("1\n")
        self.g("add", "."), self.g("commit", "-qm", "1")
        self.pct = 10

    def tearDown(self):
        def again(fn, p, _):
            os.chmod(p, 0o700)
            fn(p)
        shutil.rmtree(self.tmp, onerror=again)

    def g(self, *a):
        return subprocess.run(["git", "-C", self.repo] + list(a), check=True, capture_output=True).stdout.decode()

    def make(self, ai):
        return at.Agents(os.path.join(self.tmp, "store"), ai, lambda s: None, lambda: [{"id": "five_hour", "pct": self.pct}])

    def wait(self, a):
        for _ in range(200):
            if not a.now:
                return a.view()
            time.sleep(0.05)
        raise AssertionError("안 끝남")

    def test_next_time(self):
        f = lambda s: time.mktime(time.strptime(s, "%Y-%m-%d %H:%M"))  # noqa: E731
        nx = lambda s, **k: time.strftime("%Y-%m-%d %H:%M", time.localtime(at.next_time(dict(at.check(T), **k), f(s))))  # noqa: E731
        self.assertEqual(nx("2026-12-15 08:00"), "2026-12-15 09:00")
        self.assertEqual(nx("2026-12-18 09:00"), "2026-12-21 09:00")           # 금 → 월
        self.assertEqual(nx("2026-12-31 10:00", every="day"), "2027-01-01 09:00")
        self.assertEqual(nx("2026-12-15 10:00", every="week", dow=6), "2026-12-20 09:00")
        self.assertEqual(nx("2026-12-15 10:00", every="hours", hours=6), "2026-12-15 15:00")
        for bad in ({"at": "25:00"}, {"every": "x"}, {"prompt": ""}):
            with self.assertRaises(ValueError):
                at.check(dict(T, **bad))

    def test_read_quiet_and_hold(self):
        a = self.make(FakeAi(self, "문제 하나 — a.txt:1"))
        t = a.put(self.repo, T)
        a.tick(t["next"] + 60)
        v = self.wait(a)
        self.assertEqual((v["new"], v["runs"][0]["state"], v["runs"][0]["text"]), (1, "new", "문제 하나 — a.txt:1"))
        self.assertGreater(v["tasks"][0]["next"], t["next"])
        a.ai = FakeAi(self, at.NONE)
        self.pct = 90
        a.tick(v["tasks"][0]["next"] + 60)
        self.assertIsNone(a.now)                                              # 한도 90% — 미룬다
        self.assertEqual(a.view()["hold"], 90)
        self.pct = 5
        a.tick(v["tasks"][0]["next"] + 120)
        self.assertEqual(self.wait(a)["runs"][0]["state"], "quiet")
        self.assertEqual(a.view()["new"], 1)
        n = len(a.view()["runs"])
        a.tick(a.view()["tasks"][0]["next"] + 8 * 3600)                       # 너무 늦은 것은 건너뛴다
        self.assertIsNone(a.now)
        self.assertEqual(len(a.view()["runs"]), n)

    def test_edit(self):
        def edit(cwd):
            with open(os.path.join(cwd, "a.txt"), "w") as f:
                f.write("2\n")
        a = self.make(FakeAi(self, "고침", edit))
        t = a.put(self.repo, dict(T, mode="edit"))
        a.run_now(t["id"]), a.tick()
        r = self.wait(a)["runs"][0]
        self.assertTrue(r["ok"], r["text"])
        self.assertTrue(r["branch"].startswith(at.PREFIX))
        self.assertIn("+2", a.diff(r["id"])["diff"])
        with open(os.path.join(self.repo, "a.txt")) as f:
            self.assertEqual(f.read(), "1\n")                                 # 지금 폴더는 그대로
        self.assertEqual(len(self.g("worktree", "list").splitlines()), 1)
        a.discard(r["id"])
        self.assertEqual(self.g("branch").split(), ["*", "main"])
        a.ai = FakeAi(self, at.NONE)
        a.run_now(t["id"]), a.tick()
        r = self.wait(a)["runs"][0]
        self.assertEqual((r["state"], r["branch"]), ("quiet", ""))            # 안 고쳤으면 빈 브랜치도 안 남김
        self.assertEqual(self.g("branch").split(), ["*", "main"])


if __name__ == "__main__":
    unittest.main()
