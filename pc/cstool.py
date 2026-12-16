"""작업대 C# 도구 (12-17) — 이 PC 의 dotnet 과 프로젝트가 쓰는 것만 쓴다(스스로 받지 않음).

  정리·밑줄  여기서 안 한다 — 언어 서버가 .editorconfig 대로 한다
  시험     dotnet test → 나무. 결과는 TRX(시험 프로젝트마다 하나) — 이번에 돌린 것만 담을 임시 폴더로 받는다
  실행     Main 이나 최상위 문이 있는 파일 → 그 프로젝트를 dotnet run
  시험 ↔ 소스  이름(Calc ↔ CalcTests)과 ProjectReference 로 · 새 시험 틀(xUnit·NUnit·MSTest)
"""
import glob
import os
import re
import shutil
import tempfile
import xml.etree.ElementTree as ET

import lsp

SKIP = {"node_modules", ".git", "bin", "obj", "dist", "packages", ".vs", ".idea", ".svn", ".cache", "TestResults", "artifacts"}
ANN = {"Fact", "Theory", "Test", "TestCase", "TestCaseSource", "TestMethod", "DataTestMethod", "SkippableFact", "SkippableTheory", "Property"}
TESTPKG = re.compile(r"Microsoft\.NET\.Test\.Sdk|\bxunit\b|\bNUnit\b|MSTest|<IsTestProject>\s*true", re.I)
QUIET = {"DOTNET_CLI_TELEMETRY_OPTOUT": "1", "DOTNET_NOLOGO": "1", "DOTNET_CLI_UI_LANGUAGE": "en"}      # 오류 글을 늘 같은 말로 받아야 읽는다


def _read(p, cap=2000000):
    try:
        with open(p, encoding="utf-8-sig", errors="replace") as f:
            return f.read(cap)
    except OSError:
        return ""


def _full(root, rel):
    return os.path.join(root, *[p for p in rel.split("/") if p not in ("", ".")])


def _rel(root, full):
    try:
        r = os.path.relpath(full, root).replace("\\", "/")
    except ValueError:
        return None
    return None if r.startswith("../") or r == ".." else "" if r == "." else r


def exe():
    p = shutil.which("dotnet", path=lsp._search_path())
    if not p:
        raise ValueError(".NET SDK 가 없습니다 — dotnet.microsoft.com 에서 받으세요(무료)")
    return p


def env():
    return dict(QUIET, PATH=lsp._search_path())


# ---------------------------------------------------------------- 글 읽기
def _blank(s):
    """주석·글자열을 같은 길이의 빈칸으로(줄바꿈은 그대로). C# 은 글자열이 여러 가지다 — \"\"\"…\"\"\" · @"…" · $"…{값}…" · "…" """
    rx = re.compile(r"//[^\n]*|/\*.*?(?:\*/|\Z)|^[ \t]*#[^\n]*|\$*(\"{3,})|(?:\$@|@\$|@)\"(?:\"\"|[^\"])*(?:\"|\Z)|\$?\"(?:\\.|[^\"\\\n])*\"?|'(?:\\.[^'\n]*|[^'\\\n])'", re.S | re.M)
    out, i = [], 0
    while True:
        m = rx.search(s, i)
        if not m:
            return "".join(out) + s[i:]
        e = m.end()
        if m.group(1):                                         # 따옴표 셋 이상 — 같은 개수로 닫힌다
            k = s.find(m.group(1), e)
            e = len(s) if k < 0 else k + len(m.group(1))
        out += [s[i:m.start()], re.sub(r"[^\n]", " ", s[m.start():e])]
        i = e


_TOK = re.compile(r"\bnamespace\s+([\w.]+)\s*([;{])|\b(class|struct|interface|enum|record(?:\s+(?:class|struct))?)\s+(\w+)|\[|([\w]+)\s*(?:<[^<>(){};]*>)?\s*\(|[{};]|=>")
_NOT = {"if", "for", "foreach", "while", "switch", "using", "lock", "catch", "fixed", "return", "new", "nameof", "typeof", "base", "this", "when", "await", "throw", "sizeof", "default", "checked", "unchecked", "where"}


