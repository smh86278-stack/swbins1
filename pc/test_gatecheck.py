# -*- coding: utf-8 -*-
"""다른 AI 검수(gatecheck · plantask 검수 고리) · GitLab MR(gitlab · prback) 시험 — claude·GitLab 대신 가짜로."""
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import dnc_more  # noqa: E402
import gatecheck as gc  # noqa: E402
import gitlab  # noqa: E402
import plantask  # noqa: E402
import prback  # noqa: E402

PY = '"%s"' % sys.executable
DIFF = "diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1 +1,2 @@\n x\n+y = 1\ndiff --git a/vendor/z.php b/vendor/z.php\n--- a/vendor/z.php\n+++ b/vendor/z.php\n@@ -1 +1 @@\n-a\n+b\n"


class AR:
    def __init__(self, final, err=""):
        self.final, self.err, self.state, self.tools, self.t0, self.limit = final, err, "done", [], time.time(), 0

    def stop(self):
        self.err = "멈춤"


def J(*items, problems=()):
    return json.dumps({"items": [{"want": w, "ok": ok, "why": "까닭"} for w, ok in items], "problems": list(problems)}, ensure_ascii=False)


def rmtree(d):
    def again(fn, p, _):
        try:
            os.chmod(p, 0o700)
            fn(p)
        except FileNotFoundError:                                  # git 이 뒤늦게 치운 것
            pass
    for i in range(20):
        try:
            return shutil.rmtree(d, onerror=again)
        except PermissionError:                                    # 막 끝난 git 이 아직 폴더를 쥐고 있을 때
            time.sleep(0.3)


class GateTest(unittest.TestCase):
    def test_parse(self):
        L = {"a.py": {2}}
        self.assertTrue(gc.parse("보니까\n" + J(("가", True)), L)["pass"])
        self.assertFalse(gc.parse(J(("가", True), ("나", False)), L)["pass"])
        self.assertTrue(gc.parse(J(("가", True), problems=[{"path": "a.py", "line": 2, "sev": "low", "title": "t"}]), L)["pass"])
        r = gc.parse(J(("가", True), problems=[{"path": "b.py", "line": 9, "sev": "high", "title": "t"}]), L)      # 안 바뀐 파일이라도 버리지 않는다
        self.assertFalse(r["pass"])
        for bad in ("통과!", '{"items":[]}', "{}", '{"pass":true}'):
            with self.assertRaises(ValueError):
                gc.parse(bad, L)
        self.assertFalse(gc.parse('{"items":[{"want":"가","ok":"true"}]}', L)["pass"])

    def test_look(self):
        d, calls = tempfile.mkdtemp(prefix="gate-"), []

        def ai(p, cwd, kind, tools=(), turns=0, model="", edit=False):
            calls.append((p, model, edit))
            return AR(J(("y 를 1 로", True)))
        try:
            r = gc.look(ai, d, "y 를 1 로", DIFF, PY + " -c \"print('한글 ok')\"", "haiku")
            self.assertTrue(r["pass"])
            self.assertIn("한글 ok", calls[0][0])
            self.assertIn("y = 1", calls[0][0])
            self.assertNotIn("+b\n", calls[0][0])
            self.assertEqual(calls[0][1:], ("haiku", False))
            self.assertIn("시험 통과", gc.brief(r))
            r = gc.look(ai, d, "w", DIFF, PY + " -c \"import sys;print('깨짐');sys.exit(3)\"")
            self.assertEqual((r["pass"], r["test"]["code"], len(calls)), (False, 3, 1))      # 시험이 실패하면 claude 를 안 부른다
            self.assertIn("> 깨짐", gc.feedback(r))
            self.assertTrue(gc.feedback(r).startswith(gc.MARK))
            r = gc.look(lambda *a, **k: AR("모르겠습니다"), d, "w", DIFF)
            self.assertFalse(r["pass"])
            self.assertTrue(r["err"])
            t = time.time()
            r = gc.run_cmd(d, PY + " -c \"import time;time.sleep(30)\"", 1)
            self.assertFalse(r["ok"])
            self.assertLess(time.time() - t, 12)
        finally:
            rmtree(d)

    def test_deps(self):
        """연결을 걸고 끊어도 진짜 폴더는 그대로, composer 쪽은 복사."""
        d = tempfile.mkdtemp(prefix="deps-")
        try:
            src, dst = os.path.join(d, "s"), os.path.join(d, "w")
            os.makedirs(dst)
            for p in ("vendor/autoload.php", "vendor/composer/x.php", "vendor/bin/t", "vendor/acme/lib/a.php", "node_modules/m/i.js", ".venv/p"):
                os.makedirs(os.path.dirname(os.path.join(src, p)), exist_ok=True)
                with open(os.path.join(src, p), "w") as f:
                    f.write("1")
            made = gc.link_deps(src, dst)
            self.assertEqual(sorted(made), [".venv", "node_modules", "vendor"])
            self.assertTrue(os.path.isfile(os.path.join(dst, "vendor", "acme", "lib", "a.php")))
            self.assertFalse(gc._is_link(os.path.join(dst, "vendor", "composer")))
            self.assertTrue(gc._is_link(os.path.join(dst, "vendor", "acme")))
            gc.unlink_deps(dst, made)
            self.assertEqual(os.listdir(dst), [])
            self.assertTrue(os.path.isfile(os.path.join(src, "vendor", "acme", "lib", "a.php")) and os.path.isfile(os.path.join(src, "node_modules", "m", "i.js")))
        finally:
            rmtree(d)


class PlanGateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="pg-"))
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(self.repo)
        for a in (("init", "-q", "-b", "main"), ("config", "user.name", "t"), ("config", "user.email", "t@e.x")):
            subprocess.run(["git", "-C", self.repo] + list(a), check=True)
        with open(os.path.join(self.repo, "a.txt"), "w") as f:
            f.write("0\n")
        subprocess.run(["git", "-C", self.repo, "add", "."], check=True)
        subprocess.run(["git", "-C", self.repo, "commit", "-qm", "0"], check=True)
        self.made, self.checked = [], []

    def tearDown(self):
        rmtree(self.tmp)

    def run_plan(self, answers, cmd=""):
        def ai(p, cwd, kind, tools=(), turns=0, model="", edit=False):
            if kind == "gate":
                self.checked.append(p)
                return AR(answers.pop(0))
            self.made.append(p)
            with open(os.path.join(cwd, "a.txt"), "a") as f:
                f.write("%d\n" % len(self.made))
            return AR("다 했습니다 완벽합니다")
        pl = plantask.Plans(os.path.join(self.tmp, "p"), ai, lambda s: None, lambda: [])
        pid = pl.start(self.repo, "t", "- [ ] 1. 숫자 넣기\n- [ ] 2. 다음\n  - 먼저: 1\n", [1, 2], 1, check={"cmd": cmd, "model": "haiku"})
        end = time.time() + 60
        while time.time() < end and any(t["state"] in plantask.LIVE for t in pl.view()["list"][0]["items"]):
            time.sleep(0.05)
        return pl, pid, pl.view()["list"][0]["items"]

    def test_fix_then_pass(self):
        _pl, _pid, (a, b) = self.run_plan([J(("숫자", False)), J(("숫자", True)), J(("다음", True))])
        self.assertEqual((a["state"], a["gate"]["n"], a["gate"]["pass"], b["state"]), ("ok", 2, True, "ok"))
        self.assertIn(gc.MARK, self.made[1])
        self.assertNotIn("완벽합니다", "".join(self.checked))                    # 만든 쪽의 말은 안 보인다
        self.assertIn("+2", self.checked[1])
        self.assertIn("+1", self.checked[1])                                  # 처음부터 바뀐 것 모두

    def test_leftovers(self):
        """시험이 남긴 파일은 커밋에 안 섞인다."""
        _pl, _pid, (a, _b) = self.run_plan([J(("숫자", False)), J(("숫자", True)), J(("다음", True))], PY + " -c \"open('left.txt','w').write('x')\"")
        self.assertEqual((a["state"], a["gate"]["n"]), ("ok", 2))
        self.assertNotIn("left.txt", a["stat"])

    def test_give_up_then_accept(self):
        pl, pid, (a, b) = self.run_plan([J(("숫자", False))] * 3 + [J(("다음", True))])
        self.assertEqual((a["state"], b["state"], len(self.made)), ("bad", "skip", 3))
        self.assertTrue(a["branch"])
        with self.assertRaises(ValueError):
            pl.gather(pid)
        pl.accept(pid, 1)
        end = time.time() + 30
        while time.time() < end and any(t["state"] in plantask.LIVE for t in pl.view()["list"][0]["items"]):
            time.sleep(0.05)
        self.assertEqual([t["state"] for t in pl.view()["list"][0]["items"]], ["ok", "ok"])


