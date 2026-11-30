"""넷째 묶음(11-30) — 규칙 제안 모으기 · CLAUDE.md 한 줄 더하기 · 절전 막기 상태."""
import os
import re
import tempfile
import unittest

import dnc_more as M


def th(no, folder, *said):
    msgs = [{"bot": False, "text": "@%s 첫 지시" % folder, "ts": no}]
    for i, s in enumerate(said):
        msgs += [{"bot": True, "text": "답"}, {"bot": False, "text": s, "ts": no * 10 + i}]
    return {"no": no, "key": "k%d" % no, "folder": folder, "msgs": msgs}


class Rules(unittest.TestCase):
    def test_repeat_becomes_rule(self):
        ts = [th(1, "web", "lockfile 은 건드리지 마세요"), th(2, "web", "lockfile 건드리지 말라니까요"), th(3, "web", "고마워요")]
        r = M.suggest(ts)
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["count"], 2)
        self.assertEqual(r[0]["threads"], [1, 2])
        self.assertEqual(r[0]["folder"], "web")

    def test_once_or_other_folder_is_not(self):
        ts = [th(1, "web", "lockfile 은 건드리지 마세요"), th(2, "api", "lockfile 은 건드리지 마세요")]
        self.assertEqual(M.suggest(ts), [])

    def test_skip_picks_first_and_system(self):
        ts = [th(1, "a", "1,2", "계획 승인 — 아래 단계대로 진행해 주세요", "멈춤"),
              {"no": 2, "key": "k2", "folder": "a", "msgs": [{"bot": False, "text": "테스트 먼저 하지 마"}]}]
        self.assertEqual(M.corrections(ts), [])

    def test_pick_prefix_keeps_extra(self):
        c = M.corrections([th(1, "a", "2 그리고 앞으로 커밋은 하지 마세요")])
        self.assertEqual(c[0]["text"], "그리고 앞으로 커밋은 하지 마세요")

    def test_dismiss_and_existing(self):
        ts = [th(1, "web", "lockfile 은 건드리지 마세요"), th(2, "web", "lockfile 은 건드리지 마")]
        rid = M.suggest(ts)[0]["id"]
        self.assertEqual(M.suggest(ts, {rid}), [])
        self.assertEqual(M.suggest(ts, existing={"web": "- lockfile 은 건드리지 마 (2026-11-30)"}), [])


class Append(unittest.TestCase):
    def test_new_file_and_section(self):
        with tempfile.TemporaryDirectory() as d:
            M.append_rule(d, "lockfile 은 건드리지 않는다")
            M.append_rule(d, "시험부터  돌린다")
            s = open(os.path.join(d, "CLAUDE.md"), encoding="utf-8").read()
            self.assertEqual(s.count(M.RULE_HEAD), 1)
            self.assertRegex(s, r"- lockfile 은 건드리지 않는다 \(\d{4}-\d\d-\d\d\)\n- 시험부터 돌린다 \(")

    def test_keeps_bom_crlf(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "CLAUDE.md")
            open(p, "wb").write(b"\xef\xbb\xbf# \xed\x95\x9c\r\n\r\nbody\r\n")
            M.append_rule(d, "규칙 하나")
            raw = open(p, "rb").read()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf# "))
            self.assertNotIn(b"\n", re.sub(b"\r\n", b"", raw))
            self.assertIn("body".encode(), raw)

    def test_bad(self):
        with self.assertRaises(ValueError):
            M.append_rule("", "x 규칙")
        with tempfile.TemporaryDirectory() as d, self.assertRaises(ValueError):
            M.append_rule(d, " ")


class AwakeT(unittest.TestCase):
    def test_want_and_configure(self):
        with tempfile.TemporaryDirectory() as d:
            busy = [False]
            a = M.Awake(lambda: busy[0], os.path.join(d, "awake.json"))
            self.assertEqual(a.want(), "")
            busy[0] = True
            self.assertEqual(a.want(), "work")
            a.configure({"auto": False})
            self.assertEqual(a.want(), "")
            a.configure({"hours": 1})
            self.assertEqual(a.want(), "manual")
            self.assertGreater(a.info()["left"], 3500)
            b = M.Awake(lambda: True, os.path.join(d, "awake.json"))       # 다시 켜도 기억
            self.assertFalse(b.auto)
            self.assertEqual(b.want(), "manual")
            with self.assertRaises(ValueError):
                a.configure({"hours": 30})


if __name__ == "__main__":
    unittest.main()


