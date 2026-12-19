# -*- coding: utf-8 -*-
"""옛 PHP(4·5·7) 에서 올라올 때 걸리는 것 (2026-12-16). 글로만 읽는다 — PHP 가 없어도 된다.

phpver.py(8.x 에서 없어질 것)가 안 보는 것을 본다: 5.4~8.0 사이에 없어진 문법·함수, 조용히 뜻이 바뀌는 것, 서버 설정에 달린 것, 그리고 보안.
갈래: gone 멈춤(또는 아예 안 불림) · chg 안 멈추고 결과가 달라짐 · dep 경고 · env 서버 설정·확장에 달림 · sec 보안.
결과 한 줄: (시작, 끝, 갈래, 버전, 묶음, 이름, 말, 고칠 글) — 고칠 글은 뜻이 같을 때만.
"""
import bisect
import re

import phpsql
import phpver
from phpver import NEW, _args, _close, num

KW = {"if", "while", "for", "foreach", "switch", "array", "isset", "empty", "list", "match", "catch", "return", "use", "elseif", "echo", "print", "exit", "die", "unset", "function", "fn", "and", "or", "xor", "declare", "include",
      "include_once", "require", "require_once", "new", "clone", "static", "eval", "case"}
NOTCALL = {"->", "?->", "::", "function", "new", "fn", "const", "class", "&function"}
HINT = [("mysql_", "mysqli 나 PDO 로"), ("mssql_", "sqlsrv 나 PDO 로"), ("sybase_", "PDO 로"), ("mcrypt_", "openssl_encrypt()/openssl_decrypt() 로"), ("mdecrypt_", "openssl_decrypt() 로"), ("ibase_", "PECL interbase 나 PDO 로"), ("wddx_", "json_encode() 로"),
        ("xmlrpc_", "PECL xmlrpc 나 composer 꾸러미로"), ("session_", "$_SESSION 으로"), ("imageps", "imagettftext() 로")]
PRE = {"mysql_": ("7.0", "mysql_* 함수"), "mssql_": ("7.0", "mssql_* 함수"), "sybase_": ("7.0", "sybase_* 함수"), "mcrypt_": ("7.2", "mcrypt_* 함수"), "ibase_": ("7.4", "ibase_* 함수"), "wddx_": ("7.4", "wddx_* 함수"), "xmlrpc_": ("8.0", "xmlrpc_* 함수"), "imageps": ("7.0", "imageps* 함수")}
MOVED = {"imap_": "imap", "oci_": "oci8", "pspell_": "pspell"}                   # 8.4 부터 PHP 에 안 들어 있다(PECL 로 따로)
GONE = {"session_register": "5.4", "session_unregister": "5.4", "session_is_registered": "5.4", "import_request_variables": "5.4", "define_syslog_variables": "5.4", "mysqli_bind_param": "5.4", "mysqli_bind_result": "5.4", "mysqli_fetch": "5.4",
        "mysqli_client_encoding": "5.4", "mysqli_get_metadata": "5.4", "mysqli_param_count": "5.4", "mysqli_send_long_data": "5.4", "php_logo_guid": "5.5", "zend_logo_guid": "5.5", "set_socket_blocking": "7.0", "mdecrypt_generic": "7.2",
        "recode": "7.4", "recode_string": "7.4", "recode_file": "7.4", "imap_header": "8.0"}
TO = {"set_socket_blocking": "stream_set_blocking", "imap_header": "imap_headerinfo", "mysqli_bind_param": "mysqli_stmt_bind_param", "mysqli_bind_result": "mysqli_stmt_bind_result", "mysqli_fetch": "mysqli_stmt_fetch",
      "mysqli_client_encoding": "mysqli_character_set_name", "mysqli_get_metadata": "mysqli_stmt_result_metadata", "mysqli_param_count": "mysqli_stmt_param_count", "mysqli_send_long_data": "mysqli_stmt_send_long_data"}
SUPER = {"$HTTP_GET_VARS": "$_GET", "$HTTP_POST_VARS": "$_POST", "$HTTP_COOKIE_VARS": "$_COOKIE", "$HTTP_SERVER_VARS": "$_SERVER", "$HTTP_ENV_VARS": "$_ENV", "$HTTP_SESSION_VARS": "$_SESSION", "$HTTP_POST_FILES": "$_FILES"}
RESV = {"int": "7.0", "float": "7.0", "bool": "7.0", "string": "7.0", "true": "7.0", "false": "7.0", "null": "7.0", "void": "7.1", "iterable": "7.1", "object": "7.2", "mixed": "8.0", "match": "8.0", "never": "8.1", "readonly": "8.1", "fn": "7.4"}
INPUT = {"$_GET", "$_POST", "$_REQUEST", "$_COOKIE"}
IN_RX = re.compile(r"\$_(?:GET|POST|REQUEST|COOKIE)\b")
RUN = {"system", "exec", "shell_exec", "passthru", "popen", "proc_open"}
BORN = dict({"hex2bin": "5.4", "http_response_code": "5.4", "session_status": "5.4", "array_column": "5.5", "boolval": "5.5", "password_hash": "5.5", "password_verify": "5.5", "json_last_error_msg": "5.5", "hash_equals": "5.6", "random_int": "7.0",
             "random_bytes": "7.0", "intdiv": "7.0", "error_clear_last": "7.0", "is_iterable": "7.1", "mb_ord": "7.2", "mb_chr": "7.2", "mb_scrub": "7.2", "is_countable": "7.3", "array_key_first": "7.3", "array_key_last": "7.3", "hrtime": "7.3", "mb_str_split": "7.4"}, **NEW)
