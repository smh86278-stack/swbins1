"""작업대 커버리지(covread) 시험. python -m unittest test_covread"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import covread  # noqa: E402

CLOVER = """<?xml version="1.0"?><coverage><project><package name="x"><file name="/var/www/html/src/A.php">
<line num="2" type="method" name="f" count="0"/><line num="3" type="stmt" count="4"/><line num="4" type="stmt" count="0"/></file></package>
<file name="/var/www/html/src/None.php"><line num="1" type="stmt" count="1"/></file></project></coverage>"""
COBER = """<coverage><sources><source>%s</source></sources><packages><package><classes><class filename="m.py"><lines><line number="1" hits="1"/>
<line number="2" hits="0"/></lines></class></classes></package></packages></coverage>"""


class CovTest(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="cv-"))
        for p, t in {"src/A.php": "<?php\nfunction f() {\n a();\n b();\n}\n", "py/m.py": "a\nb\n"}.items():
            self.w(p, t)

    def tearDown(self):
        def again(fn, p, _):
            os.chmod(p, 0o700)
            fn(p)
        shutil.rmtree(self.tmp, onerror=again)

    def w(self, p, t):
        p = os.path.join(self.tmp, *p.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(t)

    def test_formats(self):
        self.assertEqual(covread.load(self.tmp)["files"], [])
        self.w("build/logs/clover.xml", CLOVER)
        r = covread.load(self.tmp)
        self.assertEqual([(f["path"], f["hit"], f["miss"]) for f in r["files"]], [("src/A.php", [3], [4])])   # 도커 경로도 맞춤, method 줄은 뺌
        self.assertEqual(r["lost"], 1)
        self.w("coverage.xml", COBER % os.path.join(self.tmp, "py"))
        r = covread.load(self.tmp, "coverage.xml")
        self.assertEqual([(f["path"], f["hit"], f["miss"]) for f in r["files"]], [("py/m.py", [1], [2])])
        self.w("coverage/lcov.info", "SF:src\\A.php\nDA:3,2\nDA:4,0\nDA:4,1\nend_of_record\n")
        r = covread.load(self.tmp, "coverage/lcov.info")
        self.assertEqual(r["files"][0]["hit"], [3, 4])
        self.w("bad.xml", "x")
        self.w("coverage-bad.xml", "<a><b></a>")
        with self.assertRaises(ValueError):
            covread.load(self.tmp, "coverage-bad.xml")
        with self.assertRaises(ValueError):
            covread.parse('<!DOCTYPE a [<!ENTITY x "y">]><a/>')

    def test_changed(self):
        g = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", self.tmp] + list(a), check=True, capture_output=True)  # noqa: E731
        g("init", "-q"), g("add", "."), g("commit", "-qm", "1")
        self.w("src/A.php", "<?php\nfunction f() {\n a();\n bbb();\n}\n")
        self.w("new.php", "<?php\n")
        self.assertEqual(covread.changed(self.tmp), {"src/A.php": {4}, "new.php": None})
        self.w("clover.xml", CLOVER)
        os.utime(os.path.join(self.tmp, "clover.xml"), (time.time() - 60,) * 2)
        f = covread.load(self.tmp)["files"][0]
        self.assertEqual((f["new"], f["stale"]), ([4], True))         # 이번에 고친 줄인데 테스트가 안 지나감


if __name__ == "__main__":
    unittest.main()
