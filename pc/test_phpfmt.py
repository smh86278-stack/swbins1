"""phpfmt.py 시험 — 어느 도구를 고르나 · 파일은 안 건드리나 · 문법 오류. 진짜 도구 대신 가짜(진짜 Pint 1.x·CS-Fixer 3·phpcbf 4 는 12-16 에 손으로 확인)."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import phpfmt  # noqa: E402

FAKE = """<?php
$f = null; foreach ($argv as $a) if (substr($a, -4) === '.php' && strpos($a, '--') !== 0 && $a !== $argv[0]) $f = $a;
file_put_contents($f, str_replace('a  =', 'a =', file_get_contents($f)));
"""


@unittest.skipUnless(shutil.which("php"), "php 가 없음")
class FmtTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="fmt")
        os.makedirs(self.d + "/vendor/bin")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def put(self, p, s=FAKE):
        with open(os.path.join(self.d, p), "w", encoding="utf-8") as f:
            f.write(s)

    def test_pick(self):
        self.assertEqual(phpfmt.run(self.d, "a.php", "<?php"), {"tool": ""})
        self.put("vendor/bin/pint")
        self.put("vendor/bin/phpcbf")
        self.assertEqual(phpfmt.find(self.d)[0], "pint")
        self.put("phpcs.xml", "<ruleset/>")
        self.assertEqual(phpfmt.find(self.d)[0], "phpcbf")                       # 설정이 있는 쪽 먼저

    def test_run(self):
        self.put("vendor/bin/pint")
        self.put("a.php", "디스크의 글")
        v = phpfmt.run(self.d, "a.php", "<?php\n$a  = '한글';\n")
        self.assertEqual(v, {"tool": "Pint", "text": "<?php\n$a = '한글';\n", "same": False})
        with open(self.d + "/a.php", encoding="utf-8") as f:
            self.assertEqual(f.read(), "디스크의 글")
        self.assertTrue(phpfmt.run(self.d, "a.php", v["text"])["same"])
        with self.assertRaisesRegex(ValueError, "문법 오류.*줄 2"):
            phpfmt.run(self.d, "a.php", "<?php\n$a  = ;\n")


if __name__ == "__main__":
    unittest.main()
