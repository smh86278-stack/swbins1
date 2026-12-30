# -*- coding: utf-8 -*-
"""D&C 작업대(IDE) 1단계 — 작업 폴더 안의 파일 트리·파일 읽기 (설계 IDE-DESIGN.md).

보안: 메신저 서버는 127.0.0.1 만 받고(Host 검사), 작업대 API 는 화면 토큰(X-Token)과 설정 「작업대」 켜짐일 때만 chat.py 가 부른다.
여기서는 **등록된 작업 폴더(root) 밖은 못 보게** 경로를 실제 경로(realpath)로 풀어 검사하고, .git 안은 숨긴다.
"""
import base64
import datetime
import difflib
import hashlib
import os
import re
import subprocess
import time

import cstool
import gotool
import javatool
import jstool
import lsp
import rusttool
import stancheck
import usagemeter

IS_WIN = os.name == "nt"
_NOWIN = 0x08000000 if IS_WIN else 0
LIST_MAX = 3000                          # 한 폴더에 보여 줄 항목 수
READ_MAX = 2 * 1024 * 1024               # 읽기 한도(바이트) — diff·git 보기·기록 등
OPEN_MAX = 20 * 1024 * 1024              # 편집기로 열기·저장 한도 — PhpStorm 기본(idea.max.content.load.filesize 20MB)과 같게(12-19, 예전 2MB)
BIG_FILE = 2 * 1024 * 1024               # 이보다 크면 「큰 파일」 — 화면이 색칠·언어 서버를 끈다(PhpStorm 은 2.5MB 부터 코드 분석 끔)
HIDE = {".git"}


def _quiet_git():
    """받은 폴더의 .git/config 에 든 「파일 감시 명령」(core.fsmonitor)이, 열어 보기만 해도 돌지 않게 — 이 프로그램이 띄우는 git 모두에."""
    env = os.environ
    n = int(env.get("GIT_CONFIG_COUNT") or 0) if (env.get("GIT_CONFIG_COUNT") or "0").isdigit() else 0
    if any(env.get("GIT_CONFIG_KEY_%d" % i) == "core.fsmonitor" for i in range(n)):
        return
    env["GIT_CONFIG_KEY_%d" % n], env["GIT_CONFIG_VALUE_%d" % n], env["GIT_CONFIG_COUNT"] = "core.fsmonitor", "false", str(n + 1)


_quiet_git()


def _is_git(part):
    """윈도우는 .GIT · .git. · '.git ' · GIT~1 을 모두 .git 으로 연다."""
    p = str(part).rstrip(". ").lower()
    return p in HIDE or re.match(r"^git~\d+$", p) is not None


def _norm(p):
    return os.path.normcase(os.path.realpath(os.path.abspath(str(p))))


def roots(sources):
    """sources: [(이름, 경로, 종류)] → 겹치지 않고 실제로 있는 폴더 [{key, name, path, kind}]. key 는 화면·API 가 쓰는 짧은 id."""
    out, seen = [], set()
    for name, path, kind in sources:
        if not path or not os.path.isdir(path):
            continue
        n = _norm(path)
        if n in seen:
            continue
        seen.add(n)
        # key 는 경로로 만든다 — 작업이 생기고 없어져도 다른 폴더의 key 가 밀리지 않게
        out.append({"key": "r" + hashlib.sha1(n.encode("utf-8")).hexdigest()[:10], "name": str(name or os.path.basename(path.rstrip("\\/")) or path),
                    "path": os.path.abspath(path), "kind": kind})
    return out


def resolve(root_path, rel):
    """root 안의 rel → 실제 절대 경로. root 밖(.. · 링크·정션으로 나감)이거나 .git 안이면 ValueError."""
    rel = str(rel or "").replace("\\", "/").strip("/")
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts) or any(_is_git(p) for p in parts) or (parts and os.path.isabs(rel)) or ":" in rel:
        raise ValueError("작업 폴더 밖은 볼 수 없습니다")
    base = _norm(root_path)
    full = os.path.join(root_path, *parts) if parts else root_path
    real = _norm(full)
    if real != base and not real.startswith(base.rstrip("\\/") + os.sep):
        raise ValueError("작업 폴더 밖은 볼 수 없습니다(링크가 밖을 가리킴)")
    if any(_is_git(p) for p in real[len(base):].replace("\\", "/").split("/")):      # 링크·짧은 이름으로 .git 안에 닿는 것
        raise ValueError("작업 폴더 밖은 볼 수 없습니다")
    return full


_GIT = {}                                  # root → (시각, {상대 경로: 상태})


def git_status(root_path):
    """{상대 경로(/): 'M'·'A'·'D'·'?'·'R'·'U'} — 3초 기억. git 저장소가 아니면 {}."""
    hit = _GIT.get(root_path)
    if hit and time.time() - hit[0] < 3:
        return hit[1]
    st = {}
    try:
        p = subprocess.run(["git", "-C", root_path, "status", "--porcelain=v1", "-z", "--untracked-files=all"],
                           capture_output=True, timeout=20, creationflags=_NOWIN)
        if p.returncode == 0:
            items = p.stdout.decode("utf-8", "replace").split("\0")
            i = 0
            while i < len(items):
                it = items[i]
                if len(it) > 3:
                    x, y, path = it[0], it[1], it[3:]
                    code = "?" if x == "?" else "U" if "U" in (x, y) or x + y in ("AA", "DD") else "D" if "D" in (x, y) else "A" if x == "A" else "R" if x == "R" else "M"
                    st[path] = code
                    if x in "RC":
                        i += 1                     # 이름 바꾸기는 옛 이름이 다음 칸에
                i += 1
            top = subprocess.run(["git", "-C", root_path, "rev-parse", "--show-prefix"], capture_output=True, timeout=10, creationflags=_NOWIN)
            pre = top.stdout.decode("utf-8", "replace").strip() if top.returncode == 0 else ""
            if pre:                                  # 작업 폴더가 저장소 안쪽이면 그 아래만, 앞부분을 뗀다
                st = {k[len(pre):]: v for k, v in st.items() if k.startswith(pre)}
    except (OSError, subprocess.SubprocessError):
        st = {}
    _GIT[root_path] = (time.time(), st)
    return st


def list_dir(root_path, rel=""):
    """폴더 한 단계 → {path, items:[{name, dir, size, mtime, git}], more}. 폴더 먼저, 이름 순. 폴더의 git 은 안에 바뀐 게 있으면 '•'."""
    full = resolve(root_path, rel)
    if not os.path.isdir(full):
        raise ValueError("폴더가 아닙니다")
    rel = str(rel or "").replace("\\", "/").strip("/")
    gs = git_status(root_path)
    items = []
    try:
        with os.scandir(full) as it:
            for e in it:
                if e.name in HIDE:
                    continue
                try:
                    isdir = e.is_dir()
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    continue
                rp = (rel + "/" + e.name) if rel else e.name
                if isdir:
                    pre = rp + "/"
                    g = "•" if any(k.startswith(pre) for k in gs) else ""
                else:
                    g = gs.get(rp, "")
                items.append({"name": e.name, "dir": isdir, "size": 0 if isdir else st.st_size, "mtime": int(st.st_mtime), "git": g})
    except OSError as ex:
        raise ValueError("폴더를 읽지 못했습니다: %s" % ex)
    items.sort(key=lambda x: (not x["dir"], x["name"].lower()))
    return {"path": rel, "items": items[:LIST_MAX], "more": max(0, len(items) - LIST_MAX)}