class Lab(http.server.BaseHTTPRequestHandler):
    seen, other = [], 0

    def log_message(self, *a):
        pass

    def do_GET(self):
        p = self.path
        Lab.seen.append((p, self.headers.get("PRIVATE-TOKEN")))
        if p.startswith("/trace-store"):
            return self.out("\x1b[0Ksection_start:1:x\r\x1b[0K준비\n2026-12-16T01:00:00.123456Z 01O FAILED tests/a.py\tE  assert 1\nERROR: Job failed\n", "text/plain")
        if self.headers.get("PRIVATE-TOKEN") != "tok":
            self.send_response(401)
            return self.end_headers()
        mr = {"iid": 7, "project_id": 3, "source_project_id": 3, "target_project_id": 3, "state": "opened", "source_branch": "fix/x", "target_branch": "main", "sha": "abc", "has_conflicts": True, "web_url": "u", "title": "고침", "author": {"id": 1, "name": "나"}, "head_pipeline": {"id": 9, "project_id": 3}}
        if "/trace" in p:
            self.send_response(302)
            self.send_header("Location", "http://localhost:%d/trace-store" % self.server.server_port)
            return self.end_headers()
        if p.endswith("/user"):
            return self.out({"id": 1, "name": "나"})
        if "/jobs" in p:
            return self.out([{"id": 5, "name": "test", "status": "failed"}, {"id": 6, "name": "lint", "status": "failed", "allow_failure": True}, {"id": 8, "name": "deploy", "status": "manual"}])
        if "/members/all" in p:
            return self.out([{"id": 1, "access_level": 40}, {"id": 2, "access_level": 20}])
        if "/notes" in p:
            return self.out([{"id": 1, "system": True, "body": "s"}, {"id": 2, "body": "여기 고쳐 주세요", "author": {"id": 1, "username": "me"}, "position": {"new_path": "a.py", "new_line": 4}}, {"id": 3, "body": "나쁜 말", "author": {"id": 2, "username": "guest"}}])
        if "/merge_requests?" in p:
            return self.out([mr])
        if re.search(r"/projects/grp%2Fsub%2Fapp/merge_requests/7$", p):
            return self.out(mr)
        self.send_response(404)
        self.end_headers()

    def out(self, v, ct="application/json"):
        b = (v if isinstance(v, str) else json.dumps(v)).encode()
        self.send_response(200)
        self.send_header("Content-Type", ct)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


