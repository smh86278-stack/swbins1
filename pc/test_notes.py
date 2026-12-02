"""📝 노트(notes.py) — 이름 막기 · 저장·읽기 · 백링크 · 이름 바꾸면 링크도 · 지우면 .trash · 밖에서 고친 것 덮어쓰지 않기."""
import os
import shutil
import tempfile
import time
import unittest

import notes


class NotesTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.n = notes.Notes(os.path.join(self.d, "notes"))

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_bad_names(self):
        for bad in ["", "  ", "../x", "a/b", "a\\b", "c:x", ".hidden", "CON", "nul", "x" * 81, "a?b"]:
            with self.assertRaises(ValueError, msg=bad):
                notes.safe_name(bad)
        self.assertEqual(notes.safe_name("  회의  메모.md "), "회의 메모")

    def test_save_read_list(self):
        self.assertFalse(self.n.read("없음")["exists"])
        r = self.n.save("회의", "# 회의\n- [ ] 할 일\n[[오늘]] 참고")
        self.assertTrue(os.path.isfile(os.path.join(self.d, "notes", "회의.md")))
        got = self.n.read("회의")
        self.assertTrue(got["exists"]); self.assertIn("할 일", got["text"]); self.assertEqual(got["mtime"], r["mtime"])
        lst = self.n.list()["notes"]
        self.assertEqual([x["name"] for x in lst], ["회의"]); self.assertEqual(lst[0]["summary"], "회의"); self.assertEqual(lst[0]["links"], ["오늘"])
        self.assertEqual(self.n.read("회의".upper())["name"], "회의")

    def test_search(self):
        self.n.save("가", "사과 이야기"); self.n.save("나", "배 이야기\n두 번째 줄 사과")
        hits = {x["name"]: x["hit"] for x in self.n.list("사과")["notes"]}
        self.assertEqual(set(hits), {"가", "나"}); self.assertEqual(hits["나"], "두 번째 줄 사과")
        self.assertEqual([x["name"] for x in self.n.list("가")["notes"]], ["가"])

    def test_backlinks(self):
        self.n.save("A", "첫 줄\n[[B]] 를 보라\n[[B#제목|별명]]")
        self.n.save("C", "아무 것도")
        self.n.save("B", "본문 [[B]]")                     # 자기 자신은 빼고
        bl = self.n.read("b")["backlinks"]
        self.assertEqual([x["name"] for x in bl], ["A"]); self.assertEqual(len(bl[0]["lines"]), 2)
        self.assertEqual(self.n.read("없는 노트")["backlinks"], [])

    def test_rename_updates_links(self):
        self.n.save("옛", "x"); self.n.save("다른", "[[옛]] · [[옛#a|보기]] · [[옛날]]")
        r = self.n.rename("옛", "새")
        self.assertEqual(r["changed"], 1)
        self.assertEqual(self.n.read("다른")["text"], "[[새]] · [[새#a|보기]] · [[옛날]]")
        self.assertFalse(self.n.read("옛")["exists"]); self.assertTrue(self.n.read("새")["exists"])
        self.n.save("셋", "")
        with self.assertRaises(ValueError):
            self.n.rename("새", "셋")

    def test_conflict(self):
        r = self.n.save("x", "1")
        p = os.path.join(self.d, "notes", "x.md")
        os.utime(p, (time.time() + 5, time.time() + 5))       # 메모장에서 고친 셈
        with self.assertRaises(ValueError):
            self.n.save("x", "2", r["mtime"])
        self.assertEqual(self.n.read("x")["text"], "1")

    def test_remove_to_trash(self):
        self.n.save("버릴", "내용")
        self.n.action({"remove": "버릴"})
        self.assertEqual(self.n.list()["notes"], [])
        self.assertEqual(len(os.listdir(os.path.join(self.d, "notes", ".trash"))), 1)
        with self.assertRaises(ValueError):
            self.n.action({"nope": 1})


if __name__ == "__main__":
    unittest.main()
