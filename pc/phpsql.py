"""작업대 — PHP 문자열 안의 SQL (12-15). 글로만 읽는다(PHP 도 SQL 도 돌리지 않는다).

'…' · "…" · heredoc 에서 SQL 로 시작하는 글을 찾고, 이어 붙인 것( . · .= )은 한 문장으로 본다. 끼운 변수는 「모르는 글」(\\x01)로 두어 그 둘레는 판단하지 않는다.
DB 구조(ide.db_tables)를 주면 표·칸 이름을 맞춰 보고 자동 완성·설명을 낸다. 자리는 모두 편집기의 글자 자리(UTF-16).
"""
import bisect
import difflib
import re

H = "\x01"
KEYWORDS = set("""select from where and or not in is null as on join left right inner outer cross full natural using group by order having limit offset asc desc distinct all union except intersect
insert into values value update set delete replace ignore duplicate key create table alter drop truncate index view temporary if exists primary unique foreign references constraint default auto_increment
case when then else end between like rlike regexp exists any some with recursive for lock share mode nowait skip locked interval true false unknown div mod xor binary collate character charset
straight_join force use partition window over rows range preceding following unbounded current row separator escape sql_calc_found_rows high_priority low_priority delayed quick
int integer bigint smallint tinyint varchar char text datetime date time timestamp decimal float double signed unsigned json blob enum year month day hour minute second week quarter microsecond
current_timestamp current_date current_time localtime localtimestamp utc_timestamp engine comment add column modify change rename to first after explain describe show collation returning conflict do nothing
against match boolean language rollup rowid glob cast convert""".split())
FUNCS = """count sum avg min max ifnull coalesce nullif concat concat_ws group_concat length char_length substring replace trim lower upper lpad rpad round ceil floor abs mod now curdate curtime date_format date_add date_sub
datediff timestampdiff str_to_date unix_timestamp from_unixtime last_insert_id json_extract json_unquote find_in_set field greatest least""".split()
START = re.compile(r"\s*\(*\s*(select|insert|update|delete|replace|with|create|alter|truncate|drop)\b", re.I)
SHAPE = re.compile(r"""\s*\(*\s*(?:select\b[\s\S]*?\bfrom\b | (?:insert|replace)\s+(?:low_priority\s+|delayed\s+|ignore\s+)*into\s+\S+ | update\s+[\s\S]+?\sset\s | delete\s+[\s\S]*?\bfrom\s+\S+ | with\s+(?:recursive\s+)?[\w`]+\s+as\s*\(
 | (?:create|alter|drop|truncate)\s+(?:temporary\s+)?table\b)""", re.I | re.X)
SQL = re.compile(r"""(?P<c>--[ \t][^\n]*|\#[^\n]*|/\*.*?(?:\*/|\Z))|(?P<s>'(?:[^'\\]|\\.|'')*(?:'|\Z)|"(?:[^"\\]|\\.|"")*(?:"|\Z))|(?P<q>`[^`]*(?:`|\Z))
 |(?P<v>:[A-Za-z_]\w*|\?|@+\w+)|(?P<n>\d+(?:\.\d+)?\b)|(?P<w>[^\W\d][\w$\x01]*|\x01[\w$\x01]*)|(?P<p><=>|<>|!=|<=|>=|\|\||&&|\S)""", re.S | re.X)


# ---------------------------------------------------------------- PHP 글 → 문자열 조각들
def _dq(s, i, end=None):
    """큰따옴표(또는 heredoc 몸통) 안 — (가린 글, 끝 자리, 끼운 것들). 길이는 원래와 같다."""
    out, n, holes, i0 = [], len(s) if end is None else end, [], i
    while i < n:
        c = s[i]
        if c == '"' and end is None:
            break
        if c == "\\" and i + 1 < n:
            out.append(" " + (s[i + 1] if s[i + 1] in "\"\\$'" else " "))
            i += 2
            continue
        j = 0
        if c == "$" and (m := re.compile(r"\$\w+(?:\[[^\]\n]*\]|->\w+)?").match(s, i)):
            j = m.end()
        elif s.startswith("{$", i) or s.startswith("${", i):
            d, j, q = 0, i, ""
            while j < n:
                if q:
                    if s[j] == "\\":
                        j += 1
                    elif s[j] == q:
                        q = ""
                elif s[j] in "'\"":
                    q = s[j]
                elif s[j] == "{":
                    d += 1
                elif s[j] == "}":
                    d -= 1
                    if not d:
                        break
                j += 1
            j = min(j + 1, n)
        if j:
            holes.append((i - i0, s[i:j]))
            out.append(H * (j - i))
            i = j
            continue
        out.append(c)
        i += 1
    return "".join(out), i, holes


