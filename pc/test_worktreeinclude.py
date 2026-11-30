# -*- coding: utf-8 -*-
""".worktreeinclude — 따로 해 보기 worktree 에 무시되는 파일 복사·폴더 연결, 지울 때 원본은 그대로.  python -m unittest test_worktreeinclude"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dnc_extra  # noqa: E402


def git(*a, cwd):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd, check=True, capture_output=True)


def put(p, s):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(s)


@unittest.skipUnless(shutil.which("git"), "git 없음")
class WorktreeInclude(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(self.repo)
        git("init", "-q", cwd=self.repo)
        put(os.path.join(self.repo, ".gitignore"), ".env\nnode_modules/\nconfig/*.local.json\nbig.bin\n")
        put(os.path.join(self.repo, ".worktreeinclude"), "# 복사할 것\n.env\nconfig/*.local.json\nnode_modules\nREADME.md\n../escape\n")
        put(os.path.join(self.repo, "README.md"), "추적 파일")
        git("add", "-A", cwd=self.repo)
        git("commit", "-q", "-m", "init", cwd=self.repo)
        put(os.path.join(self.repo, ".env"), "KEY=1")
        put(os.path.join(self.repo, "config", "db.local.json"), "{}")
        put(os.path.join(self.repo, "node_modules", "lib", "index.js"), "x")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_copy_link_and_drop_keeps_original(self):
        wt = dnc_extra.wt_add(self.repo, "job1")
        self.assertIsNotNone(wt)
        p = wt["path"]
        with open(os.path.join(p, ".env"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "KEY=1")
        self.assertTrue(os.path.isfile(os.path.join(p, "config", "db.local.json")))
        self.assertEqual(wt["links"], ["node_modules"])
        self.assertTrue(os.path.isfile(os.path.join(p, "node_modules", "lib", "index.js")))
        self.assertEqual(wt["copied"], 2)                                   # README(추적)·../escape 는 건너뜀
        self.assertEqual(dnc_extra.wt_state(wt)["dirty"], 0)               # 복사한 건 무시되는 파일이라 「안 커밋」으로 안 잡힌다
        dnc_extra.wt_drop(wt)
        self.assertFalse(os.path.isdir(p))
        self.assertTrue(os.path.isfile(os.path.join(self.repo, "node_modules", "lib", "index.js")))   # 원본 그대로
        self.assertTrue(os.path.isfile(os.path.join(self.repo, ".env")))

    def test_no_file_no_change(self):
        os.remove(os.path.join(self.repo, ".worktreeinclude"))
        wt = dnc_extra.wt_add(self.repo, "job2")
        self.assertEqual((wt["links"], wt["copied"]), ([], 0))
        self.assertFalse(os.path.exists(os.path.join(wt["path"], ".env")))
        dnc_extra.wt_drop(wt)


if __name__ == "__main__":
    unittest.main()
