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

    def test_jira_no_duplicates(self):
        iss = [{"key": "AB-1", "summary": "첫째", "url": "https://j/browse/AB-1"}, {"key": "AB-2", "summary": "둘째"}]
        self.assertEqual(self.T.add_jira(iss), 2)
        self.assertEqual(self.T.add_jira(iss), 0)
        items = self.T.view()["items"]
        self.assertEqual(sorted(x["jira"] for x in items), ["AB-1", "AB-2"])
        self.assertTrue(any(x["title"] == "AB-1 첫째" and x["url"] for x in items))

    def test_jql(self):
        self.assertIn("assignee = currentUser()", todos.jira_jql())
        self.assertTrue(todos.jira_jql('P"X').startswith('project = "PX" AND'))


if __name__ == "__main__":
    unittest.main()
