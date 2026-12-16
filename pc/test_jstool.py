"""jstool — JS·TS 정리·ESLint·시험 (진짜 도구는 안 부르고 고르기·읽기만)."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ide  # noqa: E402
import jstool  # noqa: E402


class JsTool(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.r = t.name

    def put(self, p, s=""):
        q = os.path.join(self.r, *p.split("/"))
        os.makedirs(os.path.dirname(q), exist_ok=True)
        with open(q, "w", encoding="utf-8") as f:
            f.write(s if isinstance(s, str) else json.dumps(s))

    def mod(self, at, pkg, cmd):
        self.put(at + "node_modules/" + pkg + "/package.json", {"bin": {cmd: "cli.js"}})
        self.put(at + "node_modules/" + pkg + "/cli.js")

    def test_fmt_picks_project_tool(self):
        self.mod("", "prettier", "prettier")
        self.assertEqual(jstool.fmt(self.r, "src/a.ts", "x")["tool"], "")        # 딸려 온 것만으로는 안 쓴다
        self.put("package.json", {"devDependencies": {"prettier": "3"}})
        done = mock.Mock(returncode=0, stdout="가;\r\n".encode(), stderr=b"")
        with mock.patch.object(jstool, "_run", return_value=done) as run:
            v = jstool.fmt(self.r, "src/a.ts", "가")
        self.assertEqual((v["tool"], v["text"], v["same"]), ("Prettier", "가;\n", False))
        self.assertIn("--stdin-filepath", run.call_args[0][1])
        self.put("biome.json", "{}")
        self.mod("", "@biomejs/biome", "biome")
        with mock.patch.object(jstool, "_run", return_value=done):
            self.assertEqual(jstool.fmt(self.r, "src/a.ts", "가")["tool"], "Biome")
        bad = mock.Mock(returncode=2, stdout=b"", stderr=b"[error] a.ts: SyntaxError: ';' expected. (3:4)")
        os.remove(os.path.join(self.r, "biome.json"))
        with mock.patch.object(jstool, "_run", return_value=bad), self.assertRaisesRegex(ValueError, "줄 3"):
            jstool.fmt(self.r, "src/a.ts", "가")

    def test_lint(self):
        self.put("eslint.config.mjs")
        self.assertEqual(jstool.lint_at(self.r, "a.js"), {"ok": False, "conf": True})
        self.mod("", "eslint", "eslint")
        self.assertTrue(jstool.lint_at(self.r, "a.js")["ok"])
        ms = [{"ruleId": "semi", "severity": 1, "message": "m", "line": 1, "column": 2, "endLine": 1, "endColumn": 3, "fix": {"range": [1, 1], "text": ";"}},
              {"ruleId": None, "severity": 1, "message": "File ignored because of a matching ignore pattern."}]
        with mock.patch.object(jstool, "_run", return_value=mock.Mock(returncode=1, stdout=json.dumps([{"messages": ms}]).encode(), stderr=b"")):
            self.assertEqual(jstool.lint(self.r, "a.js", "x")["list"], [[1, 2, 1, 3, 1, "m", "semi", [1, 1, ";"]]])
        with mock.patch.object(jstool, "_run", return_value=mock.Mock(returncode=2, stdout=b"", stderr=b"Oops! Something went wrong! :(\n\nESLint: 10.1.0\n\nboom")):
            self.assertEqual(jstool.lint(self.r, "a.js", "x")["err"], "boom")

    def test_kinds_and_argv(self):
        self.put("tests/x")
        self.mod("packages/web/", "vitest", "vitest")
        self.put("packages/web/src/a.test.ts", "it('a (1)')")
        self.assertEqual(jstool.kinds(self.r), ["vitest"])
        self.assertEqual(ide.test_kinds(self.r)[0], "vitest")
        with mock.patch.object(jstool.shutil, "which", return_value="node"):
            av, cwd = jstool.test_argv(self.r, "vitest", ["packages/web/src/a.test.ts::묶음 › a (1)"], "o.json")
        self.assertEqual(os.path.normpath(cwd), os.path.join(self.r, "packages", "web"))
        self.assertIn("src/a.test.ts", av)
        self.assertEqual(av[-1], r"^ ?(묶음( > | )a \(1\))$")

    def test_parse(self):
        self.put("a.test.js", "\ntest('b', f)")
        self.put("o.json", {"testResults": [{"name": os.path.join(self.r, "a.test.js"), "status": "failed", "assertionResults": [
            {"ancestorTitles": ["g"], "title": "b", "status": "failed", "duration": 5, "failureMessages": ["\x1b[31m나쁨\x1b[0m"]}]},
            {"name": os.path.join(self.r, "c.test.js"), "status": "failed", "message": "못 읽음", "assertionResults": []}]})
        a, b = jstool.test_parse(self.r, os.path.join(self.r, "o.json"))["cases"]
        self.assertEqual((a["file"], a["line"], a["status"], a["msg"], a["node"]), ("a.test.js", 2, "fail", "나쁨", "a.test.js::g › b"))
        self.assertEqual((b["status"], b["node"]), ("error", "c.test.js"))
        self.assertIn("note", jstool.test_parse(self.r, os.path.join(self.r, "없음")))

    def test_go_and_new(self):
        self.put("web/package.json", {})
        self.mod("web/", "vitest", "vitest")
        self.put("web/src/sum.ts", "export function sum() {}\nexport default class Cart {}\nconst x = 1\nexport { x as y }\n")
        self.put("web/src/other.test.ts", "import { sum } from './sum'")
        v = jstool.test_of(self.r, "web/src/sum.ts")
        self.assertEqual((v["list"], v["use"], v["make"]), ([], ["web/src/other.test.ts"], "web/src/sum.test.ts"))
        n = jstool.test_new(self.r, "web/src/sum.ts")
        self.assertIn("import Cart, { sum, y } from './sum';", n["text"])
        self.put(n["path"], n["text"])
        self.assertEqual(jstool.test_of(self.r, "web/src/sum.ts")["list"], ["web/src/sum.test.ts"])
        self.assertEqual(jstool.test_of(self.r, "web/src/sum.test.ts")["list"], ["web/src/sum.ts"])
        with self.assertRaises(ValueError):
            jstool.test_new(self.r, "web/src/sum.ts")

    def test_vue(self):
        self.put("package.json", {})
        self.put("src/a.ts")
        self.mod("", "vitest", "vitest")
        self.put("node_modules/@vue/test-utils/package.json", {})
        self.put("src/my-card.vue", "<script setup>\nconst props = defineProps({})\n</script>")
        self.put("src/Plain.vue", "<template><p/></template>")
        n = jstool.test_new(self.r, "src/my-card.vue")
        self.assertEqual(n["path"], "src/my-card.test.ts")
        self.assertIn("import Mycard from './my-card.vue';", n["text"])
        self.assertIn("it.todo", n["text"])
        self.assertIn("expect(w.exists())", jstool.test_new(self.r, "src/Plain.vue")["text"])
        self.put(n["path"], n["text"])
        self.assertEqual(jstool.test_of(self.r, "src/my-card.test.ts")["list"], ["src/my-card.vue"])
        self.assertEqual(jstool.vues(self.r, "src/Plain.vue"), {"list": ["src/my-card.vue"], "ts": True})

    def test_new_follows_layout(self):
        self.put("package.json", {})
        for k in "ab":
            self.put("src/m/%s.js" % k, "module.exports = { go, stop };")
            self.put("test/m/%s.spec.js" % k)
        self.put("src/m/c.js", "module.exports = { go, stop };")
        n = jstool.test_new(self.r, "src/m/c.js")
        self.assertEqual(n["path"], "test/m/c.spec.js")
        self.assertIn("const { go, stop } = require('../../src/m/c.js');", n["text"])


if __name__ == "__main__":
    unittest.main()
