"""작업대 Rust 도구 (12-16) — 이 PC 의 cargo 와 깔려 있는 것만 쓴다(스스로 받지 않음).

  정리     rustfmt — 프로젝트의 rustfmt.toml 과 edition 그대로. 편집기의 글을 표준 입력으로 주고 결과 글만 받는다
  밑줄     여기서 안 한다 — rust-analyzer 가 저장할 때 clippy(없으면 check)를 돌려 준다
  시험     cargo test → 나무(ide.TestRun 이 한 줄씩 먹인다). libtest 의 JSON 은 아직 정식이 아니라 글을 읽고, 어느 시험 프로그램인지는 cargo 의 JSON 으로 안다
  시험 ↔ 소스  Rust 는 같은 파일 끝의 mod tests 에 둔다 — 오가기 · 새로 만들 글
  원본     정의로 가기가 표준 라이브러리·받아 둔 크레이트로 나갈 때 그 파일을 읽기만
"""
import json
import os
import re
import shutil
import subprocess
import time

import lsp

NOWIN = 0x08000000 if os.name == "nt" else 0
SKIP = {"node_modules", ".git", "vendor", "target", "dist", "build", ".svn", ".idea", ".cache"}
QUIET = {"RUSTUP_AUTO_INSTALL": "0", "CARGO_TERM_COLOR": "never", "NO_COLOR": "1"}     # rust-toolchain.toml 이 없는 판을 가리켜도 몰래 받지 않는다


def exe(name):
    return shutil.which(name, path=lsp._search_path())


def _cargo():
    c = exe("cargo")
    if not c:
        raise ValueError("cargo 가 없습니다 — rustup.rs 에서 받으세요(무료)")
    return c


def env():
    return dict(os.environ, PATH=lsp._search_path(), **QUIET)


def _run(av, cwd, text=None, sec=60):
    try:
        return subprocess.run(av, cwd=cwd, input=None if text is None else text.encode("utf-8"), stdin=subprocess.DEVNULL if text is None else None,
                              capture_output=True, timeout=sec, creationflags=NOWIN, env=env())
    except subprocess.TimeoutExpired:
        raise ValueError("%d초 안에 끝나지 않았습니다" % sec) from None
    except OSError as e:
        raise ValueError("돌리지 못했습니다: %s" % e) from None


def _say(b):
    return re.sub(r"\s+", " ", re.sub(r"\x1b\[[0-9;]*m", "", b.decode("utf-8", "replace"))).strip()


def _read(p, cap=2000000):
    try:
        with open(p, encoding="utf-8-sig", errors="replace") as f:
            return f.read(cap)
    except OSError:
        return ""


def _full(root, rel):
    return os.path.join(root, *[p for p in rel.split("/") if p not in ("", ".")])


def _key(p):
    return os.path.normcase(os.path.abspath(p))


def _rel(root, full):
    try:
        r = os.path.relpath(full, root).replace("\\", "/")
    except ValueError:
        return None
    return None if r.startswith("../") or r == ".." else r


def _js(s):
    try:
        return json.loads(s)
    except ValueError:
        return None


# ---------------------------------------------------------------- 글 읽기
def _blank(s):
    """주석·글자열을 같은 길이의 빈칸으로(줄바꿈은 그대로) — 자리와 줄 번호가 안 바뀐다."""
    out, i = [], 0
    hide = lambda t: re.sub(r"[^\n]", " ", t)  # noqa: E731
    for_rx = re.compile(r"//[^\n]*|/\*|\b(?:b|c)?r(#*)\"|\"(?:\\.|[^\"\\])*\"|'(?:\\(?:u\{[^}\n]*\}|x..|.)|[^\\'\n])'", re.S)
    while True:
        m = for_rx.search(s, i)
        if not m:
            return "".join(out) + s[i:]
        out.append(s[i:m.start()])
        e = m.end()
        if m.group(0) == "/*":                                 # 겹친 주석도 된다
            n = 1
            while n:
                k = re.compile(r"/\*|\*/").search(s, e)
                if not k:
                    e = len(s)
                    break
                n, e = n + (1 if k.group(0) == "/*" else -1), k.end()
        elif m.group(1) is not None:
            k = s.find('"' + m.group(1), e)
            e = len(s) if k < 0 else k + 1 + len(m.group(1))
        out.append(hide(s[m.start():e]))
        i = e