def _pair(b, i, a="(", z=")"):
    """여는 괄호 바로 뒤 → 짝이 닫힌 바로 뒤."""
    n = 1
    while n and i < len(b):
        n += (b[i] == a) - (b[i] == z)
        i += 1
    return i


def parse(s):
    """→ {classes: [{name(네임스페이스까지, 안쪽은 A+B), kind, line}], methods: [{cls, name, line, ann, pub, static}], top: 최상위 문이 시작하는 줄 | 0}"""
    b = _blank(s)
    out = {"classes": [], "methods": [], "top": 0}
    i, st, ns, ann, cut, want = 0, [], "", [], 0, None          # st: ("ns"|"c"|"", 이름)
    ln = lambda p: s.count("\n", 0, p) + 1  # noqa: E731
    while True:
        m = _TOK.search(b, i)
        if not m:
            break
        t, i = m.group(0), m.end()
        own = st[-1] if st else ("ns", ns)                     # 지금 들어 있는 것
        if m.group(1):
            nm = (own[1] + "." if st and own[1] else "") + m.group(1)
            if m.group(2) == "{":
                st.append(("ns", nm))
            else:
                ns = nm
            ann, cut = [], i
        elif m.group(3):
            head = b[cut:m.start()]
            if own[0] and want is None and "(" not in head and not re.search(r"\bwhere\b|[:,]\s*$", head):
                nm = own[1] + ("+" if own[0] == "c" else "." if own[1] else "") + m.group(4)
                out["classes"].append({"name": nm, "kind": m.group(3).split()[0], "line": ln(m.start())})
                want = ("c", nm)
                k = re.compile(r"\s*(?:<[^<>{};]*>)?\s*\(").match(b, i)                                    # 기본 생성자 · record 의 값들
                i = _pair(b, k.end()) if k else i
        elif t == "[":
            e = _pair(b, i, "[", "]")
            if own[0] and want is None and not b[cut:m.start()].strip():                                # 앞에 아무것도 없으면 특성(배열·색인이 아니라)
                body = re.sub(r"\([^()]*(?:\([^()]*\)[^()]*)*\)", "", b[i:e - 1])
                ann += [re.sub(r"Attribute$", "", x.split(":")[-1].strip().split(".")[-1]) for x in body.split(",")]
                cut = e
            i = e
        elif m.group(5):
            nm, head = m.group(5), b[cut:m.start()]
            e = _pair(b, i)
            if own[0] == "c" and want is None and nm not in _NOT and "=" not in head:
                w = head.split()
                if w and w[-1] not in _NOT and not head.rstrip().endswith(".") and nm != re.split(r"[.+]", own[1])[-1]:   # 생성자는 빼고
                    out["methods"].append({"cls": own[1], "name": nm, "line": ln(m.start()), "ann": ann, "pub": "public" in w or any(c["name"] == own[1] and c["kind"] == "interface" for c in out["classes"]), "static": "static" in w})
                want = ("", "")
            elif own[0] == "ns" and not st and want is None and not out["top"] and nm not in ("assembly", "module"):
                out["top"] = ln(cut + len(b[cut:m.start()]) - len(b[cut:m.start()].lstrip()))
            i = e
        elif t == "{":
            st.append(want or ("", ""))
            want, ann, cut = None, [], i
        elif t == "}":
            if st:
                st.pop()
            want, ann, cut = None, [], i
        elif t == ";":
            want, ann, cut = None, [], i
    return out


def _tests(v):
    return [m for m in v["methods"] if ANN & set(m["ann"])]