WORD = re.compile(r"\$?[A-Za-z_\x80-￿\\][\w\x80-￿\\]*")
OPS = re.compile(r"\.=|=>|->|\?->|::|[=!]==?|<=>|<=|>=|&&|\|\||\?\?=?|[-+*/%]=|\S")


def php_tokens(s):
    """[(종류, 글, 자리, 끼운 것들)] — 종류: str(가린 글) · w(이름·변수) · op. 주석은 뺀다."""
    out, i, n = [], s.find("<?"), len(s)
    if i < 0:
        return out
    while i < n:
        if s[i].isspace():
            i += 1
            continue
        if s.startswith("?>", i):
            i = s.find("<?", i)
            out.append(("op", ";", i, ()))
            if i < 0:
                break
            i += 2
            continue
        if s.startswith("/*", i):
            i = s.find("*/", i) + 2 if s.find("*/", i) > 0 else n
            continue
        if s.startswith("//", i) or s[i] == "#" and not s.startswith("#[", i):
            m = re.compile(r"\n|\?>").search(s, i)
            i = m.start() if m else n
            continue
        if s[i] == "'":
            m = re.compile(r"(?:[^'\\]|\\.)*", re.S).match(s, i + 1)
            t = re.sub(r"\\(['\\])", r" \1", m.group(0))
            out.append(("str", t, i + 1, ()))
            i = m.end() + 1
            continue
        if s[i] == '"':
            t, e, hs = _dq(s, i + 1)
            out.append(("str", t, i + 1, hs))
            i = e + 1
            continue
        if s.startswith("<<<", i) and (m := re.compile(r"<<<[ \t]*(['\"]?)(\w+)\1[ \t]*\r?\n").match(s, i)):
            e = re.compile(r"^[ \t]*%s\b" % m.group(2), re.M).search(s, m.end())
            end = e.start() if e else n
            t, _e, hs = (s[m.end():end], end, ()) if m.group(1) == "'" else _dq(s, m.end(), end)
            out.append(("str", t, m.end(), hs))
            i = e.end() if e else n
            continue
        m = WORD.match(s, i)
        if m:
            out.append(("w", m.group(0), i, ()))
        else:
            m = OPS.match(s, i)
            out.append(("op", m.group(0), i, ()))
        i = m.end()
    return out


class Stmt:
    """SQL 한 문장 — 이어 붙인 글(buf)과 원래 자리의 짝."""

    def __init__(self):
        self.buf, self.seg, self.holes = "", [], []

    def add(self, t, at, holes=()):
        self.holes += [(len(self.buf) + p, w) for p, w in holes]
        if at is not None:
            self.seg.append((len(self.buf), at, len(t)))
        self.buf += t

    def src(self, a, b):
        """문장 안 자리 → 원래 글 자리(한 조각 안일 때만)."""
        for p, at, n in self.seg:
            if p <= a and b <= p + n:
                return at + a - p, at + b - p
        return None

    def inner(self, off):
        for p, at, n in self.seg:
            if at <= off <= at + n:
                return p + off - at
        return None

    def text(self):
        """DB 탭에 넣을 글 — 끼운 자리는 변수 이름으로."""
        o, i = [], 0
        for p, w in sorted(self.holes):
            o.append(self.buf[i:p])
            o.append(w.strip("{}") or "?")
            i = p
            while i < len(self.buf) and self.buf[i] == H:
                i += 1
        return re.sub(r"[ \t]+\n", "\n", "".join(o) + self.buf[i:]).strip()


