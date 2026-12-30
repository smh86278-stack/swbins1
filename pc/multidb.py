# -*- coding: utf-8 -*-
"""작업대 DB — 서로 다른 DB 를 한 SQL 로 (12-16). SQLite 파일 · MySQL · CSV 에 이름을 붙여 「이름.표」 로 함께 읽는다.

SELECT u.name, sum(o.price) FROM local.users u JOIN shop.orders o ON o.user_id = u.id GROUP BY 1
· 메모리 안 SQLite 하나에 모은다 — SQLite 파일은 읽기 전용으로 붙이고(복사 안 함), MySQL·CSV 는 SQL 에 나온 표만, 쓰인 열만 읽어 온다(표마다 20만 줄까지, 넘치면 알린다).
· 큰 표는 그 DB 에서 먼저 거르기: FROM shop('SELECT id, name FROM users WHERE created_at > "2026-01-01"') s
· 원래 DB 는 절대 안 바뀐다 — MySQL 은 READ ONLY 트랜잭션, SQLite 는 mode=ro, 합친 쪽도 읽기만 허락한다.
"""
import csv
import datetime
import decimal
import io
import os
import re
import sqlite3
import time
from urllib.parse import quote

import ide

ROWS, SRCS, SEC = 200000, 9, 60
TOK = re.compile(r"""'(?:[^']|'')*'|"(?:[^"]|"")*"|`(?:[^`]|``)*`|\[[^\]]*\]|--[^\n]*|/\*.*?\*/|[\w$\x80-\uffff]+|\S""", re.S)
OK_ACTS = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, 33}      # 33 = 재귀 WITH


def q(n):
    return '"' + str(n).replace('"', '""') + '"'


def bare(t):
    return t[1:-1].replace(t[-1] * 2, t[-1]) if t[:1] in "\"`[" and len(t) > 1 else t


def tokens(sql):
    return [(m.group(0), m.start(), m.end()) for m in TOK.finditer(sql) if not m.group(0).startswith(("--", "/*"))]


