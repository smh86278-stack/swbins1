"""맡긴 일 체크포인트 — 「이 작업 전으로 되돌리기」(2026-11-26, Conductor·opcode 결).

작업 폴더가 git 저장소면 claude -p 직전(before)·끝난 뒤(after)의 파일 상태를 refs/dnc/<작업 id>/<before|after> 에 남긴다.
임시 인덱스(GIT_INDEX_FILE)로만 만들므로 사용자의 작업 트리·인덱스·브랜치는 건드리지 않고, 브랜치가 아니라 push 에도 안 실린다.
되돌리기는 before→after 사이에 바뀐 경로만, 지금 파일이 after 와 같을 때만 before 로 돌린다(그 뒤 사람이 또 고친 파일은 건너뛰고 알린다).
되돌리기 직전 상태는 refs/dnc/<id>/undo 에 남겨 「↷ 다시 적용」(redo)으로 되살린다(12-15).
inbox-worker.ps1 의 Save-DncCheckpoint 도 같은 이름·같은 방식으로 남긴다.
12-15 git 저장소가 아닌 폴더도 — 「숨김 저장소」 %LOCALAPPDATA%\DispatchChat\shadow\<폴더 경로 sha1 앞 20자>.git(bare)에
--git-dir/--work-tree 로 같은 refs 를 남긴다. 작업 폴더엔 아무것도 안 생긴다. 드라이브 맨 위·사용자 폴더 자체·윈도/프로그램 폴더,
파일 2만 개·300MB 를 넘는 폴더는 건너뛴다(node_modules·.venv 같은 폴더는 세지도 남기지도 않음). 폴더 경로 → 이름 규칙은 PS 쪽과 같아야 한다.
"""
import hashlib
import os
import re
import subprocess
import tempfile
import uuid

TAGS = ("before", "after", "undo")    # undo = 되돌리기 직전 상태(다시 적용용)
KEEP = 40                       # 저장소마다 남기는 작업 수(작업마다 before·after 둘)
ID_RE = re.compile(r"[\w\-]{1,80}")
WRITE_RE = re.compile(r"^(Edit|Write|MultiEdit|NotebookEdit|Bash)\b")
_NOWIN = 0x08000000 if os.name == "nt" else 0
SHADOW_DIR = os.environ.get("DNC_SHADOW_DIR") or os.path.join(
    os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "Library", "Application Support"), "DispatchChat", "shadow")   # 맥은 Application Support
SHADOW_MAX_FILES = 20000
SHADOW_MAX_BYTES = 300 * 1024 * 1024
SHADOW_SKIP = ("node_modules", ".venv", "venv", "__pycache__", ".git", ".svn", ".hg", ".idea", ".vs", ".gradle", ".cache",
               ".mypy_cache", ".pytest_cache", ".tox", "target", "dist", "build", ".next", ".nuxt", "vendor")
_GITDIR = {}                    # 폴더(normcase) → 숨김 저장소 경로
_ENV = {"GIT_AUTHOR_NAME": "D&C", "GIT_AUTHOR_EMAIL": "dnc@localhost", "GIT_COMMITTER_NAME": "D&C",
        "GIT_COMMITTER_EMAIL": "dnc@localhost", "GIT_TERMINAL_PROMPT": "0"}


def writes(tools):
    """파일을 바꿀 수 있는 작업인가(읽기 지시엔 스냅샷을 뜨지 않는다)."""
    return any(WRITE_RE.match(str(t)) for t in tools or [])


def _key(folder):
    return os.path.normcase(os.path.abspath(folder)).rstrip("\\/")


def shadow_path(folder):
    """그 폴더의 숨김 저장소 경로(있든 없든). PS: 전체 경로 소문자·끝 \ 뗌 → UTF-8 sha1 앞 20자."""
    return os.path.join(SHADOW_DIR, hashlib.sha1(_key(folder).encode("utf-8")).hexdigest()[:20] + ".git")


def _git(cwd, *args, env=None, data=None, timeout=120):
    e = dict(os.environ, **_ENV)
    for k in ("GIT_INDEX_FILE", "GIT_DIR", "GIT_WORK_TREE"):
        e.pop(k, None)
    if env:
        e.update(env)
    gd = _GITDIR.get(_key(cwd)) if cwd else None
    head = ["git", "--git-dir=" + gd, "--work-tree=" + cwd] if gd else ["git", "-C", cwd]
    try:
        p = subprocess.run(head + list(args), input=data, capture_output=True, timeout=timeout,
                           env=e, creationflags=_NOWIN, cwd=cwd if gd else None)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout if p.returncode == 0 else None


