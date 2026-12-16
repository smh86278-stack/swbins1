"""작업대 Java 도구 (12-16) — 이 PC 의 JDK 와 프로젝트의 Gradle·Maven 만 쓴다(스스로 받지 않음).

  정리·밑줄  여기서 안 한다 — 언어 서버(jdtls)가 한다. 프로젝트에 Eclipse 정리 규칙(xml)이 있으면 어디 있는지만 알려 준다
  시험     gradlew test · mvnw test → 나무. 결과는 빌드 도구가 남기는 JUnit XML 가운데 이번에 새로 쓰인 것만 읽는다
  실행     main — 언어 서버가 알려 준 클래스패스를 인자 파일로 적어 java 로(길어도 명령 줄 한도에 안 걸린다)
  시험 ↔ 소스  src/main ↔ src/test 의 같은 패키지 · 새 시험 틀(JUnit 5·4·TestNG)
"""
import hashlib
import os
import re
import shutil
import tempfile
import xml.etree.ElementTree as ET

import lsp

SKIP = {"node_modules", ".git", "build", "target", "out", "bin", "dist", ".gradle", ".idea", ".svn", ".settings", ".cache"}
GR = ("build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts")
TESTF = re.compile(r"(^|/)src/(\w*[tT]est\w*)/|(Test|Tests|TestCase|IT|Spec)\.java$")
ANN = {"Test", "ParameterizedTest", "RepeatedTest", "TestFactory", "TestTemplate", "Property", "ArchTest"}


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


def _has(d, names):
    return next((n for n in names if os.path.isfile(os.path.join(d, n))), "")


# ---------------------------------------------------------------- 글 읽기
_HIDE = re.compile(r"//[^\n]*|/\*.*?(?:\*/|\Z)|\"\"\".*?(?:(?<!\\)\"\"\"|\Z)|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])+'", re.S)
_TOK = re.compile(r"@interface\b|@([\w.]+)\s*(\()?|\b(class|interface|enum|record)\s+(\w+)|([\w$]+)\s*\(|[{};]")


def _pair(b, i):
    """여는 괄호 바로 뒤 → 짝이 닫힌 바로 뒤."""
    n = 1
    while n and i < len(b):
        n += {"(": 1, ")": -1}.get(b[i], 0)
        i += 1
    return i


def parse(s):
    """→ {pkg, classes: [{name(안쪽은 A$B), kind, line}], methods: [{cls, name, line, ann, pub, static}]}"""
    b = _HIDE.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), s)
    m = re.search(r"^\s*package\s+([\w.]+)\s*;", b, re.M)
    out = {"pkg": m.group(1) if m else "", "classes": [], "methods": []}
    i, st, ann, cut, want = 0, [], [], 0, None
    ln = lambda p: s.count("\n", 0, p) + 1  # noqa: E731
    while True:
        m = _TOK.search(b, i)
        if not m:
            return out
        t, i = m.group(0), m.end()
        if m.group(1):
            ann.append(m.group(1).split(".")[-1])
            if m.group(2):
                i = _pair(b, i)
        elif m.group(3):
            if (not st or st[-1]) and want is None and not b[cut:m.start()].rstrip().endswith("."):
                nm = (st[-1] + "$" if st else "") + m.group(4)
                out["classes"].append({"name": nm, "kind": m.group(3), "line": ln(m.start())})
                want = nm
                if m.group(3) == "record":
                    k = b.find("(", i)
                    i = _pair(b, k + 1) if k >= 0 else i
        elif m.group(5):
            head = b[cut:m.start()]
            if st and st[-1] and want is None and "=" not in re.sub(r"\([^()]*\)", "", head):
                w = re.sub(r"@[\w.]+\s*(\([^)]*\))?", " ", head).split()
                if w or m.group(5) == st[-1].split("$")[-1]:   # 반환 타입이 있거나 생성자
                    if w and m.group(5) != st[-1].split("$")[-1]:
                        out["methods"].append({"cls": st[-1], "name": m.group(5), "line": ln(m.start()), "ann": ann, "pub": "private" not in w, "static": "static" in w})
                    want = ""                                  # 다음 { 는 몸통
            i = _pair(b, i)
            if want is None:
                continue
        elif t == "{":
            st.append(want if want else "")
            want, ann, cut = None, [], i
        elif t == "}":
            if st:
                st.pop()
            want, ann, cut = None, [], i
        elif t == ";":
            want, ann, cut = None, [], i


