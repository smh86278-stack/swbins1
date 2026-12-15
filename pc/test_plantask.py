"""작업대 병렬 할 일(plantask) 시험 — claude 대신 가짜로. python -m unittest test_plantask"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import plantask as pt  # noqa: E402

PLAN = """# 계획
- [ ] 1. a 고치기
  - 파일: a.txt
- [ ] 2. b 고치기
  - 파일: b.txt
- [ ] 3. a 또 고치기
  - 파일: a.txt
  - 먼저: 1
- [ ] 4. a 다르게
  - 파일: a.txt
- [x] 5. 끝난 것
"""


class PlanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="pt-"))
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(self.repo)
        self.g("init", "-q", "-b", "main")
        self.g("config", "user.name", "t")
        self.g("config", "user.email", "t@example.com")
        for f in "ab":
            with open(os.path.join(self.repo, f + ".txt"), "w") as h:
                h.write("0\n")
        self.g("add", ".")
        self.g("commit", "-qm", "0")
        self.now = self.most = 0
        self.boom = set()
        self.lk = threading.Lock()
        self.seen = {}

    def tearDown(self):
        def again(fn, p, _):
            os.chmod(p, 0o700)
            fn(p)
        shutil.rmtree(self.tmp, onerror=again)

    def g(self, *a):
        return subprocess.run(["git", "-C", self.repo] + list(a), check=True, capture_output=True).stdout.decode()

    def ai(self, prompt, cwd, kind, model="", edit=False):
        n = int(re.search(r"맡은 일 — (\d+)번", prompt).group(1))
        test = self

        class R:
            state, err, final, tools, t0 = "running", "", "했음 %d" % n, [], time.time()

            def stop(self):
                self.err = "멈춤"

        r = R()

        def go():
            with test.lk:
                test.now += 1
                test.most = max(test.most, test.now)
            f = os.path.join(cwd, "b.txt" if n == 2 else "a.txt")
            with open(f) as h:
                test.seen[n] = h.read()
            time.sleep(0.4)
            with open(f, "a" if n == 3 else "w") as h:
                h.write("%d\n" % n)
            with test.lk:
                test.now -= 1
            if n in test.boom:
                r.err = "펑"
            r.state = "done"
        threading.Thread(target=go).start()
        return r

    def wait(self, a, pid):
        for _ in range(600):
            p = next(x for x in a.view()["list"] if x["id"] == pid)
            if not any(t["state"] in pt.LIVE for t in p["items"]) and not a.live:
                time.sleep(0.2)
                return {t["n"]: t for t in p["items"]}
            time.sleep(0.05)
        raise AssertionError("안 끝남")

    def make(self, pct=0):
        return pt.Plans(os.path.join(self.tmp, "store"), self.ai, lambda s: None, lambda: [{"id": "five_hour", "pct": pct}])

    def test_split(self):
        ts, warn = pt.split(PLAN)
        self.assertEqual([(t["n"], t["deps"], t["done"]) for t in ts], [(1, [], False), (2, [], False), (3, [1], False), (4, [], False), (5, [], True)])
        self.assertEqual(len(warn), 2)                                   # 1-4, 3-4 (1-3 은 차례가 있음)
        self.assertEqual(pt.loop([{"n": 1, "deps": [2]}, {"n": 2, "deps": [1]}, {"n": 3, "deps": []}]), [1, 2])

    def test_run(self):
        a = self.make()
        pid = a.start(self.repo, "계획", PLAN, par=2)
        v = self.wait(a, pid)
        self.assertEqual({n: t["state"] for n, t in v.items()}, {1: "ok", 2: "ok", 3: "ok", 4: "ok"}, v)
        self.assertEqual(self.most, 2)
        self.assertEqual(self.seen[3], "1\n")                            # 먼저 한 1번 결과 위에서
        self.assertIn("+3", a.diff(pid, 3)["diff"])
        self.assertNotIn("\n+1\n", a.diff(pid, 3)["diff"])
        self.assertEqual([(c["a"], c["b"], c["files"]) for c in a.clash(pid)], [(1, 4, ["a.txt"]), (3, 4, ["a.txt"])])
        s = a.gather(pid)
        self.assertEqual((s["got"], [b["n"] for b in s["bad"]]), ([1, 2, 3], [4]))
        self.assertEqual(self.g("show", s["branch"] + ":a.txt"), "1\n3\n")
        self.assertEqual(self.g("status", "--porcelain"), "")
        self.assertEqual(len(self.g("worktree", "list").splitlines()), 1)
        a.drop(pid)
        self.assertEqual(self.g("branch").split(), ["*", "main"])

    def test_fail_again_hold(self):
        a = self.make()
        self.boom = {1}
        pid = a.start(self.repo, "", PLAN, picks=[1, 3], par=4)
        v = self.wait(a, pid)
        self.assertEqual((v[1]["state"], v[3]["state"], v[1]["branch"]), ("err", "skip", ""))
        self.boom = set()
        a.again(pid, 1, "잘")
        v = self.wait(a, pid)
        self.assertEqual((v[1]["state"], v[3]["state"]), ("ok", "ok"))
        b = self.make(90)
        pid = b.start(self.repo, "", PLAN, picks=[2])
        self.assertEqual(next(x for x in b.view()["list"] if x["id"] == pid)["items"][0]["state"], "wait")     # 한도 90% — 시작 안 함
        b.stop(pid)
        self.assertEqual(next(x for x in b.view()["list"] if x["id"] == pid)["items"][0]["state"], "stop")


if __name__ == "__main__":
    unittest.main()