def _txt(b):
    return b.decode("utf-8", "replace").strip() if b is not None else None


def top(folder):
    if not folder or not os.path.isdir(folder):
        return None
    return _txt(_git(folder, "rev-parse", "--show-toplevel")) or None


def _shadow_ok(folder):
    """숨김 저장소로 남겨도 되는 폴더인가 — 너무 넓거나 큰 폴더는 아니다."""
    p = os.path.abspath(folder)
    if os.path.dirname(p) == p:                                   # 드라이브 맨 위
        return False
    bad = [os.path.expanduser("~"), os.environ.get("SystemRoot") or "", os.environ.get("ProgramFiles") or "",
           os.environ.get("ProgramFiles(x86)") or "", os.environ.get("ProgramData") or "", SHADOW_DIR]
    k = _key(p)
    for b in bad:
        if not b:
            continue
        bk = _key(b)
        if k == bk or (b != bad[0] and k.startswith(bk + os.sep)) or bk.startswith(k + os.sep):
            return False                                          # 사용자 폴더 자체 · 시스템 폴더 안 · 숨김 저장소를 품은 폴더
    files, size, stack = 0, 0, [p]
    while stack:
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                for en in it:
                    try:
                        if en.is_dir(follow_symlinks=False):
                            if en.name.lower() not in SHADOW_SKIP:
                                stack.append(en.path)
                        elif en.is_file(follow_symlinks=False):
                            files += 1
                            size += en.stat(follow_symlinks=False).st_size
                            if files > SHADOW_MAX_FILES or size > SHADOW_MAX_BYTES:
                                return False
                    except OSError:
                        continue
        except OSError:
            continue
    return True


def _shadow_init(gd, folder):
    os.makedirs(SHADOW_DIR, exist_ok=True)
    try:
        r = subprocess.run(["git", "init", "-q", "--bare", gd], capture_output=True, timeout=60, creationflags=_NOWIN)
    except (OSError, subprocess.SubprocessError):
        return False
    if r.returncode != 0:
        return False
    for k, v in (("core.autocrlf", "false"), ("core.quotepath", "false"), ("gc.auto", "0")):
        subprocess.run(["git", "--git-dir=" + gd, "config", k, v], capture_output=True, timeout=30, creationflags=_NOWIN)
    try:
        os.makedirs(os.path.join(gd, "info"), exist_ok=True)
        with open(os.path.join(gd, "info", "exclude"), "w", encoding="utf-8") as f:
            f.write("".join("%s/\n" % n for n in SHADOW_SKIP))
        with open(os.path.join(gd, "dnc-folder.txt"), "w", encoding="utf-8") as f:
            f.write(os.path.abspath(folder))
    except OSError:
        return False
    return True


def root_of(folder, create=False):
    """체크포인트를 남기는 곳 — git 저장소면 그 꼭대기, 아니면 숨김 저장소를 쓰는 그 폴더(없고 create 면 만든다). 못 쓰면 None."""
    t = top(folder)
    if t:
        return t
    if not folder or not os.path.isdir(folder):
        return None
    p = os.path.abspath(folder).rstrip("\\/") or os.path.abspath(folder)
    gd = shadow_path(p)
    if os.path.isfile(os.path.join(gd, "HEAD")):
        if create and not _shadow_ok(p):                          # 그새 너무 커졌으면 새로 남기지 않는다
            return None
        _GITDIR[_key(p)] = gd
        return p
    if not create or not _shadow_ok(p) or not _shadow_init(gd, p):
        return None
    _GITDIR[_key(p)] = gd
    return p


def is_shadow(root):
    return bool(root) and _key(root) in _GITDIR


def ref(job_id, tag):
    return "refs/dnc/%s/%s" % (job_id, tag)


def snap(folder, job_id, tag):
    """지금 파일 상태를 refs/dnc/<id>/<tag> 에 남긴다 → 커밋 해시(저장소가 아니거나 실패하면 None)."""
    if not ID_RE.fullmatch(str(job_id or "")) or tag not in TAGS:
        return None
    root = root_of(folder, create=(tag == "before"))
    if not root:
        return None
    idx = os.path.join(tempfile.gettempdir(), "dnc-idx-%s" % uuid.uuid4().hex)
    env = {"GIT_INDEX_FILE": idx}
    try:
        head = _txt(_git(root, "rev-parse", "--verify", "-q", "HEAD"))
        if head and _git(root, "read-tree", "HEAD", env=env) is None:
            return None
        if _git(root, "add", "-A", env=env, timeout=300) is None:
            return None
        tree = _txt(_git(root, "write-tree", env=env))
        if not tree:
            return None
        c = _txt(_git(root, "commit-tree", tree, *(["-p", head] if head else []), "-m", "D&C %s %s" % (job_id, tag)))
        if not c or _git(root, "update-ref", ref(job_id, tag), c) is None:
            return None
        if tag == "after":
            prune(root)
        return c
    finally:
        for f in (idx, idx + ".lock"):
            try:
                os.remove(f)
            except OSError:
                pass


