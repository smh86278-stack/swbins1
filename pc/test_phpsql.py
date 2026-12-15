# -*- coding: utf-8 -*-
"""phpsql.py 시험 — PHP 문자열 안 SQL 찾기 · DB 구조와 맞춰 보기 · 자동 완성."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import phpsql  # noqa: E402


def T(name, cols, pk="id"):
    return {"name": name, "type": "table", "cols": [{"name": c, "type": "int", "pk": c == pk} for c in cols.split()]}


DB = [T("orders", "id user_id status amount created_at"), T("users", "id name email status"), T("order_items", "id order_id sku qty")]
RELS = [{"from": "orders", "cols": ["user_id"], "to": "users", "to_cols": ["id"], "guess": True}]


def probs(php, db=DB):
    s = "<?php\n" + php
    return [(s[a:b], m, to) for a, b, m, to in phpsql.scan(s, db)["probs"]]


def names(php):
    i = php.index("|")
    s = "<?php\n" + php.replace("|", "", 1)
    r = phpsql.complete(s, i + 6, DB, RELS)
    return [o.get("i") or o["l"] for o in r["list"]], s[r["from"]:i + 6] if r["list"] else None


class PhpSqlTest(unittest.TestCase):
    def test_find(self):
        n = lambda p: [st.text() for st in phpsql.statements("<?php\n" + p)]  # noqa: E731
        self.assertEqual(n("$a = 'SELECT * FROM orders WHERE id = ' . $id . ' LIMIT 1';"), ["SELECT * FROM orders WHERE id = $id LIMIT 1"])
        self.assertEqual(n('$a = "SELECT * FROM {$this->t["x"]} WHERE a = $b[0] AND c = \'$d->e\'";'), ["SELECT * FROM $this->t[\"x\"] WHERE a = $b[0] AND c = '$d->e'"])
        self.assertEqual(n("$q = <<<SQL\n  SELECT id\n  FROM orders\n  SQL;\n$z = 1;"), ["SELECT id\n  FROM orders"])
        self.assertEqual(n('$s = "SELECT * FROM orders"; if ($x) { $s .= " WHERE id = 1"; } $s .= " LIMIT 5";'), ["SELECT * FROM orders WHERE id = 1 LIMIT 5"])
        self.assertEqual(n('$this->sql = "DELETE FROM orders"; $this->sql .= " WHERE id = 1"; $t = "x"; $t .= " WHERE y";'), ["DELETE FROM orders WHERE id = 1"])
        self.assertEqual(n('$s = "SELECT * FROM orders"; $s = $s . " LIMIT 1"; $s = "hello"; $s .= " world";'), ["SELECT * FROM orders LIMIT 1"])
        for no in ("echo 'Select a file from the list';", "$x = 'select one from here';", "// 'SELECT * FROM a'\n$x = 1;", "$x = 'Update the settings';", "echo 'delete this';", "$a = ['update' => 'set']; "):
            self.assertEqual(n(no), [], no)
        self.assertEqual(n("?> 'SELECT * FROM a' <?php $q = 'select id from b where c = 1';"), ["select id from b where c = 1"])

    def test_ok_sql_is_quiet(self):
        """맞는 SQL 에는 아무 말도 하지 않는다."""
        for q in ("SELECT o.id, u.name n, COUNT(*) AS cnt FROM orders o LEFT JOIN users AS u ON u.id = o.user_id WHERE o.status IN ('a','b') GROUP BY o.id HAVING cnt > 1 ORDER BY cnt DESC LIMIT 10, 5",
                  "SELECT id, (SELECT COUNT(*) FROM order_items i WHERE i.order_id = orders.id) c FROM orders ORDER BY c",
                  "SELECT x.total FROM (SELECT SUM(amount) total FROM orders) x WHERE x.total > 3",
                  "INSERT INTO orders (user_id, status) VALUES (1, 'a'), (2, NOW()) ON DUPLICATE KEY UPDATE status = VALUES(status)",
                  "UPDATE orders o JOIN users u ON u.id = o.user_id SET o.status = 'x', amount = amount + 1 WHERE u.email LIKE '%@a.com'",
                  "DELETE FROM orders WHERE created_at < DATE_SUB(NOW(), INTERVAL 30 DAY)", "DELETE o FROM orders o WHERE o.id = 1",
                  "WITH t AS (SELECT id FROM orders) SELECT t.id FROM t", "SELECT EXTRACT(YEAR FROM created_at) y FROM orders", "SELECT * FROM other.tbl WHERE foo = 1",
                  "SELECT `id`, `status` FROM `orders` WHERE `user_id` = :uid AND amount > ? FOR UPDATE", "SELECT id FROM orders UNION ALL SELECT id FROM users ORDER BY id",
                  "SELECT o.*, CASE WHEN o.amount > 1 THEN 'a' ELSE 'b' END grade FROM orders o, users u WHERE u.id = o.user_id", "SELECT name FROM users JOIN orders USING (id) WHERE id = 1",
                  "CREATE TABLE zzz (id int, foo int)", "SELECT 1 FROM orders -- foo.bar\n WHERE id = 1", "SELECT o. FROM orders o",
                  "INSERT INTO users (name, email) VALUES (1, 2) AS n ON DUPLICATE KEY UPDATE email = n.email"):
            self.assertEqual(probs("$q = \"%s\";" % q), [], q)
        for p in ("$q = 'SELECT o.id FROM \"orders\" o WHERE o.status = 1';", '$q = "SELECT * FROM {$t} WHERE foo = 1";', '$q = "SELECT $cols FROM orders WHERE $where";', "$q = 'SELECT * FROM ' . PREFIX . 'orders WHERE foo = 1';", "$q = sprintf('SELECT * FROM %s WHERE x = %d', $t, 1);",
                  '$q = "INSERT INTO orders ($cols) VALUES ($vals)";', '$q = "SELECT * FROM orders o $join WHERE x.foo = 1";', '$q = "SELECT * FROM orders WHERE user_$k = 1";'):
            self.assertEqual(probs(p), [], p)

    def test_problems(self):
        self.assertEqual(probs('$q = "SELECT * FROM ordres WHERE foo = 1";'), [("ordres", "DB 에 없는 표입니다: ordres", "orders")])
        self.assertEqual(probs("$q = 'SELECT o.statu FROM orders o WHERE o.id = ' . $x . ' AND o.usr_id = 1';"),
                         [("statu", "orders 표에 없는 칸입니다: statu", "status"), ("usr_id", "orders 표에 없는 칸입니다: usr_id", "user_id")])
        self.assertEqual(probs('$q = "SELECT emial FROM users";'), [("emial", "users 에 없는 칸입니다: emial", "email")])
        self.assertEqual([p[0] for p in probs('$q = "SELECT x.id FROM orders o";')], ["x"])
        self.assertEqual(probs("$q = 'SELECT o.id FROM \"ordres\" o';"), [('"ordres"', "DB 에 없는 표입니다: ordres", "")])
        self.assertEqual([p[0] for p in probs('$q = "SELECT status FROM orders o JOIN users u ON u.id = o.user_id";')], ["status"])       # 어느 표인지 모름
        glued = probs('$q = "SELECT * FROM orders" . "WHERE id = 1";')
        self.assertEqual((len(glued), glued[0][0]), (1, "orders"))                          # 두 글에 걸치면 앞 글 쪽에 표시
        self.assertIn("띄어쓰기", glued[0][1])
        self.assertEqual([p[1] for p in probs('$q = "INSERT INTO orders (user_id, status) VALUES (1, 2, 3)";')], ["칸은 2개인데 값은 3개입니다"])
        self.assertEqual([p[0] for p in probs('$s = "SELECT * FROM orders o"; $s .= " WHERE o.nope = 1";')], ["nope"])                  # .= 로 이은 뒤쪽도
        self.assertEqual([p[0] for p in probs('/* 🙂 */ $q = "UPDATE users SET nmae = 1";'.replace("🙂", "그"))], ["nmae"])

    def test_utf16_positions(self):
        s = '<?php $e = "🙂🙂"; $q = "SELECT 한글, emial FROM users";'
        p = [x for x in phpsql.scan(s, DB)["probs"] if "emial" in x[2]][0]
        self.assertEqual(s.encode("utf-16-le")[p[0] * 2:p[1] * 2].decode("utf-16-le"), "emial")

    def test_complete(self):
        self.assertEqual(names('$q = "SELECT * FROM |";'), (["orders", "users", "order_items"], ""))
        self.assertEqual(names('$q = "SELECT * FROM or|";')[1], "or")
        self.assertEqual(names('$q = "SELECT o.| FROM orders o";'), (["id", "user_id", "status", "amount", "created_at"], ""))
        self.assertEqual(names('$s = "SELECT * FROM users u"; $s .= " WHERE u.na|";')[0], ["id", "name", "email", "status"])
        self.assertEqual(names('$q = "SELECT * FROM orders o JOIN users u ON |";')[0][0], "o.user_id = u.id")
        self.assertIn("u.email", names('$q = "SELECT * FROM orders o JOIN users u ON u.id = o.user_id WHERE |";')[0])
        self.assertEqual(names('$q = "INSERT INTO users (|) VALUES ()";')[0][:4], ["id", "name", "email", "status"])
        self.assertEqual(names('$q = "SELECT * FROM users WHERE |";')[0][:4], ["id", "name", "email", "status"])
        self.assertEqual(names('$q = "SELECT * FROM users WHERE name = \'|\'";')[0], [])
        self.assertEqual(names('$q = "hello |";')[0], [])
        self.assertEqual(names('foo(|);')[0], [])

    def test_hover_and_at(self):
        s = '<?php $q = "SELECT u.email FROM users u WHERE id = $id";'
        self.assertIn("**users**.`email`", phpsql.hover(s, s.index("email") + 1, DB)["md"])
        self.assertIn("🔑 `id`", phpsql.hover(s, s.index("users") + 1, DB)["md"])
        self.assertEqual(phpsql.hover(s, 2, DB), {})
        self.assertEqual(phpsql.at(s, s.index("email")), "SELECT u.email FROM users u WHERE id = $id")

    def test_broken_input(self):
        for s in ("", "<?php", "<?php $a = \"SELECT * FROM", "<?php $a = 'SELECT (((( FROM", "<?php <<<SQL\nSELECT * FROM", "<?php $a = \"SELECT {$x", "<?php $a = \"SELECT * FROM a,,, JOIN JOIN ON . . )))\";", "<?php ?>", "<?php $a = 'INSERT INTO orders (a' . "):
            phpsql.scan(s, DB)
            for i in range(0, len(s) + 1, 3):
                phpsql.complete(s, i, DB, RELS)
                phpsql.hover(s, i, DB)


if __name__ == "__main__":
    unittest.main()