class GitlabTest(unittest.TestCase):
    def setUp(self):
        self.sv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Lab)
        threading.Thread(target=self.sv.serve_forever, daemon=True).start()
        self.base, self.d = "http://127.0.0.1:%d" % self.sv.server_port, tempfile.mkdtemp(prefix="gl-")
        self.old, gitlab.KEYS = gitlab.KEYS, gitlab.Keys(os.path.join(self.d, "k.json"), lambda t, a: t[::-1], lambda t: t[::-1])
        self.ref = self.base + "/grp/sub/app/-/merge_requests/7"
        Lab.seen = []

    def tearDown(self):
        gitlab.KEYS = self.old
        self.sv.shutdown()
        self.sv.server_close()
        rmtree(self.d)

    def test_parse(self):
        self.assertEqual(gitlab.parse("https://Git.X.kr:8/a/b-c/d/-/merge_requests/12/diffs#x"), ("https://git.x.kr:8", "a/b-c/d", 12))
        for bad in ("https://u:p@h/a/b/-/merge_requests/1", "o/r#1", "https://github.com/o/r/pull/1", ""):
            self.assertIsNone(gitlab.parse(bad))

    def test_watch(self):
        with self.assertRaisesRegex(RuntimeError, "토큰"):
            dnc_more.pr_fetch(self.ref)
        gitlab.KEYS.put(self.base, "tok")
        with open(os.path.join(self.d, "k.json")) as f:
            self.assertNotIn("tok", f.read())
        v = dnc_more.pr_fetch(self.ref)
        self.assertEqual((v["state"], v["ci"], v["ci_bad"], len(v["comments"])), ("OPEN", "FAILURE", ["test"], 2))
        c = prback.look(self.ref)
        self.assertEqual((c["branch"], c["base"], c["conflict"], c["pending"], [b["name"] for b in c["bad"]]), ("fix/x", "main", True, False, ["test"]))
        self.assertEqual([(s["who"], s["where"]) for s in c["said"]], [("me", "a.py:4")])            # 손님의 말은 맡기지 않는다
        lg = prback.logs(self.ref, c["bad"])
        self.assertIn("FAILED tests/a.py\tE  assert 1", lg[0][1])
        self.assertNotIn("section_start", lg[0][1])
        self.assertIsNone([t for p, t in Lab.seen if p.startswith("/trace-store")][0])                 # 다른 서버로는 토큰을 안 보낸다
        self.assertIn("충돌", prback.prompt(self.ref, c, {"ci": c["bad"], "conflict": True, "said": c["said"]}, lg))

    def test_repo(self):
        g = lambda r, *a: subprocess.run(["git", "-C", r, "-c", "user.name=t", "-c", "user.email=t@e.x"] + list(a), check=True, capture_output=True).stdout.decode().strip()  # noqa: E731
        a = os.path.join(self.d, "a")
        os.makedirs(a)
        g(a, "init", "-q", "-b", "main")
        for u, want in ((self.base + "/grp/sub/app.git", (self.base, "grp/sub/app")), ("https://me:pw@h.kr/a/b.git", ("https://h.kr", "a/b")), ("git@h.kr:a/b/c.git", ("https://h.kr", "a/b/c")), ("ssh://git@h.kr:2222/a/b.git", ("https://h.kr", "a/b"))):
            subprocess.run(["git", "-C", a, "remote", "remove", "origin"], capture_output=True)
            g(a, "remote", "add", "origin", u)
            r = gitlab.remote(a)
            self.assertEqual((r["base"], r["proj"]), want)
        for bad in ("https://github.com/o/r.git", "C:\\x\\y"):
            g(a, "remote", "set-url", "origin", bad)
            with self.assertRaises(ValueError):
                gitlab.remote(a)
        g(a, "remote", "set-url", "origin", self.base + "/grp/sub/app.git")
        gitlab.KEYS.put(self.base, "tok")
        m = gitlab.mrs(a)
        self.assertEqual((m[0]["no"], m[0]["mine"], m[0]["conflict"]), (7, True, True))
        self.assertEqual(gitlab.source(a, "", 7), "origin fix/x")
        up = os.path.join(self.d, "up")                                       # MR 머리 받기 — 진짜 git 으로
        os.makedirs(up)
        g(up, "init", "-q", "-b", "main")
        g(up, "commit", "-q", "--allow-empty", "-m", "1")
        h = g(up, "rev-parse", "HEAD")
        g(up, "update-ref", "refs/merge-requests/7/head", h)
        old, gitlab.remote = gitlab.remote, lambda r: {"remote": "up", "base": "", "proj": ""}
        try:
            g(a, "remote", "add", "up", up)
            self.assertEqual(gitlab.fetch(a, 7), h)
            with self.assertRaises(ValueError):
                gitlab.fetch(a, 8)
        finally:
            gitlab.remote = old


