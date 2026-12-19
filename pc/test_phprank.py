# -*- coding: utf-8 -*-
"""12-19 PHP 정의 찾기 순위·워크트리 빼기 — 옛 몰 소스처럼 파일마다 같은 이름 함수를 따로 두는 폴더."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import phpindex  # noqa: E402

FILES = {
    "mall/a_insert.inc": "<?php\ninclude_once(\"$_SERVER[DOCUMENT_ROOT]/common/util.inc\");\n$r = setResult(1);\n$s = helper(2);\n$t = only_far(3);\nfunction setResult($x) { return $x; }\n",
    "mall/b_insert.inc": "<?php\nfunction setResult($x) { return 2; }\nfunction only_far($x) { return 3; }\n",
    "other/c.inc": "<?php\nfunction only_far($x) { return 4; }\nfunction setResult($x) { return 3; }\n",
    "common/util.inc": "<?php\nfunction helper($x) { return $x; }\n",
    "other/util2.inc": "<?php\nfunction helper($x) { return 0; }\n",
    # 같은 저장소의 워크트리 한 벌 — 색인에서 빠져야 한다
    ".wt-1/mall/a_insert.inc": "<?php\nfunction setResult($x) { return 9; }\nfunction wt_only() {}\n",
    ".wt-1/.git": "gitdir: C:/repo/.git/worktrees/wt-1\n",
    # 서브모듈은 그대로
    "sub/.git": "gitdir: ../.git/modules/sub\n",
    "sub/lib.inc": "<?php\nfunction sub_fn() {}\n",
}


@unittest.skipUnless(phpindex.php_exe(), "php 없음")
class PhpRankTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp(prefix="phprank")
        cls.root = os.path.join(cls.d, "p")
        for f, s in FILES.items():
            p = os.path.join(cls.root, *f.split("/"))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8", newline="\n") as h:
                h.write(s)
        cls.php = phpindex.Php(os.path.join(cls.d, "store"), lambda *_: None)
        cls.x = cls.php.index(cls.root).refresh()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d, ignore_errors=True)

    def at(self, line, word):
        src = FILES["mall/a_insert.inc"].split("\n")[line - 1]
        v = self.php.sym(self.root, {"path": "mall/a_insert.inc", "line": line, "col": src.index(word) + 1, "word": word})
        return [(a["path"], a["line"]) for a in v["at"]]

    def test_worktree_skipped_submodule_kept(self):
        self.assertNotIn("wt_only", self.x.fns)
        self.assertFalse([f for f in self.x.f if f.startswith(".wt-1/")])
        self.assertIn("sub_fn", self.x.fns)

    def test_same_file_first(self):
        self.assertEqual(self.at(3, "setResult"), [("mall/a_insert.inc", 6)])

    def test_included_file(self):
        self.assertEqual(self.at(4, "helper"), [("common/util.inc", 2)])

    def test_same_folder_first(self):
        self.assertEqual(self.at(5, "only_far"), [("mall/b_insert.inc", 3), ("other/c.inc", 2)])


if __name__ == "__main__":
    unittest.main()
