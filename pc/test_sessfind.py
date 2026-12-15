"""Claude Code 세션 본문 찾기(sessfind) 시험 — python -m unittest test_sessfind"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sessfind  # noqa: E402

SID1 = "11111111-aaaa-bbbb-cccc-000000000001"
SID2 = "22222222-aaaa-bbbb-cccc-000000000002"


def ev(typ, content, ts="2026-12-10T01:00:00.000Z", **kw):
    d = {"type": typ, "timestamp": ts, "cwd": "C:\\work\\mall-api", "gitBranch": "feat/cafe24",
         "message": {"role": typ, "content": content}}
    d.update(kw)
    return json.dumps(d, ensure_ascii=False)


class SessFindTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="sf-")
        self.root = os.path.join(self.tmp, "projects")
        self.dir = os.path.join(self.root, "C--work-mall-api")
        os.makedirs(self.dir)
        self.cache = os.path.join(self.tmp, "data", "sessfind.json.gz")
        self.write(SID1, [
            ev("user", "카페24 주문 수집에서 토큰 만료 오류가 나요"),
            ev("user", "<command-name>/clear</command-name>"),
            ev("assistant", [{"type": "text", "text": "refresh_token 으로 다시 받도록 고치겠습니다."},
                             {"type": "tool_use", "name": "Bash", "input": {"command": "php artisan cafe24:orders --dry"}}]),
            ev("user", [{"type": "tool_result", "content": "엄청 긴 결과 토큰만료"}]),
            ev("assistant", [{"type": "text", "text": "옆 에이전트 말"}], isSidechain=True),
        ])
        self.write(SID2, [
            ev("user", "네이버 상품 등록 API 문서 정리", ts="2026-01-01T00:00:00.000Z"),
            ev("assistant", [{"type": "text", "text": "정리했습니다. order_no 필드가 있습니다."}], ts="2026-01-01T00:01:00.000Z"),
        ])
        self.write("agent-abc12345", [ev("user", "카페24 하위 에이전트")])

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, sid, lines, mode="w"):
        with open(os.path.join(self.dir, sid + ".jsonl"), mode, encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

    def ix(self):
        x = sessfind.Index(self.root, self.cache)
        x.refresh()
        return x

    def test_words_all_in_session(self):
        r = self.ix().search("카페24 refresh_token")
        self.assertEqual([s["id"] for s in r["list"]], [SID1])
        s = r["list"][0]
        self.assertEqual(s["folder"], "mall-api")
        self.assertEqual(s["branch"], "feat/cafe24")
        self.assertTrue(s["first"].startswith("카페24"))
        self.assertEqual(s["hits"], 2)
        self.assertTrue(s["snips"][0]["marks"])
        self.assertEqual(r["sessions"], 2)                        # agent- 는 뺀다

    def test_skips_tool_results_sidechain_commands(self):
        x = self.ix()
        self.assertEqual(x.search("토큰만료")["total"], 0)       # 도구 결과(tool_result)는 색인 안 함
        self.assertEqual(x.search("옆 에이전트")["total"], 0)
        self.assertEqual(x.search("/clear")["total"], 0)
        self.assertEqual(x.search("artisan", role="t")["total"], 1)   # 도구 호출의 명령은 들어간다
        self.assertEqual(x.search("artisan", role="u")["total"], 0)

    def test_regex_days_folder(self):
        x = self.ix()
        self.assertEqual(x.search(r"order_?no", regex=True)["list"][0]["id"], SID2)
        with self.assertRaises(ValueError):
            x.search("(", regex=True)
        old = x.search("정리")
        self.assertEqual(old["total"], 1)
        self.assertEqual(x.search("정리", days=7)["total"], 0)     # 1월 기록은 7일 안이 아니다
        self.assertEqual(x.search("정리", folder="other")["total"], 0)

    def test_append_reads_only_new_part_and_cache(self):
        x = self.ix()
        off = next(e for e in x.files.values() if e["sid"] == SID1)["off"]
        time.sleep(0.01)
        self.write(SID1, [ev("assistant", [{"type": "text", "text": "새로 붙은 말 지라티켓"}])], mode="a")
        os.utime(os.path.join(self.dir, SID1 + ".jsonl"), None)
        self.assertEqual(x.refresh(), 1)
        e = next(e for e in x.files.values() if e["sid"] == SID1)
        self.assertGreater(e["off"], off)
        self.assertEqual(x.search("지라티켓")["total"], 1)
        self.assertEqual(x.search("카페24")["total"], 1)           # 앞부분도 그대로
        x._save()
        y = sessfind.Index(self.root, self.cache)                 # 남긴 색인으로 바로 찾는다
        self.assertEqual(y.search("지라티켓")["total"], 1)
        self.assertEqual(y.refresh(), 0)

    def test_partial_last_line_waits(self):
        p = os.path.join(self.dir, SID2 + ".jsonl")
        with open(p, "a", encoding="utf-8") as f:
            f.write(ev("user", "반쯤 쓴 줄 물고기"))               # 줄바꿈 없음 — 쓰는 중
        x = self.ix()
        self.assertEqual(x.search("물고기")["total"], 0)
        with open(p, "a", encoding="utf-8") as f:
            f.write("\n")
        x.refresh()
        self.assertEqual(x.search("물고기")["total"], 1)

    def test_view_and_removed(self):
        x = self.ix()
        v = x.view(SID1, 1)
        self.assertEqual(v["total"], 3)
        self.assertEqual([m["role"] for m in v["msgs"]], ["u", "a", "t"])
        self.assertEqual(v["at"], 1)
        with self.assertRaises(ValueError):
            x.view("../x")
        os.remove(os.path.join(self.dir, SID2 + ".jsonl"))
        x.refresh()
        self.assertEqual(x.search("네이버")["total"], 0)


if __name__ == "__main__":
    unittest.main()
