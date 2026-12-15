"""따로 돌리기 준비·실행 스크립트·포트 묶음(wtscript) 시험 — python -m unittest test_wtscript"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dnc_extra  # noqa: E402
import wtscript  # noqa: E402

PY = sys.executable.replace("\\", "/")


def git(cwd, *a):
    subprocess.run(["git", "-C", cwd] + list(a), check=True, capture_output=True)


class WtScriptTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wts-")
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(self.repo)
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.email", "t@t")
        git(self.repo, "config", "user.name", "t")
        with open(os.path.join(self.repo, "a.txt"), "w") as f:
            f.write("a\n")
        git(self.repo, "add", "a.txt")
        git(self.repo, "commit", "-qm", "init")
        self.data = os.path.join(self.tmp, "data")
        self.old = wtscript.DATA
        wtscript.DATA = self.data
        self.wts = []

    def tearDown(self):
        for w in self.wts:
            try:
                dnc_extra.wt_drop(w)
            except Exception:
                pass
        wtscript.DATA = self.old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def conf(self, **d):
        with open(os.path.join(self.repo, wtscript.CONF), "w", encoding="utf-8") as f:
            json.dump(d, f)

    def add(self, jid):
        w = dnc_extra.wt_add(self.repo, jid)
        self.assertTrue(w)
        self.wts.append(w)
        return w

    def test_no_conf(self):
        w = self.add("j1")
        self.assertEqual(wtscript.status(w), {"conf": False})
        self.assertEqual(wtscript.setup(w), "")

    def test_setup_needs_approval_and_gets_env(self):
        self.conf(setup='"%s" -c "import os;open(\'ready.txt\',\'w\').write(os.environ[\'DNC_PORT\']+\'|\'+os.environ[\'DNC_ROOT_PATH\'])"' % PY)
        w = self.add("j2")
        note = wtscript.setup(w)
        self.assertIn("허락 전", note)
        self.assertFalse(os.path.exists(os.path.join(w["path"], "ready.txt")))
        wtscript.approve(self.repo)
        note = wtscript.setup(w)
        self.assertIn("성공", note)
        port, root = open(os.path.join(w["path"], "ready.txt")).read().split("|")
        self.assertEqual(int(port), wtscript.status(w)["ports"][0])
        self.assertEqual(os.path.normcase(root), os.path.normcase(w["repo"]))
        self.assertTrue(wtscript.status(w)["setup"]["ok"])

    def test_changed_conf_needs_new_approval(self):
        self.conf(setup="echo 1")
        wtscript.approve(self.repo)
        self.assertTrue(wtscript.approved(self.repo))
        self.conf(setup="echo 2")
        self.assertFalse(wtscript.approved(self.repo))

    def test_blocked(self):
        self.conf(setup="git push origin main")
        wtscript.approve(self.repo)
        w = self.add("j3")
        self.assertIn("막음", wtscript.setup(w, lambda c: "push" in c))

    def test_ports_distinct_and_released(self):
        a, b = self.add("j4"), self.add("j5")
        pa, pb = wtscript.ports(a["path"]), wtscript.ports(b["path"])
        self.assertNotEqual(pa[0], pb[0])
        self.assertEqual(pa, wtscript.ports(a["path"]))        # 같은 작업 공간은 같은 묶음
        e = wtscript.env(a)
        self.assertEqual(e["DNC_PORT"], str(pa[0]))
        self.assertEqual(e["DNC_PORTS"], "%d-%d" % tuple(pa))
        dnc_extra.wt_drop(a)
        with open(os.path.join(self.data, "wt-ports.json"), encoding="utf-8") as f:
            st = json.load(f)
        self.assertNotIn(wtscript._key(a["path"]), st)

    def test_run_stop(self):
        self.conf(run='"%s" -m http.server %%DNC_PORT%% --bind 127.0.0.1' % PY if os.name == "nt" else
                  '"%s" -m http.server $DNC_PORT --bind 127.0.0.1' % PY)
        w = self.add("j6")
        with self.assertRaises(ValueError):
            wtscript.run(w)                                    # 허락 전
        wtscript.approve(self.repo)
        s = wtscript.run(w)
        self.assertTrue(s["running"])
        ok = False
        for _ in range(40):
            try:
                urllib.request.urlopen(s["url"], timeout=1).read()
                ok = True
                break
            except OSError:
                time.sleep(0.25)
        self.assertTrue(ok, wtscript.tail(w))
        self.assertFalse(wtscript.stop(w)["running"])
        time.sleep(0.5)
        with self.assertRaises(OSError):
            urllib.request.urlopen(s["url"], timeout=1).read()


if __name__ == "__main__":
    unittest.main()
