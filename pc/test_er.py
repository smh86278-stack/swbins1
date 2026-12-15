"""작업대 ER 그림(ide.db_schema·guess_rels) 시험 — python -m unittest test_er"""
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ide  # noqa: E402


class ErTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="er-")
        c = sqlite3.connect(os.path.join(self.tmp, "shop.db"))
        c.executescript("""
CREATE TABLE customers(id INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE orders(id INTEGER PRIMARY KEY, customer_id INTEGER REFERENCES customers(id), mall_id INTEGER, created TEXT);
CREATE TABLE malls(id INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE order_items(id INTEGER PRIMARY KEY, order_id INTEGER, product_no INTEGER, a INTEGER, b INTEGER,
  FOREIGN KEY(a, b) REFERENCES pairs(x, y), FOREIGN KEY(order_id) REFERENCES orders(id));
CREATE TABLE tb_product(product_no INTEGER PRIMARY KEY, title TEXT);
CREATE TABLE categories(id INTEGER PRIMARY KEY, parent_id INTEGER, category_id INTEGER);
CREATE VIEW v_orders AS SELECT * FROM orders;
""")
        c.close()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_schema(self):
        r = ide.db_schema("sqlite", self.tmp, "shop.db")
        fk = {(x["from"], tuple(x["cols"]), x["to"]) for x in r["rels"] if not x.get("guess")}
        self.assertIn(("orders", ("customer_id",), "customers"), fk)
        self.assertIn(("order_items", ("a", "b"), "pairs"), fk)                     # 여러 열 FK 는 하나로
        guess = {(x["from"], x["cols"][0], x["to"]) for x in r["rels"] if x.get("guess")}
        self.assertIn(("orders", "mall_id", "malls"), guess)
        self.assertIn(("order_items", "product_no", "tb_product"), guess)           # tb_ 앞붙이·같은 이름 키
        self.assertNotIn(("orders", "customer_id", "customers"), guess)             # FK 가 있는 열은 추정 안 함
        self.assertFalse(any(x["from"] == "v_orders" for x in r["rels"]))            # 뷰에서는 추정 안 함
        self.assertFalse(any(x["from"] == "categories" and x["to"] == "categories" for x in r["rels"] if x.get("guess")))   # 자기 자신은 추정 안 함
        self.assertEqual(len(ide.db_schema("sqlite", self.tmp, "shop.db", guess=False)["rels"]), 3)

    def test_singular(self):
        self.assertEqual([ide._singular(x) for x in ("categories", "boxes", "orders", "class", "user")], ["category", "box", "order", "class", "user"])


if __name__ == "__main__":
    unittest.main()