def is_sql(t, loose=False):
    m = START.match(t)
    if not m:
        return False
    k = m.group(1)
    if not (k.isupper() or k.islower()):                        # 「Select a file from …」 같은 영어 글
        return False
    if SHAPE.match(t):
        return k.isupper() or bool(re.search(r"[*,=(.`?\x01]|\b(?:where|limit|values|order by|group by|join)\b", t[m.end():], re.I))
    return loose or k.isupper() and k in ("SELECT", "INSERT", "UPDATE", "DELETE") and H in t


def statements(s, at=None):
    """PHP 글 → SQL 문장들. at(커서 자리)이 든 글은 덜 쓴 것도 SQL 로 본다."""
    ts, out, names, i = php_tokens(s), [], {}, 0
    n = len(ts)

    def target(i):
        """i 앞의 대입 왼쪽 — ($sql · ->sql, 연산자)."""
        if i >= 2 and ts[i - 1][1] in ("=", ".=") and ts[i - 2][0] == "w":
            return ("->" if i >= 3 and ts[i - 3][1] in ("->", "::") else "") + ts[i - 2][1].lstrip("$" if i >= 3 and ts[i - 3][1] == "::" else ""), ts[i - 1][1]
        return "", ""
    while i < n:
        k, t, _p, _h = ts[i]
        if k == "w" and t.lower() == "function" and i + 1 < n and ts[i + 1][0] == "w":
            names = {a: b for a, b in names.items() if a.startswith("->")}
        if k != "str":
            if k == "op" and t == "=" and i and ts[i - 1][0] == "w":     # 다른 것을 새로 넣으면 끊는다 — $sql = $sql . "…" 는 잇는다
                v = target(i + 1)[0]
                if v in names and not (i + 2 < n and ts[i + 1][1] == ts[i - 1][1] and ts[i + 2][1] == "."):
                    names.pop(v)
            i += 1
            continue
        v, op = target(i)
        if not v and i >= 4 and ts[i - 1][1] == "." and ts[i - 2][1] == ts[i - 4][1] and ts[i - 3][1] == "=":
            v, op = ts[i - 2][1], ".="
        st, j = Stmt(), i
        while j < n:                                                 # " … " . $x . " … "
            if ts[j][0] == "str":
                st.add(ts[j][1], ts[j][2], ts[j][3])
                j += 1
            else:
                a, d = j, 0
                while j < n and (d or ts[j][1] not in (".", ";", ",", ")", "]", "}", "?", ":", "=>")):
                    d += (ts[j][1] in ("(", "[", "{")) - (ts[j][1] in (")", "]", "}"))
                    j += 1
                e = ts[j][2] if j < n else len(s)
                st.add(H, None, [(0, s[ts[a][2]:e].strip() if a < n else "")])
            if j < n and ts[j][1] == ".":
                j += 1
                continue
            break
        here = at is not None and st.inner(at) is not None
        if op == ".=" and v in names:
            b = names[v]
            for p, a, m in st.seg:
                b.seg.append((p + len(b.buf), a, m))
            b.holes += [(p + len(b.buf), w) for p, w in st.holes]
            b.buf += st.buf
        elif is_sql(st.buf, here):
            out.append(st)
            if v:
                names[v] = st
        elif v and op == "=":
            names.pop(v, None)
        i = max(j, i + 1)
    return out


# ---------------------------------------------------------------- SQL 풀기
class Scope:
    def __init__(self, up=None):
        self.up, self.refs, self.tabs, self.alias, self.open, self.join = up, {}, [], set(), False, False   # open: 모르는 표가 섞임

    def chain(self):
        s = self
        while s:
            yield s
            s = s.up


def lex(buf):
    """[(종류, 글, 시작, 끝)] — sprintf 의 %s · {이름} 은 모르는 글로. 주석은 뺀다."""
    b = re.sub(r"%(?:\d+\$)?[-+0-9.]*[sdfu](?!\w)|\{[\w.:]+\}", lambda m: H * len(m.group(0)), buf)
    return [(m.lastgroup, m.group(0), m.start(), m.end()) for m in SQL.finditer(b)], b