def val(v):
    if isinstance(v, decimal.Decimal):
        return int(v) if v == v.to_integral_value() and abs(v) < 2 ** 62 else float(v)
    if isinstance(v, (int, float, str, bytes)) or v is None:
        return v if not isinstance(v, int) or abs(v) < 2 ** 63 else str(v)
    if isinstance(v, datetime.timedelta):
        s = int(v.total_seconds())
        return "%s%02d:%02d:%02d" % ("-" if s < 0 else "", abs(s) // 3600, abs(s) % 3600 // 60, abs(s) % 60)
    return str(v)


def read_csv(root, rel):
    """→ (열, 줄들) — 모두 수인 열은 수로(앞에 0 이 붙은 코드는 글 그대로)."""
    full = ide.resolve(root, rel)
    if not os.path.isfile(full) or not full.lower().endswith((".csv", ".tsv")):
        raise ValueError("CSV 파일이 아닙니다: %s" % rel)
    if os.path.getsize(full) > 100 * 1024 * 1024:
        raise ValueError("CSV 가 너무 큽니다(100MB 까지)")
    with open(full, "rb") as f:
        raw = f.read()
    try:
        s = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        s = raw.decode("cp949", "replace")
    head = s.split("\n", 1)[0]
    rd = csv.reader(io.StringIO(s, newline=""), delimiter=max("\t,;|", key=head.count))
    cols, seen = [], set()
    for i, c in enumerate(next(rd, [])):
        n = base = c.strip() or "c%d" % (i + 1)
        k = 2
        while n.lower() in seen:
            n, k = "%s_%d" % (base, k), k + 1
        seen.add(n.lower())
        cols.append(n)
    rows = []
    for r in rd:
        if r:
            rows.append((r + [None] * len(cols))[:len(cols)])
        if len(rows) > ROWS:
            break
    num = re.compile(r"-?(?:0|[1-9]\d{0,17})(\.\d+)?$")
    for i in range(len(cols)):
        vs = [r[i] for r in rows if r[i] not in (None, "")]
        if vs and all(num.match(x) for x in vs):
            f = float if any("." in x for x in vs) else int
            for r in rows:
                r[i] = f(r[i]) if r[i] not in (None, "") else None
    return cols, rows


def check(srcs):
    out = {}
    for s in srcs or []:
        n = str(s.get("name") or "")
        if not re.fullmatch(r"[A-Za-z_\x80-\uffff][\w\x80-\uffff]{0,40}", n) or n.lower() in ("main", "temp") or n.lower() in out:
            raise ValueError("DB 이름은 겹치지 않게, 글자로 시작하게 붙이세요: %s" % n)
        out[n.lower()] = s
    if not out:
        raise ValueError("함께 읽을 DB 를 하나 넘게 넣으세요")
    if len(out) > SRCS:
        raise ValueError("한 번에 %d개까지입니다" % SRCS)
    return out


def tables(srcs, rootof):
    """→ [{name: 이름.표, type, cols}] — 못 읽은 DB 는 그 이름으로 한 줄(err)."""
    out = []
    for s in check(srcs).values():
        try:
            if s["kind"] == "csv":
                cols, _r = read_csv(rootof(s.get("root")), s.get("path"))
                ts = [{"name": "data", "type": "table", "cols": [{"name": c, "type": "", "pk": False} for c in cols]}]
            else:
                ts = ide.db_tables(s["kind"], rootof(s.get("root")) if s["kind"] == "sqlite" else "", s.get("path"), s.get("conn"))
            out += [dict(t, name=s["name"] + "." + t["name"]) for t in ts]
        except Exception as e:                                            # noqa: BLE001 — 하나가 안 되어도 나머지는
            out.append({"name": s["name"] + " — " + str(e)[:200], "type": "err", "cols": []})
    return out


def _load(con, dst, cols, rows):
    con.execute("CREATE TABLE %s (%s)" % (dst, ", ".join(q(c) for c in cols)))
    con.executemany("INSERT INTO %s VALUES (%s)" % (dst, ",".join("?" * len(cols))), rows)


def _fetch(cur, limit=ROWS):
    """→ (줄들, 넘쳤나)"""
    rows = []
    while True:
        got = cur.fetchmany(5000)
        rows += [tuple(val(v) for v in r) for r in got]
        if not got or len(rows) > limit:
            return rows[:limit], len(rows) > limit


def query(sql, srcs, rootof, rows_max=ROWS):
    """→ db_query 와 같은 모양 + notes[어느 표를 몇 줄 읽었나]."""
    sql = str(sql or "").strip().rstrip(";").strip()
    if not sql:
        raise ValueError("SQL 이 비었습니다")
    if not re.match(r"(?:\s|--[^\n]*\n|/\*.*?\*/)*(select|with|values)\b", sql, re.I | re.S):
        raise ValueError("여러 DB 를 묶을 때는 읽기(SELECT · WITH)만 됩니다")
    src, t0, notes, conns = check(srcs), time.time(), [], {}
    con = sqlite3.connect("file::memory:", uri=True, check_same_thread=False)
    con.text_factory = ide._text
    try:
        for k, s in src.items():
            if s["kind"] == "sqlite":
                full = ide.resolve(rootof(s.get("root")), s.get("path"))
                if not os.path.isfile(full) or not full.lower().endswith(ide.DB_EXT):
                    raise ValueError("SQLite 파일이 아닙니다: %s" % s.get("path"))
                con.execute("ATTACH ? AS %s" % q(s["name"]), ("file:" + quote(full.replace("\\", "/")) + "?mode=ro",))
            else:
                con.execute("ATTACH ':memory:' AS %s" % q(s["name"]))
        ts = tokens(sql)
        words = {bare(t[0]).lower() for t in ts if t[0][0] not in "'"}
        star = any(t[0] == "*" and i and ts[i - 1][0].lower() in ("select", ",", ".", "distinct", "all") for i, t in enumerate(ts))
        need, subs = {}, []
        for i, (t, a, _b) in enumerate(ts):
            k = bare(t).lower()
            if k not in src or t[0] == "'" or i and ts[i - 1][0] == ".":
                continue
            nx = ts[i + 1][0] if i + 1 < len(ts) else ""
            if nx == "." and i + 2 < len(ts):
                need.setdefault((k, bare(ts[i + 2][0]).lower()), 0)
            elif nx == "(" and i + 3 < len(ts) and ts[i + 3][0] == ")" and ts[i + 2][0][0] in "'\"":
                x = ts[i + 2][0]
                subs.append((a, ts[i + 3][2], k, x[1:-1].replace(x[0] * 2, x[0])))

        def my(k):
            if k not in conns:
                conns[k] = ide._mysql(src[k].get("conn"))
            return conns[k]
        for (k, tb) in need:
            s = src[k]
            if s["kind"] == "sqlite":
                continue
            t1 = time.time()
            if s["kind"] == "csv":
                if tb != "data":
                    continue
                cols, rows = read_csv(rootof(s.get("root")), s.get("path"))
                name, more, part = "data", len(rows) > rows_max, ""
                rows = rows[:rows_max]
            else:
                with my(k).cursor() as cur:
                    cur.execute("SELECT TABLE_NAME, COLUMN_NAME, COLUMN_KEY FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND LOWER(TABLE_NAME) = %s ORDER BY ORDINAL_POSITION", (tb,))
                    got = cur.fetchall()
                    if not got:
                        continue                                          # 이름이 겹친 표 별명(u.id)일 수 있다 — 정말 없으면 SQLite 가 말한다
                    name, allc = got[0][0], [r[1] for r in got]
                    cols = allc if star else [c for c in allc if c.lower() in words] or [next((r[1] for r in got if r[2] == "PRI"), allc[0])]
                    part = "" if len(cols) == len(allc) else " · %d열 중 %d열만" % (len(allc), len(cols))
                    cur.execute("SELECT %s FROM `%s` LIMIT %d" % (", ".join("`%s`" % c.replace("`", "``") for c in cols), name.replace("`", "``"), rows_max + 1))
                    rows, more = _fetch(cur, rows_max)
            _load(con, q(s["name"]) + "." + q(name), cols, rows)
            notes.append({"t": "%s.%s" % (s["name"], name), "n": len(rows), "more": more, "ms": int((time.time() - t1) * 1000), "part": part})
        for n, (a, b, k, inner) in enumerate(reversed(subs)):
            s, t1 = src[k], time.time()
            if s["kind"] == "csv":
                raise ValueError("CSV 는 %s.data 로 읽으세요" % s["name"])
            c = my(k) if s["kind"] == "mysql" else ide._sqlite(rootof(s.get("root")), s.get("path"))
            try:
                cur = c.cursor()
                try:
                    cur.execute(inner)
                except Exception as e:                                    # noqa: BLE001
                    raise ValueError("%s: %s" % (s["name"], e))
                if not cur.description:
                    raise ValueError("%s('…') 안에는 SELECT 만 됩니다" % s["name"])
                cols, dup = [], set()
                for d in cur.description:
                    x = d[0]
                    while x.lower() in dup:
                        x += "_"
                    dup.add(x.lower())
                    cols.append(x)
                rows, more = _fetch(cur, rows_max)
            finally:
                if s["kind"] == "sqlite":
                    c.close()
            _load(con, "temp.%s" % q("_q%d" % n), cols, rows)
            sql = sql[:a] + 'temp."_q%d"' % n + sql[b:]
            notes.append({"t": "%s('…')" % s["name"], "n": len(rows), "more": more, "ms": int((time.time() - t1) * 1000), "part": ""})
        con.commit()
        con.set_authorizer(lambda act, *_a: sqlite3.SQLITE_OK if act in OK_ACTS else sqlite3.SQLITE_DENY)
        end = time.time() + SEC
        con.set_progress_handler(lambda: time.time() > end, 20000)
        try:
            cur = con.execute(sql)
            got = cur.fetchmany(ide.DB_ROWS + 1)
        except sqlite3.Error as e:
            m = str(e)
            raise ValueError("%d초가 넘어 멈췄습니다 — 큰 표는 이름('SELECT … WHERE …') 로 먼저 거르세요" % SEC if "interrupted" in m else "읽기만 됩니다" if "not authorized" in m else m)
        cols = [d[0] for d in cur.description or []]
        rs, odd = ide.cells(got[:ide.DB_ROWS])
        return {"cols": cols, "rows": rs, "odd": odd, "more": len(got) > ide.DB_ROWS, "count": min(len(got), ide.DB_ROWS), "ms": int((time.time() - t0) * 1000), "changed": False, "notes": notes}
    finally:
        con.close()
        for c in conns.values():
            try:
                c.rollback()
                c.close()
            except Exception:                                             # noqa: BLE001
                pass
