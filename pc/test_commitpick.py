"""골라 커밋 시험 — 임시 git 저장소에서 실제로 커밋해 본다."""
import os
import shutil
import subprocess
import tempfile
import unittest

import commitpick
import ide


@unittest.skipUnless(shutil.which("git"), "git 없음")
class CommitPick(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = os.path.join(self.tmp, "한글 repo")
        os.makedirs(self.root)
        self.g("init", "-q", "-b", "main")
        for k, v in (("user.name", "t"), ("user.email", "t@t"), ("core.autocrlf", "false")):
            self.g("config", k, v)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def g(self, *a):
        return subprocess.run(["git", "-C", self.root, *a], check=True, capture_output=True).stdout.decode("utf-8")

    def put(self, rel, s):
        p = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(s if isinstance(s, bytes) else s.encode("utf-8"))

    def seed(self):
        for n in ("a.py", "b.py", "sub/c.py"):
            self.put(n, "1\n2\n3\n")
        self.g("add", "-A")
        self.g("commit", "-q", "-m", "처음")

    def names(self):
        return sorted(x for x in self.g("-c", "core.quotepath=off", "show", "--name-only", "--format=", "HEAD").split("\n") if x)

    def st(self):
        return {p: "".join(v) for p, v in commitpick._status(self.root).items()}

    def test_only_picked_files(self):
        self.seed()
        self.put("a.py", "1\n2\n3\n4\n")
        self.put("b.py", "바뀜\n")
        self.put("새 [1].vue", "x\ny")
        self.put("새 1.vue", "무늬로 읽으면 걸리는 이름\n")
        v = {f["path"]: f for f in commitpick.listing(self.root)["files"]}
        self.assertEqual((v["a.py"]["n"], v["b.py"]["n"], v["새 [1].vue"]["n"]), ((1, 0), (1, 3), (2, 0)))
        r = commitpick.commit(self.root, "둘만\n\n본문", [{"path": "a.py"}, {"path": "새 [1].vue"}])
        self.assertEqual((r["n"], r["left"], r["warn"]), (2, 2, ""))
        self.assertEqual(self.names(), ["a.py", "새 [1].vue"])
        self.assertEqual(self.g("log", "-1", "--format=%B").strip(), "둘만\n\n본문")
        self.assertEqual(self.st(), {"b.py": " M", "새 1.vue": "??"})
        self.assertFalse([x for x in os.listdir(os.path.join(self.root, ".git")) if ".dnc-" in x])

    def test_received_hunk_only_and_others_keep_staged(self):
        self.seed()
        self.put("a.py", "하나\n2\n셋\n")
        self.put("b.py", "하나\n2\n셋\n")
        for p in ("a.py", "b.py"):
            ide.stage_text(self.root, p, "하나\n2\n3\n")
        f = commitpick.listing(self.root)["files"][0]
        self.assertEqual((f["staged"], f["both"], f["n"], f["part"]), (True, True, (2, 2), (1, 1)))
        commitpick.commit(self.root, "덩어리", [{"path": "a.py", "part": True}])
        self.assertEqual(self.g("show", "HEAD:a.py"), "하나\n2\n3\n")
        self.assertEqual(self.st(), {"a.py": " M", "b.py": "MM"})                  # a 는 남은 덩어리만, b 의 받은 것은 그대로
        commitpick.commit(self.root, "통째로", [{"path": "a.py"}])
        self.assertEqual(self.g("show", "HEAD:a.py"), "하나\n2\n셋\n")
        self.assertEqual(self.st(), {"b.py": "MM"})

    def test_delete_rename_and_rm_cached(self):
        self.seed()
        self.g("mv", "a.py", "z.py")
        os.remove(os.path.join(self.root, "b.py"))
        self.g("rm", "-q", "--cached", "sub/c.py")
        self.assertEqual(self.st(), {"a.py": "D ", "z.py": "A ", "b.py": " D", "sub/c.py": "DM"})
        commitpick.commit(self.root, "x", [{"path": "a.py"}, {"path": "z.py"}, {"path": "b.py"}, {"path": "sub/c.py", "part": True}])
        self.assertEqual(self.g("ls-tree", "-r", "--name-only", "HEAD").split(), ["z.py"])
        self.assertEqual(self.st(), {"sub/c.py": "??"})

    def test_subfolder_root(self):
        self.seed()
        self.put("a.py", "밖\n")
        self.put("sub/c.py", "안1\n2\n안3\n")
        sub = os.path.join(self.root, "sub")
        ide.stage_text(sub, "c.py", "안1\n2\n3\n")                                   # 저장소 안쪽 폴더를 열어도 받기가 맞는 자리에
        self.assertEqual(self.g("show", ":sub/c.py"), "안1\n2\n3\n")
        self.assertEqual([f["path"] for f in commitpick.listing(sub)["files"]], ["c.py"])
        commitpick.commit(sub, "안", [{"path": "c.py", "part": True}])
        self.assertEqual((self.names(), self.g("show", "HEAD:sub/c.py")), (["sub/c.py"], "안1\n2\n3\n"))
        commitpick.commit(sub, "안", [{"path": "c.py"}])
        self.assertEqual(self.st(), {"a.py": " M"})

    def test_first_commit(self):
        self.put("a.py", "1\n")
        self.put("b.py", "1\n")
        self.g("add", "b.py")
        self.assertEqual([f["n"] for f in commitpick.listing(self.root)["files"]], [(1, 0), (1, 0)])
        commitpick.commit(self.root, "처음", [{"path": "a.py"}])
        self.assertEqual((self.names(), self.st()), (["a.py"], {"b.py": "A "}))

    def test_refuses(self):
        self.seed()
        self.put("a.py", "x\n")
        for msg, fs in (("", [{"path": "a.py"}]), ("m", []), ("m", [{"path": "b.py"}]), ("m", [{"path": "../x"}]), ("m", [{"path": "a.py", "part": True}])):
            with self.assertRaises(ValueError):
                commitpick.commit(self.root, msg, fs)

    def test_hook_stops_commit_and_keeps_index(self):
        self.seed()
        self.put(".git/hooks/pre-commit", "#!/bin/sh\ngit diff --cached --name-only\nexit 1\n")
        os.chmod(os.path.join(self.root, ".git/hooks/pre-commit"), 0o755)
        self.put("a.py", "x\n")
        self.put("b.py", "x\n")
        self.g("add", "b.py")
        with self.assertRaises(ValueError) as e:
            commitpick.commit(self.root, "m", [{"path": "a.py"}])
        self.assertIn("a.py", str(e.exception))
        self.assertNotIn("b.py", str(e.exception))                                  # 훅도 고른 것만 본다
        self.assertEqual(self.st(), {"a.py": " M", "b.py": "M "})

    def test_merging_needs_all(self):
        self.seed()
        self.g("checkout", "-q", "-b", "x")
        self.put("a.py", "x\n")
        self.g("commit", "-qam", "x")
        self.g("checkout", "-q", "main")
        self.put("b.py", "m\n")
        self.g("commit", "-qam", "m")
        self.g("merge", "--no-commit", "--no-ff", "x")
        self.put("b.py", "m2\n")
        self.assertTrue(commitpick.listing(self.root)["busy"])
        with self.assertRaises(ValueError):
            commitpick.commit(self.root, "m", [{"path": "b.py"}])
        commitpick.commit(self.root, "합침", [{"path": "a.py"}, {"path": "b.py"}])
        self.assertEqual(len(self.g("log", "-1", "--format=%P").split()), 2)
        self.assertEqual(self.st(), {})

    def test_ai_prompt_sees_only_picked(self):
        self.seed()
        self.put("a.py", "골랐음\n")
        self.put("b.py", "안 골랐음\n")
        self.put("n.py", "새 파일 글\n")
        p = commitpick.ai_prompt(self.root, [{"path": "a.py"}, {"path": "n.py"}])
        self.assertIn("+골랐음", p)
        self.assertIn("새 파일 글", p)
        self.assertNotIn("안 골랐음", p)
        self.assertEqual(self.st(), {"a.py": " M", "b.py": " M", "n.py": "??"})      # 묻기만 — index 는 그대로

    def test_generated(self):
        for p, want in (("composer.lock", True), ("web/vendor/a.php", True), ("a.min.js", True), ("src/lock.py", False), ("rebuild/a.py", False)):
            self.assertEqual(bool(commitpick.GEN.search(p)), want, p)


if __name__ == "__main__":
    unittest.main()