CLEAR = {"trim", "stripslashes", "nl2br", "urldecode", "strtolower", "strtoupper", "ucfirst", "rtrim", "ltrim", "sprintf", "implode", "join", "str_replace", "echo", "print", "iconv", "mb_convert_encoding"}      # 지나가도 위험이 그대로인 함수
CMP = {"==", "===", "!=", "!==", "?", "=", "&&", "||", "<", ">", "<=", ">=", "??", "and", "or"}
GUARD = {"version_compare", "php_version", "php_version_id", "phpversion", "function_exists", "extension_loaded", "is_callable", "php_major_version"}
BACK = {"arrayaccess": {"offsetget", "offsetset", "offsetexists", "offsetunset"}, "iterator": {"current", "key", "next", "rewind", "valid"}, "countable": {"count"}, "iteratoraggregate": {"getiterator"}, "jsonserializable": {"jsonserialize"},
        "seekableiterator": {"current", "key", "next", "rewind", "valid", "seek"}, "sessionhandlerinterface": {"open", "close", "read", "write", "destroy", "gc"}}
PDOS = {"pdo": {"query"}, "pdostatement": {"fetchall", "setfetchmode"}}
MODS = {"public", "protected", "private", "static", "final", "abstract", "var", "readonly"}


def tags(s, ts):
    """PHP 를 여는 자리들 — 첫 「<?」 와, 토큰이 「?>」 뒤에서 다시 찾은 자리."""
    out = [s.find("<?")] if "<?" in s else []
    return out + [t[2] for t in ts if t[0] == "op" and t[1] == ";" and t[2] > 0 and s.startswith("<?", t[2])]


def decl(ts):
    """→ {cls: [{n, x, t, k, a, b, at, m: {소문자: (이름, static, 자리, 보임, 몸통 끝)}, p: {속성}, dyn}], fns: [(이름, 자리, 몸통 끝)], con: {상수}, ns}"""
    cls, fns, con, ns, n, i = [], [], set(), "", len(ts), 0
    st = []                                                                # 열린 { 의 [자리, 클래스 또는 None]
    attr = False
    while i < n:
        k, x, at = ts[i][:3]
        w, p1 = x.lower(), ts[i - 1][1] if i else ""
        if k == "op":
            if x == "{":
                st.append(None)
            elif x == "}" and st:
                st.pop()
            elif x == "#" and i + 1 < n and ts[i + 1][1] == "[":
                e = _close(ts, i + 1)
                attr = attr or any("allowdynamic" in t[1].lower() for t in ts[i:e])
                i = e + 1
                continue
            i += 1
            continue
        if k != "w":
            i += 1
            continue
        top = next((c for c in reversed(st) if c), None)
        direct = bool(st) and st[-1] is not None
        if w == "namespace" and i + 1 < n and ts[i + 1][0] == "w":
            ns = ts[i + 1][1]
        elif w in ("class", "interface", "trait") and p1 not in ("->", "::", "?->") and i + 1 < n and (ts[i + 1][0] == "w" or p1.lower() == "new"):
            j = i + 1
            named = ts[j][0] == "w" and ts[j][1].lower() not in ("extends", "implements")
            c = {"n": ts[j][1] if named else "", "x": [], "i": [], "t": [], "k": w, "at": ts[j][2] if named else at, "m": {}, "p": set(), "dyn": attr, "c": set()}
            attr, mode = False, ""
            if ts[j][1] == "(":
                j = _close(ts, j) + 1
            elif named:
                j += 1
            while j < n and ts[j][1] != "{":
                if ts[j][0] == "w":
                    if ts[j][1].lower() in ("extends", "implements"):
                        mode = ts[j][1].lower()[0]
                    elif mode:
                        c["x" if mode == "e" else "i"].append(ts[j][1])
                j += 1
            if j < n:
                c["a"], c["b"] = j, _close(ts, j)
                cls.append(c)
                st.append(c)
            i = j + 1
            continue
        elif w == "use" and direct:
            j = i + 1
            while j < n and ts[j][1] not in (";", "{"):
                if ts[j][0] == "w":
                    top["t"].append(ts[j][1])
                j += 1
            i = _close(ts, j) + 1 if j < n and ts[j][1] == "{" else j
            continue
        elif w == "function" and p1 not in ("->", "::", "?->"):
            j = i + 1
            if j < n and ts[j][1] == "&":
                j += 1
            if j + 1 < n and ts[j][0] == "w" and ts[j + 1][1] == "(":
                e = _close(ts, j + 1)
                q = e + 1
                while q < n and ts[q][1] not in ("{", ";"):
                    q += 1
                end = _close(ts, q) if q < n and ts[q][1] == "{" else q
                if direct:
                    ms, b = set(), i - 1
                    while b >= 0 and ts[b][0] == "w" and ts[b][1].lower() in MODS:
                        ms.add(ts[b][1].lower())
                        b -= 1
                    top["m"].setdefault(ts[j][1].lower(), (ts[j][1], "static" in ms, ts[j][2], "private" if "private" in ms else "protected" if "protected" in ms else "public", i, end))
                    if ts[j][1].lower() == "__construct":                 # 생성자에서 바로 만드는 속성
                        for a, z in _args(ts, j + 1)[0]:
                            if any(t[1].lower() in ("public", "private", "protected", "readonly") for t in ts[a:z]):
                                top["p"] |= {t[1][1:] for t in ts[a:z] if t[1].startswith("$")}
                else:
                    fns.append((ts[j][1], ts[j][2], i, end))
                i = q                                                      # 인자의 기본값에 걸리지 않게 몸통부터
                continue
        elif direct and w in MODS or direct and x.startswith("$"):
            j = i
            while j < n and ts[j][1] not in (";", "{", "("):              # public $a = 1, $b;
                if ts[j][0] == "w" and ts[j][1].startswith("$"):
                    top["p"].add(ts[j][1][1:])
                if ts[j][1].lower() in ("function", "const"):
                    break
                if ts[j][1] == "=":
                    while j < n and ts[j][1] not in (",", ";"):
                        j = _close(ts, j) + 1 if ts[j][1] in ("(", "[") else j + 1
                    continue
                j += 1
            i = max(j, i + 1)
            continue
        elif w == "const" and direct:
            con |= {t[1] for t in ts[i + 1:i + 4] if t[0] == "w"}
        elif w == "const":
            con |= {t[1] for t in ts[i + 1:i + 2] if t[0] == "w"}
        elif w == "define" and i + 2 < n and ts[i + 1][1] == "(" and ts[i + 2][0] == "str":
            con.add(ts[i + 2][1].strip())
        i += 1
    return {"cls": cls, "fns": fns, "con": con, "ns": ns}


