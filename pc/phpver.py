# -*- coding: utf-8 -*-
"""작업대 — PHP 버전 검사 (12-16). 글로만 읽는다(PHP 를 그 버전으로 깔 필요가 없다).

· new  — composer.json 이 허락하는 가장 낮은 PHP 에는 없는 함수·문법(그 버전 서버에서 멈춘다). polyfill 이 있거나, 이 폴더가 같은 이름을 만들었거나, function_exists 로 살핀 파일은 말하지 않는다.
· gone — 목표 버전에서 없어진 함수.  · dep — 목표 버전에서 없어질 것(deprecated).
목록은 php-src 의 UPGRADING(8.0~8.6)에서. 타입을 알아야 하는 것($db->ping() 같은)은 헛짚을 수 있어 넣지 않았다.
바꿔도 뜻이 같은 것만 fix 를 준다(is_long → is_int · (integer) → (int) · ?T).
옛 PHP(4·5·7)에서 올라올 때 걸리는 것과 보안은 oldphp.py — 편집기와 폴더 검사는 둘을 합친 oldphp.both 를 쓴다(chg 뜻이 바뀜 · env 서버 설정 · sec 보안).
"""
import json
import os
import re
import threading
import time

import ide
import phpsql

TOP = "8.6"
VERS = ("7.4", "8.0", "8.1", "8.2", "8.3", "8.4", "8.5", "8.6")


def _t(s):
    return {n: v for v, ns in (x.split(":") for x in s.split(";") if x.strip()) for n in ns.split() for v in [v.strip()]}


NEW = _t("""8.0: str_contains str_starts_with str_ends_with fdiv get_debug_type get_resource_id preg_last_error_msg;
8.1: array_is_list enum_exists fsync fdatasync sodium_crypto_core_ristretto255_add sodium_crypto_stream_xchacha20 imageavif imagecreatefromavif mysqli_fetch_column;
8.2: ini_parse_quantity curl_upkeep mysqli_execute_query openssl_cipher_key_length memory_reset_peak_usage;
8.3: json_validate mb_str_pad str_increment str_decrement stream_context_set_options posix_sysconf posix_pathconf posix_fpathconf posix_eaccess ldap_connect_wallet;
8.4: array_find array_find_key array_any array_all mb_trim mb_ltrim mb_rtrim mb_ucfirst mb_lcfirst bcfloor bcceil bcround bcdivmod fpow request_parse_body http_get_last_response_headers http_clear_last_response_headers grapheme_str_split opcache_jit_blacklist intltz_get_iana_id sodium_crypto_aead_aegis128l_encrypt sodium_crypto_aead_aegis128l_decrypt sodium_crypto_aead_aegis256_encrypt sodium_crypto_aead_aegis256_decrypt;
8.5: array_first array_last get_error_handler get_exception_handler curl_multi_get_handles curl_share_init_persistent locale_is_right_to_left grapheme_levenshtein;
8.6: clamp stream_last_errors stream_clear_errors stream_socket_get_crypto_status grapheme_strrev gmp_powm_sec gmp_prevprime mysqli_quote_string sodium_bin2ip sodium_ip2bin locale_get_display_keyword locale_get_display_keyword_value""")
GONE = _t("""7.0: mysql_connect mysql_pconnect mysql_query mysql_fetch_array mysql_fetch_assoc mysql_fetch_row mysql_fetch_object mysql_num_rows mysql_real_escape_string mysql_escape_string mysql_select_db mysql_error mysql_errno mysql_insert_id mysql_affected_rows mysql_result mysql_close mysql_free_result mysql_set_charset ereg eregi ereg_replace eregi_replace split spliti sql_regcase set_magic_quotes_runtime call_user_method call_user_method_array;
7.2: mcrypt_encrypt mcrypt_decrypt mcrypt_create_iv mcrypt_get_iv_size mcrypt_module_open mcrypt_generic;
8.0: each create_function money_format get_magic_quotes_gpc get_magic_quotes_runtime restore_include_path convert_cyr_string ezmlm_hash hebrevc fgetss gzgetss is_real ldap_sort ldap_control_paged_result ldap_control_paged_result_response read_exif_data image2wbmp png2wbmp jpeg2wbmp mbereg mbsplit mbregex_encoding""")
# 이름: (버전, 대신 쓸 것, 그대로 바꿔도 되나)
DEP = {
    "utf8_encode": ("8.2", "mb_convert_encoding($s, 'UTF-8', 'ISO-8859-1')", 0), "utf8_decode": ("8.2", "mb_convert_encoding($s, 'ISO-8859-1', 'UTF-8')", 0),
    "strftime": ("8.1", "IntlDateFormatter 나 date()", 0), "gmstrftime": ("8.1", "IntlDateFormatter 나 gmdate()", 0), "strptime": ("8.1", "date_parse_from_format()", 0),
    "date_sunrise": ("8.1", "date_sun_info()", 0), "date_sunset": ("8.1", "date_sun_info()", 0), "odbc_result_all": ("8.1", "", 0),
    "mhash": ("8.1", "hash()", 0), "mhash_count": ("8.1", "hash_algos()", 0), "mhash_get_block_size": ("8.1", "hash()", 0), "mhash_get_hash_name": ("8.1", "hash_algos()", 0), "mhash_keygen_s2k": ("8.1", "hash_pbkdf2()", 0),
    "lcg_value": ("8.4", "\\Random\\Randomizer::getFloat()", 0), "mysqli_ping": ("8.4", "", 0), "mysqli_kill": ("8.4", "SQL 의 KILL", 0), "mysqli_refresh": ("8.4", "SQL 의 FLUSH", 0), "xml_set_object": ("8.4", "xml_set_*_handler 에 [$obj, 'method']", 0),
    "curl_close": ("8.5", "지워도 됩니다(8.0 부터 하는 일이 없음)", 0), "curl_share_close": ("8.5", "지워도 됩니다(8.0 부터 하는 일이 없음)", 0), "imagedestroy": ("8.5", "지워도 됩니다(8.0 부터 하는 일이 없음)", 0), "finfo_close": ("8.5", "지워도 됩니다(8.1 부터 하는 일이 없음)", 0),
    "xml_parser_free": ("8.5", "지워도 됩니다(8.0 부터 하는 일이 없음)", 0), "mysqli_execute": ("8.5", "mysqli_stmt_execute", 1), "socket_set_timeout": ("8.5", "stream_set_timeout", 1), "ldap_connect_wallet": ("8.5", "", 0),
    "is_double": ("8.6", "is_float", 1), "is_integer": ("8.6", "is_int", 1), "is_long": ("8.6", "is_int", 1), "doubleval": ("8.6", "floatval", 1),
    "spl_object_hash": ("8.6", "spl_object_id()(글이 아니라 수를 돌려줌)", 0), "spl_classes": ("8.6", "ReflectionExtension::getClassNames()", 0), "metaphone": ("8.6", "", 0), "strcoll": ("8.6", "Collator::compare()", 0),
    "mysqli_get_charset": ("8.6", "mysqli_character_set_name()", 0), "mysqli_stmt_init": ("8.6", "mysqli_prepare()", 0),
}
for _n in "mb_ereg mb_eregi mb_ereg_replace mb_eregi_replace mb_ereg_replace_callback mb_ereg_match mb_split mb_regex_encoding mb_regex_set_options mb_ereg_search mb_ereg_search_pos mb_ereg_search_regs mb_ereg_search_init mb_ereg_search_getregs mb_ereg_search_getpos mb_ereg_search_setpos".split():
    DEP[_n] = ("8.6", "preg_* 에 u 를 붙여", 0)