def tests(text):
    """편집기의 글 → 「▶」 를 달 자리."""
    v = parse(text)
    ms = [m for m in v["methods"] if ANN & set(m["ann"])]
    cs = {m["cls"] for m in ms}
    top = {c["name"] for c in v["classes"] if any(x == c["name"] or x.startswith(c["name"] + "$") for x in cs)}
    main = next((m for m in v["methods"] if m["name"] == "main" and m["static"]), None)
    return {"tests": [[m["line"], m["cls"] + "#" + m["name"]] for m in ms], "classes": [[c["line"], c["name"]] for c in v["classes"] if c["name"] in top],
            "main": [main["line"], (v["pkg"] + "." if v["pkg"] else "") + main["cls"]] if main else None}


# ---------------------------------------------------------------- 빌드
def builds(root):
    """[(폴더, "gradle"|"maven")] — 작업 폴더와 그 아래 세 단계까지, 맨 위 것만(모듈은 그 안의 것)."""
    out, st = [], [("", 0)]
    while st and len(out) < 40:
        d, n = st.pop(0)
        f = _full(root, d)
        k = "gradle" if _has(f, GR) else "maven" if _has(f, ("pom.xml",)) else ""
        if k:
            out.append((d, k))
            continue
        if n < 3:
            try:
                st += [(d + "/" + e.name if d else e.name, n + 1) for e in sorted(os.scandir(f), key=lambda e: e.name)
                       if e.is_dir(follow_symlinks=False) and e.name not in SKIP and e.name[0] != "."][:80]
            except OSError:
                pass
    return out


def kinds(root):
    return list(dict.fromkeys(k for _, k in builds(root)))


def _tool(root, d, kind):
    """그 폴더(위로 올라가며)의 래퍼 → (실행 파일, 폴더). 없으면 PATH 의 것."""
    w = ("gradlew.bat" if os.name == "nt" else "gradlew") if kind == "gradle" else ("mvnw.cmd" if os.name == "nt" else "mvnw")
    top, x = d, d
    while True:
        f = _full(root, x)
        if os.path.isfile(os.path.join(f, w)):
            return os.path.join(f, w), x
        if not x:
            break
        x = x.rpartition("/")[0]
        if _has(_full(root, x), GR if kind == "gradle" else ("pom.xml",)):
            top = x
    p = shutil.which("gradle" if kind == "gradle" else "mvn", path=lsp._search_path())
    if not p:
        raise ValueError("%s 이(가) 없습니다 — 프로젝트에 %s 가 있거나 PATH 에 있어야 합니다" % (("Gradle", "gradlew") if kind == "gradle" else ("Maven", "mvnw")))
    return p, top


def _module(root, path):
    """그 파일이 든 모듈(가장 가까운 build.gradle·pom.xml) → (폴더, 종류) · 없으면 None."""
    d = path.replace("\\", "/").strip("/")
    while True:
        f = _full(root, d)
        if _has(f, GR[:2]):
            return d, "gradle"
        if _has(f, ("pom.xml",)):
            return d, "maven"
        if not d:
            return None
        d = d.rpartition("/")[0]


def _build_text(root, d):
    """그 모듈과 그 위의 빌드 파일 글 — 무엇을 쓰는지 낱말로 본다."""
    out = []
    while True:
        out += [_read(os.path.join(_full(root, d), n), 300000) for n in GR + ("pom.xml", "gradle/libs.versions.toml")]
        if not d:
            return "\n".join(out)
        d = d.rpartition("/")[0]


