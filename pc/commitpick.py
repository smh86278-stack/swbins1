"""작업대 골라 커밋(12-17) — 파일마다, 또는 「받은 덩어리」만 골라 커밋한다. 화면은 ide4.js 의 openCommit.

git commit --only 와 같은 방법: 진짜 index 는 그대로 두고 옆에 임시 index 를 만들어(HEAD 에서 시작) 고른 것만 담아 커밋한 뒤,
진짜 index 에서는 통째로 담은 파일만 새 HEAD 에 맞춘다. 그래서 고르지 않은 파일의 「받은 덩어리」도 안 없어진다.
합치기·체리픽·리베이스 도중에는 일부만 커밋하면 나머지가 사라진 커밋이 되므로 전부만 된다(git 도 막는다).
"""
import os
import re
import secrets
import subprocess

import ide
import ideplus

BUSY = {"MERGE_HEAD": "합치는", "CHERRY_PICK_HEAD": "체리픽하는", "REVERT_HEAD": "되돌리는", "rebase-merge": "리베이스하는", "rebase-apply": "리베이스하는"}
# 사람이 줄마다 읽지 않는 것 — 크기 어림에서 뺀다
GEN = re.compile(r"(^|/)(vendor|node_modules|dist|build|__snapshots__)/|(^|/)(package-lock\.json|npm-shrinkwrap\.json|composer\.lock|yarn\.lock|pnpm-lock\.yaml"
                 r"|Cargo\.lock|poetry\.lock|uv\.lock|go\.sum)$|\.min\.(js|css)$|\.(map|snap)$", re.I)
NEW_MAX = 2 * 1024 * 1024


def _run(root, *args, env=None, data=None, timeout=120):
    e = dict(os.environ, GIT_LITERAL_PATHSPECS="1", **(env or {}))     # [id].vue 같은 이름을 무늬로 읽지 않게
    try:
        p = subprocess.run(["git", "-C", root, *args], input=data if data is not None else b"", capture_output=True, timeout=timeout,
                           env=e, creationflags=ide._NOWIN)
    except (OSError, subprocess.SubprocessError) as x:
        return 1, b"", str(x)
    return p.returncode, p.stdout, p.stderr.decode("utf-8", "replace").strip()


def _ok(what, r):
    if r[0] != 0:
        raise ValueError("%s: %s" % (what, (r[2] or r[1].decode("utf-8", "replace"))[-400:]))
    return r[1]


def _line(root, *args):
    c, o, _ = _run(root, *args)
    return o.decode("utf-8", "replace").strip() if c == 0 else ""


def _gitpath(root, name):
    return os.path.join(root, _line(root, "rev-parse", "--git-path", name))


def _busy(root):
    return next((w for n, w in BUSY.items() if os.path.exists(_gitpath(root, n))), "")


def _head(root):
    """diff 의 바탕 — 커밋이 하나도 없으면 빈 나무."""
    return "HEAD" if _run(root, "rev-parse", "--verify", "-q", "HEAD")[0] == 0 else _ok("git", _run(root, "hash-object", "-t", "tree", "--stdin")).decode().strip()