CONST = {"FILTER_SANITIZE_STRING": ("8.1", "htmlspecialchars()"), "FILTER_SANITIZE_STRIPPED": ("8.1", "htmlspecialchars()"), "E_STRICT": ("8.4", "지워도 됩니다"), "DATE_RFC7231": ("8.5", "'D, d M Y H:i:s \\\\G\\\\M\\\\T'"),
         "SORT_LOCALE_STRING": ("8.6", "Collator::sort()"), "SUNFUNCS_RET_TIMESTAMP": ("8.4", ""), "SUNFUNCS_RET_STRING": ("8.4", ""), "SUNFUNCS_RET_DOUBLE": ("8.4", ""), "CURLOPT_BINARYTRANSFER": ("8.4", "지워도 됩니다")}
# 인자 수: 이름 → (버전, 조건, 말)
ARGS = {"fputcsv": ("8.4", lambda n, k: n < 5 and "escape" not in k, "$escape 를 적지 않으면 기본값이 바뀔 예정입니다 — escape: '\\\\' 나 escape: '' 를 적으세요"),
        "fgetcsv": ("8.4", lambda n, k: n < 5 and "escape" not in k, "$escape 를 적지 않으면 기본값이 바뀔 예정입니다 — escape: '\\\\' 나 escape: '' 를 적으세요"),
        "str_getcsv": ("8.4", lambda n, k: n < 4 and "escape" not in k, "$escape 를 적지 않으면 기본값이 바뀔 예정입니다 — escape: '\\\\' 나 escape: '' 를 적으세요"),
        "stream_context_set_option": ("8.4", lambda n, k: n == 2, "인자 둘로 부르지 말고 stream_context_set_options() 를 쓰세요(8.3 부터)"),
        "session_set_save_handler": ("8.4", lambda n, k: n > 2, "콜백을 늘어놓지 말고 SessionHandlerInterface 객체를 넘기세요"),
        "define": ("8.6", lambda n, k: n > 2, "셋째 인자를 빼세요(8.0 부터 하는 일이 없음)")}
CASTS = {"boolean": "bool", "integer": "int", "double": "float", "binary": "string"}
NOTCALL = {"->", "?->", "::", "function", "new", "fn", "const", "class"}
SCALAR = {"mixed", "null"}
MODS = {"public", "protected", "private", "readonly", "final", "static", "var", "abstract"}


def num(v):
    a = (str(v).split(".") + ["0"])[:2]
    return int(a[0]) * 100 + int(re.sub(r"\D.*", "", a[1]) or 0)


def low_of(con):
    """composer 의 버전 조건 → 허락하는 가장 낮은 PHP 「8.1」, 모르면 ''."""
    out = []
    for part in re.split(r"\|\|?", str(con or "")):
        ms = re.findall(r"(>=|>|\^|~|=|<=|<|!=)?\s*v?(\d+)(?:\.(\d+|\*))?", re.sub(r"\.\d+(?:\.\d+)+", lambda m: "." + m.group(0).split(".")[1], part.split(" - ")[0]))
        lo = [(int(a) * 100 + int(b if b and b != "*" else 0)) for op, a, b in ms if op not in ("<", "<=", "!=")]
        if not lo:
            return ""
        out.append(max(lo))
    return "%d.%d" % divmod(min(out), 100) if out else ""


def project(root):
    """→ {min, con, poly: [polyfill 로 메운 버전]}"""
    try:
        with open(os.path.join(root, "composer.json"), encoding="utf-8-sig") as f:
            c = json.load(f)
        req = c.get("require") or {}
        con = str(req.get("php") or "")
        alls = list(req) + list(c.get("require-dev") or {})
    except (OSError, ValueError, AttributeError, TypeError):
        con, alls = "", []
    v = os.path.join(root, "vendor", "symfony")
    try:
        alls += ["symfony/" + d for d in os.listdir(v)]
    except OSError:
        pass
    poly = {"%s.%s" % m.groups() for a in alls for m in [re.fullmatch(r"symfony/polyfill-php(\d)(\d)", str(a))] if m}
    if "symfony/polyfill-mbstring" in alls:
        poly.add("mb")
    return {"min": low_of(con), "con": con, "poly": poly}