def _sql(t):
    return bool(re.match(r"\s*\(*\s*(?:select\b.*?\bfrom\b|insert\s+(?:\w+\s+)?into\b|update\b.*?\bset\b|delete\s+from\b|replace\s+into\b)", t, re.I | re.S))


def scan(text, ts, hi, mine=lambda n: False, consts=frozenset()):
    """한 파일 — 다른 파일을 몰라도 되는 것."""
    out, n, HI = [], len(ts), num(hi)
    strs = {t[1].lstrip("\\").lower() for t in ts if t[0] == "str" and len(t[1]) < 60}
    guard = any(t[1].lower() in ("function_exists", "extension_loaded") for t in ts if t[0] == "w")
    both = any(t[1].lower() in ("mysqli_query", "mysqli_connect") for t in ts if t[0] == "w")

    def put(a, b, kind, ver, g, name, msg, fix=""):
        if kind == "sec" or HI >= num(ver):
            out.append((a, b, kind, ver, g, name, msg, fix))

    def tok(i, kind, ver, g, msg, fix="", name=""):
        put(ts[i][2], ts[i][2] + len(ts[i][1]), kind, ver, g, name or g, msg, fix)
    # ---- 여는 표시
    for a in tags(text, ts):
        if not re.match(r"<\?(?:php\b|=|xml\b)", text[a:a + 6], re.I):
            put(a, a + 2, "env", "5.4", "짧은 여는 표시 <?", "<?", "php.ini 의 short_open_tag 가 꺼진 서버에서는 코드가 화면에 그대로 나옵니다 — <?php 로", "<?php" + ("" if text[a + 2:a + 3].isspace() else " "))
    for m in re.finditer(r"<script\s+language\s*=\s*['\"]?php['\"]?\s*>", text, re.I):
        put(m.start(), m.end(), "gone", "7.0", "<script language=\"php\">", "<script language=\"php\">", "PHP 7.0 부터 이 표시 안의 코드는 돌지 않고 그대로 나옵니다 — <?php 로")
    for m in re.finditer(r"<%=?\s*(?:echo\s+|print\s+)?\$\w+[^%\n]*%>", text):
        put(m.start(), m.start() + 2, "gone", "7.0", "ASP 방식 표시 <% %>", "<%", "PHP 7.0 에서 없어졌습니다 — <?php ?> 로")
    st = [[[], None]]                                                      # 깊이마다 [열린 ? 들, 끝난 세모식이 짧은 것인가]
    for i in range(n):
        k, x, at, hs = ts[i]
        p1 = ts[i - 1][1] if i else ""
        nx, n2 = ts[i + 1][1] if i + 1 < n else "", ts[i + 2][1] if i + 2 < n else ""
        if k == "str":
            continue
        if k == "op":
            # ---- 괄호 없이 이은 세모식
            if x in ("(", "[", "{"):
                st.append([[], None])
            elif x in (")", "]", "}"):
                if len(st) > 1:
                    st.pop()
                if x == "}":
                    st[-1][:] = [[], None]
            elif x in (";", ",", "=>"):
                st[-1][:] = [[], None]
            elif x == "?" and not (p1 == "<" and text[at - 1:at] == "<"):     # <?php 의 ? 는 빼고
                short = nx == ":"
                if st[-1][1] is not None and not (st[-1][1] and short):
                    tok(i, "gone", "8.0", "괄호 없이 이은 a ? b : c ? d : e", "PHP 8.0 부터 이 파일 전체가 열리지 않습니다 — 왼쪽부터 묶던 옛 뜻 그대로면 (a ? b : c) ? d : e")
                st[-1][0].append(short)
                st[-1][1] = None
            elif x == ":":
                if st[-1][0]:
                    st[-1][1] = st[-1][0].pop()
                else:
                    st[-1][1] = None
            # ---- $s{0}
            if x == "{" and i and ts[i - 1][2] + len(p1) == at and (ts[i - 1][0] == "w" and (p1.startswith("$") and len(p1) > 1 or i > 1 and ts[i - 2][1] == "->" and p1 not in ("{",)) or p1 == "]"):
                e = _close(ts, i)
                if e > i + 1 and not any(t[1] in (";", "{", "=>", "get", "set") for t in ts[i + 1:e]):
                    put(at, ts[e][2] + 1, "gone", "8.0", "$글{0} 로 글자 꺼내기", "$글{0}", "PHP 8.0 부터 이 파일 전체가 열리지 않습니다 — $글[0] 으로", "[" + text[at + 1:ts[e][2]] + "]")
            elif x == "=" and nx == "&" and n2.lower() == "new":
                tok(i + 1, "gone", "7.0", "=& new", "PHP 7.0 부터 이 파일 전체가 열리지 않습니다 — & 를 지우세요", "\x00")      # \x00 = 지우기
            elif x == "(" and n2 == ")" and ts[i + 1][0] == "w" and nx.lower() in ("real", "unset") and (i == 0 or ts[i - 1][0] == "op" and p1 not in (")", "]") or p1.lower() in ("return", "echo", "print", "and", "or", "case")):
                tok(i + 1, "gone", "8.0", "(%s) 캐스트" % nx.lower(), "PHP 8.0 부터 이 파일 전체가 열리지 않습니다 — %s" % ("(float) 로" if nx.lower() == "real" else "null 을 넣으세요"), "float" if nx.lower() == "real" else "")
            elif x == "[" and n2 == "]" and ts[i + 1][0] == "w" and not nx.startswith(("$", "\\")) and re.search(r"[a-z\x80-￿]", nx) and "\\" not in nx and nx not in consts and nx.lower() not in ("true", "false", "null") and (p1.startswith("$") or p1 in ("]", ")") or i > 1 and ts[i - 2][1] in ("->", "::") and ts[i - 1][0] == "w"):
                tok(i + 1, "gone", "8.0", "따옴표 없는 $a[이름]", "PHP 8.0 부터 이 줄에서 멈춥니다(모르는 상수) — '%s' 로" % nx, "'%s'" % nx)
            continue
        w = x.lower()
        # ---- 변수
        if x.startswith("$"):
            if x in SUPER:
                tok(i, "gone", "5.4", "$HTTP_*_VARS", "PHP 5.4 에서 없어져 늘 빈 값입니다 — %s 로" % SUPER[x], SUPER[x], x)
            elif x == "$HTTP_RAW_POST_DATA":
                tok(i, "gone", "7.0", x, "PHP 7.0 에서 없어졌습니다 — file_get_contents('php://input') 으로")
            elif x == "$php_errormsg":
                tok(i, "gone", "8.0", x, "PHP 8.0 에서 없어졌습니다 — error_get_last()['message'] 로")
            elif x == "$this" and nx == "=" and p1 not in ("->", "::"):
                tok(i, "gone", "7.1", "$this 에 값 넣기", "PHP 7.1 부터 이 파일 전체가 열리지 않습니다")
            continue
        if w in ("break", "continue") and nx.startswith("$"):
            tok(i, "gone", "5.4", "break $변수", "PHP 5.4 부터 이 파일 전체가 열리지 않습니다 — 숫자로 적으세요")
        if w in ("class", "interface", "trait") and p1 not in ("->", "::", "?->") and i + 2 < n and ts[i + 1][0] == "w" and nx.lower() in RESV and n2.lower() in ("{", "extends", "implements"):
            tok(i + 1, "gone", RESV[nx.lower()], "예약된 클래스 이름", "%s 은(는) PHP %s 부터 클래스 이름으로 못 씁니다" % (nx, RESV[nx.lower()]), "", "class " + nx)
        if w == "function" and p1 not in ("->", "::"):
            j = i + 1 + (nx == "&")
            if j + 1 < n and ts[j][0] == "w" and ts[j + 1][1] == "(":
                nm = ts[j][1].lower()
                if nm == "__autoload":
                    tok(j, "gone", "8.0", "__autoload()", "PHP 8.0 부터 이 파일 전체가 열리지 않습니다 — spl_autoload_register() 로")
                elif nm in ("match", "fn") and not (i and p1.lower() in MODS):
                    tok(j, "gone", RESV[nm], "예약된 함수 이름", "%s 은(는) PHP %s 부터 함수 이름으로 못 씁니다" % (nm, RESV[nm]), "", nm + "()")
            j = next((q for q in range(i + 1, min(i + 4, n)) if ts[q][1] == "("), -1)
            if j > 0:
                _params(ts, j, put)
            continue
        if nx != "(" or p1 in NOTCALL or p1 == "&" and i > 1 and ts[i - 2][1].lower() == "function":
            if nx == "(" and p1 in ("->", "::", "?->"):
                _byref(ts, i, put)
            continue
        # ---- 부르는 자리
        name = w.lstrip("\\")
        if name not in KW:
            _byref(ts, i, put)
        if name in ("system", "exec", "shell_exec", "passthru", "popen", "proc_open", "eval", "extract", "unserialize", "move_uploaded_file", "copy", "md5", "sha1"):
            _danger(ts, i, name, put)
        if "\\" in name or mine(name):
            continue
        args, e = None, 0
        pre = next((p for p in PRE if name.startswith(p)), "")
        hint = next((h for p, h in HINT if name.startswith(p)), "")
        if pre or name in GONE:
            ver, g = PRE[pre] if pre else (GONE[name], name + "()" if not name.startswith(("session_", "mysqli_")) else name.split("_")[0] + "_* 옛 함수")
            safe = guard and (name in strs or pre and pre[:-1] in strs) or pre == "mysql_" and both
            if safe:
                tok(i, "env", ver, g + " — 갈래로 나뉜 것", "PHP %s 에서 없어졌지만 이 파일은 새 함수를 쓰는 갈래도 있습니다 — 그 갈래로 도는지 확인하세요" % ver, "", name + "()")
            else:
                tok(i, "gone", ver, g, "%s() 은(는) PHP %s 에서 없어졌습니다%s" % (name, ver, " — " + (TO.get(name) or "") + ("() 로" if name in TO else hint) if name in TO or hint else ""), ("\\" if x[0] == "\\" else "") + TO[name] if name in TO else "", name + "()")
            continue
        mv = next((m for m in MOVED if name.startswith(m)), "")
        if mv:
            tok(i, "env", "8.4", "%s 확장" % MOVED[mv], "PHP 8.4 부터 %s 확장이 PHP 에 안 들어 있습니다 — 서버에 따로(PECL) 깔아야 합니다" % MOVED[mv], "", name + "()")
            continue
        if name in ("mktime", "gmmktime", "parse_str", "mb_parse_str", "assert", "define", "implode", "join", "preg_replace", "get_class", "get_parent_class", "ini_set", "error_reporting"):
            args, e = _args(ts, i + 1)
            if name in ("mktime", "gmmktime") and not args:
                put(at, ts[e][2] + 1, "gone", "8.0", name + "() 빈 인자", name + "()", "PHP 8.0 부터 인자가 하나는 있어야 합니다 — time() 으로", "time()")
            elif name.endswith("parse_str") and len(args) == 1:
                tok(i, "gone", "8.0", name + "() 인자 하나", "PHP 8.0 부터 둘째 인자가 꼭 있어야 합니다 — parse_str($s, $out) 로 받고 $out['이름'] 으로")
            elif name == "assert" and args and ts[args[0][0]][0] == "str":
                tok(i, "gone", "8.0", "assert('글')", "PHP 8.0 부터 글을 코드로 돌리지 않습니다 — 식을 그대로 적으세요")
            elif name == "define" and len(args) > 2 and ts[args[2][0]][1].lower() in ("true", "1"):
                tok(i, "chg", "8.0", "define(…, true)", "PHP 8.0 부터 대소문자를 가립니다 — 다르게 적은 곳은 모르는 상수가 되어 멈춥니다")
            elif name in ("implode", "join") and len(args) == 2 and args[1][1] - args[1][0] == 1 and ts[args[1][0]][0] == "str" and ts[args[0][0]][0] != "str" and not any(t[0] == "str" and t[1] != "" for t in ts[args[0][0]:args[0][1]][:1]):
                a, b = args
                s1 = text[ts[a[0]][2]:ts[a[1] - 1][2] + len(ts[a[1] - 1][1]) + (ts[a[1] - 1][0] == "str")]
                q = ts[b[0]]
                s2 = text[q[2] - 1:q[2] + len(q[1]) + 1]
                if ts[a[0]][1] != "array" or True:
                    put(ts[a[0]][2], q[2] + len(q[1]) + 1, "gone", "8.0", "implode($배열, '글') 순서", name + "()", "PHP 8.0 부터 멈춥니다 — 글이 먼저입니다", "%s, %s" % (s2, s1))
            elif name == "preg_replace" and args:
                for t in ts[args[0][0]:args[0][1]]:
                    m = re.match(r"\s*([^\w\s\\])", t[1]) if t[0] == "str" else None
                    if m:
                        z = {"(": ")", "[": "]", "{": "}", "<": ">"}.get(m.group(1), m.group(1))
                        r = t[1].rfind(z)
                        if r > 0 and re.fullmatch(r"[a-zA-Z]*e[a-zA-Z]*", t[1][r + 1:]):
                            put(t[2] + r + 1, t[2] + len(t[1]), "gone", "7.0", "preg_replace 의 /e", "/e", "PHP 7.0 에서 없어져 아무 일도 안 합니다 — preg_replace_callback() 으로")
                            break
            elif name in ("get_class", "get_parent_class") and not args:
                tok(i, "dep", "8.3", name + "() 빈 인자", "인자 없이 부르기는 없어질 예정입니다 — %s 로" % ("self::class" if name == "get_class" else "parent::class"), "")
            elif name == "ini_set" and args and ts[args[0][0]][0] == "str" and ts[args[0][0]][1].strip().lower() in ("magic_quotes_runtime", "register_globals", "safe_mode", "magic_quotes_gpc", "allow_call_time_pass_reference", "track_errors", "mbstring.internal_encoding", "mbstring.http_output", "mbstring.http_input", "iconv.internal_encoding"):
                o = ts[args[0][0]][1].strip()
                old = o.startswith(("mbstring", "iconv"))
                tok(i, "env", "5.6" if old else "8.0" if o == "track_errors" else "5.4", "없어진 php.ini 설정", "%s 설정은 %s" % (o, "없어질 예정입니다 — default_charset 하나로" if old else "없어졌습니다 — 이 줄은 하는 일이 없습니다"), "", "ini_set('%s')" % o)
    _inputs(text, ts, put)
    return out