_TOK = re.compile(r"#!?\[|\bmod\s+(?:r#)?(\w+)\s*([{;])|\bfn\s+(?:r#)?(\w+)|\bimpl\b|[{};]")


def parse(s):
    """→ {tests: [{line, name, mod, plain}], mods: [(안쪽 이름들, 이름, #[path])], tmods: [[줄, 끝 줄]], fns: [(줄, 이름, 타입, pub)]}

    plain 이 False 면 매크로가 이름을 더 붙이는 시험(rstest 등)이라 이름 앞부분으로 골라야 한다.
    """
    b, i, st, at = _blank(s), 0, [], []
    out = {"tests": [], "mods": [], "tmods": [], "fns": []}
    ln = lambda p: s.count("\n", 0, p) + 1  # noqa: E731
    while True:
        m = _TOK.search(b, i)
        if not m:
            return out
        t, i = m.group(0), m.end()
        if t[0] == "#":
            n = 1
            while n and i < len(b):
                n += {"[": 1, "]": -1}.get(b[i], 0)
                i += 1
            at.append((b[m.end():i - 1].strip(), s[m.end():i - 1]))
            continue
        inner = [x[1] for x in st if x[0] == "mod"]
        if m.group(1):
            if m.group(2) == "{":
                tm = None
                if any(re.match(r"cfg\s*\(.*\btest\b", a, re.S) for a, _ in at) or m.group(1) in ("tests", "test"):
                    tm = [ln(m.start()), 0]
                    out["tmods"].append(tm)
                st.append(("mod", m.group(1), tm))
            else:
                p = next((x.group(1) for x in (re.match(r"\s*path\s*=\s*\"([^\"]+)\"", r) for _, r in at) if x), "")
                out["mods"].append((inner, m.group(1), p))
        elif m.group(3):
            last = [re.split(r"[(\s=]", a)[0].split("::")[-1] for a, _ in at]
            if any(x in ("test", "rstest", "test_case", "quickcheck") for x in last):
                out["tests"].append({"line": ln(m.start()), "name": m.group(3), "mod": inner,
                                     "plain": not any(x in ("rstest", "test_case", "case", "values", "template", "apply", "parameterized") for x in last)})
            elif not any(x[2] for x in st if x[0] == "mod") and not any(x[0] == "{" for x in st):
                own = next((x[1] for x in reversed(st) if x[0] == "impl"), "")
                if own is not None:
                    head = b[max(b.rfind(c, 0, m.start()) for c in ";{}]") + 1:m.start()]
                    out["fns"].append((ln(m.start()), m.group(3), own, bool(re.search(r"\bpub\b", head))))
        elif t == "impl":
            prev = b[:m.start()].rstrip()
            if prev and prev[-1] not in ";{}]" and not re.search(r"(^|[;{}\]\s])unsafe$", prev):
                continue                                       # -> impl Trait 같은 것
            e = b.find("{", i)
            if e < 0:
                return out
            h = re.sub(r"\bwhere\b.*", "", b[i:e], flags=re.S).strip()
            if h[:1] == "<":                                   # impl<T: A<B>> X<T>
                n = k = 0
                while k < len(h):
                    n += {"<": 1, ">": 0 if h[k - 1] == "-" else -1}.get(h[k], 0)
                    k += 1
                    if not n:
                        break
                h = h[k:].strip()
            own = None if re.search(r"\sfor\s", h) else (re.findall(r"\w+", re.sub(r"<.*", "", h, flags=re.S)) or [""])[-1]
            st.append(("impl", own, None))                     # 트레이트 구현의 메서드는 None — 세지 않는다
            i = e + 1
        elif t == "{":
            st.append(("{", None, None))
        elif t == "}" and st:
            k = st.pop()
            if k[2]:
                k[2][1] = ln(m.start())
        at = []


_MEMO = {}


