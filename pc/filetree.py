"""작업대 파일 나무(12-23) — 새 폴더 · 이름 바꾸기·옮기기 · 복사본 · 지우기(휴지통) · 되살리기. 새 파일은 ide.create_file.

지우기는 파일을 없애지 않고 LOCALDATA\\ide-trash\\<id>\\ 로 옮긴다(파일 그대로 — 큰 파일·이진·폴더째). KEEP_DAYS 가 지나면 비운다.
모든 경로는 ide.resolve 로 작업 폴더 안인지 보고, 작업 폴더 자체와 .git 안은 손대지 않는다.
"""
import errno
import json
import os
import re
import secrets
import shutil
import stat
import time

import ide

KEEP_DAYS = 30
BAD = re.compile(r'[<>:"|?*\x00-\x1f]')
RESERVED = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", re.I)


def clean(rel):
    """화면이 보낸 상대 경로 → 정리한 경로. 빈 경로(작업 폴더 자체)·못 쓰는 이름은 ValueError."""
    parts = [p for p in str(rel or "").replace("\\", "/").split("/") if p not in ("", ".")]
    if not parts:
        raise ValueError("작업 폴더 자체는 바꾸거나 지울 수 없습니다")
    for p in parts:
        if p == ".." or BAD.search(p) or p != p.strip() or p.endswith(".") or RESERVED.match(p) or len(p) > 200:
            raise ValueError("쓸 수 없는 이름입니다: %s" % p)
        if p.lower() == ".git":
            raise ValueError(".git 안은 손대지 않습니다")
    return "/".join(parts)


def _full(root, rel):
    rel = clean(rel)
    full = ide.resolve(root, rel)
    inside = os.path.relpath(os.path.realpath(full), os.path.realpath(root)).replace("\\", "/").lower().split("/")
    if ".git" in inside:                                       # 짧은 이름(GIT~1)·링크로 돌아 들어온 것
        raise ValueError(".git 안은 손대지 않습니다")
    return rel, full


def _busy(e, rel):
    if isinstance(e, PermissionError):
        return ValueError("다른 프로그램이 쓰고 있어 못 했습니다 — 그 파일이나 폴더를 쓰는 창·터미널을 닫고 다시 해 주세요: %s" % rel)
    return ValueError("못 했습니다: %s" % (e.strerror or e))


def mkdir(root, rel):
    rel, full = _full(root, rel)
    if os.path.lexists(full):
        raise ValueError("이미 있는 이름입니다: %s" % rel)
    try:
        os.makedirs(full)
    except OSError as e:
        raise _busy(e, rel)
    return {"path": rel, "dir": True}


def move(root, a, b):
    """이름 바꾸기·옮기기 — 있는 것은 덮지 않는다(대소문자만 바꾸는 건 된다)."""
    a, src = _full(root, a)
    b, dst = _full(root, b)
    if a == b:
        raise ValueError("같은 이름입니다")
    if not os.path.lexists(src):
        raise ValueError("없는 파일입니다: %s" % a)
    if os.path.lexists(dst) and os.path.normcase(dst) != os.path.normcase(src):
        raise ValueError("이미 있는 이름입니다: %s" % b)
    if (os.path.normcase(dst) + os.sep).startswith(os.path.normcase(src) + os.sep) and os.path.normcase(dst) != os.path.normcase(src):
        raise ValueError("폴더를 자기 안으로 옮길 수 없습니다")
    try:
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        os.rename(src, dst)
    except OSError as e:
        raise _busy(e, a)
    ide._GIT.pop(root, None)
    return {"path": b, "from": a, "dir": os.path.isdir(dst)}


def copy(root, a):
    """같은 폴더에 복사본 — 「이름 - 복사본.확장자」."""
    a, src = _full(root, a)
    if not os.path.isfile(src):
        raise ValueError("파일만 복사본을 만들 수 있습니다")
    stem, ext = os.path.splitext(a)
    for i in range(1, 100):
        b, dst = _full(root, "%s - 복사본%s%s" % (stem, "" if i == 1 else " %d" % i, ext))
        if not os.path.lexists(dst):
            break
    else:
        raise ValueError("복사본이 너무 많습니다")
    try:
        shutil.copy2(src, dst)
    except OSError as e:
        raise _busy(e, a)
    ide._GIT.pop(root, None)
    return {"path": b}