def name_of(t):
    return t[1].strip("`") if t[0] in "wq" else t[1].strip('" ') if t[1][0] == '"' else ""


class Sql:
    """한 문장의 표·별칭·칸."""

    def __init__(self, st):
        self.st = st
        self.t, self.b = lex(st.buf)
        self.sc = [None] * len(self.t)                           # 토큰마다의 범위
        self.tab = {}                                            # 표 이름 토큰 → 이름(모르면 None)
        self.skip = set()                                        # 별칭 · db 이름 — 칸이 아닌 것
        self.ctes = set()
        self._walk()

    def kw(self, i):
        return self.t[i][1].lower() if 0 <= i < len(self.t) and self.t[i][0] == "w" else ""

    def at(self, i):
        return self.t[i][1] if 0 <= i < len(self.t) else ""

    def _walk(self):
        t, n = self.t, len(self.t)
        sc = Scope()
        fr, want, clause, i = [], False, "", 0                    # fr: 열린 괄호 [종류, 바깥 범위, want, clause]
        while i < n:
            self.sc[i] = sc
            w, x = self.kw(i), t[i][1]
            if x == "(":
                if self.kw(i + 1) in ("select", "with"):
                    fr.append(("sub", sc, want, clause))
                    sc, want, clause = Scope(sc), False, ""
                elif want:
                    fr.append(("tab", sc, want, clause))
                else:
                    fr.append(("fn", sc, False, clause))
                    clause = "cols" if i and (i - 1) in self.tab and clause == "into" else "fn"
            elif x == ")" and fr:
                kind, up, was, cl = fr.pop()
                if kind == "sub":
                    sc, clause = up, cl
                    if was:                                        # FROM ( … ) 별칭
                        sc.open = True
                        i = self._alias(i + 1, None, sc)
                        want = False
                        continue
                elif kind == "fn":
                    clause = cl
                want = False
            elif w in ("union", "except", "intersect"):
                sc, want, clause = Scope(sc.up), False, ""
            elif w == "with" or clause == "with" and x == ",":
                clause = "with"
                k = i + (2 if self.kw(i + 1) == "recursive" else 1)
                if self.kw(k + 1) == "as" or self.at(k + 1) == "(":
                    self.ctes.add(name_of(t[k]).lower())
                    self.skip.add(k)
            elif clause != "fn" and (w == "from" or w.endswith("join") or w == "into" or w == "table" and self.kw(i - 1) in ("create", "alter", "drop", "truncate", "temporary") or w == "update" and self.kw(i - 1) not in ("key", "for")):
                want, clause = True, {"into": "into", "update": "update"}.get(w, "from")
                sc.join = sc.join or self.kw(i - 1) == "natural"
            elif w in ("where", "on", "set", "values", "value", "group", "order", "having", "limit", "using", "select", "duplicate", "returning") and not (w == "value" and clause != "into"):
                want, clause = False, w
                sc.join = sc.join or w == "using"
            elif x == "," and clause in ("from", "update"):
                want = True
            elif x == "," and clause == "on" and self._is_ref(i + 1):   # FROM a JOIN b ON … , c
                want = True
            elif want and w in ("ignore", "low_priority", "quick", "if", "not", "exists", "only", "lateral"):
                pass
            elif want and (t[i][0] in "wq" and not (w in KEYWORDS and H not in x and t[i][0] == "w") or x[0] == '"'):   # FROM "orders" 도 표
                i = self._table(i, sc)
                want = False
                continue
            elif w == "as" and clause in ("values", "value") and i + 1 < n and t[i + 1][0] in "wq":   # VALUES (…) AS 새줄 ON DUPLICATE KEY …
                sc.refs[name_of(t[i + 1]).lower()] = next((a for a in sc.tabs if a), None)
                self.skip.add(i + 1)
                self.sc[i + 1] = sc
                i += 1
            elif w == "as" and clause == "select" and i + 1 < n and t[i + 1][0] in "wqs":
                sc.alias.add(self.at(i + 1).strip("`'\"").lower())
                self.skip.add(i + 1)
                self.sc[i + 1] = sc
                i += 1
            elif clause == "select" and t[i][0] in "wq" and w not in KEYWORDS and i and (t[i - 1][0] in "nsqv" or self.at(i - 1) == ")" or t[i - 1][0] == "w" and (self.kw(i - 1) not in KEYWORDS or self.kw(i - 1) in ("end", "null"))) and (self.at(i + 1) in (",", ")", "") or self.kw(i + 1) == "from"):
                sc.alias.add(name_of(t[i]).lower())                # 식 별칭(AS 없이)
                self.skip.add(i)
            i += 1

    def _is_ref(self, i):
        return i < len(self.t) and self.t[i][0] in "wq" and self.at(i + 1) not in (".", "(", "=") and self.kw(i) not in KEYWORDS and (self.t[i + 1][0] == "w" if i + 1 < len(self.t) else True)

    def _table(self, i, sc):
        self.sc[i] = sc
        db = False
        while self.at(i + 1) == "." and i + 2 < len(self.t) and self.t[i + 2][0] in "wq":   # db.표
            self.skip.add(i)
            self.sc[i + 1] = self.sc[i + 2] = sc
            i, db = i + 2, True
        n = name_of(self.t[i])
        known = None if H in n or db or n.lower() in self.ctes else n
        self.tab[i] = known
        if known is None:
            sc.open = True
        sc.tabs.append(known)
        return self._alias(i + 1, known, sc, n)

    def _alias(self, i, table, sc, name=""):
        j = i + 1 if self.kw(i) == "as" else i
        if j < len(self.t) and self.t[j][0] in "wq" and (self.t[j][0] == "q" or self.kw(j) not in KEYWORDS) and H not in self.at(j):
            for z in range(i, j + 1):
                self.sc[z] = sc
            self.skip.add(j)
            sc.refs[name_of(self.t[j]).lower()] = table
            if name:
                sc.refs.setdefault(name.lower(), table)
            return j + 1
        if name and H not in name:
            sc.refs.setdefault(name.lower(), table)
        return i

    def cols(self):
        """칸으로 보이는 토큰 — (자리, 앞에 붙은 이름 또는 '')."""
        for i, (k, x, _a, _b) in enumerate(self.t):
            if k not in "wq" or i in self.tab or i in self.skip or self.at(i + 1) in ("(", ".") or H in x:
                continue
            if self.at(i - 1) == "." and i >= 2 and self.t[i - 2][0] in "wq":
                if k == "w" and x.lower() in KEYWORDS and self.t[i - 1][3] < _a:      # 쓰다 만 「o. LIMIT」
                    continue
                yield i, name_of(self.t[i - 2])
            elif k == "q" or x.lower() not in KEYWORDS:
                yield i, ""


