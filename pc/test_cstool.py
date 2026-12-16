"""cstool — dotnet 없이 되는 것(글 읽기 · 시험 명령 · TRX 읽기 · 시험 만들기)."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cstool as c  # noqa: E402

PROJ = '<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup>%s</PropertyGroup><ItemGroup>%s</ItemGroup></Project>'
SRC = '''namespace Shop.Cart;
// class No { }
public class Basket<T>(int n) : List<T> where T : class
{
    string a = @"C:\\" + $"{n} class X {{";
    public int Sum(int x) { if (x > 0) { return new List<int>().Count; } return x; }
    private void Hide() => Sum(1);
    public Basket() : this(1) { }
}
'''
TST = '''using Xunit;
namespace Shop.Tests
{
    public class BasketTests
    {
        [Fact, Trait("a", "b[0]")]
        public void Sums() { }
        [Theory]
        [InlineData(1)]
        public async Task Many(int x) { var s = """
 [Fact] class Z {
 """; }
        class In { [Fact] void Deep() {} }
    }
}
'''
TRX = '''<?xml version="1.0"?><TestRun xmlns="http://microsoft.com/schemas/VisualStudio/TeamTest/2010"><Results>
<UnitTestResult testId="1" testName="Shop.Tests.BasketTests.Sums" duration="00:00:01.5000000" outcome="Failed"><Output><ErrorInfo><Message>boom</Message><StackTrace>   at X() in %s:line 7</StackTrace></ErrorInfo></Output></UnitTestResult>
<UnitTestResult testId="2" testName="Shop.Tests.BasketTests.Many(x: 1)" duration="00:00:00.0010000" outcome="Passed" /></Results><TestDefinitions>
<UnitTest id="1"><TestMethod codeBase="%s" className="Shop.Tests.BasketTests" name="Sums" /></UnitTest>
<UnitTest id="2"><TestMethod codeBase="%s" className="Shop.Tests.BasketTests" name="Many" /></UnitTest></TestDefinitions></TestRun>'''


class T(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.r = self.tmp.name
        self.put("All.sln", "Shop.csproj Shop.Tests.csproj")
        self.put("src/Shop/Shop.csproj", PROJ % ("<OutputType>Exe</OutputType>", ""))
        self.put("src/Shop/Cart/Basket.cs", SRC)
        self.put("src/Shop/Program.cs", "using System;\n[assembly: Foo(\"a\")]\n\nConsole.WriteLine(1);\n")
        self.put("test/Shop.Tests/Shop.Tests.csproj", PROJ % ("", '<PackageReference Include="xunit" /><ProjectReference Include="..\\..\\src\\Shop\\Shop.csproj" />'))
        self.put("test/Shop.Tests/BasketTests.cs", TST)
        self.x = mock.patch.object(c, "exe", lambda: "dotnet")
        self.x.start()

    def tearDown(self):
        self.x.stop()
        self.tmp.cleanup()

    def put(self, p, s):
        f = os.path.join(self.r, p)
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f, "w", encoding="utf-8") as h:
            h.write(s)

    def test_parse(self):
        v = c.parse(SRC)
        self.assertEqual([x["name"] for x in v["classes"]], ["Shop.Cart.Basket"])
        self.assertEqual([(m["name"], m["pub"]) for m in v["methods"]], [("Sum", True), ("Hide", False)])
        v = c.tests(TST)
        self.assertEqual(v["tests"], [[7, "Shop.Tests.BasketTests#Sums"], [10, "Shop.Tests.BasketTests#Many"], [13, "Shop.Tests.BasketTests+In#Deep"]])
        self.assertEqual(v["main"], 0)
        self.assertEqual(c.tests("using System;\n\nConsole.WriteLine(1);")["main"], 3)
        self.assertEqual(c.tests("class P {\n static void Main() {} }")["main"], 2)

    def test_argv(self):
        t = "test/Shop.Tests/BasketTests.cs"
        av, cwd = c.test_argv(self.r, [], "O")
        self.assertTrue(av[2].endswith("All.sln"))
        av, cwd = c.test_argv(self.r, [t + "::Shop.Tests.BasketTests#Sums"], "O")
        self.assertTrue(av[2].endswith("Shop.Tests.csproj"))
        self.assertEqual(av[-1], "FullyQualifiedName=Shop.Tests.BasketTests.Sums|FullyQualifiedName~Shop.Tests.BasketTests.Sums\\(")
        with self.assertRaises(ValueError):
            c.test_argv(self.r, [t + "::A|B#c"], "O")
        self.put("test/Shop.Tests/Shop.Tests.csproj", PROJ % ("", '<PackageReference Include="NUnit" />'))
        self.assertEqual(c.test_argv(self.r, [t + "::Shop.Tests.BasketTests#Sums"], "O")[0][-2:], ["--", "NUnit.Where=(class == 'Shop.Tests.BasketTests' and method == 'Sums')"])

    def test_result(self):
        dll, f = os.path.join(self.r, "test", "Shop.Tests", "bin", "Debug", "net8.0", "Shop.Tests.dll"), os.path.join(self.r, "test", "Shop.Tests", "BasketTests.cs")
        self.put("out/a.trx", TRX % (f, dll, dll))
        v = c.result(self.r, self.r, os.path.join(self.r, "out"), "")["cases"]
        self.assertEqual([(x["name"], x["status"], x["line"]) for x in v], [("Sums", "fail", 7), ("Many(x: 1)", "pass", 10)])
        self.assertEqual(v[1]["node"], "test/Shop.Tests/BasketTests.cs::Shop.Tests.BasketTests#Many")
        v = c.result(self.r, self.r, os.path.join(self.r, "none"), "%s(3,5): error CS1002: ; expected [x.csproj]\n" % f)["cases"]
        self.assertEqual((v[0]["file"], v[0]["line"], v[0]["status"]), ("test/Shop.Tests/BasketTests.cs", 3, "error"))

    def test_pair(self):
        s, t = "src/Shop/Cart/Basket.cs", "test/Shop.Tests/BasketTests.cs"
        self.assertEqual(c.test_of(self.r, s)["list"], [t])
        self.assertEqual(c.test_of(self.r, t)["list"], [s])
        os.remove(os.path.join(self.r, t))
        v = c.test_new(self.r, s)
        self.assertEqual(v["path"], "test/Shop.Tests/Cart/BasketTests.cs")
        self.assertIn("namespace Shop.Tests.Cart;", v["text"])
        self.assertIn("using Shop.Cart;", v["text"])
        self.assertIn("public void Sum()", v["text"])
        self.assertNotIn("Hide", v["text"])

    def test_hints(self):
        self.assertEqual(c.hints(self.r)[0], "dotnet run --project src/Shop/Shop.csproj")
        self.assertEqual(c.run_cmd(self.r, "src/Shop/Program.cs"), {"cmd": "dotnet run --project src/Shop/Shop.csproj"})


if __name__ == "__main__":
    unittest.main()