def hints(root):
    """실행 구성 추천."""
    b = next((k for d, k in builds(root) if not d), "")
    if not b:
        return []
    s = _build_text(root, "")
    try:
        x = os.path.basename(_tool(root, "", b)[0])
    except ValueError:
        return []
    x = (".\\" if os.name == "nt" else "./") + x if x[:4] in ("grad", "mvnw") and os.path.isfile(os.path.join(root, x)) else x.split(".")[0]
    if b == "gradle":
        return [x + " " + c for c in (["bootRun"] if "org.springframework.boot" in s else ["run"] if re.search(r"\bapplication\b", s) else []) + ["build", "assemble", "dependencies"]]
    return [x + " " + c for c in (["spring-boot:run"] if "spring-boot" in s else []) + ["compile", "package", "dependency:tree"]]


def _formatter(root):
    """Eclipse 정리 규칙 xml(이름에 format 이 든 것)."""
    for d in ("", "config", "etc", "style", "codestyle", "config/eclipse", "src/eclipse", ".settings", "gradle"):
        try:
            for n in sorted(os.listdir(_full(root, d))):
                p = os.path.join(_full(root, d), n)
                if re.search(r"format|style", n, re.I) and n.endswith(".xml") and "CodeFormatterProfile" in _read(p, 4000):
                    return p
        except OSError:
            pass
    return ""


def _lom_need(root):
    """Lombok 을 쓰는데 붙일 것이 없나."""
    s = lsp.find("java")
    big = next((n for n, d in lsp.jdks() if s and os.path.normcase(s["path"]).startswith(os.path.normcase(d) + os.sep)), 25)
    use, jar = lsp.lombok(root, big)
    return use and not jar


def info(root):
    """언어 서버를 켤 때 줄 것 — 이 PC 의 JDK 들과 정리 규칙."""
    name = lambda n: "JavaSE-1.%d" % n if n < 9 else "JavaSE-%d" % n  # noqa: E731
    rt = {}
    for n, home in lsp.jdks():                                 # 같은 판이면 앞의 것(JAVA_HOME 이 먼저)
        rt.setdefault(name(n), home)
    return {"runtimes": [{"name": k, "path": v} for k, v in rt.items()], "formatter": _formatter(root), "lombok": _lom_need(root)}


# ---------------------------------------------------------------- 시험
def test_argv(root, kind, targets):
    """→ (명령, cwd). 대상은 폴더 · 파일 · 「파일::A$B#메서드」 · 비우면 모두."""
    bs = [d for d, k in builds(root) if k == kind]
    if not bs:
        raise ValueError("%s 프로젝트가 아닙니다" % ("Gradle" if kind == "gradle" else "Maven"))
    by = {}                                                    # 모듈 → {클래스 이름: [메서드…] | None(모두)}
    for t in targets:
        p, _, n = t.replace("\\", "/").partition("::")
        p = re.sub(r"^\./", "", p).strip("/")
        m = _module(root, p.rpartition("/")[0] if p.endswith(".java") else p)
        if not m or m[1] != kind:
            raise ValueError("이 폴더 위에 %s 가 없습니다 — %s" % ("build.gradle" if kind == "gradle" else "pom.xml", p or "."))
        x = by.setdefault(m[0], {})
        if not p.endswith(".java"):
            x.clear()
            x[""] = None
            continue
        if "" in x:
            continue
        v = parse(_read(_full(root, p)))
        pk = v["pkg"] + "." if v["pkg"] else ""
        if n:
            c, _, me = n.partition("#")
            if not re.match(r"^[\w$]+$", c) or me and not re.match(r"^[\w$]+$", me):
                raise ValueError("시험 이름이 이상합니다 — " + n)
            if me and x.get(pk + c, 1) is not None:
                x.setdefault(pk + c, []).append(me)
            elif not me:
                x[pk + c] = None
        else:
            cs = [c["name"] for c in v["classes"] if "$" not in c["name"]]
            if not cs:
                raise ValueError("이 파일에는 클래스가 없습니다 — " + p)
            x[pk + cs[0]] = None
    if not by:
        if len(bs) > 1:
            raise ValueError("프로젝트가 여러 개입니다 — 대상 칸에 폴더를 적어 주세요: " + ", ".join(bs[:8]))
        by = {bs[0]: {"": None}}
    exe, top = _tool(root, next(iter(by)), kind)
    cwd = _full(root, top)
    if any(d != top and not (d + "/").startswith(top + "/" if top else "") for d in by):
        raise ValueError("한 번에 한 프로젝트만 돌립니다")
    if kind == "gradle":
        av = [exe, "--console=plain", "--continue"]
        for d, x in by.items():
            g = ":" + _sub(top, d).replace("/", ":") + ":" if _sub(top, d) else "" if "" in x else ":"
            av += [g + "cleanTest", g + "test"]                # 바뀐 것이 없으면 건너뛰므로 지난 결과부터 지운다
            for c, ms in x.items():
                for m in [""] if ms is None else dict.fromkeys(ms):
                    if c:
                        av += ["--tests", c + ("." + m if m else "")]
        return av, cwd
    av = [exe, "-B", "-ntp", "-fae", "-Dstyle.color=never", "test"]
    subs = [_sub(top, d) for d in by if _sub(top, d)]
    if subs:
        av += ["-pl", ",".join(subs), "-am"]
    want = [c + ("" if ms is None else "#" + "+".join(dict.fromkeys(ms))) for x in by.values() for c, ms in x.items() if c]
    if want:
        av += ["-Dtest=" + ",".join(want), "-DfailIfNoTests=false", "-Dsurefire.failIfNoSpecifiedTests=false"]
    return av, cwd


