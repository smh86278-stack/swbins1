# -*- coding: utf-8 -*-
"""작업대 프로세스 — 추천 · 켜고 끄기(아래 프로세스까지) · 저절로 다시 켜기와 그만두기 · 다시 알아보기 · 코드 바뀜 · 오류 줄 · 출력 이어 읽기.
python -m unittest test_procs"""
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import procs  # noqa: E402

PY = '"%s"' % sys.executable


def wait(fn, t=15):
    end = time.time() + t
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.1)
    return fn()


class ProcsTest(unittest.TestCase):
    def setUp(self):
        self.d, self.root = tempfile.mkdtemp(), tempfile.mkdtemp()
        self.p = procs.Procs(self.d, blocked=lambda c: "rm -rf" in c)
        self.addCleanup(self.clean_up)

    def clean_up(self):
        self.p.all(self.root, False)
        for d in (self.d, self.root):
            shutil.rmtree(d, ignore_errors=True)

    def script(self, name, text):
        with open(os.path.join(self.root, name), "w", encoding="utf-8") as f:
            f.write(text)
        return "%s %s" % (PY, name)

    def row(self, i):
        return next(x for x in self.p.view(self.root)["list"] if x["id"] == i)

    def test_start_port_log_stop(self):
        cmd = self.script("s.py", "import socket,time\ns=socket.socket();s.bind(('127.0.0.1',0));s.listen()\nprint('ready 준비',flush=True)\nprint('0 errors',flush=True)\n"
                                  "print('\\x1b[31mSQLSTATE[HY000] boom\\x1b[0m',flush=True)\ntime.sleep(60)\n")
        i = self.p.put(self.root, {"cmd": cmd, "name": "서버"})
        self.assertEqual(self.row(i)["state"], "off")                     # 더하기만 해서는 안 켜진다
        self.p.start(i)
        self.assertTrue(wait(lambda: self.row(i)["errs"]))
        self.p.ports_at = 0
        r = self.row(i)
        self.assertEqual((r["state"], r["errs"], r["err"], len(r["ports"])), ("on", 1, "SQLSTATE[HY000] boom", 1))   # 색 코드·「0 errors」 는 걸러짐
        a = self.p.tail(i)
        self.assertIn("ready 준비", a["text"])
        self.assertEqual(self.p.tail(i, a["at"])["text"], "")
        run = self.p._load()["items"][0]["run"]
        # 메신저가 다시 떠도 알아보고 끈다 — 시작 시각이 다르면 남의 프로세스
        q = procs.Procs(self.d)
        self.assertEqual(q.view(self.root)["list"][0]["state"], "on")
        self.assertFalse(q._alive({"id": i, "run": dict(run, born=1)}))
        q.stop(i)
        self.assertTrue(wait(lambda: not procs.born(run["pid"])))
        self.assertEqual(self.row(i)["state"], "off")                     # 사람이 끈 것은 「저절로 꺼짐」이 아니다

    def test_falls_and_auto(self):
        i = self.p.put(self.root, {"cmd": self.script("f.py", "import sys\nprint('bye')\nsys.exit(3)\n"), "name": "떨어짐"})
        self.p.start(i)
        r = wait(lambda: self.row(i)["state"] == "fell" and self.row(i))
        self.assertEqual((r["code"], r["auto"]), (3, False))
        self.p.tick(time.time() + 100)
        self.assertEqual(self.row(i)["falls"], 1)                         # auto 가 아니면 그대로
        self.p.flag(i, True)
        for n in range(2, procs.GIVE_UP + 1):
            self.p.tick(time.time() + 100)                                # 기다린 뒤 다시 켠다
            self.assertTrue(wait(lambda: self.row(i)["falls"] == n), n)
        self.assertIn("저절로 꺼져서 다시 켬 (종료 코드 3)", self.p.tail(i)["text"])
        at = self.p._load()["items"][0]["run"]["at"]
        self.p.tick(time.time() + 100)
        self.assertEqual(self.p._load()["items"][0]["run"]["at"], at)     # 다섯 번이면 그만
        self.assertTrue(self.row(i)["gave_up"])

    def test_no_auto_start_after_reboot(self):
        i = self.p.put(self.root, {"cmd": self.script("g.py", "print(1)\n"), "name": "x", "auto": True})
        v = self.p._load()
        v["items"][0]["run"] = {"pid": 999999, "born": 1, "at": procs.boot_time() - 3600, "want": True}
        self.p._save(v)
        self.p.tick()
        self.p.tick(time.time() + 100)
        self.assertEqual((self.row(i)["state"], self.row(i)["lost"]), ("fell", True))

    def test_stale_worker(self):
        os.makedirs(os.path.join(self.root, "app"))
        os.makedirs(os.path.join(self.root, "vendor"))
        self.script("artisan", "import time\ntime.sleep(60)\n")
        i = self.p.put(self.root, {"cmd": "%s artisan queue:work" % PY, "name": "큐"})
        j = self.p.put(self.root, {"cmd": "%s artisan serve" % PY, "name": "서버"})
        self.p.all(self.root, True)
        self.assertEqual(self.row(i)["stale"], "")
        for f in ("vendor/a.php", "app/Job.php"):
            p = os.path.join(self.root, f)
            open(p, "w").close()
            os.utime(p, (time.time() + (9 if "vendor" in f else 5),) * 2)
        self.p.code.clear()
        self.assertEqual((self.row(i)["stale"], self.row(j)["stale"]), ("app/Job.php", ""))   # vendor 는 안 보고, 매번 읽는 서버는 알릴 것 없음

    def test_suggest_and_put(self):
        self.script("artisan", "")
        for f, v in (("composer.json", {"require": {"laravel/framework": "^13", "laravel/reverb": "1"}, "scripts": {"dev": "x"}}),
                     ("package.json", {"scripts": {"dev": "vite", "build": "vite build", "dev:ssr": "x"}})):
            with open(os.path.join(self.root, f), "w") as h:
                json.dump(v, h)
        open(os.path.join(self.root, "pnpm-lock.yaml"), "w").close()
        s = [x["cmd"] for x in procs.suggest(self.root)]
        self.assertEqual(s, ["php artisan serve", "php artisan queue:listen --tries=1", "php artisan schedule:work", "php artisan reverb:start",
                             "pnpm run dev", "pnpm run dev:ssr"])
        self.p.put(self.root, {"cmd": "php artisan serve"})
        self.assertNotIn("php artisan serve", [x["cmd"] for x in self.p.view(self.root)["suggest"]])
        for bad in ({"cmd": ""}, {"cmd": "a\nb"}, {"cmd": "rm -rf x"}, {"cmd": "php artisan serve"}):
            with self.assertRaises(ValueError):
                self.p.put(self.root, bad)
        with self.assertRaises(ValueError):
            self.p.tail("../../x")
        with open(os.path.join(self.root, "composer.json"), "w") as h:
            h.write('["목록"')                                              # 깨진 파일이어도 추천만 줄어든다
        self.assertTrue(procs.suggest(self.root))

    def test_clean(self):
        self.assertEqual(procs.clean("10%\r50%\r끝\r\n".encode() + "한글".encode("cp949" if procs.IS_WIN else "utf-8")), "끝\n한글")


if __name__ == "__main__":
    unittest.main()