def both(text, hi, mine, W, d=None, lo="", poly=()):
    """옛 것(여기) + 8.x(phpver) 를 한 줄로 — [(시작, 끝, 갈래, 버전, 묶음, 이름, 말, 고칠 글)]. d 를 주면 폴더를 알아야 하는 것도. 작업대의 편집기·폴더 검사·보고서·고친 사본이 같이 쓴다(옛 PHP 진단은 12-19 작업대로 합침)."""
    ts = phpsql.php_tokens(text)
    old = scan(text, ts, hi, mine, W.con) + (W.scan(text, ts, d, hi) if d else [])
    seen, at, out = {r[:2] for r in old}, [t[2] for t in ts], []
    new = [(a, b, k, v, r, r, m, f) for a, b, k, v, r, m, f in phpver.scan(text, lo, hi, poly, mine) if (a, b) not in seen or k == "new"]
    for a, b, k, v, g, name, msg, fix in sorted(old + new, key=lambda x: x[:2]):
        if k == "gone" and "열리지" not in msg and guarded(ts, max(0, bisect.bisect_right(at, a) - 1)):
            k, g, fix = "env", g.replace(" — 갈래로 나뉜 것", "") + " — 버전을 갈라 둔 것", ""
            msg = "버전이나 함수가 있는지 살핀 갈래 안입니다 — 새 PHP 에서 그 갈래를 지나가지 않는지만 확인하세요"
        out.append((a, b, k, v, g, name, msg, fix))
    return out