def prune(root, keep=KEEP):
    """작업이 keep 개를 넘으면 오래된 작업의 refs 를 지운다."""
    out = _txt(_git(root, "for-each-ref", "--sort=-creatordate", "--format=%(refname)", "refs/dnc/"))
    if not out:
        return 0
    jobs, gone = [], 0
    for r in out.splitlines():
        j = r.split("/")[2] if r.count("/") >= 3 else ""
        if j and j not in jobs:
            jobs.append(j)
    for j in jobs[keep:]:
        for tag in TAGS:
            if _rev(root, ref(j, tag)) and _git(root, "update-ref", "-d", ref(j, tag)) is not None:
                gone += 1
    if gone and is_shadow(root):                    # 숨김 저장소는 D&C 것만 들었으니 지운 스냅샷 내용도 바로 비운다
        _git(root, "-c", "gc.pruneExpire=now", "-c", "gc.reflogExpire=now", "-c", "gc.reflogExpireUnreachable=now", "gc", "-q", timeout=300)
    return gone


def _rev(root, name):
    return _txt(_git(root, "rev-parse", "--verify", "-q", name + "^{commit}"))


def info(folder, job_id):
    """화면용 — {"repo": 저장소인가, "before": 있나, "after": 있나, "n": 바뀐 파일 수}."""
    out = {"repo": False, "shadow": False, "before": False, "after": False, "undo": False, "n": 0}
    if not ID_RE.fullmatch(str(job_id or "")):
        return out
    root = root_of(folder)
    if not root:
        return out
    out["repo"] = True
    out["shadow"] = is_shadow(root)
    b, a = _rev(root, ref(job_id, "before")), _rev(root, ref(job_id, "after"))
    out["before"], out["after"] = bool(b), bool(a)
    out["undo"] = bool(_rev(root, ref(job_id, "undo")))
    if b and a:
        out["n"] = len(changes(root, b, a))
    return out


def changes(root, b, a):
    """before→after 사이에 바뀐 [(상태, 경로)] — 경로는 저장소 기준(/)."""
    raw = _git(root, "diff-tree", "-r", "--no-renames", "--name-status", "-z", b, a)
    if raw is None:
        return []
    parts = raw.decode("utf-8", "replace").split("\0")
    return [(parts[i], parts[i + 1]) for i in range(0, len(parts) - 1, 2) if parts[i]]


def _blob(root, commit, path):
    return _txt(_git(root, "rev-parse", "--verify", "-q", "%s:%s" % (commit, path)))


def restore(folder, job_id):
    """그 작업이 바꾼 파일을 작업 전으로 → {"ok", "reverted": [...], "removed": [...], "skipped": [{path, why}]}."""
    if not ID_RE.fullmatch(str(job_id or "")):
        raise ValueError("작업 번호가 올바르지 않습니다")
    root = root_of(folder)
    if not root:
        raise ValueError("이 폴더엔 체크포인트가 없습니다(너무 큰 폴더이거나 이 기능 전에 끝난 작업)")
    b, a = _rev(root, ref(job_id, "before")), _rev(root, ref(job_id, "after"))
    if not (b and a):
        raise ValueError("이 작업의 체크포인트가 없습니다(수정 허용 작업이 끝난 뒤에만 생깁니다)")
    if _rev(root, ref(job_id, "undo")):
        raise ValueError("이미 되돌린 작업입니다 — 「↷ 다시 적용」을 먼저 하세요")
    if not snap(root, job_id, "undo"):              # 되돌리기 직전 상태 — 「↷ 다시 적용」용
        raise ValueError("되돌리기 전 상태를 남기지 못했습니다(git 오류)")
    reverted, removed, skipped = [], [], []
    idx = os.path.join(tempfile.gettempdir(), "dnc-idx-%s" % uuid.uuid4().hex)
    env = {"GIT_INDEX_FILE": idx}
    try:
        for st, path in changes(root, b, a):
            full = os.path.join(root, *path.split("/"))
            after_blob = _blob(root, a, path)
            if os.path.isfile(full):
                now = _txt(_git(root, "hash-object", "--path", path, "--", path))
            else:
                now = None
            if now != after_blob:                  # 작업 뒤에 또 바뀐 파일 — 손대지 않는다
                skipped.append({"path": path, "why": "작업 뒤에 또 바뀜" if now else "작업 뒤에 지워짐"})
                continue
            if _blob(root, b, path):                # 작업 전에 있던 파일 → 그 내용으로(임시 인덱스라 진짜 인덱스는 그대로)
                if _git(root, "checkout", b, "--", path, env=env) is None:
                    skipped.append({"path": path, "why": "되돌리지 못함"})
                else:
                    reverted.append(path)
            else:                                   # 작업이 새로 만든 파일 → 지운다
                try:
                    os.remove(full)
                    removed.append(path)
                except OSError:
                    skipped.append({"path": path, "why": "지우지 못함"})
    finally:
        for f in (idx, idx + ".lock"):
            try:
                os.remove(f)
            except OSError:
                pass
    if not (reverted or removed):                   # 바꾼 게 없으면 다시 적용할 것도 없다
        _git(root, "update-ref", "-d", ref(job_id, "undo"))
    return {"ok": True, "reverted": reverted, "removed": removed, "skipped": skipped}


