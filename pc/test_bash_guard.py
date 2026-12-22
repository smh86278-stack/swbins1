# -*- coding: utf-8 -*-
"""명령 안전장치 훅(bash-guard.js) — node 로 진짜 훅을 돌려 본다. node 가 없으면 건너뛴다.

    python -m unittest test_bash_guard
"""
import base64
import json
import os
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
GUARD = os.path.join(HERE, "bash-guard.js")
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "node 가 없다")
class BashGuard(unittest.TestCase):
    def run_guard(self, payload, *args):
        p = subprocess.run([NODE, GUARD, *args], input=payload, capture_output=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        out = p.stdout.decode("utf-8").strip()
        return json.loads(out)["hookSpecificOutput"]["permissionDecision"] if out else "allow"

    def cmd(self, c):
        return self.run_guard(json.dumps({"tool_name": "Bash", "tool_input": {"command": c}}).encode("utf-8"))

    def test_read_commands_pass(self):
        for c in ("git log -5 --oneline", "rtk git status", "git diff HEAD~1", "git show abc123 --stat",
                  "git --no-pager log -3", "git log --format=%H -n 3", "git show HEAD:README.md"):
            self.assertEqual(self.cmd(c), "allow", c)

    def test_write_or_exec_blocked(self):
        """2026-10-19 보안 점검 — git log --output 으로 .git/config 를 써서 fsmonitor 명령을 돌릴 수 있었다."""
        for c in ("git log -1 --format=x --output=.git/config", "git -c core.fsmonitor=calc status",
                  "git diff --no-index a b", "git diff --ext-diff", "git log --textconv", "git -C ../other log",
                  "git log && del x", "git log > out.txt", "git log $(whoami)", "git status; calc", "git log | tee x",
                  "git log\ncalc"):
            self.assertEqual(self.cmd(c), "deny", c)

    def strict(self, c, path):
        return self.run_guard(json.dumps({"tool_name": "Bash", "tool_input": {"command": c}}).encode("utf-8"), path)

    def test_away_allowlist(self):
        """2026-12-22 — Jira 자리비움 잡은 목록에 있는 git 조회 명령만."""
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "a.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(["git log", "git show", "git -C app/api", "python"], f)
            for c in ("git log -5 --oneline", 'git -C app/api log origin/main --grep=x --format="%h %s" -n 20',
                      "rtk git -C app/api show abc123 --stat", "git -C app/api --no-pager diff HEAD~1"):
                self.assertEqual(self.strict(c, path), "allow", c)
            for c in ("curl http://x", "rtk read C:/a.txt", "rtk proxy git log", "cat a", "git push", "git -C app/api push",
                      "git -C app/api -c core.pager=calc log", "git -C app/apix log", "git -C app/api/../../x log", "git -C ../x log",
                      "git -C app/api log --output=x", "git -C app/api log | tee x", "git -C app/api show HEAD:.env",
                      "git log && calc", "git logx", "python x.py", ""):
                self.assertEqual(self.strict(c, path), "deny", c)
            self.assertEqual(self.strict("git log", os.path.join(d, "none.json")), "deny")      # 목록을 못 읽으면 막는다
            self.assertEqual(self.run_guard(json.dumps({"tool_name": "Read", "tool_input": {"file_path": "a.md"}}).encode(), path), "allow")

    def test_job_tools_are_the_ceiling(self):
        """2026-12-22 — 읽기 지시에서 작업 폴더 설정·스킬이 더 열어 둔 명령·쓰기 도구·MCP 가 됐다. 그 작업의 도구 목록 밖은 막는다."""
        def run(name, inp, extra=()):
            tools = ["Read", "Glob", "Grep", "Bash(git log:*)", "Bash(rtk git log:*)", "Bash(git status:*)", "mcp__hub"] + list(extra)
            arg = "tools:" + base64.b64encode(json.dumps(tools, ensure_ascii=False).encode("utf-8")).decode("ascii")
            return self.run_guard(json.dumps({"tool_name": name, "tool_input": inp}).encode("utf-8"), arg)
        for c in ("git log -3 --oneline", "rtk git log", "git  status --short", "git blame a.py", "git ls-files", "pwd"):
            self.assertEqual(run("Bash", {"command": c}), "allow", c)
        for c in ("curl http://x", "rtk read secrets.json", "rtk proxy git log", "cat a", "node -e 1", "git logx", "git push", "git blame a; calc",
                  "git log --output=x", "git log | sh", "MSYS=1 git log", "pwd; calc", ""):
            self.assertEqual(run("Bash", {"command": c}), "deny", c)
        ok = ["Bash(npm test)", "Bash(npm run *)", "Edit"]                      # 사람이 허락해 더해진 규칙
        for c, want in (("npm test", "allow"), ("rtk npm test", "allow"), ("npm test x", "deny"), ("npm run a", "allow"), ("npm runx", "deny"),
                        ("npm run a && calc", "deny")):
            self.assertEqual(run("Bash", {"command": c}, ok), want, c)
        self.assertEqual(run("Edit", {"file_path": "a"}, ok), "allow")
        for t in ("Write", "Edit", "PowerShell", "WebFetch", "mcp__playwright__browser_run_code_unsafe", "mcp__hubx__a"):
            self.assertEqual(run(t, {}), "deny", t)
        self.assertEqual(run("mcp__hub__list", {}), "allow")
        self.assertEqual(run("Read", {"file_path": "a.md"}), "allow")
        self.assertEqual(run("Read", {"file_path": ".env"}), "deny")
        p = json.dumps({"tool_name": "Bash", "tool_input": {"command": "git log"}}).encode()
        for broken in ("tools:", "tools:!!", "tools:e30="):                     # 목록을 못 읽으면 막는다
            self.assertEqual(self.run_guard(p, broken), "deny", broken)

    def tool(self, name, **inp):
        return self.run_guard(json.dumps({"tool_name": name, "tool_input": inp}).encode("utf-8"))

    def test_plain_reads_pass(self):
        for p in (r"C:\work\README.md", r"C:\work\services.json", "src/app.py",
                  r"C:\work\tools\ca-bundle.pem", r"C:\Users\me\Downloads\report.xlsx"):
            self.assertEqual(self.tool("Read", file_path=p), "allow", p)
        self.assertEqual(self.tool("Grep", pattern="TODO", path=r"C:\work\tools"), "allow")
        self.assertEqual(self.tool("Glob", pattern="**/*.py"), "allow")

    def test_secret_reads_blocked(self):
        """2026-10-28 — 10-19 점검의 남은 낮은 항목: Read 에 경로 제한이 없어 비밀 파일을 읽어 답장에 실을 수 있었다."""
        for p in (r"C:\work\inbox\mail.local.json", r"C:\work\.keys\app.local.key",
                  r"C:\Users\me\.ssh\id_ed25519", r"C:\Users\me\.claude\.credentials.json",
                  r"C:\Users\me\AppData\Local\Google\Chrome\User Data\Default\Login Data",
                  r"C:\Users\me\AppData\Local\DnC\pw-profile\Profile 1\Cookies",
                  r"C:\work\data.local\otp\creds.json",
                  r"C:\work\tools\macro-hub\secrets.local.json", "/Users/me/.aws/credentials", ".env",
                  r"C:\Users\me\.config\corp\db.env", r"C:\Users\me\.config\corp\key.json", "~/.config/a", ".qa/mcp.env"):
            self.assertEqual(self.tool("Read", file_path=p), "deny", p)
        self.assertEqual(self.tool("Grep", pattern="password", path=r"C:\Users\me\.ssh"), "deny")
        self.assertEqual(self.tool("Glob", pattern=r"C:/Users/me/.ssh/*"), "deny")

    def test_too_wide_search_blocked(self):
        for p in ("C:\\", r"C:\Users\me", r"C:\Users\me\AppData\Roaming", "/Users/me"):
            self.assertEqual(self.tool("Grep", pattern="password", path=p), "deny", p)
        self.assertEqual(self.tool("Glob", pattern=r"C:\Users\me\**\*.json"), "deny")

    def test_other_tools_and_broken_input(self):
        self.assertEqual(self.run_guard(json.dumps({"tool_name": "Read", "tool_input": {}}).encode()), "allow")
        self.assertEqual(self.run_guard(b"not json"), "deny")          # fail-closed
        self.assertEqual(self.run_guard(b"null"), "deny")


if __name__ == "__main__":
    unittest.main()