def tests(text):
    """편집기의 글 → 「▶」 를 달 자리."""
    v = parse(text)
    ms = _tests(v)
    top = {m["cls"] for m in ms}
    main = next((m["line"] for m in v["methods"] if m["name"] == "Main" and m["static"]), 0) or v["top"]
    return {"tests": [[m["line"], m["cls"] + "#" + m["name"]] for m in ms], "main": main,
            "classes": [[c["line"], c["name"]] for c in v["classes"] if any(x == c["name"] or x.startswith(c["name"] + "+") for x in top)]}


# ---------------------------------------------------------------- 프로젝트
def _scan(root, depth=4):
    """→ (솔루션들, 프로젝트들) — 작업 폴더에서 본 길. 얕은 것부터."""
    sl, pr, st = [], [], [("", 0)]
    while st and len(pr) < 400:
        d, n = st.pop(0)
        try:
            es = sorted(os.scandir(_full(root, d)), key=lambda e: e.name.lower())
        except OSError:
            continue
        for e in es:
            p = d + "/" + e.name if d else e.name
            x = os.path.splitext(e.name)[1].lower()
            if x in (".sln", ".slnx"):
                sl.append(p)
            elif x == ".csproj":
                pr.append(p)
            elif n < depth and e.name not in SKIP and e.name[0] != "." and e.is_dir(follow_symlinks=False):
                st.append((p, n + 1))
    return sl, pr


def has(root):
    return bool(_scan(root)[1])


def _near(root, path):
    """그 파일(폴더) 위의 가장 가까운 .csproj · 없으면 ""."""
    d = path.replace("\\", "/").strip("/")
    if d.lower().endswith(".cs"):
        d = d.rpartition("/")[0]
    while True:
        g = sorted(glob.glob(os.path.join(glob.escape(_full(root, d)), "*.csproj")))
        if g:
            return _rel(root, g[0]) or ""
        if not d:
            return ""
        d = d.rpartition("/")[0]


def _props(root, proj):
    """그 프로젝트의 글 + 위 폴더들의 Directory.Build.props·Directory.Packages.props — 무엇을 쓰는지는 낱말로 본다."""
    out, d = [_read(_full(root, proj), 500000)], proj.rpartition("/")[0]
    while True:
        out += [_read(os.path.join(_full(root, d), n), 300000) for n in ("Directory.Build.props", "Directory.Build.targets")]
        if not d:
            return "\n".join(out)
        d = d.rpartition("/")[0]


def is_test(root, proj):
    return bool(TESTPKG.search(_props(root, proj)))


def _refs(root, proj):
    """그 프로젝트가 가리키는 프로젝트들(작업 폴더에서 본 길)."""
    base = os.path.dirname(_full(root, proj))
    return [x for x in (_rel(root, os.path.normpath(os.path.join(base, r.replace("\\", os.sep)))) for r in re.findall(r"<ProjectReference\s[^>]*Include=\"([^\"]+)\"", _read(_full(root, proj)))) if x]


def info(root):
    """언어 서버를 켤 때 — 열 솔루션(맨 위 것이 하나면 그것)이나 프로젝트들."""
    sl, pr = _scan(root)
    top = [s for s in sl if s.count("/") == min(x.count("/") for x in sl)] if sl else []
    return {"solutions": [_full(root, s) for s in sl[:50]], "open": _full(root, top[0]) if len(top) == 1 else "", "projects": [_full(root, p) for p in pr[:200]]}


def hints(root):
    """실행 구성 추천."""
    sl, pr = _scan(root)
    if not pr:
        return []
    ex = [p for p in pr if not is_test(root, p) and re.search(r"<OutputType>\s*(Win)?Exe|Sdk=\"Microsoft\.NET\.Sdk\.(Web|Worker|BlazorWebAssembly)\"", _read(_full(root, p)), re.I)]
    out = ["dotnet run --project " + _q(p) for p in ex[:8]] + ["dotnet watch --project " + _q(p) for p in ex[:2] if "Sdk.Web" in _read(_full(root, p))]
    at = [x for x in sl + pr if "/" not in x]
    return out + (["dotnet build", "dotnet format --verify-no-changes"] if len(at) == 1 else ["dotnet build " + _q(x) for x in (sl[:3] or pr[:3])])