def swap(text, rows):
    """고칠 글을 넣는다 — 겹친 것은 앞의 것만(다음 바퀴에). → (글, 바꾼 수)"""
    hit, end = [], -1
    for r in sorted(rows, key=lambda x: x[:2]):
        if r[7] and r[0] >= end:
            hit.append(r)
            end = r[1]
    for r in reversed(hit):
        text = text[:r[0]] + ("" if r[7] == "\x00" else r[7]) + text[r[1]:]
    return text, len(hit)


def _params(ts, j, put):
    seen, opt = set(), None
    for a, b in _args(ts, j)[0]:
        v = next((q for q in range(a, b) if ts[q][0] == "w" and ts[q][1].startswith("$")), None)
        if v is None:
            return
        x = ts[v][1]
        if x in seen:
            put(ts[v][2], ts[v][2] + len(x), "gone", "7.0", "같은 이름의 인자", "f($a, $a)", "%s 이(가) 두 번 있습니다 — PHP 7.0 부터 이 파일 전체가 열리지 않습니다" % x)
        seen.add(x)
        var = any(t[1] == "." for t in ts[a:v])
        if v + 1 < b and ts[v + 1][1] == "=":
            typed = any(t[0] == "w" and t[1].lower() not in MODS for t in ts[a:v])
            opt = opt or (None if typed and ts[v + 2][1].lower() == "null" else x)
        elif opt and not var:
            put(ts[v][2], ts[v][2] + len(x), "dep", "8.0", "기본값 있는 인자 뒤에 꼭 필요한 인자", "f($a = 1, $b)", "%s 의 기본값은 쓰일 수 없어 경고가 납니다 — 순서를 바꾸거나 기본값을 빼세요" % opt)
            return


