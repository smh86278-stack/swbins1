"""API 응답 모양 지켜보기(apishape.py) 시험 — python -m unittest test_apishape"""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import apishape  # noqa: E402


def order(i, **kw):
    v = {"id": i, "no": "A%d" % i, "price": 1000, "buyer": {"name": "김", "tel": "010"}, "items": [{"sku": "s1", "qty": 1}]}
    v.update(kw)
    return v


class ShapeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="shape-")
        self.p = os.path.join(self.tmp, "s.json")
        self.s = apishape.Shapes(self.p)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def see(self, v, url="https://api.mall.example/v1/orders/123?x=1", status=200):
        return self.s.observe("GET", url, status, json.dumps(v, ensure_ascii=False), "application/json", "test")

    def test_endpoint(self):
        self.assertEqual(apishape.endpoint("get", "https://a.com/v1/orders/123/items/9f86d081884c7d659a2feaa0c55ad015a3bf4f1b?x=1"),
                         "GET a.com/v1/orders/{id}/items/{id}")
        self.assertEqual(apishape.endpoint("POST", "http://a.com"), "POST a.com/")

    def test_changes(self):
        self.assertEqual(self.see(order(1)), [])                       # 처음 — 기준
        self.assertEqual(self.see(order(2, price=1500)), [])          # 값만 다름
        ch = self.see(order(3, price="1500", memo="x"))                 # 타입 바뀜 + 새 필드
        kinds = {(c["kind"], c["path"]) for c in ch}
        self.assertEqual(kinds, {("type", "$.price"), ("added", "$.memo")})
        self.assertEqual(self.see(order(4, price="1500")), [])        # 같은 바뀜은 다시 알리지 않음
        v = order(5)
        del v["buyer"]["tel"]
        ch = self.see(v)
        self.assertIn(("removed", "$.buyer.tel"), {(c["kind"], c["path"]) for c in ch})
        self.assertNotIn("$.memo", [c["path"] for c in ch if c["kind"] == "removed"])   # 늘 있던 게 아니면 빠져도 조용히
        self.assertEqual(self.see(order(6, items=[])), [])              # 배열이 비면 안쪽 필드가 없는 게 당연
        self.assertEqual(self.see(order(7), status=500), [])            # 2xx 만
        self.assertEqual(self.s.observe("GET", "https://a/x", 200, "<html>", "text/html"), [])
        ev = self.s.view()["events"]
        self.assertTrue(ev[0]["breaking"])
        self.assertEqual(ev[0]["ep"], "GET api.mall.example/v1/orders/{id}")
        self.assertNotIn("김", open(self.p, encoding="utf-8").read())      # 값은 남기지 않는다
        again = apishape.Shapes(self.p)                                    # 다시 켜도 기준이 남는다
        self.assertEqual(again.view()["eps"][0]["n"], 6)               # 500 은 세지 않음
        again.reset("GET api.mall.example/v1/orders/{id}")
        self.assertEqual(again.view()["eps"], [])

    def test_new_object_reported_once(self):
        self.see(order(1))
        ch = self.see(order(2, ship={"carrier": "cj", "invoice": "1"}))
        self.assertEqual([c["path"] for c in ch], ["$.ship"])

    def test_spec_diff(self):
        old = {"openapi": "3.0.0", "paths": {
            "/orders": {"get": {"parameters": [{"name": "page", "in": "query"}],
                                "responses": {"200": {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/List"}}}}}}},
            "/old": {"get": {"responses": {"200": {}}}}},
            "components": {"schemas": {"List": {"type": "object", "required": ["orders"], "properties": {
                "orders": {"type": "array", "items": {"$ref": "#/components/schemas/Order"}}}},
                "Order": {"type": "object", "required": ["id"], "properties": {"id": {"type": "integer"}, "price": {"type": "integer"}, "memo": {"type": "string"}}}}}}
        new = json.loads(json.dumps(old))
        del new["paths"]["/old"]
        new["paths"]["/new"] = {"get": {"responses": {"200": {}}}}
        new["paths"]["/orders"]["get"]["parameters"] = [{"name": "page", "in": "query", "required": True}, {"name": "mall", "in": "header", "required": True}]
        o = new["components"]["schemas"]["Order"]["properties"]
        o["price"] = {"type": "string"}
        del o["memo"]
        o["tax"] = {"type": "integer"}
        r = apishape.spec_diff(json.dumps(old), json.dumps(new))
        got = {(x["level"], x["what"].split(" ")[0] + x["what"].split(" ")[1], x["where"]) for x in r}
        self.assertIn(("break", "API가", "GET /old"), got)
        self.assertIn(("info", "새API", "GET /new"), got)
        self.assertIn(("break", "필수요청", "GET /orders · header:mall"), got)
        self.assertIn(("break", "선택이던요청", "GET /orders · query:page"), got)
        self.assertIn(("break", "응답필드가", "GET /orders · $.orders[].memo"), got)
        self.assertTrue(any(x["where"] == "GET /orders · $.orders[].price" and "integer → string" in x["what"] for x in r))
        self.assertIn(("info", "새응답", "GET /orders · $.orders[].tax"), got)
        self.assertEqual(r[0]["level"], "break")
        with self.assertRaises(ValueError):
            apishape.spec_diff("{bad", "{}")


if __name__ == "__main__":
    unittest.main()