def _q(p):
    return '"%s"' % p if re.search(r"[^\w./\\-]", p) else p


def run_cmd(root, path):
    """Main 이 든 파일 → 칠 명령."""
    p = _near(root, path)
    if p:
        return {"cmd": "dotnet run --project " + _q(p)}
    return {"cmd": "dotnet run " + _q(path)}                   # 프로젝트 없는 파일 하나 — .NET 10 부터 된다


# ---------------------------------------------------------------- 시험
def test_argv(root, targets, out):
    """→ (명령, cwd). 대상은 폴더 · 파일 · 「파일::네임스페이스.클래스#메서드」 · 비우면 모두."""
    sl, pr = _scan(root)
    if not pr:
        raise ValueError("이 폴더에 .csproj 가 없습니다")
    ps, fs, nu, whole = {}, [], [], False
    for t in targets:
        p, _, n = t.replace("\\", "/").partition("::")
        p = re.sub(r"^\./", "", p).strip("/")
        if not p.lower().endswith(".cs"):                      # 폴더 — 그 아래 솔루션·시험 프로젝트들, 없으면 그 폴더가 든 프로젝트
            whole = True
            under = [x for x in pr if not p or x == p or x.startswith(p + "/")]
            for x in [x for x in under if is_test(root, x)] or under or [_near(root, p)]:
                ps[x] = 1
            continue
        x = _near(root, p)
        if not x:
            raise ValueError("이 파일 위에 .csproj 가 없습니다 — " + p)
        ps[x] = 1
        if n:
            c, _, me = n.partition("#")
            if not re.match(r"^[\w.+]+$", c) or me and not re.match(r"^\w+$", me):
                raise ValueError("시험 이름이 이상합니다 — " + n)
            fs += ["FullyQualifiedName=" + c + "." + me, "FullyQualifiedName~" + c + "." + me + "\\("] if me else ["FullyQualifiedName~" + c + ".", "FullyQualifiedName~" + c + "+"]
            nu.append("(class == '%s' and method == '%s')" % (c, me) if me else "class =~ '^%s($|\\+)'" % c.replace(".", "\\.").replace("+", "\\+"))
        else:
            cs = list(dict.fromkeys(m["cls"] for m in _tests(parse(_read(_full(root, p))))))
            if not cs:
                raise ValueError("이 파일에는 시험이 없습니다 — " + p)
            fs += ["FullyQualifiedName~" + c + "." for c in cs]
            nu += ["class == '%s'" % c for c in cs]
    if "" in ps:
        raise ValueError("이 폴더 위에 .csproj 가 없습니다")
    if not targets:
        top = [s for s in sl if "/" not in s]
        tp = [p for p in pr if is_test(root, p)]
        one = top if len(top) == 1 else sl if len(sl) == 1 else tp if len(tp) == 1 else []
        if not one:
            raise ValueError("솔루션이 여러 개입니다 — 대상 칸에 폴더를 적어 주세요: " + ", ".join(sorted({s.rpartition("/")[0] or "." for s in sl})[:8]) if sl else
                             "시험 프로젝트가 없습니다" if not tp else "시험 프로젝트가 여러 개입니다 — 대상 칸에 폴더를 적어 주세요: " + ", ".join(p.rpartition("/")[0] for p in tp[:8]))
        what = one[0]
    elif len(ps) == 1:
        what = next(iter(ps))
    else:                                                      # 여러 프로젝트 — 모두 담은 솔루션 하나로
        names = [p.rpartition("/")[2].lower() for p in ps]
        what = next((s for s in sorted(sl, key=lambda s: -s.count("/")) if all(n in _read(_full(root, s)).lower() for n in names)), "")
        if not what:
            raise ValueError("시험 프로젝트가 여러 개입니다 — 한 번에 하나씩 돌려 주세요: " + ", ".join(list(ps)[:8]))
        if whole:                                              # 폴더까지 섞였으면 그 안의 것을 다
            fs = []
    f = _full(root, what)
    av = [exe(), "test", f, "--logger", "trx", "--results-directory", out]
    if fs and not whole:
        if all(re.search(r"\bNUnit\b", _props(root, x)) for x in ps):                                     # NUnit 의 어댑터는 거르기 글의 \\( 를 못 읽는다 → NUnit 의 말로(12-17 실측)
            av += ["--", "NUnit.Where=" + " or ".join(dict.fromkeys(nu))]
        else:
            av += ["--filter", "|".join(dict.fromkeys(fs))]
    return av, os.path.dirname(f)


