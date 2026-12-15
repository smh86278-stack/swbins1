"""작업대 AI 셀프 리뷰(selfrev) 시험 — 변경분 모으기·답 읽기. python -m unittest test_selfrev"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import selfrev  # noqa: E402


class SelfReviewTest(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="sr-"))
        self.g("init", "-q", "-b", "main")
        self.w("a.php", "1\n2\n3\n")
        self.g("add", "."), self.g("commit", "-qm", "1")

    def tearDown(self):
        def again(fn, p, _):
            os.chmod(p, 0o700)
            fn(p)
        shutil.rmtree(self.tmp, onerror=again)

    def g(self, *a):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", self.tmp] + list(a), check=True, capture_output=True)

    def w(self, p, t):
        with open(os.path.join(self.tmp, p), "w", newline="\n") as f:
            f.write(t)

    def test_collect(self):
        self.g("checkout", "-qb", "x")
        self.w("a.php", "1\n-- two\n++ plus\n3\n")              # 내용이 머리 줄처럼 생겨도
        self.g("commit", "-qam", "2")
        self.w("new.php", "n1\nn2\n")
        self.w(".env", "PW=secret-value\n")
        self.w("composer.lock", "{}\n")
        c = selfrev.collect(self.tmp, "work")
        self.assertEqual(c["lines"], {"new.php": {1, 2}})
        self.assertEqual(sorted(c["skipped"]), [".env", "composer.lock"])
        self.assertNotIn("secret-value", c["diff"])
        c = selfrev.collect(self.tmp, "branch")
        self.assertEqual((c["base"], c["lines"]), ("main", {"a.php": {2, 3}, "new.php": {1, 2}}))
        self.assertIn("    2 +-- two", c["diff"])
        self.assertIn("    3 +++ plus", c["diff"])
        p = selfrev.prompt(self.tmp, c)
        self.assertNotIn("우리_규칙", p)
        selfrev.make_rules(self.tmp)
        self.assertIn("우리_규칙", selfrev.prompt(self.tmp, c))

    def test_parse(self):
        lines = {"a.php": {2, 3}}
        r = selfrev.parse('살펴봤습니다 [참고].\n```json\n[{"path":"a.php","line":9,"sev":"low","title":"t"},{"path":"a.php","line":2,"sev":"high","title":"u","why":"w [x]"},{"path":"zz.php","line":1,"title":"없는 파일"}]\n```', lines)
        self.assertEqual([(x["title"], x["line"], x["near"]) for x in r], [("u", 2, False), ("t", 3, True)])
        self.assertEqual(selfrev.parse("[]", lines), [])
        with self.assertRaises(ValueError):
            selfrev.parse("모르겠습니다", lines)


if __name__ == "__main__":
    unittest.main()