def _byref(ts, i, put):
    """foo(&$x) — 부르는 자리의 &."""
    for a, b in _args(ts, i + 1)[0]:
        if ts[a][1] == "&" and a + 1 < b and ts[a + 1][1].startswith("$"):
            put(ts[a][2], ts[a][2] + 1, "gone", "5.4", "부를 때 붙인 &", "foo(&$x)", "PHP 5.4 부터 이 파일 전체가 열리지 않습니다 — & 는 함수를 만드는 쪽에만 적습니다", "\x00")


def _danger(ts, i, name, put):
    args, e = _args(ts, i + 1)
    body = ts[i + 2:e]
    raw = [q for q, t in enumerate(body) if t[1] in INPUT]
    a, b = ts[i][2], ts[i][2] + len(ts[i][1])
    if name in RUN and raw and not any(t[1].lower() in ("escapeshellarg", "escapeshellcmd", "intval") for t in body):
        put(a, b, "sec", "", "명령에 사용자 입력", name + "()", "주소창에 적은 글이 서버 명령이 될 수 있습니다 — escapeshellarg() 로 감싸세요")
    elif name == "eval":
        put(a, b, "sec", "", "eval()", "eval()", "글을 코드로 돌립니다 — 그 글에 밖에서 온 값이 섞이면 서버를 내주는 셈입니다")
    elif name == "extract" and body and body[0][1] in INPUT and len(args) < 2:
        put(a, b, "sec", "", "extract($_입력)", "extract()", "주소창으로 아무 변수나 바꿀 수 있습니다 — 받을 이름만 꺼내세요")
    elif name == "unserialize" and raw:
        put(a, b, "sec", "", "unserialize($_입력)", "unserialize()", "사용자가 보낸 글로 객체를 만듭니다 — json_decode() 로")
    elif name in ("move_uploaded_file", "copy") and len(args) > 1 and any(t[1] == "$_FILES" for t in ts[args[1][0]:args[1][1]]) and any(t[0] == "str" and t[1] == "name" for t in ts[args[1][0]:args[1][1]]):
        put(a, b, "sec", "", "올린 파일 이름 그대로 저장", name + "()", ".php 파일을 올려 그대로 실행할 수 있습니다 — 확장자를 정해 두고 이름을 새로 지으세요")
    elif name in ("md5", "sha1") and len(body) <= 4 and any(re.search(r"pass|pwd|passwd", t[1], re.I) and t[0] in ("w", "str") for t in body):
        put(a, b, "sec", "", "비밀번호를 md5·sha1 로", name + "()", "몇 초면 풀립니다 — password_hash()·password_verify() 로")


def guarded(ts, i):
    """이 자리가 if (버전이나 함수가 있는지) 안인가 — else 쪽도."""
    d, j, seen = 0, i, 0
    while j > 0 and seen < 4000:
        j -= 1
        seen += 1
        k, x = ts[j][0], ts[j][1]
        if k == "op":
            if x in (")", "]"):
                d += 1
            elif x in ("(", "[", "{"):
                if d == 0 and x == "{":
                    q = j - 1
                    if q >= 0 and ts[q][1].lower() == "else":              # 짝 if 의 조건으로
                        e, q = 0, q - 1
                        while q > 0:
                            e += (ts[q][1] == "}") - (ts[q][1] == "{") if ts[q][0] == "op" else 0
                            if e == 0:
                                break
                            q -= 1
                        q -= 1
                    s = q
                    while s > 0 and not (ts[s][0] == "op" and ts[s][1] in (";", "{", "}")):
                        s -= 1
                    ws = [t[1].lower() for t in ts[s:q + 1] if t[0] == "w"]
                    if "function" in ws or "class" in ws:
                        return False
                    if GUARD & set(ws):
                        return True
                d = max(0, d - 1)
        elif k == "w" and x.lower() in GUARD:
            return True
        if k == "op" and (x == ";" and d == 0 or x == "}"):                              # 앞 문장으로 넘어가면 묶음 밖의 if 만 본다
            while j > 0:
                y = ts[j][1] if ts[j][0] == "op" else ""
                d += (y == "}") - (y == "{")
                if d < 0:
                    d, j = 0, j + 1
                    break
                j -= 1
    return False