def near(n, names):
    m = difflib.get_close_matches(n.lower(), [x.lower() for x in names], 1, 0.75)
    return next(x for x in names if x.lower() == m[0]) if m else ""


def check(q, db):
    """DB 구조와 맞춰 보기 → [(토큰 자리, 말, 고칠 이름)]. 모르는 것이 섞인 자리는 말하지 않는다."""
    out = []
    ddl = q.kw(0) in ("create", "alter", "drop", "truncate")
    if ddl:
        return out
    for i, n in q.tab.items():
        if n and n.lower() not in db:
            to = near(n, [t["name"] for t in db.values()]) if q.t[i][0] != "s" else ""
            glued = re.match(r"(.+?)(where|and|or|order|group|left|inner|join|limit|set|values|on)$", n, re.I)
            if glued and glued.group(1).lower() in db:
                out.append((i, "띄어쓰기가 빠져 「%s」 로 붙습니다 — 이어 붙인 글 사이에 빈칸이 있어야 합니다" % n, ""))
            else:
                out.append((i, "DB 에 없는 표입니다: %s" % n, to))
    bad = {q.tab[i].lower() for i, _m, _t in out}
    holes = H in q.b
    for i, pre in q.cols():
        sc, n = q.sc[i], name_of(q.t[i])
        if sc is None or not n:
            continue
        if pre:
            if H in pre:
                continue
            hit = next((s for s in sc.chain() if pre.lower() in s.refs), None)
            if not hit:
                if not holes and not any(s.open for s in sc.chain()) and any(s.tabs for s in sc.chain()) and pre.lower() not in q.ctes:
                    out.append((i - 2, "이 SQL 에 없는 별칭입니다: %s" % pre, ""))
                continue
            t = hit.refs[pre.lower()]
            if t and t.lower() in db and n.lower() not in db[t.lower()]["by"]:
                out.append((i, "%s 표에 없는 칸입니다: %s" % (db[t.lower()]["name"], n), near(n, [c["name"] for c in db[t.lower()]["cols"]])))
            continue
        ss = list(sc.chain())
        if any(s.open for s in ss) or any(n.lower() in s.alias for s in ss) or any(n.lower() in s.refs for s in ss):
            continue
        tabs = [t.lower() for s in ss for t in s.tabs if t]
        if not tabs or any(t in bad or t not in db for t in tabs):
            continue
        own = {t for t in sc.tabs if t and n.lower() in db[t.lower()]["by"]}
        if not any(n.lower() in db[t]["by"] for t in tabs):
            if re.search(r"\x01", q.b[max(0, q.t[i][2] - 1):q.t[i][3] + 1]):
                continue
            out.append((i, "%s 에 없는 칸입니다: %s" % (" · ".join(dict.fromkeys(db[t]["name"] for t in tabs)), n), near(n, [c["name"] for t in tabs for c in db[t]["cols"]])))
        elif len(own) > 1 and not sc.join and q.kw(0) not in ("insert", "replace"):
            out.append((i, "어느 표의 칸인지 정해지지 않습니다: %s — %s 에 모두 있습니다" % (n, " · ".join(sorted(own))), ""))
    return out + _count(q)


