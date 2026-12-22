"""작업대 파일 나무(filetree) 시험. python -m unittest test_filetree"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import filetree as ft  # noqa: E402


class FileTree(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.r, self.bin = os.path.join(self.tmp, "p"), os.path.join(self.tmp, "bin")
        os.makedirs(os.path.join(self.r, "src", "in"))
        os.makedirs(os.path.join(self.r, ".git"))
        for p, b in (("a.txt", b"a"), ("src/b.bin", bytes(range(256))), ("src/in/c.txt", b"c"), (".git/config", b"x")):
            with open(os.path.join(self.r, p), "wb") as f:
                f.write(b)

    def has(self, p):
        return os.path.lexists(os.path.join(self.r, p))

    def test_move(self):
        self.assertEqual(ft.move(self.r, "src", "lib/src2"), {"path": "lib/src2", "from": "src", "dir": True})
        self.assertTrue(self.has("lib/src2/in/c.txt"))
        for a, b in (("a.txt", "lib/src2/b.bin"), ("lib", "lib/x"), ("없음", "y"), ("a.txt", "a.txt"), ("a.txt", "../out"), ("a.txt", "CON"), ("a.txt", "x?"), ("a.txt", "x ."), ("", "q")):
            with self.assertRaises(ValueError, msg=(a, b)):
                ft.move(self.r, a, b)
        ft.move(self.r, "a.txt", "A.txt")                      # 대소문자만
        self.assertIn("A.txt", os.listdir(self.r))

    def test_guard(self):
        """작업 폴더 자체 · 밖 · .git — 어떤 말로 적어도 안 지운다."""
        for p in ("", "/", ".", "./", "..", "src/../..", ".git", ".GIT", ".git/config", "src/../.git", ".git.", "C:/Windows", None):
            with self.assertRaises(ValueError, msg=p):
                ft.trash(self.r, [p], self.bin)
        self.assertTrue(self.has(".git/config") and self.has("a.txt"))
        if os.name == "nt":                                    # 폴더 연결(정션) — 밖을 가리키면 거절, 속은 그대로
            out = os.path.join(self.tmp, "out"); os.makedirs(out)
            open(os.path.join(out, "keep"), "w").close()
            subprocess.run(["cmd", "/c", "mklink", "/J", os.path.join(self.r, "j"), out], check=True, capture_output=True)
            with self.assertRaises(ValueError):
                ft.trash(self.r, ["j"], self.bin)
            self.assertTrue(os.path.exists(os.path.join(out, "keep")))

    def test_trash_restore(self):
        r = ft.trash(self.r, ["src", "src/b.bin", "a.txt"], self.bin)
        self.assertEqual([x["path"] for x in r["items"]], ["a.txt", "src"])     # 폴더 안의 것은 폴더와 한 번에
        self.assertFalse(self.has("src") or self.has("a.txt"))
        self.assertEqual(len(ft.listing(self.r, self.bin)["list"]), 2)
        self.assertEqual(ft.listing(self.tmp, self.bin)["list"], [])
        src = next(x["id"] for x in r["items"] if x["path"] == "src")
        with self.assertRaises(ValueError):
            ft.restore(self.tmp, src, self.bin)
        ft.mkdir(self.r, "src")
        with self.assertRaises(ValueError):                    # 같은 이름이 생겼으면 덮지 않고 휴지통에 둔다
            ft.restore(self.r, src, self.bin)
        os.rmdir(os.path.join(self.r, "src"))
        ft.restore(self.r, src, self.bin)
        with open(os.path.join(self.r, "src", "b.bin"), "rb") as f:
            self.assertEqual(f.read(), bytes(range(256)))
        self.assertTrue(self.has("src/in/c.txt"))
        for bad in ("../x", "", src):
            with self.assertRaises(ValueError):
                ft.restore(self.r, bad, self.bin)
        r = ft.trash(self.r, ["src/in/c.txt", "없음"], self.bin)              # 하나가 안 돼도 나머지는
        self.assertEqual((len(r["items"]), len(r["errors"])), (1, 1))

    @unittest.skipUnless(os.name == "nt", "윈도우 — 열린 파일은 못 옮긴다")
    def test_busy(self):
        with open(os.path.join(self.r, "src", "b.bin"), "rb"):
            with self.assertRaises(ValueError):
                ft.trash(self.r, ["src"], self.bin)
        self.assertTrue(self.has("src/b.bin") and self.has("src/in/c.txt"))
        self.assertEqual(ft.listing(self.r, self.bin)["list"], [])

    def test_other_drive(self):
        real = os.rename

        def cross(a, b):
            raise OSError(18, "다른 드라이브")
        with mock.patch.object(ft.os, "rename", cross):
            i = ft.trash(self.r, ["src"], self.bin)["items"][0]["id"]
            self.assertFalse(self.has("src"))
            with mock.patch.object(ft.shutil, "copytree", side_effect=OSError("꽉 참")), self.assertRaises(ValueError):
                ft.restore(self.r, i, self.bin)
            ft.restore(self.r, i, self.bin)
        self.assertIs(os.rename, real)
        self.assertTrue(self.has("src/in/c.txt"))

    def test_prune_and_copy(self):
        ft.trash(self.r, ["a.txt"], self.bin)
        ft.prune(self.bin, time.time() + 29 * 86400)
        self.assertEqual(len(os.listdir(self.bin)), 1)
        ft.prune(self.bin, time.time() + 31 * 86400)
        self.assertEqual(os.listdir(self.bin), [])
        self.assertEqual([ft.copy(self.r, "src/b.bin")["path"] for _ in "ab"], ["src/b - 복사본.bin", "src/b - 복사본 2.bin"])


if __name__ == "__main__":
    unittest.main()
