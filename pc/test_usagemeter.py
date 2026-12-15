"""작업대 Claude 사용량 미터(usagemeter) 시험. python -m unittest test_usagemeter"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import term  # noqa: E402
import usagemeter as um  # noqa: E402


class UsageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="um-")
        self.p = os.path.join(self.tmp, "l.json")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_put_view(self):
        t, r = 1_800_000_000, 1_800_000_000 + 3 * 3600
        self.assertEqual(um.from_event({"unifiedWindows": {"five_hour": {"utilization": 0.37, "resetsAt": r}, "x": {}}}), {"five_hour": (37.0, r)})
        um.put({"five_hour": (20, r)}, self.p, t)
        um.put({"five_hour": (50, r)}, self.p, t + 3600)
        self.assertFalse(um.put({"five_hour": (30, r)}, self.p, t + 3601))          # 다른 세션의 늦은 옛 값
        w = um.view(self.p, t + 3600)["wins"][0]
        self.assertEqual((w["pct"], w["rate"], w["full"]), (50, 30.0, t + 3600 + 6000))   # 시간당 30% → 100분 뒤 다 참(풀리기 전)
        self.assertEqual(um.view(self.p, r + 10)["wins"][0]["pct"], 0)              # 창이 지남
        um.put({"five_hour": (3, r + 18000)}, self.p, r + 60)
        self.assertEqual(um.view(self.p, r + 60)["wins"][0]["pct"], 3)

    def test_statusline_wrap(self):
        cfg = os.path.join(self.tmp, "cfg")
        os.makedirs(cfg)
        raw = json.dumps({"model": {"display_name": "Opus"}, "context_window": {"used_percentage": 12},
                          "rate_limits": {"five_hour": {"used_percentage": 41.2, "resets_at": 1_900_000_000}}}).encode()
        env = dict(os.environ, CLAUDE_CONFIG_DIR=cfg)

        def run():
            return subprocess.run([sys.executable, term.__file__, "--term-hook", self.p, "status"], input=raw, capture_output=True, env=env).stdout.decode("utf-8")
        self.assertEqual(run(), "Opus · 대화 12% · 5시간 41%")
        self.assertEqual(um.view(self.p, 1_899_990_000)["wins"][0]["pct"], 41.2)
        with open(os.path.join(cfg, "settings.json"), "w") as f:
            json.dump({"statusLine": {"type": "command", "command": "echo mine"}}, f)
        self.assertEqual(run().strip(), "mine")                                    # 사용자의 상태 줄은 그대로


if __name__ == "__main__":
    unittest.main()