def _close(ts, i):
    d = 0
    for j in range(i, len(ts)):
        if ts[j][0] == "op":
            d += (ts[j][1] in "([{") - (ts[j][1] in ")]}")
            if d == 0:
                return j
    return len(ts) - 1


def _args(ts, i):
    """여는 괄호 자리 → (인자들의 [시작, 끝) , 닫는 자리)."""
    e, out, d, a = _close(ts, i), [], 0, i + 1
    for j in range(i + 1, e):
        if ts[j][0] == "op":
            if ts[j][1] in ("(", "[", "{"):
                d += 1
            elif ts[j][1] in (")", "]", "}"):
                d -= 1
            elif ts[j][1] == "," and d == 0:
                out.append((a, j))
                a = j + 1
    if a < e:
        out.append((a, e))
    return out, e


def scan(text, lo, hi, poly=(), mine=lambda n: False):
    """→ [(시작, 끝, 갈래, 버전, 규칙, 말, 고칠 글)] — 자리는 파이썬 글자 자리."""
    ts, out, ticks = phpsql.php_tokens(text), [], []
    while len(ticks) < 200:                                               # 백틱 안은 셸 글 — 빈 글자로 바꾸고 다시 나눈다
        at = next((t[2] for t in ts if t[1] == "`" and t[0] == "op"), -1)
        e = text.find("`", at + 1) if at >= 0 else -1
        if e < 0:
            break
        ticks.append(at)
        text = text[:at] + "'" + re.sub(r"[^\n]", " ", text[at + 1:e]) + "'" + text[e + 1:]
        ts = phpsql.php_tokens(text)
    L, HI = num(lo) if lo else 0, num(hi or TOP)
    n = len(ts)
    strs = {t[1].lstrip("\\").lower() for t in ts if t[0] == "str" and len(t[1]) < 80}
    guard = {t[1].lower() for t in ts if t[0] == "w"} & {"function_exists", "method_exists", "php_version_id", "php_version", "version_compare"}
    made = any(t[1] == "$http_response_header" and i + 1 < n and ts[i + 1][1] == "=" for i, t in enumerate(ts))
    has_enum = any(t[0] == "w" and t[1].lower() == "enum" for t in ts)

    def put(a, b, kind, ver, rule, msg, fix=""):
        if kind == "new" and (not L or L >= num(ver)) or kind != "new" and HI < num(ver):
            return
        out.append((a, b, kind, ver, rule, msg, fix))

    def syn(i, j, ver, name):
        put(ts[i][2], ts[j][2] + len(ts[j][1]), "new", ver, "문법 — " + name, "%s 은(는) PHP %s 부터입니다 — composer.json 은 %s 도 허락합니다" % (name, ver, lo))
    for at in ticks:
        put(at, at + 1, "dep", "8.5", "백틱 명령", "백틱으로 명령 돌리기는 없어질 예정입니다 — shell_exec() 로")
    for i in range(n):
        k, x, at, _h = ts[i]
        p1 = ts[i - 1][1] if i else ""
        nx = ts[i + 1][1] if i + 1 < n else ""
        n2 = ts[i + 2][1] if i + 2 < n else ""
        if k == "str":
            if text[at - 1:at] == '"':
                for p, w in _h:
                    if w.startswith("${"):
                        m = re.fullmatch(r"\$\{(\w+)\}", w)
                        put(at + p, at + p + len(w), "dep", "8.2", '"${이름}"', '"${이름}" 끼우기는 없어질 예정입니다 — {$이름} 으로', "{$%s}" % m.group(1) if m else "")
            continue
        if k == "op":
            if x == "|" and nx == ">" and ts[i + 1][2] == at + 1:
                syn(i, i + 1, "8.5", "파이프 |>")
            elif x == "?->":
                syn(i, i, "8.0", "?->")
            elif x == "(" and n2 == ")" and ts[i + 1][0] == "w":
                c = nx.lower()
                if c in CASTS and (i == 0 or ts[i - 1][0] == "op" and p1 not in (")", "]") or p1.lower() in ("return", "echo", "print", "case", "and", "or", "xor", "yield", "throw", "clone", "else")):
                    put(ts[i + 1][2], ts[i + 1][2] + len(nx), "dep", "8.5", "(%s) 캐스트" % c, "(%s) 은(는) 없어질 예정입니다 — (%s) 로" % (c, CASTS[c]), CASTS[c])
                elif c == "void" and p1 in (";", "{", "}", "", "php"):
                    syn(i, i + 2, "8.5", "(void)")
            elif x == "(" and i and ts[i - 1][0] == "w" and nx == "." and text.startswith("...)", ts[i + 1][2]):
                syn(i, i + 4 if i + 4 < n else n - 1, "8.1", "foo(...)")
            elif x == "?" and p1 in ("(", ",") and nx in (",", ")"):
                a = next((j for j in range(i - 1, -1, -1) if ts[j][1] == "(" and _close(ts, j) > i), -1)
                if a > 0 and (ts[a - 1][0] == "w" or ts[a - 1][1] == ")"):
                    syn(i, i, "8.6", "일부만 채운 부름 foo(?, 1)")
            continue
        w = x.lower()
        if x.startswith("$"):
            if x == "$http_response_header" and not made:
                put(at, at + len(x), "dep", "8.5", "$http_response_header", "$http_response_header 는 없어질 예정입니다 — http_get_last_response_headers() 로(8.4 부터)")
            elif nx == "{" and i > 1:                                      # public string $x { get => … }
                j = i - 1
                while j > 0 and (ts[j][0] == "w" and not ts[j][1].startswith("$") and ts[j][1].lower() not in MODS or ts[j][1] in ("?", "|", "&")):
                    j -= 1
                if ts[j][0] == "w" and ts[j][1].lower() in MODS and n2.lower() in ("get", "set", "&", "final", "#"):
                    syn(i, i + 1, "8.4", "속성 훅 { get; set; }")
            continue
        call = nx == "(" and p1 not in NOTCALL and not (p1 == "&" and i > 1 and ts[i - 2][1] == "function")
        name = w.lstrip("\\")
        if call and "\\" not in name:
            if not mine(name):
                args = None
                if name in NEW and not (NEW[name] in poly or name.startswith("mb_") and "mb" in poly) and not (guard and (name in strs or guard & {"php_version_id", "version_compare"})):
                    put(at, at + len(x), "new", NEW[name], x.lstrip("\\") + "()", "%s() 은(는) PHP %s 부터입니다 — composer.json 은 %s 도 허락합니다" % (name, NEW[name], lo))
                if name in GONE and not (guard and name in strs):
                    put(at, at + len(x), "gone", GONE[name], name + "()", "%s() 은(는) PHP %s 에서 없어졌습니다" % (name, GONE[name]))
                if name in DEP:
                    v, to, same = DEP[name]
                    put(at, at + len(x), "dep", v, name + "()", "%s() 은(는) PHP %s 에서 없어질 것으로 정해졌습니다%s" % (name, v, " — " + to + ("()" if same else "") if to else ""), ("\\" if x[0] == "\\" else "") + to if same else "")
                if name in ARGS:
                    args = args or _args(ts, i + 1)[0]
                    v, bad, msg = ARGS[name]
                    ks = {ts[a][1] for a, b in args if b - a > 1 and ts[a + 1][1] == ":"}
                    if args and not any(text.startswith("...", ts[a][2]) for a, _b in args) and bad(len(args), ks):
                        put(at, at + len(x), "dep", v, name + "() 인자", msg)
                if name in ("trigger_error", "user_error"):
                    args = args or _args(ts, i + 1)[0]
                    if len(args) > 1 and [t[1].lstrip("\\") for t in ts[args[1][0]:args[1][1]]] == ["E_USER_ERROR"]:
                        t = ts[args[1][0]]
                        put(t[2], t[2] + len(t[1]), "dep", "8.4", "trigger_error(…, E_USER_ERROR)", "E_USER_ERROR 로 멈추기는 없어질 예정입니다 — 예외를 던지거나 exit()")
        elif w == "setaccessible" and p1 == "->" and nx == "(":
            put(at, at + len(x), "dep", "8.5", "->setAccessible()", "setAccessible() 은 8.1 부터 하는 일이 없습니다 — 지워도 됩니다")
        elif name.upper() in CONST and name.upper() == x.lstrip("\\") and p1 not in NOTCALL and nx not in ("(", "::", "="):
            v, to = CONST[x.lstrip("\\")]
            put(at, at + len(x), "dep", v, x, "%s 은(는) 없어질 예정입니다%s" % (x, " — " + to if to else ""))
        elif p1 == "::" and i > 1 and ts[i - 2][1].lower() in ("pdo", "\\pdo"):
            m = re.match(r"(MYSQL|PGSQL|SQLITE|ODBC|FB|DBLIB)_(\w+)$", x)
            if m:
                c = {"MYSQL": "Mysql", "PGSQL": "Pgsql", "SQLITE": "Sqlite", "ODBC": "Odbc", "FB": "Firebird", "DBLIB": "Dblib"}[m.group(1)]
                put(ts[i - 2][2], at + len(x), "dep", "8.5", "PDO::%s_…" % m.group(1), "PDO::%s 는 없어질 예정입니다 — \\Pdo\\%s::%s 로(8.4 부터)" % (x, c, m.group(2)), "\\Pdo\\%s::%s" % (c, m.group(2)) if L >= 804 else "")
        # ---- 문법
        if w == "match" and nx == "(" and p1 not in NOTCALL and not mine("match"):
            e = _close(ts, i + 1)
            if e + 1 < n and ts[e + 1][1] == "{":
                syn(i, i, "8.0", "match")
        elif w == "enum" and i + 1 < n and ts[i + 1][0] == "w" and n2 in ("{", ":", "implements") and p1 in (";", "{", "}", "]", "", "php"):
            syn(i, i, "8.1", "enum")
        elif w == "readonly" and p1 not in NOTCALL and nx != "(":
            cl = next((ts[j][1].lower() for j in range(i + 1, min(i + 4, n)) if ts[j][1].lower() not in ("final", "abstract", "readonly")), "")
            if cl == "class":
                syn(i, i, "8.2", "readonly class")
            else:
                syn(i, i, "8.1", "readonly 속성")
        elif w in ("private", "protected", "public") and nx == "(" and n2.lower() == "set" and i + 3 < n and ts[i + 3][1] == ")":
            syn(i, i + 3, "8.4", w + "(set)")
        elif w == "const" and p1 != "use" and i + 3 < n and ts[i + 1][0] == "w" and ts[i + 2][0] == "w" and ts[i + 3][1] == "=":
            syn(i + 1, i + 1, "8.3", "타입 적은 상수")
        elif w == "new" and nx and i + 3 < n and ts[i + 1][0] == "w" and n2 == "(" and p1 != "(":
            e = _close(ts, i + 2)
            if e + 1 < n and ts[e + 1][1] in ("->", "::", "?->"):
                syn(i, i + 1, "8.4", "new X()->…")
        elif w == "case" and not has_enum and p1 in (";", "{", "}", ":"):
            d, j = 0, i + 1
            while j < n:
                if ts[j][0] == "op":
                    d += (ts[j][1] in "([{") - (ts[j][1] in ")]}")
                    if d <= 0 and ts[j][1] in (";", ":", "{", "}"):
                        break
                j += 1
            if j < n and ts[j][1] == ";":
                put(ts[j][2], ts[j][2] + 1, "dep", "8.5", "case …;", "case 끝의 ; 는 없어질 예정입니다 — : 로", ":")
        elif w == "finally" and nx == "{":
            e, j = _close(ts, i + 1), i + 2
            while j < e:
                if ts[j][1].lower() in ("function", "class", "fn"):
                    b = next((q for q in range(j, e) if ts[q][1] in ("{", "=>")), e)
                    j = _close(ts, b) + 1 if b < e and ts[b][1] == "{" else b + 1
                    continue
                if ts[j][0] == "w" and ts[j][1].lower() == "return":
                    put(ts[j][2], ts[j][2] + 6, "dep", "8.6", "finally 안 return", "finally 안의 return 은 예외를 삼킵니다 — 없어질 예정입니다")
                j += 1
        if w in ("function", "fn"):
            j = next((q for q in range(i + 1, min(i + 4, n)) if ts[q][1] == "("), -1)
            if j > 0:
                _params(ts, j, put, text)
    return sorted(set(out))


