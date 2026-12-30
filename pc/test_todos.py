# -*- coding: utf-8 -*-
"""칸반 「할 일」(todos.py) — 더하기·시간 재기(한 번에 하나)·날짜별 합계·끝냄·Jira 중복 막기"""
import os
import shutil
import tempfile
import time
import unittest

import todos


class TodosTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.T = todos.Todos(os.path.join(self.tmp, "todos.json"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_add_and_timer(self):
        t0 = time.mktime((2026, 12, 11, 10, 0, 0, 0, 0, -1))
        s = self.T.edit({"op": "add", "title": "로그 보기", "est": 30}, now=t0)
        a = s["items"][0]["id"]
        s = self.T.edit({"op": "add", "title": "메일 답장"}, now=t0)
        b = s["items"][0]["id"]
        self.T.edit({"op": "timer", "id": a, "on": True}, now=t0)
        self.T.edit({"op": "timer", "id": b, "on": True}, now=t0 + 600)     # 다른 것을 켜면 앞의 것은 멈춘다
        s = self.T.view(now=t0 + 900)
        it = {x["id"]: x for x in s["items"]}
        self.assertEqual(it[a]["total"], 600)
        self.assertIsNone(it[a]["since"])
        self.assertEqual(it[b]["total"], 300)
        self.assertEqual(s["today"], 900)
        s = self.T.edit({"op": "done", "id": b}, now=t0 + 1200)              # 끝내면 멈춘다
        it = {x["id"]: x for x in s["items"]}
        self.assertEqual(it[b]["total"], 600)
        self.assertTrue(it[b]["done"])
        self.assertEqual(s["today"], 1200)

    def test_midnight_split(self):
        t0 = time.mktime((2026, 12, 10, 23, 50, 0, 0, 0, -1))
        a = self.T.edit({"op": "add", "title": "밤일"}, now=t0)["items"][0]["id"]
        self.T.edit({"op": "timer", "id": a, "on": True}, now=t0)
        s = self.T.edit({"op": "timer", "id": a, "on": False}, now=t0 + 1200)  # 00:10 까지
        self.assertEqual(s["today"], 600)
        d = self.T._load()
        self.assertEqual(d["log"]["2026-12-10"], 600)
        self.assertEqual(d["log"]["2026-12-11"], 600)

    def test_errors_and_delete(self):
        with self.assertRaises(ValueError):
            self.T.edit({"op": "add", "title": "  "})
        with self.assertRaises(ValueError):
            self.T.edit({"op": "timer", "id": "없음", "on": True})
        a = self.T.edit({"op": "add", "title": "x"})["items"][0]["id"]
        self.assertEqual(self.T.edit({"op": "del", "id": a})["items"], [])

    def test_trash_and_restore(self):                                           # 12-23 지우기 되돌리기 — 있던 자리·시간까지
        now = time.mktime((2026, 12, 23, 10, 0, 0, 0, 0, -1))
        ids = [self.T.edit({"op": "add", "title": t, "parse": False}, now=now)["items"][0]["id"] for t in "라다나가"][::-1]   # 가 나 다 라
        self.T.edit({"op": "timer", "id": ids[1], "on": True}, now=now)
        s = self.T.edit({"op": "del", "id": ids[1]}, now=now + 60)
        self.assertEqual((s["gone"], [x["title"] for x in s["items"]], s["trash"][0]["title"]), ([ids[1]], ["가", "다", "라"], "나"))
        s = self.T.edit({"op": "restore", "ids": s["gone"]}, now=now + 61)
        self.assertEqual([x["title"] for x in s["items"]], ["가", "나", "다", "라"])
        self.assertEqual((s["items"][1]["spent"], s["items"][1]["since"], s["trash"]), (60, None, []))
        with self.assertRaises(ValueError):                                       # 두 번 되살려도 늘지 않음
            self.T.edit({"op": "restore", "ids": [ids[1]]}, now=now)
        for i in (ids[0], ids[2]):
            self.T.edit({"op": "done", "id": i}, now=now)
        s = self.T.edit({"op": "clear_done"}, now=now + 8 * 86400)                 # 7일 지나 안 보이던 것도
        self.assertEqual((s["gone"], [x["title"] for x in s["items"]]), ([ids[0], ids[2]], ["나", "라"]))
        with self.assertRaises(ValueError):
            self.T.edit({"op": "clear_done"}, now=now)
        self.T.edit({"op": "restore", "ids": s["gone"]}, now=now + 8 * 86400)
        self.assertEqual([x["title"] for x in self.T._load()["items"]], ["가", "나", "다", "라"])
        s = self.T.edit({"op": "del", "id": ids[3]}, now=now)
        s = self.T.edit({"op": "del", "id": ids[1]}, now=now + 31 * 86400)          # 30일 지난 것은 버림
        self.assertEqual([t["title"] for t in s["trash"]], ["나"])

    def test_habit_name_and_undo(self):
        h = self.T.edit({"op": "habit_add", "title": "물"})["habits"][0]["id"]
        self.T.edit({"op": "habit_check", "id": h})
        self.assertEqual(self.T.edit({"op": "habit_name", "id": h, "title": " 물 마시기 "})["habits"][0]["title"], "물 마시기")
        with self.assertRaises(ValueError):
            self.T.edit({"op": "habit_name", "id": h, "title": " "})
        s = self.T.edit({"op": "habit_del", "id": h})
        self.assertEqual((s["habits"], s["trash"][0]["kind"]), ([], "habit"))
        s = self.T.edit({"op": "restore", "ids": s["gone"]})
        self.assertEqual((s["habits"][0]["title"], s["habits"][0]["total"]), ("물 마시기", 1))   # 기록까지

    def test_run_link(self):                                                    # 2차 ④ 따로 돌린 메신저 일 잇기·떼기
        a = self.T.edit({"op": "add", "title": "로그인 고치기"})["items"][0]["id"]
        it = self.T.edit({"op": "update", "id": a, "run": "<m1@x>"}, now=100)["items"][0]
        self.assertEqual((it["run"], it["run_at"]), ("<m1@x>", 100))
        it = self.T.edit({"op": "update", "id": a, "run": ""})["items"][0]
        self.assertEqual((it["run"], it["run_at"]), ("", None))
        self.assertEqual(it["title"], "로그인 고치기")                               # 다른 칸은 그대로

    def test_jira_no_duplicates(self):
        iss = [{"key": "AB-1", "summary": "첫째", "url": "https://j/browse/AB-1"}, {"key": "AB-2", "summary": "둘째"}]
        self.assertEqual(self.T.add_jira(iss), 2)
        self.assertEqual(self.T.add_jira(iss), 0)
        items = self.T.view()["items"]
        self.assertEqual(sorted(x["jira"] for x in items), ["AB-1", "AB-2"])
        self.assertTrue(any(x["title"] == "AB-1 첫째" and x["url"] for x in items))

    def test_parse_due(self):
        now = time.mktime((2026, 12, 14, 10, 0, 0, 0, 0, -1))           # 월요일 10:00
        def p(s):
            t, due, allday = todos.parse_due(s, now)
            return t, (time.strftime("%m-%d %H:%M", time.localtime(due)) if due else None), allday
        self.assertEqual(p("보고서 정리 내일 3시"), ("보고서 정리", "12-15 15:00", False))
        self.assertEqual(p("회의 오전 9시 30분"), ("회의", "12-15 09:30", False))      # 지난 시각 → 내일
        self.assertEqual(p("점심 약속 12시 반"), ("점심 약속", "12-14 12:30", False))
        self.assertEqual(p("배포 금요일까지"), ("배포", "12-18 23:59", True))
        self.assertEqual(p("회고 다음주 월요일 오후 2시"), ("회고", "12-21 14:00", False))
        self.assertEqual(p("정산 12월 20일"), ("정산", "12-20 23:59", True))
        self.assertEqual(p("세금 1/5"), ("세금", "01-05 23:59", True))                 # 지난 날짜 → 내년
        self.assertEqual(p("확인 2시간 뒤"), ("확인", "12-14 12:00", False))
        self.assertEqual(p("모레 17:30 발표"), ("발표", "12-16 17:30", False))
        self.assertEqual(p("3시간 걸리는 일"), ("3시간 걸리는 일", None, False))       # 「시간」 은 시각 아님
        self.assertEqual(p("내일"), ("내일", "12-15 23:59", True))                    # 다 떼면 제목은 그대로
        self.assertEqual(p("v2.0 정리"), ("v2.0 정리", None, False))

    def test_due_and_pomo_ops(self):
        now = time.mktime((2026, 12, 14, 10, 0, 0, 0, 0, -1))
        it = self.T.edit({"op": "add", "title": "문서 내일 4시"}, now=now)["items"][0]
        self.assertEqual(it["title"], "문서")
        self.assertEqual(time.localtime(it["due"])[3], 16)
        s = self.T.edit({"op": "update", "id": it["id"], "due_text": "금요일"}, now=now)
        self.assertTrue(s["items"][0]["allday"])
        with self.assertRaises(ValueError):
            self.T.edit({"op": "update", "id": it["id"], "due_text": "언젠가"}, now=now)
        s = self.T.edit({"op": "update", "id": it["id"], "due_text": ""}, now=now)
        self.assertIsNone(s["items"][0]["due"])
        self.T.edit({"op": "pomo", "id": it["id"]}, now=now)
        s = self.T.edit({"op": "pomo", "id": it["id"]}, now=now)
        self.assertEqual(s["items"][0]["pomos"], 2)
        self.assertEqual(s["pomos"], 2)
        it2 = self.T.edit({"op": "add", "title": "그대로 내일", "parse": False}, now=now)["items"][0]
        self.assertEqual((it2["title"], it2["due"]), ("그대로 내일", None))

    def test_habits(self):
        day = 86400
        t0 = time.mktime((2026, 12, 14, 9, 0, 0, 0, 0, -1))
        h = self.T.edit({"op": "habit_add", "title": "물 마시기"}, now=t0)["habits"][0]
        for k in (3, 2, 1):                                               # 사흘 전~어제
            self.T.edit({"op": "habit_check", "id": h["id"], "on": True}, now=t0 - k * day)
        s = self.T.view(t0)["habits"][0]
        self.assertEqual((s["today"], s["streak"]), (False, 3))            # 오늘 아직 — 어제까지 3일
        s = self.T.edit({"op": "habit_check", "id": h["id"]}, now=t0)["habits"][0]
        self.assertEqual((s["today"], s["streak"], s["total"]), (True, 4, 4))
        self.assertEqual(s["week"], [False, False, False, True, True, True, True])
        s = self.T.edit({"op": "habit_check", "id": h["id"]}, now=t0)["habits"][0]   # 다시 누르면 풀림
        self.assertFalse(s["today"])
        self.assertEqual(self.T.view(t0 + 2 * day)["habits"][0]["streak"], 0)   # 이틀 건너뛰면 0
        self.T.edit({"op": "add", "title": "할 일"}, now=t0)                # 할 일 바꿔도 습관은 남는다
        self.assertEqual(len(self.T.view(t0)["habits"]), 1)
        self.assertEqual(self.T.edit({"op": "habit_del", "id": h["id"]}, now=t0)["habits"], [])
        with self.assertRaises(ValueError):
            self.T.edit({"op": "habit_add", "title": " "})

    def test_jql(self):
        self.assertIn("assignee = currentUser()", todos.jira_jql())
        self.assertTrue(todos.jira_jql('P"X').startswith('project = "PX" AND'))


    def test_parse_due_more(self):                                              # 12-30 날짜 말 넓히기 — 2026-12-30(수) 10:00
        now = time.mktime((2026, 12, 30, 10, 0, 0, 0, 0, -1))
        p = lambda s: (lambda t, d, a: (t, d and time.strftime("%Y-%m-%d %H:%M", time.localtime(d)), a))(*todos.parse_due(s, now))
        for s, title, when in [("세금 25일까지", "세금", "2027-01-25 23:59"), ("월세 다음 달 3일", "월세", "2027-01-03 23:59"), ("산책 이번 주말", "산책", "2027-01-02 23:59"), ("산책 다음 주 주말", "산책", "2027-01-09 23:59"),
                               ("정산 말일", "정산", "2026-12-31 23:59"), ("정산 다음 달 말일까지", "정산", "2027-01-31 23:59"), ("회의 다음 주", "회의", "2027-01-04 23:59"), ("보고 2027-01-05", "보고", "2027-01-05 23:59"),
                               ("회의 내일 오후", "회의", "2026-12-31 14:00"), ("약속 내일 저녁", "약속", "2026-12-31 18:00"), ("점검 20일 오전 10시", "점검", "2027-01-20 10:00"), ("전화 내일 3시 30분", "전화", "2026-12-31 15:30"),
                               ("답장 3일 뒤", "답장", "2027-01-02 23:59")]:
            self.assertEqual(p(s)[:2], (title, when), s)
        for s in ["3일 휴가 신청", "월말 정산 자료", "주말 근무표 만들기", "평일 배송 정책 확인", "3일차 교육", "15일치 자료 모으기", "버전 12.30 확인", "점심 메뉴 정하기", "지난 주 회의록", "32일까지 하기"]:
            self.assertEqual(p(s), (s, None, False), s)
        self.assertEqual(p("점심 약속 내일")[:2], ("점심 약속", "2026-12-31 23:59"))

    def test_repeat(self):
        P = todos.parse_repeat
        self.assertEqual(P("매주 월요일 9시 주간 보고"), ("9시 주간 보고", {"kind": "week", "wd": [0]}))
        for s in ("매주 월·수·금 운동", "매주 월수금 운동", "매주 월요일, 수요일, 금요일 운동", "매주 월·수·금마다 운동"):
            self.assertEqual(P(s), ("운동", {"kind": "week", "wd": [0, 2, 4]}), s)
        self.assertEqual(P("평일마다 메일 보기")[1], {"kind": "weekday"}); self.assertEqual(P("매달 말일 정산"), ("정산", {"kind": "month", "day": 0}))
        for s in ("평일 배송 정책 확인", "매주 일일 보고", "매주 회의", "매달 32일 정산", "매달 정산"):
            self.assertEqual(P(s), (s, None), s)
        import datetime as dt
        self.assertEqual(todos.next_day({"kind": "month", "day": 31}, dt.date(2027, 1, 31)), dt.date(2027, 2, 28))       # 없는 날은 말일
        self.assertEqual(todos.next_day({"kind": "month", "day": 31}, dt.date(2027, 2, 28)), dt.date(2027, 3, 31))
        self.assertEqual(todos.next_day({"kind": "month", "day": 5}, dt.date(2026, 12, 5)), dt.date(2027, 1, 5))
        self.assertEqual(todos.next_day({"kind": "weekday"}, dt.date(2027, 1, 1)), dt.date(2027, 1, 4))                  # 금 → 월
        now = time.mktime((2026, 12, 30, 10, 0, 0, 0, 0, -1)); day = lambda x: time.strftime("%m-%d %H:%M", time.localtime(x["due"]))
        x = self.T.edit({"op": "add", "title": "매주 수요일 9시 주간 보고", "note": "- [x] 자료\n- [ ] 보내기"}, now=now)["items"][0]
        self.assertEqual((x["title"], day(x), x["rtext"]), ("주간 보고", "01-06 09:00", "매주 수"))                         # 오늘 9시는 지났다
        self.T.edit({"op": "update", "id": x["id"], "note": "- [x] 자료\n- [ ] 보내기"}, now=now)
        s = self.T.edit({"op": "done", "id": x["id"], "on": True}, now=now + 6 * 86400); new = [y for y in s["items"] if not y["done"]]
        self.assertEqual([day(y) for y in new], ["01-13 09:00"]); self.assertEqual(new[0]["note"], "- [ ] 자료\n- [ ] 보내기")
        s = self.T.edit({"op": "done", "id": x["id"], "on": True}, now=now + 6 * 86400); self.assertEqual(len(s["items"]), 2)  # 두 번 눌러도 하나만
        s = self.T.edit({"op": "done", "id": x["id"], "on": False}, now=now + 6 * 86400)
        self.assertEqual([(y["id"], y["rtext"]) for y in s["items"]], [(x["id"], "매주 수")])                             # 물리면 새것은 없어지고 되풀이는 돌아온다
        s = self.T.edit({"op": "done", "id": x["id"], "on": True}, now=now + 30 * 86400)                                  # 몇 주 밀렸으면 다음 것 하나만
        self.assertEqual([day(y) for y in s["items"] if not y["done"]], ["02-03 09:00"])
        i = next(y["id"] for y in s["items"] if not y["done"])
        self.assertNotIn("rtext", next(y for y in self.T.edit({"op": "repeat", "id": i, "text": ""})["items"] if y["id"] == i))
        self.assertEqual(next(y for y in self.T.edit({"op": "repeat", "id": i, "text": "평일"})["items"] if y["id"] == i)["rtext"], "평일")
        with self.assertRaises(ValueError):
            self.T.edit({"op": "repeat", "id": i, "text": "가끔"})

    def test_sub_and_move(self):
        for q in "다나가":
            self.T.edit({"op": "add", "title": q})
        ids = {x["title"]: x["id"] for x in self.T.view()["items"]}; order = lambda s: "".join(x["title"] for x in s["items"])
        self.assertEqual(order(self.T.edit({"op": "move", "id": ids["다"], "before": ids["가"]})), "다가나")
        self.assertEqual(order(self.T.edit({"op": "move", "id": ids["다"], "after": ids["나"]})), "가나다")
        with self.assertRaises(ValueError):
            self.T.edit({"op": "move", "id": ids["다"], "before": "없음"})
        self.T.edit({"op": "update", "id": ids["가"], "note": "앞\n- [ ] 시험\n1. [x] 백업"})
        n = lambda s: next(x["note"] for x in s["items"] if x["id"] == ids["가"])
        self.assertEqual(n(self.T.edit({"op": "sub", "id": ids["가"], "line": 1, "text": "시험", "on": True})), "앞\n- [x] 시험\n1. [x] 백업")
        self.assertEqual(n(self.T.edit({"op": "sub", "id": ids["가"], "line": 2, "text": "백업", "on": False})), "앞\n- [x] 시험\n1. [ ] 백업")
        for bad in ({"line": 0, "text": "앞"}, {"line": 1, "text": "다른 글"}, {"line": 99, "text": "시험"}):
            with self.assertRaises(ValueError):
                self.T.edit(dict({"op": "sub", "id": ids["가"], "on": True}, **bad))


if __name__ == "__main__":
    unittest.main()