def _calls(s, q):
    """s[q] 를 감싼 괄호들 — [(앞 이름, 여는 자리)], 안쪽부터."""
    out, d = [], 0
    for j in range(q - 1, -1, -1):
        if s[j][0] != "op":
            continue
        if s[j][1] in (")", "]"):
            d += 1
        elif s[j][1] in ("(", "["):
            if d:
                d -= 1
            elif s[j][1] == "(":
                out.append((s[j - 1][1].lower().lstrip("\\") if j and s[j - 1][0] == "w" else "", j))
    return out


def _inputs(text, ts, put):
    """$_GET 이 거르지 않고 SQL·화면·include 로 가는 자리 — 같은 문장 안에서만 본다(그래서 헛짚지 않지만 다 찾지도 못한다)."""
    a, n = 0, len(ts)
    while a < n:
        b, d = a, 0
        while b < n and not (ts[b][1] in (";", "{", "}") and ts[b][0] == "op" and d <= 0):
            if ts[b][0] == "op":
                d += (ts[b][1] in "([") - (ts[b][1] in ")]")
            b += 1
        s = ts[a:b]
        first = next((t[1].lower() for t in s if t[1] not in ("<", "?", "php", "@")), "")
        if first == "=" and not (s[0][1] == "=" and text[s[0][2] - 2:s[0][2]] == "<?" or s[0][1] == "<"):
            first = ""
        sql = next((q for q, t in enumerate(s) if t[0] == "str" and _sql(t[1])), None)
        for q, t in enumerate(s):
            bare = t[1] in INPUT and (q == 0 or s[q - 1][1] in (".", ",", "echo", "print", "=", ".=", "include", "include_once", "require", "require_once", "?", ":", "(") and not (s[q - 1][1] == "(" and q > 1 and s[q - 2][0] == "w" and s[q - 2][1].lower() not in ("echo", "print", "include", "require", "include_once", "require_once")))
            hole = [(p, w) for p, w in t[3] if IN_RX.search(w)] if t[0] == "str" else []
            if bare and q + 1 < len(s) and s[q + 1][1] == "[" and _close(s, q + 1) + 1 < len(s) and s[_close(s, q + 1) + 1][1] in ("==", "===", "!=", "!==", "?", "=", "&&", "||", "<", ">"):
                bare = False                                               # 견주기·조건은 나가는 값이 아니다
            if bare and q + 1 < len(s) and s[q + 1][1] in CMP:
                bare = False
            if not bare and not hole:
                continue
            ups = _calls(s, q)
            if any(_close(s, j) + 1 < len(s) and s[_close(s, j) + 1][1] in CMP for _n, j in ups):
                continue                                                   # (… ? $_GET[x] : '') === 'a'
            at = (t[2] + hole[0][0], t[2] + hole[0][0] + len(hole[0][1])) if hole else (t[2], t[2] + len(t[1]))
            if sql is not None and q >= sql and (hole or s[q - 1][1] in (".", "(", ":", "?")) and all(n in CLEAR or not n for n, j in ups if j > sql):
                put(at[0], at[1], "sec", "", "SQL 에 사용자 입력 그대로", "SQL", "앞에서 따옴표를 막아 두지 않았으면 주소창으로 DB 를 읽거나 지울 수 있습니다(SQL 주입) — 물음표 자리(prepare)로")
            elif first in ("echo", "print", "=") and all(n in CLEAR or not n for n, _j in ups):
                put(at[0], at[1], "sec", "", "화면에 사용자 입력 그대로", "echo", "남의 브라우저에서 스크립트를 돌릴 수 있습니다(XSS) — htmlspecialchars() 로")
            elif first in ("include", "include_once", "require", "require_once"):
                put(at[0], at[1], "sec", "", "include 에 사용자 입력", first, "주소창으로 서버의 아무 파일이나 열 수 있습니다 — 정해 둔 이름 가운데서만")
        a = b + 1


