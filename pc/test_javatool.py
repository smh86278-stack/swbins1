"""javatool — Java 글 읽기·Gradle/Maven 명령·JUnit XML 나무·시험 틀·JDK 찾기 (진짜 빌드 도구는 안 부름)."""
import os
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ide  # noqa: E402
import javatool as J  # noqa: E402
import lsp  # noqa: E402

SRC = '''package p.q;

/* class No {} */
@Service("x")
public class Calc extends Base<A> {
    private final List<Integer> xs = List.of(1);
    int[] ys = { one(), two() };

    public Calc(int a) { }

    public <T> T max(T a, T b) { return pick(a, b); }

    @Deprecated(since = "1") public static void main(String[] args) { run(() -> { go(); }); }

    private void hidden() { String s = "} @Test void no() {}"; }

    enum Kind { A, B; int n() { return 1; } }
}
'''
T = '''package p.q;

class CalcTest {
    @Test
    void adds() { }

    @ParameterizedTest
    @ValueSource(ints = { 1, 2 })
    void many(int n) { }

    @Nested
    class In {
        @Test void deep() { }
    }
}
'''


class JavaTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.r = os.path.realpath(t.name)
        p = mock.patch.object(J, "_tool", side_effect=lambda r, d, k: (k, ""))
        p.start()
        self.addCleanup(p.stop)

    def put(self, p, s=""):
        q = os.path.join(self.r, *p.split("/"))
        os.makedirs(os.path.dirname(q), exist_ok=True)
        with open(q, "w", encoding="utf-8", newline="\n") as f:
            f.write(s)
        return q

    def test_읽기(self):
        v = J.parse(SRC)
        self.assertEqual((v["pkg"], [c["name"] for c in v["classes"]]), ("p.q", ["Calc", "Calc$Kind"]))
        self.assertEqual([(m["cls"], m["name"], m["line"], m["pub"]) for m in v["methods"]],
                         [("Calc", "max", 11, True), ("Calc", "main", 13, True), ("Calc", "hidden", 15, False), ("Calc$Kind", "n", 17, True)])
        self.assertEqual(J.tests(SRC), {"tests": [], "classes": [], "main": [13, "p.q.Calc"]})
        v = J.tests(T)
        self.assertEqual(v["tests"], [[5, "CalcTest#adds"], [9, "CalcTest#many"], [13, "CalcTest$In#deep"]])
        self.assertEqual(v["classes"], [[3, "CalcTest"], [12, "CalcTest$In"]])

    def test_명령(self):
        self.assertEqual(J.kinds(self.r), [])
        self.put("settings.gradle")
        self.put("m/build.gradle")
        self.put("n/o/build.gradle.kts")
        a = self.put("m/src/test/java/p/q/CalcTest.java", T) and "m/src/test/java/p/q/CalcTest.java"
        g = lambda *t: J.test_argv(self.r, "gradle", list(t))[0][3:]  # noqa: E731
        self.assertIn("gradle", ide.test_kinds(self.r))
        self.assertEqual(g(), ["cleanTest", "test"])
        self.assertEqual(g("n/o"), [":n:o:cleanTest", ":n:o:test"])
        self.assertEqual(g(a), [":m:cleanTest", ":m:test", "--tests", "p.q.CalcTest"])
        self.assertEqual(g(a + "::CalcTest#adds", a + "::CalcTest$In#deep"), [":m:cleanTest", ":m:test", "--tests", "p.q.CalcTest.adds", "--tests", "p.q.CalcTest$In.deep"])
        with self.assertRaises(ValueError):
            g(a + "::CalcTest#x & calc")

    def test_메이븐(self):
        self.put("pom.xml")
        self.put("m/pom.xml")
        a = self.put("m/src/test/java/p/q/CalcTest.java", T) and "m/src/test/java/p/q/CalcTest.java"
        v = J.test_argv(self.r, "maven", [a + "::CalcTest#adds", a + "::CalcTest#many"])[0]
        self.assertEqual(v[v.index("test") + 1:v.index("test") + 5], ["-pl", "m", "-am", "-Dtest=p.q.CalcTest#adds+many"])

    def test_나무(self):
        self.put("m/build.gradle")
        self.put("m/src/test/java/p/q/CalcTest.java", T)
        x = self.put("m/build/test-results/test/TEST-p.q.CalcTest.xml", '''<testsuite><testcase name="adds()" classname="p.q.CalcTest" time="0.5"/>
<testcase name="[2] 2" classname="p.q.CalcTest" time="0"><failure message="bad">bad
	at app//org.junit.Assert.x(Assert.java:1)
	at p.q.CalcTest.many(CalcTest.java:9)</failure></testcase>
<testcase name="deep()" classname="p.q.CalcTest$In"><skipped/></testcase></testsuite>''')
        v = J.result(self.r, self.r, 0, "")["cases"]
        self.assertEqual([(c["name"], c["line"], c["status"], c["node"].partition("::")[2]) for c in v],
                         [("adds", 5, "pass", "CalcTest#adds"), ("many · [2] 2", 9, "fail", "CalcTest#many"), ("deep", 13, "skip", "CalcTest$In#deep")])
        self.assertEqual(J.result(self.r, self.r, os.path.getmtime(x) + 60, "")["cases"], [])      # 지난번 결과는 안 읽는다
        c = J.result(self.r, self.r, os.path.getmtime(x) + 60, os.path.join(self.r, "m", "src", "A.java") + ":4: error: incompatible types\n> Task :m:compileJava FAILED\n")["cases"][0]
        self.assertEqual((c["name"], c["file"], c["line"]), ("(빌드하지 못함)", "m/src/A.java", 4))

    def test_시험_만들기(self):
        self.put("pom.xml", "<artifactId>junit</artifactId>")
        self.put("src/main/java/p/q/Calc.java", SRC)
        v = J.test_new(self.r, "src/main/java/p/q/Calc.java")
        self.assertEqual(v["path"], "src/test/java/p/q/CalcTest.java")
        self.assertIn("import org.junit.Ignore;", v["text"])
        self.assertIn("public void max() {", v["text"])
        self.assertNotIn("hidden", v["text"])
        self.put(v["path"], T)
        self.assertEqual(J.test_of(self.r, "src/main/java/p/q/Calc.java")["list"], [v["path"]])
        self.assertEqual(J.test_of(self.r, v["path"])["list"], ["src/main/java/p/q/Calc.java"])

    def test_실행(self):
        c = J.run_args(self.r, [self.r, "a b.jar"], "p.q.Calc")["cmd"]
        p = c.split('"@')[1][:-1]
        self.addCleanup(os.remove, p)
        with open(p, encoding="utf-8") as f:
            self.assertIn("a b.jar", f.read())
        with self.assertRaises(ValueError):
            J.run_args(self.r, ["x"], "a; calc")

    def test_jdk_와_jdtls(self):
        ext = ".exe" if os.name == "nt" else ""
        for d, v in (("a", "1.8.0_281"), ("b", "25.0.1")):
            self.put(".jdks/" + d + "/bin/javac" + ext)
            self.put(".jdks/" + d + "/release", 'JAVA_VERSION="%s"\n' % v)
        with mock.patch.object(lsp, "_JDKS", [0.0, []]), mock.patch.object(lsp.os.path, "expanduser", side_effect=lambda p: p.replace("~", self.r)), \
                mock.patch.object(lsp.shutil, "which", return_value=None), mock.patch.dict(os.environ, {"JAVA_HOME": "", "ProgramFiles": self.r, "ProgramW6432": self.r, "LOCALAPPDATA": self.r}):
            js = [n for n, d in lsp.jdks() if d.startswith(self.r)]
            self.assertEqual(js, [25, 8])
            self.put("home21/bin/javac" + ext)
            self.put("home21/lib/security/cacerts", "x")
            self.put("home21/release", 'JAVA_VERSION="21"\n')
            self.assertIsNone(lsp.find("java"))
            self.put(".local/jdtls/plugins/org.eclipse.equinox.launcher_1.jar")
            self.assertEqual(lsp.jdt_need(), 25)
            for n, t in (("a", 'Require-Capability: osgi.ee;filter:="(&(osgi.ee=JavaSE)(ver\r\n sion=17))"'), ("b", "Bundle-RequiredExecutionEnvironment: JavaSE-21")):
                with zipfile.ZipFile(self.put(".local/jdtls/plugins/%s.jar" % n), "w") as z:
                    z.writestr("META-INF/MANIFEST.MF", t + "\r\n")
            self.assertEqual(lsp.jdt_need(), 21)                                                      # 가장 높은 것
            os.remove(os.path.join(self.r, ".local", "jdtls", "plugins", "b.jar"))
            os.remove(os.path.join(self.r, ".local", "jdtls", "plugins", "a.jar"))
            f = lsp.find("java")
            av, data = lsp._jdt_argv(f["path"], self.r, set())
            self.assertIn("-data", av)
            self.put("pr/pom.xml", "<artifactId>lombok</artifactId>")
            pr = os.path.join(self.r, "pr")
            self.put(".m2/repository/org/projectlombok/lombok/1.18.36/lombok-1.18.36.jar")
            self.assertEqual((lsp.lombok(pr, 25), lsp.lombok(self.put("no/x") + "/..", 25)), ((True, ""), (False, "")))   # 옛것은 JDK 25 에 안 붙인다
            self.assertIn("1.18.36", lsp.lombok(pr, 21)[1])
            self.put(".m2/repository/org/projectlombok/lombok/1.18.48/lombok-1.18.48.jar")
            self.assertIn("1.18.48", lsp.lombok(pr, 25)[1])
            self.assertTrue(any("generatesMetadataFilesAtProjectRoot=false" in x for x in av))         # 프로젝트에 .project 를 안 남긴다
            lsp._JDKS[:] = [0.0, []]
            os.environ["JAVA_HOME"] = os.path.join(self.r, "home21")
            f = lsp.find("java")
            self.assertNotIn("home21", f["path"])                                                     # 서버는 25 이상으로만 돈다
            for w, t in ((True, "Windows-ROOT"), (False, "home21")):                                  # 인증서는 윈도우 것 · 나머지는 JAVA_HOME 것
                with mock.patch.object(lsp, "IS_WIN", w):
                    self.assertTrue(any(t in x for x in lsp._certs(f["path"])))
            self.assertEqual(lsp._jdt_argv(f["path"], self.r, {data})[1], data + "-2")             # 창이 둘이면 색인도 따로


if __name__ == "__main__":
    unittest.main()