# ---------------------------------------------------------------- 휴지통
def _rmtree(p):
    def again(fn, path, _e):                                   # 읽기 전용(git 객체 따위)은 풀고 한 번 더
        try:
            os.chmod(path, stat.S_IWRITE)
            fn(path)
        except OSError:
            pass
    shutil.rmtree(p, onerror=again)


def _shift(src, dst):
    """옮기기 — 다른 드라이브면 다 베낀 뒤에만 원래 것을 지운다."""
    try:
        os.rename(src, dst)
        return
    except OSError as e:
        if e.errno != errno.EXDEV and getattr(e, "winerror", 0) != 17:
            raise
    isdir = os.path.isdir(src) and not os.path.islink(src)
    try:
        shutil.copytree(src, dst, symlinks=True) if isdir else shutil.copy2(src, dst, follow_symlinks=False)
    except (OSError, shutil.Error):
        _rmtree(dst) if isdir else os.path.lexists(dst) and os.remove(dst)
        raise ValueError("휴지통으로 옮기지 못했습니다 — 원래 자리에 그대로 있습니다")
    _rmtree(src) if isdir else os.remove(src)


def _meta(base, tid):
    if not re.fullmatch(r"\d{14}-[0-9a-f]{8}", str(tid or "")):
        raise ValueError("휴지통에 없습니다")
    try:
        with open(os.path.join(base, tid, "meta.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        raise ValueError("휴지통에 없습니다")


def trash(root, paths, base):
    """여러 개를 휴지통으로 → {items: [{id, path, dir}], errors: [..]}. 고른 폴더 안의 것을 같이 골랐으면 폴더만."""
    rels = sorted({clean(p) for p in paths or []})
    if not rels:
        raise ValueError("지울 것이 없습니다")
    rels = [r for r in rels if not any(r.startswith(o + "/") for o in rels)]
    prune(base)
    out, errs = [], []
    for rel in rels:
        try:
            rel, full = _full(root, rel)
            if not os.path.lexists(full):
                raise ValueError("없는 파일입니다: %s" % rel)
            tid = time.strftime("%Y%m%d%H%M%S") + "-" + secrets.token_hex(4)
            d = os.path.join(base, tid)
            isdir = os.path.isdir(full)
            os.makedirs(d)
            with open(os.path.join(d, "meta.json"), "w", encoding="utf-8") as f:
                json.dump({"root": os.path.abspath(root), "path": rel, "dir": isdir, "t": time.time()}, f, ensure_ascii=False)
            try:
                _shift(full, os.path.join(d, "item"))
            except (OSError, ValueError) as e:
                if not os.path.lexists(os.path.join(d, "item")):
                    _rmtree(d)
                raise e if isinstance(e, ValueError) else _busy(e, rel)
            out.append({"id": tid, "path": rel, "dir": isdir})
        except ValueError as e:
            errs.append(str(e))
    ide._GIT.pop(root, None)
    if not out:
        raise ValueError(errs[0])
    return {"items": out, "errors": errs}


def restore(root, tid, base):
    """원래 자리로 — 그 자리에 같은 이름이 있으면 거절."""
    m = _meta(base, tid)
    if os.path.normcase(m["root"]) != os.path.normcase(os.path.abspath(root)):
        raise ValueError("다른 작업 폴더에서 지운 것입니다")
    rel, full = _full(root, m["path"])
    if os.path.lexists(full):
        raise ValueError("같은 이름이 이미 있어 되살리지 않았습니다: %s" % rel)
    try:
        os.makedirs(os.path.dirname(full), exist_ok=True)
        _shift(os.path.join(base, tid, "item"), full)
    except OSError as e:
        raise _busy(e, rel)
    _rmtree(os.path.join(base, tid))
    ide._GIT.pop(root, None)
    return {"path": rel, "dir": m["dir"]}


def listing(root, base):
    out = []
    for tid in sorted(os.listdir(base), reverse=True) if os.path.isdir(base) else []:
        try:
            m = _meta(base, tid)
        except ValueError:
            continue
        if os.path.normcase(m["root"]) == os.path.normcase(os.path.abspath(root)) and os.path.lexists(os.path.join(base, tid, "item")):
            out.append({"id": tid, "path": m["path"], "dir": m["dir"], "t": m["t"]})
    return {"list": out[:300], "days": KEEP_DAYS}


def prune(base, now=None):
    for tid in os.listdir(base) if os.path.isdir(base) else []:
        try:
            if (now or time.time()) - float(_meta(base, tid)["t"]) > KEEP_DAYS * 86400:
                _rmtree(os.path.join(base, tid))
        except (ValueError, KeyError, TypeError):
            continue