def _sub(top, d):
    return d[len(top):].strip("/") if d.startswith(top) else d


def env():
    """JAVA_HOME 이 없으면 이 PC 의 가장 새 JDK 로."""
    e = {"PATH": lsp._search_path()}
    if not os.path.isdir(os.environ.get("JAVA_HOME") or "") and not shutil.which("java"):
        v = lsp.jdks()
        if v:
            e["JAVA_HOME"] = max(v)[1]
    return e


def _reports(cwd, since):
    """이번에 쓰인 JUnit XML → [(길, 모듈 폴더)]."""
    out, st = [], [(cwd, 0)]
    while st and len(out) < 5000:
        d, n = st.pop()
        for sub in (("build", "test-results"), ("target", "surefire-reports")):
            b = os.path.join(d, *sub)
            for p, ds, fs in os.walk(b) if os.path.isdir(b) else ():
                ds[:] = [x for x in ds if x != "binary"]
                for f in fs:
                    q = os.path.join(p, f)
                    if f.startswith("TEST-") and f.endswith(".xml") and os.path.getmtime(q) >= since - 2:
                        out.append((q, d))
        if n < 4:
            try:
                st += [(e.path, n + 1) for e in os.scandir(d) if e.is_dir(follow_symlinks=False) and e.name not in SKIP and e.name != "src" and e.name[0] != "."]
            except OSError:
                pass
    return sorted(out)


class _Files:
    """클래스 이름 → 파일."""
    def __init__(self, root):
        self.root, self.memo, self.par = root, {}, {}

    def find(self, mod, cls):
        c = cls.split("$")[0]
        if (mod, c) not in self.memo:
            r, s = "", os.path.join(mod, "src")
            try:
                sets = sorted(os.listdir(s), key=lambda x: "test" not in x.lower())
            except OSError:
                sets = []
            for x in sets:
                p = os.path.join(s, x, "java", *c.split(".")) + ".java"
                if os.path.isfile(p):
                    r = _rel(self.root, p) or ""
                    break
            self.memo[(mod, c)] = r
        return self.memo[(mod, c)]

    def line(self, rel, cls, name):
        if rel not in self.par:
            self.par[rel] = parse(_read(_full(self.root, rel)))
        v, c = self.par[rel], cls.split(".")[-1]
        return next((m["line"] for m in v["methods"] if m["name"] == name and m["cls"] == c), 0)