def _count(q):
    """INSERT INTO t (칸들) VALUES (값들) — 개수."""
    if q.kw(0) not in ("insert", "replace"):
        return []
    i = next((i for i in q.tab), None)
    if i is None or q.at(i + 1) != "(":
        return []

    def group(i):
        d, n, e = 0, 1, i
        for e in range(i, len(q.t)):
            x = q.at(e)
            d += (x == "(") - (x == ")")
            if x == "," and d == 1:
                n += 1
            if d == 0:
                return n, e
        return 0, e
    a, e = group(i + 1)
    if not a or H in q.b[q.t[i + 1][2]:q.t[e][3]] or q.kw(e + 1) not in ("values", "value"):
        return []
    out, e = [], e + 2
    while q.at(e) == "(":
        b, z = group(e)
        if b and b != a and not (b == 1 and H in q.b[q.t[e][2]:q.t[z][3]]):
            out.append((e, "칸은 %d개인데 값은 %d개입니다" % (a, b), ""))
        if q.at(z + 1) != ",":
            break
        e = z + 2
    return out


# ---------------------------------------------------------------- 화면이 부르는 것
def schema(tables):
    return {t["name"].lower(): dict(t, by={c["name"].lower(): c for c in t["cols"]}) for t in tables or []}


class _U16:
    """파이썬 글자 자리 ↔ 편집기 자리(그림 글자는 두 칸)."""

    def __init__(self, s):
        self.a = [i for i, c in enumerate(s) if ord(c) > 0xffff]
        self.b = [i + n for n, i in enumerate(self.a)]

    def out(self, i):
        return i + bisect.bisect_left(self.a, i)

    def inn(self, i):
        return i - bisect.bisect_left(self.b, i)