def _params(ts, j, put, text):
    """function f(Foo $x = null) — ? 없이 null 을 받는 인자."""
    for a, b in _args(ts, j)[0]:
        v = next((q for q in range(a, b) if ts[q][0] == "w" and ts[q][1].startswith("$")), None)
        if v is None or v + 2 >= b + 1 or v + 1 >= b or ts[v + 1][1] != "=" or [t[1].lower().lstrip("\\") for t in ts[v + 2:b]] != ["null"]:
            continue
        s = a
        while s < v:
            if ts[s][1] == "#":                                            # #[속성]
                s = _close(ts, s + 1) + 1
            elif ts[s][1].lower() in MODS:
                s += 1
            else:
                break
        e = v
        if e > s and ts[e - 1][1] == "&":                                  # 참조 &$x
            e -= 1
        ty = ts[s:e]
        if not ty or ty[0][1] == "?" or any(t[1].lower().lstrip("\\") in SCALAR for t in ty) or any(t[1].startswith(".") for t in ty):
            continue
        p, q = ty[0][2], ty[-1][2] + len(ty[-1][1])
        raw = text[p:q]
        fix = "?" + raw if len(ty) == 1 else raw + "|null" if "&" not in raw else "(" + raw + ")|null" if "|" not in raw else ""
        put(p, q, "dep", "8.4", "? 없는 = null 인자", "%s %s = null 은 없어질 예정입니다 — %s 로" % (raw, ts[v][1], fix or "null 을 타입에"), fix)