def read_file(root_path, rel):
    """파일 → {path, text, encoding, size, mtime} · 이진 파일은 {binary: True} · 2MB 넘으면 ValueError.
    한국 회사 소스(PHP 등)는 CP949 가 흔해서 UTF-8 이 아니면 CP949 로 읽어 본다."""
    full = resolve(root_path, rel)
    if not os.path.isfile(full):
        raise ValueError("파일이 아닙니다")
    st = os.stat(full)
    base = {"path": str(rel or "").replace("\\", "/").strip("/"), "size": st.st_size, "mtime": int(st.st_mtime), "mtime_ns": str(st.st_mtime_ns)}
    if st.st_size > OPEN_MAX:
        raise ValueError("파일이 너무 큽니다(%.1fMB — %dMB 까지). 로그라면 「로그 보기」로 여세요" % (st.st_size / 1048576, OPEN_MAX // 1048576))
    with open(full, "rb") as f:
        raw = f.read()
    out = dict(base, **decode(raw))
    if st.st_size > BIG_FILE:
        out["big"] = True
    try:
        ec = editorconfig(root_path, full)
        if ec:
            out["ec"] = ec
    except (OSError, ValueError, re.error):
        pass
    return out


def _ec_rx(pat):
    """EditorConfig 글로브 → 정규식(* · ** · ? · [..] · {a,b} · {1..3})."""
    i, out, n = 0, "", len(pat)
    while i < n:
        c = pat[i]
        if c == "*":
            if pat[i:i + 2] == "**":
                out += ".*"
                i += 2
                continue
            out += "[^/]*"
        elif c == "?":
            out += "[^/]"
        elif c == "[":
            j = pat.find("]", i)
            if j < 0:
                out += "\\["
            else:
                body = pat[i + 1:j]
                out += "[" + ("^" + re.escape(body[1:]) if body[:1] == "!" else re.escape(body)) + "]"
                i = j
        elif c == "{":
            j = pat.find("}", i)
            if j < 0:
                out += "\\{"
            else:
                body = pat[i + 1:j]
                m = re.match(r"^(-?\d+)\.\.(-?\d+)$", body)
                if m:
                    out += "(?:" + "|".join(str(k) for k in range(int(m.group(1)), int(m.group(2)) + 1)) + ")"
                else:
                    out += "(?:" + "|".join(_ec_rx(x) for x in body.split(",")) + ")"
                i = j
        else:
            out += re.escape(c)
        i += 1
    return out


def editorconfig(root_path, full):
    """그 파일에 걸리는 .editorconfig 설정(가까운 것이 이김, root=true 에서 멈춤) — 작업 폴더 안에서만."""
    root_n = os.path.normcase(os.path.realpath(root_path))
    d, chain = os.path.dirname(full), []
    while True:
        p = os.path.join(d, ".editorconfig")
        if os.path.isfile(p):
            with open(p, encoding="utf-8", errors="replace") as f:
                txt = f.read(200000)
            chain.append((d, txt))
            if re.search(r"^\s*root\s*=\s*true\s*$", txt.split("[", 1)[0], re.M | re.I):
                break
        if os.path.normcase(os.path.realpath(d)) == root_n:
            break
        nd = os.path.dirname(d)
        if nd == d:
            break
        d = nd
    res = {}
    for d, txt in reversed(chain):
        rel = os.path.relpath(full, d).replace("\\", "/")
        sec = None
        for ln in txt.splitlines():
            ln = ln.strip()
            if not ln or ln[0] in "#;":
                continue
            m = re.match(r"^\[(.+)\]$", ln)
            if m:
                pat = m.group(1)
                if "/" not in pat:
                    pat = "**/" + pat
                elif pat.startswith("/"):
                    pat = pat[1:]
                sec = re.fullmatch(_ec_rx(pat), rel) or (pat.startswith("**/") and re.fullmatch(_ec_rx(pat[3:]), rel))
                continue
            if sec and "=" in ln:
                k, v = [x.strip().lower() for x in ln.split("=", 1)]
                if k in ("indent_style", "indent_size", "tab_width", "end_of_line", "charset", "trim_trailing_whitespace", "insert_final_newline", "max_line_length"):
                    res[k] = v
    return res


def decode(raw):
    """바이트 → {text, encoding, bom, eol} · 이진이면 {binary: True}."""
    if b"\0" in raw[:8192]:
        return {"binary": True}
    eol = "crlf" if b"\r\n" in raw[:65536] else "lf"
    bom = raw.startswith(b"\xef\xbb\xbf")
    try:
        return {"text": raw.decode("utf-8-sig"), "encoding": "utf-8", "bom": bom, "eol": eol}
    except UnicodeDecodeError:
        pass
    try:
        t = None if bom else raw.decode("cp949")
        if t is not None and not any(_is_utf8(b) for b in raw.split(b"\n") if _HAN.search(b)):
            return {"text": t, "encoding": "cp949", "bom": False, "eol": eol}
    except UnicodeDecodeError:
        pass
    return {"text": "\n".join(t for t, _e, _b in _lines(raw)), "encoding": "utf-8?", "bom": bom, "eol": eol}


_HAN = re.compile(rb"[\xe3-\xed][\x80-\xbf][\x80-\xbf]")      # UTF-8 한글·한자 세 바이트(CP949 에서도 우연히 나온다 — 줄 전체가 읽히는지로 가른다)


def _is_utf8(b):
    try:
        b.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def _lines(raw):
    """한 파일에 UTF-8 과 CP949 가 섞인 것 — 줄마다 가려 읽는다 [(글, ascii·utf-8·cp949·?, 원래 바이트)]. ? 는 어느 쪽으로도 못 읽은 줄."""
    out = []
    for b in (raw[3:] if raw.startswith(b"\xef\xbb\xbf") else raw).split(b"\n"):
        got = {}
        for e in ("ascii", "utf-8", "cp949"):
            try:
                got[e] = b.decode(e)
                if e == "ascii":
                    break
            except UnicodeDecodeError:
                continue
        # CP949 두 바이트가 우연히 UTF-8 로도 읽힐 때가 있다(「치」 → ġ) — 한글·한자가 나와야 UTF-8 로 친다
        e = "ascii" if "ascii" in got else "utf-8" if "utf-8" in got and ("cp949" not in got or re.search(r"[\u3000-\u9fff\uac00-\ud7a3]", got["utf-8"])) else "cp949" if "cp949" in got else "?"
        out.append((got[e] if e != "?" else b.decode("utf-8", "replace"), e, b))
    return out


def _encode_mixed(text, old, bom, eol):
    """섞인 파일의 저장 — 안 고친 줄은 원래 바이트 그대로, 고친 줄은 그 자리의 인코딩으로. 못 읽은 글자(�)가 든 줄은 고치지 않는다."""
    a = _lines(old)
    ta, tb = [t.rstrip("\r") for t, _e, _b in a], text.split("\n")
    out, end = [], b"\r\n" if eol == "crlf" else b"\n"
    i = 0
    while i < min(len(ta), len(tb)) and ta[i] == tb[i]:
        i += 1
    j = 0
    while j < min(len(ta), len(tb)) - i and ta[len(ta) - 1 - j] == tb[len(tb) - 1 - j]:
        j += 1
    ops = [("equal", 0, i, 0, i)] + [(k, p + i, q + i, r + i, s + i) for k, p, q, r, s in difflib.SequenceMatcher(None, ta[i:len(ta) - j], tb[i:len(tb) - j], autojunk=False).get_opcodes()] + [("equal", len(ta) - j, len(ta), len(tb) - j, len(tb))]
    for k, p, q, r, s in ops:
        if k == "equal":
            for n in range(p, q):
                cr = a[n][2].endswith(b"\r") or n == len(a) - 1 and eol == "crlf"
                out.append((a[n][2][:-1] if a[n][2].endswith(b"\r") else a[n][2], b"\r\n" if cr else b"\n"))
            continue
        near = [a[n][1] for n in list(range(p, q)) + list(range(p - 1, -1, -1)) + list(range(q, len(a))) if a[n][1] in ("utf-8", "cp949")]
        for n in range(r, s):
            if "\ufffd" in tb[n]:
                raise ValueError("%d째 줄에 읽지 못한 글자(�)가 있어 저장하면 원래 글자를 잃습니다 — 그 줄은 그대로 두거나 깨진 글자를 지우고 다시 적어 주세요" % (n + 1))
            e = a[p + n - r][1] if p + n - r < q and a[p + n - r][1] in ("utf-8", "cp949") else near[0] if near else "utf-8"
            try:
                out.append((tb[n].encode(e), end))
            except UnicodeEncodeError as x:
                raise ValueError("%d째 줄은 CP949 인데 CP949 로 저장할 수 없는 글자가 있습니다: %r" % (n + 1, tb[n][x.start:x.end]))
    return (b"\xef\xbb\xbf" if bom else b"") + b"".join(b + (z if n < len(out) - 1 else b"") for n, (b, z) in enumerate(out))


def _encode(text, encoding="utf-8", bom=False, eol="lf", old=None):
    """글 → 바이트 — 읽을 때의 인코딩·BOM·줄바꿈 그대로(저장·덩어리 받기가 같이 쓴다). 섞인 파일(utf-8?)은 지금 바이트 old 가 있어야 지킬 수 있다."""
    text = str(text or "").replace("\r\n", "\n")
    if encoding == "utf-8?":
        if old is None:
            raise ValueError("인코딩이 섞인 파일이라 이 일은 할 수 없습니다")
        data = _encode_mixed(text, old, bom, eol)
        if len(data) > OPEN_MAX:
            raise ValueError("%dMB 넘게는 저장하지 않습니다" % (OPEN_MAX // 1048576))
        return data
    if eol == "crlf":
        text = text.replace("\n", "\r\n")
    if encoding == "cp949":
        try:
            data = text.encode("cp949")
        except UnicodeEncodeError as e:
            raise ValueError("CP949 로 저장할 수 없는 글자가 있습니다: %r" % text[e.start:e.end])
    else:
        data = (b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8")
    if len(data) > OPEN_MAX:
        raise ValueError("%dMB 넘게는 저장하지 않습니다" % (OPEN_MAX // 1048576))
    return data


class Conflict(ValueError):
    """읽은 뒤 다른 곳(claude·다른 편집기)에서 파일이 바뀜."""


BACKUP_KEEP = 300


def free_name(rel, taken):
    """이미 있으면 이름-1.확장자, 이름-2.확장자 … (응답 저장 「>> 파일」)"""
    stem, ext = os.path.splitext(rel)
    return next((x for x in [rel] + ["%s-%d%s" % (stem, i, ext) for i in range(1, 1000)] if not taken(x)), None)


def save_bytes(root_path, rel, raw, over=False):
    """바이트 그대로 저장(없는 폴더는 만든다). over 가 아니면 있는 파일을 덮지 않고 번호를 붙인다. {path, size}"""
    rel = str(rel or "").replace("\\", "/").strip("/")
    if not over:
        rel = free_name(rel, lambda x: os.path.lexists(resolve(root_path, x)))
        if not rel:
            raise ValueError("같은 이름의 파일이 너무 많습니다")
    full = resolve(root_path, rel)
    if os.path.isdir(full):
        raise ValueError("폴더가 있는 자리입니다: %s" % rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    if not over:
        with open(full, "xb") as f:
            f.write(raw)
    else:
        tmp = full + ".dnc-save"
        with open(tmp, "wb") as f:
            f.write(raw)
        os.replace(tmp, full)
    return {"path": rel, "size": len(raw)}


def write_file(root_path, rel, text, base_mtime_ns, encoding="utf-8", bom=False, eol="lf", backup_dir="", force=False):
    """저장 — 읽을 때 받은 mtime_ns 와 지금이 다르면 Conflict(force 면 덮어씀). 덮기 전 원래 바이트를 backup_dir 에 남긴다.
    인코딩·BOM·줄바꿈은 읽을 때 것을 그대로 지킨다(CP949 PHP 를 UTF-8 로 바꿔 버리지 않게). 새 파일 만들기는 아직 안 한다."""
    full = resolve(root_path, rel)
    if not os.path.isfile(full):
        raise ValueError("없는 파일입니다(새 파일 만들기는 아직 안 됩니다)")
    st = os.stat(full)
    if not force and str(st.st_mtime_ns) != str(base_mtime_ns or ""):
        raise Conflict("읽은 뒤 다른 곳에서 이 파일이 바뀌었습니다")
    with open(full, "rb") as f:
        old = f.read()
    data = _encode(text, encoding, bom, eol, old)
    if old == data:
        return {"mtime_ns": str(st.st_mtime_ns), "mtime": int(st.st_mtime), "size": st.st_size, "same": True}
    if backup_dir:
        os.makedirs(backup_dir, exist_ok=True)
        name = "%s-%s-%s" % (time.strftime("%Y%m%d-%H%M%S"), _pkey(full), os.path.basename(full))   # Ⓘ2 로컬 기록 — 같은 이름 다른 파일을 가르려고 경로 열쇠
        with open(os.path.join(backup_dir, name), "wb") as f:
            f.write(old)
        _prune(backup_dir)
    tmp = full + ".dnc-save"
    with open(tmp, "wb") as f:
        f.write(data)
    try:
        os.chmod(tmp, os.stat(full).st_mode)
    except OSError:
        pass
    os.replace(tmp, full)
    st = os.stat(full)
    _GIT.pop(root_path, None)
    return {"mtime_ns": str(st.st_mtime_ns), "mtime": int(st.st_mtime), "size": st.st_size}


def create_file(root_path, rel, text=""):
    """Ⓘ9 새 파일 — 이미 있으면 거절, 폴더는 작업 폴더 안에서만 만든다. UTF-8·LF."""
    full = resolve(root_path, rel)
    if os.path.exists(full):
        raise ValueError("이미 있는 파일입니다: %s" % rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "xb") as f:
        f.write(str(text or "").encode("utf-8"))
    st = os.stat(full)
    _GIT.pop(root_path, None)
    return {"mtime_ns": str(st.st_mtime_ns), "mtime": int(st.st_mtime), "size": st.st_size, "created": True}


def _prune(d):
    try:
        fs = sorted((os.path.join(d, x) for x in os.listdir(d)), key=os.path.getmtime)
        for p in fs[:-BACKUP_KEEP]:
            os.remove(p)
    except OSError:
        pass


SKIP = {".git", "node_modules", "__pycache__", ".venv", "venv", ".idea", ".vs", "dist", "build", ".next", "target"}
FIND_MAX = 200
SCAN_MAX = 60000                          # 이만큼 파일을 보면 멈춘다(아주 큰 저장소)
TEXT_FILE_MAX = 1024 * 1024
TIME_MAX = 6.0


def _walk(root_path):
    """(상대 경로, 절대 경로) — SKIP 폴더·링크 폴더는 들어가지 않는다."""
    n = 0
    for d, dirs, files in os.walk(root_path):
        dirs[:] = sorted(x for x in dirs if x not in SKIP and not os.path.islink(os.path.join(d, x)))
        rel_d = os.path.relpath(d, root_path).replace("\\", "/")
        for fn in sorted(files):
            n += 1
            if n > SCAN_MAX:
                return
            yield (fn if rel_d == "." else rel_d + "/" + fn), os.path.join(d, fn)


_GITREPO = {}                              # root → (시각, git 작업 폴더 안인가)
GIT_FIND_TIMEOUT = 30


def _in_git(root_path):
    hit = _GITREPO.get(root_path)
    if hit and time.time() - hit[0] < 60:
        return hit[1]
    try:
        p = subprocess.run(["git", "-C", root_path, "rev-parse", "--is-inside-work-tree"], capture_output=True,
                           timeout=10, creationflags=_NOWIN)
        ok = p.returncode == 0 and p.stdout.strip() == b"true"
    except (OSError, subprocess.SubprocessError):
        ok = False
    _GITREPO[root_path] = (time.time(), ok)
    return ok


def _git_find_names(root_path, q):
    """git ls-files(추적 + 무시 안 된 새 파일) 로 이름 찾기 → find() 와 같은 모양 · git 이 안 되면 None."""
    try:
        p = subprocess.run(["git", "-c", "core.quotepath=off", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                           cwd=root_path, capture_output=True, timeout=GIT_FIND_TIMEOUT, creationflags=_NOWIN)
    except (OSError, subprocess.SubprocessError):
        return None
    if p.returncode != 0:
        return None
    ql, items, seen = q.lower(), [], set()
    for raw in p.stdout.split(b"\0"):
        if not raw:
            continue
        rp = raw.decode("utf-8", "replace")
        if rp in seen or ql not in rp.lower():
            continue
        seen.add(rp)
        items.append({"path": rp, "hit": ql in rp.rsplit("/", 1)[-1].lower()})
    items.sort(key=lambda x: (not x["hit"], len(x["path"])))
    return {"items": items[:FIND_MAX], "more": len(items) > FIND_MAX, "cut": False, "via": "git"}


def _git_find_text(root_path, q, case=False, word=False, regex=False):
    """git grep(여러 갈래·.gitignore 따름·새 파일 포함) 으로 내용 찾기 → find() 와 같은 모양 · git 이 안 되면 None.
    한국 회사 소스는 CP949 가 흔해서 영문이 아닌 글은 UTF-8·CP949 두 모양을 함께 찾는다(-f 패턴 파일)."""
    import tempfile as _tf
    args = ["grep", "-n", "--column", "-I", "-z", "--untracked", "--no-color"]
    if not case:
        args.append("-i")
    if word:
        args.append("-w")
    pats = [q.encode("utf-8")]
    if regex:
        args.append("-P")
    else:
        args.append("-F")
        if not q.isascii():
            try:
                cp = q.encode("cp949")
                if cp not in pats:
                    pats.append(cp)
            except UnicodeEncodeError:
                pass
    fd, pf = _tf.mkstemp(prefix="dnc-find-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(b"\n".join(pats) + b"\n")
        p = subprocess.Popen(["git", "-c", "core.quotepath=off"] + args + ["-f", pf, "--", "."], cwd=root_path,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=_NOWIN)
        items, more, t0, buf = [], False, time.time(), b""
        try:
            while True:
                chunk = p.stdout.read(65536)
                if not chunk:
                    break
                buf += chunk
                *lines, buf = buf.split(b"\n")
                for ln in lines:
                    parts = ln.split(b"\0", 3)
                    if len(parts) < 4:
                        continue
                    path, lno, col, text = parts
                    try:
                        line = text.decode("utf-8")
                    except UnicodeDecodeError:
                        line = text.decode("cp949", "replace")
                    items.append({"path": path.decode("utf-8", "replace"), "line": int(lno), "col": int(col),
                                  "text": line.strip()[:200]})
                    if len(items) >= FIND_MAX:
                        more = True
                        break
                if more or time.time() - t0 > GIT_FIND_TIMEOUT:
                    break
        finally:
            cut = not more and p.poll() is None and time.time() - t0 > GIT_FIND_TIMEOUT
            if p.poll() is None:
                p.kill()
            err = p.stderr.read().decode("utf-8", "replace").strip()
            p.wait()
            p.stdout.close()
            p.stderr.close()
        if p.returncode not in (0, 1) and not items and not more and not cut:
            if regex and err:
                raise ValueError("정규식이 틀렸습니다 — " + err.splitlines()[-1][:200])
            return None                     # git 이 못 함 — 예전 방식으로
        return {"items": items, "more": more, "cut": cut, "via": "git"}
    finally:
        try:
            os.remove(pf)
        except OSError:
            pass


def find(root_path, q, mode="name", case=False, word=False, regex=False):
    """이름 찾기(경로에 q, 이름에 들어 있으면 앞으로) · 내용 찾기(줄마다, 기본은 대소문자 무시) → {items, more, cut}.
    내용 찾기 옵션 — case: 대소문자 구분 · word: 낱말 단위 · regex: 정규식.
    git 저장소면 git ls-files·git grep 으로(빠르고 .gitignore 를 따름), 아니면 폴더를 직접 훑는다.
    (예전엔 늘 직접 훑어, 무시 파일이 많은 저장소에서 6초 끊김 뒤 0건이 나왔다 — 2026-12-19 잼)"""
    q = str(q or "") if regex else str(q or "").strip()
    if len(q.strip()) < (1 if mode == "name" else 2):
        return {"items": [], "more": False}
    if _in_git(root_path):
        r = _git_find_names(root_path, q) if mode == "name" else _git_find_text(root_path, q, case, word, regex)
        if r is not None:
            return r
    if mode != "name" and (case or word or regex):
        return _find_re(root_path, q, case, word, regex)
    ql, t0, items, more, cut = q.lower(), time.time(), [], False, False
    for rp, full in _walk(root_path):
        if time.time() - t0 > TIME_MAX:
            cut = True
            break
        if mode == "name":
            if ql in rp.lower():
                items.append({"path": rp, "hit": ql in rp.rsplit("/", 1)[-1].lower()})
            continue
        try:
            if os.path.getsize(full) > TEXT_FILE_MAX:
                continue
            with open(full, "rb") as f:
                raw = f.read()
        except OSError:
            continue
        if q.isascii() and ql.encode("ascii") not in raw.lower():   # 영문 찾기는 바이트로 먼저 거른다(UTF-8·CP949 모두 ASCII 는 같다)
            continue
        dec = decode(raw)
        if dec.get("binary") or ql not in dec["text"].lower():
            continue
        for i, line in enumerate(dec["text"].splitlines(), 1):
            c = line.lower().find(ql)
            if c >= 0:
                items.append({"path": rp, "line": i, "col": c + 1, "text": line.strip()[:200]})
                if len(items) >= FIND_MAX:
                    break
        if len(items) >= FIND_MAX:
            more = True
            break
    if mode == "name":
        items.sort(key=lambda x: (not x["hit"], len(x["path"])))
        more = more or len(items) > FIND_MAX
        items = items[:FIND_MAX]
    return {"items": items, "more": more, "cut": cut}


SHELF_DIRS, SHELF_FILES, SHELF_STAT = 9, 16, 300
_LIB = {"vendor", "node_modules", "third_party", "bower_components"}
_MEDIA = {"png", "jpg", "jpeg", "gif", "webp", "avif", "ico", "bmp", "svg", "mp3", "ogg", "wav", "m4a", "mp4", "webm", "mov", "woff", "woff2", "ttf", "otf", "zip", "gz", "exe", "dll", "bin", "glb", "pdf", "psd", "map"}


def _dot(p):
    """점으로 시작하는 폴더 안(.playwright-mcp·.venv 처럼 도구가 남긴 것이 많다) — 차례에서 뒤로 보낼 때만 본다."""
    return any(x.startswith(".") for x in p.split("/")[:-1])


def _names(root_path):
    """작업 폴더의 파일 이름 모두(git 이면 무시한 것 빼고) — 상대 경로 목록."""
    if _in_git(root_path):
        try:
            p = subprocess.run(["git", "-c", "core.quotepath=off", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                               cwd=root_path, capture_output=True, timeout=GIT_FIND_TIMEOUT, creationflags=_NOWIN)
            if p.returncode == 0:
                return sorted({x.decode("utf-8", "replace") for x in p.stdout.split(b"\0") if x})
        except (OSError, subprocess.SubprocessError):
            pass
    out, t0 = [], time.time()
    for rp, _full in _walk(root_path):
        out.append(rp)
        if time.time() - t0 > TIME_MAX:
            break
    return out


def shelf(root_path, recent=()):
    """첫 화면 책장(12-25) — {dirs: [{dir, n, files: [{path, size, git}]}], total}. 폴더는 고친 것·최근에 연 것·새 파일·파일 많은 것 순으로(점 폴더는 뒤로) 9개까지(보일 땐 이름 순),
    파일도 같은 차례로 16개까지. 고르지 않은 폴더의 파일은 크기를 재지 않는다(큰 저장소에서도 빠르게)."""
    gs, rec, by = git_status(root_path), set(recent), {}
    for p in _names(root_path):
        if gs.get(p) != "D":
            by.setdefault(p.rpartition("/")[0], []).append(p)
    media = lambda p: p.rpartition(".")[2].lower() in _MEDIA   # noqa: E731 — 그림·소리만 가득한 폴더가 책장을 차지하지 않게 뒤로
    rank = lambda d: (-sum(gs.get(p, "?") != "?" for p in by[d]), -sum(p in rec for p in by[d]), _dot(d + "/"), -sum(p in gs for p in by[d]), not _LIB.isdisjoint(d.split("/")), -sum(not media(p) for p in by[d]), d)   # noqa: E731
    dirs = []
    for d in sorted(sorted(by, key=rank)[:SHELF_DIRS]):
        files = []
        for p in sorted(by[d], key=lambda p: (p not in gs, p not in rec, media(p), p))[:SHELF_STAT]:
            try:
                size = os.stat(os.path.join(root_path, *p.split("/"))).st_size
            except OSError:
                continue
            files.append({"path": p, "size": size, "git": gs.get(p, "")})
        files.sort(key=lambda f: (not f["git"], f["path"] not in rec, media(f["path"]), -f["size"], f["path"]))
        if files:
            dirs.append({"dir": d or os.path.basename(root_path.rstrip("\\/")), "n": len(by[d]), "files": files[:SHELF_FILES]})
    return {"dirs": dirs, "total": len(by)}


def _find_re(root_path, q, case, word, regex):
    """옵션이 붙은 내용 찾기 — 정규식 하나로 줄마다 본다(정규식이 틀리면 ValueError → 400)."""
    pat = q if regex else re.escape(q)
    if word:
        pat = r"\b(?:" + pat + r")\b"
    try:
        rx = re.compile(pat, 0 if case else re.IGNORECASE)
    except re.error as e:
        raise ValueError("정규식이 틀렸습니다 — " + str(e))
    t0, items, more, cut = time.time(), [], False, False
    for rp, full in _walk(root_path):
        if time.time() - t0 > TIME_MAX:
            cut = True
            break
        try:
            if os.path.getsize(full) > TEXT_FILE_MAX:
                continue
            with open(full, "rb") as f:
                raw = f.read()
        except OSError:
            continue
        dec = decode(raw)
        if dec.get("binary") or not rx.search(dec["text"]):
            continue
        for i, line in enumerate(dec["text"].splitlines(), 1):
            m = rx.search(line)
            if m and m.end() > m.start():
                items.append({"path": rp, "line": i, "col": m.start() + 1, "text": line.strip()[:200]})
                if len(items) >= FIND_MAX:
                    break
        if len(items) >= FIND_MAX:
            more = True
            break
    return {"items": items, "more": more, "cut": cut}


def changes(root_path):
    """바뀐 파일 [{path, git}] — git 저장소가 아니면 []."""
    _GIT.pop(root_path, None)
    return [{"path": p, "git": g} for p, g in sorted(git_status(root_path).items())]


def _g(root_path, *args, timeout=30):
    try:
        p = subprocess.run(["git", "-C", root_path, *args], capture_output=True, timeout=timeout, creationflags=_NOWIN)
    except (OSError, subprocess.SubprocessError) as e:
        return 1, "", str(e)
    return p.returncode, p.stdout.decode("utf-8", "replace").strip(), p.stderr.decode("utf-8", "replace").strip()


BUSY = (("rebase-merge", "rebase", "리베이스"), ("rebase-apply", "rebase", "리베이스"), ("MERGE_HEAD", "merge", "합치기"), ("CHERRY_PICK_HEAD", "cherry-pick", "체리픽"), ("REVERT_HEAD", "revert", "되돌리기"))


def git_busy(root_path):
    """도중인 일 → {kind, name} 또는 None."""
    c, d, _ = _g(root_path, "rev-parse", "--absolute-git-dir")
    return next(({"kind": k, "name": n} for f, k, n in BUSY if os.path.exists(os.path.join(d, f))), None) if c == 0 and d else None


def git_info(root_path):
    """왼쪽 목록·커밋 창용 — {git, branch, upstream, ahead, behind, dirty, files[:50]} · git 저장소가 아니면 {git: False}."""
    code, br, _ = _g(root_path, "rev-parse", "--abbrev-ref", "HEAD")
    if code != 0:
        return {"git": False}
    _c, up, _ = _g(root_path, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    ahead = behind = 0
    if _c == 0 and up:
        c2, lr, _ = _g(root_path, "rev-list", "--left-right", "--count", "HEAD...@{u}")
        if c2 == 0 and len(lr.split()) == 2:
            ahead, behind = (int(x) for x in lr.split())
    else:
        up = ""
    _GIT.pop(root_path, None)
    st = git_status(root_path)
    return {"git": True, "branch": br, "upstream": up, "ahead": ahead, "behind": behind, "dirty": len(st), "busy": git_busy(root_path), "conflicts": sum(g == "U" for g in st.values()),
            "files": [{"path": p, "git": g} for p, g in sorted(st.items(), key=lambda x: (x[1] == "?", _dot(x[0]), x[0]))[:50]]}


def git_commit(root_path, message):
    """바뀐 것 전부 add -A → commit. 골라 커밋(commitpick.py)이 합치기·리베이스 도중에만 부른다."""
    message = str(message or "").strip()
    if not message:
        raise ValueError("커밋 메시지를 적어 주세요")
    import ideplus                                                       # 12-19 충돌 표시가 남은 파일은 add -A 로 「해결」 되어 버린다 — 먼저 막는다
    bad = ideplus.marked(root_path, list(git_status(root_path)))
    if bad:
        raise ValueError("충돌 표시(<<<<<<< … >>>>>>>)가 남은 파일이 있어 커밋을 막았습니다 — 3단 병합으로 먼저 푸세요: " + ", ".join(bad[:5]))
    code, _o, err = _g(root_path, "add", "-A", timeout=300)
    if code != 0:
        raise ValueError("git add 실패: %s" % err[-300:])
    if _g(root_path, "diff", "--cached", "--quiet")[0] == 0:
        raise ValueError("커밋할 바뀐 것이 없습니다")
    code, out, err = _g(root_path, "commit", "-m", message, timeout=300)   # 훅은 그대로 돈다(--no-verify 안 씀)
    _GIT.pop(root_path, None)
    if code != 0:
        raise ValueError("커밋하지 못했습니다: %s" % (err or out)[-400:])
    _c, head, _ = _g(root_path, "rev-parse", "--short", "HEAD")
    return {"ok": True, "commit": head}


def git_push(root_path):
    """지금 브랜치를 올린다 — upstream 이 있으면 거기로, 없으면 origin 에 같은 이름으로(-u). pre-push 훅은 그대로 돈다."""
    code, br, _ = _g(root_path, "rev-parse", "--abbrev-ref", "HEAD")
    if code != 0 or not br or br == "HEAD":
        raise ValueError("브랜치가 아닌 상태(HEAD 분리)라 올릴 수 없습니다")
    c_up, up, _ = _g(root_path, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    args = ["push"] if c_up == 0 and up else ["push", "-u", "origin", br]
    mr = _g(root_path, "config", "--get", "branch.%s.dncmr" % br)[1].strip().split(" ", 1)      # 12-16 GitLab MR 로 연 폴더 — 그 MR 의 브랜치로 올린다
    if len(mr) == 2:
        args, up = ["push", mr[0], "HEAD:refs/heads/" + mr[1]], "%s/%s" % tuple(mr)
    code, out, err = _g(root_path, *args, timeout=600)
    if code != 0:
        raise ValueError("올리지 못했습니다: %s" % (err or out)[-500:])
    return {"ok": True, "branch": br, "to": up or "origin/" + br, "log": (err or out)[-300:]}


def _show(root_path, spec):
    try:
        p = subprocess.run(["git", "-C", root_path, "show", spec], capture_output=True, timeout=20, creationflags=_NOWIN)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout if p.returncode == 0 else None


def head_text(root_path, rel):
    """diff 왼쪽 — 「받은 것」(git index, ⓒ 덩어리 받기가 여기에 올린다)이 있으면 그것, 없으면 HEAD.
    → {text, encoding, bom, eol, new, staged} · 이진이면 {binary}. 새 파일(어디에도 없음)은 new.
    staged = index 가 HEAD 와 다름(받은 덩어리가 있음)."""
    resolve(root_path, rel)                              # 밖·.git 막기
    rel = str(rel or "").replace("\\", "/").strip("/")
    head = _show(root_path, "HEAD:./" + rel)
    raw = _show(root_path, ":./" + rel)
    if raw is None:
        raw = head
    if raw is None:
        return {"text": "", "new": True, "staged": False}
    if len(raw) > READ_MAX:
        raise ValueError("원래 파일이 너무 큽니다(2MB 까지)")
    return dict(decode(raw), new=False, staged=raw != head)


def stage_text(root_path, rel, text, encoding="utf-8", bom=False, eol="lf"):
    """ⓒ 덩어리 받기 — 화면이 「왼쪽 + 받은 덩어리」로 만든 글을 그 파일의 git index 에 올린다(작업 파일은 안 건드림).
    인코딩·BOM·줄바꿈은 왼쪽(index/HEAD)을 읽을 때 것 그대로. 새 파일이면 index 에 더한다."""
    full = resolve(root_path, rel)
    rel = str(rel or "").replace("\\", "/").strip("/")
    if _g(root_path, "rev-parse", "--git-dir")[0] != 0:
        raise ValueError("git 저장소가 아니라 받기를 할 수 없습니다")
    data = _encode(text, encoding, bom, eol)
    try:
        p = subprocess.run(["git", "-C", root_path, "hash-object", "-w", "--no-filters", "--stdin"], input=data,
                           capture_output=True, timeout=30, creationflags=_NOWIN)
    except (OSError, subprocess.SubprocessError) as e:
        raise ValueError("git hash-object 실패: %s" % e)
    sha = p.stdout.decode("ascii", "replace").strip()
    if p.returncode != 0 or len(sha) < 40:
        raise ValueError("git hash-object 실패: %s" % p.stderr.decode("utf-8", "replace")[-300:])
    _c, ls, _ = _g(root_path, "ls-files", "-s", "--", rel)
    pre = _g(root_path, "rev-parse", "--show-prefix")[1]            # --cacheinfo 는 저장소 맨 위부터의 경로를 받는다
    mode = ls.split()[0] if ls else ("100755" if not IS_WIN and os.access(full, os.X_OK) else "100644")
    code, _o, err = _g(root_path, "update-index", "--add", "--cacheinfo", "%s,%s,%s" % (mode, sha, pre + rel))
    _GIT.pop(root_path, None)
    if code != 0:
        raise ValueError("받기 실패: %s" % err[-300:])
    return {"ok": True}


def unstage(root_path, rel):
    """받은 덩어리 모두 되돌리기 — 그 파일의 index 를 HEAD 로(git reset -- 파일). 작업 파일은 그대로."""
    resolve(root_path, rel)
    rel = str(rel or "").replace("\\", "/").strip("/")
    code, _o, err = _g(root_path, "reset", "-q", "--", rel)
    _GIT.pop(root_path, None)
    if code != 0:
        raise ValueError("되돌리기 실패: %s" % err[-300:])
    return {"ok": True}


"""Ⓘ2 git — 줄 이력(blame)·로그·커밋 파일·그 판의 파일·브랜치·stash·충돌 해결 표시·로컬 기록.
읽기는 모두 git 명령의 출력만 옮기고, 바꾸는 것(switch·stash·add)은 화면의 확인 창 뒤 git_act 하나로만 한다."""
_SEP = "\x1f"
_SHA = re.compile(r"^[0-9a-fA-F]{4,40}$")
_REF = re.compile(r"^(?!-)[\w./@{}^~\-]{1,200}$")


def _rel(root_path, rel):
    resolve(root_path, rel)                              # 밖·.git 막기
    return str(rel or "").replace("\\", "/").strip("/")


def _pkey(full):
    return hashlib.sha1(_norm(full).encode("utf-8", "replace")).hexdigest()[:8]


def git_blame(root_path, rel, text=None, encoding="utf-8", bom=False, eol="lf"):
    """줄마다 마지막으로 고친 커밋 → {lines: [커밋 번호(commits 의 자리) 또는 -1(아직 커밋 안 함)], commits: [{sha, a, t, s}]}.
    text 가 오면 편집기의 지금 글(저장 전이어도)로 본다(git blame --contents -)."""
    rel = _rel(root_path, rel)
    if _g(root_path, "rev-parse", "--git-dir")[0] != 0:
        raise ValueError("git 저장소가 아닙니다")
    old = None
    if text is not None and encoding == "utf-8?":
        with open(resolve(root_path, rel), "rb") as f:
            old = f.read()
    args = ["git", "-C", root_path, "blame", "--porcelain"] + (["--contents", "-"] if text is not None else []) + ["--", rel]
    try:
        p = subprocess.run(args, input=_encode(text, encoding, bom, eol, old) if text is not None else None,
                           capture_output=True, timeout=60, creationflags=_NOWIN)
    except (OSError, subprocess.SubprocessError) as e:
        raise ValueError("git blame 실패: %s" % e)
    if p.returncode != 0:
        err = p.stderr.decode("utf-8", "replace")
        raise ValueError("아직 커밋된 적 없는 파일입니다" if "no such path" in err or "no such ref" in err else "git blame 실패: %s" % err[-300:])
    commits, idx, lines, cur = [], {}, [], None
    for raw in p.stdout.split(b"\n"):
        if raw.startswith(b"\t"):
            if cur is not None:
                lines.append(cur)
            continue
        s = raw.decode("utf-8", "replace")
        parts = s.split(" ")
        if len(parts) >= 3 and len(parts[0]) == 40 and _SHA.match(parts[0]):
            sha = parts[0]
            if set(sha) == {"0"}:
                cur = -1
            else:
                if sha not in idx:
                    idx[sha] = len(commits)
                    commits.append({"sha": sha, "a": "", "t": 0, "s": ""})
                cur = idx[sha]
            continue
        if cur is None or cur < 0:
            continue
        c = commits[cur]
        if s.startswith("author ") and not c["a"]:
            c["a"] = s[7:]
        elif s.startswith("author-time "):
            c["t"] = int(s[12:] or 0)
        elif s.startswith("summary "):
            c["s"] = s[8:]
    return {"lines": lines, "commits": commits}


def git_log(root_path, path="", skip=0, all_refs=False, n=200):
    """커밋 목록(그래프 줄 포함) → {rows: [{g: 그래프 글자, sha, a, t, refs, s} 또는 {g}(그래프만)], more}.
    path 가 있으면 그 파일 이력(이름이 바뀐 것까지 --follow, 그래프 없음)."""
    if _g(root_path, "rev-parse", "--git-dir")[0] != 0:
        raise ValueError("git 저장소가 아닙니다")
    fmt = "--format=\x02%H" + _SEP + "%an" + _SEP + "%at" + _SEP + "%D" + _SEP + "%s"   # \x02 = 줄 머리(파이썬 strip 은 \x1f 를 공백으로 본다)
    args = ["log", fmt, "--skip=%d" % max(0, int(skip or 0)), "-n", str(n + 1)]
    if path:
        args += ["--follow", "--", _rel(root_path, path)]
    else:
        args = ["log", "--graph", "--date-order"] + (["--all"] if all_refs else []) + args[1:]
    code, out, err = _g(root_path, *args, timeout=60)
    if code != 0:
        if "does not have any commits" in err:
            return {"rows": [], "more": False}
        raise ValueError("git log 실패: %s" % err[-300:])
    rows, cnt = [], 0
    for line in out.split("\n"):
        if "\x02" not in line:
            if line.strip():
                rows.append({"g": line.rstrip()})
            continue
        g, rest = line.split("\x02", 1)
        sha, a, t, refs, s = (rest.split(_SEP, 4) + [""] * 5)[:5]
        cnt += 1
        if cnt > n:
            break
        rows.append({"g": g.rstrip(), "sha": sha, "a": a, "t": int(t or 0), "refs": refs, "s": s})
    return {"rows": rows, "more": cnt > n}


REWORK_REVERT = re.compile(r"(?i)^(revert\b|되돌림|원복)|(되돌림|원복|되돌렸\w*|되돌린다)\s*$")
REWORK_FIX = re.compile(r"(?i)\b(hot ?fix(es|ed)?|bug ?fix(es|ed)?|fix(es|ed)?)\b|고침|고쳤|버그|핫픽스|오류 수정|장애")


def rework_kind(subj):
    """커밋 제목 → 'revert' | 'fix' | ''. 기능 설명에 「되돌리기」「고침」이 섞이는 일이 많아 제목의 첫 마디
    (— · ( · : 앞)만 본다. 「되돌림: …」「Revert "…"」처럼 그 낱말로 시작하면 제목 전체를 본다."""
    s = str(subj or "").strip()
    if re.search(r"(?i)reverts commit [0-9a-f]{7}", s):
        return "revert"
    head = s if re.match(r"(?i)(revert|되돌림|원복|fix|hotfix|bugfix)\b\s*:?", s) else re.split(r" — | - |\(|: ", s, 1)[0].strip()
    if REWORK_REVERT.search(head) or re.match(r"(?i)(revert\b|되돌림|원복)", s):
        return "revert"
    return "fix" if REWORK_FIX.search(head) else ""


def git_rework(root_path, months=6, today=None):
    """달마다 커밋 수·되돌린 커밋·고친 커밋 — DORA 의 변경 실패율·재작업률(dora.dev/guides/dora-metrics)을 커밋 메시지로 어림한 것.
    병합 커밋은 뺀다. 가르기는 rework_kind(되돌림이 먼저 — 되돌림 커밋은 고침으로 다시 세지 않는다). → {months: [{m, n, revert, fix}], since}
    DORA 는 이 수를 목표로 삼지 말라고 한다 — 화면도 「추이 보기」로만 보여 준다."""
    if _g(root_path, "rev-parse", "--git-dir")[0] != 0:
        raise ValueError("git 저장소가 아닙니다")
    months = max(1, min(int(months or 6), 24))
    d = today or datetime.date.today()
    y, m = d.year, d.month - (months - 1)
    while m < 1:
        y, m = y - 1, m + 12
    since = datetime.date(y, m, 1)
    keys = []
    for i in range(months):
        mm = m + i
        keys.append("%04d-%02d" % (y + (mm - 1) // 12, (mm - 1) % 12 + 1))
    box = {k: {"m": k, "n": 0, "revert": 0, "fix": 0} for k in keys}
    # --since 는 날짜가 거꾸로 된 커밋(리베이스·체리픽)을 만나면 일찍 멈춘다 — 최근 2만 개를 받아 여기서 거른다(커밋한 날 기준)
    code, out, err = _g(root_path, "log", "--no-merges", "-n", "20000", "--format=%ct" + _SEP + "%s", timeout=60)
    if code != 0:
        if "does not have any commits" in err:
            return {"months": [box[k] for k in keys], "since": since.isoformat()}
        raise ValueError("git log 실패: %s" % err[-300:])
    for line in out.split("\n"):
        if _SEP not in line:
            continue
        t, subj = line.split(_SEP, 1)
        try:
            k = datetime.date.fromtimestamp(int(t)).strftime("%Y-%m")
        except (ValueError, OSError):
            continue
        if k not in box:
            continue
        b = box[k]
        b["n"] += 1
        kind = rework_kind(subj)
        if kind:
            b[kind] += 1
    return {"months": [box[k] for k in keys], "since": since.isoformat()}


def git_commit_info(root_path, sha):
    """커밋 하나 → {sha, a, e, t, msg, parent, files: [{path, st, old}]} — 파일은 첫 부모와 비교(작업 폴더 아래만)."""
    if not _SHA.match(str(sha or "")):
        raise ValueError("커밋 번호가 이상합니다")
    code, out, err = _g(root_path, "show", "-s", "--format=%H%x1f%an%x1f%ae%x1f%at%x1f%P%x1f%B", sha)
    if code != 0:
        raise ValueError("커밋을 찾지 못했습니다: %s" % err[-200:])
    full, a, e, t, par, msg = (out.split(_SEP, 5) + [""] * 6)[:6]
    code, names, err = _g(root_path, "diff-tree", "-r", "-M", "--root", "--no-commit-id", "--name-status", "--relative", "-m", "--first-parent", full)
    files = []
    for ln in names.split("\n"):
        bits = ln.split("\t")
        if len(bits) >= 2:
            st = bits[0][:1]
            files.append({"st": st, "path": bits[-1], "old": bits[1] if st in "RC" and len(bits) > 2 else ""})
    return {"sha": full, "a": a, "e": e, "t": int(t or 0), "msg": msg.strip(), "parent": (par.split() or [""])[0], "files": files[:500]}


def git_file_at(root_path, rev, rel):
    """그 판(커밋)의 파일 → decode 결과 · 그 판에 없으면 {missing: True}."""
    rel = _rel(root_path, rel)
    if not _REF.match(str(rev or "")):
        raise ValueError("판 이름이 이상합니다")
    raw = _show(root_path, "%s:./%s" % (rev, rel))
    if raw is None:
        return {"text": "", "missing": True}
    if len(raw) > READ_MAX:
        raise ValueError("파일이 너무 큽니다(2MB 까지)")
    return decode(raw)


def git_refs(root_path):
    """브랜치·stash → {branch, local: [{name, up, t, cur}], remote: [{name, t}], stash: [{ref, s, t, sha}]}."""
    code, br, _ = _g(root_path, "rev-parse", "--abbrev-ref", "HEAD")
    if code != 0:
        raise ValueError("git 저장소가 아닙니다")
    _c, out, _ = _g(root_path, "for-each-ref", "--sort=-committerdate",
                    "--format=%(refname)%1f%(HEAD)%1f%(upstream:short)%1f%(committerdate:unix)", "refs/heads", "refs/remotes")
    local, remote = [], []
    for ln in out.split("\n"):
        ref, head, up, t = (ln.split(_SEP) + [""] * 4)[:4]
        if ref.startswith("refs/heads/"):
            local.append({"name": ref[11:], "cur": head == "*", "up": up, "t": int(t or 0)})
        elif ref.startswith("refs/remotes/") and not ref.endswith("/HEAD"):
            remote.append({"name": ref[13:], "t": int(t or 0)})
    _c, out, _ = _g(root_path, "stash", "list", "--format=%gd%x1f%gs%x1f%at%x1f%H")
    stash = []
    for ln in out.split("\n"):
        ref, s, t, h = (ln.split(_SEP) + [""] * 4)[:4]
        if ref:
            stash.append({"ref": ref, "s": s, "t": int(t or 0), "sha": h})
    return {"branch": br, "local": local[:200], "remote": remote[:300], "stash": stash[:100]}


def _stash_msg(data):
    return re.sub(r"\s+", " ", str(data.get("message") or "")).strip()[:200]


def git_act(root_path, act, data):
    """바꾸기 — {act: switch(name)·branch(name)·stash(message)·unstash(ref, keep, sha)·stashdrop(ref, sha)·stashname(ref, sha, message)·stashstore(sha, message)·resolve(path)
    ·merge(name)·rebase(name)·pull·continue·abort·take(path, side)}. 충돌이 나면 오류가 아니라 {conflict: [경로]} — 화면이 3단 병합을 연다.
    sha 를 주면 그 번호가 아직 그 stash 인지 보고 한다(번호는 넣고 뺄 때마다 밀린다). stashstore 는 지운 것 되살리기."""
    def ref_ok(x, what):
        x = str(x or "").strip()
        if not _REF.match(x) or ".." in x:
            raise ValueError("%s 이름이 이상합니다" % what)
        return x
    if act == "switch":
        name = ref_ok(data.get("name"), "브랜치")
        code, out, err = _g(root_path, "switch", name, timeout=120)
        if code != 0 and data.get("remote"):            # origin/x → 같은 이름 로컬 브랜치를 만들어 따라가기
            local = name.split("/", 1)[-1]
            code, out, err = _g(root_path, "switch", "-c", ref_ok(local, "브랜치"), "--track", name, timeout=120)
    elif act == "branch":
        code, out, err = _g(root_path, "switch", "-c", ref_ok(data.get("name"), "브랜치"), timeout=120)
    elif act == "stash":
        msg = re.sub(r"\s+", " ", str(data.get("message") or "")).strip()[:120]
        code, out, err = _g(root_path, "stash", "push", "-u", *(["-m", msg] if msg else []), timeout=120)
        if code == 0 and "No local changes" in out:
            raise ValueError("넣어 둘 바뀐 것이 없습니다")
    elif act == "stashstore":
        sha = str(data.get("sha") or "")
        if not re.match(r"^[0-9a-f]{40,64}$", sha) or _g(root_path, "rev-parse", "--verify", "-q", sha + "^2")[0] != 0:
            raise ValueError("되살릴 stash 를 찾지 못했습니다")
        code, out, err = _g(root_path, "stash", "store", "-m", _stash_msg(data) or "stash", sha, timeout=60)
    elif act in ("unstash", "stashdrop", "stashname"):
        ref, sha = str(data.get("ref") or ""), str(data.get("sha") or "")
        if not re.match(r"^stash@\{\d+\}$", ref):
            raise ValueError("stash 이름이 이상합니다")
        now = _g(root_path, "rev-parse", "--verify", "-q", ref)[1].strip()
        if (sha or act == "stashname") and now != sha:
            raise ValueError("그 사이 stash 목록이 바뀌었습니다 — 목록을 다시 열어 주세요")
        msg = _stash_msg(data)
        if act == "stashname" and not msg:
            raise ValueError("이름을 적어 주세요")
        args = ["stash", "apply" if data.get("keep") else "pop", ref] if act == "unstash" else ["stash", "drop", ref]
        code, out, err = _g(root_path, *args, timeout=120)
        if act == "stashname" and code == 0:                # git 에는 이름만 바꾸는 명령이 없다 — 빼고 같은 것을 새 이름으로 다시 넣는다(맨 위로 간다)
            code, out, err = _g(root_path, "stash", "store", "-m", msg, sha, timeout=60)
            if code != 0:
                raise ValueError("이름을 바꾸지 못했습니다. 넣어 둔 것은 git stash store %s 로 되살릴 수 있습니다: %s" % (sha, err[-300:]))
    elif act in ("merge", "rebase", "pull"):
        busy = git_busy(root_path)
        if busy:
            raise ValueError("%s 도중입니다 — 먼저 이어 하거나 그만두세요" % busy["name"])
        if act == "pull":
            how = [] if _g(root_path, "config", "pull.rebase")[1] or _g(root_path, "config", "pull.ff")[1] else ["--no-rebase"]
            code, out, err = _g(root_path, "pull", "--no-edit", *how, timeout=300)
        else:
            code, out, err = _g(root_path, act, *(["--no-edit"] if act == "merge" else []), ref_ok(data.get("name"), "브랜치"), timeout=300)
    elif act in ("continue", "abort"):
        busy = git_busy(root_path)
        if not busy:
            raise ValueError("합치거나 리베이스하는 중이 아닙니다")
        if act == "continue" and busy["kind"] == "merge":
            raise ValueError("합치기는 커밋하면 끝납니다")
        code, out, err = _g(root_path, "-c", "core.editor=true", busy["kind"], "--" + act, timeout=300)
        if code != 0 and act == "continue" and git_busy(root_path) and _g(root_path, "diff", "--quiet", "HEAD")[0] == 0:
            code, out, err = _g(root_path, "-c", "core.editor=true", busy["kind"], "--skip", timeout=300)     # 풀고 나니 바뀐 것이 없는 커밋 — 넘어간다
    elif act == "take":                                     # 한쪽이 지웠거나 이진 파일인 충돌 — 한쪽을 통째로
        rel, side = _rel(root_path, data.get("path")), data.get("side")
        if side not in ("ours", "theirs"):
            raise ValueError("어느 쪽인지 골라 주세요")
        stages = {x.split()[2] for x in _g(root_path, "ls-files", "-u", "--", rel)[1].split("\n") if len(x.split()) > 2}
        if not stages:
            raise ValueError("이미 풀린 파일입니다")
        if ("2" if side == "ours" else "3") in stages:
            code, out, err = _g(root_path, "checkout", "--" + side, "--", rel, timeout=60)
            if code == 0:
                code, out, err = _g(root_path, "add", "--", rel, timeout=60)
        else:
            code, out, err = _g(root_path, "rm", "-q", "-f", "--", rel, timeout=60)
    elif act == "resolve":
        code, out, err = _g(root_path, "add", "--", _rel(root_path, data.get("path")), timeout=60)
    else:
        raise ValueError("모르는 요청입니다")
    _GIT.pop(root_path, None)
    if act in ("merge", "rebase", "pull", "continue", "unstash"):
        bad = [p for p, g in git_status(root_path).items() if g == "U"]
        _GIT.pop(root_path, None)
        if bad and code != 0:
            return {"ok": True, "conflict": sorted(bad), "log": (out or err)[-300:]}
    if code != 0:
        raise ValueError((err or out)[-500:] or "git 이 거절했습니다")
    return {"ok": True, "log": (out or err)[-300:]}


def local_history(backup_dir, root_path, rel):
    """저장할 때 남긴 원본(ide-backup)에서 그 파일 것 → [{name, t, size, old}] 새것부터. old = 경로 열쇠 없는 옛 이름(이름만 같은 다른 파일일 수 있음)."""
    full = resolve(root_path, rel)
    key, base, out = _pkey(full), os.path.basename(full), []
    try:
        names = os.listdir(backup_dir)
    except OSError:
        return []
    for n in names:
        m = re.match(r"^(\d{8})-(\d{6})-(?:([0-9a-f]{8})-)?(.+)$", n)
        if not m or m.group(4) != base or (m.group(3) and m.group(3) != key):
            continue
        p = os.path.join(backup_dir, n)
        try:
            st = os.stat(p)
        except OSError:
            continue
        t = time.mktime(time.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S"))
        out.append({"name": n, "t": int(t), "size": st.st_size, "old": not m.group(3)})
    return sorted(out, key=lambda x: x["t"], reverse=True)[:100]


def local_read(backup_dir, name):
    name = str(name or "")
    if not re.match(r"^\d{8}-\d{6}-[^\\/]+$", name) or ".." in name:
        raise ValueError("기록 이름이 이상합니다")
    p = os.path.join(backup_dir, name)
    if not os.path.isfile(p):
        raise ValueError("그 기록이 없습니다(300개가 넘으면 오래된 것부터 지웁니다)")
    with open(p, "rb") as f:
        raw = f.read(READ_MAX + 1)
    if len(raw) > READ_MAX:
        raise ValueError("파일이 너무 큽니다(2MB 까지)")
    return decode(raw)


"""Ⓘ3 실행 — 실행 구성 추천 · 테스트(pytest·unittest·phpunit → 나무) · .http 요청 · 그림 미리 보기.
테스트·요청은 작업대 API(127.0.0.1·토큰·작업대 켜짐)로만 — 터미널과 같은 무게라 따로 더 막지 않는다."""
import json
import shutil
import tempfile
import threading
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET


def _py():
    return shutil.which("python") or shutil.which("py") or "python"


def run_hints(root_path):
    """실행 구성 추천 → [{name, cmd, kind}] — package.json·composer.json scripts, 테스트 도구."""
    out = []
    pj = os.path.join(root_path, "package.json")
    try:
        with open(pj, encoding="utf-8") as f:
            for k in (json.load(f).get("scripts") or {}):
                out.append({"name": "npm run " + k, "cmd": "npm run " + k, "kind": "npm"})
    except (OSError, ValueError, AttributeError):
        pass
    cj = os.path.join(root_path, "composer.json")
    try:
        with open(cj, encoding="utf-8") as f:
            for k in (json.load(f).get("scripts") or {}):
                out.append({"name": "composer run " + k, "cmd": "composer run-script " + k, "kind": "composer"})
    except (OSError, ValueError, AttributeError):
        pass
    out += [{"name": c, "cmd": c, "kind": "go"} for c in gotool.hints(root_path)] + [{"name": c, "cmd": c, "kind": "rust"} for c in rusttool.hints(root_path)] + [{"name": c, "cmd": c, "kind": "java"} for c in javatool.hints(root_path)] + [{"name": c, "cmd": c, "kind": "dotnet"} for c in cstool.hints(root_path)]
    for kind in test_kinds(root_path):
        out.append({"name": "테스트 — " + kind, "cmd": "", "kind": "test:" + kind})
    return out[:60]


def test_kinds(root_path):
    """이 폴더에서 돌릴 만한 테스트 도구 — 있는 것부터."""
    ks = []
    has = lambda *ps: any(os.path.exists(os.path.join(root_path, p)) for p in ps)   # noqa: E731
    if has("phpunit.xml", "phpunit.xml.dist") or has(os.path.join("vendor", "bin", "phpunit")):
        ks.append("phpunit")
    if has("pytest.ini", "conftest.py", "tox.ini") or _has_text(os.path.join(root_path, "pyproject.toml"), "[tool.pytest") \
            or _has_text(os.path.join(root_path, "setup.cfg"), "[tool:pytest"):
        ks.append("pytest")
    if has("tests", "test") and "pytest" not in ks:
        ks += ["unittest", "pytest"] if shutil.which("pytest") else ["unittest"]
    js = jstool.kinds(root_path) + (["go"] if gotool.has(root_path) else []) + (["cargo"] if rusttool.has(root_path) else []) + javatool.kinds(root_path) + (["dotnet"] if cstool.has(root_path) else [])
    return js + ks if js and ks[:1] == ["unittest"] else ks + js               # tests 폴더만 보고 고른 unittest 보다 깔린 Vitest·Jest 와 Go·Rust·Java·C# 이 먼저


def _has_text(p, s):
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            return s in f.read(200000)
    except OSError:
        return False


# 12-23 unittest 돌리개 — -v 글을 읽어 나무로 만들면 시험이 무엇을 출력하기만 해도 결과가 섞여 빠졌다. 결과를 줄마다 JSON 으로 따로 남긴다.
# 디버그도 이것으로(시험 하나만). 파이썬 3.6 부터 돌게 — 작업 폴더의 파이썬이 옛것일 수 있다
UTRUN = r"""# D&C 작업대가 만든 파일 - unittest 를 돌리고 결과를 JSON 줄로 남긴다 (지워도 됩니다)
import io, json, os, sys, time, unittest
root = os.getcwd()
out, dirs, names = sys.argv[1], [], []
for a in sys.argv[2:]:
    if a.startswith('--path='):
        dirs.append(a[7:])
    elif a.startswith('@'):
        with io.open(a[1:], encoding='utf-8') as f:
            for x in f.read().split('\n'):
                if x.startswith('--path='):
                    dirs.append(x[7:])
                elif x:
                    names.append(x)
    else:
        names.append(a)
sys.path[0:1] = [root] + [d for d in dirs if d != root]
sys.argv = ['python -m unittest'] + names


def src(test):
    f, line = '', 0
    try:
        fn = getattr(type(test), test._testMethodName)
        while hasattr(fn, '__wrapped__'):
            fn = fn.__wrapped__
        f = sys.modules[type(test).__module__].__file__ or ''
        line = fn.__code__.co_firstlineno
        if os.path.normcase(os.path.abspath(fn.__code__.co_filename)) != os.path.normcase(os.path.abspath(f)):
            line = 0
    except Exception:
        pass
    return os.path.abspath(f) if f else '', line


class Result(unittest.TextTestResult):
    cur = None

    def _w(self, d):
        if out != '-':
            with io.open(out, 'a', encoding='utf-8') as f:
                f.write(json.dumps(d) + '\n')

    def startTest(self, test):
        super(Result, self).startTest(test)
        f, line = src(test)
        self.cur = {'name': getattr(test, '_testMethodName', str(test)), 'cls': type(test).__qualname__, 'mod': type(test).__module__, 'file': f, 'line': line, 'st': '', 'msg': '', 'at': 0, 't': time.time()}

    def stopTest(self, test):
        super(Result, self).stopTest(test)
        d, self.cur = self.cur, None
        if d:
            d['t'] = round(time.time() - d['t'], 3)
            d['st'] = d['st'] or 'pass'
            self._w(d)

    def _bad(self, test, st, err, head=''):
        msg, d = head + self._exc_info_to_string(err, test), self.cur
        if d is None:                                    # setUpClass, 모듈을 못 읽음
            self._w({'name': str(test), 'cls': '', 'mod': '', 'file': '', 'line': 0, 'st': 'error', 'msg': msg, 'at': 0, 't': 0})
            return
        tb, at = err[2], 0
        while tb:
            if d['file'] and os.path.normcase(os.path.abspath(tb.tb_frame.f_code.co_filename)) == os.path.normcase(d['file']):
                at = tb.tb_lineno
            tb = tb.tb_next
        d['st'] = 'error' if 'error' in (st, d['st']) else st
        d['msg'] = (d['msg'] + '\n' + msg).strip()
        d['at'] = d['at'] or at

    def addError(self, test, err):
        super(Result, self).addError(test, err)
        self._bad(test, 'error', err)

    def addFailure(self, test, err):
        super(Result, self).addFailure(test, err)
        self._bad(test, 'fail', err)

    def addSubTest(self, test, sub, err):
        super(Result, self).addSubTest(test, sub, err)
        if err is not None:
            self._bad(test, 'fail' if issubclass(err[0], test.failureException) else 'error', err, sub._subDescription() + '\n')

    def addSkip(self, test, why):
        super(Result, self).addSkip(test, why)
        if self.cur:
            self.cur['st'], self.cur['msg'] = 'skip', str(why)
        else:
            self._w({'name': str(test), 'cls': '', 'mod': '', 'file': '', 'line': 0, 'st': 'skip', 'msg': str(why), 'at': 0, 't': 0})

    def addUnexpectedSuccess(self, test):
        super(Result, self).addUnexpectedSuccess(test)
        if self.cur:
            self.cur['st'], self.cur['msg'] = 'fail', '실패해야 할 시험(expectedFailure)이 통과했습니다'


class Runner(unittest.TextTestRunner):
    resultclass = Result


unittest.main(module=None, argv=['python -m unittest', '-v'] + names, testRunner=Runner)
"""


def utrun_path():
    """돌리개를 임시 폴더에 — 내용이 같으면 그대로."""
    raw = UTRUN.encode("utf-8")
    p = os.path.join(tempfile.gettempdir(), "dnc-utrun-%s.py" % hashlib.sha1(raw).hexdigest()[:10])
    try:
        with open(p, "rb") as f:
            if f.read() == raw:
                return p
    except OSError:
        pass
    with open(p + ".%d" % os.getpid(), "wb") as f:
        f.write(raw)
    os.replace(p + ".%d" % os.getpid(), p)
    return p


_UT_SKIP = {"node_modules", "vendor", "venv", "env", "site-packages", "__pycache__", "build", "dist"}


def _ut_files(root, sub=""):
    """시험 파일 test*.py — sub 가 있으면 그 폴더 아래 모두. 없으면 맨 위 · tests/ · test/ · 패키지 안. 거기 하나도 없을 때만 작업 폴더 전체."""
    got, near = [], []
    for d, ds, fs in os.walk(os.path.join(root, *sub.split("/")) if sub else root):
        ds[:] = sorted(x for x in ds if x not in _UT_SKIP and not x.startswith("."))
        rel = os.path.relpath(d, root).replace("\\", "/")
        rel = "" if rel == "." else rel
        ps = rel.split("/") if rel else []
        ok = not ps or ps[0] in ("tests", "test") or all(os.path.isfile(os.path.join(root, *ps[:i + 1], "__init__.py")) for i in range(len(ps)))
        for f in sorted(fs):
            if re.match(r"test\w*\.py$", f):
                got.append((rel + "/" if rel else "") + f)
                if ok:
                    near.append(got[-1])
        if len(got) > 3000:
            break
    return (got if sub else near or got)[:3000]


def _ut_mod(root, rel):
    """시험 파일 → (sys.path 에 넣을 폴더, 모듈 이름). __init__.py 가 없는 폴더는 그 폴더를 길에 넣고 파일 이름으로 부른다(unittest discover -s 처럼 —
    「tests.test_a」 로 부르면 파이썬에 딸린 test 꾸러미나 깔린 tests 꾸러미와 겹친다)."""
    ps = rel[:-3].split("/")
    i = len(ps) - 1
    while i > 0 and os.path.isfile(os.path.join(root, *ps[:i], "__init__.py")):
        i -= 1
    return os.path.normpath(os.path.join(root, *ps[:i])), ".".join(ps[i:])


def ut_targets(root, targets):
    """대상 글들(경로 · 경로::클래스::시험 · 폴더 · 옛 점 이름) → (길에 넣을 폴더, unittest 가 아는 이름). 비우면 모두."""
    items = []
    for t in targets or []:
        t = str(t).replace("\\", "/")
        f, _, rest = t.partition("::")
        f = f.strip("/")
        if f.endswith(".py"):
            resolve(root, f)
            items.append((f, rest.replace("::", ".")))
        elif os.path.isdir(os.path.join(root, *f.split("/"))) and not rest:
            resolve(root, f)
            items += [(x, "") for x in _ut_files(root, f)]
        else:
            f, rest = _mod_file(root, t)
            items.append((f, rest) if f else ("", t))
    if not targets:
        items = [(x, "") for x in _ut_files(root)]
    dirs, names, seen = [], [], {}
    for f, rest in items:
        if not f:
            names.append(rest)
            continue
        d, mod = _ut_mod(root, f)
        if seen.setdefault(mod, f) != f:                    # 다른 폴더에 같은 이름의 파일 — 맨 위부터의 점 이름으로
            d, mod = root, f[:-3].replace("/", ".")
        if d not in dirs:
            dirs.append(d)
        names.append(mod + ("." + rest if rest else ""))
    return dirs, names


def fail_line(rel, msg, last=False):
    """실패 글에서 그 시험 파일의 줄 — pytest 는 마지막(깊은 곳), 나머지는 처음 것."""
    base = str(rel or "").replace("\\", "/").rsplit("/", 1)[-1]
    if not base:
        return 0
    hit = re.findall(r"(?:^|[\\/\s(\"'])%s(?::|\()(\d+)" % re.escape(base), str(msg or ""), re.M)
    return int(hit[-1 if last else 0]) if hit else 0


def _ut_result(root, path):
    try:
        with open(path, encoding="utf-8") as f:
            rows = [json.loads(x) for x in f if x.strip()]
    except (OSError, ValueError):
        return None
    cases = []
    for r in rows[:5000]:
        f, name, cls = r.get("file") or "", str(r.get("name")), r.get("cls") or ""
        try:
            f = os.path.relpath(f, root).replace("\\", "/") if f else ""
        except ValueError:
            f = ""
        f = "" if f.startswith("..") else f
        if r.get("mod") == "unittest.loader":                  # 모듈을 읽다 난 오류 — 이름이 그 모듈
            cls, f = "", _mod_file(root, name)[0] or next((x for x in _ut_files(root) if x[:-3].endswith(name.replace(".", "/"))), "")
        cases.append({"suite": (f[:-3].replace("/", ".") if f else r.get("mod") or "unittest") + ("." + cls if cls else ""), "name": name, "file": f, "line": int(r.get("line") or 0),
                      "at": int(r.get("at") or 0), "status": r.get("st"), "time": float(r.get("t") or 0), "msg": str(r.get("msg") or "")[:20000],
                      "node": f + ("::" + cls + "::" + name if cls else "") if f else ""})
    return {"cases": cases}


class TestRun:
    """테스트 한 번 — 따로 프로세스로 돌리고(15분까지) 끝나면 JUnit XML(또는 unittest -v 글)을 나무로."""
    RUNS = {}
    LOCK = threading.Lock()

    def __init__(self, root_path, kind, targets):
        self.root, self.kind, self.targets = root_path, kind, [str(x) for x in (targets or []) if str(x).strip()][:200]
        self.id = "%x" % int(time.time() * 1000)
        self.state, self.out, self.result, self.err, self.code, self.t0 = "running", "", None, "", None, time.time()
        self.xml = os.path.join(tempfile.gettempdir(), "dnc-test-%s.xml" % self.id)
        self.p, self.cwd, self.ev = None, root_path, {"go": gotool, "cargo": rusttool}[kind].Events() if kind in ("go", "cargo") else None
        with TestRun.LOCK:
            for k in [k for k, v in TestRun.RUNS.items() if v.state != "running" and time.time() - v.t0 > 3600]:
                TestRun.RUNS.pop(k, None)
            TestRun.RUNS[self.id] = self
        threading.Thread(target=self._go, daemon=True, name="ide-test").start()

    def argv(self):
        for t in self.targets:
            if t.startswith("-"):
                raise ValueError("대상 이름이 이상합니다: %s" % t)
        if self.kind == "pytest":
            return [_py(), "-m", "pytest", "-q", "-rN", "--junitxml=" + self.xml, "-o", "junit_family=xunit1"] + self.targets
        if self.kind == "unittest":
            dirs, names = ut_targets(self.root, self.targets)
            if not names:
                raise ValueError("시험 파일(test*.py)을 찾지 못했습니다")
            with open(self.xml + ".in", "w", encoding="utf-8", newline="\n") as f:       # 많으면 명령 줄 길이를 넘는다
                f.write("\n".join(["--path=" + d for d in dirs] + names))
            return [_py(), utrun_path(), self.xml, "@" + self.xml + ".in"]
        if self.kind == "phpunit":
            local, php = os.path.join(self.root, "vendor", "bin", "phpunit"), shutil.which("php")
            # .bat 으로 돌리면 거르기의 | 를 명령 창이 파이프로 읽는다(12-16 실측) → php 로 바로
            exe = [php, local] if php and os.path.isfile(local) else [p for p in (shutil.which("phpunit"),) if p]
            if not exe:
                raise ValueError("phpunit 을 찾지 못했습니다(vendor/bin/phpunit 또는 PATH)")
            filt = ["--filter", "|".join(re.escape(t) + ("( with data set.*)?$" if "::" in t and " with data set " not in t else "") for t in self.targets)] if self.targets else []
            return exe + ["--log-junit", self.xml] + filt
        if self.kind in ("vitest", "jest"):
            av, self.cwd = jstool.test_argv(self.root, self.kind, self.targets, self.xml)
            return av
        if self.kind == "go":
            av, self.cwd = gotool.test_argv(self.root, self.targets)
            return av
        if self.kind == "cargo":
            av, self.cwd = rusttool.test_argv(self.root, self.targets)
            return av
        if self.kind in ("gradle", "maven"):
            av, self.cwd = javatool.test_argv(self.root, self.kind, self.targets)
            return av
        if self.kind == "dotnet":
            av, self.cwd = cstool.test_argv(self.root, self.targets, self.xml + ".d")
            return av
        raise ValueError("모르는 테스트 도구입니다")

    def _go(self):
        try:
            env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1", **(stancheck.php_env() if self.kind == "phpunit" else {"NO_COLOR": "1", "CI": "1"} if self.kind in ("vitest", "jest") else {"PATH": lsp._search_path()} if self.kind == "cargo" else javatool.env() if self.kind in ("gradle", "maven") else cstool.env() if self.kind == "dotnet" else {}))
            av = self.argv()
            self.p = subprocess.Popen(av, cwd=self.cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, creationflags=_NOWIN, start_new_session=os.name != "nt")
            buf = []
            for raw in iter(self.p.stdout.readline, b""):
                ln = raw.decode("utf-8", "replace")
                buf.append(self.ev.feed(ln) if self.ev else ln)
                self.out = "".join(buf)[-200000:]
                if time.time() - self.t0 > 900:
                    self._kill()
                    self.err = "15분이 넘어 멈췄습니다"
                    break
            self.code = self.p.wait()
            self.result = self._parse()
            self.state = "done"
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            self.err, self.state = str(e), "error"
        finally:
            shutil.rmtree(self.xml + ".d", ignore_errors=True)
            for p in (self.xml, self.xml + ".in"):
                try:
                    os.remove(p)
                except OSError:
                    pass

    def stop(self):
        if self.p and self.p.poll() is None:
            self.err = "멈췄습니다"
            self._kill()

    def _kill(self):
        """이 시험이 띄운 것까지 — go test 처럼 시험 프로그램을 따로 띄우는 도구는 하나만 끄면 남는다."""
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.p.pid)], capture_output=True, creationflags=_NOWIN)
            else:
                os.killpg(self.p.pid, 9)
        except OSError:
            self.p.kill()

    def info(self):
        return {"id": self.id, "kind": self.kind, "state": self.state, "out": self.out[-20000:], "err": self.err, "code": self.code,
                "sec": round(time.time() - self.t0, 1), "result": self.result}

    def _parse(self):
        if self.kind == "unittest":
            return _ut_result(self.root, self.xml) or _parse_unittest(self.root, self.out)
        if self.kind in ("vitest", "jest"):
            return jstool.test_parse(self.root, self.xml)
        if self.ev:
            return self.ev.cases(self.root, self.cwd)
        if self.kind in ("gradle", "maven"):
            return javatool.result(self.root, self.cwd, self.t0, self.out)
        if self.kind == "dotnet":
            return cstool.result(self.root, self.cwd, self.xml + ".d", self.out)
        try:
            tree = ET.parse(self.xml)
        except (OSError, ET.ParseError):
            return {"cases": [], "note": "결과 파일이 없습니다 — 아래 출력을 보세요"}
        cases = []
        for tc in tree.iter("testcase"):
            st, msg = "pass", ""
            for tag in ("failure", "error", "skipped"):
                e = tc.find(tag)
                if e is not None:
                    st = {"failure": "fail", "error": "error", "skipped": "skip"}[tag]
                    msg = ((e.get("message") or "") + "\n" + (e.text or "")).strip()[:20000]
                    break
            cls, name = tc.get("classname") or "", tc.get("name") or ""
            f, line = tc.get("file") or "", tc.get("line")
            if not f:
                f, cls_in = _mod_file(self.root, cls)
            else:
                cls_in = cls.rsplit(".", 1)[-1] if cls and cls.rsplit(".", 1)[-1][:1].isupper() else ""
            f = f.replace("\\", "/")
            if os.path.isabs(f):
                try:
                    f = os.path.relpath(f, self.root).replace("\\", "/")
                except ValueError:
                    pass
            if not line and f:
                line = _find_def(self.root, f, name)
            node = ""
            if self.kind == "pytest" and f:
                node = f + ("::" + cls_in if cls_in else "") + "::" + name
            elif self.kind == "phpunit":
                node = re.split(r"[\\.]", tc.get("class") or cls)[-1] + "::" + name if cls or tc.get("class") else name
            cases.append({"suite": cls or f, "name": name, "file": f, "line": int(line or 0), "at": fail_line(f, msg, self.kind == "pytest") if st in ("fail", "error") else 0, "status": st,
                          "time": float(tc.get("time") or 0), "msg": msg, "node": node})
        return {"cases": cases[:5000]}


def _mod_file(root, dotted):
    """pytest classname(a.b.test_x.TestY) → (a/b/test_x.py, TestY)."""
    parts = [p for p in str(dotted or "").split(".") if p]
    for i in range(len(parts), 0, -1):
        cand = "/".join(parts[:i]) + ".py"
        if os.path.isfile(os.path.join(root, cand)):
            return cand, ".".join(parts[i:])
    return "", ""


def _find_def(root, rel, name):
    base = re.sub(r"\[.*$", "", str(name or ""))                 # pytest 매개변수 test_x[1] → test_x
    try:
        with open(os.path.join(root, rel), encoding="utf-8", errors="replace") as f:
            for i, ln in enumerate(f, 1):
                if re.match(r"\s*(async\s+)?(def|function|public function|func)\s+" + re.escape(base) + r"\b", ln):
                    return i
    except (OSError, ValueError):
        pass
    return 0


def _parse_unittest(root, out):
    """python -m unittest -v 글 → 나무. 「test_x (a.b.C.test_x) ... ok」(3.11+) · 「test_x (a.b.C) ... ok」(옛)."""
    cases, by = [], {}
    out = out.replace("\r\n", "\n")
    for m in re.finditer(r"^(\w+) \(([\w.]+)\)(?:\n.*?)?\s\.\.\.\s(ok|FAIL|ERROR|skipped.*|expected failure|unexpected success)\s*$", out, re.M):
        name, dotted, res = m.group(1), m.group(2), m.group(3)
        if dotted.endswith("." + name):
            dotted = dotted[: -len(name) - 1]
        st = "pass" if res in ("ok", "expected failure") else "fail" if res in ("FAIL", "unexpected success") else "error" if res == "ERROR" else "skip"
        f, cls = _mod_file(root, dotted)
        c = {"suite": dotted, "name": name, "file": f, "line": _find_def(root, f, name) if f else 0, "status": st, "time": 0, "msg": "", "node": dotted + "." + name}
        cases.append(c)
        by[(name, dotted)] = c
    for m in re.finditer(r"^={20,}\n(FAIL|ERROR): (\w+) \(([\w.]+)\)\n-{20,}\n(.*?)(?=^={20,}|^-{20,}\nRan )", out, re.M | re.S):
        name, dotted = m.group(2), m.group(3)
        if dotted.endswith("." + name):
            dotted = dotted[: -len(name) - 1]
        c = by.get((name, dotted))
        if c:
            c["msg"] = m.group(4).strip()[:20000]
    return {"cases": cases, "note": "" if cases else "unittest -v 결과를 읽지 못했습니다 — 아래 출력을 보세요"}


DB_EXT = (".db", ".sqlite", ".sqlite3", ".db3")
DB_ROWS = 1000


def _cell(v):
    if isinstance(v, (bytes, bytearray, memoryview)):
        b = bytes(v)
        return "(이진 %dB) %s" % (len(b), b[:24].hex())
    if v is None or isinstance(v, (int, float, str, bool)):
        return v if not isinstance(v, str) else v[:20000]
    return str(v)[:20000]


class OldText(str):
    """UTF-8 이 아니어서 CP949 로 읽은 글 — 보여 주기만(고쳐 넣으면 한 표에 인코딩이 섞인다)."""


def _text(b):
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        return OldText(b.decode("cp949", "replace"))


def cells(rows):
    """→ (줄들, odd) — 화면(JSON·자바스크립트)이 그대로 못 담는 칸은 글로 바꾸고 odd {"줄,열": 까닭} 로 알린다.
    int = 2^53 넘는 수 · blob = 이진값 · cut = 2만 글자에서 자름 · enc = CP949 글 · num = 무한대. int 말고는 고칠 수 없게 한다."""
    out, odd = [], {}
    for i, r in enumerate(rows):
        line = []
        for j, v in enumerate(r):
            why = ""
            if isinstance(v, bool) or v is None:
                pass
            elif isinstance(v, int):
                if abs(v) > 9007199254740991:
                    v, why = str(v), "int"
            elif isinstance(v, float):
                if v != v or v in (float("inf"), float("-inf")):
                    v, why = str(v), "num"
            else:
                why = "blob" if isinstance(v, (bytes, bytearray, memoryview)) else "cut" if len(str(v)) > 20000 else "enc" if isinstance(v, OldText) else ""
                v = str(_cell(v))
            if why:
                odd["%d,%d" % (i, j)] = why
            line.append(v)
        out.append(line)
    return out, odd


def _unval(v):
    """화면이 보낸 값 — 큰 정수는 {"$int": "…"}."""
    if isinstance(v, dict):
        return int(str(v.get("$int")))
    return v


def _sqlite(root_path, rel, write=False):
    import sqlite3
    full = resolve(root_path, rel)
    if not os.path.isfile(full) or not full.lower().endswith(DB_EXT):
        raise ValueError("SQLite 파일(.db · .sqlite · .sqlite3)이 아닙니다")
    from urllib.parse import quote
    uri = "file:" + quote(full.replace("\\", "/")) + ("?mode=rw" if write else "?mode=ro")
    con = sqlite3.connect(uri, uri=True, timeout=5)
    con.text_factory = _text
    return con


def _mysql(conn, write=False, read_timeout=60):
    try:
        import pymysql
    except ImportError:
        raise ValueError("MySQL 은 pymysql 이 있어야 합니다 — 터미널에서 pip install --user pymysql")
    c = conn or {}
    con = pymysql.connect(host=str(c.get("host") or "127.0.0.1"), port=int(c.get("port") or 3306), user=str(c.get("user") or ""),
                          password=str(c.get("password") or ""), database=str(c.get("db") or "") or None, charset="utf8mb4",
                          connect_timeout=8, read_timeout=read_timeout, write_timeout=60, autocommit=False,
                          client_flag=pymysql.constants.CLIENT.FOUND_ROWS)   # UPDATE 가 같은 값이어도 1줄로 — 편집 확인용
    if not write:
        with con.cursor() as cur:
            cur.execute("SET SESSION TRANSACTION READ ONLY")
            cur.execute("START TRANSACTION READ ONLY")
    return con


def db_tables(kind, root_path="", rel="", conn=None):
    """표·뷰 목록 + 열 → [{name, type, cols:[{name,type,pk}]}]."""
    out = []
    if kind == "sqlite":
        con = _sqlite(root_path, rel)
        try:
            for name, typ in con.execute("SELECT name, type FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY type, name"):
                qn = name.replace('"', '""')
                fk = {}
                if typ == "table":
                    for r in con.execute('PRAGMA foreign_key_list("%s")' % qn).fetchall():
                        fk.setdefault(r[0], []).append((r[3], r[2], r[4]))
                fk = {v[0][0]: [v[0][1], v[0][2] or ""] for v in fk.values() if len(v) == 1}          # 한 열짜리 외래 키만 따라간다
                cols = [dict({"name": r[1], "type": r[2] or "", "pk": bool(r[5])}, **({"fk": fk[r[1]]} if r[1] in fk else {})) for r in con.execute('PRAGMA table_info("%s")' % qn)]
                out.append({"name": name, "type": typ, "cols": cols})
        finally:
            con.close()
    elif kind == "mysql":
        con = _mysql(conn)
        try:
            with con.cursor() as cur:
                cur.execute("SELECT TABLE_NAME, TABLE_TYPE FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() ORDER BY TABLE_TYPE, TABLE_NAME")
                tabs = cur.fetchall()
                cur.execute("SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, COLUMN_KEY FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() ORDER BY TABLE_NAME, ORDINAL_POSITION")
                cols = {}
                got = cur.fetchall()
                cur.execute("SELECT CONSTRAINT_NAME, TABLE_NAME, COLUMN_NAME, REFERENCED_TABLE_NAME, REFERENCED_COLUMN_NAME FROM information_schema.KEY_COLUMN_USAGE "
                            "WHERE TABLE_SCHEMA = DATABASE() AND REFERENCED_TABLE_SCHEMA = DATABASE()")
                by, fk = {}, {}
                for k, tn, cn, rt, rc in cur.fetchall():
                    by.setdefault((tn, k), []).append((cn, rt, rc))
                for (tn, _k), v in by.items():
                    if len(v) == 1:
                        fk[(tn, v[0][0])] = [v[0][1], v[0][2]]
                for tn, cn, ct, ck in got:
                    cols.setdefault(tn, []).append(dict({"name": cn, "type": ct, "pk": ck == "PRI"}, **({"fk": fk[(tn, cn)]} if (tn, cn) in fk else {})))
            out = [{"name": n, "type": "view" if "VIEW" in (ty or "") else "table", "cols": cols.get(n, [])} for n, ty in tabs[:2000]]
        finally:
            con.rollback()
            con.close()
    else:
        raise ValueError("모르는 DB 종류입니다")
    return out


def _singular(n):
    n = n.lower()
    if n.endswith("ies") and len(n) > 4:
        return n[:-3] + "y"
    if n.endswith(("ses", "xes", "zes", "ches", "shes")):
        return n[:-2]
    if n.endswith("s") and not n.endswith("ss"):
        return n[:-1]
    return n


def guess_rels(tables, have):
    """FK 가 없는 옛 DB 용 — 「xxx_id」·「xxxId」 열을 이름이 맞는 표(xxx · xxxs · tb_xxx …)의 기본 키로 잇는다(추정, 점선)."""
    by = {}
    for t in tables:
        if t.get("type") == "view":
            continue
        pk = [c["name"] for c in t["cols"] if c.get("pk")]
        if len(pk) != 1:
            continue
        nm = t["name"].lower()
        for k in {nm, _singular(nm), re.sub(r"^(tb|tbl|t)_", "", nm), _singular(re.sub(r"^(tb|tbl|t)_", "", nm))}:
            by.setdefault(k, (t["name"], pk[0]))
    out = []
    for t in tables:
        if t.get("type") == "view":
            continue
        for c in t["cols"]:
            m = re.match(r"^(.+?)_?(id|no|seq|idx)$", c["name"], re.I)
            if not m or c.get("pk") and len([x for x in t["cols"] if x.get("pk")]) == 1:
                continue
            base = re.sub(r"_$", "", m.group(1)).lower()
            tgt = by.get(base) or by.get(_singular(base))
            if not tgt or tgt[0] == t["name"] or (t["name"], c["name"]) in have:
                continue
            out.append({"from": t["name"], "cols": [c["name"]], "to": tgt[0], "to_cols": [tgt[1]], "guess": True})
    return out


def db_schema(kind, root_path="", rel="", conn=None, guess=True):
    """ER 그림용 — 표·열(+ 기본 키) · 관계(FK, 없으면 이름으로 추정한 것은 guess)."""
    tables = db_tables(kind, root_path, rel, conn)
    rels = []
    if kind == "sqlite":
        con = _sqlite(root_path, rel)
        try:
            for t in tables:
                if t["type"] != "table":
                    continue
                fk = {}
                for r in con.execute('PRAGMA foreign_key_list("%s")' % t["name"].replace('"', '""')):
                    fk.setdefault(r[0], {"from": t["name"], "cols": [], "to": r[2], "to_cols": []})
                    fk[r[0]]["cols"].append(r[3])
                    fk[r[0]]["to_cols"].append(r[4] or "")
                rels += list(fk.values())
        finally:
            con.close()
    else:
        con = _mysql(conn)
        try:
            with con.cursor() as cur:
                cur.execute("SELECT CONSTRAINT_NAME, TABLE_NAME, COLUMN_NAME, REFERENCED_TABLE_NAME, REFERENCED_COLUMN_NAME FROM information_schema.KEY_COLUMN_USAGE "
                            "WHERE TABLE_SCHEMA = DATABASE() AND REFERENCED_TABLE_NAME IS NOT NULL ORDER BY TABLE_NAME, CONSTRAINT_NAME, ORDINAL_POSITION")
                fk = {}
                for cn, tn, col, rt, rc in cur.fetchall():
                    fk.setdefault((tn, cn), {"from": tn, "cols": [], "to": rt, "to_cols": []})
                    fk[(tn, cn)]["cols"].append(col)
                    fk[(tn, cn)]["to_cols"].append(rc)
                rels = list(fk.values())
        finally:
            con.rollback()
            con.close()
    have = {(r["from"], c) for r in rels for c in r["cols"]}
    if guess:
        rels += guess_rels(tables, have)
    return {"tables": tables, "rels": rels}


DB_RUNS = {}                                               # 도는 문장 {id: 멈추는 함수} — 「멈추기」
DB_SETS = 20                                               # 여러 문장일 때 보여 줄 결과 수
DB_STMTS = 200
DB_SAVE = 500000                                           # 파일로 내보낼 줄 한도


def sql_split(sql, kind="sqlite"):
    """「;」 로 나눈 문장들 — 따옴표·주석 안의 ; 는 두고, SQLite 트리거(BEGIN … END)는 한 덩이로."""
    import sqlite3
    esc = kind == "mysql"
    rx = re.compile((r"'(?:[^'\\]|\\.|'')*'|\"(?:[^\"\\]|\\.|\"\")*\"|#[^\n]*|" if esc else r"'(?:[^']|'')*'|\"(?:[^\"]|\"\")*\"|\[[^\]]*\]|")
                    + r"`(?:[^`]|``)*`|--[^\n]*|/\*.*?\*/|;", re.S)
    out, at = [], 0
    for m in rx.finditer(sql):
        if m.group(0) != ";":
            continue
        one = sql[at:m.end()]
        if not esc and re.match(r"(?:\s|--[^\n]*\n|/\*.*?\*/)*create\s+(temp\w*\s+)?trigger\b", one, re.I | re.S) and not sqlite3.complete_statement(one):
            continue
        out.append(one[:-1])
        at = m.end()
    out.append(sql[at:])
    bare = lambda x: re.sub(r"--[^\n]*|/\*.*?\*/" + (r"|#[^\n]*" if esc else ""), "", x, flags=re.S).strip()  # noqa: E731
    return [x.strip() for x in out if bare(x)]


def db_stop(run):
    fn = DB_RUNS.get(str(run or ""))
    if fn:
        fn()
    return {"ok": bool(fn)}


def _db_open(kind, root_path, rel, conn, write, run):
    """연결 + 멈추는 법 걸어 두기 → (연결, 커서 만들기, 멈췄나 보기, 닫기)."""
    st = {"stop": False}
    if kind == "sqlite":
        con = _sqlite(root_path, rel, write)

        def stop():
            st["stop"] = True
            con.interrupt()
        cursor, close = con.cursor, con.close
    elif kind == "mysql":
        con = _mysql(conn, write, 3600)                      # 오래 도는 문장은 「멈추기」로
        import pymysql
        tid = con.thread_id()

        def stop():
            st["stop"] = True
            k = _mysql(conn, True)
            try:
                with k.cursor() as c:
                    c.execute("KILL QUERY %d" % tid)
            finally:
                k.close()

        def cursor():
            return pymysql.cursors.SSCursor(con)             # 줄을 하나씩 받는다 — 기본 커서는 표 전체를 먼저 메모리에 담는다

        def close():
            try:
                con._force_close()                           # 남은 줄을 다 받지 않고 끊는다
            except Exception:                                # noqa: BLE001
                pass
    else:
        raise ValueError("모르는 DB 종류입니다")
    if run:
        DB_RUNS[str(run)] = stop
    return con, cursor, st, close


def _db_view(kind, cur, sql, view):
    """표 전체에서 거르기·차례 — 문장을 통째로 감싼다. view {flt, sort: 열 번호(1부터), desc} → (문장, 값들)."""
    flt, sort = str(view.get("flt") or "").strip(), int(view.get("sort") or 0)
    if not flt and not sort:
        return sql, []
    my, args, where = kind == "mysql", [], ""
    if flt:
        if re.search(r"[=<>]|\b(like|in|is|between|regexp|glob)\b", flt, re.I):
            where = " WHERE (%s\n)" % flt
        else:
            cur.execute("SELECT * FROM (%s\n) AS _t LIMIT 0" % sql)
            names = [d[0] for d in cur.description or []]
            if my:
                cur.fetchall()
            like = "%" + re.sub(r"([\\%_])", r"\\\1", flt) + "%"
            where = " WHERE " + " OR ".join(("CONVERT(`%s`, CHAR) LIKE %%s" % n.replace("`", "``").replace("%", "%%")) if my else 'CAST("%s" AS TEXT) LIKE ? ESCAPE \'\\\'' % n.replace('"', '""') for n in names)
            args = [like] * len(names)
    body = sql.replace("%", "%%") if my and args else sql                  # pymysql 은 값이 있을 때만 % 를 푼다
    return "SELECT * FROM (%s\n) AS _t%s%s" % (body, where, " ORDER BY %d%s" % (sort, " DESC" if view.get("desc") else "") if sort else ""), args


def _db_err(e, st, write):
    if st["stop"]:
        return "멈췄습니다 — 바뀐 것은 없습니다"
    msg = str(e)
    if not write and re.search(r"readonly|read.only|READ ONLY", msg, re.I):
        msg += " — 읽기 전용입니다. 바꾸려면 「쓰기 허용」을 켜세요"
    return msg


def db_query(kind, sql, root_path="", rel="", conn=None, write=False, view=None, run=""):
    """SQL → {cols, rows(1000줄까지), odd, more, count, ms}. 문장이 여럿이면 차례로 돌려 sets 에 결과마다 하나씩.
    쓰기는 write=True 일 때만(SQLite 는 mode=ro 로, MySQL 은 READ ONLY 트랜잭션으로 막음), 하나라도 틀리면 모두 되돌린다.
    view {at, flt, sort, desc} 는 SELECT 하나를 쪽 넘기기·거르기·차례로 볼 때 — 늘 읽기 전용."""
    sql = str(sql or "").strip()
    stmts = sql_split(sql, kind)
    if not stmts:
        raise ValueError("SQL 이 비었습니다")
    if len(stmts) > DB_STMTS:
        raise ValueError("한 번에 %d문장까지입니다 — 큰 스크립트는 DB 명령줄 도구로 돌리세요" % DB_STMTS)
    view = view or {}
    if view:
        write = False
        if len(stmts) > 1:
            raise ValueError("쪽 넘기기·거르기는 문장 하나일 때만 됩니다")
    t0, at = time.time(), max(0, int(view.get("at") or 0))
    con, cursor, st, close = _db_open(kind, root_path, rel, conn, write, run)
    sets, one = [], ""
    try:
        for i, one in enumerate(stmts):
            t1, cur = time.time(), cursor()
            try:
                q, args = _db_view(kind, cur, one, view)
                cur.execute(q, args) if args else cur.execute(q)
                cols = [d[0] for d in (cur.description or [])]
                rows, more, skip = [], False, at
                while cols and skip > 0:
                    got = cur.fetchmany(min(skip, 5000))
                    if not got:
                        break
                    skip -= len(got)
                if cols:
                    got = cur.fetchmany(DB_ROWS + 1)
                    more, rows = len(got) > DB_ROWS, got[:DB_ROWS]
                    if kind == "mysql" and more and (write or i + 1 < len(stmts)):
                        while cur.fetchmany(5000):           # 다음 문장을 돌리려면 남은 줄을 비워야 한다
                            pass
                if st["stop"]:
                    raise ValueError("stop")
            except Exception as e:                           # noqa: BLE001 — DB 마다 오류 종류가 달라 글로만 돌려준다
                msg = _db_err(e, st, write)
                if len(stmts) > 1 and not st["stop"]:
                    msg = "%d번째 문장에서 멈췄습니다: %s\n\n%s" % (i + 1, msg, one[:500])
                    if write:
                        msg += "\n\n앞 문장이 바꾼 것도 모두 되돌렸습니다" + ("(표를 만들고 지우는 문장은 MySQL 이 되돌리지 못합니다)" if kind == "mysql" else "")
                raise ValueError(msg)
            rs, odd = cells(rows)
            sets.append({"cols": cols, "rows": rs, "odd": odd, "more": more, "at": at, "count": len(rs) if cols else cur.rowcount, "ms": int((time.time() - t1) * 1000), "q": one, "changed": bool(write and not cols)})
        if write:
            con.commit()
        shown = [x for x in sets if x["cols"]] or sets[-1:]
        r = dict(shown[-1] if len(stmts) > 1 else sets[0], ms=int((time.time() - t0) * 1000), changed=any(x["changed"] for x in sets))
        if len(stmts) > 1:
            r["sets"] = sets[-DB_SETS:]
            r["n"] = len(stmts)
        return r
    finally:
        DB_RUNS.pop(str(run), None)
        if kind == "sqlite":
            con.rollback()
        close()


def db_save(kind, sql, root_path="", rel="", conn=None, view=None, fmt="csv", table="", run=""):
    """결과 전체를 파일 글로 → {text, n, more}. csv(엑셀용) · json · sql(INSERT 문). 늘 읽기 전용."""
    import csv
    import io
    stmts = sql_split(str(sql or ""), kind)
    if len(stmts) != 1:
        raise ValueError("문장 하나의 결과만 저장할 수 있습니다")
    con, cursor, st, close = _db_open(kind, root_path, rel, conn, False, run)
    try:
        cur = cursor()
        try:
            q, args = _db_view(kind, cur, stmts[0], view or {})
            cur.execute(q, args) if args else cur.execute(q)
            cols = [d[0] for d in (cur.description or [])]
            if not cols:
                raise ValueError("결과 표가 없는 문장입니다")
            f, n, more = io.StringIO(), 0, False
            w = csv.writer(f, lineterminator="\r\n")
            my = kind == "mysql"
            qi = (lambda x: "`" + x.replace("`", "``") + "`") if my else (lambda x: '"' + x.replace('"', '""') + '"')
            head = "INSERT INTO %s (%s) VALUES " % (qi(table or "table"), ", ".join(qi(c) for c in cols))

            def lit(v):
                if v is None:
                    return "NULL"
                if isinstance(v, (bytes, bytearray)):
                    return "X'%s'" % bytes(v).hex()
                if isinstance(v, (int, float)) and v == v and abs(v) != float("inf"):
                    return str(int(v) if isinstance(v, bool) else v)
                t = str(v).replace("'", "''")
                return "'" + (t.replace("\\", "\\\\") if my else t) + "'"

            def flat(v):
                return bytes(v).hex() if isinstance(v, (bytes, bytearray)) else v
            if fmt == "csv":
                w.writerow(cols)
            elif fmt == "json":
                f.write("[")
            while not more:
                got = cur.fetchmany(2000)
                if not got:
                    break
                for r in got:
                    if n >= DB_SAVE:
                        more = True
                        break
                    if fmt == "csv":
                        w.writerow(["" if v is None else flat(v) for v in r])
                    elif fmt == "json":
                        o = {c: flat(v) if v is None or isinstance(v, (int, str, bytes)) or isinstance(v, float) and v == v and abs(v) != float("inf") else str(v) for c, v in zip(cols, r)}
                        f.write((",\n" if n else "\n") + json.dumps(o, ensure_ascii=False))
                    else:
                        f.write(head + "(" + ", ".join(lit(v) for v in r) + ");\n")
                    n += 1
                if st["stop"]:
                    raise ValueError("stop")
            if fmt == "json":
                f.write("\n]\n")
            return {"text": f.getvalue(), "n": n, "more": more}
        except Exception as e:                               # noqa: BLE001
            raise ValueError(_db_err(e, st, False))
    finally:
        DB_RUNS.pop(str(run), None)
        close()


def db_full(kind, table, key, col, root_path="", rel="", conn=None):
    """잘려 보인 칸 하나를 통째로 → {text, blob}. 고치기 전에 받아야 뒤가 안 잘린다."""
    con = _sqlite(root_path, rel) if kind == "sqlite" else _mysql(conn)
    try:
        cols, _v = _db_cols(con, kind, str(table))
        lc = {c.lower(): c for c in cols}
        if kind == "sqlite":
            lc.setdefault("rowid", "rowid")
        if not key or str(col).lower() not in lc or any(str(k).lower() not in lc for k in key):
            raise ValueError("그 칸을 찾지 못했습니다")
        my = kind == "mysql"
        qi = (lambda n: "`" + n.replace("`", "``") + "`") if my else (lambda n: '"' + n.replace('"', '""') + '"')
        ks = [(lc[str(k).lower()], _unval(v)) for k, v in key.items()]
        cur = con.cursor()
        cur.execute("SELECT %s FROM %s WHERE %s" % (qi(lc[str(col).lower()]), qi(str(table)), " AND ".join("%s = %s" % (qi(k), "%s" if my else "?") for k, _x in ks)), [v for _k, v in ks])
        r = cur.fetchmany(2)
        if len(r) != 1:
            raise ValueError("그 줄이 그새 바뀌었습니다 — 다시 읽어 주세요")
        v = r[0][0]
        if isinstance(v, (bytes, bytearray)):
            return {"text": bytes(v[:65536]).hex(" "), "blob": len(v)}
        if isinstance(v, OldText):
            return {"text": str(v), "enc": True}
        return {"text": "" if v is None else str(v)}
    finally:
        con.close()


def _db_cols(con, kind, table):
    """표의 열 → ({이름: pk}, 뷰인가). 없는 표면 ValueError."""
    if kind == "sqlite":
        r = con.execute("SELECT type FROM sqlite_master WHERE name = ?", (table,)).fetchone()
        if not r:
            raise ValueError("표가 없습니다: %s" % table)
        cols = {x[1]: bool(x[5]) for x in con.execute('PRAGMA table_info("%s")' % table.replace('"', '""'))}
        return cols, r[0] == "view"
    with con.cursor() as cur:
        cur.execute("SELECT TABLE_TYPE FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s", (table,))
        r = cur.fetchone()
        if not r:
            raise ValueError("표가 없습니다: %s" % table)
        cur.execute("SELECT COLUMN_NAME, COLUMN_KEY FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s", (table,))
        return {n: k == "PRI" for n, k in cur.fetchall()}, "VIEW" in (r[0] or "")


def db_edit(kind, table, changes, root_path="", rel="", conn=None, run=False):
    """Ⓘ9 표 편집 — changes [{op: update|insert|delete, key:{열:값}, set:{열:값}}] → 문장을 만들어
    run 이면 한 트랜잭션으로 돌린다(UPDATE·DELETE 가 꼭 한 줄씩 바뀌지 않으면 통째로 되돌림).
    값은 언제나 매개변수로, 열 이름은 그 표에 있는 것만. → {sql:[보기 글], count}."""
    table = str(table or "")
    if not table or not isinstance(changes, list) or not changes:
        raise ValueError("바꿀 것이 없습니다")
    if len(changes) > 5000:
        raise ValueError("한 번에 5000개까지만 바꿉니다")
    con = _sqlite(root_path, rel, run) if kind == "sqlite" else _mysql(conn, run) if kind == "mysql" else None
    if con is None:
        raise ValueError("모르는 DB 종류입니다")
    my = kind == "mysql"
    qi = (lambda n: "`" + n.replace("`", "``") + "`") if my else (lambda n: '"' + n.replace('"', '""') + '"')
    ph = "%s" if my else "?"
    try:
        cols, view = _db_cols(con, kind, table)
        if view:
            raise ValueError("뷰는 고칠 수 없습니다")
        lc = {c.lower(): c for c in cols}
        if not my:
            lc.setdefault("rowid", "rowid")

        def col(n):
            c = lc.get(str(n).lower())
            if not c:
                raise ValueError("표 %s 에 열 %s 가 없습니다" % (table, n))
            return c

        def lit(v):
            return "NULL" if v is None else str(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else "'" + str(v).replace("'", "''")[:200] + "'"

        stmts = []
        for ch in changes:
            op, key, st = ch.get("op"), ch.get("key") or {}, {k: _unval(v) for k, v in (ch.get("set") or {}).items()}
            if op in ("update", "delete") and not key:
                raise ValueError("줄을 가리킬 키가 없습니다")
            kc = [(col(k), _unval(v)) for k, v in key.items()]
            where = " AND ".join("%s IS NULL" % qi(c) if v is None else "%s = %s" % (qi(c), ph) for c, v in kc)
            wv = [v for _, v in kc if v is not None]
            wt = " AND ".join("%s IS NULL" % qi(c) if v is None else "%s = %s" % (qi(c), lit(v)) for c, v in kc)
            if op == "update":
                sc = [(col(k), v) for k, v in st.items()]
                if not sc:
                    continue
                sql = "UPDATE %s SET %s WHERE %s" % (qi(table), ", ".join("%s = %s" % (qi(c), ph) for c, _ in sc), where)
                txt = "UPDATE %s SET %s WHERE %s" % (qi(table), ", ".join("%s = %s" % (qi(c), lit(v)) for c, v in sc), wt)
                stmts.append((sql, [v for _, v in sc] + wv, txt, True))
            elif op == "delete":
                stmts.append(("DELETE FROM %s WHERE %s" % (qi(table), where), wv, "DELETE FROM %s WHERE %s" % (qi(table), wt), True))
            elif op == "insert":
                sc = [(col(k), v) for k, v in st.items()]
                if sc:
                    sql = "INSERT INTO %s (%s) VALUES (%s)" % (qi(table), ", ".join(qi(c) for c, _ in sc), ", ".join([ph] * len(sc)))
                    txt = "INSERT INTO %s (%s) VALUES (%s)" % (qi(table), ", ".join(qi(c) for c, _ in sc), ", ".join(lit(v) for _, v in sc))
                else:
                    sql = txt = "INSERT INTO %s DEFAULT VALUES" % qi(table) if not my else "INSERT INTO %s () VALUES ()" % qi(table)
                stmts.append((sql, [v for _, v in sc], txt, False))
            else:
                raise ValueError("모르는 바꾸기: %s" % op)
        if not run:
            return {"sql": [s[2] for s in stmts], "count": 0}
        cur = con.cursor()
        n = 0
        for i, (sql, args, txt, one) in enumerate(stmts):
            try:
                cur.execute(sql, args)
            except Exception as e:                               # noqa: BLE001
                con.rollback()
                raise ValueError("%d번째 문장에서 멈추고 모두 되돌렸습니다: %s\n%s" % (i + 1, e, txt))
            if one and cur.rowcount != 1:
                con.rollback()
                raise ValueError("%d번째 문장이 %d줄을 바꿔 모두 되돌렸습니다 — 그 줄이 그새 바뀌었거나 키가 겹칩니다\n%s" % (i + 1, cur.rowcount, txt))
            n += 1
        con.commit()
        return {"sql": [s[2] for s in stmts], "count": n}
    finally:
        try:
            con.rollback()
        except Exception:                                        # noqa: BLE001
            pass
        con.close()


def db_has_mysql():
    try:
        import pymysql  # noqa: F401
        return True
    except ImportError:
        return False


IMG = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp",
       ".bmp": "image/bmp", ".ico": "image/x-icon", ".svg": "image/svg+xml"}


def raw_image(root_path, rel):
    """그림 미리 보기 — 그림 종류만, 20MB 까지 → (bytes, content-type)."""
    full = resolve(root_path, rel)
    ct = IMG.get(os.path.splitext(full)[1].lower())
    if not ct:
        raise ValueError("그림 파일이 아닙니다")
    if os.path.getsize(full) > 20 * 1024 * 1024:
        raise ValueError("그림이 너무 큽니다(20MB 까지)")
    with open(full, "rb") as f:
        return f.read(), ct


def image_pair(root_path, rel, ref="HEAD"):
    """그림 diff (12-16) — ref 의 것과 지금 파일 → {a, b: {url, size} | None, ref}. 그림 종류만, 하나에 12MB 까지."""
    full = resolve(root_path, rel)
    ct = IMG.get(os.path.splitext(full)[1].lower())
    if not ct:
        raise ValueError("그림 파일이 아닙니다")
    if not re.fullmatch(r"[\w][\w./~^@{}-]{0,200}", ref or ""):
        raise ValueError("커밋 이름이 이상합니다")
    r = subprocess.run(["git", "-C", os.path.dirname(full), "show", "--no-textconv", "%s:./%s" % (ref, os.path.basename(full))], capture_output=True, timeout=30, creationflags=_NOWIN)
    new = None
    if os.path.isfile(full) and os.path.getsize(full) <= 12 * 1024 * 1024:
        with open(full, "rb") as f:
            new = f.read()
    old = r.stdout if r.returncode == 0 else None
    if old is not None and len(old) > 12 * 1024 * 1024:
        raise ValueError("그림이 너무 큽니다(12MB 까지)")
    if old is None and new is None:
        raise ValueError("견줄 그림이 없습니다")
    pack = lambda b: None if b is None else {"url": "data:%s;base64,%s" % (ct, base64.b64encode(b).decode()), "size": len(b)}   # noqa: E731
    return {"a": pack(old), "b": pack(new), "ref": ref}


LANG = {".py": "python", ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript", ".ts": "typescript", ".tsx": "typescript", ".mts": "typescript", ".cts": "typescript",
        ".jsx": "javascript", ".json": "json", ".html": "html", ".htm": "html", ".css": "css", ".scss": "scss", ".less": "less",
        ".md": "markdown", ".twig": "twig", ".php": "php", ".inc": "php", ".phtml": "php", ".ctp": "php", ".module": "php", ".theme": "php", ".java": "java", ".cs": "csharp", ".go": "go", ".rs": "rust", ".sql": "sql",
        ".xml": "xml", ".yml": "yaml", ".yaml": "yaml", ".sh": "shell", ".ps1": "powershell", ".bat": "bat", ".cmd": "bat",
        ".c": "c", ".h": "cpp", ".cpp": "cpp", ".kt": "kotlin", ".rb": "ruby", ".swift": "swift", ".ini": "ini", ".toml": "ini",
        ".dockerfile": "dockerfile", ".vue": "vue", ".svelte": "html"}


def lang_of(name):
    n = str(name or "").lower()
    if n == "dockerfile":
        return "dockerfile"
    return LANG.get(os.path.splitext(n)[1], "plaintext")


# ---------- Ⓘ5 AI — 고른 부분 묻기·고쳐 줘·오류 고쳐 줘·커밋 메시지 제안 (claude -p, 읽기 도구만) ----------
# 화면이 고른 글·앞뒤 몇 줄·오류 문구를 보내면 여기서 글을 짜고, chat.py 가 claude 명령(안전장치 포함)을 붙여 AiRun 으로 돌린다.
# claude 는 파일을 고치지 않는다(쓰기 도구 없음) — 「고쳐 줘」 답은 코드 블록 하나로 받아 화면이 편집기 안에서 받기·버리기로 보여 준다.
AI_SEL_MAX = 30000
AI_DIFF_MAX = 24000


def _numbered(text, first):
    return "\n".join("%5d| %s" % (first + i, ln) for i, ln in enumerate(str(text).split("\n")))


AI_MARK = "<<<여기>>>"


def ai_complete_prompt(d):
    """Ⓘ9 이어 쓰기(Alt+\\) — 커서 앞·뒤 글을 주고 커서 자리에 넣을 글만 받는다."""
    path, lang = str(d.get("path") or "")[:300], str(d.get("lang") or "")[:40]
    before, after = str(d.get("before") or "")[-8000:], str(d.get("after") or "")[:3000]
    if not before.strip() and not after.strip():
        raise ValueError("빈 파일입니다")
    return ("파일 `%s`(%s)의 %s 자리에 들어갈 코드를 이어 써 주세요.\n"
            "규칙: 답은 그 자리에 그대로 끼울 글만 ``` 코드 블록 하나로. %s 앞·뒤에 이미 있는 글은 되풀이하지 말고, 설명·줄 번호 없이. "
            "지금 쓰던 줄·블록을 자연스럽게 끝내는 만큼만(길어도 15줄). 들여쓰기는 그 자리 기준. 넣을 게 없으면 빈 코드 블록.\n\n"
            "```%s\n%s%s%s\n```\n" % (path, lang, AI_MARK, AI_MARK, lang, before, AI_MARK, after))


def ai_completion(text):
    """이어 쓰기 답 → 끼울 글(코드 블록이 있으면 그 안, 없으면 답 그대로)."""
    t = str(text or "")
    m = re.search(r"```[^\n`]*\n(.*?)\n?```", t, re.S)
    out = m.group(1) if m else t.strip()
    return out.replace(AI_MARK, "")


# ── 로그 보기(2차 ②, 12-14) — 실시간 따라가기 · 앞쪽 더 읽기. 읽을 수 있는 곳은 chat.py 가 정한다(등록한 파일·폴더 · 작업 폴더 안) ──
LOG_CHUNK = 256 * 1024


LOG_GZ = 300 * 1024 * 1024                                 # 압축 로그는 푼 크기로 여기까지
_gz = {}                                                   # 마지막에 푼 압축 로그 하나 {열쇠, 글}


def _log_decode(raw, enc=""):
    """UTF-8 이 먼저. 섞였으면 줄마다 따로 푼다 — 깨진 줄 하나 때문에 덩이 전체가 깨져 보이지 않게."""
    if enc:
        return raw.decode(enc, "replace"), "utf-16"
    for e in ("utf-8", "cp949"):
        try:
            return raw.decode(e), e
        except UnicodeDecodeError:
            continue
    out, seen = [], set()
    for ln in raw.split(b"\n"):
        for e in ("utf-8", "cp949"):
            try:
                out.append(ln.decode(e))
                if not ln.isascii():
                    seen.add(e)
                break
            except UnicodeDecodeError:
                continue
        else:
            out.append(ln.decode("utf-8", "replace"))
    return "\n".join(out), "·".join(sorted(seen, reverse=True)) or "utf-8?"


class _LogFile:
    """보통 파일·압축(.gz)·UTF-16 을 같은 방식으로 — read(자리, 길이), size, enc, nl(줄바꿈 바이트), unit(글자 바이트)."""

    def __init__(self, full):
        if not os.path.isfile(full):
            raise ValueError("파일이 없습니다 — " + full)
        st = os.stat(full)
        self.full, self.mtime, self.data = full, st.st_mtime, None
        if full.lower().endswith(".gz"):
            key = (full, st.st_size, st.st_mtime)
            if _gz.get("key") != key:
                import gzip
                import zlib
                try:
                    with gzip.open(full, "rb") as f:
                        got = f.read(LOG_GZ + 1)
                except (OSError, EOFError, zlib.error) as e:
                    raise ValueError("압축 로그를 풀지 못했습니다 — %s" % e)
                if len(got) > LOG_GZ:
                    raise ValueError("푼 크기가 300MB 를 넘는 압축 로그입니다 — 직접 풀어서 열어 주세요")
                _gz.clear()
                _gz.update(key=key, data=got)
            self.data = _gz["data"]
        self.size = st.st_size if self.data is None else len(self.data)
        bom = self.read(0, 2)
        self.enc = {b"\xff\xfe": "utf-16-le", b"\xfe\xff": "utf-16-be"}.get(bom, "")
        self.unit = 2 if self.enc else 1
        self.nl = "\n".encode(self.enc) if self.enc else b"\n"

    def read(self, at, n):
        if self.data is not None:
            return self.data[at:at + n]
        try:
            with open(self.full, "rb") as f:
                f.seek(at)
                return f.read(n)
        except OSError as e:
            raise ValueError("로그를 읽지 못했습니다 — %s" % e)

    def sig(self, n=128):
        import zlib
        raw = self.read(0, n)
        return "%d:%d" % (len(raw), zlib.crc32(raw))

    def same(self, sig):
        """첫머리가 그대로인가 — 크기가 같거나 더 큰 새 파일로 갈린 것도 알아챈다."""
        n = str(sig or "").split(":")[0]
        return not n.isdigit() or self.sig(min(int(n), 128)) == sig

    def find(self, raw, right=False):
        """줄바꿈 자리(글자 경계에 맞는 것만), 없으면 -1."""
        i = raw.rfind(self.nl) if right else raw.find(self.nl)
        while i >= 0 and i % self.unit:
            i = raw.rfind(self.nl, 0, i + self.unit - 1) if right else raw.find(self.nl, i + 1)
        return i


def log_read(full, frm=-1, before=None, maxb=LOG_CHUNK, now=None, sig=""):
    """로그 파일 한 덩이. frm<0 = 끝에서 maxb · frm>=0 = 거기부터 새로 붙은 것(최대 4배) · before = 그 앞 maxb.
    줄 경계에 맞춰 자른다 — 처음·앞쪽 읽기는 첫 반쪽 줄을 버리고, 끝에 막 쓰는 중인 반쪽 줄(2초 안)은 다음 번으로 미룬다.
    파일이 줄었거나 첫머리가 달라졌으면(새 파일로 갈림·비움) rotated=True 로 끝에서 다시. sig = 지난번에 준 첫머리 표시."""
    F = _LogFile(full)
    size, rotated, u = F.size, False, F.unit
    ev = lambda x: x - x % u                                                                     # noqa: E731 — 글자 경계
    if before is not None:
        end = ev(max(0, min(int(before), size)))
        start = ev(max(0, end - maxb))
    elif frm < 0 or frm > size or not F.same(sig):
        rotated = frm >= 0
        start, end = ev(max(0, size - maxb)), ev(size)
    else:
        start, end = ev(frm), ev(min(size, frm + maxb * 4))
    raw, n = F.read(start, end - start), len(F.nl)
    if start > 0 and (before is not None or frm < 0 or rotated):
        i = F.find(raw)
        if i >= 0 and (before is None or i + n < len(raw)):
            raw, start = raw[i + n:], start + i + n
    if raw and before is None and not raw.endswith(F.nl) and (end < ev(size) or (now or time.time()) - F.mtime < 2):
        j = F.find(raw, True)
        if j >= 0:
            raw = raw[:j + n]
            end = start + len(raw)
        elif end >= ev(size):                                # 아직 한 줄이 덜 써졌다
            raw, end = b"", start
    if start == 0 and F.enc:
        raw = raw[2:]
    text, enc = _log_decode(raw, F.enc)
    return {"path": full, "size": size, "start": start, "end": end, "text": text, "enc": enc,
            "mtime": F.mtime, "rotated": rotated, "more": start > 0, "sig": F.sig()}


FIND_KEEP = 3000


def log_find(full, q, keep=FIND_KEEP, limit=60):
    """파일 전체에서 거르기에 맞는 줄 — 화면 tlFilter 와 같은 말(낱말 모두 · -빼기 · /정규식/i). 끝쪽 keep 개 → {hits:[[자리, 줄]], n, size, cut}.
    낱말은 바이트에서 먼저 찾고 맞은 줄만 풀어 본다(줄마다 풀면 큰 파일에서 몇 배 느리다)."""
    from collections import deque
    q = str(q or "").strip()
    m = re.match(r"^/(.+)/([imsu]*)$", q)
    rx = pre = None
    inc, exc = [], []
    if m:
        try:
            rx = re.compile(m.group(1), sum({"i": re.I, "m": re.M, "s": re.S}.get(c, 0) for c in set(m.group(2))))
        except re.error as e:
            raise ValueError("정규식 오류 — %s" % e)
    else:
        for w in q.lower().split():
            (exc if w.startswith("-") and len(w) > 1 else inc).append(w[1:] if w.startswith("-") and len(w) > 1 else w)
        if not inc and not exc:
            raise ValueError("찾을 말을 적어 주세요")
    F = _LogFile(full)
    if inc and all(ord(c) < 128 or c.lower() == c.upper() for c in max(inc, key=len)):
        w = max(inc, key=len)
        alts = {w.encode(F.enc)} if F.enc else {w.encode("utf-8"), w.encode("cp949", "ignore") or w.encode("utf-8")}
        pre = re.compile(b"|".join(re.escape(x) for x in alts), re.I)

    def test(s):
        if rx:
            return bool(rx.search(s))
        s = s.lower()
        return all(w in s for w in inc) and not any(w in s for w in exc)
    hits, n, at, t0, step, cut = deque(maxlen=keep), 0, 0, time.time(), 8 * 1024 * 1024, False
    size = F.size - F.size % F.unit
    while at < size:
        raw = F.read(at, min(step, size - at))
        if at + len(raw) < size:
            j = F.find(raw, True)
            if j >= 0:
                raw = raw[:j + len(F.nl)]
        if not raw:
            break
        if pre:
            last = -1
            for g in pre.finditer(raw):
                if g.start() < last:
                    continue
                a = F.find(raw[max(0, g.start() - 65536):g.start()], True)
                a = max(0, g.start() - 65536) + a + len(F.nl) if a >= 0 else max(0, g.start() - 65536)
                b = raw.find(F.nl, g.end())
                while b >= 0 and b % F.unit:
                    b = raw.find(F.nl, b + 1)
                b = len(raw) if b < 0 else b
                last = b
                s = _log_decode(raw[a:b], F.enc)[0].rstrip("\r")
                if test(s):
                    n += 1
                    hits.append([at + a, s[:20000]])
        else:
            p = at
            for k, s in enumerate(_log_decode(raw, F.enc)[0].split("\n") if F.enc else raw.split(b"\n")):
                ln = (len(s.encode(F.enc)) if F.enc else len(s)) + len(F.nl)
                x = (s if F.enc else _log_decode(s)[0]).rstrip("\r")
                if x and test(x):
                    n += 1
                    hits.append([p, x[:20000]])
                p += ln
                if not k % 5000 and time.time() - t0 > limit:
                    cut = True
                    break
        at += len(raw)
        if cut or time.time() - t0 > limit:
            cut = at < size
            break
    return {"hits": list(hits), "n": n, "size": F.size, "at": at, "cut": cut, "ms": int((time.time() - t0) * 1000)}


def log_dir(full, limit=60):
    """등록한 폴더 안 로그 파일(한 단계) — 최근 바뀐 순."""
    out = []
    try:
        for e in os.scandir(full):
            if e.is_file() and not e.name.startswith(".") and re.search(r"\.(log|txt|out|err)(\.\d+)?(\.gz)?$|log", e.name, re.I):
                st = e.stat()
                out.append({"name": e.name, "path": e.path, "size": st.st_size, "mtime": st.st_mtime})
    except OSError:
        return []
    out.sort(key=lambda x: -x["mtime"])
    return out[:limit]


def ai_log_prompt(d):
    """로그 줄에 대해 묻기 — 작업 폴더에서 읽기 도구만."""
    sel = str(d.get("sel") or "")[:AI_SEL_MAX]
    if not sel.strip():
        raise ValueError("고른 로그 줄이 비었습니다")
    path = str(d.get("path") or "")[:300]
    before = str(d.get("before") or "")[-4000:]
    q = str(d.get("q") or "").strip()[:4000] or "이 오류가 왜 났는지, 어디(파일·줄)를 보면 되는지, 어떻게 고치면 되는지 알려 주세요."
    return ("로그 파일 `%s` 에서 사용자가 고른 줄에 대한 질문입니다. 작업 폴더의 코드를 읽어 원인을 찾아도 됩니다(읽기만, 고치지 말 것).\n"
            "한국어로 핵심만 답하세요. 코드를 보여 줄 땐 ``` 블록으로.\n\n%s[고른 로그]\n```\n%s\n```\n\n[질문]\n%s\n"
            % (path, ("[바로 앞 로그 — 참고만]\n```\n%s\n```\n\n" % before) if before.strip() else "", sel, q))


def ai_prompt(kind, d):
    if kind == "log":
        return ai_log_prompt(d)
    if kind == "complete":
        return ai_complete_prompt(d)
    path, lang = str(d.get("path") or "")[:300], str(d.get("lang") or "")[:40]
    sel = str(d.get("sel") or "")[:AI_SEL_MAX]
    a = max(1, int(d.get("line") or 1))
    b = a + sel.count("\n")
    before, after = str(d.get("before") or "")[-6000:], str(d.get("after") or "")[:6000]
    q = str(d.get("q") or "").strip()[:4000]
    diag = [str(x)[:500] for x in (d.get("diag") or [])][:20]
    if not sel.strip():
        raise ValueError("고른 부분이 비었습니다")
    ctx = ("[앞 부분 — 참고만]\n```\n%s\n```\n\n" % before if before.strip() else "") + \
          "[고른 부분 — %s %d~%d번째 줄]\n```%s\n%s\n```\n" % (path, a, b, lang, sel if kind == "fix" else _numbered(sel, a)) + \
          ("\n[뒤 부분 — 참고만]\n```\n%s\n```\n" % after if after.strip() else "")
    errs = ("\n[편집기가 알려 준 오류·경고]\n" + "\n".join("- " + x for x in diag) + "\n") if diag else ""
    if kind == "ask":
        if not q:
            raise ValueError("물을 말을 적어 주세요")
        return ("작업 폴더의 파일 `%s` 에서 사용자가 고른 코드에 대한 질문입니다. 필요하면 폴더의 다른 파일을 읽어도 됩니다(읽기만, 고치지 말 것).\n"
                "한국어로 핵심만 답하세요. 코드를 보여 줄 땐 ``` 블록으로.\n\n%s%s\n[질문]\n%s\n" % (path, ctx, errs, q))
    if kind == "fix":
        want = q or ("아래 오류·경고를 없애 주세요" if diag else "버그·실수를 고쳐 주세요")
        return ("작업 폴더의 파일 `%s` 에서 고른 부분(%d~%d번째 줄)을 고쳐 주세요. 필요하면 다른 파일을 읽어도 됩니다(읽기만).\n"
                "규칙: 파일은 직접 고치지 마세요. 답은 **고른 부분을 통째로 대신할 코드**만 ``` 코드 블록 하나로 — 설명·줄 번호 없이, "
                "들여쓰기는 원래대로, 고른 부분 밖의 줄은 넣지 마세요. 바꿀 게 없으면 원래 코드를 그대로.\n\n%s%s\n[요청]\n%s\n"
                % (path, a, b, ctx, errs, want))
    raise ValueError("모르는 AI 요청입니다")


def ai_commit_prompt(root_path):
    """커밋 메시지 제안 — 마지막 커밋 대비 모든 바뀜(새 파일 포함). 고른 것만 볼 때는 commitpick.ai_prompt."""
    rc, _, _ = _g(root_path, "rev-parse", "--verify", "-q", "HEAD")
    base = ["HEAD"] if rc == 0 else ["--cached"]
    _, stat, _ = _g(root_path, "diff", *base, "--stat")
    _, diff, _ = _g(root_path, "diff", *base, "--no-color", "--no-ext-diff")
    _, new, _ = _g(root_path, "ls-files", "--others", "--exclude-standard")
    _, log, _ = _g(root_path, "log", "-12", "--format=%s")
    news = [x for x in new.splitlines() if x.strip()][:40]
    if not (diff.strip() or news):
        raise ValueError("커밋할 바뀐 것이 없습니다")
    extra = []
    for n in news[:8]:
        try:
            with open(resolve(root_path, n), "rb") as f:
                head = f.read(3000)
            if b"\0" not in head:
                extra.append("--- 새 파일 %s (앞부분)\n%s" % (n, head.decode("utf-8", "replace")))
        except (OSError, ValueError):
            pass
    body = diff[:AI_DIFF_MAX] + ("\n… (diff 가 길어 잘랐습니다)" if len(diff) > AI_DIFF_MAX else "")
    return ai_commit_ask(log, stat + (("\n새 파일: " + ", ".join(news)) if news else ""), body + "\n" + "\n\n".join(extra))


def ai_commit_ask(log, stat, body):
    return ("아래 바뀐 내용으로 git 커밋 메시지를 하나 써 주세요. 최근 커밋 메시지들의 언어·말투·형식을 따르세요.\n"
            "답은 메시지만 — 따옴표·코드 블록·머리말 없이. 첫 줄은 무엇을 왜 바꿨는지 요약, 필요하면 빈 줄 뒤 본문 몇 줄.\n\n"
            "[최근 커밋 메시지]\n%s\n\n[바뀐 파일]\n%s\n\n[diff]\n%s"
            % (log or "(없음)", stat, body))


def ai_code(text):
    """「고쳐 줘」 답에서 코드 블록 하나를 꺼낸다(없으면 None)."""
    m = re.search(r"```[^\n`]*\n(.*?)\n?```", str(text or ""), re.S)
    return m.group(1) if m else None


def ai_commit_text(text):
    t = str(text or "").strip()
    m = re.match(r"^```[^\n]*\n(.*?)\n?```$", t, re.S)
    return (m.group(1) if m else t).strip().strip('"').strip()


class AiRun:
    """claude -p 한 번(stream-json) — 글이 오는 대로 text 에 쌓고, 끝나면 result. 10분 넘으면 멈춘다."""
    RUNS = {}
    LOCK = threading.Lock()

    def __init__(self, argv, prompt, cwd, kind, cleanup=()):
        self.argv, self.prompt, self.cwd, self.kind, self.cleanup = argv, prompt, cwd, kind, list(cleanup)
        self.id = "%x%s" % (int(time.time() * 1000), os.urandom(2).hex())
        self.state, self.text, self.final, self.err, self.tools, self.t0, self.cost = "running", "", None, "", [], time.time(), None
        self.p, self.limit = None, 600
        with AiRun.LOCK:
            for k in [k for k, v in AiRun.RUNS.items() if v.state != "running" and time.time() - v.t0 > 3600]:
                AiRun.RUNS.pop(k, None)
            AiRun.RUNS[self.id] = self
        threading.Thread(target=self._go, daemon=True, name="ide-ai").start()

    def _go(self):
        err = []
        try:
            env = dict(os.environ, PYTHONIOENCODING="utf-8")
            self.p = subprocess.Popen(self.argv, cwd=self.cwd if os.path.isdir(self.cwd or "") else None, stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, creationflags=_NOWIN)
            threading.Thread(target=lambda: err.append(self.p.stderr.read()), daemon=True).start()
            threading.Thread(target=self._watch, daemon=True).start()
            self.p.stdin.write(self.prompt.encode("utf-8"))
            self.p.stdin.close()
            for raw in iter(self.p.stdout.readline, b""):
                try:
                    ev = json.loads(raw.decode("utf-8", "replace"))
                except ValueError:
                    continue
                self._event(ev)
            self.p.wait()
            if self.final is None and not self.err:
                self.err = (b"".join(err).decode("utf-8", "replace").strip() or "답을 받지 못했습니다")[-800:]
        except (OSError, ValueError, subprocess.SubprocessError) as e:
            self.err = str(e)
        finally:
            self.state = "error" if self.err else "done"
            for c in self.cleanup:
                try:
                    os.remove(c)
                except OSError:
                    pass

    def _event(self, ev):
        t = ev.get("type")
        if t == "stream_event":
            e = ev.get("event") or {}
            if e.get("type") == "content_block_start" and (e.get("content_block") or {}).get("type") == "text" and self.text and not self.text.endswith("\n\n"):
                self.text += "\n\n"
            elif e.get("type") == "content_block_delta" and (e.get("delta") or {}).get("type") == "text_delta":
                self.text += str(e["delta"].get("text") or "")
        elif t == "assistant":
            for c in ((ev.get("message") or {}).get("content") or []):
                if c.get("type") == "tool_use":
                    inp = c.get("input") or {}
                    what = inp.get("file_path") or inp.get("pattern") or inp.get("path") or ""
                    self.tools = (self.tools + ["%s %s" % (c.get("name"), str(what)[-80:])])[-6:]
        elif t == "rate_limit_event":                          # ⑪ 구독 한도
            usagemeter.put(usagemeter.from_event(ev.get("rate_limit_info")))
        elif t == "result":
            if ev.get("is_error"):
                self.err = str(ev.get("result") or ev.get("subtype") or "오류")[:800]
            else:
                self.final = str(ev.get("result") or "")
            self.cost = ev.get("total_cost_usd")

    def _watch(self):
        while self.p and self.p.poll() is None:
            if time.time() - self.t0 > self.limit:
                self.err = "%d분이 넘어 멈췄습니다" % (self.limit // 60)
                self.p.kill()
                return
            time.sleep(1)

    def stop(self):
        if self.p and self.p.poll() is None:
            self.err = "멈췄습니다"
            self.p.kill()

    def info(self):
        r = {"id": self.id, "kind": self.kind, "state": self.state, "text": (self.final if self.final is not None else self.text)[-60000:],
             "tools": self.tools, "err": self.err, "sec": round(time.time() - self.t0, 1), "cost": self.cost}
        if self.state == "done" and self.kind == "fix":
            r["code"] = ai_code(self.final)
        if self.state == "done" and self.kind == "complete":
            r["code"] = ai_completion(self.final)
        if self.state == "done" and self.kind == "commit":
            r["text"] = ai_commit_text(self.final)
        return r
