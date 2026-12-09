# -*- coding: utf-8 -*-
"""D&C 작업대(IDE) 1단계 — 작업 폴더 안의 파일 트리·파일 읽기 (설계 IDE-DESIGN.md).

보안: 메신저 서버는 127.0.0.1 만 받고(Host 검사), 작업대 API 는 화면 토큰(X-Token)과 설정 「작업대」 켜짐일 때만 chat.py 가 부른다.
여기서는 **등록된 작업 폴더(root) 밖은 못 보게** 경로를 실제 경로(realpath)로 풀어 검사하고, .git 안은 숨긴다.
"""
import hashlib
import os
import re
import subprocess
import time

IS_WIN = os.name == "nt"
_NOWIN = 0x08000000 if IS_WIN else 0
LIST_MAX = 3000                          # 한 폴더에 보여 줄 항목 수
READ_MAX = 2 * 1024 * 1024               # 읽기 한도(바이트)
HIDE = {".git"}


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
    if any(p == ".." for p in parts) or any(p in HIDE for p in parts) or (parts and os.path.isabs(rel)) or ":" in rel:
        raise ValueError("작업 폴더 밖은 볼 수 없습니다")
    base = _norm(root_path)
    full = os.path.join(root_path, *parts) if parts else root_path
    real = _norm(full)
    if real != base and not real.startswith(base.rstrip("\\/") + os.sep):
        raise ValueError("작업 폴더 밖은 볼 수 없습니다(링크가 밖을 가리킴)")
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
                    code = "?" if x == "?" else "U" if "U" in (x, y) else "D" if "D" in (x, y) else "A" if x == "A" else "R" if x == "R" else "M"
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
    if st.st_size > READ_MAX:
        raise ValueError("파일이 너무 큽니다(%dKB — 2MB 까지)" % (st.st_size // 1024))
    with open(full, "rb") as f:
        raw = f.read()
    return dict(base, **decode(raw))


def decode(raw):
    """바이트 → {text, encoding, bom, eol} · 이진이면 {binary: True}."""
    if b"\0" in raw[:8192]:
        return {"binary": True}
    eol = "crlf" if b"\r\n" in raw[:65536] else "lf"
    for enc in ("utf-8-sig", "cp949"):
        try:
            return {"text": raw.decode(enc), "encoding": "utf-8" if enc == "utf-8-sig" else enc,
                    "bom": raw.startswith(b"\xef\xbb\xbf"), "eol": eol}
        except UnicodeDecodeError:
            continue
    return {"text": raw.decode("utf-8", "replace"), "encoding": "utf-8?", "bom": False, "eol": eol}


def _encode(text, encoding="utf-8", bom=False, eol="lf"):
    """글 → 바이트 — 읽을 때의 인코딩·BOM·줄바꿈 그대로(저장·덩어리 받기가 같이 쓴다)."""
    text = str(text or "").replace("\r\n", "\n")
    if eol == "crlf":
        text = text.replace("\n", "\r\n")
    if encoding == "cp949":
        try:
            data = text.encode("cp949")
        except UnicodeEncodeError as e:
            raise ValueError("CP949 로 저장할 수 없는 글자가 있습니다: %r" % text[e.start:e.end])
    else:
        data = (b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8")
    if len(data) > READ_MAX:
        raise ValueError("2MB 넘게는 저장하지 않습니다")
    return data


class Conflict(ValueError):
    """읽은 뒤 다른 곳(claude·다른 편집기)에서 파일이 바뀜."""


BACKUP_KEEP = 300


def write_file(root_path, rel, text, base_mtime_ns, encoding="utf-8", bom=False, eol="lf", backup_dir="", force=False):
    """저장 — 읽을 때 받은 mtime_ns 와 지금이 다르면 Conflict(force 면 덮어씀). 덮기 전 원래 바이트를 backup_dir 에 남긴다.
    인코딩·BOM·줄바꿈은 읽을 때 것을 그대로 지킨다(CP949 PHP 를 UTF-8 로 바꿔 버리지 않게). 새 파일 만들기는 아직 안 한다."""
    full = resolve(root_path, rel)
    if not os.path.isfile(full):
        raise ValueError("없는 파일입니다(새 파일 만들기는 아직 안 됩니다)")
    st = os.stat(full)
    if not force and str(st.st_mtime_ns) != str(base_mtime_ns or ""):
        raise Conflict("읽은 뒤 다른 곳에서 이 파일이 바뀌었습니다")
    data = _encode(text, encoding, bom, eol)
    with open(full, "rb") as f:
        old = f.read()
    if old == data:
        return {"mtime_ns": str(st.st_mtime_ns), "mtime": int(st.st_mtime), "size": st.st_size, "same": True}
    if backup_dir:
        os.makedirs(backup_dir, exist_ok=True)
        name = "%s-%s" % (time.strftime("%Y%m%d-%H%M%S"), os.path.basename(full))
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


def find(root_path, q, mode="name", case=False, word=False, regex=False):
    """이름 찾기(경로에 q, 이름에 들어 있으면 앞으로) · 내용 찾기(줄마다, 기본은 대소문자 무시) → {items, more, cut}.
    내용 찾기 옵션 — case: 대소문자 구분 · word: 낱말 단위 · regex: 정규식(파이썬 re)."""
    q = str(q or "") if regex else str(q or "").strip()
    if len(q.strip()) < (1 if mode == "name" else 2):
        return {"items": [], "more": False}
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
    return {"git": True, "branch": br, "upstream": up, "ahead": ahead, "behind": behind, "dirty": len(st),
            "files": [{"path": p, "git": g} for p, g in sorted(st.items())[:50]]}


def git_commit(root_path, message):
    """바뀐 것 전부 add -A → commit. 작업대의 「커밋」 단추(확인 창 뒤)만 부른다."""
    message = str(message or "").strip()
    if not message:
        raise ValueError("커밋 메시지를 적어 주세요")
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
    mode = ls.split()[0] if ls else ("100755" if not IS_WIN and os.access(full, os.X_OK) else "100644")
    code, _o, err = _g(root_path, "update-index", "--add", "--cacheinfo", "%s,%s,%s" % (mode, sha, rel))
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


LANG = {".py": "python", ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript", ".ts": "typescript", ".tsx": "typescript",
        ".jsx": "javascript", ".json": "json", ".html": "html", ".htm": "html", ".css": "css", ".scss": "scss", ".less": "less",
        ".md": "markdown", ".php": "php", ".java": "java", ".cs": "csharp", ".go": "go", ".rs": "rust", ".sql": "sql",
        ".xml": "xml", ".yml": "yaml", ".yaml": "yaml", ".sh": "shell", ".ps1": "powershell", ".bat": "bat", ".cmd": "bat",
        ".c": "c", ".h": "cpp", ".cpp": "cpp", ".kt": "kotlin", ".rb": "ruby", ".swift": "swift", ".ini": "ini", ".toml": "ini",
        ".dockerfile": "dockerfile", ".vue": "html", ".svelte": "html"}


def lang_of(name):
    n = str(name or "").lower()
    if n == "dockerfile":
        return "dockerfile"
    return LANG.get(os.path.splitext(n)[1], "plaintext")
