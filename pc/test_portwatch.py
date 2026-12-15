"""작업이 연 포트(portwatch) 시험 — python -m unittest test_portwatch"""
import os
import socket
import subprocess
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import portwatch as pw  # noqa: E402

NETSTAT = """
Active Connections

  Proto  Local Address          Foreign Address        State           PID
  TCP    0.0.0.0:135            0.0.0.0:0              LISTENING       1200
  TCP    127.0.0.1:3000         0.0.0.0:0              LISTENING       501
  TCP    127.0.0.1:3000         127.0.0.1:50000        ESTABLISHED     501
  TCP    [::]:8080              [::]:0                 LISTENING       502
  TCP    127.0.0.1:50000        127.0.0.1:3000         ESTABLISHED     9
"""
LSOF = "p501\nf10\nn127.0.0.1:3000\np777\nf4\nn*:5173\n"


class PortWatchTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(pw.parse_netstat(NETSTAT), {1200: {135}, 501: {3000}, 502: {8080}})
        self.assertEqual(pw.parse_lsof(LSOF), {501: {3000}, 777: {5173}})

    def test_tree_and_ports(self):
        snap = {100: (1, "claude.exe"), 200: (100, "cmd.exe"), 501: (200, "node.exe"), 502: (501, "php.exe"), 900: (1, "other.exe")}
        listen = {501: {3000, 8620}, 502: {8080}, 900: {9999}}
        self.assertEqual(pw.descendants([100], snap), {100, 200, 501, 502})
        r = pw.ports_for({"job1": [100], "job2": [404]}, snap, listen, skip={8620})
        self.assertEqual([x["port"] for x in r["job1"]], [3000, 8080])        # 메신저 포트는 빼고, 남의 것(9999)은 안 섞임
        self.assertEqual(r["job1"][0]["name"], "node.exe")
        self.assertNotIn("job2", r)                                           # 없는 pid

    def test_real_grandchild_server(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        code = "import subprocess,sys;subprocess.run([sys.executable,'-m','http.server',str(%d),'--bind','127.0.0.1'])" % port
        p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            found = []
            for _ in range(40):
                found = pw.ports_for({"k": [p.pid]}).get("k", [])
                if any(x["port"] == port for x in found):
                    break
                time.sleep(0.25)
            self.assertIn(port, [x["port"] for x in found])
            self.assertNotEqual(found[0]["pid"], p.pid)                       # 손자 프로세스가 연 포트를 부모 번호로 찾았다
        finally:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
            else:
                p.kill()
            p.wait(timeout=10)

    def test_watch(self):
        w = pw.Watch(lambda: {"j": [os.getpid()]})
        w.once()
        self.assertEqual(w.err, "")
        self.assertEqual(w.get("없음"), [])


if __name__ == "__main__":
    unittest.main()