def result(root, cwd, since, out):
    """끝난 뒤 → {cases} 나무."""
    fs, cases = _Files(root), []
    for p, mod in _reports(cwd, since):
        try:
            tree = ET.parse(p)
        except (OSError, ET.ParseError):
            continue
        for tc in tree.iter("testcase"):
            st, msg = "pass", ""
            for tag in ("failure", "error", "skipped"):
                e = tc.find(tag)
                if e is not None:
                    st, body, head = {"failure": "fail", "error": "error", "skipped": "skip"}[tag], (e.text or "").strip(), e.get("message") or ""
                    msg = (body if head.strip() and head.strip()[:200] in body else (head + "\n" + body).strip())[:20000]
                    break
            cls, name = tc.get("classname") or "", tc.get("name") or ""
            me = (re.match(r"([\w$]+)\s*(?:\(|\[|$)", name) or [None, ""])[1]
            rel = fs.find(mod, cls)
            ln = fs.line(rel, cls, me) if rel and me else 0
            w = None
            if st in ("fail", "error"):
                for fr in re.finditer(r"^\s*at (?:[\w.@-]*/+)*([\w.$]+)\.([\w$<>]+)\(\w+\.java:(\d+)\)", msg, re.M):
                    q = fs.find(mod, fr.group(1))
                    if q:
                        w = w or (q, int(fr.group(3)))
                        if not ln and fr.group(1) == cls and fs.line(rel, cls, fr.group(2)):   # 보이는 이름만 남은 시험(@DisplayName·[1] 값) — 어느 메서드인지 자취에서
                            ln, me = fs.line(rel, cls, fr.group(2)), fr.group(2)
                            name = me + " · " + name
                            break
                        if ln:
                            break
            short = cls.split(".")[-1]
            cases.append({"suite": cls, "name": re.sub(r"\(\)$", "", name), "file": w[0] if w else rel, "line": w[1] if w else ln, "status": st, "time": float((tc.get("time") or "0").replace(",", "") or 0), "msg": msg,
                          "node": rel + "::" + short + ("#" + me if ln else "") if rel else ""})
    m = re.search(r"^(?:\[ERROR\] )?\s*(\S[^\n]*?\.java):(?:\[(\d+),\d+\]|(\d+):) (?:error: |오류: )?([^\n]+)", out, re.M)
    if m and not re.search(r"warning:|경고:", m.group(0)) and re.search(r"COMPILATION ERROR|Compilation failed|compileTestJava|compileJava", out):
        f = re.sub(r"^/(?=[A-Za-z]:)", "", m.group(1))
        i = out.find(m.group(0))
        cases.append({"suite": "빌드", "name": "(빌드하지 못함)", "file": _rel(root, os.path.join(cwd, f)) or "", "line": int(m.group(2) or m.group(3)), "status": "error", "time": 0, "msg": out[i:i + 6000], "node": ""})
    if cases:
        return {"cases": cases[:5000]}
    return {"cases": [], "note": "결과가 없습니다 — 오른쪽 출력을 보세요"}


# ---------------------------------------------------------------- 실행
def run_args(root, cp, main):
    """클래스패스와 main → 칠 명령. 인자 파일은 임시 폴더에 — 같은 것이면 같은 이름."""
    cp = [str(x) for x in cp or []][:3000]
    if not cp or not re.match(r"^[\w.$]+$", str(main or "")):
        raise ValueError("실행할 클래스를 알아내지 못했습니다")
    q = lambda x: '"' + x.replace("\\", "\\\\").replace('"', '\\"') + '"'  # noqa: E731
    s = "-cp\n" + q(os.pathsep.join(cp)) + "\n" + main + "\n"
    p = os.path.join(tempfile.gettempdir(), "dnc-java-%s.args" % hashlib.sha1((root + main).encode()).hexdigest()[:12])
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(s)
    j = shutil.which("java", path=lsp._search_path())
    if not j and lsp.jdks():
        j = os.path.join(max(lsp.jdks())[1], "bin", "java")
        return {"cmd": ("& " if os.name == "nt" else "") + '"%s" "@%s"' % (j, p)}
    return {"cmd": 'java "@%s"' % p}


# ---------------------------------------------------------------- 시험 ↔ 소스
_SUF = re.compile(r"(Tests?|TestCase|IT|Spec)$")