class Extras(unittest.TestCase):
    def test_todos_bg_now(self):
        import json as J
        ev = lambda typ, content, ts="2026-11-30T01:00:00Z", **kw: J.dumps(dict({"type": typ, "timestamp": ts, "message": {"content": content}}, **kw))
        lines = [
            ev("assistant", [{"type": "tool_use", "id": "t1", "name": "TodoWrite", "input": {"todos": [
                {"content": "재현", "status": "completed", "activeForm": "재현하는 중"},
                {"content": "고치기", "status": "in_progress", "activeForm": "고치는 중"},
                {"content": "시험", "status": "pending", "activeForm": "시험하는 중"}]}}]),
            ev("assistant", [{"type": "tool_use", "id": "a1", "name": "Task", "input": {"subagent_type": "Explore", "description": "파일 찾기"}}]),
            ev("assistant", [{"type": "tool_use", "id": "b1", "name": "Bash", "input": {"command": "npm run dev", "run_in_background": True}}]),
            ev("assistant", [{"type": "tool_use", "id": "x", "name": "Task", "input": {"description": "옆길"}}], isSidechain=True),
            ev("user", [{"type": "tool_result", "tool_use_id": "a1", "content": "ok"}], ts="2026-11-30T01:02:00Z"),
        ]
        x = M.progress_extras(lines)
        self.assertEqual([t["status"] for t in x["todos"]], ["completed", "in_progress", "pending"])
        self.assertEqual([(b["kind"], bool(b["end"])) for b in x["bg"]], [("agent", True), ("shell", False)])
        self.assertEqual(M.now_line(x["todos"]), "고치는 중 (2/3)")
        self.assertEqual(M.now_line([]), "")


class Stats(unittest.TestCase):
    def test_stats_view(self):
        import time as T
        import tokenlocal as TL
        today = T.strftime("%Y-%m-%d")
        old = T.strftime("%Y-%m-%d", T.localtime(T.time() - 40 * 86400))
        with TL._p_lock:
            saved = dict(TL._p_files)
            TL._p_files.clear()
            TL._p_files["p/a.jsonl"] = {"proj": "C--w", "cwd": r"C:\w", "recs": {
                "1": [today, 10, 5, 0, 90, "claude-opus"], "2": [today, 0, 5, 0, 0, "claude-haiku"], "3": [old, 999, 0, 0, 0, "claude-opus"], "4": [today, 1, 1, 0, 0]}}
        try:
            v = TL.stats_view(7)
        finally:
            with TL._p_lock:
                TL._p_files.clear(); TL._p_files.update(saved)
        self.assertEqual(v["total"], 112)
        self.assertEqual(v["models"][0]["name"], "claude-opus")
        self.assertEqual({m["name"] for m in v["models"]}, {"claude-opus", "claude-haiku", "?"})
        self.assertEqual(len(v["daily"]), 7)
        self.assertEqual(v["daily"][-1]["total"], 112)
        self.assertAlmostEqual(v["cache_hit"], round(90 / 101, 3))


class SafeFile(unittest.TestCase):
    def test_inside_only(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "w", "out"))
            open(os.path.join(d, "w", "out", "a.html"), "w").write("<p>")
            open(os.path.join(d, "w", "b.py"), "w").write("x")
            open(os.path.join(d, "secret.png"), "w").write("x")
            w = os.path.join(d, "w")
            self.assertEqual(M.safe_file(w, "out/a.html")[1], "text/html; charset=utf-8")
            self.assertIsNotNone(M.safe_file(w, os.path.join(w, "out", "a.html")))
            self.assertIsNone(M.safe_file(w, "b.py"))                       # 형식 밖
            self.assertIsNone(M.safe_file(w, "../secret.png"))              # 폴더 밖
            self.assertIsNone(M.safe_file(w, os.path.join(d, "secret.png")))
            self.assertIsNone(M.safe_file(w, "out/none.png"))
            self.assertIsNone(M.safe_file("", "out/a.html"))


class PrWatch(unittest.TestCase):
    def raw(self, comments=0, ci="SUCCESS", state="OPEN"):
        return {"state": state, "url": "u", "title": "t",
                "comments": [{"author": {"login": "kim"}, "body": "여기 고쳐 주세요 %d" % i} for i in range(comments)],
                "reviews": [], "statusCheckRollup": [{"name": "test", "conclusion": ci}]}

    def test_events(self):
        a = M.pr_fetch("o/r#1", run=lambda args: self.raw())
        self.assertEqual((a["ci"], a["comments"]), ("SUCCESS", []))
        seen = {"comments": 0, "reviews": 0, "ci": "SUCCESS", "state": "OPEN"}
        b = M.pr_fetch("https://github.com/o/r/pull/1", run=lambda args: self.raw(2, "FAILURE"))
        ev = M.pr_events(seen, b)
        self.assertEqual([e["kind"] for e in ev], ["코멘트", "코멘트", "CI"])
        self.assertIn("kim: 여기 고쳐 주세요 1", ev[1]["text"])
        seen2 = {"comments": 2, "reviews": 0, "ci": "FAILURE", "state": "OPEN"}
        self.assertEqual(M.pr_events(seen2, b), [])
        self.assertEqual(M.pr_events(seen2, M.pr_fetch("o/r#1", run=lambda a: self.raw(2, "FAILURE", "MERGED")))[0]["kind"], "상태")
        with self.assertRaises(ValueError):
            M.pr_fetch("nope", run=lambda a: {})

    def test_opts(self):
        with tempfile.TemporaryDirectory() as d:
            t, o = M.opts_strip("제목\n[dnc:dir a, b]\n[dnc:model Opus]\n본문", {"a": d, "b": os.path.join(d, "x")})
            self.assertEqual((t, o), ("제목\n본문", {"add_dirs": [os.path.normpath(d)], "model": "opus"}))
            self.assertEqual(M.opts_strip("이어서", {}, {"add_dirs": [d], "model": "haiku"})[1], {"add_dirs": [d], "model": "haiku"})
