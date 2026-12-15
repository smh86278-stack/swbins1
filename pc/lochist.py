"""작업대 로컬 이력 (12-15 4차 ④) — 작업 폴더의 파일이 바뀌거나 지워지면(작업대·claude·다른 편집기 무엇이든) 그 전 내용을 남긴다.

기존 「로컬 기록」(ide-backup)은 작업대에서 저장할 때만 남는다. 이것은 폴더를 훑어(mtime·크기) 누가 바꿨든 남기고, 지운 파일도 되살린다.
 - 훑기는 작업대에서 연 폴더만. 30분 안 쓰면 쉰다. 간격은 10초 또는 훑는 데 걸린 시간의 20배.
 - git 이 그대로 갖고 있는 파일(커밋된 것과 같음)은 따로 담지 않고 git 에서 꺼낸다(커밋 번호만 적음).
 - 브랜치를 바꿔 한꺼번에 바뀐 것은 이력으로 치지 않는다(HEAD 가 바뀌었고 새 HEAD 와 같은 파일).
 - 비밀이 들 만한 파일(.env·키·자격증명)과 1MB 넘는 파일·이진 파일은 담지 않는다.
 - 14일 · 300MB 까지만. 모두 이 PC 의 LOCALDATA/lochist 에만.
"""
import hashlib
import json
import os
import re
import subprocess
import threading
import time
import zlib

import ide

NOWIN = 0x08000000 if os.name == "nt" else 0
FILE_MAX = 1024 * 1024
FILES_MAX = 40000
BASE_MAX = 150 * 1024 * 1024            # 처음 훑을 때 담는 양(git 에 없는 파일)
KEEP_DAYS = 14
KEEP_BYTES = 300 * 1024 * 1024
IDLE = 1800
SKIP = ide.SKIP | {"vendor", "storage", "cache", ".cache", "logs", "tmp", "coverage"}
SECRET = re.compile(r"(^|/)(\.env(\..*)?|.*\.env|.*\.(pem|key|pfx|p12|jks|kdbx)|id_(rsa|dsa|ecdsa|ed25519).*|.*(secret|credential|password|token).*\.(json|ya?ml|ini|txt)|.*private\.env\.json|auth\.json|.*\.local\.json)$", re.I)
NOTEXT = re.compile(r"\.(png|jpe?g|gif|webp|ico|bmp|pdf|zip|gz|7z|rar|exe|dll|so|pyd|pyc|woff2?|ttf|otf|eot|mp[34]|mov|avi|wav|db|sqlite3?|xlsx?|docx?|pptx?|phar|jar|class|log|dnc-save|tmp|swp)$", re.I)


def _git(root, *args, data=None):
    try:
        r = subprocess.run(["git", "-C", root] + list(args), input=data, capture_output=True, timeout=60, creationflags=NOWIN)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def wanted(rel):
    return not SECRET.search(rel) and not NOTEXT.search(rel)


def walk(root):
    """{상대 경로: (mtime_ns, 크기)} — scandir 로(윈도는 stat 을 따로 부르지 않아 빠름)."""
    out, stack = {}, [("", root)]
    while stack:
        rel, d = stack.pop()
        try:
            it = list(os.scandir(d))
        except OSError:
            continue
        for e in it:
            rp = rel + "/" + e.name if rel else e.name
            try:
                if e.is_symlink():
                    continue
                if e.is_dir(follow_symlinks=False):
                    if e.name not in SKIP:
                        stack.append((rp, e.path))
                    continue
                st = e.stat(follow_symlinks=False)
            except OSError:
                continue
            if st.st_size <= FILE_MAX and wanted(rp):
                out[rp] = (st.st_mtime_ns, st.st_size)
                if len(out) >= FILES_MAX:
                    return out
    return out


class Root:
    def __init__(self, path, base):
        self.path = path
        self.dir = os.path.join(base, hashlib.sha1(os.path.normcase(os.path.realpath(path)).encode("utf-8", "replace")).hexdigest()[:12])
        self.files = None                # {상대 경로: (mtime_ns, 크기, 내용 자리)}
        self.head = ""
        self.used = time.time()
        self.next = 0
        self.lock = threading.RLock()


