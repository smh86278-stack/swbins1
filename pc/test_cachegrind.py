"""작업대 Xdebug 프로파일(cachegrind) 시험 — Xdebug 3 모양 표본. python -m unittest test_cachegrind"""
import gzip
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cachegrind as cg  # noqa: E402

SAMPLE = """version: 1
creator: xdebug 3.3.2 (PHP 8.3.0)
cmd: C:\\proj\\run.php
part: 1
positions: line

events: Time_(10ns) Memory_(bytes)

fl=(1) php:internal
fn=(1) php::usleep
12 300000 0

fl=(2) C:\\proj\\lib.php
fn=(2) Order->load
5 1000 2048
cfl=(1)
cfn=(1)
calls=2 0 0
12 300000 0

fl=(2)
fn=(3) Order->save
20 500 1024

fl=(3) C:\\proj\\run.php
fn=(4) {main}
1 200 512
cfl=(2)
cfn=(2)
calls=1 0 0
3 301000 2048
cfl=(2)
cfn=(3)
calls=3 0 0
4 500 1024

summary: 301700 3584
"""


class CachegrindTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="cg-")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write(self, name, gz=False):
        p = os.path.join(self.tmp, name)
        if gz:
            with gzip.open(p, "wt", encoding="utf-8") as f:
                f.write(SAMPLE)
        else:
            with open(p, "w", encoding="utf-8") as f:
                f.write(SAMPLE)
        return p

    def test_parse_costs(self):
        p = cg.parse(self._write("cachegrind.out.1"))
        f = {v["name"]: v for v in p["funcs"].values()}
        self.assertEqual(p["events"], ["Time_(10ns)", "Memory_(bytes)"])
        self.assertEqual(f["{main}"]["self"], [200, 512])
        self.assertEqual(f["{main}"]["incl"], [301700, 3584])               # 자기 + 부른 것들의 포함 비용
        self.assertEqual(f["Order->load"]["self"], [1000, 2048])
        self.assertEqual(f["Order->load"]["incl"], [301000, 2048])
        self.assertEqual((f["Order->save"]["calls"], f["php::usleep"]["calls"], f["{main}"]["calls"]), (3, 2, 1))
        self.assertEqual(f["Order->save"]["file"], "C:\\proj\\lib.php")     # fl=(2) 줄인 이름 다시 씀
        self.assertEqual(p["total"], [301700, 3584])

    def test_summary_and_gzip(self):
        s = cg.summary(self._write("cachegrind.out.2.gz", gz=True))
        self.assertEqual([x["name"] for x in s["funcs"]][:2], ["{main}", "Order->load"])
        load = s["funcs"][1]
        self.assertEqual([c["name"] for c in load["callers"]], ["{main}"])
        self.assertEqual(load["callees"][0]["name"], "php::usleep")
        self.assertEqual(load["callees"][0]["calls"], 2)
        self.assertTrue(s["funcs"][[x["name"] for x in s["funcs"]].index("php::usleep")]["internal"])
        self.assertEqual(s["events"], ["시간", "메모리"])
        self.assertAlmostEqual(s["total"][0] * s["scale"][0], 3.017)         # ms

    def test_find_and_cmd(self):
        self._write("cachegrind.out.1")
        self._write("other.txt")
        self.assertEqual([x["name"] for x in cg.find([self.tmp, os.path.join(self.tmp, "없음")])], ["cachegrind.out.1"])
        with self.assertRaises(ValueError):
            cg.parse(self._bad())
        cmd = cg.profile_cmd({"dll": "C:/x/php_xdebug.dll"}, os.path.join(self.tmp, "prof"), "C:/proj/run.php", "--n 3")
        self.assertIn('-d zend_extension="C:/x/php_xdebug.dll"', cmd)
        self.assertIn("xdebug.mode=profile", cmd)
        self.assertTrue(cmd.endswith('"C:/proj/run.php" --n 3'))
        with self.assertRaises(ValueError):
            cg.profile_cmd({}, self.tmp, "a.php")                            # Xdebug 없음

    def _bad(self):
        p = os.path.join(self.tmp, "cachegrind.out.bad")
        with open(p, "w") as f:
            f.write("hello\n")
        return p


if __name__ == "__main__":
    unittest.main()