def _parsed(full):
    try:
        x = os.stat(full)
    except OSError:
        return parse("")
    k, v = _key(full), (x.st_mtime_ns, x.st_size)
    if _MEMO.get(k, (None,))[0] != v:
        if len(_MEMO) > 4000:
            _MEMO.clear()
        _MEMO[k] = (v, parse(_read(full)))
    return _MEMO[k][1]


def crate(top):
    """크레이트의 첫 파일 → {파일: [모듈 이름들]} — mod 선언을 따라간다."""
    out, todo = {}, [(os.path.abspath(top), [])]
    while todo and len(out) < 3000:
        f, at = todo.pop(0)
        if _key(f) in out:
            continue
        out[_key(f)] = at
        n = os.path.splitext(os.path.basename(f))[0]
        base = os.path.dirname(f) if not at or n == "mod" else os.path.join(os.path.dirname(f), n)
        for inner, name, p in _parsed(f)["mods"]:
            d = os.path.join(base, *inner)
            c = [os.path.join(d if inner else os.path.dirname(f), p)] if p else [os.path.join(d, name + ".rs"), os.path.join(d, name, "mod.rs")]
            g = next((x for x in c if os.path.isfile(x)), None)
            if g:
                todo.append((os.path.normpath(g), at + inner + [name]))
    return out


# ---------------------------------------------------------------- 패키지
def mods(root):
    """Cargo.toml 이 있는 폴더들 — 작업 폴더와 그 아래 세 단계까지. 찾은 폴더 아래는 더 안 본다(그 워크스페이스 안일 테니)."""
    out, st = [], [("", 0)]
    while st and len(out) < 60:
        d, n = st.pop(0)
        if os.path.isfile(os.path.join(_full(root, d), "Cargo.toml")):
            out.append(d)
            continue
        if n < 3:
            try:
                st += [(d + "/" + e.name if d else e.name, n + 1) for e in sorted(os.scandir(_full(root, d)), key=lambda e: e.name)
                       if e.is_dir(follow_symlinks=False) and e.name not in SKIP and e.name[0] != "."][:80]
            except OSError:
                pass
    return out


def has(root):
    return bool(mods(root))


_META = {}


def meta(d):
    """cargo metadata(이 폴더에서, 인터넷 없이) → {root, pkgs: [{name, dir, edition, targets: [{name, kind, src}]}]}"""
    k = _key(d)
    if k in _META and time.time() - _META[k][0] < 5:
        return _META[k][1]
    r = _run([_cargo(), "metadata", "--no-deps", "--format-version", "1", "--offline"], d, None, 30)
    v = _js(r.stdout.decode("utf-8", "replace"))
    if not isinstance(v, dict):
        raise ValueError("Cargo.toml 을 읽지 못했습니다: " + (_say(r.stderr)[:400] or "cargo 가 답하지 않습니다"))
    me = set(v.get("workspace_members") or [])
    out = {"root": v["workspace_root"], "pkgs": [{"name": p["name"], "dir": os.path.dirname(p["manifest_path"]), "edition": p.get("edition") or "2015",
                                                  "targets": [{"name": t["name"], "kind": _kind(t["kind"]), "src": t["src_path"]} for t in p["targets"]]}
                                                 for p in v["packages"] if p["id"] in me]}
    _META[k] = (time.time(), out)
    return out


def _kind(ks):
    k = (ks or [""])[0]
    return k if k in ("bin", "example", "test", "bench", "custom-build") else "lib"


def _near(root, path):
    """그 파일 위의 첫 Cargo.toml 폴더(절대) · 작업 폴더 밖으로는 안 나간다 · 없으면 None."""
    d = path.replace("\\", "/").strip("/")
    while True:
        if os.path.isfile(os.path.join(_full(root, d), "Cargo.toml")):
            return _full(root, d)
        if not d:
            return None
        d = d.rpartition("/")[0]


def _pkg(m, full):
    """그 파일이 든 패키지 — 가장 안쪽."""
    k = _key(full)
    ps = [p for p in m["pkgs"] if k == _key(p["dir"]) or k.startswith(_key(p["dir"]).rstrip("\\/") + os.sep)]
    return max(ps, key=lambda p: len(p["dir"])) if ps else None


