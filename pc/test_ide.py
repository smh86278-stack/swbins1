# -*- coding: utf-8 -*-
"""작업대 1단계(ide.py) — 작업 폴더 밖 막기 · 트리 · git 상태 · 읽기(CP949·이진·크기).  python -m unittest test_ide"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ide  # noqa: E402


def put(p, data):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode("utf-8"))


class Ide(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = os.path.join(self.tmp, "proj")
        put(os.path.join(self.root, "a.py"), "print('안녕')\n")
        put(os.path.join(self.root, "src", "b.php"), "<?php echo '한글'; ?>".encode("cp949"))
        put(os.path.join(self.root, "img.png"), b"\x89PNG\0\0\0")
        put(os.path.join(self.root, ".git", "config"), "x")
        put(os.path.join(self.tmp, "secret.txt"), "밖")
        ide._GIT.clear()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_outside_blocked(self):
        for bad in ("../secret.txt", "src/../../secret.txt", ".git/config", "C:/Windows/win.ini", "/etc/passwd"):
            with self.assertRaises(ValueError, msg=bad):
                ide.read_file(self.root, bad)

    @unittest.skipUnless(os.name == "nt", "정션은 윈도")
    def test_junction_out_blocked(self):
        import _winapi
        _winapi.CreateJunction(self.tmp, os.path.join(self.root, "out"))
        try:
            with self.assertRaises(ValueError):
                ide.read_file(self.root, "out/secret.txt")
            with self.assertRaises(ValueError):
                ide.list_dir(self.root, "out")
        finally:
            os.rmdir(os.path.join(self.root, "out"))

    def test_list_hides_git_dirs_first(self):
        names = [(x["name"], x["dir"]) for x in ide.list_dir(self.root, "")["items"]]
        self.assertEqual(names, [("src", True), ("a.py", False), ("img.png", False)])

    def test_read_encodings_and_binary(self):
        self.assertEqual(ide.read_file(self.root, "a.py")["text"], "print('안녕')\n")
        r = ide.read_file(self.root, "src/b.php")
        self.assertEqual((r["encoding"], "한글" in r["text"]), ("cp949", True))
        self.assertTrue(ide.read_file(self.root, "img.png")["binary"])
        self.assertEqual(ide.lang_of("b.php"), "php")

    def test_too_big(self):
        put(os.path.join(self.root, "big.txt"), b"a" * (ide.READ_MAX + 1))
        with self.assertRaises(ValueError):
            ide.read_file(self.root, "big.txt")

    def test_roots_dedupe_and_missing(self):
        r = ide.roots([("기본", self.root, "folder"), ("@같은", self.root + os.sep, "folder"), ("없음", os.path.join(self.tmp, "nope"), "folder")])
        self.assertEqual([(x["key"], x["name"]) for x in r], [("r0", "기본")])

    @unittest.skipUnless(shutil.which("git"), "git 없음")
    def test_git_status(self):
        shutil.rmtree(os.path.join(self.root, ".git"))
        g = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=self.root, check=True, capture_output=True)  # noqa: E731
        g("init", "-q")
        g("add", "a.py")
        g("commit", "-q", "-m", "x")
        put(os.path.join(self.root, "a.py"), "print(2)\n")
        ide._GIT.clear()
        items = {x["name"]: x["git"] for x in ide.list_dir(self.root, "")["items"]}
        self.assertEqual((items["a.py"], items["img.png"], items["src"]), ("M", "?", "•"))


if __name__ == "__main__":
    unittest.main()