def _now_blob(root, path):
    full = os.path.join(root, *path.split("/"))
    return _txt(_git(root, "hash-object", "--path", path, "--", path)) if os.path.isfile(full) else None


def redo(folder, job_id):
    """↷ 다시 적용 — 되돌린 파일을 되돌리기 직전(undo)으로. 되돌린 뒤 또 바뀐 파일은 건너뛴다.
    → {"ok", "reapplied": [...], "removed": [...], "skipped": [{path, why}]} · 끝나면 undo 를 지운다."""
    if not ID_RE.fullmatch(str(job_id or "")):
        raise ValueError("작업 번호가 올바르지 않습니다")
    root = root_of(folder)
    if not root:
        raise ValueError("이 폴더엔 체크포인트가 없습니다")
    b, a, u = (_rev(root, ref(job_id, t)) for t in TAGS)
    if not (b and a and u):
        raise ValueError("다시 적용할 되돌리기가 없습니다")
    reapplied, removed, skipped = [], [], []
    idx = os.path.join(tempfile.gettempdir(), "dnc-idx-%s" % uuid.uuid4().hex)
    env = {"GIT_INDEX_FILE": idx}
    try:
        for _st, path in changes(root, b, a):
            want, was, now = _blob(root, u, path), _blob(root, b, path), _now_blob(root, path)
            if now == want:                         # 이미 그 상태(되돌리기 때 건너뛴 파일 포함)
                continue
            if now != was:
                skipped.append({"path": path, "why": "되돌린 뒤 또 바뀜" if now else "되돌린 뒤 지워짐"})
                continue
            if want:
                if _git(root, "checkout", u, "--", path, env=env) is None:
                    skipped.append({"path": path, "why": "다시 적용하지 못함"})
                else:
                    reapplied.append(path)
            else:
                try:
                    os.remove(os.path.join(root, *path.split("/")))
                    removed.append(path)
                except OSError:
                    skipped.append({"path": path, "why": "지우지 못함"})
    finally:
        for f in (idx, idx + ".lock"):
            try:
                os.remove(f)
            except OSError:
                pass
    _git(root, "update-ref", "-d", ref(job_id, "undo"))
    return {"ok": True, "reapplied": reapplied, "removed": removed, "skipped": skipped}


def chain(pairs, undo=False):
    """대화 시간줄 — 여러 작업을 한꺼번에. pairs = [(작업 폴더, 작업 id)] 시간 순(오래된 것 먼저).
    되돌리기는 최신 → 오래된 순(뒤 작업이 앞 작업 파일을 또 고쳤어도 차례로 풀린다), 다시 적용은 오래된 → 최신 순.
    되돌릴 체크포인트가 없거나 이미 되돌린 작업은 건너뛴다. → {"ok", "jobs": [{id, ...결과 | error}], "n": 바꾼 파일 수}"""
    out, n = [], 0
    for folder, jid in (pairs if undo else list(reversed(pairs))):
        inf = info(folder, jid)
        if undo and not inf["undo"]:
            continue
        if not undo and (inf["undo"] or not (inf["before"] and inf["after"] and inf["n"])):
            continue
        try:
            r = redo(folder, jid) if undo else restore(folder, jid)
        except ValueError as e:
            out.append({"id": jid, "error": str(e)})
            continue
        n += len(r.get("reapplied" if undo else "reverted", [])) + len(r["removed"])
        out.append(dict(r, id=jid))
    return {"ok": True, "jobs": out, "n": n}