class _Files:
    """시험 프로젝트의 .cs 를 모두 읽어 이름 → 자리."""
    def __init__(self, root):
        self.root, self.memo = root, {}

    def at(self, dll, cls, name):
        """→ (파일, 줄)"""
        d = os.path.dirname(dll)
        while d and not glob.glob(os.path.join(glob.escape(d), "*.csproj")):
            up = os.path.dirname(d)
            if up == d or _rel(self.root, up) is None:
                return "", 0
            d = up
        if d not in self.memo:
            m = {}
            for p, ds, fs in os.walk(d):
                ds[:] = [x for x in ds if x not in SKIP]
                for f in fs:
                    if f.lower().endswith(".cs") and len(m) < 100000:
                        rel = _rel(self.root, os.path.join(p, f))
                        v = parse(_read(os.path.join(p, f)))
                        for c in v["classes"]:
                            m.setdefault(c["name"], (rel, c["line"]))
                        for x in v["methods"]:
                            if (x["cls"], x["name"]) not in m or ANN & set(x["ann"]):
                                m[(x["cls"], x["name"])] = (rel, x["line"])
            self.memo[d] = m
        m = self.memo[d]
        hit = m.get((cls, name))
        return hit or (m[cls][0], 0) if hit or cls in m else ("", 0)


ST = {"Passed": "pass", "Failed": "fail", "NotExecuted": "skip", "Inconclusive": "skip", "Timeout": "fail", "Aborted": "error", "Error": "error"}


def _sec(s):
    m = re.match(r"(?:(\d+)\.)?(\d+):(\d+):([\d.]+)$", s or "")
    return int(m.group(1) or 0) * 86400 + int(m.group(2)) * 3600 + int(m.group(3)) * 60 + float(m.group(4)) if m else 0.0


