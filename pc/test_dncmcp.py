"""D&C 도구(MCP stdio, dncmcp.py) 시험 — python -m unittest test_dncmcp"""
import http.server
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dncmcp  # noqa: E402


class Fake(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        d = json.loads(self.rfile.read(n))
        if self.headers.get("X-MCP-Token") != "tok":
            code, v = 403, {"error": "forbidden"}
        elif d["tool"] == "terminals":
            code, v = 200, {"text": "t1  살아 있음  npm run dev"}
        else:
            code, v = 400, {"error": "그 터미널이 없습니다"}
        b = json.dumps(v, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


class DncMcpTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        cls.url = "http://127.0.0.1:%d" % cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="dncmcp-")
        self.tok = os.path.join(self.tmp, "t")
        with open(self.tok, "w") as f:
            f.write("tok\n")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_lines(self, msgs, tok=None):
        inp = io.BytesIO(b"".join((json.dumps(m) + "\n").encode() for m in msgs))
        out = io.BytesIO()
        dncmcp.serve(self.url, tok or self.tok, inp, out)
        return [json.loads(x) for x in out.getvalue().decode("utf-8").splitlines()]

    def test_protocol(self):
        r = self.run_lines([
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "terminals", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "terminal_output", "arguments": {"id": "x"}}},
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "rm_rf", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 6, "method": "nope"},
        ])
        self.assertEqual([x["id"] for x in r], [1, 2, 3, 4, 5, 6])           # 알림에는 답하지 않는다
        self.assertEqual(r[0]["result"]["protocolVersion"], "2025-03-26")
        names = [t["name"] for t in r[1]["result"]["tools"]]
        self.assertIn("terminal_output", names)
        self.assertFalse(any(re in n for n in names for re in ("write", "delete", "exec")))   # 읽기만
        self.assertEqual(r[2]["result"]["content"][0]["text"], "t1  살아 있음  npm run dev")
        self.assertTrue(r[3]["result"]["isError"])
        self.assertIn("터미널이 없습니다", r[3]["result"]["content"][0]["text"])
        self.assertEqual(r[4]["error"]["code"], -32602)
        self.assertEqual(r[5]["error"]["code"], -32601)

    def test_messenger_off(self):
        r = self.run_lines([{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "terminals"}}], tok=os.path.join(self.tmp, "없음"))
        self.assertTrue(r[0]["result"]["isError"])
        self.assertIn("꺼져", r[0]["result"]["content"][0]["text"])

    def test_last_lines_and_config(self):
        self.assertEqual(dncmcp.last_lines("a\x1b[31mb\x1b[0m\r\nok 1\nerr 2\nok 3\n\n", 2), "err 2\nok 3")
        self.assertEqual(dncmcp.last_lines("ok 1\nERR 2\nok 3", 10, "err"), "ERR 2")
        with self.assertRaises(ValueError):
            dncmcp.last_lines("x", 5, "(")
        p = dncmcp.config_file(os.path.join(self.tmp, "c", "m.json"), 8620, self.tok)
        srv = json.load(open(p, encoding="utf-8"))["mcpServers"]["dnc"]
        self.assertEqual(srv["args"][-3:], ["--mcp", "http://127.0.0.1:8620", self.tok])

    def test_real_process(self):
        """진짜 프로세스로 — 줄 단위 stdin/stdout(윈도 줄바꿈·UTF-8)."""
        cmd = dncmcp.command(int(self.url.rsplit(":", 1)[1]), self.tok)
        msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "terminals", "arguments": {}}}]
        p = subprocess.run(cmd, input=b"".join((json.dumps(m) + "\r\n").encode() for m in msgs), capture_output=True, timeout=30)
        rows = [json.loads(x) for x in p.stdout.decode("utf-8").splitlines() if x.strip()]
        self.assertEqual(rows[1]["result"]["content"][0]["text"], "t1  살아 있음  npm run dev")


if __name__ == "__main__":
    unittest.main()
