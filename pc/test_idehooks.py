"""작업대 이벤트 훅(idehooks) 시험. python -m unittest test_idehooks"""
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import idehooks  # noqa: E402

PY = '"%s"' % sys.executable


class HookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="hk-")
        with open(os.path.join(self.tmp, "echo.py"), "w") as f:
            f.write("import sys,time\nopen('log.txt','a').write(repr(sys.argv[1:])+'\\n')\ntime.sleep(float(sys.argv[2]) if len(sys.argv)>2 else 0)\nprint('out', sys.argv[1])\nsys.exit(3 if 'bad' in sys.argv[1] else 0)\n")
        self.h = idehooks.Hooks(os.path.join(self.tmp, "hooks.json"), lambda c: "push" in c)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def done(self):
        for _ in range(200):
            v = self.h.view(self.tmp)["runs"]
            if v and not self.h.busy:
                return v
            time.sleep(0.05)
        raise AssertionError("안 끝남")

    def test_save_hook(self):
        self.h.save(self.tmp, [{"event": "save", "glob": "*.php, web/**/*.js", "cmd": PY + " echo.py {file}"}])
        self.assertEqual(self.h.fire(self.tmp, "save", "a.txt"), [])
        self.assertEqual(self.h.fire(self.tmp, "commit"), [])
        self.assertEqual(len(self.h.fire(self.tmp, "save", "src/my a.php")), 1)
        r = self.done()[0]
        self.assertEqual((r["state"], r["code"], r["out"].strip()), ("ok", 0, "out src/my a.php"))
        self.h.fire(self.tmp, "save", "src/bad.php")
        self.assertEqual(self.done()[0]["state"], "fail")
        self.h.fire(self.tmp, "save", "a&calc.php")
        r = self.done()[0]
        self.assertEqual(r["code"], -1)
        with open(os.path.join(self.tmp, "log.txt")) as f:
            self.assertNotIn("calc", f.read())                    # 돌지 않았다
        self.assertTrue(self.h.match("web/**/*.js", "web/a/b.js"))

    def test_check_and_coalesce(self):
        for bad in ({"event": "x", "cmd": "a"}, {"event": "commit", "cmd": ""}, {"event": "commit", "cmd": "git push"}, {"event": "commit", "cmd": "a {file}"}):
            with self.assertRaises(ValueError):
                self.h.save(self.tmp, [bad])
        self.h.save(self.tmp, [{"event": "commit", "cmd": PY + " echo.py x 0.6"}, {"event": "commit", "cmd": PY + " echo.py off", "on": False}])
        for _ in range(4):
            self.h.fire(self.tmp, "commit")
        self.assertEqual(len(self.done()), 2)                     # 도는 동안 세 번 더 → 끝난 뒤 한 번만


if __name__ == "__main__":
    unittest.main()
