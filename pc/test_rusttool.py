"""rusttool — Rust 글 읽기·cargo test 나무·대상 고르기·시험 틀 (진짜 cargo 는 안 부르고 읽기·고르기만)."""
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ide  # noqa: E402
import lsp  # noqa: E402
import rusttool as R  # noqa: E402

LIB = '''pub mod math;
#[path = "odd/place.rs"]
mod hidden;
/// 더하기
pub fn add(a: i32, b: i32) -> i32 { a + b }
/* /* 겹친 */ #[test] fn no() {} */
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn test_add() { let s = r#"} #[test] fn no2() {}"#; let c = '{'; }
    mod inner {
        #[tokio::test(flavor = "multi_thread")]
        async fn deep<'a>() {}
    }
    #[rstest]
    #[case(1)]
    fn many(#[case] n: i32) {}
}
'''


class RustTest(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.r = os.path.realpath(t.name)
        R._META.clear()
        p = mock.patch.object(R, "exe", side_effect=lambda n: n)
        p.start()
        self.addCleanup(p.stop)

    def put(self, p, s=""):
        q = os.path.join(self.r, *p.split("/"))
        os.makedirs(os.path.dirname(q), exist_ok=True)
        with open(q, "w", encoding="utf-8", newline="\n") as f:
            f.write(s)
        return q

    def demo(self):
        self.put("Cargo.toml", "[package]\n")
        t = lambda n, k, p, s="": {"name": n, "kind": k, "src": self.put(p, s)}  # noqa: E731
        ts = [t("my-calc", "lib", "src/lib.rs", LIB), t("api", "test", "tests/api.rs", "#[test]\nfn works() {}\n")]
        self.put("src/math.rs", "pub struct C;\nimpl C {\n    pub fn new() -> Self { C }\n}\nimpl Drop for C {\n    fn drop(&mut self) {}\n}\nfn it() -> impl Fn() { || () }\n")
        self.put("src/odd/place.rs", "#[test]\nfn odd() {}\n")
        b = self.put("b/src/lib.rs", "#[test]\nfn in_b() {}\n")
        self.put("b/Cargo.toml", "[package]\n")
        m = {"root": self.r, "pkgs": [{"name": "my-calc", "dir": self.r, "edition": "2021", "targets": ts},
                                      {"name": "b", "dir": os.path.join(self.r, "b"), "edition": "2024", "targets": [{"name": "b", "kind": "lib", "src": b}]}]}
        p = mock.patch.object(R, "meta", return_value=m)
        p.start()
        self.addCleanup(p.stop)
        return ts

    def test_읽기(self):
        v = R.parse(LIB)
        self.assertEqual([(t["line"], "::".join(t["mod"] + [t["name"]]), t["plain"]) for t in v["tests"]],
                         [(11, "tests::test_add", True), (14, "tests::inner::deep", True), (18, "tests::many", False)])
        self.assertEqual(v["mods"], [([], "math", ""), ([], "hidden", "odd/place.rs")])
        self.assertEqual((v["tmods"], v["fns"]), ([[8, 19]], [(5, "add", "", True)]))
        self.assertEqual(R.tests("fn main() {}\n"), {"tests": [], "main": 1})

    def test_대상(self):
        self.assertFalse(R.has(self.r))
        self.demo()
        self.assertIn("cargo", ide.test_kinds(self.r))
        a = lambda *t: R.test_argv(self.r, list(t))[0][5:]  # noqa: E731
        self.assertEqual(a(), ["--workspace"])
        self.assertEqual(a("src/lib.rs::tests::inner::deep"), ["-p", "my-calc", "--lib", "--", "--exact", "tests::inner::deep"])
        self.assertEqual(a("src/lib.rs::tests::many"), ["-p", "my-calc", "--lib", "--", "tests::many"])
        self.assertEqual(a("src\\odd\\place.rs"), ["-p", "my-calc", "--lib", "--", "--exact", "hidden::odd"])
        self.assertEqual(a("tests/api.rs"), ["-p", "my-calc", "--test", "api", "--", "--exact", "works"])
        self.assertEqual(a("b"), ["-p", "b"])
        self.assertEqual(a("tests/api.rs::works", "b/src/lib.rs::in_b"), ["-p", "my-calc", "-p", "b", "--", "--exact", "works", "in_b"])
        self.assertEqual(a("src/lib.rs::doc::add (line 13)"), ["-p", "my-calc", "--doc", "--", "13)"])
        self.put("src/lost.rs", "#[test]\nfn x() {}\n")
        for bad in ("src/lost.rs", "src/math.rs"):
            with self.assertRaises(ValueError):
                a(bad)

    def test_나무(self):
        ts = self.demo()
        e = R.Events()
        js = lambda t, x: '{"reason":"compiler-artifact","manifest_path":%s,"target":{"kind":["%s"],"name":"%s","src_path":%s},"executable":%s}\n' % (  # noqa: E731
            R.json.dumps(os.path.join(self.r, "Cargo.toml")), t["kind"], t["name"], R.json.dumps(t["src"]), R.json.dumps(x))
        self.assertEqual(e.feed(js(ts[0], "C:\\t\\my_calc-1.exe" if os.name == "nt" else "/t/my_calc-1.exe")), "")
        for ln in [js(ts[0], None), "     Running unittests src/lib.rs (target/debug/my_calc-1.exe)\n", "running 5 tests\n", "test tests::test_add ... ok\n", "test hidden::odd ... FAILED\n",
                   "test tests::many::case_1 ... ignored, 나중\n", "test tests::boom - should panic ... ok\n", "test tests::inner::deep ... 찍은 글\n", "ok\n", "failures:\n", "---- hidden::odd stdout ----\n",
                   "thread 'x' panicked at src/odd/place.rs:2:9:\n", "틀림\n", "failures:\n", "    hidden::odd\n", "test result: FAILED. 3 passed\n",
                   "   Doc-tests my_calc\n", "running 1 test\n", "test src/lib.rs - add (line 4) ... ok\n"]:
            e.feed(ln)
        v = e.cases(self.r, self.r)["cases"]
        self.assertEqual([(c["name"], c["file"], c["line"], c["status"]) for c in v],
                         [("tests::test_add", "src/lib.rs", 11, "pass"), ("hidden::odd", "src/odd/place.rs", 2, "fail"), ("tests::many::case_1", "src/lib.rs", 18, "skip"), ("tests::boom", "src/lib.rs", 0, "pass"),
                          ("tests::inner::deep", "src/lib.rs", 14, "pass"), ("add (line 4)", "src/lib.rs", 4, "pass")])
        self.assertEqual((v[1]["node"], v[5]["node"]), ("src/odd/place.rs::odd", "src/lib.rs::doc::add (line 4)"))
        self.assertIn("틀림", v[1]["msg"])
        e = R.Events()
        for ln in ["   Compiling x v0.1.0\n", "error[E0308]: mismatched types\n", " --> src/lib.rs:5:1\n", "error: could not compile `x` (lib) due to 1 previous error\n"]:
            e.feed(ln)
        c = e.cases(self.r, self.r)["cases"][0]
        self.assertEqual((c["name"], c["file"], c["line"]), ("(빌드하지 못함)", "src/lib.rs", 5))

    def test_시험_만들기(self):
        self.demo()
        self.assertEqual(R.test_of(self.r, "src/lib.rs", LIB, 5), {"go": 11})
        self.assertEqual(R.test_of(self.r, "src/lib.rs", LIB, 11), {"go": 5})
        v = R.test_of(self.r, "src/math.rs", R._read(os.path.join(self.r, "src", "math.rs")), 1)
        self.assertIn("fn test_c_new() {}", v["make"])
        self.assertNotIn("drop", v["make"])
        self.assertEqual(R.test_of(self.r, "tests/api.rs", "#[test]\nfn works() {}\n", 1)["list"], ["src/lib.rs"])

    def test_정리(self):
        self.demo()
        done = subprocess.CompletedProcess([], 0, b"fn a() {}\r\n", b"")
        with mock.patch.object(R, "_run", return_value=done) as run:
            self.assertEqual(R.fmt(self.r, "b/src/lib.rs", "fn  a(){}\n"), {"tool": "rustfmt", "text": "fn a() {}\n", "same": False})
            self.assertIn("2024", run.call_args[0][0])
        with mock.patch.object(R, "_run", return_value=subprocess.CompletedProcess([], 1, b"", b"error: 'rustfmt.exe' is not installed for the toolchain 'x'\n")):
            with self.assertRaisesRegex(ValueError, "rustup component add"):
                R.fmt(self.r, "src/lib.rs", "x")

    def test_껍데기는_없는_것(self):
        ext = ".exe" if os.name == "nt" else ""
        for n in ("rustup", "rust-analyzer"):
            os.chmod(self.put("cargo/bin/" + n + ext, "x"), 0o755)
        self.put("rustup/settings.toml", 'default_toolchain = "b"\n')
        self.put("rustup/toolchains/a/bin/cargo" + ext)
        self.put("rustup/toolchains/b/bin/cargo" + ext)
        with mock.patch.dict(os.environ, {"CARGO_HOME": os.path.join(self.r, "cargo"), "RUSTUP_HOME": os.path.join(self.r, "rustup"), "PATH": ""}):
            self.assertIsNone(lsp.find("rust"))
            self.assertIn("component add rust-analyzer", lsp.status()["rust"]["install"])
            self.put("rustup/toolchains/a/bin/rust-analyzer" + ext)
            self.assertIn(os.path.join("a", "bin"), lsp.find("rust")["path"])
            self.put("rustup/toolchains/b/bin/rust-analyzer" + ext)
            self.assertIn(os.path.join("b", "bin"), lsp.find("rust")["path"])
            self.assertFalse(lsp.rust_has("cargo-clippy"))

    def test_원본은_정해진_곳만(self):
        c, x = self.put("cargo/registry/src/i/k-1.0/src/lib.rs", "// k\n"), self.put("src/lib.rs", "// x\n")
        R._SYS.clear()
        with mock.patch.dict(os.environ, {"CARGO_HOME": os.path.join(self.r, "cargo"), "RUSTUP_HOME": os.path.join(self.r, "rustup")}), \
                mock.patch.object(R, "_run", return_value=subprocess.CompletedProcess([], 0, b"", b"")):
            self.assertEqual(R.src(self.r, c)["text"], "// k\n")
            with self.assertRaises(ValueError):
                R.src(self.r, x)
        R._SYS.clear()


if __name__ == "__main__":
    unittest.main()