def _status(root):
    """{경로: (받은 쪽 글자, 파일 쪽 글자)} — 이름 바꾸기는 지움+새 파일 둘로."""
    out = _ok("git status 실패", _run(root, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--no-renames"))
    pre, st = _line(root, "rev-parse", "--show-prefix"), {}
    for it in out.decode("utf-8", "surrogateescape").split("\0"):
        if len(it) < 4 or not it[3:].startswith(pre):
            continue
        p, xy = it[3:][len(pre):], (it[0], it[1])
        if xy == ("?", "?") and p in st:                      # git rm --cached — 받은 쪽은 지움, 파일은 남아 있음
            xy = (st[p][0], "M")
        if xy != ("A", "D"):                                  # 받았다가 파일을 지운 새 파일 — 담을 것이 없다
            st[p] = xy
    return st


def _num(root, *args):
    out = _run(root, "diff", "--numstat", "-z", "--no-renames", "--no-ext-diff", "--relative", *args)[1]
    r = {}
    for it in out.decode("utf-8", "surrogateescape").split("\0"):
        a = it.split("\t", 2)
        if len(a) == 3:
            r[a[2]] = None if a[0] == "-" else (int(a[0]), int(a[1]))
    return r


def _new_lines(root, rel):
    try:
        full = ide.resolve(root, rel)
        if os.path.getsize(full) > NEW_MAX:
            return None
        with open(full, "rb") as f:
            raw = f.read()
    except (OSError, ValueError):
        return None
    return None if b"\0" in raw[:8000] else (raw.count(b"\n") + (1 if raw and not raw.endswith(b"\n") else 0), 0)


def _ready_msg(root):
    """합치기·체리픽 때 git 이 미리 적어 둔 메시지 — 설명(#) 줄은 뺀다."""
    try:
        with open(_gitpath(root, "MERGE_MSG"), encoding="utf-8", errors="replace") as f:
            return "\n".join(x for x in f.read().split("\n") if not x.startswith("#")).strip()
    except OSError:
        return ""


def listing(root):
    """커밋 창 자료 — files: {path, git, staged(받은 것이 있나), both(받은 뒤 더 고침), n: [더함, 뺌]|None(이진), part: 받은 것만의 [더함, 뺌], gen}"""
    if _run(root, "rev-parse", "--git-dir")[0] != 0:
        raise ValueError("git 저장소가 아닙니다")
    st, base, out = _status(root), _head(root), []
    whole, part = _num(root, base), _num(root, "--cached", base)
    for p, (x, y) in sorted(st.items()):
        git = "?" if x == "?" else "U" if "U" in (x, y) or x + y in ("AA", "DD") else "D" if "D" in (x, y) else "A" if x == "A" else "M"
        staged = x not in " ?" and git != "U"
        out.append({"path": p, "git": git, "staged": staged, "both": staged and y != " ", "gen": bool(GEN.search(p)),
                    "n": _new_lines(root, p) if x == "?" else whole.get(p, (0, 0)), "part": part.get(p, (0, 0)) if staged else None})
    return {"branch": _line(root, "symbolic-ref", "--short", "-q", "HEAD") or "(브랜치 아님)", "busy": _busy(root), "msg": _ready_msg(root) if _busy(root) else "", "files": out}


def _pick(root, files):
    """화면이 고른 것 [{path, part}] → (통째로 담을 경로, 받은 덩어리만 담을 경로)"""
    st, whole, part = _status(root), [], []
    for f in files if isinstance(files, list) else []:
        p = str((f or {}).get("path") or "")
        if p not in st:
            raise ValueError("그 사이 바뀐 것이 달라졌습니다 — 창을 다시 열어 주세요: %s" % p)
        if f.get("part") and st[p][0] in " ?":
            raise ValueError("받은 덩어리가 없습니다: %s" % p)
        (part if f.get("part") else whole).append(p)
    if not (whole or part):
        raise ValueError("커밋할 파일을 골라 주세요")
    return whole, part


def _z(paths):
    return b"\0".join(p.encode("utf-8", "surrogateescape") for p in paths) + b"\0"


PSPEC = ("--pathspec-from-file=-", "--pathspec-file-nul")


class _Index:
    """고른 것만 담은 임시 index — with 안에서 env 로 쓴다."""

    def __init__(self, root, whole, part):
        self.root, self.whole, self.part = root, whole, part
        self.real = _gitpath(root, "index")
        self.tmp = self.real + ".dnc-" + secrets.token_hex(4)
        self.env = {"GIT_INDEX_FILE": os.path.abspath(self.tmp)}

    def __enter__(self):
        try:
            self._fill()
        except BaseException:
            self.__exit__()
            raise
        return self

    def _fill(self):
        r = self.root
        if _run(r, "rev-parse", "--verify", "-q", "HEAD")[0] == 0:
            if os.path.exists(self.real):                     # 베껴서 시작하면 안 바뀐 파일을 다시 읽지 않는다(큰 저장소)
                with open(self.real, "rb") as a, open(self.tmp, "wb") as b:
                    b.write(a.read())
            _ok("git read-tree 실패", _run(r, "read-tree", "--reset", "HEAD", env=self.env))
        else:
            _ok("git read-tree 실패", _run(r, "read-tree", "--empty", env=self.env))
        if self.part:
            pre = _line(r, "rev-parse", "--show-prefix")
            have = {}
            for it in _ok("git ls-files 실패", _run(r, "ls-files", "-s", "-z", "--full-name")).decode("utf-8", "surrogateescape").split("\0"):
                if "\t" in it:
                    have[it.split("\t", 1)[1]] = it
            rows = [have.get(pre + p) or "0 %s\t%s" % ("0" * 40, pre + p) for p in self.part]      # index 에 없음 = 지움을 받은 것
            _ok("받은 덩어리 담기 실패", _run(r, "update-index", "-z", "--index-info", env=self.env, data=_z(rows)))
        if self.whole:
            _ok("git add 실패", _run(r, "add", "-A", *PSPEC, env=self.env, data=_z(self.whole), timeout=300))

    def __exit__(self, *a):
        for p in (self.tmp, self.tmp + ".lock"):
            try:
                os.remove(p)
            except OSError:
                pass


def commit(root, message, files):
    """고른 것만 커밋 → {ok, commit, n, left, warn}. 훅은 그대로 돈다(--no-verify 안 씀)."""
    message = str(message or "").strip()
    if not message:
        raise ValueError("커밋 메시지를 적어 주세요")
    whole, part = _pick(root, files)
    bad = ideplus.marked(root, whole) + ideplus.marked(root, part, set(part))   # 12-19 PhpStorm 처럼 — 충돌 표시가 남은 채로는 커밋 안 함
    if bad:
        raise ValueError("충돌 표시(<<<<<<< … >>>>>>>)가 남은 파일이 있어 커밋을 막았습니다 — 3단 병합으로 먼저 푸세요: " + ", ".join(bad[:5]))
    busy = _busy(root)
    if busy:
        if part or len(whole) < len(_status(root)):
            raise ValueError("%s 중이라 골라서 커밋할 수 없습니다 — 모두 골라 주세요" % busy)
        return dict(ide.git_commit(root, message), n=len(whole), left=0, warn="")
    with _Index(root, whole, part) as ix:
        if _run(root, "diff", "--cached", "--quiet", _head(root), env=ix.env)[0] == 0:
            raise ValueError("커밋할 바뀐 것이 없습니다")
        r = _run(root, "commit", "-F", "-", env=ix.env, data=message.encode("utf-8"), timeout=300)
        if r[0] != 0:
            raise ValueError("커밋하지 못했습니다: %s" % (r[2] or r[1].decode("utf-8", "replace"))[-400:])
    warn = ""
    if whole:
        r = _run(root, "reset", "-q", *PSPEC, data=_z(whole))
        if r[0] != 0:                                         # 다른 git 이 index 를 잡고 있던 때 — 커밋은 됐다
            warn = "커밋은 됐지만 받은 표시를 정리하지 못했습니다 — 터미널에서 git status 를 봐 주세요: " + r[2][-200:]
    ide._GIT.pop(root, None)
    return {"ok": True, "commit": _line(root, "rev-parse", "--short", "HEAD"), "n": len(whole) + len(part), "left": len(_status(root)), "warn": warn}


def ai_prompt(root, files):
    """고른 것만 보고 쓰는 커밋 메시지 제안 글."""
    whole, part = _pick(root, files)
    base = _head(root)
    with _Index(root, whole, part) as ix:
        d = lambda *a: _run(root, "diff", "--cached", *a, "--no-color", "--no-ext-diff", base, env=ix.env)[1].decode("utf-8", "replace")  # noqa: E731
        stat, diff = d("--stat"), d()
    if not diff.strip():
        raise ValueError("커밋할 바뀐 것이 없습니다")
    if len(diff) > ide.AI_DIFF_MAX:
        diff = diff[:ide.AI_DIFF_MAX] + "\n… (diff 가 길어 잘랐습니다)"
    return ide.ai_commit_ask(_line(root, "log", "-12", "--format=%s"), stat, diff)
