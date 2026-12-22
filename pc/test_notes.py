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

    def test_trash(self):                                              # 12-23 여러 개 지우기·되살리기·완전히 지우기·복사본
        for n in "가나다":
            self.n.save(n, "본문 " + n)
        gone = self.n.remove(["가", "나", "가"])["gone"]
        self.assertEqual((len(gone), [x["name"] for x in self.n.list()["notes"]], self.n.list()["trash"]), (2, ["다"], 2))
        self.n.save("가", "새 글")
        g2 = self.n.remove("가")["gone"]                                   # 같은 초에 같은 이름을 또 지워도 둘 다 남는다
        self.assertEqual(sorted(x["name"] for x in self.n.trash_list()["items"]), ["가", "가", "나"])
        self.n.save("가", "또 새 글")
        self.assertEqual(self.n.restore(gone + g2)["names"], ["가 (2)", "나", "가 (3)"])   # 있는 것은 안 덮는다
        self.assertEqual([self.n.read(x)["text"] for x in ("가", "가 (2)", "가 (3)")], ["또 새 글", "본문 가", "새 글"])
        with self.assertRaises(ValueError):                                 # 하나라도 없으면 아무것도 안 지운다
            self.n.remove(["나", "없음"])
        self.assertTrue(self.n.read("나")["exists"])
        for bad in ("../나.md", "나.md", "", None):
            with self.assertRaises(ValueError):
                self.n.purge([bad])
            with self.assertRaises(ValueError):
                self.n.restore([bad])
        self.assertEqual(self.n.purge(self.n.remove("나")["gone"])["count"], 1)
        self.assertEqual(self.n.trash_list()["items"], [])
        self.assertEqual([self.n.copy("다")["name"], self.n.copy("다")["name"]], ["다 복사본", "다 복사본 (2)"])

    @unittest.skipUnless(os.name == "nt", "윈도 파일 잠금")
    def test_busy_file(self):                                          # 잠깐 열려 있던 파일은 기다렸다 바꾸고, 계속이면 까닭을 말한다
        import threading
        self.n.save("옛", "x"); self.n.save("다른", "[[옛]]")
        f = open(os.path.join(self.d, "notes", "다른.md"), "rb")
        threading.Timer(0.2, f.close).start()
        self.assertEqual(self.n.rename("옛", "새")["changed"], 1)
        self.assertEqual(self.n.read("다른")["text"], "[[새]]")
        with open(os.path.join(self.d, "notes", "새.md"), "rb"), self.assertRaisesRegex(ValueError, "다른 프로그램"):
            self.n.remove("새")
        self.assertTrue(self.n.read("새")["exists"])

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

    def test_export_helpers(self):
        self.assertEqual(notes.file_name('T12 a/b:c?  "허브"'), "T12 a b c 허브")
        self.assertEqual(notes.file_name("..."), "내보내기")
        p1 = notes.unique_path(self.d, "x", ".md"); open(p1, "w").close()
        self.assertTrue(notes.unique_path(self.d, "x", ".md").endswith("x (2).md"))
        t = {"no": 12, "title": "허브 예약", "status": "done", "mode": "write", "tag": "hub",
             "msgs": [{"bot": False, "ts": 1764700000, "text": "해 줘"}, {"bot": True, "ts": 1764700100, "text": "했어요\r\n끝", "status": "error"}]}
        md = notes.thread_markdown(t)
        self.assertTrue(md.startswith("# T12 허브 예약\n"))
        self.assertIn("- 상태: 완료 · 수정 허용 · #hub", md)
        self.assertIn("### 나 · ", md); self.assertIn("### D&C · ", md); self.assertIn("· 오류", md)
        self.assertIn("했어요\n끝", md); self.assertNotIn("\r", md)

    def test_zip_all(self):
        import zipfile
        with self.assertRaises(ValueError):
            self.n.zip_all(os.path.join(self.d, "a.zip"))
        self.n.save("가", "1"); self.n.save("나", "2"); self.n.save("버릴", "3"); self.n.remove("버릴")
        z = os.path.join(self.d, "b.zip")
        self.assertEqual(self.n.zip_all(z), 2)
        self.assertEqual(sorted(zipfile.ZipFile(z).namelist()), ["가.md", "나.md"])

    def test_tasks_and_toggle(self):                                   # 12-14 할 일 모음
        self.n.save("2026-12-14", "# 오늘\n- [ ] 보고서 쓰기\n- [x] 끝난 것\n- [ ] \n  - [ ] 안쪽 할 일 #급함")
        self.n.save("회의", "1. [ ] 회의록 보내기")
        t = self.n.tasks()["tasks"]
        self.assertEqual(sorted(x["text"] for x in t), ["보고서 쓰기", "안쪽 할 일 #급함", "회의록 보내기"])
        self.assertTrue(all(x["task"] == " " for x in t))
        a = next(x for x in t if x["text"] == "보고서 쓰기")
        self.n.toggle(a["name"], a["line"], a["text"], True)
        self.assertIn("- [x] 보고서 쓰기", self.n.read("2026-12-14")["text"])
        with self.assertRaises(ValueError):                             # 글이 바뀌었으면 거절
            self.n.toggle(a["name"], a["line"], "다른 글", False)
        self.assertEqual(len(self.n.action({"tasks": 1})["tasks"]), 2)

    def test_query(self):
        self.n.save("가", "회의 #프로젝트 시작\n#프로젝트2 는 다른 태그\n- [ ] 정리 #프로젝트\n{{query #프로젝트}}\n[[나]] 참고")
        self.n.save("나", "그냥 글 회의")
        q = self.n.query("#프로젝트")
        self.assertEqual(q["kind"], "tag")
        self.assertEqual([x["text"] for x in q["items"]], ["회의 #프로젝트 시작", "정리 #프로젝트"])
        self.assertEqual(q["items"][1]["task"], " ")
        self.assertEqual([x["name"] for x in self.n.query("[[나]]")["items"]], ["가"])
        self.assertEqual(sorted(x["name"] for x in self.n.query("회의")["items"]), ["가", "나"])
        self.assertEqual(self.n.query("할 일")["kind"], "tasks")
        with self.assertRaises(ValueError):
            self.n.query("  ")

    def test_unlinked_and_link(self):
        self.n.save("배포", "# 배포")
        self.n.save("일지", "오늘 배포 준비\n[[배포]] 는 링크\n`배포` 는 코드\n어제도 배포함")
        self.n.save("기타", "배포랑 상관없는 글 BAEPO")
        self.n.save("태그", "#배포 로 단 줄")
        u = {x["name"]: x for x in self.n.read("배포")["unlinked"]}
        self.assertEqual(u["일지"]["count"], 2)
        self.assertIn("기타", u)
        self.assertNotIn("태그", u)                                      # #배포 태그는 언급이 아니라 링크
        self.assertIn("태그", {x["name"] for x in self.n.read("배포")["backlinks"]})
        r = self.n.action({"link": {"target": "일지", "name": "배포"}})
        self.assertEqual(r["changed"], 2)
        self.assertEqual(self.n.read("일지")["text"], "오늘 [[배포]] 준비\n[[배포]] 는 링크\n`배포` 는 코드\n어제도 [[배포]]함")
        self.assertNotIn("일지", {x["name"] for x in self.n.unlinked("배포")})
        self.n.save("API", "x")
        self.n.save("메모", "api 호출")
        self.n.link_mentions("메모", "API")
        self.assertEqual(self.n.read("메모")["text"], "[[API|api]] 호출")


if __name__ == "__main__":
    unittest.main()
