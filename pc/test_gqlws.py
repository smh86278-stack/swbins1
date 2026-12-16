# -*- coding: utf-8 -*-
"""작업대 .http 의 GraphQL(gqlhttp.js) · WebSocket(wsclient.py) · 여러 DB 한 SQL(multidb.py) · 그림 diff(ide.image_pair) 시험."""
import base64
import hashlib
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ide  # noqa: E402
import multidb  # noqa: E402
import wsclient  # noqa: E402

JS = r"""
const G = require(process.argv[1]), A = require('assert');
const N = (kind, name, ofType) => ({ kind, name, ofType: ofType || null }), NN = t => N('NON_NULL', null, t), LI = t => N('LIST', null, t);
const F = (name, type, args, dep) => ({ name, type, args: args || [], isDeprecated: !!dep, deprecationReason: dep }), AR = (name, type) => ({ name, type, defaultValue: null });
const S = G.schema({ data: { __schema: { queryType: { name: 'Query' }, mutationType: null, types: [
  { kind: 'OBJECT', name: 'Query', fields: [F('user', N('OBJECT', 'User'), [AR('id', NN(N('SCALAR', 'ID'))), AR('role', N('ENUM', 'Role'))]), F('users', LI(N('OBJECT', 'User')), [AR('where', N('INPUT_OBJECT', 'Where'))])] },
  { kind: 'OBJECT', name: 'User', fields: [F('id', NN(N('SCALAR', 'ID'))), F('name', N('SCALAR', 'String')), F('old', N('SCALAR', 'String'), [], 'name 으로'), F('friends', LI(N('OBJECT', 'User')))] },
  { kind: 'ENUM', name: 'Role', enumValues: [{ name: 'ADMIN' }, { name: 'USER' }] }, { kind: 'INPUT_OBJECT', name: 'Where', inputFields: [AR('name', N('SCALAR', 'String')), AR('role', N('ENUM', 'Role'))] },
  { kind: 'SCALAR', name: 'ID' }, { kind: 'SCALAR', name: 'String' }, { kind: 'INTERFACE', name: 'Node', fields: [F('id', N('SCALAR', 'ID'))] } ] } } });
const P = q => G.walk(q, S).probs.map(p => q.slice(p[0], p[1]) + '|' + p[3]);
A.deepStrictEqual(P('query A($id: ID!) { u: user(id: $id, role: ADMIN) { id name friends { id __typename } ...X ... on User { name } } users(where: {name: "a", role: USER}) { id } } fragment X on User { id }'), []);
A.deepStrictEqual(P('{ usr { id } user(id: 1) { nme } }'), ['usr|user', 'nme|name']);
A.deepStrictEqual(P('{ user { id } }'), ['user|']);
A.deepStrictEqual(P('{ user(id: 1, rol: ADMIN) { id } }'), ['rol|role']);
A.deepStrictEqual(P('{ user(id: 1, role: ADMN) { id } }'), ['ADMN|ADMIN']);
A.deepStrictEqual(P('{ users(where: {nam: "x"}) { id } }'), ['nam|name']);
A.deepStrictEqual(P('{ users }'), ['users|']); A.deepStrictEqual(P('{ user(id: 1) { id { x } } }'), ['id|']);
A.deepStrictEqual(P('{ user(id: 1) { old } }'), ['old|']); A.deepStrictEqual(P('query { user(id: $z) { id } }'), ['$z|']);
A.deepStrictEqual(P('{ user(id: "{{uid}}") { id } }'), []);
A.deepStrictEqual(P('query($w: Wher) { users(where: $w) { id } }'), ['Wher|Where']);
const C = q => { const o = q.indexOf('^'), r = G.complete(q.replace('^', ''), o, S); return r.list.map(x => x.l); };
A.deepStrictEqual(C('{ us^ }'), ['user', 'users', '__typename']); A.deepStrictEqual(C('{ user(id: 1) { fr^ } }'), ['id', 'name', 'old', 'friends', '__typename']);
A.deepStrictEqual(C('{ user(^) }'), ['id', 'role']); A.deepStrictEqual(C('{ user(id: 1, role: ^'), ['ADMIN', 'USER']); A.deepStrictEqual(C('{ users(where: { ^ }) }'), ['name', 'role']);
A.deepStrictEqual(C('{ user(id: 1) { ... on ^ } }'), ['Query', 'User', 'Node']); A.deepStrictEqual(C('^'), ['query']);
A.ok(G.complete('{ u', 3, S).list[0].s.startsWith('user(id: ${1}) {'));
const q1 = 'query Two($a: Int) {\n  x\n}\n\n{\n  "a": 1\n}'; A.deepStrictEqual(G.toPost(q1), { query: 'query Two($a: Int) {\n  x\n}', variables: { a: 1 }, operationName: 'Two' });
A.deepStrictEqual(G.toPost('{ a { b } }'), { query: '{ a { b } }' }); A.throws(() => G.toPost('{ a }\n\n{ "x": }'), /변수/); A.throws(() => G.toPost(''), /비었/);
A.deepStrictEqual(G.wsSteps('{"a":1}\n=== wait-for-server\n=== wait-for-server\nb\nc\n===\nd'), [{ send: '{"a":1}' }, { wait: 1 }, { wait: 1 }, { send: 'b\nc' }, { send: 'd' }]);
console.log('ok');
"""


