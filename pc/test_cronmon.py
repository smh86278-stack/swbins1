"""작업대 cron 모니터(cronmon) 시험 — python -m unittest test_cronmon"""
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cronmon as cm  # noqa: E402

N = datetime(2026, 12, 15, 10, 7)                                  # 화요일


class CronTest(unittest.TestCase):
    def test_expr(self):
        f = lambda s, st=-1, n=N: (lambda d: d and d.strftime("%m-%d %H:%M"))(cm.around(cm.parse_expr(s), n, st))  # noqa: E731
        self.assertEqual(f("*/5 * * * *"), "12-15 10:05")
        self.assertEqual(f("*/5 * * * *", 1), "12-15 10:10")
        self.assertEqual(f("0 9 * * mon-fri", -1, datetime(2026, 12, 13, 1, 0)), "12-11 09:00")
        self.assertEqual(f("@monthly", 1), "01-01 00:00")
        self.assertEqual(f("0 0 13 * 5"), "12-13 00:00")           # 날·요일 둘 다 적으면 어느 쪽이든
        self.assertEqual(f("0 0 * * 7"), "12-13 00:00")
        self.assertIsNone(f("0 0 30 2 *"))
        self.assertEqual(cm.runs_between(cm.parse_expr("0 * * * *"), datetime(2026, 12, 15, 6, 30), N), 4)
        for bad in ("* * * *", "61 * * * *", "a * * * *"):
            with self.assertRaises((ValueError, KeyError)):
                cm.parse_expr(bad)

    def test_log(self):
        g = lambda c, home="/home/w", **e: cm.log_of({"cmd": c, "env": e}, N, home)  # noqa: E731
        self.assertEqual(g("php a.php >> /l/a.log 2>&1"), "/l/a.log")
        self.assertEqual(g("cd /app && php a.php > logs/a-$(date +\\%Y\\%m\\%d).log"), "/app/logs/a-20261215.log")
        self.assertEqual(g("php a.php >/dev/null 2>&1"), "")
        self.assertEqual(g("php a.php > /dev/null 2>> $L/e.log", L="/v"), "/v/e.log")
        self.assertEqual(g("php a.php | tee -a ~/x.log"), "/home/w/x.log")
        self.assertEqual(g("php a.php"), "")
        self.assertEqual(g("php a.php >> $(hostname).log"), "")

    def test_local(self):
        with tempfile.TemporaryDirectory() as r:
            os.makedirs(os.path.join(r, "batch"))
            open(os.path.join(r, "batch", "a.php"), "w").close()
            now = datetime.now()
            now = now.replace(minute=now.minute // 10 * 10 + 7)                  # 10분 일의 차례 바로 뒤(3분)엔 「기다림」 이라 늘 차례 7분 뒤로 본다
            at = now.timestamp()
            with open(os.path.join(r, "ok.log"), "w") as f:
                f.write("done 0 errors\n")
            with open(os.path.join(r, "bad.log"), "w") as f:
                f.write("PHP Fatal error: x\n")
            with open(os.path.join(r, "old.log"), "w") as f:
                f.write("x\n")
            for n, s in (("ok.log", 5), ("bad.log", 5), ("old.log", 7300)):
                os.utime(os.path.join(r, n), (at - s, at - s))
            with open(os.path.join(r, "crontab"), "w", encoding="utf-8") as f:
                f.write("MAILTO=\n# 주문 모으기\n* * * * * php /srv/app/batch/a.php go >> ok.log\n* * * * * php b.php >> bad.log\n*/10 * * * * php c.php >> old.log\n* * * * * php d.php\n* * * * * php e.php >> no.log\n@reboot x\n99 * * * * y\n")
            v = cm.local(r, now)["jobs"]
            self.assertEqual([j["state"] for j in v], ["ok", "err", "late", "unknown", "nolog", "boot", "bad"])
            self.assertEqual((v[0]["note"], v[0]["name"], v[0]["script"]), ("주문 모으기", "a.php go", "batch/a.php"))
            self.assertIn(v[2]["missed"], (12, 13))

    def test_remote(self):
        ts = int(datetime(2026, 12, 15, 1, 7).timestamp() - time.mktime((1970, 1, 2, 0, 0, 0, 0, 0, 0)) + 86400)
        calls = []

        def run(c):
            calls.append(c)
            if c.startswith("date"):
                return "%d +0900\n/home/w\n%s\n0 * * * * php a.php >> a.log\n%ssys\n%sf:/etc/cron.d/x\n5 * * * * root php 'b c.php' >> '/l/b c.log'\n" % (ts, cm.SEP, cm.SEP, cm.SEP)
            return "%s0\n%d 5\nhello\n\n%s1\n\n" % (cm.SEP, ts - 400, cm.SEP)
        v = cm.remote({"host": "h"}, run)
        self.assertEqual([(j["state"], j["log"], j["user"]) for j in v["jobs"]], [("ok", "/home/w/a.log", ""), ("nolog", "/l/b c.log", "root")])
        self.assertIn("12-15 10:07", v["where"])
        self.assertIn("'/l/b c.log'", calls[1])

    def test_queue(self):
        import sqlite3
        c = sqlite3.connect(":memory:")
        c.executescript("CREATE TABLE jobs(id,queue,attempts,reserved_at,available_at); CREATE TABLE failed_jobs(id,queue,exception,failed_at); CREATE TABLE my_jobs(x);"
                        "INSERT INTO jobs VALUES(1,'mail',0,NULL,%d),(2,'mail',2,5,%d); INSERT INTO failed_jobs VALUES(1,'mail','Boom','2026-12-15');" % (time.time() - 90, time.time()))
        v = {x["table"]: x for x in cm.queue(lambda s: c.execute(s).fetchall(), ["jobs", "failed_jobs", "my_jobs"])}
        q = v["jobs"]["queues"][0]
        self.assertEqual((q["count"], q["busy"], q["tries"]), (2, 1, 2))
        self.assertGreaterEqual(q["wait"], 89)
        self.assertEqual((v["failed_jobs"]["count"], v["my_jobs"]["kind"]), (1, "skip"))


if __name__ == "__main__":
    unittest.main()