def info(root):
    """언어 서버를 켤 때 — 작업 폴더 바로 위에 Cargo.toml 이 없으면 어디 있는지 알려 준다."""
    ms = mods(root)
    return {"has": bool(ms), "projects": [] if "" in ms else [os.path.join(_full(root, d), "Cargo.toml") for d in ms[:20]], "clippy": lsp.rust_has("cargo-clippy")}


def hints(root):
    """실행 구성 추천."""
    if not os.path.isfile(os.path.join(root, "Cargo.toml")):
        return []
    try:
        ts = [t for p in meta(root)["pkgs"] for t in p["targets"]]
    except ValueError:
        ts = []
    b, x = [t["name"] for t in ts if t["kind"] == "bin"], [t["name"] for t in ts if t["kind"] == "example"]
    return (["cargo run"] if len(b) == 1 else ["cargo run --bin " + n for n in b[:12]]) + ["cargo run --example " + n for n in x[:8]] \
        + ["cargo build", "cargo clippy --all-targets", "cargo build --release"]


# ---------------------------------------------------------------- 정리
def fmt(root, path, text):
    """→ {"tool", "text", "same"} · rustfmt 가 없으면 {"tool": ""}"""
    g = exe("rustfmt")
    if not g:
        return {"tool": ""}
    d, ed = _full(root, path.replace("\\", "/").rpartition("/")[0]), "2021"
    near = _near(root, path.replace("\\", "/").rpartition("/")[0])
    if near:
        try:
            p = _pkg(meta(near), _full(root, path))
            ed = p["edition"] if p else ed
        except ValueError:
            pass
    r = _run([g, "--edition", ed, "--emit", "stdout", "--color", "never"], d, text, 40)
    out = r.stdout.decode("utf-8", "replace").replace("\r\n", "\n")
    if r.returncode or not out and text.strip():
        s = re.sub(r"\x1b\[[0-9;]*m", "", (r.stderr or r.stdout).decode("utf-8", "replace"))
        if "is not installed" in s or "not installed for the toolchain" in s:
            raise ValueError("rustfmt 가 없습니다 — 터미널에서 rustup component add rustfmt")
        m = re.search(r"^error(?:\[\w+\])?: ([^\n]+)\n\s*--> (?:<stdin>|stdin):(\d+)", s, re.M)
        raise ValueError("문법 오류가 있어 정리하지 못했습니다 — %s · 줄 %s" % m.groups() if m else "rustfmt 가 돌지 못했습니다: " + (re.sub(r"\s+", " ", s).strip()[:300] or "출력 없음"))
    return {"tool": "rustfmt", "text": out, "same": out == text}


# ---------------------------------------------------------------- 시험
def tests(text):
    """편집기의 글 → 「▶ 돌리기」 를 달 자리 [[줄, 안쪽 이름]] 과 main 의 줄."""
    v = parse(text)
    return {"tests": [[t["line"], "::".join(t["mod"] + [t["name"]])] for t in v["tests"]], "main": next((l for l, n, o, _ in v["fns"] if n == "main" and not o), 0)}


def _in_file(root, m, rel):
    """파일 → [(패키지, 타깃, 모듈 이름들)] — 그 파일을 쓰는 크레이트마다."""
    full = _full(root, rel)
    p = _pkg(m, full)
    if not p:
        return []
    ts = sorted(p["targets"], key=lambda t: ("lib", "bin", "test", "example", "bench", "custom-build").index(t["kind"]))
    ts = [t for t in ts if t["kind"] != "custom-build"]
    own = [t for t in ts if _key(t["src"]) == _key(full)]
    return [(p, t, []) for t in own] or [(p, t, c[_key(full)]) for t in ts for c in (crate(t["src"]),) if _key(full) in c]


def _sel(t):
    return ["--lib"] if t["kind"] == "lib" else ["--" + t["kind"], t["name"]]