class LocalHistory:
    def __init__(self, base):
        self.base = base
        self.blobs = os.path.join(base, "blobs")
        self.roots = {}
        self.lock = threading.Lock()
        self.thread = None
        self.pruned = 0

    # ---------------------------------------------------------- 내용 담기
    def put(self, raw):
        h = hashlib.sha1(raw).hexdigest()
        p = os.path.join(self.blobs, h[:2], h)
        if not os.path.isfile(p):
            os.makedirs(os.path.dirname(p), exist_ok=True)
            tmp = "%s.%d.tmp" % (p, threading.get_ident())
            with open(tmp, "wb") as f:
                f.write(zlib.compress(raw, 6))
            os.replace(tmp, p)
        else:
            os.utime(p)
        return "b:" + h

    def get(self, root, rel, ref):
        """내용 자리 → 바이트(없으면 None). g:<커밋> 은 git 에서(체크아웃할 때처럼 줄바꿈까지 바꿔서)."""
        if not ref:
            return None
        if ref.startswith("b:"):
            h = ref[2:]
            if not re.match(r"^[0-9a-f]{40}$", h):
                return None
            try:
                with open(os.path.join(self.blobs, h[:2], h), "rb") as f:
                    return zlib.decompress(f.read())
            except (OSError, zlib.error):
                return None
        if re.match(r"^g:[0-9a-f]{40}$", ref):
            return _git(root, "cat-file", "--filters", "%s:./%s" % (ref[2:], rel))
        return None

    # ---------------------------------------------------------- 훑기
    def _gitinfo(self, root):
        """(HEAD, 커밋과 같은 파일 모음) — git 이 아니면 ('', set())."""
        head = (_git(root, "rev-parse", "HEAD") or b"").decode().strip()
        if not head:
            return "", set()
        tracked = _git(root, "ls-files", "-z")
        st = _git(root, "status", "--porcelain=v1", "-z", "--untracked-files=no", "--", ".")
        pre = (_git(root, "rev-parse", "--show-prefix") or b"").decode("utf-8", "replace").strip()
        if tracked is None or st is None:
            return head, set()
        clean = set(x for x in tracked.decode("utf-8", "replace").split("\0") if x)
        parts = st.decode("utf-8", "replace").split("\0")
        i = 0
        while i < len(parts):
            x = parts[i]
            i += 1
            if len(x) < 4:
                continue
            p = x[3:]
            clean.discard(p[len(pre):] if p.startswith(pre) else p)
            if x[0] in "RC" and i < len(parts):
                i += 1
        return head, clean

    def _read(self, r, rel):
        try:
            with open(os.path.join(r.path, *rel.split("/")), "rb") as f:
                raw = f.read(FILE_MAX + 1)
        except OSError:
            return None
        return None if len(raw) > FILE_MAX or b"\0" in raw[:8000] else raw

    def _load(self, r):
        try:
            with open(os.path.join(r.dir, "index.json"), encoding="utf-8") as f:
                d = json.load(f)
            r.head = d.get("head") or ""
            r.files = {k: tuple(v) for k, v in d["files"].items()}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            r.files = None

    def _save(self, r):
        os.makedirs(r.dir, exist_ok=True)
        tmp = os.path.join(r.dir, "index.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"path": r.path, "head": r.head, "files": r.files}, f, ensure_ascii=False)
        os.replace(tmp, os.path.join(r.dir, "index.json"))

    def scan(self, root):
        """한 번 훑어 바뀐 것을 남긴다 → 새 이력 개수."""
        r = self._root(root)
        with r.lock:
            if r.files is None:
                self._load(r)
            now = walk(r.path)
            old = r.files
            if old is not None:
                chg = [p for p, v in now.items() if p not in old or old[p][:2] != v]
                gone = [p for p in old if p not in now]
                if not chg and not gone:
                    return 0
            head, clean = self._gitinfo(r.path)
            moved = bool(old is not None and r.head and head != r.head)   # 커밋·브랜치 바꾸기
            files, evs, budget, t = {}, [], BASE_MAX, time.time()
            for p, v in now.items():
                o = old.get(p) if old else None
                if o and tuple(o[:2]) == v:
                    files[p] = o
                    continue
                if p in clean:
                    ref = "g:" + head
                else:
                    raw = self._read(r, p)
                    if raw is None:
                        continue
                    if old is None:
                        budget -= len(raw)
                    ref = self.put(raw) if budget > 0 else ""
                files[p] = (v[0], v[1], ref)
                if old is None or (moved and p in clean):       # 처음 · 브랜치 바꾸기로 바뀐 것은 이력이 아니다
                    continue
                if o and o[2] and self._same(r, p, o[2], ref):
                    continue                                    # 날짜만 바뀜
                evs.append({"t": t, "path": p, "kind": "mod" if o else "new", "was": o[2] if o else "", "now": ref})
            for p in (old or {}):
                if p in now or p in files:
                    continue
                if moved and not _tracked(r.path, head, p) and old[p][2].startswith("g:"):
                    continue                                    # 다른 브랜치에는 없는 파일
                evs.append({"t": t, "path": p, "kind": "del", "was": old[p][2], "now": ""})
            r.files, r.head = files, head
            self._save(r)
            if evs:
                with open(os.path.join(r.dir, "events.jsonl"), "a", encoding="utf-8") as f:
                    for e in evs:
                        f.write(json.dumps(e, ensure_ascii=False) + "\n")
            return len(evs)

    def _same(self, r, p, a, b):
        if a == b:
            return True
        if a[:2] == b[:2] == "b:":
            return False
        x = self.get(r.path, p, a)
        return x is not None and x == self.get(r.path, p, b)

    # ---------------------------------------------------------- 보기
    def _root(self, root):
        k = os.path.normcase(os.path.realpath(root))
        with self.lock:
            r = self.roots.get(k)
            if not r:
                r = self.roots[k] = Root(root, self.base)
            return r

    def events(self, root, path="", limit=500):
        r = self._root(root)
        out = []
        try:
            with open(os.path.join(r.dir, "events.jsonl"), encoding="utf-8") as f:
                for i, ln in enumerate(f):
                    try:
                        e = json.loads(ln)
                    except ValueError:
                        continue
                    if path and e.get("path") != path:
                        continue
                    e["id"] = i
                    e["exists"] = os.path.isfile(os.path.join(r.path, *e["path"].split("/")))
                    out.append(e)
        except OSError:
            pass
        out.reverse()
        return out[:limit]

    def read(self, root, path, ref):
        """이력의 내용 하나 → ide.decode 모양. 자리(ref)는 그 파일의 이력에 있는 것만."""
        if not any(ref in (e["was"], e["now"]) for e in self.events(root, path, 100000)):
            raise ValueError("그 이력이 없습니다")
        raw = self.get(self._root(root).path, path, ref)
        if raw is None:
            raise ValueError("내용을 찾지 못했습니다(14일·300MB 가 넘으면 지웁니다)")
        return dict(ide.decode(raw), raw_len=len(raw))

    def undelete(self, root, path, ref):
        """지운 파일 되살리기 — 같은 이름이 있으면 거절."""
        full = ide.resolve(root, path)
        if os.path.lexists(full):
            raise ValueError("같은 이름의 파일이 이미 있습니다: %s" % path)
        self.read(root, path, ref)
        raw = self.get(self._root(root).path, path, ref)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "xb") as f:
            f.write(raw)
        self.scan(root)
        return {"ok": True, "path": path}

    # ---------------------------------------------------------- 뒤에서
    def touch(self, root):
        """작업대가 이 폴더를 쓰고 있다 — 지켜보기 시작(또는 이어서)."""
        self._root(root).used = time.time()
        with self.lock:
            if not self.thread:
                self.thread = threading.Thread(target=self._loop, daemon=True, name="lochist")
                self.thread.start()

    def _loop(self):
        while True:
            time.sleep(2)
            for r in list(self.roots.values()):
                t = time.time()
                if t - r.used > IDLE or t < r.next:
                    continue
                try:
                    if os.path.isdir(r.path):
                        self.scan(r.path)
                except Exception:  # noqa: BLE001 — 한 폴더가 안 돼도 나머지는 지켜본다
                    pass
                r.next = time.time() + max(10, 20 * (time.time() - t))
            if time.time() - self.pruned > 6 * 3600:
                self.pruned = time.time()
                try:
                    self.prune()
                except OSError:
                    pass

    def prune(self, days=KEEP_DAYS, limit=KEEP_BYTES):
        """오래된 이력과 아무도 안 가리키는 내용을 지운다."""
        cut, used = time.time() - days * 86400, set()
        for d in os.listdir(self.base) if os.path.isdir(self.base) else []:
            p = os.path.join(self.base, d)
            if d == "blobs" or not os.path.isdir(p):
                continue
            r = next((x for x in self.roots.values() if x.dir == p), None)
            lock = r.lock if r else threading.Lock()
            with lock:
                keep, f1 = [], os.path.join(p, "events.jsonl")
                try:
                    with open(f1, encoding="utf-8") as f:
                        keep = [e for e in (json.loads(x) for x in f if x.strip()) if e["t"] >= cut]
                    with open(f1 + ".tmp", "w", encoding="utf-8") as f:
                        f.writelines(json.dumps(e, ensure_ascii=False) + "\n" for e in keep)
                    os.replace(f1 + ".tmp", f1)
                except (OSError, ValueError):
                    pass
                for e in keep:
                    used.update((e["was"], e["now"]))
                try:
                    with open(os.path.join(p, "index.json"), encoding="utf-8") as f:
                        used.update(v[2] for v in json.load(f)["files"].values())
                except (OSError, ValueError, KeyError):
                    pass
        left, fresh = [], time.time() - 3600                     # 방금 담은 것은 아직 이력에 안 적혔을 수 있다
        for d, _, fs in os.walk(self.blobs):
            for n in fs:
                p = os.path.join(d, n)
                st = os.stat(p)
                if "b:" + n not in used and st.st_mtime < fresh:
                    os.remove(p)
                else:
                    left.append((st.st_mtime, st.st_size, p))
        total = sum(x[1] for x in left)
        for _, size, p in sorted(left):
            if total <= limit:
                break
            os.remove(p)
            total -= size


def _tracked(root, head, rel):
    return bool(head) and _git(root, "cat-file", "-e", "%s:./%s" % (head, rel)) is not None
