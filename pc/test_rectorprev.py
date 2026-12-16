"""작업대 Rector 미리 보기(rectorprev) 시험 — 가짜 rector 로. python -m unittest test_rectorprev"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rectorprev as rp  # noqa: E402

FAKE = """import json,sys,os
a=sys.argv[1:]
fs=[x for x in ("a.php","b.php") if not [p for p in a if p.endswith(".php")] or x in a]
if "--dry-run" not in a:
    for f in fs: open(f,"w").write("new")
print("[WARNING] x")
print(json.dumps({"totals":{"changed_files":len(fs),"errors":1},"file_diffs":[{"file":f,"diff":"--- Original\\n+++ New\\n-old\\n+new","applied_rectors":["Rector\\\\A\\\\FooRector"]} for f in fs],"errors":[{"message":"m","file":"a.php","line":3}]}))
sys.exit(2)
"""


class RectorTest(unittest.TestCase):
    def test_parse(self):
        self.assertIsNone(rp.parse("boom", "."))
        self.assertEqual(rp.parse('{"totals":{"changed_files":0,"errors":0}}', "."), {"files": [], "errors": []})
        self.assertIn("not found", rp.fatal('{"fatal_errors":["Class X not found"]}'))
        self.assertEqual(rp.fatal("boom"), "")

    def test_conf_skips_vendor(self):
        d = tempfile.mkdtemp()
        try:
            os.makedirs(os.path.join(d, "vendor"))
            rp.make_conf(d)
            with open(os.path.join(d, "rector.php"), encoding="utf-8") as f:
                t = f.read()
            self.assertIn("->withPaths([__DIR__])", t)
            self.assertIn("->withSkip([__DIR__ . '/vendor'])", t)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_run(self):
        root = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        for f in ("a.php", "b.php"):
            with open(os.path.join(root, f), "w") as h:
                h.write("old")
        with open(os.path.join(root, "fake.py"), "w") as h:
            h.write(FAKE)

        def rd(f):
            with open(os.path.join(root, f), encoding="utf-8") as h:
                return h.read()
        R = rp.Rector(lambda s: None)

        def wait():
            for _ in range(200):
                v = R.view(root)
                if not v["running"]:
                    return v
                time.sleep(0.05)
            raise AssertionError
        with mock.patch.object(rp, "find", return_value=([sys.executable, os.path.join(root, "fake.py")], "fake")):
            with self.assertRaises(ValueError):
                R.start(root, [])                                  # rector.php 없음
            rp.make_conf(root)
            self.assertIn("withPaths([__DIR__])", rd("rector.php"))
            R.start(root, [])
            v = wait()
            self.assertEqual([(f["path"], f["rules"]) for f in v["files"]], [("a.php", ["FooRector"]), ("b.php", ["FooRector"])])
            self.assertEqual((rd("a.php"), v["errors"]), ("old", ["a.php:3 — m"]))
            with self.assertRaises(ValueError):
                R.start(root, [], True)
            with self.assertRaises(ValueError):
                R.start(root, ["../x.php"], True)
            R.start(root, ["a.php"], True)
            v = wait()
            self.assertEqual((rd("a.php"), rd("b.php"), [f["path"] for f in v["files"]], v["applied"]), ("new", "old", ["b.php"], 1))
        json.dumps(v)


if __name__ == "__main__":
    unittest.main()