def test_argv(root, targets):
    """→ (명령, cwd). 대상은 폴더 · 파일 · 「파일::모듈::시험」(모듈은 그 파일 안의 것) · 「파일::doc::이름」 · 비우면 모두."""
    ms = mods(root)
    if not ms:
        raise ValueError("Cargo.toml 이 없습니다 — 터미널에서 cargo init 을 먼저 하세요")
    av = [_cargo(), "test", "--no-fail-fast", "--color=never", "--message-format=json-render-diagnostics"]
    if not targets:
        if len(ms) > 1:
            raise ValueError("Cargo 프로젝트가 여러 개입니다 — 대상 칸에 폴더를 적어 주세요: " + ", ".join(ms[:8]))
        m = meta(_full(root, ms[0]))
        return av + (["--workspace"] if len(m["pkgs"]) > 1 else []), m["root"]
    pk, sel, names, exact, m, doc = {}, {}, [], True, None, 0
    for t in targets:
        p, _, n = t.replace("\\", "/").partition("::")
        p = re.sub(r"^\./", "", p).strip("/")
        near = _near(root, p.rpartition("/")[0] if p.endswith(".rs") else p)
        if near is None:
            raise ValueError("이 폴더 위에 Cargo.toml 이 없습니다 — " + (p or "."))
        m2 = meta(near)
        if m and _key(m2["root"]) != _key(m["root"]):
            raise ValueError("한 번에 한 Cargo 프로젝트만 돌립니다")
        m = m2
        if not p.endswith(".rs"):                              # 폴더 — 그 아래 패키지들(없으면 그 폴더가 든 패키지)
            k = _key(_full(root, p)).rstrip("\\/")
            ps = [x for x in m["pkgs"] if (_key(x["dir"]) + os.sep).startswith(k + os.sep)] or [x for x in (_pkg(m, _full(root, p)),) if x]
            pk.update((x["name"], 1) for x in ps)
            continue
        if n.startswith("doc::"):
            x = _pkg(m, _full(root, p))
            if x:
                pk[x["name"]] = 1
            names.append(n.split()[-1])                        # rustdoc 은 거르기 글을 빈칸에서 쪼갠다 → 「13)」 처럼 줄 번호만
            doc += 1
            continue
        at = _in_file(root, m, p)
        if not at:
            raise ValueError("어느 크레이트에도 들어 있지 않은 파일입니다 — mod 선언이 있는지 보세요: " + p)
        v = _parsed(_full(root, p))["tests"]
        if not n and not v:
            raise ValueError("이 파일에는 시험이 없습니다 — " + p)
        hit = [x for x in v if "::".join(x["mod"] + [x["name"]]) == n] if n else v
        if any(not x["plain"] for x in hit):
            exact = False
        if n and not hit and any("::".join(x["mod"] + [""]).startswith(n + "::") for x in v):   # 모듈 이름
            hit = [x for x in v if "::".join(x["mod"] + [""]).startswith(n + "::")]
        for x, tg, mod in at:
            pk[x["name"]] = 1
            sel[(x["name"], tg["kind"], tg["name"])] = _sel(tg)
            names += ["::".join(mod + y["mod"] + [y["name"]]) for y in hit] or ["::".join(mod + [n])]
    for x in pk:
        av += ["-p", x]
    if len(pk) == 1 and not (doc and sel):                     # 여러 패키지면 타깃까지 집지 않는다 — 없는 패키지에서 cargo 가 멈춘다
        av += ["--doc"] if doc else [y for x in dict.fromkeys(map(tuple, sel.values())) for y in x]
    if names:
        av += ["--"] + (["--exact"] if exact and not doc else []) + list(dict.fromkeys(names))[:400]
    return av, m["root"]


