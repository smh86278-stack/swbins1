"""phpold.py 시험 — include 경로 잇기·없는 파일·대소문자 · WordPress/CodeIgniter/CakePHP/Yii 이름."""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import phpold  # noqa: E402


class OldTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="phpold")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def make(self, fs):
        for p, s in fs.items():
            f = os.path.join(self.d, p)
            os.makedirs(os.path.dirname(f), exist_ok=True)
            with open(f, "wb") as h:
                h.write(s if isinstance(s, bytes) else s.encode("utf-8"))
        return phpold.Old()

    def go(self, o, path, text):
        v = o.scan(self.d, path, text)
        return v, {text[a:b]: (f, ln) for a, b, f, ln, _t in v["links"]}, {text[a:b]: (say, to) for a, b, say, to in v["probs"]}

    def test_include(self):
        o = self.make({"index.php": "<?php\ndefine('ROOT', dirname(__FILE__));\ndefine('LIB', ROOT . '/lib');\n// 한글\n".encode("cp949"), "lib/Db.php": "<?php", "lib/sub/a.inc": "<?php", "inc/head.php": "<?php",
                       "www/common.php": "<?php", "x/same.php": "<?php", "y/same.php": "<?php", "admin/page.php": "<?php"})
        t = """<?php
require_once __DIR__ . '/../lib/Db.php';
require(dirname(__FILE__) . "/../lib/db.php");
include dirname(__DIR__) . '/lib/sub/a.inc';
include dirname(__DIR__, 2) . '/out.php';
include LIB . '/Dd.php';
include 'inc/head.php';
include_once 'nope.php';
@include 'maybe.php';
if (file_exists(__DIR__ . '/opt.php')) include __DIR__ . '/opt.php';
require $_SERVER['DOCUMENT_ROOT'] . '/common.php';
include "tpl/$name.php";
include $x . '/y.php';
include 'same.php';
require __DIR__ . '/../vendor/autoload.php';
$a->include('zz.php');
// include 'comment.php';
"""
        v, L, P = self.go(o, "admin/page.php", t)
        self.assertEqual(v["kind"], "php")
        self.assertEqual({k: f for k, (f, _l) in L.items()}, {"/../lib/Db.php": "lib/Db.php", "/../lib/db.php": "lib/Db.php", "/lib/sub/a.inc": "lib/sub/a.inc", "inc/head.php": "inc/head.php", "/common.php": "www/common.php"})
        self.assertEqual(set(P), {"/../lib/db.php", "/Dd.php", "nope.php"})          # 확실한 것만
        self.assertIn("대소문자", P["/../lib/db.php"][0])
        self.assertEqual(P["/../lib/db.php"][1], "/../lib/Db.php")
        self.assertEqual(P["/Dd.php"][1], "/Db.php")

    def test_include_variable(self):
        """phpBB 같은 옛 꼴 — 변수로 시작하면 짐작해 잇기만."""
        o = self.make({"includes/functions.php": "<?php", "a/b.php": "<?php"})
        t = "<?php\ninclude($root . 'includes/functions.' . $phpEx);\ninclude $root . 'includes/nope.php';\ninclude $this->dir . '/a/b.php';\ninclude $n . '.php';"
        _v, L, P = self.go(o, "a/b.php", t)
        self.assertEqual({k: f for k, (f, _l) in L.items()}, {"includes/functions.": "includes/functions.php", "/a/b.php": "a/b.php"})
        self.assertEqual(P, {})

    def test_include_complete(self):
        o = self.make({"a/m.php": "<?php", "a/n.php": "<?php", "a/k/z.php": "<?php", "a/t.txt": ""})
        t = "<?php\nrequire __DIR__ . '/n';"
        c = o.complete(self.d, "a/m.php", t, t.index("/n'") + 2)
        self.assertEqual([x["l"] for x in c["list"]], ["n.php", "k/"])
        self.assertEqual(t[c["from"]:c["to"]], "n")
        t = "<?php\ninclude 'k/';"
        self.assertEqual([x["l"] for x in o.complete(self.d, "a/m.php", t, t.index("k/") + 2)["list"]], ["z.php"])
        self.assertEqual(o.complete(self.d, "a/m.php", "<?php\n$a = 'k/';", 13)["list"], [])

    def test_wordpress(self):
        o = self.make({"wp-includes/version.php": "<?php", "wp-includes/p.php": "<?php\nfunction wp_x() {}\ndo_action( 'init' );\n$a = apply_filters( 'the_title', $t );\ndo_action(\"save_{$x}\");",
                       "wp-content/themes/my/functions.php": "<?php\nfunction my_setup() {}", "wp-content/themes/my/parts/card-big.php": "<?php", "wp-content/themes/my/parts/card.php": "<?php"})
        t = "<?php\nadd_action('init', 'my_setup');\nadd_filter('the_title', 'my_setpu');\nadd_action('other_plugin', 'zzz');\nget_template_part('parts/card', 'big');\nrequire ABSPATH . WPINC . '/p.php';\n$o->add_action('init', 'q');"
        v, L, P = self.go(o, "wp-content/themes/my/functions.php", t)
        self.assertEqual(v["kind"], "wp")
        self.assertEqual(L["init"], ("wp-includes/p.php", 3))
        self.assertEqual(L["my_setup"], ("wp-content/themes/my/functions.php", 2))
        self.assertEqual(L["parts/card"][0], "wp-content/themes/my/parts/card-big.php")
        self.assertEqual(L["/p.php"][0], "wp-includes/p.php")
        self.assertEqual({k: p[1] for k, p in P.items()}, {"my_setpu": "my_setup"})
        t2 = "<?php add_action('in"
        self.assertIn("init", [x["l"] for x in o.complete(self.d, "a.php", t2 + "');", len(t2))["list"]])

    def test_codeigniter(self):
        o = self.make({"application/config/config.php": "<?php", "application/views/shop/list.php": "", "application/models/Item_model.php": "<?php", "application/helpers/my_helper.php": "<?php", "system/core/CodeIgniter.php": "<?php"})
        t = "<?php\n$this->load->view('shop/list', $d);\n$this->load->view('shop/lsit');\n$this->load->model('item_model');\n$this->load->helper('my');\n$this->load->library('session');\n$x->view('no');\nrequire APPPATH . 'config/config.php';"
        v, L, P = self.go(o, "application/controllers/Shop.php", t)
        self.assertEqual(v["kind"], "ci")
        self.assertEqual({k: f for k, (f, _l) in L.items()}, {"shop/list": "application/views/shop/list.php", "item_model": "application/models/Item_model.php", "my": "application/helpers/my_helper.php", "config/config.php": "application/config/config.php"})
        self.assertEqual({k: p[1] for k, p in P.items()}, {"shop/lsit": "shop/list"})
        t2 = "<?php $this->load->view('"
        self.assertEqual([x["l"] for x in o.complete(self.d, "application/controllers/Shop.php", t2 + "');", len(t2))["list"]], ["shop/list"])

    def test_yii_cake(self):
        o = self.make({"composer.json": '{"require":{"yiisoft/yii2":"*"}}', "views/user-group/index.php": "", "controllers/UserGroupController.php": "<?php"})
        _v, L, P = self.go(o, "controllers/UserGroupController.php", "<?php\nreturn $this->render('index', []);\n$this->render('indx');\n$this->render('@app/views/user-group/index');")
        self.assertEqual(L["index"][0], "views/user-group/index.php")
        self.assertEqual(L["@app/views/user-group/index"][0], "views/user-group/index.php")
        self.assertEqual(P["indx"][1], "index")
        self.tearDown()
        o = self.make({"composer.json": '{"require":{"cakephp/cakephp":"^5"}}', "templates/Articles/view.php": "", "templates/element/box.php": "", "src/Model/Table/UsersTable.php": "<?php"})
        _v, L, P = self.go(o, "src/Controller/ArticlesController.php", "<?php\n$this->render('view');\n$this->fetchTable('Users');\n$this->render('none');")
        self.assertEqual({k: f for k, (f, _l) in L.items()}, {"view": "templates/Articles/view.php", "Users": "src/Model/Table/UsersTable.php"})
        self.assertEqual(P, {})
        self.assertEqual(self.go(o, "templates/Articles/view.php", "<?= $this->element('box') ?>")[1]["box"][0], "templates/element/box.php")


if __name__ == "__main__":
    unittest.main()