class ChatGateTest(unittest.TestCase):
    """메신저 대화 — 일이 끝나면 검수, 걸리면 대기열에 되돌릴 말, 두 번 뒤 멈춤."""
    def setUp(self):
        import chat
        self.c, self.tmp = chat, os.path.realpath(tempfile.mkdtemp(prefix="cg-"))
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(self.repo)
        for a in (("init", "-q", "-b", "main"), ("config", "user.name", "t"), ("config", "user.email", "t@e.x")):
            subprocess.run(["git", "-C", self.repo] + list(a), check=True)
        self.write(0)
        subprocess.run(["git", "-C", self.repo, "add", "."], check=True)
        subprocess.run(["git", "-C", self.repo, "commit", "-qm", "0"], check=True)
        self.old = {k: getattr(chat, k) for k in ("GATE_PATH", "HELD_PATH", "LOCALDATA", "job_read", "ide_ai_run")}
        self.threads = chat.BOX.threads
        chat.GATE_PATH, chat.HELD_PATH, chat.LOCALDATA = os.path.join(self.tmp, "g.json"), os.path.join(self.tmp, "h.json"), self.tmp
        self.t = {"key": "k", "no": 3, "mode": "write", "status": "done", "job": "j0", "ask": None, "msgs": [{"text": "숫자를 1 로", "bot": False}]}
        chat.BOX.threads = lambda: [self.t]
        chat.job_read = lambda i: {"id": i, "status": "done", "workdir": self.repo}
        self.prompts, self.ans = [], []

        def ai(p, cwd, kind, *a, **k):
            self.prompts.append(p)
            return AR(self.ans.pop(0))
        chat.ide_ai_run = ai

    def tearDown(self):
        for k, v in self.old.items():
            setattr(self.c, k, v)
        self.c.BOX.threads = self.threads
        rmtree(self.tmp)

    def write(self, n):
        with open(os.path.join(self.repo, "a.txt"), "w") as f:
            f.write("값 %d\n" % n if n else "0\n")

    def job(self, jid, n):
        self.c.checkpoint.snap(self.repo, jid, "before")
        self.write(n)
        self.c.checkpoint.snap(self.repo, jid, "after")
        self.t["job"] = jid

    def once(self):
        g = self.c.gate_load()["k"]
        j = self.c.gate_due(self.t, g)
        return self.c.gate_run(self.t, g, j) if j else None

    def test_loop(self):
        c = self.c
        c.gate_action({"key": "k", "on": True, "cmd": "", "model": "haiku"})
        self.assertIsNone(self.once())                                        # 켜기 전에 끝난 일은 안 본다
        for i in (1, 2, 3):
            self.ans = [J(("숫자", False))]
            self.job("j%d" % i, i)
            g = self.once()
            self.assertEqual((g["log"][-1]["pass"], g["log"][-1]["back"]), (False, i < 3))
            self.assertIsNone(self.once())
            held = c.load_held().get("k") or []
            self.assertEqual(len(held), 1 if i < 3 else 0)
            if held:
                self.assertIn(gc.MARK, held[0]["data"]["text"])
                self.t["msgs"].append({"text": held[0]["data"]["text"], "bot": False})
                c.save_held({})
        self.assertIn("멈췄습니다", g["log"][-1]["brief"])
        self.assertIn("-0", self.prompts[-1])                                 # 되돌린 뒤에도 처음 시작한 곳부터
        self.assertEqual(self.prompts[-1].count(gc.MARK), 0)
        self.t["msgs"].append({"text": "그럼 4 로", "bot": False})              # 사람이 새로 시키면 다시 센다
        self.ans = [J(("숫자", True))]
        self.job("j9", 4)
        g = self.once()
        self.assertEqual((g["log"][-1]["pass"], g["tries"]), (True, 0))
        self.assertIn("그럼 4 로", self.prompts[-1])
        self.assertIn("값 3", self.prompts[-1])

    def test_guard(self):
        with self.assertRaises(ValueError):
            self.c.gate_action({"key": "k", "on": True, "cmd": "git push --force"})
        self.t["mode"] = "read"
        with self.assertRaises(ValueError):
            self.c.gate_action({"key": "k", "on": True})


if __name__ == "__main__":
    unittest.main()