class Events:
    """cargo test 의 줄을 먹는다 — feed() 는 화면에 보일 글, cases() 는 나무."""
    CUT = 20000
    ST = {"ok": "pass", "FAILED": "fail", "ignored": "skip"}

    def __init__(self):
        self.exe, self.runs, self.cur, self.say, self.open, self.raw = {}, [], None, None, None, []

    def feed(self, line):
        if line.startswith("{"):
            v = _js(line)
            if isinstance(v, dict) and "reason" in v:
                t = v.get("target") or {}
                if v["reason"] == "compiler-artifact" and t.get("kind"):
                    x = {"name": t.get("name") or "", "kind": _kind(t["kind"]), "src": t.get("src_path") or "", "dir": os.path.dirname(v.get("manifest_path") or "")}
                    if v.get("executable"):
                        self.exe[os.path.basename(v["executable"])] = x
                    elif x["kind"] == "lib":
                        self.exe["doc:" + x["name"].replace("-", "_")] = x
                return ""
        s = line.rstrip("\r\n")
        m = re.match(r"\s+Running (?:unittests )?.*\((.+)\)$", s) or re.match(r"\s+Doc-tests (\S+)$", s)
        if m:
            d = "Doc-tests" in s[:20]
            n = m.group(1).replace("\\", "/").rsplit("/", 1)[-1]
            self.cur = {"t": self.exe.get("doc:" + n if d else n) or {"name": n, "kind": "lib", "src": "", "dir": ""}, "doc": d, "n": 0, "c": {}, "raw": []}
            self.runs.append(self.cur)
            self.say = self.open = None
            return line
        r = self.cur
        if r is None:
            self.raw.append(line)
            return line
        m = re.match(r"running (\d+) tests?$", s)
        if m:
            r["n"] += int(m.group(1))
            return line
        m = None if self.say else re.match(r"test (.+?) \.\.\. ?(.*)$", s)
        if m:
            n, w = re.sub(r" - (should panic|compile fail|compile|ignored)$", "", m.group(1)), m.group(2)
            k = next((x for x in self.ST if w == x or w.startswith(x + ",") or w.startswith(x + " <")), None)
            r["c"][n] = {"st": self.ST.get(k, ""), "msg": w.partition(", ")[2] if k == "ignored" else "" if k else w}
            self.open = None if k else n
            return line
        if self.open and s.endswith(("ok", "FAILED")) and re.search(r"(^|\W)(ok|FAILED)$", s):      # 시험이 찍은 글이 결과 줄에 끼어든 것
            r["c"][self.open]["st"] = "fail" if s.endswith("FAILED") else "pass"
            self.open = None
            return line
        m = re.match(r"---- (.+?) (?:stdout )?----$", s)
        if m:
            self.say = m.group(1)
            r["c"].setdefault(self.say, {"st": "fail", "msg": ""})
        elif re.match(r"(failures:|successes:|test result:)", s):
            self.say = None
        elif self.say:
            x = r["c"][self.say]
            if len(x["msg"]) < self.CUT:
                x["msg"] += line
        else:
            r["raw"].append(line)
        return line

    def cases(self, root, cwd):
        out, memo = [], {}
        many = len({r["t"]["dir"] for r in self.runs}) > 1
        for r in self.runs:
            t, base = r["t"], [cwd, r["t"]["dir"] or cwd]
            rel = _rel(root, t["src"]) if t["src"] else None
            top = rel or t["name"]
            suite = ((_rel(root, t["dir"]) or os.path.basename(t["dir"])) + " · " if many and t["dir"] else "") + \
                ("문서 속 예제" if r["doc"] else {"lib": "lib", "bin": "bin " + t["name"], "test": "tests/" + t["name"], "example": "example " + t["name"]}.get(t["kind"], t["kind"] + " " + t["name"]))
            for n, x in r["c"].items():
                st, msg = x["st"] or "error", x["msg"].strip("\r\n")
                f, ln, node = self._at(root, t, n, memo, base) if not r["doc"] else self._doc(root, n, base, top)
                if st in ("fail", "error") and not r["doc"]:   # 문서 속 예제의 줄 번호는 예제 안에서 센 것이라 안 맞는다
                    f, ln = self._where(root, base, msg) or (f, ln)
                out.append({"suite": suite, "name": n.partition(" - ")[2] or n if r["doc"] else n, "file": f, "line": ln, "status": st, "time": 0, "msg": ("끝나기 전에 멈췄습니다\n" if st == "error" else "") + msg, "node": node})
            raw = "".join(r["raw"]).strip("\n")
            dead = re.search(r"process didn't exit successfully: [^\n]*", raw)
            if dead and not any(x["st"] in ("fail", "") for x in r["c"].values()):
                f, ln = self._where(root, base, raw) or (rel or "", 1 if rel else 0)
                out.append({"suite": suite, "name": "(시험 프로그램이 도중에 죽음)", "file": f, "line": ln, "status": "error", "time": 0, "msg": raw[-self.CUT:], "node": top if rel else ""})
        bad = "".join(self.raw + [x for r in self.runs[-1:] for x in r["raw"]])
        if not self.runs and re.search(r"^error", bad, re.M):
            w = self._where(root, [cwd], bad[max(0, bad.find("\nerror")):]) or ("", 0)
            out.append({"suite": "cargo", "name": "(빌드하지 못함)" if "could not compile" in bad else "(cargo 가 멈춤)", "file": w[0], "line": w[1], "status": "error", "time": 0,
                        "msg": "\n".join(x for x in bad.split("\n") if not re.match(r"\s+(Compiling|Checking|Downloaded|Downloading|Fresh|Locking|Adding|Updating) ", x)).strip("\n")[:self.CUT], "node": ""})
        return {"cases": out[:5000]} if out else {"cases": [], "note": "돌린 시험이 없습니다" if self.runs else "결과가 없습니다 — 오른쪽 출력을 보세요"}

    @staticmethod
    def _at(root, t, n, memo, base):
        """시험 이름 → (파일, 줄, 다시 돌릴 때 쓰는 이름)."""
        if not t["src"]:
            return "", 0, ""
        if t["src"] not in memo:
            memo[t["src"]] = sorted(crate(t["src"]).items(), key=lambda x: -len(x[1]))
        ps = n.split("::")
        for f, at in memo[t["src"]]:
            if ps[:len(at)] != at:
                continue
            rest = ps[len(at):]
            rel = _rel(root, f)
            for x in _parsed(f)["tests"]:
                me = x["mod"] + [x["name"]]
                if rest[:len(me)] == me:
                    return _case(root, rel), x["line"], _case(root, rel) + "::" + "::".join(rest)
            if at or len(memo[t["src"]]) == 1:
                return _case(root, rel), 0, _case(root, rel) + "::" + "::".join(rest)
        rel = _rel(root, t["src"]) or ""
        return rel, 0, rel + "::" + n if rel else ""

    @staticmethod
    def _doc(root, n, base, top):
        m = re.match(r"(.+?\.\w+) - .*\(line (\d+)\)", n)
        rel = next((x for x in (_rel(root, os.path.join(b, m.group(1))) for b in base if os.path.isfile(os.path.join(b, m.group(1)))) if x), "") if m else ""
        return rel, int(m.group(2)) if rel else 0, (rel or top) + "::doc::" + n.partition(" - ")[2]

    @staticmethod
    def _where(root, base, msg):
        """실패 글 속의 첫 자리 — 작업 폴더 안의 것만."""
        for m in re.finditer(r"(?:panicked at |--> |\bat )([^\n]*?\.rs):(\d+):\d+", msg):
            for b in base:
                q = os.path.join(b, m.group(1).strip())
                rel = _rel(root, q) if os.path.isfile(q) else None
                if rel:
                    return rel, int(m.group(2))
        return None


