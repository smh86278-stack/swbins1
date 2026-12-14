"""checkpoint.py — 임시 git 저장소로 before/after/되돌리기·건너뛰기·작업 트리 그대로인지."""
import os
import shutil
import subprocess
import tempfile
import unittest

import checkpoint as cp


def git(d, *a):
    return subprocess.run(["git", "-C", d] + list(a), capture_output=True, text=True, check=True).stdout.strip()


def write(d, name, s):
    p = os.path.join(d, name)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(s)


def read(d, name):
    with open(os.path.join(d, name), encoding="utf-8") as f:
        return f.read()


@unittest.skipUnless(shutil.which("git"), "git 없음")
class CheckpointTest(unittest.TestCase):
    def setUp(self):
        self.shadow = tempfile.mkdtemp()                   # 숨김 저장소는 시험 폴더에(진짜 %LOCALAPPDATA% 를 안 건드리게)
        self._old = (cp.SHADOW_DIR, cp.SHADOW_MAX_FILES)
        cp.SHADOW_DIR = self.shadow
        cp._GITDIR.clear()
        self.d = tempfile.mkdtemp()
        git(self.d, "init", "-q")
        git(self.d, "config", "user.email", "t@t")
        git(self.d, "config", "user.name", "t")
        git(self.d, "config", "core.autocrlf", "false")
        write(self.d, "a.txt", "A1\n")
        write(self.d, "gone.txt", "G\n")
        write(self.d, ".gitignore", "secret.txt\n")
        git(self.d, "add", "-A")
        git(self.d, "commit", "-q", "-m", "init")
        write(self.d, "dirty.txt", "아직 안 담은 파일\n")       # 작업 전부터 있던 untracked
        write(self.d, "a.txt", "A2 (작업 전 고친 것)\n")       # 작업 전부터 있던 수정

    def tearDown(self):
        cp.SHADOW_DIR, cp.SHADOW_MAX_FILES = self._old
        cp._GITDIR.clear()
        shutil.rmtree(self.d, ignore_errors=True)
        shutil.rmtree(self.shadow, ignore_errors=True)

    def test_not_repo_no_checkpoint_yet(self):
        d = tempfile.mkdtemp()
        try:
            self.assertFalse(cp.info(d, "j1")["repo"])                  # 남긴 적 없으면 숨김 저장소도 안 만든다
            with self.assertRaises(ValueError):
                cp.restore(d, "j1")
            self.assertEqual(os.listdir(self.shadow), [])
        finally:
            shutil.rmtree(d)

    def test_shadow_snap_restore_redo(self):
        """git 아닌 폴더 — 숨김 저장소에 남기고, 작업 폴더엔 아무것도 안 생긴다."""
        d = tempfile.mkdtemp()
        try:
            write(d, "a.txt", "A1\n"); write(d, "gone.txt", "G\n"); write(d, "node_modules/x.js", "big\n")
            self.assertTrue(cp.snap(d, "s-1", "before"))
            self.assertEqual(sorted(os.listdir(d)), ["a.txt", "gone.txt", "node_modules"])
            gd = cp.shadow_path(d)
            self.assertTrue(os.path.isfile(os.path.join(gd, "HEAD")))
            write(d, "a.txt", "A2 작업\n"); write(d, "new.txt", "N\n"); os.remove(os.path.join(d, "gone.txt")); write(d, "node_modules/x.js", "changed\n")
            self.assertTrue(cp.snap(d, "s-1", "after"))
            cp._GITDIR.clear()                                          # 메신저를 다시 켠 것처럼 — 경로로 다시 찾는다
            inf = cp.info(d, "s-1")
            self.assertTrue(inf["repo"] and inf["shadow"] and inf["before"] and inf["after"])
            self.assertEqual(inf["n"], 3)                               # node_modules 는 안 셈
            r = cp.restore(d, "s-1")
            self.assertEqual(sorted(r["reverted"]), ["a.txt", "gone.txt"]); self.assertEqual(r["removed"], ["new.txt"])
            self.assertEqual(read(d, "a.txt"), "A1\n"); self.assertEqual(read(d, "gone.txt"), "G\n")
            self.assertEqual(read(d, "node_modules/x.js"), "changed\n")
            r = cp.redo(d, "s-1")
            self.assertEqual(read(d, "a.txt"), "A2 작업\n"); self.assertTrue(os.path.exists(os.path.join(d, "new.txt")))
            self.assertFalse(os.path.exists(os.path.join(d, "gone.txt")))
            import dnc_extra
            df = dnc_extra.diff_file(d, "s-1", "a.txt")
            self.assertIn("+A2 작업", df["diff"])
        finally:
            shutil.rmtree(d)

    def test_shadow_too_big_or_wide(self):
        d = tempfile.mkdtemp()
        try:
            for i in range(5):
                write(d, "f%d.txt" % i, "x")
            cp.SHADOW_MAX_FILES = 3
            self.assertIsNone(cp.snap(d, "s-2", "before"))
            self.assertEqual(os.listdir(self.shadow), [])
            self.assertFalse(cp._shadow_ok(os.path.expanduser("~")))      # 사용자 폴더 자체
            self.assertFalse(cp._shadow_ok(os.path.abspath(os.sep)))       # 드라이브 맨 위
            self.assertFalse(cp._shadow_ok(os.path.dirname(self.shadow)))  # 숨김 저장소를 품은 폴더
        finally:
            shutil.rmtree(d)

    def test_bad_id(self):
        self.assertIsNone(cp.snap(self.d, "../x", "before"))
        self.assertFalse(cp.info(self.d, "a b")["before"])

    def test_snap_restore(self):
        status0, head0 = git(self.d, "status", "--porcelain"), git(self.d, "rev-parse", "HEAD")
        self.assertTrue(cp.snap(self.d, "job-1", "before"))
        self.assertEqual(git(self.d, "status", "--porcelain"), status0)   # 인덱스·작업 트리 그대로
        # 작업: a 고침, b 새로, gone 지움, sub/c 새로, secret(무시 파일)
        write(self.d, "a.txt", "A3 작업\n")
        write(self.d, "b.txt", "B\n")
        write(self.d, "sub/c.txt", "C\n")
        write(self.d, "secret.txt", "S\n")
        os.remove(os.path.join(self.d, "gone.txt"))
        self.assertTrue(cp.snap(self.d, "job-1", "after"))
        self.assertEqual(git(self.d, "rev-parse", "HEAD"), head0)           # 브랜치 그대로
        inf = cp.info(self.d, "job-1")
        self.assertEqual((inf["repo"], inf["before"], inf["after"], inf["n"]), (True, True, True, 4))
        status1 = git(self.d, "status", "--porcelain")
        r = cp.restore(self.d, "job-1")
        self.assertEqual(sorted(r["reverted"]), ["a.txt", "gone.txt"])
        self.assertEqual(sorted(r["removed"]), ["b.txt", "sub/c.txt"])
        self.assertEqual(r["skipped"], [])
        self.assertEqual(read(self.d, "a.txt"), "A2 (작업 전 고친 것)\n")    # 작업 전 상태(커밋 전 수정까지)
        self.assertEqual(read(self.d, "gone.txt"), "G\n")
        self.assertFalse(os.path.exists(os.path.join(self.d, "b.txt")))
        self.assertEqual(read(self.d, "dirty.txt"), "아직 안 담은 파일\n")
        self.assertEqual(read(self.d, "secret.txt"), "S\n")                 # 무시 파일은 안 건드림
        self.assertEqual(git(self.d, "status", "--porcelain"), status0)
        self.assertNotEqual(status1, status0)

    def test_skip_changed_after(self):
        cp.snap(self.d, "j2", "before")
        write(self.d, "a.txt", "작업\n")
        write(self.d, "b.txt", "B\n")
        cp.snap(self.d, "j2", "after")
        write(self.d, "a.txt", "사람이 또 고침\n")                         # 작업 뒤 사람이 고친 파일
        r = cp.restore(self.d, "j2")
        self.assertEqual(r["removed"], ["b.txt"])
        self.assertEqual([x["path"] for x in r["skipped"]], ["a.txt"])
        self.assertEqual(read(self.d, "a.txt"), "사람이 또 고침\n")

    def test_redo(self):
        cp.snap(self.d, "r1", "before")
        write(self.d, "a.txt", "작업\n")
        write(self.d, "b.txt", "B\n")
        os.remove(os.path.join(self.d, "gone.txt"))
        cp.snap(self.d, "r1", "after")
        cp.restore(self.d, "r1")
        self.assertTrue(cp.info(self.d, "r1")["undo"])
        with self.assertRaises(ValueError):                                 # 두 번 되돌리기 막음
            cp.restore(self.d, "r1")
        r = cp.redo(self.d, "r1")
        self.assertEqual(sorted(r["reapplied"]), ["a.txt", "b.txt"])
        self.assertEqual(r["removed"], ["gone.txt"])
        self.assertEqual(read(self.d, "a.txt"), "작업\n")
        self.assertFalse(os.path.exists(os.path.join(self.d, "gone.txt")))
        self.assertFalse(cp.info(self.d, "r1")["undo"])
        with self.assertRaises(ValueError):
            cp.redo(self.d, "r1")
        cp.restore(self.d, "r1")                                            # 다시 적용한 뒤엔 또 되돌릴 수 있음
        self.assertEqual(read(self.d, "a.txt"), "A2 (작업 전 고친 것)\n")

    def test_redo_skip_changed(self):
        cp.snap(self.d, "r2", "before")
        write(self.d, "a.txt", "작업\n")
        write(self.d, "b.txt", "B\n")
        cp.snap(self.d, "r2", "after")
        cp.restore(self.d, "r2")
        write(self.d, "a.txt", "되돌린 뒤 사람이 고침\n")
        r = cp.redo(self.d, "r2")
        self.assertEqual(r["reapplied"], ["b.txt"])
        self.assertEqual([x["path"] for x in r["skipped"]], ["a.txt"])
        self.assertEqual(read(self.d, "a.txt"), "되돌린 뒤 사람이 고침\n")

    def test_chain(self):
        cp.snap(self.d, "c1", "before")
        write(self.d, "a.txt", "1번 작업\n")
        cp.snap(self.d, "c1", "after")
        cp.snap(self.d, "c2", "before")
        write(self.d, "a.txt", "2번 작업\n")                               # 뒤 작업이 같은 파일을 또 고침
        write(self.d, "n.txt", "N\n")
        cp.snap(self.d, "c2", "after")
        pairs = [(self.d, "c0-none"), (self.d, "c1"), (self.d, "c2")]
        r = cp.chain(pairs)
        self.assertEqual([j["id"] for j in r["jobs"]], ["c2", "c1"])        # 최신부터
        self.assertEqual(read(self.d, "a.txt"), "A2 (작업 전 고친 것)\n")
        self.assertFalse(os.path.exists(os.path.join(self.d, "n.txt")))
        r = cp.chain(pairs, undo=True)
        self.assertEqual([j["id"] for j in r["jobs"]], ["c1", "c2"])        # 오래된 것부터
        self.assertEqual(read(self.d, "a.txt"), "2번 작업\n")
        self.assertEqual(read(self.d, "n.txt"), "N\n")
        r = cp.chain(pairs[2:])                                             # 마지막 하나만(그 시점으로)
        self.assertEqual(read(self.d, "a.txt"), "1번 작업\n")

    def test_no_checkpoint(self):
        with self.assertRaises(ValueError):
            cp.restore(self.d, "nothing")

    def test_prune(self):
        for i in range(5):
            cp.snap(self.d, "p%d" % i, "before")
            cp.snap(self.d, "p%d" % i, "after")
        cp.prune(self.d, keep=2)
        refs = git(self.d, "for-each-ref", "--format=%(refname)", "refs/dnc/").splitlines()
        self.assertEqual(len(refs), 4)

    def test_writes(self):
        self.assertTrue(cp.writes(["Read", "Edit"]))
        self.assertTrue(cp.writes(["Bash(git log:*)"]))
        self.assertFalse(cp.writes(["Read", "Grep", "Glob"]))


if __name__ == "__main__":
    unittest.main()
