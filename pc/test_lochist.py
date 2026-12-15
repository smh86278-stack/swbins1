"""작업대 로컬 이력(lochist) 시험. python -m unittest test_lochist"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lochist  # noqa: E402


class LocalHistoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="lh-"))
        self.root = os.path.join(self.tmp, "proj")
        os.makedirs(os.path.join(self.root, "src"))
        self.h = lochist.LocalHistory(os.path.join(self.tmp, "store"))

    def tearDown(self):
        def again(fn, p, _):
            os.chmod(p, 0o700)
            fn(p)
        shutil.rmtree(self.tmp, onerror=again)

    def w(self, rel, text):
        p = os.path.join(self.root, rel)
        with open(p, "wb") as f:
            f.write(text.encode())
        t = time.time_ns() + self.tick * 10**9                   # 같은 순간에 같은 크기로 바꿔도 알아보게
        self.tick += 1
        os.utime(p, ns=(t, t))

    tick = 1

    def git(self, *a):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", self.root] + list(a), check=True, capture_output=True)

    def kinds(self):
        return [(e["kind"], e["path"]) for e in self.h.events(self.root)]

    def test_plain_folder(self):
        self.w("src/a.php", "one")
        self.w(".env", "PW=1")
        self.assertEqual(self.h.scan(self.root), 0)               # 처음은 바탕만
        self.w("src/a.php", "two")
        self.w(".env", "PW=2")
        self.assertEqual(self.h.scan(self.root), 1)               # .env 는 안 담는다
        e = self.h.events(self.root, "src/a.php")[0]
        self.assertEqual(self.h.read(self.root, "src/a.php", e["was"])["text"], "one")
        os.remove(os.path.join(self.root, "src", "a.php"))
        self.h.scan(self.root)
        e = self.h.events(self.root)[0]
        self.assertEqual((e["kind"], e["exists"]), ("del", False))
        self.h.undelete(self.root, "src/a.php", e["was"])
        with open(os.path.join(self.root, "src", "a.php")) as f:
            self.assertEqual(f.read(), "two")
        with self.assertRaises(ValueError):
            self.h.undelete(self.root, "src/a.php", e["was"])     # 이미 있으면 덮지 않는다
        with self.assertRaises(ValueError):
            self.h.read(self.root, "src/a.php", "b:" + "0" * 40)
        n = len(self.h.events(self.root))
        h2 = lochist.LocalHistory(self.h.base)                    # 다시 켜도 이어진다
        self.assertEqual(h2.scan(self.root), 0)
        self.assertEqual(len(h2.events(self.root)), n)
        self.w("src/a.php", "two")                                # 날짜만 바뀐 것
        self.assertEqual(h2.scan(self.root), 0)

    def test_git_and_branch(self):
        self.git("init", "-q")
        self.w("src/a.php", "one\n")
        self.w("src/b.php", "bb\n")
        self.git("add", ".")
        self.git("commit", "-qm", "1")
        self.h.scan(self.root)
        r = self.h._root(self.root)
        self.assertTrue(r.files["src/a.php"][2].startswith("g:"))  # 커밋과 같으면 git 에서 꺼낸다
        self.w("src/a.php", "claude\n")
        os.remove(os.path.join(self.root, "src", "b.php"))
        self.h.scan(self.root)
        self.assertEqual(sorted(self.kinds()), [("del", "src/b.php"), ("mod", "src/a.php")])
        for e in self.h.events(self.root):
            self.assertEqual(self.h.read(self.root, e["path"], e["was"])["text"].replace("\r\n", "\n"), "one\n" if e["path"] == "src/a.php" else "bb\n")
        self.git("checkout", "-q", ".")
        self.h.scan(self.root)
        n = len(self.kinds())
        self.git("checkout", "-qb", "x")
        self.w("src/c.php", "c\n")
        self.h.scan(self.root)
        self.git("add", ".")
        self.git("commit", "-qm", "2")
        self.h.scan(self.root)
        self.assertEqual(len(self.kinds()), n + 1)                # 새 파일 하나만, 커밋은 이력이 아님
        self.w("src/a.php", "x\n")
        self.h.scan(self.root)
        self.git("commit", "-qam", "3")
        self.h.scan(self.root)
        n = len(self.kinds())
        self.git("checkout", "-q", "-")                           # 브랜치 되돌리기 — a 가 바뀌지만 이력이 아님
        self.h.scan(self.root)
        self.assertEqual([e["path"] for e in self.h.events(self.root)][:len(self.kinds()) - n], [x for x in ["src/c.php"] if len(self.kinds()) > n])

    def test_prune(self):
        self.w("a.txt", "1")
        self.h.scan(self.root)
        self.w("a.txt", "2")
        self.h.scan(self.root)
        self.h.prune(days=-1, limit=10**9)
        self.assertEqual(self.h.events(self.root), [])
        self.h.prune(limit=0)
        self.assertEqual(sum(len(f) for _, _, f in os.walk(self.h.blobs)), 0)


if __name__ == "__main__":
    unittest.main()
