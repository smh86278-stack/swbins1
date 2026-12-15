"""작업대 스펙 3단 문서(specdoc) 시험 — python -m unittest test_specdoc"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import specdoc as sd  # noqa: E402

TASKS = """# 할 일 — 검색
- [ ] 1. 조회 넣기
  - 파일: src/A.php
  - 확인: 시험
```
- [ ] 코드 안
```
- [x] 2. **화면 고치기**
## 메모
- 그냥 목록
"""


class SpecTest(unittest.TestCase):
    def test_parse(self):
        ts = sd.parse_tasks(TASKS)
        self.assertEqual([(t["n"], t["title"], t["done"]) for t in ts], [(1, "조회 넣기", False), (2, "화면 고치기", True)])
        self.assertIn("src/A.php", ts[0]["detail"])
        self.assertEqual([t["title"] for t in sd.parse_tasks("계획\n1. 하나\n   자세히\n2. 둘\n")], ["하나", "둘"])

    def test_flow(self):
        with tempfile.TemporaryDirectory() as r:
            n = sd.new(r, "주문 검색", "이름으로 찾기")
            with self.assertRaises(ValueError):
                sd.new(r, "주문 검색", "x")
            for bad in ("../x", "", "a/b"):
                with self.assertRaises(ValueError):
                    sd.folder(r, bad)
            with self.assertRaises(ValueError):
                sd.prompt(r, n, "design")                          # 요구를 확인하기 전
            _p, was, bef = sd.prompt(r, n, "requirements")
            sd.put(r, n, "requirements", "네, 씁니다.\n\n# 요구 — 주문 검색\nR1", was, bef)
            f = os.path.join(r, ".claude", "specs", n, "requirements.md")
            self.assertTrue(sd.read(f).startswith("# 요구"))
            with self.assertRaises(ValueError):                    # 쓰는 사이 바뀐 파일은 안 덮는다
                sd.put(r, n, "requirements", "# 다른 것", was, bef)
            self.assertIn("R1", sd.read(f))
            sd.approve(r, n, "requirements")
            p, was, bef = sd.prompt(r, n, "design")
            self.assertIn("R1", p)
            sd.put(r, n, "design", "# 설계\nA", was, bef)
            sd.approve(r, n, "design")
            _p, was, bef = sd.prompt(r, n, "tasks")
            sd.put(r, n, "tasks", "```markdown\n" + TASKS.replace("```\n- [ ] 코드 안\n```\n", "") + "```", was, bef)
            sd.approve(r, n, "tasks")
            sd.tick(r, n, 1, True)
            s = sd.one(r, n)
            self.assertTrue(s["tasks"][0]["done"] and s["stages"][2]["ok"])
            self.assertIn("조회 넣기", sd.task_prompt(r, n, 1))
            sd.write(f, "# 요구 바뀜\n")
            s = sd.one(r, n)["stages"]
            self.assertTrue(s[0]["changed"] and s[1]["stale"] and s[2]["stale"] and not s[1]["can"])
            self.assertEqual(len(sd.view(r)), 1)


if __name__ == "__main__":
    unittest.main()
