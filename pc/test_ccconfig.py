"""작업대 Claude Code 설정(ccconfig) 시험 — 가짜 설정 폴더 · 가짜 claude. python -m unittest test_ccconfig"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ccconfig as cc  # noqa: E402


class CcConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ccc-")
        self.cfg = os.path.join(self.tmp, "cfg")
        self.root = os.path.join(self.tmp, "proj")
        os.makedirs(os.path.join(self.cfg, "agents"))
        os.makedirs(os.path.join(self.root, ".claude"))
        self.old = os.environ.get("CLAUDE_CONFIG_DIR")
        os.environ["CLAUDE_CONFIG_DIR"] = self.cfg
        with open(os.path.join(self.cfg, "settings.json"), "w", encoding="utf-8") as f:
            json.dump({"model": "opus", "env": {"SECRET": "x"}, "permissions": {"allow": ["Bash(git status)"]},
                       "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "guard.py", "timeout": 5}]}]}}, f)
        with open(os.path.join(self.cfg, ".claude.json"), "w", encoding="utf-8") as f:
            json.dump({"mcpServers": {"hub": {"command": "python", "args": ["mcp.py"], "env": {"TOKEN": "secret"}}},
                       "projects": {self.root.replace("\\", "/"): {"mcpServers": {"db": {"type": "http", "url": "http://x/mcp", "headers": {"Authorization": "Bearer s"}}}}}}, f)
        with open(os.path.join(self.root, ".mcp.json"), "w", encoding="utf-8") as f:
            json.dump({"mcpServers": {"team": {"command": "node", "args": ["s.js"]}}}, f)
        with open(os.path.join(self.cfg, "agents", "rev.md"), "w", encoding="utf-8") as f:
            f.write("---\nname: reviewer\ndescription: 코드 리뷰\ntools: Read, Grep\n---\n본문\n")

    def tearDown(self):
        if self.old is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self.old
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_overview_hides_secrets(self):
        o = cc.overview(self.root)
        u = o["settings"][0]
        self.assertEqual((u["scope"], u["model"], u["env"], u["allow"]), ("user", "opus", ["SECRET"], ["Bash(git status)"]))
        self.assertEqual(u["hooks"][0]["command"], "guard.py")
        self.assertEqual({(m["name"], m["scope"], m["type"]) for m in o["mcp"]}, {("hub", "user", "stdio"), ("db", "local", "http"), ("team", "project", "stdio")})
        dump = json.dumps(o)
        self.assertNotIn("secret", dump.replace("SECRET", ""))          # env·헤더 값은 안 보냄
        self.assertEqual(o["agents"][0]["name"], "reviewer")

    def test_hooks_add_remove(self):
        cc.hook_add(self.root, "project", "Stop", "", "echo done", 30)
        cc.hook_add(self.root, "user", "PreToolUse", "Bash", "second.py")
        o = cc.overview(self.root)
        u = [h for h in o["settings"][0]["hooks"]]
        self.assertEqual([(h["i"], h["j"], h["command"]) for h in u], [(0, 0, "guard.py"), (0, 1, "second.py")])   # 같은 matcher 묶음에 붙음
        self.assertTrue(os.path.isfile(os.path.join(self.cfg, "settings.json.dnc-bak")))
        with open(os.path.join(self.cfg, "settings.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["model"], "opus")                 # 다른 설정은 그대로
        p = o["settings"][1]["hooks"][0]
        self.assertEqual((p["event"], p["timeout"]), ("Stop", 30))
        with self.assertRaises(ValueError):
            cc.hook_remove(self.root, "user", "PreToolUse", 0, 0, "다른 명령")   # 그사이 바뀜
        cc.hook_remove(self.root, "project", "Stop", 0, 0, "echo done")
        with open(os.path.join(self.root, ".claude", "settings.json"), encoding="utf-8") as f:
            self.assertNotIn("hooks", json.load(f))
        with self.assertRaises(ValueError):
            cc.hook_add(self.root, "user", "bad event", "", "x")

    def test_agents(self):
        cc.act(self.root, {"act": "agent_new", "scope": "project", "name": "php-fixer", "description": "PHP 고치기", "tools": "Read, Edit"})
        o = cc.overview(self.root)
        a = [x for x in o["agents"] if x["scope"] == "project"][0]
        self.assertEqual((a["name"], a["tools"]), ("php-fixer", "Read, Edit"))
        with self.assertRaises(ValueError):
            cc.act(self.root, {"act": "agent_new", "scope": "project", "name": "php-fixer", "description": "x"})
        with self.assertRaises(ValueError):
            cc.agent_get(self.root, "user", "../settings.json")
        with self.assertRaises(ValueError):
            cc.agent_save(self.root, "user", "rev.md", "앞머리 없음")
        cc.agent_save(self.root, "user", "rev.md", "---\nname: reviewer\ndescription: 바꿈\n---\n")
        self.assertIn("바꿈", cc.agent_get(self.root, "user", "rev.md")["text"])

    def test_mcp_via_fake_claude(self):
        calls = []

        def fake(args, root, timeout=90):
            calls.append(args)
            if args[1] == "get":
                return 0, "hub:\n  Scope: User config\n  Status: ✔ Connected\n  Type: stdio"
            return 0, "Added"
        old = cc._claude
        cc._claude = fake
        try:
            self.assertTrue(cc.mcp_test(self.root, "hub")["ok"])
            cc.mcp_add(self.root, "local", "my-db", "stdio", "node", ["srv.js", "--port", "1"], {"API_KEY": "k"})
            self.assertEqual(calls[-1], ["mcp", "add", "-s", "local", "-e", "API_KEY=k", "my-db", "--", "node", "srv.js", "--port", "1"])
            cc.mcp_add(self.root, "user", "remote", "http", "https://e.x/mcp", headers={"X-Key": "v"})
            self.assertEqual(calls[-1], ["mcp", "add", "-s", "user", "-t", "http", "remote", "https://e.x/mcp", "-H", "X-Key: v"])
            for bad in (("user", "a b", "stdio", "x"), ("nope", "a", "stdio", "x"), ("user", "a", "http", "ftp://x")):
                with self.assertRaises(ValueError):
                    cc.mcp_add(self.root, *bad)
            cc.mcp_remove(self.root, "project", "team")
            self.assertEqual(calls[-1], ["mcp", "remove", "team", "-s", "project"])
        finally:
            cc._claude = old


if __name__ == "__main__":
    unittest.main()