def result(root, cwd, out_dir, log):
    """끝난 뒤 → {cases} 나무."""
    fs, cases = _Files(root), []
    for p in sorted(glob.glob(os.path.join(glob.escape(out_dir), "**", "*.trx"), recursive=True)):
        try:
            tree = ET.parse(p).getroot()
        except (OSError, ET.ParseError):
            continue
        for e in tree.iter():                                  # 이름공간을 떼고 본다
            e.tag = e.tag.rpartition("}")[2]
        defs = {}
        for u in tree.iter("UnitTest"):
            t = u.find("TestMethod")
            if t is not None:
                defs[u.get("id")] = ((t.get("className") or "").split(",")[0].strip(), t.get("name") or "", t.get("codeBase") or u.get("storage") or "")
        rs = [r for r in tree.iter("UnitTestResult") if r.find("InnerResults") is None]                  # MSTest 의 값 묶음은 안쪽 것만
        for r in rs:
            cls, me, dll = defs.get(r.get("testId"), ("", "", ""))
            full = r.get("testName") or me
            base = re.split(r"\W", me[len(cls) + 1:] if cls and me.startswith(cls + ".") else me)[0]
            show = full[len(cls) + 1:] if cls and full.startswith(cls + ".") else full.replace(cls.replace("+", ".") + ".", "", 1) if cls else full
            if base and not show.startswith(base):             # DisplayName 을 따로 단 시험
                show = base + " · " + show
            st = ST.get(r.get("outcome") or "", "error")
            g = lambda q: (r.findtext("Output/" + q) or "").strip("\r\n")  # noqa: E731,B023
            msg = "\n".join(x for x in (g("ErrorInfo/Message"), g("ErrorInfo/StackTrace"), g("StdOut")) if x)[:20000]
            f, ln = fs.at(dll, cls, base)
            node = f + "::" + cls + ("#" + base if ln else "") if f else ""
            if st in ("fail", "error"):
                for m in re.finditer(r" in ([^\n]+?\.cs):line (\d+)", g("ErrorInfo/StackTrace")):
                    q = _rel(root, m.group(1))
                    if q:
                        f, ln = q, int(m.group(2))
                        break
            cases.append({"suite": cls or os.path.basename(dll), "name": show, "file": f, "line": ln, "status": st, "time": _sec(r.get("duration")), "msg": msg, "node": node})
    seen = set()
    for m in re.finditer(r"^\s*(\S[^\n(]*?)\((\d+),\d+\): error (\w+): ([^\n]+?)(?: \[([^\]\n]+)\])?\r?$", log, re.M):
        k = m.group(1, 2, 3)
        if k in seen or len(seen) >= 50:
            continue
        seen.add(k)
        cases.append({"suite": "빌드", "name": m.group(3) + " " + m.group(4)[:150], "file": _rel(root, os.path.join(cwd, m.group(1))) or "", "line": int(m.group(2)), "status": "error", "time": 0, "msg": m.group(0).strip(), "node": ""})
    if not cases:
        m = re.search(r"^[^\n]*\berror (?:MSB|NU|NETSDK|CS)\d+: [^\n]+", log, re.M)
        if m:
            cases.append({"suite": "빌드", "name": "(빌드하지 못함)", "file": "", "line": 0, "status": "error", "time": 0, "msg": log[m.start():m.start() + 6000], "node": ""})
    if cases:
        return {"cases": cases[:5000]}
    return {"cases": [], "note": "거르기에 맞는 시험이 없습니다" if "No test matches" in log else "결과가 없습니다 — 오른쪽 출력을 보세요"}


# ---------------------------------------------------------------- 원본
def src(full):
    """언어 서버가 라이브러리를 되돌려 적어 둔 .cs 만 읽는다(임시 폴더의 MetadataAsSource)."""
    q, b = os.path.realpath(full), os.path.realpath(os.path.join(tempfile.gettempdir(), "MetadataAsSource"))
    if not os.path.normcase(q).startswith(os.path.normcase(b) + os.sep) or not q.lower().endswith(".cs") or not os.path.isfile(q) or os.path.getsize(q) > 8000000:
        raise ValueError("라이브러리의 코드가 아니라 열지 않습니다")
    return {"text": _read(q, 8000000).replace("\r\n", "\n"), "name": os.path.basename(q)}


# ---------------------------------------------------------------- 시험 ↔ 소스
_SUF = re.compile(r"[._]?(Tests?|Specs?|Should|Facts)$")


def _css(d):
    """그 폴더 아래 .cs — 2만 개까지."""
    n = 0
    for p, ds, fs in os.walk(d):
        ds[:] = [x for x in ds if x not in SKIP]
        for f in fs:
            if f.lower().endswith(".cs"):
                n += 1
                if n > 20000:
                    return
                yield os.path.join(p, f)


def _ns(root, proj, d):
    """그 프로젝트의 그 폴더에 새 파일을 만들 때의 네임스페이스."""
    m = re.search(r"<RootNamespace>\s*([\w.]+)\s*<", _props(root, proj))
    sub = d[len(proj.rpartition("/")[0]):].strip("/")
    return ".".join([m.group(1) if m else re.sub(r"[^\w.]", "_", os.path.splitext(proj.rpartition("/")[2])[0])] + [re.sub(r"\W", "_", x) for x in sub.split("/") if x])