def scan(text, tables=None):
    """파일 하나 → {toks: [[시작, 끝, 색]], probs: [[시작, 끝, 말, 고칠 이름]], segs: [[시작, 끝]], n}. 색: k 예약어 · f 함수 · t 표 · c 칸 · s 글 · v 자리표."""
    u, db = _U16(text), schema(tables)
    toks, probs, segs, sts = [], [], [], statements(text)
    for st in sts:
        q = Sql(st)
        segs += [[u.out(at), u.out(at + n)] for _p, at, n in st.seg]

        def put(a, b, *more):
            r = st.src(a, b)
            if r:
                return [u.out(r[0]), u.out(r[1]), *more]
            return None
        for i, (k, x, a, b) in enumerate(q.t):
            c = "t" if i in q.tab else "s" if k == "s" else "v" if k in "vn" else "c" if k == "q" else ("f" if q.at(i + 1) == "(" and x.lower() not in ("in", "values", "and", "or", "on", "as", "exists", "not", "from", "join", "using", "where", "key", "over") else "k" if x.lower() in KEYWORDS and q.at(i - 1) != "." else "c") if k == "w" else ""
            if c and not (k == "w" and H in x):
                r = put(a, b, c)
                if r:
                    toks.append(r)
        if db:
            for i, msg, to in check(q, db):
                a, b = q.t[i][2], q.t[i][3]
                r = put(a, b, msg, to)
                if not r:                                            # 두 글에 걸친 이름 — 앞 글에 든 만큼만 표시(고치기는 없음)
                    e = next((p + n for p, _at, n in st.seg if p <= a < p + n), None)
                    r = put(a, e, msg, "") if e else None
                if r:
                    probs.append(r)
    return {"toks": toks[:6000], "probs": probs[:300], "segs": segs[:2000], "n": len(sts)}


def _find(text, off):
    u = _U16(text)
    o = u.inn(off)
    for st in statements(text, o):
        p = st.inner(o)
        if p is not None:
            return st, p, u
    return None, 0, u


def complete(text, off, tables=None, rels=None):
    """커서 자리의 후보 → {from(바꿀 시작 자리), list: [{l 이름, k 종류, d 설명, i 넣을 글}]}."""
    st, p, u = _find(text, off)
    if not st:
        return {"list": []}
    q, db = Sql(st), schema(tables)
    cur = next((i for i, t in enumerate(q.t) if t[2] < p <= t[3] and t[0] in "wq"), None)
    inside = next((t for t in q.t if t[0] == "s" and t[2] < p < t[3]), None)
    if inside or any(t[0] in "nv" and t[2] < p <= t[3] for t in q.t):
        return {"list": []}
    last = max((i for i, t in enumerate(q.t) if t[3] <= p and i != cur), default=-1)
    src = st.src(q.t[cur][2], p) if cur is not None else st.src(p, p)
    if not src or last < 0:
        return {"list": []}
    sc = q.sc[last] or Scope()
    if q.at(last) == ")" and last + 1 < len(q.t) and q.sc[last + 1]:
        sc = q.sc[last + 1]
    out, frm = [], u.out(src[0])
    col = lambda t, c: {"l": c["name"], "k": "c", "d": "%s%s · %s" % ("🔑 " if c.get("pk") else "", c.get("type") or "", t)}  # noqa: E731
    if q.at(last) == ".":
        pre = name_of(q.t[last - 1]).lower() if last else ""
        t = next((s.refs[pre] for s in sc.chain() if pre in s.refs), None) or (pre if pre in db else None)
        return {"from": frm, "list": [col(db[t.lower()]["name"], c) for c in db[t.lower()]["cols"]] if t and t.lower() in db else []}
    w = q.kw(last)
    tables_here = w in ("from", "into", "update", "table") or w.endswith("join") or q.at(last) == "," and _from_comma(q, last)
    if tables_here:
        return {"from": frm, "list": [{"l": t["name"], "k": "t", "d": ("뷰" if t.get("type") == "view" else "표") + " · 칸 %d" % len(t["cols"])} for t in db.values()]}
    refs = {}
    for s in sc.chain():
        for a, t in s.refs.items():
            if t and t.lower() in db:
                refs.setdefault(a, t)
    if w == "on":                                                    # 이어지는 칸 짝 — FK · 이름으로 추정
        names = {}
        for a, t in refs.items():
            if a != t.lower() or t.lower() not in [x.lower() for b, x in refs.items() if b != a]:
                names.setdefault(t.lower(), []).append(a)
        new = next((t for t in reversed(sc.tabs) if t), "").lower()
        for r in rels or []:
            a, b = r["from"].lower(), r["to"].lower()
            if a in names and b in names and new in (a, b):
                x, y = names[a][-1], names[b][-1] if a != b else names[b][0]
                out.append({"l": " AND ".join("%s.%s = %s.%s" % (x, c, y, d or "id") for c, d in zip(r["cols"], r["to_cols"])), "k": "j", "d": "이름으로 추정" if r.get("guess") else "외래 키"})
    into = next((i for i in q.tab), None) if q.kw(0) in ("insert", "replace") else None
    seen = set()
    many = len({t.lower() for t in refs.values()}) > 1
    for a, t in refs.items() if into is None or last <= into or not q.tab[into] else [(q.tab[into].lower(), q.tab[into])]:
        if t.lower() not in db or t.lower() in seen:
            continue
        seen.add(t.lower())
        short = next((b for b, z in refs.items() if z.lower() == t.lower() and b != t.lower()), a)
        for c in db[t.lower()]["cols"]:
            o = col(db[t.lower()]["name"], c)
            if many and into is None:
                o["i"] = short + "." + c["name"]
            out.append(o)
        if into is None:
            out.append({"l": short, "k": "a", "d": "별칭 · " + t if short != t.lower() else "표"})
    out += [{"l": k.upper(), "k": "k", "d": ""} for k in ("select", "from", "where", "and", "or", "not", "in", "is null", "is not null", "like", "between", "left join", "inner join", "on", "as", "group by", "order by", "having", "limit", "distinct",
                                                          "values", "set", "case when", "then", "else", "end", "asc", "desc", "union all", "exists", "insert into", "update", "delete from", "on duplicate key update")]
    out += [{"l": f.upper() + "()", "k": "f", "d": "함수", "i": f.upper() + "($0)"} for f in FUNCS]
    return {"from": frm, "list": out}


