# -*- coding: utf-8 -*-
"""작업대 — 합치기·리베이스·한쪽이 지운 파일, unittest 돌리개, 로그 중단점 (12-23)"""
import os, shutil, stat, subprocess, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import commitpick, dap, ide, ideplus, term  # noqa: E401,E402


class Tmp(unittest.TestCase):
    def setUp(self):
        self.d = os.path.realpath(tempfile.mkdtemp(prefix="dnc-ideflow-"))

        def ro(f, x, e):
            os.chmod(x, stat.S_IRWXU)
            f(x)
        self.addCleanup(lambda: shutil.rmtree(self.d, onerror=ro))

    def w(self, rel, txt):
        p = os.path.join(self.d, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(txt.encode("utf-8") if isinstance(txt, str) else txt)

    def rd(self, rel):
        with open(os.path.join(self.d, rel), "rb") as f:
            return f.read().decode("utf-8")


class GitFlow(Tmp):
    def git(self, *a):
        r = subprocess.run(["git"] + list(a), cwd=self.d, capture_output=True, text=True, encoding="utf-8", errors="replace")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout.strip()

    def two(self, base, ours, theirs, name="a.txt"):
        """main(내 것) · feat(들어온 것) — None 이면 그쪽에서 지움"""
        self.git("init", "-q", "-b", "main")
        for k, v in (("user.name", "t"), ("user.email", "t@t"), ("core.autocrlf", "false"), ("commit.gpgsign", "false")):
            self.git("config", k, v)
        self.w(name, base); self.git("add", "."); self.git("commit", "-qm", "base"); self.git("checkout", "-qb", "feat")
        for br, v, msg in (("feat", theirs, "들어온 것"), ("main", ours, "내 것")):
            self.git("checkout", "-q", br)
            if v is None:
                os.remove(os.path.join(self.d, name))
            else:
                self.w(name, v)
            self.git("add", "-A"); self.git("commit", "-qm", msg)

    def test_merge_conflict_then_commit_message(self):
        self.two("1\n2\n3\n", "1\n내\n3\n", "1\n네\n3\n")
        r = ide.git_act(self.d, "merge", {"name": "feat"})
        self.assertEqual(r["conflict"], ["a.txt"])
        i = ide.git_info(self.d)
        self.assertEqual((i["busy"]["kind"], i["conflicts"]), ("merge", 1))
        with self.assertRaises(ValueError):                          # 도중에 또 합치기
            ide.git_act(self.d, "merge", {"name": "feat"})
        with self.assertRaises(ValueError):                          # 합치기는 커밋으로 끝낸다
            ide.git_act(self.d, "continue", {})
        self.assertIn("feat", commitpick.listing(self.d)["msg"])
        ide.git_act(self.d, "abort", {})
        self.assertIsNone(ide.git_busy(self.d))
        self.assertEqual(self.rd("a.txt"), "1\n내\n3\n")

    def test_merge_clean(self):
        self.two("1\n2\n3\n4\n5\n", "내\n2\n3\n4\n5\n", "1\n2\n3\n4\n네\n")
        self.assertNotIn("conflict", ide.git_act(self.d, "merge", {"name": "feat"}))
        self.assertEqual(self.rd("a.txt"), "내\n2\n3\n4\n네\n")

    def test_rebase_continue(self):
        self.two("1\n", "내\n", "네\n")
        self.assertEqual(ide.git_act(self.d, "rebase", {"name": "feat"})["conflict"], ["a.txt"])
        self.w("a.txt", "둘\n")
        ide.git_act(self.d, "resolve", {"path": "a.txt"})
        ide.git_act(self.d, "continue", {})
        self.assertIsNone(ide.git_busy(self.d))
        self.assertEqual(self.git("log", "--format=%s").split("\n"), ["내 것", "들어온 것", "base"])

    def test_rebase_nothing_left_is_skipped(self):
        self.two("1\n", "내\n", "네\n")
        ide.git_act(self.d, "rebase", {"name": "feat"})
        self.w("a.txt", "네\n")
        ide.git_act(self.d, "resolve", {"path": "a.txt"})
        ide.git_act(self.d, "continue", {})
        self.assertIsNone(ide.git_busy(self.d))
        self.assertEqual(self.rd("a.txt"), "네\n")

    def test_deleted_on_one_side(self):
        for side, left in (("theirs", False), ("ours", True)):
            with self.subTest(side=side):
                self.tearDown_dir()
                self.two("1\n", "내\n", None)
                self.assertEqual(ide.git_act(self.d, "merge", {"name": "feat"})["conflict"], ["a.txt"])
                v = ideplus.merge_load(self.d, "a.txt")
                self.assertEqual((v["pick"], v["gone"]), (True, "theirs"))
                ide.git_act(self.d, "take", {"path": "a.txt", "side": side})
                self.assertEqual(os.path.exists(os.path.join(self.d, "a.txt")), left)
                self.assertEqual(ide.git_info(self.d)["conflicts"], 0)

    def tearDown_dir(self):
        for x in os.listdir(self.d):
            p = os.path.join(self.d, x)
            shutil.rmtree(p, onerror=lambda f, y, e: (os.chmod(y, stat.S_IRWXU), f(y))) if os.path.isdir(p) else os.remove(p)

    def test_binary_pick(self):
        self.two(b"\0a", b"\0mine", b"\0yours", "b.bin")
        ide.git_act(self.d, "merge", {"name": "feat"})
        self.assertTrue(ideplus.merge_load(self.d, "b.bin")["binary"])
        ide.git_act(self.d, "take", {"path": "b.bin", "side": "theirs"})
        self.assertEqual(self.rd("b.bin"), "\0yours")
        with self.assertRaises(ValueError):
            ide.git_act(self.d, "take", {"path": "b.bin", "side": "theirs"})

    def test_bad_names(self):
        self.two("1\n", "내\n", "네\n")
        for act in ("merge", "rebase"):
            for n in ("--abort", "", "-X"):
                with self.assertRaises(ValueError):
                    ide.git_act(self.d, act, {"name": n})
        self.assertIsNone(ide.git_busy(self.d))


class UtRun(Tmp):
    SRC = ("import unittest\nclass A(unittest.TestCase):\n    def test_ok(self):\n        '''설명'''\n        print('ok ... FAIL')\n"
           "    def test_bad(self):\n        x = 1\n        self.assertEqual(x, 2)\n"
           "    def test_sub(self):\n        for n in (1, 2):\n            with self.subTest(n=n):\n                self.assertNotEqual(n, 2)\n"
           "    @unittest.skip('나중')\n    def test_skip(self): pass\n    @unittest.expectedFailure\n    def test_xok(self): pass\n")

    def run_ut(self, *targets):
        dirs, names = ide.ut_targets(self.d, list(targets))
        out = os.path.join(self.d, "out.json")
        if os.path.exists(out):
            os.remove(out)
        subprocess.run([sys.executable, ide.utrun_path(), out] + ["--path=" + x for x in dirs] + names, cwd=self.d, capture_output=True, timeout=60)
        r = ide._ut_result(self.d, out)
        self.assertIsNotNone(r, "돌리개가 결과를 안 남김")
        return {c["name"]: c for c in r["cases"]}

    def test_all_and_one(self):
        self.w("tests/test_a.py", self.SRC)
        c = self.run_ut()
        self.assertEqual({k: v["status"] for k, v in c.items()}, {"test_ok": "pass", "test_bad": "fail", "test_sub": "fail", "test_skip": "skip", "test_xok": "fail"})
        self.assertEqual((c["test_bad"]["at"], c["test_bad"]["file"], c["test_bad"]["node"]), (8, "tests/test_a.py", "tests/test_a.py::A::test_bad"))
        self.assertIn("n=2", c["test_sub"]["msg"])
        self.assertEqual(list(self.run_ut("tests/test_a.py::A::test_ok")), ["test_ok"])

    def test_same_name_and_broken_module(self):
        self.w("tests/test_a.py", self.SRC); self.w("test_a.py", "import unittest\nclass B(unittest.TestCase):\n    def test_top(self): pass\n"); self.w("tests/test_x.py", "import nope_zz\n")
        c = self.run_ut()
        self.assertTrue({"test_top", "test_ok"} <= set(c), list(c))
        self.assertTrue(any(v["status"] == "error" and "nope_zz" in v["msg"] for v in c.values()))

    def test_outside_is_refused(self):
        with self.assertRaises(ValueError):
            ide.ut_targets(self.d, ["../x/test_a.py"])


class Small(unittest.TestCase):
    def test_fail_line(self):
        m = 'File "C:\\p\\tests\\test_a.py", line 3\ntests/test_a.py:11: AssertionError\n/x/test_a.php:7'
        self.assertEqual(ide.fail_line("tests/test_a.py", m, True), 11)
        self.assertEqual(ide.fail_line("x/test_a.php", m), 7)
        self.assertEqual(ide.fail_line("", m), 0)

    def test_launch_mod(self):
        self.assertTrue(dap.launch_cmd(5, "", '-q "a.py::t"', "pytest").endswith('--wait-for-client -m pytest -q "a.py::t"'))
        self.assertTrue(dap.launch_cmd(5, "C:/a b.py").endswith('--wait-for-client "C:/a b.py"'))


CTRLC = r"""
import sys, time
sys.path.insert(0, sys.argv[1])
import term
t = term.Term(sys.argv[2], ["powershell.exe", "-NoLogo", "-NoProfile"], "x")
def wait(w, sec):
    end = time.time() + sec
    while time.time() < end and w not in t._tail(): time.sleep(.1)
    return w in t._tail()
wait("> ", 15)
t.write("%s -c \"import time; print('GO'+'1',flush=True); time.sleep(12)\"\r" % ("& '" + sys.executable + "'"))
wait("GO1", 15); t.write("\x03"); ok = wait("KeyboardInterrupt", 6); t.kill(); print("STOP" if ok else "IGNORED " + t._tail()[-300:])
"""


@unittest.skipUnless(os.name == "nt" and term.HAVE, "윈도 · pywinpty 에서만")
class CtrlC(Tmp):
    def test_ctrl_c_when_started_by_hub(self):
        """허브처럼 새 프로세스 그룹으로 띄워도 터미널의 Ctrl+C 가 프로그램을 멈춘다"""
        r = subprocess.run([sys.executable, "-X", "utf8", "-c", CTRLC, os.path.dirname(os.path.abspath(__file__)), self.d], capture_output=True, timeout=60, creationflags=0x08000200)
        self.assertIn("STOP", r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")[-500:])


if __name__ == "__main__":
    unittest.main()
