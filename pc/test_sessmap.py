"""작업대 세션 지도(sessmap) 시험. python -m unittest test_sessmap"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sessmap  # noqa: E402


class SessMapTest(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="sm-"))
        self.repo, self.wt = os.path.join(self.tmp, "repo"), os.path.join(self.tmp, "wt")
        os.makedirs(self.repo)
        self.g(self.repo, "init", "-q", "-b", "main")
        self.w(self.repo, "a.txt", "1\n2\n3\n")
        self.w(self.repo, "b.txt", "b\n")
        self.g(self.repo, "add", "."), self.g(self.repo, "commit", "-qm", "1")
        self.g(self.repo, "worktree", "add", "-q", "-b", "task", self.wt)

    def tearDown(self):
        def again(fn, p, _):
            os.chmod(p, 0o700)
            fn(p)
        shutil.rmtree(self.tmp, onerror=again)

    def g(self, d, *a):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", d] + list(a), check=True, capture_output=True).stdout.decode()

    def w(self, d, p, t):
        with open(os.path.join(d, p), "w", newline="\n") as f:
            f.write(t)

    def sess(self, name, files, title="일"):
        d = os.path.join(self.tmp, "projects", "x")
        os.makedirs(d, exist_ok=True)
        now = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())
        rows = [{"type": "user", "cwd": self.repo, "timestamp": now, "message": {"content": title}}]
        rows += [{"type": "assistant", "timestamp": now, "message": {"content": [{"type": "tool_use", "name": t, "input": {"file_path": f}}]}} for t, f in files]
        with open(os.path.join(d, name + ".jsonl"), "a", encoding="utf-8") as f:
            f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)

    def test_sessions(self):
        m = sessmap.SessionMap(os.path.join(self.tmp, "projects"))
        a, aw = os.path.join(self.repo, "a.txt"), os.path.join(self.wt, "a.txt")
        self.sess("s1", [("Edit", a), ("Edit", a), ("Read", os.path.join(self.repo, "b.txt"))], "주문 고치기")
        self.sess("s2", [("Write", a), ("Edit", os.path.join(self.tmp, "other.txt"))])
        self.sess("s3", [("Edit", aw)])
        v = m.view(self.repo)
        self.assertEqual([t["branch"] for t in v["trees"]], ["main", "task"])
        s1 = next(s for s in v["sessions"] if s["id"] == "s1")
        self.assertEqual((s1["title"], [(f["path"], f["n"]) for f in s1["files"]]), ("주문 고치기", [("a.txt", 2)]))
        self.assertEqual([(x["path"], len(x["who"]), x["same_tree"]) for x in v["shared"]], [("a.txt", 3, True)])
        self.sess("s1", [("Edit", a)])                            # 늘어난 부분만 더 읽는다
        self.assertEqual(next(s for s in m.view(self.wt)["sessions"] if s["id"] == "s1")["files"][0]["n"], 3)

    def test_clashes(self):
        self.assertEqual(sessmap.clashes(self.repo)["pairs"], [])
        self.w(self.repo, "a.txt", "1\nmain\n3\n")                  # 커밋 안 한 것
        self.w(self.wt, "a.txt", "1\ntask\n3\n")
        self.w(self.wt, "b.txt", "bb\n")
        self.g(self.wt, "commit", "-qam", "2")
        self.w(self.repo, "n.txt", "x"), self.w(self.wt, "n.txt", "y")
        before = self.g(self.repo, "status", "--porcelain")
        p = sessmap.clashes(self.repo)["pairs"]
        self.assertEqual([(x["a"], x["b"], x["files"], x["new"]) for x in p], [("main", "task", ["a.txt"], ["n.txt"])])
        self.assertEqual(self.g(self.repo, "status", "--porcelain"), before)
        self.assertEqual(self.g(self.repo, "stash", "list"), "")


if __name__ == "__main__":
    unittest.main()