def _from_comma(q, i):
    d = 0
    for j in range(i - 1, -1, -1):
        x = q.at(j)
        d += (x == ")") - (x == "(")
        if d < 0:
            return False
        if d == 0 and q.kw(j) in ("from", "update"):
            return True
        if d == 0 and q.kw(j) in ("select", "where", "set", "on", "group", "order", "having", "values", "limit", "into"):
            return False
    return False


def hover(text, off, tables=None):
    """커서 밑의 표·칸 설명 → {from, to, md} 또는 {}."""
    st, p, u = _find(text, off)
    if not st:
        return {}
    q, db = Sql(st), schema(tables)
    i = next((i for i, t in enumerate(q.t) if t[2] <= p < t[3] and t[0] in "wq"), None)
    if i is None:
        return {}
    n, md, sc = name_of(q.t[i]).lower(), "", q.sc[i]
    ref = next((s.refs[n] for s in sc.chain() if n in s.refs), None) if sc else None
    t = db.get((q.tab.get(i) or "").lower()) or (db.get((ref or "").lower()) if q.at(i - 1) != "." else None)
    if t:
        md = "**%s** %s\n\n" % (t["name"], "뷰" if t.get("type") == "view" else "표") + "\n".join("- %s`%s` %s" % ("🔑 " if c.get("pk") else "", c["name"], c.get("type") or "") for c in t["cols"][:40]) + ("\n- … 칸 %d개 더" % (len(t["cols"]) - 40) if len(t["cols"]) > 40 else "")
    elif sc:
        pre = name_of(q.t[i - 2]).lower() if q.at(i - 1) == "." and i > 1 else ""
        ts = [next((s.refs[pre] for s in sc.chain() if pre in s.refs), None)] if pre else [x for s in sc.chain() for x in s.tabs]
        hit = [(db[x.lower()]["name"], db[x.lower()]["by"][n]) for x in dict.fromkeys(ts) if x and x.lower() in db and n in db[x.lower()]["by"]]
        md = "\n\n".join("**%s**.`%s` %s%s" % (a, c["name"], c.get("type") or "", " 🔑" if c.get("pk") else "") for a, c in hit)
    r = st.src(q.t[i][2], q.t[i][3])
    return {"from": u.out(r[0]), "to": u.out(r[1]), "md": md} if md and r else {}


def at(text, off):
    """커서가 든 SQL 한 문장(끼운 자리는 변수 이름)."""
    st, _p, _u = _find(text, off)
    return st.text() if st else ""
