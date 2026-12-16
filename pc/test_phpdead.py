"""phpdead.py 시험 — 안 쓰는 것만 나오나 · 쓰는 것을 안 쓴다고 하지 않나."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import phpdead  # noqa: E402
import phpindex  # noqa: E402

SRC = {
    "a.php": """<?php
function used() {}
/** 설명 */
function dead()
{
    return dead();
}
function by_string() {}
function cfg_one() {}
function in_view() {}
function only_test() {}
used(); $f = 'by_string'; $g = 'cfg_' . $x; $h = $x . '_handle';
function my_handle() {}

class Shop extends Base implements Countable
{
    private $read = 1;
    private $never = 1;
    private $wr;
    private const DEADC = 1;
    public function __construct($wr) { $this->wr = $wr; echo $this->read; $this->go(); }
    private function go() {}
    // 옛것
    private function gone()
    {
        return '한글';
    }
    public function count(): int { return 0; }
    public function total() {}
    #[Route('/x')]
    public function page() {}
}
class Base { public function total() {} }
class Dyn { private function aa() {} public function __call($n, $a) { return $this->$n(); } }
class Job extends Unknown { public function fire() {} }
new Shop(1); new Dyn;
""",
    "v.html": "<a onclick='in_view()'>",
    "tests/ATest.php": "<?php class ATest { function testA() { only_test(); } }",
    "vendor/x/y.php": "<?php function vend() {}",
}


@unittest.skipUnless(phpindex.php_exe(), "php 가 없음")
class DeadTest(unittest.TestCase):
    def test_find(self):
        d = tempfile.mkdtemp(prefix="dead")
        try:
            for p, s in SRC.items():
                os.makedirs(os.path.dirname(os.path.join(d, p)) or d, exist_ok=True)
                with open(os.path.join(d, p), "w", encoding="utf-8", newline="\n") as f:
                    f.write(s)
            st = os.path.join(d, ".git")
            os.makedirs(st)
            v = phpdead.find(phpindex.Index(d, st).refresh())
            got = {i["name"]: (i["g"], i["kind"]) for i in v["items"]}
            self.assertEqual(got, {
                "dead": ("maybe", "함수"), "only_test": ("test", "함수"),
                "Shop::gone": ("sure", "private 메서드"), "Shop::never": ("sure", "private 속성"), "Shop::DEADC": ("sure", "private 상수"),
                "Shop::wr": ("maybe", "private 속성 — 넣기만 하고 안 읽음"), "Dyn::aa": ("maybe", "private 메서드"),
                "Shop::total": ("maybe", "메서드"), "Base::total": ("maybe", "메서드"), "Job": ("look", "클래스")})
            by = {i["name"]: i for i in v["items"]}
            self.assertEqual((by["dead"]["from"], by["dead"]["to"]), (3, 7))       # 위의 주석까지
            ls = SRC["a.php"].split("\n")
            self.assertEqual(ls[by["Shop::gone"]["from"] - 1].strip(), "// 옛것")
            self.assertEqual(ls[by["Shop::gone"]["to"] - 1].strip(), "}")
            self.assertNotIn("to", by["Shop::never"])
        finally:
            shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