def one(text, pj, hi, mine=lambda n: False, con=()):
    """편집기용 — 자리는 UTF-16. [[시작, 끝, 말, 고칠 글(\\x00 = 지우기), 갈래]]. con 은 폴더의 상수 이름들."""
    import oldphp                                                          # oldphp 가 이 파일을 쓰므로 여기서
    if "<?" not in text or len(text) > 3_000_000:
        return []
    u, W, out, tag = phpsql._U16(text), oldphp.World(), [], 0
    d = oldphp.decl(phpsql.php_tokens(text))
    W.add(d)
    W.con |= set(con)
    for a, b, k, _v, _g, name, m, f in oldphp.both(text, hi, lambda n: n in W.fns or mine(n), W, d, pj["min"], pj["poly"]):
        tag += name == "<?"
        if name != "<?" or tag == 1:                                       # 짧은 여는 표시는 파일마다 수십 개 — 편집기에는 첫 것만
            out.append([u.out(a), u.out(b), m, f, k])
    return out[:500]


SKIP = {"vendor", "node_modules", ".git", "storage", "var", "cache"}
EXT = (".php", ".inc", ".phtml")
MAXF, MAXR = 30000, 400


def _rel(p, root):
    return os.path.relpath(p, root).replace("\\", "/")


def _why(e):
    if isinstance(e, PermissionError):
        return "백신이 막았거나 읽을 권한이 없음"
    if isinstance(e, OSError):
        return e.strerror or "읽지 못함"
    return "읽다가 멈춤(%s)" % type(e).__name__