# ---------------------------------------------------------------- 폴더 전체를 알아야 하는 것
class World:
    """모든 파일의 클래스·함수를 모아 두고 — 부모를 다 알 때만 말한다."""

    def __init__(self):
        self.cls, self.fns, self.con = {}, set(), set()

    def add(self, d, ns=""):
        for c in d["cls"]:
            if c["n"]:
                self.cls.setdefault(c["n"].lower(), []).append(c)
        self.fns |= {f[0].lower() for f in d["fns"]}
        self.con |= d["con"]

    def sig(self):
        """다른 파일의 결과까지 바꾸는 것만 — 이것이 같으면 안 바뀐 파일은 다시 안 봐도 된다."""
        return hash((frozenset(self.fns), frozenset(self.con), frozenset((k, len(v)) + tuple((tuple(c["x"]), tuple(c["i"]), tuple(c["t"]), c["k"], c["dyn"], frozenset(c["p"]), frozenset((n, m[1]) for n, m in c["m"].items())) for c in v) for k, v in self.cls.items())))

    def ups(self, c):
        """위 클래스·트레이트 전부 — 하나라도 모르면 None."""
        out, q, seen = [], [c], set()
        while q:
            x = q.pop()
            for p in x["x"] + x["t"]:
                k = p.rsplit("\\", 1)[-1].lower()
                if k in seen:
                    continue
                seen.add(k)
                v = self.cls.get(k)
                if not v or len(v) > 1:
                    return None
                out.append(v[0])
                q.append(v[0])
        return out

    def scan(self, text, ts, d, hi):
        out, HI = [], num(hi)
        for c in d["cls"]:
            up = self.ups(c)
            if HI >= 800 and c["n"] and c["k"] == "class" and not d["ns"] and c["n"].lower() in c["m"] and "__construct" not in c["m"]:
                m = c["m"][c["n"].lower()]
                out.append((m[2], m[2] + len(m[0]), "gone", "8.0", "클래스 이름과 같은 생성자", "function %s()" % m[0], "PHP 8.0 부터 생성자로 불리지 않아 객체가 준비되지 않은 채 만들어집니다 — __construct 로(parent::%s() 로 부르는 곳도)" % m[0], ""))
            kin = {p.rsplit("\\", 1)[-1].lower() for x in [c] + (up or []) for p in x["x"] + x["i"]}
            for nm, m in c["m"].items():
                q = next((z for z in range(m[4], m[5]) if ts[z][1] == "("), None)
                if q is None:
                    continue
                e = _close(ts, q)
                if HI >= 801 and c["k"] != "interface" and any(nm in BACK.get(p, ()) for p in kin) and ts[e + 1][1] != ":" and "returntypewillchange" not in text[max(0, m[2] - 250):m[2]].lower().rsplit("}", 1)[-1]:
                    out.append((m[2], m[2] + len(m[0]), "dep", "8.1", "돌려주는 타입이 없는 ArrayAccess·Iterator·Countable 메서드", "function %s()" % m[0], "PHP 8.1 부터 경고가 나고 9.0 에서 멈춥니다 — 타입을 적거나 바로 위에 #[\\ReturnTypeWillChange] 를", ""))
                if HI >= 800 and any(nm in PDOS.get(p, ()) for p in kin) and not any(t[1] == "." for t in ts[q:e]):
                    out.append((m[2], m[2] + len(m[0]), "gone", "8.0", "PDO 를 이은 클래스의 메서드 모양", "function %s()" % m[0], "PHP 8.0 부터 이 파일 전체가 열리지 않습니다 — PDO 쪽 인자가 바뀌어 …$args 를 받아야 합니다", ""))
            if HI >= 802 and up is not None and c["k"] == "class" and not c["dyn"] and not any(u["dyn"] for u in up) and not any("__set" in u["m"] for u in [c] + up):
                have, told = set().union(c["p"], *(u["p"] for u in up)), set()
                inner = [(x["a"], x["b"]) for x in d["cls"] if x is not c and c["a"] < x["a"] < c["b"]]
                for i in range(c["a"], c["b"] - 3):
                    if ts[i][1] == "$this" and ts[i + 1][1] == "->" and ts[i + 2][0] == "w" and not ts[i + 2][1].startswith("$") and ts[i + 2][1] not in have | told and ts[i + 3][1] in ("=", ".=", "+=", "[") and not any(a < i < b for a, b in inner):
                        j = i + 3
                        while ts[j][1] == "[" and j < c["b"]:
                            j = _close(ts, j) + 1
                        if ts[j][1] in ("=", ".=", "+=", "??="):
                            t = ts[i + 2]
                            told.add(t[1])
                            out.append((t[2], t[2] + len(t[1]), "dep", "8.2", "적어 두지 않은 속성 만들기", "$this->" + t[1], "%s 에 $%s 선언이 없습니다 — PHP 8.2 부터 경고, 9.0 부터 멈춤. 클래스 위쪽에 적어 두세요" % (c["n"] or "이 클래스", t[1]), ""))
        strs = {t[1].strip("\\").lower() for t in ts if t[0] == "str" and len(t[1]) < 40} if any(f[0].lower() in BORN for f in d["fns"]) else ()
        for name, at, i, _e in d["fns"]:
            k = name.lower()
            if k in BORN and HI >= num(BORN[k]) and not d["ns"] and not guarded(ts, i):
                g = ("PHP 에 새로 생긴 함수와 같은 이름", "%s()" % name)
                out.append((at, at + len(name), "gone", BORN[k], *g, "PHP %s 에 같은 이름이 생겨 이 파일을 여는 순간 멈춥니다 — 이름을 바꾸거나 if (!function_exists(…)) 로 감싸세요" % BORN[k], "")
                           if k not in strs else (at, at + len(name), "env", BORN[k], g[0] + " — 살피고 만드는 것", g[1], "있는지 살핀 흔적이 있습니다 — 새 PHP 에서 이 파일을 열지 않는지만 확인하세요", ""))
        if HI >= 800:
            n = len(ts)
            for i in range(1, n - 1):
                if ts[i][1] != "::" or i + 2 >= n or ts[i + 2][1] != "(" or ts[i + 1][0] != "w" or ts[i - 1][0] != "w":
                    continue
                k = ts[i - 1][1].rsplit("\\", 1)[-1].lower()
                v = self.cls.get(k)
                if k in ("parent", "self", "static") or not v or len(v) > 1:
                    continue
                up = self.ups(v[0])
                own = next((x["m"][ts[i + 1][1].lower()] for x in [v[0]] + (up or []) if ts[i + 1][1].lower() in x["m"]), None)
                if not own or own[1] or v[0]["k"] != "class" or up is None and ts[i + 1][1].lower() not in v[0]["m"]:
                    continue
                me = next((c for c in reversed(d["cls"]) if c["a"] < i < c["b"]), None)
                if me:                                                     # 그 클래스나 아래 클래스 안에서는 부모 부르기로 쓸 수 있다
                    u = self.ups(me)
                    if u is None or me is v[0] or v[0] in u:
                        continue
                t = ts[i + 1]
                out.append((t[2], t[2] + len(t[1]), "gone", "8.0", "static 이 아닌데 :: 로 부름", "%s::%s()" % (ts[i - 1][1], t[1]), "PHP 8.0 부터 이 줄에서 멈춥니다 — 메서드에 static 을 붙이거나 객체를 만들어 부르세요", ""))
        return out
