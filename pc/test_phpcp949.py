# -*- coding: utf-8 -*-
"""PHP 색인·고치기를 CP949(+CRLF) 파일로 — 칸 자리, 한글 기본값·이름, UTF-8 파일과 섞인 폴더."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import phpfix  # noqa: E402
import phpindex  # noqa: E402

# 「똠」「햏」「뷁」 은 CP949 에만 있는 글자(뒤 바이트가 영문자와 겹친다)
BASE = """<?php
/** 주문 전송 - 똠방각하 send() 설명 */
interface 몰
{
    public function send($o, $msg = '주문 똠', $end = "뷁");
}

abstract class Api implements 몰
{
    const 상태 = '정상';

    /** @param string $msg 한글 설명 */
    protected function log($msg = '햏 기록') { return $msg; }
}

class Other { function send() {} }
"""
MINE = """<?php
class Naver extends Api
{
    private $api;

    public function go(Other $x)
    {
        /* 한글 주석 똠 */ $this->send('가나다', 1); $x->send();
        $t = '뷁 똠 send 하기'; $n = new Naver(); $n->send('주문');
        return $this->log('완료') . self::상태;
    }
}
"""
UTF = """<?php
class Coupang extends Api
{
    public function send($o, $msg = '주문 똠', $end = "뷁") { /* 유니코드 */ $this->log('끝'); }
}
"""


def rd(p):
    with open(p, "rb") as h:
        return h.read()


@unittest.skipUnless(phpindex.php_exe(), "php 없음")
class Cp949Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp(prefix="php949")
        cls.root = os.path.join(cls.d, "p")
        os.makedirs(cls.root)
        cls.src = {"base.php": BASE, "mine.php": MINE, "utf.php": UTF}
        for f, s in cls.src.items():
            with open(os.path.join(cls.root, f), "wb") as h:
                h.write(s.encode("utf-8") if f == "utf.php" else s.replace("\n", "\r\n").encode("cp949"))
        cls.php = phpindex.Php(os.path.join(cls.d, "store"), lambda *_: None)
        cls.x = cls.php.index(cls.root).refresh()
        cls.fix = phpfix.Fix(cls.php)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d, ignore_errors=True)

    def test_index_keeps_korean(self):
        m = self.x.get("몰")["m"][0]
        self.assertEqual([g[2] for g in m["g"]], [None, "'주문 똠'", '"뷁"'])
        self.assertEqual(self.x.get("Api")["i"], ["몰"])
        self.assertEqual(self.x.get("Api")["q"][0]["n"], "상태")

    def test_columns(self):
        u = self.php.uses(self.root, {"sym": {"cls": "몰", "kind": "m", "name": "send"}})
        for o in u["list"]:                                    # 모든 자리가 편집기 칸(UTF-16)으로 정확히 그 글자여야 한다
            line = self.src[o["path"]].split("\n")[o["line"] - 1]
            self.assertEqual(line[o["col"] - 1:o["col"] - 1 + o["len"]], "send", o)
            self.assertEqual(o["text"], line)
        self.assertEqual(sorted((o["path"], o["line"], o["st"]) for o in u["list"]),
                         [("base.php", 2, "text"), ("base.php", 5, "sure"), ("mine.php", 8, "ask"), ("mine.php", 8, "sure"),
                          ("mine.php", 9, "sure"), ("mine.php", 9, "text"), ("utf.php", 4, "sure")])

    def test_korean_names(self):
        u = self.php.uses(self.root, {"sym": {"cls": "Api", "kind": "q", "name": "상태"}})
        self.assertEqual([(o["path"], o["line"], o["st"], o["got"]) for o in sorted(u["list"], key=lambda o: o["path"])],
                         [("base.php", 10, "sure", "상태"), ("mine.php", 10, "sure", "상태")])
        c = self.php.uses(self.root, {"sym": {"cls": "몰", "kind": "c", "name": "몰"}})
        self.assertEqual(sorted(o["line"] for o in c["list"] if o["st"] == "sure"), [3, 8])

    def test_fix_and_hints(self):
        ln = MINE.split("\n").index("class Naver extends Api") + 1
        r = self.fix.make(self.root, {"path": "mine.php", "text": MINE, "line": ln, "act": "implement"})
        self.assertIn("public function send($o, $msg = '주문 똠', $end = \"뷁\")", r["edits"][-1]["text"])
        h = self.fix.hints(self.root, {"path": "mine.php", "text": MINE})["list"]
        row = MINE.split("\n")[7]
        self.assertEqual(h[0], [8, row.index("'가나다'") + 1, "o"])
        self.assertEqual(h[1], [8, row.index("1)") + 1, "msg"])

    def test_calls(self):
        c = self.php.callers(self.root, {"sym": {"cls": "Api", "kind": "m", "name": "log"}})
        self.assertEqual(sorted((e["cls"], e["fn"], e["at"][0]["text"]) for e in c["list"]),
                         [("Coupang", "send", UTF.split("\n")[3].strip()), ("Naver", "go", MINE.split("\n")[9].strip())])


class MixedTest(unittest.TestCase):
    def test_utf8_mixed_lines(self):
        """한 파일에 둘이 섞여도 줄마다 제대로 읽고, 줄 수는 그대로."""
        b = "class 몰 {\r\n".encode("cp949") + "  public $주문;\r\n".encode("utf-8") + b"  // \xff\xfe\r\n}\r\n"
        s = phpindex.utf8(b).decode("utf-8")
        self.assertTrue(s.startswith("class 몰 {\r\n  public $주문;\r\n"))
        self.assertEqual(s.count("\n"), b.count(b"\n"))


if __name__ == "__main__":
    unittest.main()