def test_of(root, path):
    """→ {me, test, list, use, make} — jstool.test_of 와 같은 모양."""
    n, proj = path.rsplit("/", 1)[-1], _near(root, path)
    me = n.split(".")[0] if not _SUF.search(n[:-3]) else n[:-3]
    v = parse(_read(_full(root, path)))
    pr = _scan(root)[1]
    it = bool(_tests(v)) or bool(proj and is_test(root, proj) and _SUF.search(me))
    out = {"me": n, "test": it, "list": [], "use": [], "make": ""}
    if not proj:
        return out
    if it:
        want = _SUF.sub("", me).lower()
        for p in [x for x in _refs(root, proj)] + [x for x in pr if not is_test(root, x)]:
            hit = [_rel(root, f) for f in _css(os.path.dirname(_full(root, p))) if os.path.basename(f)[:-3].lower() == want]
            out["list"] += [h for h in hit if h and h not in out["list"] and h != path]
        return out
    ts = [x for x in pr if is_test(root, x)]
    near = [x for x in ts if proj in _refs(root, x)] or [x for x in ts if x == proj]
    ok = {(me + x).lower() for x in ("Test", "Tests", "Spec", "Specs", "Should", "Facts", ".Tests", "_Tests", "_Test")}
    names = [c["name"].split(".")[-1].split("+")[-1] for c in v["classes"]] or [me]
    rx = re.compile(r"\b(?:%s)\b" % "|".join(map(re.escape, names)))
    for x in near or ts:
        for f in _css(os.path.dirname(_full(root, x))):
            r = _rel(root, f)
            if not r or r == path:
                continue
            if os.path.basename(f)[:-3].lower() in ok:
                out["list"].append(r)
            elif len(out["use"]) < 50 and rx.search(_read(f)):
                out["use"].append(r)
    if not out["list"] and near and any(c["kind"] != "interface" and c["kind"] != "enum" for c in v["classes"]):
        sub = path.rpartition("/")[0][len(proj.rpartition("/")[0]):].strip("/")
        out["make"] = "/".join(x for x in (near[0].rpartition("/")[0], sub, me + "Tests.cs") if x)
    return out


def test_new(root, path):
    """→ {path, text} — public 메서드마다 빈 시험 하나."""
    to = test_of(root, path)["make"]
    if not to:
        raise ValueError("여기에는 시험을 만들 수 없습니다 — 이 프로젝트를 가리키는 시험 프로젝트가 있어야 합니다")
    if os.path.exists(_full(root, to)):
        raise ValueError("이미 있는 파일입니다 — " + to)
    v, tp = parse(_read(_full(root, path))), _near(root, to)
    c = next(c for c in v["classes"] if c["kind"] not in ("interface", "enum"))["name"]
    s, name = _props(root, tp), to.rpartition("/")[2][:-3]
    ms = list(dict.fromkeys(m["name"] for m in v["methods"] if m["cls"] == c and m["pub"]))[:60] or ["Works"]
    k = "nunit" if re.search(r"\bNUnit\b", s) else "mstest" if re.search(r"MSTest", s) else "xunit"
    use, head, ann = {"xunit": ("Xunit", "", '[Fact(Skip = "TODO")]'), "nunit": ("NUnit.Framework", "", '[Test, Ignore("TODO")]'),
                      "mstest": ("Microsoft.VisualStudio.TestTools.UnitTesting", "[TestClass]\n", '[TestMethod, Ignore("TODO")]')}[k]
    src, ns = c.rpartition(".")[0], _ns(root, tp, to.rpartition("/")[0])
    us = [u for u in (src if src and not (ns + ".").startswith(src + ".") else "", use if not re.search(r"<Using\s+Include=\"%s\"" % re.escape(use), s) else "") if u]
    return {"path": to, "text": "".join("using %s;\n" % u for u in us) + ("\n" if us else "") + "namespace " + ns + ";\n\n" + head + "public class " + name + "\n{\n"
            + "\n".join("    %s\n    public void %s()\n    {\n    }\n" % (ann, m) for m in ms) + "}\n"}