def _javas(d):
    """그 폴더 아래 .java — 2만 개까지."""
    n = 0
    for p, ds, fs in os.walk(d):
        ds[:] = [x for x in ds if x not in SKIP]
        for f in fs:
            if f.endswith(".java"):
                n += 1
                if n > 20000:
                    return
                yield os.path.join(p, f)


def test_of(root, path):
    """→ {me, test, list, use, make} — jstool.test_of 와 같은 모양."""
    n, mod = path.rsplit("/", 1)[-1], _module(root, path.rpartition("/")[0])
    me, base = n[:-5], _full(root, mod[0] if mod else "")
    v, it = parse(_read(_full(root, path))), bool(TESTF.search(path))
    pk = v["pkg"].split(".") if v["pkg"] else []
    src = os.path.join(base, "src")
    try:
        sets = sorted(os.listdir(src))
    except OSError:
        sets = []
    out = {"me": n, "test": it, "list": [], "use": [], "make": ""}
    if it:
        want = [x for x in (_SUF.sub("", me), re.sub(r"^Test(?=[A-Z])", "", me)) if x and x != me]
        for w in want:
            out["list"] += [_rel(root, p) for s in sets if "test" not in s.lower() for p in (os.path.join(src, s, "java", *pk, w + ".java"),) if os.path.isfile(p)]
        if not out["list"] and want:
            out["list"] = [_rel(root, p) for s in sets if "test" not in s.lower() for p in _javas(os.path.join(src, s)) if os.path.basename(p)[:-5] in want][:20]
        return out
    ok = {me + x for x in ("Test", "Tests", "TestCase", "IT", "Spec")} | {"Test" + me}
    rx = re.compile(r"\b%s\b" % re.escape(me))
    for s in sets:
        if "test" not in s.lower():
            continue
        for p in _javas(os.path.join(src, s)):
            if os.path.basename(p)[:-5] in ok:
                out["list"].append(_rel(root, p))
            elif len(out["use"]) < 50 and rx.search(_read(p)):
                out["use"].append(_rel(root, p))
    if not out["list"] and mod and re.search(r"(^|/)src/\w+/java/", path) and any(c["kind"] != "interface" and "$" not in c["name"] for c in v["classes"]):
        out["make"] = _rel(root, os.path.join(src, "test", "java", *pk, me + "Test.java"))
    return out


def test_new(root, path):
    """→ {path, text} — public 메서드마다 빈 시험 하나."""
    to = test_of(root, path)["make"]
    if not to:
        raise ValueError("여기에는 시험을 만들 수 없습니다")
    if os.path.exists(_full(root, to)):
        raise ValueError("이미 있는 파일입니다 — " + to)
    v, b = parse(_read(_full(root, path))), _build_text(root, (_module(root, path.rpartition("/")[0]) or ("",))[0])
    me = path.rsplit("/", 1)[-1][:-5]
    ms = list(dict.fromkeys(m["name"] for m in v["methods"] if m["cls"] == me and m["pub"] and m["name"] != "main"))[:60] or ["works"]
    if not re.search(r"jupiter|useJUnitPlatform|spring-boot-starter-test", b):
        k = "testng" if "testng" in b else "4" if re.search(r"junit:junit|<artifactId>junit</artifactId>", b) else "5"
    else:
        k = "5"
    imp, pre, mod = {"5": ("import org.junit.jupiter.api.Disabled;\nimport org.junit.jupiter.api.Test;", "@Test\n    @Disabled(\"TODO\")\n    ", ""),
                     "4": ("import org.junit.Ignore;\nimport org.junit.Test;", "@Test\n    @Ignore(\"TODO\")\n    public ", "public "),
                     "testng": ("import org.testng.annotations.Test;", "@Test(enabled = false)\n    public ", "public ")}[k]
    return {"path": to, "text": ("package " + v["pkg"] + ";\n\n" if v["pkg"] else "") + imp + "\n\n" + mod + "class " + me + "Test {\n" + "".join("\n    %svoid %s() {\n    }\n" % (pre, m) for m in ms) + "}\n"}
