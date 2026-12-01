# -*- coding: utf-8 -*-
"""D&C 작업대(IDE) 1단계 — 작업 폴더 안의 파일 트리·파일 읽기 (설계 IDE-DESIGN.md).

보안: 메신저 서버는 127.0.0.1 만 받고(Host 검사), 작업대 API 는 화면 토큰(X-Token)과 설정 「작업대」 켜짐일 때만 chat.py 가 부른다.
여기서는 **등록된 작업 폴더(root) 밖은 못 보게** 경로를 실제 경로(realpath)로 풀어 검사하고, .git 안은 숨긴다.
"""
import os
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
        out.append({"key": "r%d" % len(out), "name": str(name or os.path.basename(path.rstrip("\\/")) or path),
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
    base = {"path": str(rel or "").replace("\\", "/").strip("/"), "size": st.st_size, "mtime": int(st.st_mtime)}
    if st.st_size > READ_MAX:
        raise ValueError("파일이 너무 큽니다(%dKB — 2MB 까지)" % (st.st_size // 1024))
    with open(full, "rb") as f:
        raw = f.read()
    if b"\0" in raw[:8192]:
        return dict(base, binary=True)
    for enc in ("utf-8-sig", "cp949"):
        try:
            return dict(base, text=raw.decode(enc), encoding="utf-8" if enc == "utf-8-sig" else enc)
        except UnicodeDecodeError:
            continue
    return dict(base, text=raw.decode("utf-8", "replace"), encoding="utf-8?")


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
