# -*- coding: utf-8 -*-
"""작업대 1단계(ide.py) — 작업 폴더 밖 막기 · 트리 · git 상태 · 읽기(CP949·이진·크기).  python -m unittest test_ide"""
import os
import time
import threading
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ide  # noqa: E402


def put(p, data):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode("utf-8"))


class Ide(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = os.path.join(self.tmp, "proj")
        put(os.path.join(self.root, "a.py"), "print('안녕')\n")
        put(os.path.join(self.root, "src", "b.php"), "<?php echo '한글'; ?>".encode("cp949"))
        put(os.path.join(self.root, "img.png"), b"\x89PNG\0\0\0")
        put(os.path.join(self.root, ".git", "config"), "x")
        put(os.path.join(self.tmp, "secret.txt"), "밖")
        ide._GIT.clear()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_outside_blocked(self):
        for bad in ("../secret.txt", "src/../../secret.txt", ".git/config", "C:/Windows/win.ini", "/etc/passwd"):
            with self.assertRaises(ValueError, msg=bad):
                ide.read_file(self.root, bad)

    @unittest.skipUnless(os.name == "nt", "정션은 윈도")
    def test_junction_out_blocked(self):
        import _winapi
        _winapi.CreateJunction(self.tmp, os.path.join(self.root, "out"))
        try:
            with self.assertRaises(ValueError):
                ide.read_file(self.root, "out/secret.txt")
            with self.assertRaises(ValueError):
                ide.list_dir(self.root, "out")
        finally:
            os.rmdir(os.path.join(self.root, "out"))

    def test_list_hides_git_dirs_first(self):
        names = [(x["name"], x["dir"]) for x in ide.list_dir(self.root, "")["items"]]
        self.assertEqual(names, [("src", True), ("a.py", False), ("img.png", False)])

    def test_read_encodings_and_binary(self):
        self.assertEqual(ide.read_file(self.root, "a.py")["text"], "print('안녕')\n")
        r = ide.read_file(self.root, "src/b.php")
        self.assertEqual((r["encoding"], "한글" in r["text"]), ("cp949", True))
        self.assertTrue(ide.read_file(self.root, "img.png")["binary"])
        self.assertEqual(ide.lang_of("b.php"), "php")

    def test_too_big(self):
        # 12-19: 2MB 넘어도 20MB(PhpStorm 기본)까지는 연다 — 「큰 파일」 표시로 화면이 색칠·언어 서버를 끈다
        put(os.path.join(self.root, "mid.sql"), b"select 1;\n" * (ide.BIG_FILE // 10 + 1))
        r = ide.read_file(self.root, "mid.sql")
        self.assertTrue(r.get("big"))
        self.assertEqual(r["text"].count("\n"), ide.BIG_FILE // 10 + 1)
        self.assertFalse(ide.read_file(self.root, "a.py").get("big"))
        put(os.path.join(self.root, "big.txt"), b"a" * (ide.OPEN_MAX + 1))
        with self.assertRaises(ValueError) as cm:
            ide.read_file(self.root, "big.txt")
        self.assertIn("20MB", str(cm.exception))

    def test_roots_dedupe_and_missing(self):
        r = ide.roots([("기본", self.root, "folder"), ("@같은", self.root + os.sep, "folder"), ("없음", os.path.join(self.tmp, "nope"), "folder")])
        self.assertEqual([x["name"] for x in r], ["기본"])
        self.assertEqual(r[0]["key"], ide.roots([("다른 이름", self.root, "task")])[0]["key"])   # key 는 경로로만 정해진다

    @unittest.skipUnless(shutil.which("git"), "git 없음")
    def test_git_status(self):
        shutil.rmtree(os.path.join(self.root, ".git"))
        g = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=self.root, check=True, capture_output=True)  # noqa: E731
        g("init", "-q")
        g("add", "a.py")
        g("commit", "-q", "-m", "x")
        put(os.path.join(self.root, "a.py"), "print(2)\n")
        ide._GIT.clear()
        items = {x["name"]: x["git"] for x in ide.list_dir(self.root, "")["items"]}
        self.assertEqual((items["a.py"], items["img.png"], items["src"]), ("M", "?", "•"))
        self.assertEqual({x["path"]: x["git"] for x in ide.changes(self.root)}.get("a.py"), "M")   # 3단계 — 바뀐 파일 · HEAD 내용
        self.assertEqual(ide.head_text(self.root, "a.py")["text"], "print('안녕')\n")
        self.assertTrue(ide.head_text(self.root, "src/b.php")["new"])

    # ---- ⓒ diff 덩어리 받기(index 에 올리기) · 되돌리기 — CP949·CRLF 그대로 ----
    @unittest.skipUnless(shutil.which("git"), "git 없음")
    def test_stage_hunk(self):
        shutil.rmtree(os.path.join(self.root, ".git"))
        g = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.autocrlf=false", *a], cwd=self.root, check=True, capture_output=True)  # noqa: E731
        g("init", "-q")
        g("config", "core.autocrlf", "false")
        put(os.path.join(self.root, "k.php"), "한\r\n둘\r\n셋\r\n".encode("cp949"))
        g("add", "k.php")
        g("commit", "-q", "-m", "x")
        put(os.path.join(self.root, "k.php"), "한글\r\n둘\r\n셋넷\r\n".encode("cp949"))
        b = ide.head_text(self.root, "k.php")
        self.assertEqual((b["text"], b["encoding"], b["eol"], b["staged"]), ("한\r\n둘\r\n셋\r\n", "cp949", "crlf", False))
        ide.stage_text(self.root, "k.php", "한글\n둘\n셋\n", b["encoding"], b["bom"], b["eol"])    # 첫 덩어리만 받기
        b = ide.head_text(self.root, "k.php")
        self.assertEqual((b["text"], b["staged"]), ("한글\r\n둘\r\n셋\r\n", True))
        idx = subprocess.run(["git", "show", ":k.php"], cwd=self.root, capture_output=True).stdout
        self.assertEqual(idx, "한글\r\n둘\r\n셋\r\n".encode("cp949"))
        with open(os.path.join(self.root, "k.php"), "rb") as f:
            self.assertEqual(f.read(), "한글\r\n둘\r\n셋넷\r\n".encode("cp949"))                  # 작업 파일은 그대로
        ide.unstage(self.root, "k.php")
        self.assertEqual(ide.head_text(self.root, "k.php")["staged"], False)
        ide.stage_text(self.root, "src/b.php", "<?php\n", "utf-8", False, "lf")                     # 새 파일 — index 에 더함
        self.assertEqual(ide.head_text(self.root, "src/b.php")["text"], "<?php\n")
        with self.assertRaises(ValueError):
            ide.stage_text(self.root, "../x", "a")

    # ---- 4단계: 브랜치 정보 · 커밋 · 올리기(임시 bare 원격) ----
    @unittest.skipUnless(shutil.which("git"), "git 없음")
    def test_info_commit_push(self):
        shutil.rmtree(os.path.join(self.root, ".git"))
        g = lambda *a, cwd=self.root: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd, check=True, capture_output=True)  # noqa: E731
        bare = os.path.join(self.tmp, "remote.git")
        g("init", "-q", "--bare", bare, cwd=self.tmp)
        g("init", "-q", "-b", "main")
        g("config", "user.name", "t")
        g("config", "user.email", "t@t")
        g("add", "a.py")
        g("commit", "-q", "-m", "x")
        g("remote", "add", "origin", bare)
        self.assertFalse(ide.git_info(self.tmp)["git"])                                                   # 저장소 밖
        i = ide.git_info(self.root)
        self.assertEqual((i["git"], i["branch"], i["upstream"], i["dirty"]), (True, "main", "", 2))     # src/ · img.png
        with self.assertRaises(ValueError):
            ide.git_commit(self.root, "  ")
        self.assertTrue(ide.git_commit(self.root, "둘 더")["commit"])
        with self.assertRaises(ValueError):
            ide.git_commit(self.root, "빈 커밋")
        r = ide.git_push(self.root)                                                                       # upstream 없으면 -u origin main
        self.assertEqual(r["to"], "origin/main")
        i = ide.git_info(self.root)
        self.assertEqual((i["upstream"], i["ahead"], i["dirty"]), ("origin/main", 0, 0))
        put(os.path.join(self.root, "a.py"), "print(3)\n")
        ide.git_commit(self.root, "셋")
        self.assertEqual(ide.git_info(self.root)["ahead"], 1)
        self.assertEqual(ide.git_push(self.root)["to"], "origin/main")

    # ---- 3단계: 저장 · 찾기 ----
    def test_write_keeps_encoding_eol_and_backs_up(self):
        put(os.path.join(self.root, "w.php"), "<?php\r\n// 한글\r\n".encode("cp949"))
        os.utime(os.path.join(self.root, "w.php"), (1700000000, 1700000000))                             # 빠른 PC 에선 쓰기 둘이 같은 시각으로 찍힌다
        r = ide.read_file(self.root, "w.php")
        self.assertEqual((r["encoding"], r["eol"]), ("cp949", "crlf"))
        bk = os.path.join(self.tmp, "bk")
        w = ide.write_file(self.root, "w.php", r["text"].replace("\r\n", "\n") + "// 두번째\n", r["mtime_ns"], r["encoding"], r["bom"], r["eol"], bk)
        with open(os.path.join(self.root, "w.php"), "rb") as f:
            self.assertEqual(f.read(), "<?php\r\n// 한글\r\n// 두번째\r\n".encode("cp949"))
        self.assertEqual(len(os.listdir(bk)), 1)
        self.assertNotEqual(w["mtime_ns"], r["mtime_ns"])

    def test_mixed_encoding_keeps_untouched_bytes(self):
        """CP949 와 UTF-8 이 한 파일에 섞인 것 — 줄마다 제대로 보이고, 안 고친 줄은 한 바이트도 안 바뀐다."""
        u, k = (lambda s: s.encode("utf-8")), (lambda s: s.encode("cp949"))
        raw = b"<?php\r\n" + k("// 주문을 보낸다\r\n") + u("// 배송 상태를 바꾼다\r\n") + b"$a = 1;\n" + k("$b = '취소';\r\n") + b"// \xff\xfe broken\r\n" + u("// 끝")
        p = os.path.join(self.root, "mix.php")
        put(p, raw)
        r = ide.read_file(self.root, "mix.php")
        t = r["text"].replace("\r\n", "\n")
        self.assertEqual(r["encoding"], "utf-8?")
        for w in ("주문을 보낸다", "배송 상태를 바꾼다", "취소", "끝"):
            self.assertIn(w, t)

        def save(new):
            x = ide.read_file(self.root, "mix.php")
            ide.write_file(self.root, "mix.php", new, x["mtime_ns"], x["encoding"], x["bom"], x["eol"])
            with open(p, "rb") as f:
                return f.read()
        self.assertEqual(save(t), raw)                                                                   # 그대로 저장하면 그대로
        self.assertEqual(save(t.replace("'취소'", "'반품'").replace("상태를", "단계를")), raw.replace(k("취소"), k("반품")).replace(u("상태를"), u("단계를")))
        put(p, raw)
        self.assertEqual(save(t.replace("$a = 1;\n", "$a = 1;\n// 새 줄\n")), raw.replace(b"$a = 1;\n", b"$a = 1;\n" + u("// 새 줄\r\n")))
        put(p, raw)
        with self.assertRaises(ValueError):
            save(t.replace("broken", "fixed"))                                                           # 못 읽은 글자가 든 줄은 거절
        with open(p, "rb") as f:
            self.assertEqual(f.read(), raw)
        self.assertEqual(save(re.sub("// .* broken", "// 고침", t)), raw.replace(b"// \xff\xfe broken", k("// 고침")))
        both = k("// 주문\n") + u("// 한글\n")                                                            # 통째로는 CP949 로도 읽혀 버리는 짧은 것
        self.assertEqual(ide.decode(both)["text"], "// 주문\n// 한글\n")
        self.assertEqual(ide.decode(k("치과\n치\n김치\n"))["encoding"], "cp949")                          # 우연히 UTF-8 로도 읽히는 CP949

    def test_write_conflict_and_force(self):
        r = ide.read_file(self.root, "a.py")
        put(os.path.join(self.root, "a.py"), "print('claude 가 고침')\n")
        os.utime(os.path.join(self.root, "a.py"), ns=(1, int(r["mtime_ns"]) + 5_000_000_000))
        with self.assertRaises(ide.Conflict):
            ide.write_file(self.root, "a.py", "x\n", r["mtime_ns"])
        ide.write_file(self.root, "a.py", "x\n", r["mtime_ns"], force=True)
        self.assertEqual(ide.read_file(self.root, "a.py")["text"], "x\n")

    def test_write_cp949_unencodable_and_outside(self):
        r = ide.read_file(self.root, "src/b.php")
        with self.assertRaises(ValueError):
            ide.write_file(self.root, "src/b.php", "🙂", r["mtime_ns"], "cp949")
        with self.assertRaises(ValueError):
            ide.write_file(self.root, "../secret.txt", "x", "0", force=True)
        with self.assertRaises(ValueError):
            ide.write_file(self.root, "new.txt", "x", "0", force=True)

    def test_find_name_and_text(self):
        put(os.path.join(self.root, "node_modules", "a.py"), "안녕")
        self.assertEqual([x["path"] for x in ide.find(self.root, "a.py")["items"]], ["a.py"])          # node_modules·.git 빼기
        hits = ide.find(self.root, "한글", "text")["items"]
        self.assertEqual([(x["path"], x["line"]) for x in hits], [("src/b.php", 1)])                      # CP949 파일 안도
        self.assertEqual([x["path"] for x in ide.find(self.root, "PRINT", "text")["items"]], ["a.py"])   # 대소문자 무시
        self.assertEqual(ide.find(self.root, "x", "text")["items"], [])                                  # 한 글자 내용 찾기는 안 함

    @unittest.skipUnless(shutil.which("git"), "git 없음")
    def test_shelf(self):
        # 첫 화면 책장 — 바뀐 폴더·최근에 연 폴더가 먼저, 그림 폴더는 뒤로, 지운 파일·무시한 파일은 빠짐
        root = os.path.join(self.tmp, "shelf")
        put(os.path.join(root, ".gitignore"), "junk/\n")
        for i in range(12):
            put(os.path.join(root, "d%02d" % i, "a.py"), "x\n" * 5)
        for i in range(30):
            put(os.path.join(root, "img", "%02d.png" % i), "p")
        for i in range(20):
            put(os.path.join(root, "big", "f%02d.py" % i), "x\n" * (i + 1))
        put(os.path.join(root, "junk", "no.py"), "x")
        put(os.path.join(root, ".conf", "kept.py"), "x")
        subprocess.run(["git", "init", "-q", root], check=True)
        subprocess.run(["git", "-C", root, "add", "."], check=True)
        subprocess.run(["git", "-C", root, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "1"], check=True)
        put(os.path.join(root, "d11", "a.py"), "y\n")
        put(os.path.join(root, "d10", "new.py"), "y\n")
        os.remove(os.path.join(root, "big", "f00.py"))
        put(os.path.join(root, ".conf", "kept.py"), "y")                       # 점 폴더라도 고친 것은 앞
        for i in range(60):
            put(os.path.join(root, ".tool", "log%02d.py" % i), "x")               # 도구가 남긴 새 파일 — 뒤로
        r = ide.shelf(root, ["d09/a.py"])
        dirs = {d["dir"]: d for d in r["dirs"]}
        self.assertEqual((len(dirs), r["total"]), (9, 17))
        self.assertLessEqual({"d11", "d10", "d09", "big", ".conf"}, set(dirs))
        self.assertFalse({"img", "junk", ".tool"} & set(dirs))
        self.assertLessEqual({"d11/a.py", "d10/new.py", "big/f00.py", ".conf/kept.py"}, {f["path"] for f in ide.git_info(root)["files"][:4]})
        self.assertEqual([(f["path"], f["git"]) for f in dirs["d10"]["files"]], [("d10/new.py", "?"), ("d10/a.py", "")])
        self.assertEqual(dirs["d11"]["files"][0]["git"], "M")
        self.assertEqual((dirs["big"]["n"], len(dirs["big"]["files"]), dirs["big"]["files"][0]["path"]), (19, 16, "big/f19.py"))
        self.assertEqual([d["dir"] for d in r["dirs"]], [os.path.basename(root)] + sorted(set(dirs) - {"shelf"}))      # 맨 위 폴더 먼저, 다음은 이름 순
        plain = os.path.join(self.tmp, "nogit")
        put(os.path.join(plain, "x.txt"), "1")
        self.assertEqual([(d["dir"], d["n"]) for d in ide.shelf(plain)["dirs"]], [("nogit", 1)])

    def test_find_in_git_repo(self):
        # git 저장소면 git grep·ls-files — .gitignore 를 따르고, 무시 파일이 아무리 많아도 끊기지 않는다(12-19 잼: 예전엔 6초 끊김 0건)
        root = os.path.join(self.tmp, "repo")
        put(os.path.join(root, ".gitignore"), "junk/\n")
        put(os.path.join(root, "app", "main.py"), "def find(x):\n    return '자동화'\n")
        put(os.path.join(root, "legacy", "old.php"), "<?php echo '자동화 한글'; ?>\n".encode("cp949"))
        put(os.path.join(root, "new_untracked.txt"), "def find( 새 파일\n")
        for i in range(300):
            put(os.path.join(root, "junk", "%03d.py" % i), "def find(junk)\n")
        subprocess.run(["git", "init", "-q", root], check=True)
        subprocess.run(["git", "-C", root, "add", ".gitignore", "app", "legacy"], check=True)
        r = ide.find(root, "def find(", "text")
        self.assertEqual(r.get("via"), "git")
        self.assertEqual(sorted((x["path"], x["line"], x["col"]) for x in r["items"]),
                         [("app/main.py", 1, 1), ("new_untracked.txt", 1, 1)])     # 무시한 junk/ 은 빼고, 새 파일은 넣음
        r = ide.find(root, "자동화", "text")
        self.assertEqual(sorted(x["path"] for x in r["items"]), ["app/main.py", "legacy/old.php"])   # CP949 파일도
        self.assertIn("한글", [x for x in r["items"] if x["path"] == "legacy/old.php"][0]["text"])
        self.assertEqual([x["path"] for x in ide.find(root, "DEF FIND", "text", case=True)["items"]], [])
        self.assertEqual(len(ide.find(root, r"def\s+find\(", "text", regex=True)["items"]), 2)
        with self.assertRaises(ValueError):
            ide.find(root, "(unclosed", "text", regex=True)
        names = [x["path"] for x in ide.find(root, "py")["items"]]
        self.assertEqual(names, ["app/main.py"])                                       # 이름 찾기도 junk/ 빼기


    def _db(self):
        import sqlite3
        c = sqlite3.connect(os.path.join(self.tmp, "t.sqlite"))
        c.executescript("CREATE TABLE a(id INTEGER PRIMARY KEY, v TEXT); INSERT INTO a VALUES(9007199254740992,'x'),(9007199254740993,'y');")
        c.execute("INSERT INTO a VALUES(1, CAST(? AS TEXT))", ("옛글".encode("cp949"),))
        c.execute("INSERT INTO a VALUES(2, ?)", ("가" * 30000,))
        c.commit()
        c.close()
        return lambda sql, **k: ide.db_query("sqlite", sql, self.tmp, "t.sqlite", **k)

    def test_db_values_and_keys(self):                                                                      # 12-30 값이 바뀌어 보이거나 옆줄을 고치지 않게
        q = self._db()
        r = q("SELECT * FROM a ORDER BY id")
        self.assertEqual([x[0] for x in r["rows"]], [1, 2, "9007199254740992", "9007199254740993"])
        self.assertEqual(r["odd"], {"0,1": "enc", "1,1": "cut", "2,0": "int", "3,0": "int"})
        self.assertEqual(r["rows"][0][1], "옛글")
        ide.db_edit("sqlite", "a", [{"op": "update", "key": {"id": {"$int": "9007199254740993"}}, "set": {"v": "z"}}], self.tmp, "t.sqlite", run=True)
        self.assertEqual([x[0] for x in q("SELECT v FROM a WHERE id > 5 ORDER BY id")["rows"]], ["x", "z"])
        self.assertEqual(len(ide.db_full("sqlite", "a", {"id": 2}, "v", self.tmp, "t.sqlite")["text"]), 30000)

    def test_db_many_statements(self):
        q = self._db()
        r = q("SELECT 1 AS a; -- 주석 ; 하나\nSELECT ';' AS b;")
        self.assertEqual([x["rows"] for x in r["sets"]], [[[1]], [[";"]]])
        with self.assertRaisesRegex(ValueError, "2번째"):
            q("DELETE FROM a; INSERT INTO nope VALUES(1)", write=True)
        self.assertEqual(q("SELECT count(*) FROM a")["rows"], [[4]])                                       # 모두 되돌림
        with self.assertRaisesRegex(ValueError, "읽기 전용"):
            q("DELETE FROM a")
        with self.assertRaisesRegex(ValueError, "읽기 전용"):                                          # 거르기 칸은 쓰기 허용이어도 읽기만
            q("DELETE FROM a", write=True, view={"at": 0})
        self.assertEqual(len(ide.sql_split("CREATE TRIGGER t AFTER INSERT ON a BEGIN DELETE FROM a; SELECT 1; END; SELECT 2")), 2)
        self.assertEqual(len(ide.sql_split("SELECT 'a\\';b'; SELECT 2 # x;y", "mysql")), 2)

    def test_db_view_and_stop(self):
        q = self._db()
        self.assertEqual(q("SELECT * FROM a", view={"flt": "y"})["rows"], [["9007199254740993", "y"]])
        self.assertEqual(q("SELECT * FROM a", view={"flt": "id < 3", "sort": 1, "desc": True})["rows"][0][0], 2)
        self.assertEqual(q("SELECT * FROM a", view={"flt": "100%_"})["rows"], [])
        self.assertEqual(q("SELECT * FROM a ORDER BY id", view={"at": 3})["rows"], [["9007199254740993", "y"]])
        v = ide.db_save("sqlite", "SELECT id FROM a ORDER BY id DESC", self.tmp, "t.sqlite", fmt="json")
        self.assertEqual((v["n"], json.loads(v["text"])[0]["id"]), (4, 9007199254740993))
        threading.Timer(.4, lambda: ide.db_stop("r1")).start()
        t0 = time.time()
        with self.assertRaisesRegex(ValueError, "멈췄습니다"):
            q("WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM c) SELECT count(*) FROM c", run="r1")
        self.assertLess(time.time() - t0, 5)
        self.assertNotIn("r1", ide.DB_RUNS)

    def test_log_find_and_encodings(self):                                                                  # 12-30 파일 전체 거르기 · 압축 · UTF-16 · 섞인 인코딩 · 갈림
        import gzip
        p, body = os.path.join(self.tmp, "f.log"), "".join("줄 %d %s\n" % (i, "오류 Boom" if i in (3, 900) else "보통") for i in range(1000))
        with open(p, "wb") as f:
            f.write(body.encode())
        r = ide.log_find(p, "boom 오류")
        self.assertEqual((r["n"], [x[1] for x in r["hits"]]), (2, ["줄 3 오류 Boom", "줄 900 오류 Boom"]))
        with open(p, "rb") as f:
            f.seek(r["hits"][1][0])
            self.assertEqual(f.readline().decode(), "줄 900 오류 Boom\n")                               # 자리가 그 줄 첫머리
        self.assertEqual([ide.log_find(p, x)["n"] for x in ("boom -900", "/줄 9\\d\\d /", "/BOOM/i", "/BOOM/")], [1, 100, 2, 0])
        for name, raw in (("g.log.gz", gzip.compress(body.encode())), ("u.log", body.encode("utf-16"))):
            q = os.path.join(self.tmp, name)
            with open(q, "wb") as f:
                f.write(raw)
            x = ide.log_find(q, "boom")
            self.assertEqual((x["n"], ide.log_read(q, x["hits"][0][0], now=time.time() + 9)["text"][:11]), (2, "줄 3 오류 Boom"), name)
            self.assertEqual(ide.log_read(q, 0, now=time.time() + 9)["text"], body)
        with open(p, "wb") as f:
            f.write("한글\n".encode() + b"\xff\xfe\x81\n" + "옛글\n".encode("cp949"))
        a = ide.log_read(p, 0, now=time.time() + 9)
        self.assertEqual((a["text"].split("\n")[0], a["text"].split("\n")[2]), ("한글", "옛글"))
        with open(p, "wb") as f:                                                                            # 더 큰 새 파일로 갈려도 안다
            f.write(("새 파일 " * 200 + "\n").encode())
        self.assertTrue(ide.log_read(p, a["end"], sig=a["sig"], now=time.time() + 9)["rotated"])

    def test_log_read_tail_follow_before_rotate(self):                                                  # 2차 ② 로그 보기
        p = os.path.join(self.tmp, "app.log")
        put(p, "".join("줄%03d\n" % i for i in range(300)))
        old = os.path.getmtime(p) + 10
        r = ide.log_read(p, -1, maxb=200, now=old)
        self.assertTrue(r["text"].startswith("줄") and r["text"].endswith("\n") and r["more"])             # 첫 반쪽 줄은 버림
        self.assertEqual(r["end"], os.path.getsize(p))
        b = ide.log_read(p, before=r["start"], maxb=200, now=old)
        self.assertEqual(b["end"], r["start"])
        self.assertTrue((b["text"] + r["text"]).endswith("줄299\n"))
        with open(p, "ab") as f:
            f.write("[14-Dec-2026 10:00:00] PHP Fatal error: 한글\n반쪽".encode("utf-8"))
        n = ide.log_read(p, r["end"])                                                                    # 막 쓰는 반쪽 줄은 미룸
        self.assertEqual(n["text"], "[14-Dec-2026 10:00:00] PHP Fatal error: 한글\n")
        n2 = ide.log_read(p, n["end"], now=os.path.getmtime(p) + 5)                                      # 2초 지나면 보여 줌
        self.assertEqual(n2["text"], "반쪽")
        put(p, "새 파일\n")
        z = ide.log_read(p, n2["end"], now=os.path.getmtime(p) + 5)
        self.assertTrue(z["rotated"])
        self.assertEqual(z["text"], "새 파일\n")
        put(p, "오류 발생\n".encode("cp949"))
        self.assertEqual(ide.log_read(p, 0, now=os.path.getmtime(p) + 5)["enc"], "cp949")
        with self.assertRaises(ValueError):
            ide.log_read(os.path.join(self.tmp, "없음.log"))
        self.assertEqual([x["name"] for x in ide.log_dir(self.tmp)][0], "app.log")                       # 최근 바뀐 순
        self.assertIn("고른 로그", ide.ai_prompt("log", {"sel": "Fatal", "path": p}))


if __name__ == "__main__":
    unittest.main()


class Rework(unittest.TestCase):
    """12-18 달마다 되돌림·고침 커밋(DORA 어림)과 로그 「배포 앞뒤」 견주기."""

    @unittest.skipUnless(shutil.which("git"), "git 없음")
    def test_git_rework_months(self):
        import datetime
        tmp = tempfile.mkdtemp()
        try:
            def g(*a, when=None):
                env = dict(os.environ)
                if when:
                    env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = when
                subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=tmp, check=True, capture_output=True, env=env)
            g("init", "-q")
            today = datetime.date.today()
            this = today.replace(day=1)
            last = (this - datetime.timedelta(days=1)).replace(day=1)
            old = datetime.date(today.year - 3, 1, 15)                                 # 6달 밖 — 세지 않는다
            for i, (subj, d) in enumerate([("기능 더함", this), ("Revert \"기능 더함\"", this), ("로그인 오류 고침", this),
                                           ("fix: 빈 값", last), ("문서", last), ("오래된 것", old)]):
                put(os.path.join(tmp, "f%d.txt" % i), "x")
                g("add", ".")
                g("commit", "-q", "-m", subj, when=d.isoformat() + "T12:00:00")
            r = ide.git_rework(tmp, 6, today=today)
            ms = {m["m"]: m for m in r["months"]}
            self.assertEqual(len(r["months"]), 6)
            self.assertEqual(list(ms)[-1], today.strftime("%Y-%m"))
            self.assertEqual((ms[this.strftime("%Y-%m")]["n"], ms[this.strftime("%Y-%m")]["revert"], ms[this.strftime("%Y-%m")]["fix"]), (3, 1, 1))
            self.assertEqual((ms[last.strftime("%Y-%m")]["n"], ms[last.strftime("%Y-%m")]["fix"]), (2, 1))
            self.assertEqual(sum(m["n"] for m in r["months"]), 5)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_rework_words(self):
        k = ide.rework_kind
        self.assertEqual(k('Revert "기능 더함"'), "revert")
        self.assertEqual(k("결제 변경 원복"), "revert")
        self.assertEqual(k("되돌림: 서명 그림 버리기(5ba0442)"), "revert")
        self.assertEqual(k("pets.css 줄바꿈 되돌림(LF) — 앞 커밋에서 뒤집혔던 것"), "revert")
        self.assertEqual(k("토큰 탭 — 월별 이력 되돌림"), "")                 # 기능 설명 속 낱말은 세지 않는다
        self.assertEqual(k("D&C 체크포인트 — 되돌리기 직전 상태"), "")
        self.assertEqual(k("prefix 정리"), "")                                 # fix 는 낱말로만
        self.assertEqual(k("hotfix: 주문 0원"), "fix")
        self.assertEqual(k("로그인 오류 고침"), "fix")
        self.assertEqual(k("작업대 — 오류 줄 고침 단추 더함"), "")

    @unittest.skipUnless(shutil.which("node"), "node 없음")
    def test_log_compare_new_and_up(self):
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ide.html"), encoding="utf-8").read()
        js = []
        for name in ("tlLevel", "tlSig", "tlCompare"):
            i = src.index("const TL_W = {" if name == "tlLevel" else "function " + name + "(")
            j = src.index("\n}\n", src.index("function " + name + "(")) + 3
            js.append(src[i:j])
        js = "\n".join(js) + r"""
const T = Date.parse('2026-12-18T10:00:00Z'), mk = (min, text) => ({ at: T + min * 60e3, text, lv: tlLevel(text) });
const ents = [];
for (let i = 0; i < 300; i++) ents.push(mk(-300 + i, 'INFO 요청 ' + i));
for (let i = 0; i < 3; i++) ents.push(mk(-200 + i, "ERROR DB 연결 끊김 id=" + i));
ents.push(mk(-100, "PHP Warning: Undefined index 'a' in /x/a.php on line 12"));
for (let i = 0; i < 50; i++) ents.push(mk(1 + i * 0.1, 'INFO 요청 ' + i));
for (let i = 0; i < 4; i++) ents.push(mk(2 + i, "ERROR 주문 저장 실패 order=" + (900 + i)));
for (let i = 0; i < 3; i++) ents.push(mk(3 + i, "ERROR DB 연결 끊김 id=" + (50 + i)));
ents.push(mk(4, "PHP Warning: Undefined index 'b' in /x/a.php on line 99"));
const c = tlCompare({ base: { mode: 'time', at: T }, ents }, T + 3600e3);
console.log(JSON.stringify({ rows: c.rows.map(r => [r.kind, r.lv, r.a, r.b]), nb: c.nb, na: c.na,
  same: tlSig("ERROR DB 연결 끊김 id=1") === tlSig("ERROR DB 연결 끊김 id=77"),
  now: tlCompare({ base: { mode: 'now', at: T }, ents: [Object.assign(mk(-1, 'ERROR 옛 오류'), { pre: 1 }), mk(-1, 'ERROR 옛 오류'), { at: null, text: 'ERROR 시각 없음', lv: 'err' }] }).rows.map(r => [r.kind, r.a]) }));
"""
        out = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        import json
        r = json.loads(out.stdout)
        self.assertTrue(r["same"])                                       # 숫자만 다른 줄은 같은 종류
        self.assertEqual(r["rows"][0], ["new", "err", 4, 0])             # 주문 저장 실패 — 배포 뒤 처음
        self.assertIn(["up", "err", 3, 3], r["rows"])                    # DB 끊김 — 줄 수에 견줘 3배
        self.assertNotIn("warn", [x[1] for x in r["rows"] if x[0] == "new"])   # 따옴표 안·줄 번호만 다른 경고는 새것 아님
        self.assertEqual(r["now"], [["new", 1]])                         # 「지금부터」 — 표시 전 줄(pre)은 앞, 시각 없는 줄도 뒤로 셈