def _case(root, rel):
    """_key 가 소문자로 바꾼 길을 디스크의 이름대로."""
    if not rel or os.name != "nt":
        return rel or ""
    out, d = [], root
    for p in rel.split("/"):
        try:
            p = next((e for e in os.listdir(d) if e.lower() == p.lower()), p)
        except OSError:
            pass
        out.append(p)
        d = os.path.join(d, p)
    return "/".join(out)


# ---------------------------------------------------------------- 시험 ↔ 소스
def test_of(root, path, text, line):
    """→ {go: 줄} 이면 같은 파일 안에서 그 줄로 · 아니면 {me, list, make} — make 는 파일 끝에 붙일 글."""
    v, n = parse(text), path.rsplit("/", 1)[-1]
    tm = v["tmods"][0] if v["tmods"] else None
    if tm:
        name = lambda t: re.sub(r"^(test|it|should)_", "", t)  # noqa: E731
        if any(a <= line <= (b or 10 ** 9) for a, b in v["tmods"]):                                 # 시험 → 그 시험이 부르는 함수
            t = next((t for t in reversed(v["tests"]) if t["line"] <= line), None)
            xs = [f for f in v["fns"] if t and (f[1] in t["name"] or name(t["name"]) in f[1])]
            return {"go": max(xs, key=lambda f: len(f[1]))[0] if xs else next((f[0] for f in v["fns"] if f[3]), v["fns"][0][0] if v["fns"] else 1)}
        f = next((f for f in reversed(v["fns"]) if f[0] <= line), None)
        xs = [t for t in v["tests"] if f and re.search(r"(^|_)%s(_|$)" % re.escape(f[1]), t["name"])]
        return {"go": xs[0]["line"] if xs else tm[0]}
    near, full = _near(root, path.rpartition("/")[0]), _full(root, path)
    m = meta(near) if near else {"pkgs": []}
    p = _pkg(m, full)
    if not p:
        return {"me": n, "list": [], "make": ""}
    stem = n[:-3] if n != "mod.rs" else path.split("/")[-2]
    it = next((t for t in p["targets"] if t["kind"] == "test" and _key(t["src"]) == _key(full)), None)
    if it or v["tests"]:                                       # tests/x.rs, 또는 따로 뺀 tests.rs → 소스
        src = [t["src"] for t in p["targets"] if t["kind"] in ("lib", "bin")]
        xs = [f for s in src for f, at in crate(s).items() if at and at[-1] == (it["name"] if it else "") or not it and _parsed(f)["mods"] and _key(full) in crate(s)
              and at == crate(s)[_key(full)][:-1]]
        return {"me": n, "list": [x for x in dict.fromkeys(_case(root, _rel(root, f)) for f in xs or src[:1]) if x], "make": ""}
    at = _in_file(root, m, path)
    if at and at[0][1]["kind"] == "bench":
        return {"me": n, "list": [], "make": ""}
    low = [f for f, a in (crate(at[0][1]["src"]).items() if at else ()) if a[:-1] == at[0][2] and a[-1:] in (["tests"], ["test"])]
    ints = [t["src"] for t in p["targets"] if t["kind"] == "test" and t["name"] in (stem, stem + "_test", "test_" + stem)]
    fs = [f for f in v["fns"] if f[1] != "main"]
    fs = [f for f in fs if f[3]] or fs
    ns = list(dict.fromkeys("test_" + (re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", o).lower() + "_" if o else "") + f for _, f, o, _ in fs))[:60] or ["it_works"]
    if low:
        make = ""
    else:
        make = ("" if text.endswith("\n") or not text else "\n") + "\n#[cfg(test)]\nmod tests {\n    use super::*;\n" + "".join("\n    #[test]\n    #[ignore = \"TODO\"]\n    fn %s() {}\n" % x for x in ns) + "}\n"
    return {"me": n, "list": [x for x in (_case(root, _rel(root, f)) for f in low + ints) if x], "make": make}


# ---------------------------------------------------------------- 원본
_SYS = {}


def src(root, full):
    """표준 라이브러리·받아 둔 크레이트 안의 .rs 파일만 읽는다."""
    k = _key(root)
    if k not in _SYS or time.time() - _SYS[k][0] > 600:
        r = exe("rustc")
        s = _run([r, "--print", "sysroot"], root, None, 30).stdout.decode("utf-8", "replace").strip() if r else ""
        home = lsp.cargo_home()
        tc = os.path.join(lsp.rustup_home(), "toolchains")
        try:
            st = [os.path.join(tc, d) for d in os.listdir(tc)]
        except OSError:
            st = []
        _SYS[k] = (time.time(), [os.path.join(x, "lib", "rustlib", "src") for x in dict.fromkeys([s] + st) if x] + [os.path.join(home, "registry", "src"), os.path.join(home, "git", "checkouts")])
    q = os.path.normcase(os.path.realpath(full))
    ok = any(q.startswith(os.path.normcase(os.path.realpath(b)).rstrip("\\/") + os.sep) for b in _SYS[k][1])
    if not ok or not q.endswith(".rs") or not os.path.isfile(full) or os.path.getsize(full) > 4000000:
        raise ValueError("Rust 표준 라이브러리나 받아 둔 크레이트의 파일이 아니라 열지 않습니다")
    return {"text": _read(full, 4000000).replace("\r\n", "\n"), "name": os.path.basename(full)}