class WsServer:
    """받은 글을 echo: 로 돌려주는 아주 작은 서버. 「split」 은 조각으로, 「bye」 는 닫기, graphql 이면 ack·next."""

    def __init__(self):
        self.s = socket.create_server(("127.0.0.1", 0))
        self.port, self.req, self.pong = self.s.getsockname()[1], "", False
        threading.Thread(target=self.loop, daemon=True).start()

    def loop(self):
        while True:
            try:
                c, _a = self.s.accept()
            except OSError:
                return
            threading.Thread(target=self.one, args=(c,), daemon=True).start()

    def one(self, c):
        f, req = c.makefile("rb"), b""
        while not req.endswith(b"\r\n\r\n"):
            req += f.readline()
        self.req = req.decode()
        if "GET /no" in self.req:
            c.sendall(b"HTTP/1.1 401 Unauthorized\r\nContent-Length: 4\r\n\r\nnope")
            return c.close()
        key = [x.split(": ")[1] for x in self.req.split("\r\n") if x.lower().startswith("sec-websocket-key")][0]
        acc = base64.b64encode(hashlib.sha1((key + wsclient.GUID).encode()).digest()).decode()
        c.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: %s\r\n\r\n" % acc).encode())
        c.sendall(wsclient.frame(9, b"hi", False))
        try:
            while True:
                _fin, op, d = wsclient.read_frame(f)
                t = d.decode("utf-8", "replace")
                if op == 10:
                    self.pong = d == b"hi"
                elif op == 8:
                    return c.close()
                elif t == "split":
                    c.sendall(bytes([0x01, 2]) + b"ab" + bytes([0x80, 2]) + b"cd")
                elif t == "bye":
                    c.sendall(wsclient.frame(8, b"\x03\xe8done", False))
                elif '"connection_init"' in t:
                    c.sendall(wsclient.frame(1, b'{"type":"connection_ack"}', False))
                elif '"subscribe"' in t:
                    for n in (1, 2):
                        c.sendall(wsclient.frame(1, b'{"type":"next","payload":{"data":{"n":%d}}}' % n, False))
                else:
                    c.sendall(wsclient.frame(1, ("echo:" + t).encode(), False))
        except (EOFError, OSError):
            pass


class GqlWsTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "node 가 없음")
    def test_js(self):
        r = subprocess.run([shutil.which("node"), "-e", JS, os.path.join(HERE, "gqlhttp.js")], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def until(self, f):
        end = time.time() + 8
        while time.time() < end and not f():
            time.sleep(0.02)
        self.assertTrue(f())

    def test_ws(self):
        sv, h = WsServer(), wsclient.Hub()
        u = "ws://127.0.0.1:%d/x?a=1" % sv.port
        c = h.open({"url": u, "headers": {"Authorization": "Bearer z", "Content-Type": "x"}, "steps": [{"send": "가나다"}, {"wait": 1}, {"send": "x" * 70000}]})
        self.until(lambda: len([m for m in h.view(c["id"])["list"] if m["d"] == "in"]) == 2)
        v = h.view(c["id"])["list"]
        self.assertEqual([m["d"] for m in v], ["out", "in", "out", "in"])
        self.assertEqual(v[1]["text"], "echo:가나다")
        self.assertEqual(v[3]["size"], 70005)
        self.until(lambda: sv.pong)                                    # 바쁜 PC 에서는 pong 이 조금 늦게 온다
        self.assertIn("Authorization: Bearer z", sv.req)
        self.assertNotIn("Content-Type", sv.req)
        self.assertIn("GET /x?a=1 ", sv.req)
        h.get(c["id"]).send("split")
        self.until(lambda: h.view(c["id"], 4)["list"][-1]["text"] == "abcd")
        h.get(c["id"]).send("bye")
        self.until(lambda: h.view(c["id"])["state"] == "closed")
        self.assertIn("1000 done", h.view(c["id"])["why"])
        with self.assertRaises(ValueError):
            h.get(c["id"]).send("x")
        with self.assertRaisesRegex(ValueError, "401"):
            h.open({"url": "ws://127.0.0.1:%d/no" % sv.port})
        with self.assertRaises(ValueError):
            h.open({"url": "http://127.0.0.1/"})

    def test_once_and_graphql(self):
        sv, h = WsServer(), wsclient.Hub()
        u = "ws://127.0.0.1:%d/" % sv.port
        r = h.once({"url": u, "steps": [{"send": "1"}, {"wait": 1}]})
        self.assertEqual((r["status"], r["body"]), (101, "echo:1"))
        r = h.once({"url": u, "proto": "graphql-transport-ws", "steps": [{"send": json.dumps({"type": "subscribe", "id": "1"})}]})
        self.assertEqual([x["type"] for x in json.loads(r["body"])], ["connection_ack", "next", "next"])
        self.assertIn("Sec-WebSocket-Protocol: graphql-transport-ws", sv.req)


class MultiDbTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="mdb-")
        for n, sql in (("a.db", "CREATE TABLE users(id INTEGER PRIMARY KEY, name TEXT); INSERT INTO users VALUES (1,'가'),(2,'나');"), ("b.sqlite", "CREATE TABLE orders(id, user_id, price); INSERT INTO orders VALUES (1,1,10),(2,1,5),(3,2,7);")):
            c = sqlite3.connect(os.path.join(self.d, n))
            c.executescript(sql)
            c.close()
        with open(os.path.join(self.d, "p.csv"), "wb") as f:
            f.write("코드,등급,점수\r\n001,좋음,3\r\n2,\"나,쁨\",4\r\n".encode("cp949"))
        self.s = [{"name": "a", "kind": "sqlite", "root": "r", "path": "a.db"}, {"name": "shop", "kind": "sqlite", "root": "r", "path": "b.sqlite"}, {"name": "엑셀", "kind": "csv", "root": "r", "path": "p.csv"}]
        self.r = lambda k: self.d

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def q(self, sql, s=None):
        return multidb.query(sql, s or self.s, self.r)

    def test_join(self):
        r = self.q("SELECT u.name, sum(o.price) AS 합 FROM a.users u JOIN shop.orders o ON o.user_id = u.id GROUP BY 1 ORDER BY 2 DESC;")
        self.assertEqual((r["cols"], r["rows"]), (["name", "합"], [["가", 15], ["나", 7]]))
        r = self.q("SELECT 코드, 점수 FROM 엑셀.data ORDER BY 점수")
        self.assertEqual(r["rows"], [["001", 3], ["2", 4]])
        self.assertEqual(r["notes"][0]["n"], 2)
        r = self.q("SELECT s.id, u.name FROM shop('SELECT id, user_id FROM orders WHERE price > 6') s JOIN a.users u ON u.id = s.user_id ORDER BY 1")
        self.assertEqual(r["rows"], [[1, "가"], [3, "나"]])
        ts = {t["name"]: t for t in multidb.tables(self.s, self.r)}
        self.assertEqual(set(ts), {"a.users", "shop.orders", "엑셀.data"})

    def test_read_only(self):
        for bad in ("DELETE FROM a.users", "WITH x AS (SELECT 1) DELETE FROM a.users", "ATTACH 'z.db' AS z", "PRAGMA a.journal_mode=DELETE", "SELECT * FROM a.users; DROP TABLE a.users"):
            with self.assertRaises((ValueError, sqlite3.Warning), msg=bad):
                self.q(bad)
        with self.assertRaises(ValueError):
            self.q("SELECT 1", [dict(self.s[0], name="main")])
        with self.assertRaises(ValueError):
            self.q("SELECT * FROM a.nope")
        self.assertEqual(self.q("SELECT count(*) FROM a.users")["rows"], [[2]])

    def test_mysql_columns_and_limit(self):
        """MySQL 흉내 — 쓰인 열만, 한도까지만 읽는다."""
        log = []

        class Cur:
            description = [("id",), ("price",)]

            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass

            def execute(self, sql, a=None):
                log.append(sql)
                self.rows = [("Orders", "id", "PRI"), ("Orders", "price", ""), ("Orders", "memo", "")] if "information_schema" in sql and a == ("orders",) else [] if "information_schema" in sql else [(i, i * 2) for i in range(50)]

            def fetchall(self):
                return self.rows

            def fetchmany(self, n):
                r, self.rows = self.rows[:n], self.rows[n:]
                return r

        class Con:
            def cursor(self):
                return Cur()

            def rollback(self):
                pass
            close = rollback
        old, ide._mysql = ide._mysql, lambda *a: Con()
        try:
            s = [self.s[0], {"name": "my", "kind": "mysql", "conn": {}}]
            r = multidb.query("SELECT u.name, o.price FROM a.users u JOIN my.orders o ON o.id = u.id", s, self.r, rows_max=10)
            self.assertEqual(r["rows"], [["가", 2], ["나", 4]])
            self.assertIn("SELECT `id`, `price` FROM `Orders` LIMIT 11", log)
            self.assertEqual((r["notes"][0]["n"], r["notes"][0]["more"]), (10, True))
            self.assertIn("3열 중 2열만", r["notes"][0]["part"])
        finally:
            ide._mysql = old


class ImagePairTest(unittest.TestCase):
    def test_pair(self):
        d = tempfile.mkdtemp(prefix="imgd-")
        try:
            g = lambda *a: subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@t"] + list(a), check=True, capture_output=True)  # noqa: E731
            g("init", "-q")
            os.mkdir(os.path.join(d, "i"))
            p = os.path.join(d, "i", "한 글.png")
            with open(p, "wb") as f:
                f.write(b"\x89PNG\r\n\0")
            g("add", ".")
            g("commit", "-qm", "x")
            with open(p, "wb") as f:
                f.write(b"\x89PNG\r\n\x002")
            v = ide.image_pair(d, "i/한 글.png")
            self.assertEqual((v["a"]["size"], v["b"]["size"]), (7, 8))
            os.remove(p)
            self.assertIsNone(ide.image_pair(d, "i/한 글.png")["b"])
            with self.assertRaises(ValueError):
                ide.image_pair(d, "i/한 글.png", "--output=x")
            with self.assertRaises(ValueError):
                ide.image_pair(d, "a.txt")
        finally:
            subprocess.run(["cmd", "/c", "rd", "/s", "/q", d], capture_output=True) if os.name == "nt" else shutil.rmtree(d, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
