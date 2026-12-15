"""작업대 의존성 그래프(depgraph) 시험 — python -m unittest test_depgraph"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import depgraph as dg  # noqa: E402

FILES = {
    "src/Web/OrderPage.php": "<?php\nnamespace App\\Web;\nuse App\\Svc\\{OrderSvc, Mailer as M};\n// new \\App\\Db\\Conn\n$s = 'new Nope()';\nclass OrderPage extends Base implements \\Countable {\n  function a() { return new OrderSvc(M::send()); }\n}\n",
    "src/Web/Base.php": "<?php\nnamespace App\\Web;\nabstract class Base { use Tr; }\n",
    "src/Web/Tr.php": "<?php\nnamespace App\\Web;\ntrait Tr {}\n",
    "src/Svc/OrderSvc.php": "<?php\nnamespace App\\Svc;\nuse App\\Db\\Conn;\nclass OrderSvc { const X = Conn::class; }\n",
    "src/Svc/Mailer.php": "<?php\nnamespace App\\Svc;\nclass Mailer {}\n",
    "src/Db/Conn.php": "<?php\nnamespace App\\Db;\nclass Conn { function p() { return \\App\\Web\\Tr::class; } function q() { return new \\App\\Svc\\OrderSvc; } }\n",
    "old/list.php": "<?php\nrequire_once dirname(__FILE__) . '/../lib/common.php';\ninclude 'foot.php';\nrequire ROOT . '/lib/db.php';\ninclude $x;\n$a = new Legacy();\n",
    "old/foot.php": "<?php echo 1;",
    "lib/common.php": "<?php\nclass Legacy {}\n",
    "lib/db.php": "<?php\n",
    "js/a.ts": "import { b } from './b';\nexport * from '../js/c';\n// import './no'\n",
    "js/b.tsx": "const c = require('./c/index.js');\n",
    "js/c/index.js": "import './../a';\nimport x from 'react';\n",
    "py/pk/__init__.py": "",
    "py/pk/m.py": "from . import n\nfrom .n import (f,\n  g)\nimport os\n",
    "py/pk/n.py": "",
    "py/main.py": "import pk.m as m\n",
}


class DepTest(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        for n, s in FILES.items():
            p = os.path.join(self.t.name, n)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                f.write(s)
        self.e, cut = dg.Graph().build(self.t.name)
        self.assertFalse(cut)

    def test_edges(self):
        w = {k: sorted(v) for k, v in self.e.items()}
        self.assertEqual(w["src/Web/OrderPage.php"], ["src/Svc/Mailer.php", "src/Svc/OrderSvc.php", "src/Web/Base.php"])
        self.assertEqual(w["src/Web/Base.php"], ["src/Web/Tr.php"])
        self.assertEqual(w["old/list.php"], ["lib/common.php", "lib/db.php", "old/foot.php"])
        self.assertEqual(w["js/a.ts"], ["js/b.tsx", "js/c/index.js"])
        self.assertEqual((w["js/b.tsx"], w["js/c/index.js"]), (["js/c/index.js"], ["js/a.ts"]))
        self.assertEqual((w["py/pk/m.py"], w["py/main.py"]), (["py/pk/n.py"], ["py/pk/m.py"]))
        self.assertEqual(self.e["src/Web/OrderPage.php"]["src/Svc/OrderSvc.php"], 3)

    def test_cycles_impact(self):
        v = dg.summary(self.t.name, self.e, False)
        self.assertEqual([c["files"] for c in v["cycles"]], [["js/a.ts", "js/b.tsx", "js/c/index.js"], ["src/Db/Conn.php", "src/Svc/OrderSvc.php"]])
        self.assertEqual([(r["from"], r["to"]) for r in v["cycles"][1]["ring"]], [("src/Db/Conn.php", "src/Svc/OrderSvc.php"), ("src/Svc/OrderSvc.php", "src/Db/Conn.php")])
        self.assertTrue(any({"src/Db", "src/Svc"} <= set(c) for c in v["gcycles"]))
        i = {x["path"]: x["d"] for x in dg.impact(self.e, ["src/Db/Conn.php"])}
        self.assertEqual(i, {"src/Svc/OrderSvc.php": 1, "src/Web/OrderPage.php": 2})
        self.assertEqual(len(dg.pair(self.e, "src/Web", "src/Svc", 2)), 2)

    def test_rules(self):
        self.assertEqual(dg.rules(self.t.name), (None, ""))
        dg.make_rules(self.t.name, self.e)
        self.assertEqual(dg.summary(self.t.name, self.e, False)["nvio"], 0)        # 견본은 지금 모습 그대로
        p = os.path.join(self.t.name, ".claude", "layers.json")
        with open(p, encoding="utf-8") as f:
            r = json.load(f)
        r["allow"]["src/Db"] = []
        with open(p, "w", encoding="utf-8") as f:
            json.dump(r, f)
        v = dg.summary(self.t.name, self.e, False)["vio"]
        self.assertEqual({(x["from"], x["to"]) for x in v}, {("src/Db/Conn.php", "src/Web/Tr.php"), ("src/Db/Conn.php", "src/Svc/OrderSvc.php")})


if __name__ == "__main__":
    unittest.main()
