"""작업대 고치기·지우기 ⑨(12-23) — 터미널 이름 · stash · 스펙 · 예약 에이전트·검토함 · Claude Code 에이전트. python -m unittest test_edits9"""
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import agenttask  # noqa: E402
import ide  # noqa: E402
import ide4  # noqa: E402
import specdoc  # noqa: E402
import term  # noqa: E402


def wipe(p):
    def again(fn, x, _):
        os.chmod(x, 0o700)
        fn(x)
    shutil.rmtree(p, onerror=again)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="e9-"))
        self.addCleanup(wipe, self.tmp)
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(self.repo)

    def g(self, *a):
        return subprocess.run(["git", "-C", self.repo] + list(a), check=True, capture_output=True).stdout.decode("utf-8").strip()

    def init(self):
        self.g("init", "-q", "-b", "main"), self.g("config", "user.name", "t"), self.g("config", "user.email", "t@example.com")
        self.put("a.txt", "1\n")
        self.g("add", "."), self.g("commit", "-qm", "처음")

    def put(self, rel, s):
        p = os.path.join(self.repo, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(s)
        return p


class TermName(unittest.TestCase):
    def test_rename(self):
        m = term.Manager()
        t = term.Term.__new__(term.Term)
        t.id, t.title, t.auto, t.cwd, t.root, t.alive, t.code, t.created, t.subs, t.state_file, t.seen = "x", "claude", "claude", "", "", True, None, 1, [], "", 9e12
        m.terms["x"] = t
        self.assertEqual(m.rename("x", "  서버\n로그 ")["title"], "서버 로그")
        self.assertEqual(len(m.rename("x", "가" * 90)["title"]), 40)
        self.assertEqual(m.rename("x", " ")["title"], "claude")                 # 비우면 처음 이름
        self.assertFalse(t.info()["ai"])
        with self.assertRaises(ValueError):
            m.rename("없음", "a")


class Stash(Base):
    def names(self):
        return [x["s"] for x in ide.git_refs(self.repo)["stash"]]

    def test_drop_restore_rename(self):
        self.init()
        for n in ("하나", "둘"):
            self.put("a.txt", n)
            self.put(n + ".txt", "새 파일")
            ide.git_act(self.repo, "stash", {"message": n})
        self.assertEqual(self.names(), ["On main: 둘", "On main: 하나"])
        two, one = ide.git_refs(self.repo)["stash"]
        ide.git_act(self.repo, "stashdrop", two)
        with self.assertRaises(ValueError):                                     # 번호가 밀렸다 — 엉뚱한 「하나」를 지우지 않는다
            ide.git_act(self.repo, "stashdrop", two)
        self.assertEqual(self.names(), ["On main: 하나"])
        ide.git_act(self.repo, "stashstore", {"sha": two["sha"], "message": two["s"]})
        self.assertEqual(self.names(), ["On main: 둘", "On main: 하나"])
        with self.assertRaises(ValueError):
            ide.git_act(self.repo, "unstash", one | {"ref": "stash@{0}"})
        ide.git_act(self.repo, "stashname", one | {"message": "On main: 새 이름"})
        self.assertEqual(self.names(), ["On main: 새 이름", "On main: 둘"])
        top = ide.git_refs(self.repo)["stash"][0]
        self.assertEqual(top["sha"], one["sha"])
        ide.git_act(self.repo, "stashname", top | {"message": "맨 위도"})          # 맨 위(같은 sha) 것도 사라지지 않는다
        self.assertEqual(self.names(), ["맨 위도", "On main: 둘"])
        ide.git_act(self.repo, "unstash", ide.git_refs(self.repo)["stash"][0])
        self.assertTrue(os.path.exists(os.path.join(self.repo, "하나.txt")))          # 내용은 그대로, 새 파일까지
        for bad in ({"sha": "x"}, {"sha": self.g("rev-parse", "HEAD")}):
            with self.assertRaises(ValueError):
                ide.git_act(self.repo, "stashstore", bad)
        with self.assertRaises(ValueError):
            ide.git_act(self.repo, "stashname", ide.git_refs(self.repo)["stash"][0] | {"message": " "})
        self.assertEqual(self.names(), ["On main: 둘"])


class Spec(Base):
    def test_edit_and_gone(self):
        n = specdoc.new(self.repo, "주문 검색", "이름으로")
        _p, was, bef = specdoc.prompt(self.repo, n, "requirements")
        specdoc.put(self.repo, n, "requirements", "# 요구\nR1", was, bef)
        specdoc.approve(self.repo, n, "requirements")
        specdoc.edit(self.repo, n, "주문 찾기", "번호로도")
        s = specdoc.one(self.repo, n)
        self.assertEqual((s["name"], s["title"], s["idea"], s["stages"][0]["ok"]), (n, "주문 찾기", "번호로도", True))
        for a in ((n, "", "x"), (n, "x", ""), ("없는것", "x", "y")):
            with self.assertRaises(ValueError):
                specdoc.edit(self.repo, *a)
        shutil.rmtree(specdoc.folder(self.repo, n))
        with self.assertRaises(ValueError):                                     # 쓰는 사이 지웠으면 폴더를 되살려 놓지 않는다
            specdoc.put(self.repo, n, "design", "# 설계", "", "")
        self.assertEqual(specdoc.view(self.repo), [])


class Agents(Base):
    T = {"name": "일", "prompt": "봐", "every": "day", "at": "09:00"}

    def make(self):
        return agenttask.Agents(os.path.join(self.tmp, "store"), None, lambda s: None, lambda: [])

    def test_task(self):
        a = self.make()
        ids = [a.put(self.repo, dict(self.T, name=x))["id"] for x in "가나다"]
        a.run_now(ids[1])
        k = a.drop(ids[1])
        self.assertEqual(([t["name"] for t in a.view()["tasks"]], a.queue), (["가", "다"], []))   # 지운 일이 차례가 와서 돌지 않는다
        a.undo(k)
        self.assertEqual([t["name"] for t in a.view()["tasks"]], ["가", "나", "다"])
        for f in (lambda: a.undo(k), lambda: a.drop("x")):
            with self.assertRaises(ValueError):
                f()

    def test_runs_and_branch(self):
        self.init()
        a, br, base = self.make(), agenttask.PREFIX + "일-1", self.g("rev-parse", "HEAD")
        self.g("branch", br)
        mk = lambda i, st, b="": {"id": str(i), "t": i, "name": "r%d" % i, "root": self.repo, "state": st, "branch": b, "base": base, "ok": True}  # noqa: E731
        a._save("runs.json", [mk(1, "done"), mk(2, "new"), mk(3, "done", br), mk(4, "quiet"), mk(5, "done")])
        ids = lambda: [r["id"] for r in a.view()["runs"]]  # noqa: E731
        k = a.drop_run("*")                                                     # 새 것·브랜치 남은 것·조용한 것은 둔다
        self.assertEqual(ids(), ["4", "3", "2"])
        a.undo(k)
        self.assertEqual(ids(), ["5", "4", "3", "2", "1"])
        a.undo(a.drop_run("3"))
        self.assertIn(br, self.g("branch"))
        self.assertTrue(a.discard("3"))
        self.assertNotIn(br, self.g("branch"))
        a.undiscard("3")
        r = a._run_of("3")
        self.assertEqual((self.g("rev-parse", br), r["branch"], r["dropped"]), (base, br, False))
        with self.assertRaises(ValueError):
            a.undiscard("3")


class CcAgent(Base):
    def test_drop(self):
        home = os.path.join(self.tmp, "home")
        x = types.SimpleNamespace(root=lambda d: self.repo, log=lambda s: None, _trash=lambda: os.path.join(self.tmp, "trash"))
        drop, back = ide4.Ide4.do_cc_agent_drop, ide4.Ide4.do_cc_agent_undrop
        body = "---\r\nname: a\r\n---\r\n본문"
        os.makedirs(os.path.join(home, "agents"))
        mine = os.path.join(home, "agents", "a.md")
        shutil.copy(self.put(".claude/agents/a.md", body), mine)
        with mock.patch.object(ide4.ccconfig, "home", lambda: home):
            for scope, p in (("project", os.path.join(self.repo, ".claude", "agents", "a.md")), ("user", mine)):
                k = drop(x, {"scope": scope, "file": "a.md"})
                self.assertFalse(os.path.exists(p))
                back(x, {"scope": scope, "id": k["id"]})
                with open(p, encoding="utf-8", newline="") as f:
                    self.assertEqual(f.read(), body)                            # 줄바꿈까지 그대로
            for bad in ({"scope": "user", "file": "../settings.md"}, {"scope": "x", "file": "a.md"}, {"scope": "user", "file": "없음.md"}):
                with self.assertRaises(ValueError):
                    drop(x, bad)


if __name__ == "__main__":
    unittest.main()