class Check:
    """폴더 전체 검사 하나 — 뒤에서 돌고 화면이 진행을 물어본다. 파일마다 결과를 기억해 다시 볼 땐 바뀐 것만."""

    def __init__(self, mine=lambda root: (lambda n: False)):
        self.mine, self.memo, self.run, self.con = mine, {}, {}, {}

    def start(self, root, hi):
        hi = hi if hi in VERS else TOP
        r = self.run.get(root)
        if r and r["state"] == "running":
            return
        r = self.run[root] = {"state": "running", "n": 0, "all": 0, "hi": hi, "t": time.time(), "rows": {}, "err": "", "bad": 0, "skip": [], "byfile": {}}
        threading.Thread(target=self._go, args=(root, hi, r), daemon=True, name="phpver").start()

    def _go(self, root, hi, r):
        import oldphp
        try:
            pj, made, fs = project(root), self.mine(root), []
            for d, ds, ns in os.walk(root):
                ds[:] = [x for x in ds if x not in SKIP]
                fs += [os.path.join(d, f) for f in ns if f.lower().endswith(EXT)]
                if len(fs) > MAXF:
                    break
            r["all"] = len(fs)
            memo = self.memo.get(root)
            key = (hi, json.dumps(pj, default=sorted))
            if not memo or memo[0] != key:
                memo = self.memo[root] = (key, {}, {})
            W, decls = oldphp.World(), {}
            for i, p in enumerate(fs):                                     # 1바퀴 — 폴더의 클래스·함수·상수 모으기
                r["n"] = i // 2
                try:
                    st = os.stat(p)
                    sig = (st.st_mtime_ns, st.st_size)
                    if st.st_size > ide.READ_MAX:
                        r["skip"].append((_rel(p, root), "너무 큼(%dMB 넘음)" % (ide.READ_MAX // 1048576)))
                        continue
                    old = memo[2].get(p)
                    if not old or old[0] != sig:
                        text = self._text(p)
                        old = memo[2][p] = (sig, oldphp.decl(phpsql.php_tokens(text)) if "<?" in text else None)
                except (OSError, IndexError, RecursionError) as e:
                    r["bad"] += 1
                    r["skip"].append((_rel(p, root), _why(e)))
                    continue
                if old[1]:
                    decls[p] = old
                    W.add(old[1])
            self.con[root], ws = W.con, W.sig()
            mine = lambda n: n in W.fns or made(n)  # noqa: E731
            for i, (p, (sig, d)) in enumerate(decls.items()):
                r["n"] = len(fs) // 2 + i // 2
                old = memo[1].get(p)
                if not old or old[0] != (sig, ws):
                    try:
                        text = self._text(p)
                        old = memo[1][p] = ((sig, ws), [(k, v, u, m, bool(fx), text.count("\n", 0, a) + 1, text[text.rfind("\n", 0, a) + 1:].split("\n", 1)[0].strip()[:200]) for a, _b, k, v, u, _n, m, fx in oldphp.both(text, hi, mine, W, d, pj["min"], pj["poly"])])
                    except (OSError, IndexError, RecursionError) as e:         # 읽는 사이에 바뀌거나 백신이 막은 파일
                        r["bad"] += 1
                        r["skip"].append((_rel(p, root), _why(e)))
                        continue
                rel = _rel(p, root)
                for k, v, u, m, fx, ln, src in old[1]:
                    c = r["byfile"].setdefault(rel, {})
                    c[k] = c.get(k, 0) + 1
                    g = r["rows"].setdefault((k, v, u), {"kind": k, "ver": v, "rule": u, "msg": m, "n": 0, "fix": 0, "list": [], "files": set()})
                    g["n"] += 1
                    g["fix"] += fx
                    if fx:
                        g["files"].add(rel)
                    if len(g["list"]) < MAXR:
                        g["list"].append([rel, ln, src])
            r["W"], r["n"], r["php"] = W, len(fs), len(decls)
            r["state"] = "done"
        except Exception as e:  # noqa: BLE001
            r.update(state="error", err=str(e)[:300])
        r["sec"] = round(time.time() - r["t"], 1)

    @staticmethod
    def _text(p):
        with open(p, "rb") as f:
            return ide.decode(f.read()).get("text") or ""

    def view(self, root):
        r, o = self.run.get(root), {"gone": 0, "new": 1, "chg": 2, "sec": 3, "env": 4, "dep": 5}
        base = {"project": dict(project(root), poly=sorted(project(root)["poly"])), "vers": list(VERS)}
        if not r:
            return dict(base, state="")
        return dict(base, state=r["state"], n=r["n"], all=r["all"], hi=r["hi"], err=r["err"], sec=r.get("sec"), bad=r["bad"],
                    list=sorted([{k: x for k, x in g.items() if k != "files"} for g in list(r["rows"].values())], key=lambda g: (o[g["kind"]], num(g["ver"] or 0), -g["n"])) if r["state"] == "done" else [])

    def fix(self, root, rule, backup=""):
        """뜻이 같은 것만 모두 바꾼다 — 인코딩·줄바꿈은 그대로. → {files, n}"""
        import oldphp
        r = self.run.get(root)
        if not r or r["state"] != "done":
            raise ValueError("먼저 검사하세요")
        pj, made, files, n, W = project(root), self.mine(root), 0, 0, r["W"]
        for rel in sorted(set().union(*(g["files"] for g in r["rows"].values() if g["rule"] == rule))):
            v = ide.read_file(root, rel)
            s, got = v.get("text") or "", 0
            for _ in range(6):                                             # 겹친 것(implode 안의 implode)은 다음 바퀴에
                s, k = oldphp.swap(s, [x for x in oldphp.both(s, r["hi"], lambda q: q in W.fns or made(q), W, None, pj["min"], pj["poly"]) if x[4] == rule])
                got += k
                if not k:
                    break
            if got:
                ide.write_file(root, rel, s, v["mtime_ns"], v.get("encoding") or "utf-8", bool(v.get("bom")), v.get("eol") or "lf", backup)
                files, n = files + 1, n + got
        return {"files": files, "n": n}

    def copy_fixed(self, root, dest, tick=None):
        """뜻이 같은 것을 모두 고친 **사본**을 dest 에 — 바뀐 파일만. 원본 폴더는 건드리지 않는다(옛 「옛 PHP 진단」의 고친 사본). → {files, n, left, dest}
        dest 는 원본 밖의 빈(또는 없는) 폴더. 글자 방식을 그대로 되돌릴 수 없는 파일(UTF-8·CP949 가 섞인 것)은 손대지 않고 left 에."""
        import oldphp
        r = self.run.get(root)
        if not r or r["state"] != "done":
            raise ValueError("먼저 검사하세요")
        root, dest = os.path.abspath(root), os.path.abspath(str(dest or "").strip().strip('"'))
        if not dest or dest == os.path.abspath(os.sep) or len(dest) < 4:
            raise ValueError("사본을 담을 폴더를 고르세요")
        try:
            inside = os.path.commonpath([os.path.normcase(root), os.path.normcase(dest)]) == os.path.normcase(root)
        except ValueError:                                                 # 드라이브가 다르다
            inside = False
        if inside:
            raise ValueError("사본은 원본 폴더 밖에 만드세요")
        if os.path.isdir(dest) and os.listdir(dest):
            raise ValueError("빈 폴더를 고르세요: " + dest)
        if os.path.exists(dest) and not os.path.isdir(dest):
            raise ValueError("폴더가 아닙니다: " + dest)
        pj, made, W, hi = project(root), self.mine(root), r["W"], r["hi"]
        fs = []
        for d, ds, ns in os.walk(root):
            ds[:] = [x for x in ds if x not in SKIP]
            fs += [os.path.join(d, f) for f in ns if f.lower().endswith(EXT)]
        nf, n, left = 0, 0, []
        for i, p in enumerate(sorted(fs)):
            if tick and i % 50 == 0:
                tick(i, len(fs))
            try:
                if os.path.getsize(p) > ide.READ_MAX:
                    continue
                with open(p, "rb") as f:
                    raw = f.read()
            except OSError:
                left.append(_rel(p, root))
                continue
            v = ide.decode(raw)
            s0 = s = v.get("text") or ""
            if "<?" not in s:
                continue
            got = 0
            try:
                for _ in range(6):                                         # 겹친 것은 다음 바퀴에
                    s, k = oldphp.swap(s, oldphp.both(s, hi, lambda q: q in W.fns or made(q), W, None, pj["min"], pj["poly"]))
                    got += k
                    if not k:
                        break
            except (IndexError, RecursionError):
                left.append(_rel(p, root))
                continue
            if s == s0:
                continue
            enc, bom = v.get("encoding"), b"\xef\xbb\xbf" if v.get("bom") else b""
            try:
                same = enc in ("utf-8", "cp949") and bom + s0.encode(enc) == raw
                out = bom + s.encode(enc) if same else b""
            except UnicodeError:
                same = False
            if not same:
                left.append(_rel(p, root))
                continue
            q = os.path.join(dest, os.path.relpath(p, root))
            os.makedirs(os.path.dirname(q), exist_ok=True)
            with open(q, "wb") as f:
                f.write(out)
            nf, n = nf + 1, n + got
        return {"files": nf, "n": n, "left": left, "dest": dest}

    def report(self, root, dead=None):
        """검사 결과를 HTML 한 장으로(옛 「옛 PHP 진단」 보고서) — 인쇄·메일로 건네기용. dead 는 phpdead.find 결과(없으면 그 절을 뺀다)."""
        r = self.run.get(root)
        if not r or r["state"] != "done":
            raise ValueError("먼저 검사하세요")
        return report_html(root, r, dead)


# ---------------------------------------------------------------- 보고서 (옛 php-check 에서 옮김, 12-19)
KIND = {"gone": ("없어짐", "고치지 않으면 멈추거나 아예 안 불립니다"), "new": ("아직 없음", "composer.json 이 허락하는 낮은 버전에서 멈춥니다"),
        "chg": ("뜻이 바뀜", "멈추지 않고 결과가 달라져 더 찾기 어렵습니다"), "sec": ("보안", "버전과 상관없이 지금 위험한 곳입니다"),
        "env": ("서버 설정", "서버 설정이나 확장에 따라 달라집니다"), "dep": ("없어질 것", "지금은 돌지만 다음 버전에서 없어집니다")}
ORDER = ("gone", "new", "chg", "sec", "env", "dep")
CSS = """*{box-sizing:border-box}body{margin:0;background:#f4f5f2;color:#1d2421;font:15px/1.65 "Malgun Gothic","Apple SD Gothic Neo",sans-serif}
main{max-width:960px;margin:0 auto;padding:40px 24px 80px;background:#fff;min-height:100vh}h1{font-size:26px;line-height:1.35;margin:0 0 6px;word-break:keep-all}h2{font-size:18px;margin:40px 0 10px;padding-top:18px;border-top:2px solid #1d2421}
p{margin:6px 0;word-break:keep-all}.k{color:#5d6863;font-size:13.5px}table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:8px 10px;border-bottom:1px solid #dfe3df;vertical-align:top}th{font-size:13px;color:#5d6863;font-weight:600}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}.t{display:inline-block;min-width:64px;font-size:13px;font-weight:700;white-space:nowrap}.gone,.new{color:#b3261e}.chg{color:#9a4b00}.sec{color:#7a2a86}.env{color:#215d8f}.dep{color:#5d6863}
details{border-bottom:1px solid #dfe3df}summary{cursor:pointer;padding:10px 4px;display:flex;gap:12px;align-items:baseline}summary:hover{background:#f4f5f2}summary b{flex:1;overflow-wrap:anywhere}summary .n{white-space:nowrap;font-variant-numeric:tabular-nums}
.l{padding:2px 4px 14px 80px}.l div{font-size:13px;margin:3px 0;overflow-wrap:anywhere}code{font:12.5px/1.5 Consolas,monospace;background:#f4f5f2;padding:1px 4px}.l .m{font-size:14px;margin-bottom:8px}
@media print{main{padding:0}body{background:#fff}details{break-inside:avoid}}@media(max-width:600px){.l{padding-left:4px}main{padding:24px 14px}}"""
JOSA = re.compile(r"(?<=[A-Za-z0-9)>&*}\]'?]) (은\(는\)|이\(가\)|을\(를\)|으로|에서|부터|까지|에만|로|은|는|을|를|의|이|가|와|과|도|나|에|만)(?=[\s,.…—)(]|$)")


def tidy(s):
    """사람이 읽는 글 — 「PHP 8.0 부터」 를 「PHP 8.0부터」 로. 코드에는 쓰지 않는다."""
    return JOSA.sub(r"\1", s)


def report_html(root, r, dead=None):
    import html
    e = html.escape
    rows = sorted(r["rows"].values(), key=lambda g: (ORDER.index(g["kind"]), num(g["ver"] or 0), -g["n"]))
    sums = {k: sum(g["n"] for g in rows if g["kind"] == k) for k in ORDER}
    fs = lambda k: sum(1 for c in r["byfile"].values() if c.get(k))  # noqa: E731
    auto = sum(g["fix"] for g in rows)
    name, hi, stop = os.path.basename(os.path.normpath(root)) or root, r["hi"], sums["gone"] + sums["new"]
    if stop:
        head = "PHP %s로 올리면 %s곳에서 멈춥니다" % (hi, format(stop, ","))
    elif sums["chg"] or sums["env"] or sums["sec"]:
        head = "PHP %s에서 멈추는 곳은 없지만 확인할 곳이 있습니다" % hi
    else:
        head = "PHP %s로 올려도 멈추는 곳을 찾지 못했습니다" % hi
    o = ["<!doctype html><html lang='ko'><meta charset='utf-8'><meta name='viewport' content='width=device-width'><title>%s — PHP %s 검사</title><style>%s</style><main>" % (e(name), e(hi), CSS)]
    o.append("<h1>%s</h1><p class='k'>%s · PHP 파일 %s개 · %s</p>" % (e(head), e(root), format(r.get("php", r["all"]), ","), time.strftime("%Y-%m-%d %H:%M")))
    o.append("<table><tr><th>갈래</th><th>뜻</th><th class='n'>곳</th><th class='n'>파일</th></tr>")
    o += ["<tr><td><span class='t %s'>%s</span></td><td>%s</td><td class='n'>%s</td><td class='n'>%s</td></tr>" % (k, KIND[k][0], KIND[k][1], format(sums[k], ","), format(fs(k), ",")) for k in ORDER if sums[k] or k != "new"]
    o.append("</table>")
    skip = r.get("skip") or []
    if skip:
        o.append("<h2><span class='sec'>못 읽은 파일 %s개</span></h2><p>아래 파일은 이 보고서에 들어 있지 않습니다. 백신이 막은 파일이라면 누가 몰래 올린 해킹 파일(웹셸)일 수 있으니 먼저 확인하세요.</p><div class='l' style='padding-left:4px'>" % format(len(skip), ","))
        o += ["<div>%s — %s</div>" % (e(a), e(b)) for a, b in skip[:50]]
        o.append("</div>")
    if rows:
        o.append("<h2>자동으로 고칠 곳과 사람이 볼 곳</h2><p>모두 %s곳 가운데 <b>%s곳은 자동</b>으로 바꿀 수 있고(뜻이 그대로인 것만), <b>%s곳은 사람이</b> 보고 고쳐야 합니다.</p>" % (format(sum(sums.values()), ","), format(auto, ","), format(sum(sums.values()) - auto, ",")))
    for k in ORDER:
        rs = [g for g in rows if g["kind"] == k]
        if not rs:
            continue
        o.append("<h2><span class='%s'>%s</span> — %s</h2>" % (k, KIND[k][0], KIND[k][1]))
        for g in rs:
            o.append("<details><summary><span class='t %s'>%s</span><b>%s</b><span class='n'>%s곳%s</span></summary><div class='l'><div class='m'>%s</div>" % (k, "PHP " + g["ver"] if g["ver"] else "지금", e(tidy(g["rule"])), format(g["n"], ","), " · 자동 %s" % format(g["fix"], ",") if g["fix"] else "", e(tidy(g["msg"]))))
            o += ["<div>%s:%d <code>%s</code></div>" % (e(x[0]), x[1], e(x[2])) for x in g["list"]]
            if g["n"] > len(g["list"]):
                o.append("<div class='k'>… %s곳 더</div>" % format(g["n"] - len(g["list"]), ","))
            o.append("</div></details>")
    worst = sorted(r["byfile"].items(), key=lambda x: (-x[1].get("gone", 0) - x[1].get("new", 0), -sum(x[1].values()), x[0]))[:15]
    if worst:
        ks = [k for k in ORDER if sums[k]]
        o.append("<h2>먼저 볼 파일</h2><table><tr><th>파일</th>%s</tr>" % "".join("<th class='n'>%s</th>" % KIND[k][0] for k in ks))
        o += ["<tr><td style='overflow-wrap:anywhere'>%s</td>%s</tr>" % (e(p), "".join("<td class='n'>%s</td>" % (c.get(k) or "") for k in ks)) for p, c in worst]
        o.append("</table>")
    items = [x for x in (dead or {}).get("items") or [] if x.get("g") != "look"]
    if items:
        o.append("<h2>안 쓰는 것 같은 코드</h2><p>이름이 만든 자리 말고는 어떤 파일에도 안 나오는 함수·클래스·메서드 %s개입니다. 지우면 고칠 것도 줄어듭니다.</p><p class='k'>이름을 이어 붙여 부르거나 이 폴더 밖에서 부르면 여기 잘못 올 수 있습니다 — 지우기 전에 확인하세요.</p><details><summary><b>목록 보기</b><span class='n'>%s개</span></summary><div class='l'>" % (format(len(items), ","), format(len(items), ",")))
        o += ["<div>%s:%d <code>%s</code> %s</div>" % (e(x["path"]), x["line"], e(x["name"]), e(x["kind"])) for x in items[:300]]
        o.append("</div></details>")
    o.append("<h2>이 보고서가 못 보는 것</h2><p>코드를 돌리지 않고 글로만 읽었습니다. 변수의 타입을 알아야 하는 것(글과 숫자 견주기, count()에 배열이 아닌 값, null을 넘기는 자리)과 서버 설정, DB 버전은 시험 서버에서 돌려 봐야 합니다. 보안은 한 문장 안에서 바로 보이는 것만 찾으니, 여기 없다고 안전한 것은 아닙니다.</p>")
    o.append("<p class='k'>%s초 걸림 · 코드는 이 PC 밖으로 나가지 않았습니다 · D&amp;C 작업대 PHP 버전 검사</p>" % r.get("sec", ""))
    o.append("<script>addEventListener('beforeprint',()=>document.querySelectorAll('details').forEach(d=>d.open=true))</script>")                # 인쇄할 땐 다 펼쳐서
    return "".join(o) + "</main></html>"
