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
