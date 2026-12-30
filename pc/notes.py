"""📝 노트(12-03, 메신저 정리 묶음 ② — 옵시디언 결) — 마크다운 메모 · [[링크]] · 백링크 · 오늘 노트.

노트 하나 = <LOCALDATA>/notes/<이름>.md 파일 하나. 폴더에 든 것은 이름이 「업무/회의」(12-30). 메신저 밖(메모장·옵시디언·VS Code)에서 열어도 그대로 읽힌다.
이 PC 에만 — 메일·다른 PC 와 나누지 않는다. 지우면 notes/.trash/ 로 옮길 뿐(되살릴 수 있게).
고치기 전 글은 notes/.history/ 에 남는다(지난 판 — 5분에 하나, 확 줄어들면 바로, 30일).
화면은 notes.js, 주소는 chat.py 의 POST /api/notes(토큰이 있어야 읽힌다 — 메모는 사적인 글이라 토큰 없는 GET 으로 열지 않는다).
"""
import base64
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import zipfile

EXT = ".md"
MAX_TEXT = 1_000_000                  # 노트 하나 1MB — 이보다 크면 메모가 아니라 파일이다
BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
LINK = re.compile(r"\[\[([^\[\]|#\n]+)(#[^\[\]|\n]*)?(\|[^\[\]\n]*)?\]\]")
TRASHED = re.compile(r"^(.+)\.(\d{8}-\d{6})(?:-\d+)?\.md$")                 # .trash 안 파일 — <이름>.<지운 때>[-n].md
TASK = re.compile(r"^(\s*(?:>\s*)*(?:[-*+]|\d+[.)])\s+)\[([^\[\]\n])\](?=\s|$)\s?(.*)$")          # - [ ] 할 일 — 2 = 표시, 3 = 글
QUERY = re.compile(r"^\{\{\s*(?:query|쿼리)\s+(.+?)\s*\}\}$", re.I)           # {{query #태그}} 줄
TAG_CH = r"0-9A-Za-z가-힣ㄱ-ㅎㅏ-ㅣ_\-/"
TAG = re.compile(r"(?:^|(?<=\s))#([" + TAG_CH + r"]*[A-Za-z가-힣ㄱ-ㅎㅏ-ㅣ_\-/][" + TAG_CH + r"]*)")   # 숫자만은 태그가 아니다
IMG = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "webp": "image/webp", "bmp": "image/bmp", "svg": "image/svg+xml"}
MAX_IMG = 15_000_000
ATTACH = "첨부"
SEP = "\u29f8"                          # 휴지통·지난 판에서 폴더 자리(/)를 대신하는 글자
HIST_ID = re.compile(r"^\d{8}-\d{6}(?:-\d+)?\.md$")
HIST_GAP, HIST_DAYS, HIST_MAX = 300, 30, 200
RESERVED = {"CON", "PRN", "AUX", "NUL", *("COM%d" % i for i in range(1, 10)), *("LPT%d" % i for i in range(1, 10))}


def _move(src, dst):
    """os.replace — 백신·옵시디언이 그 순간 열어 두면 윈도가 막는다. 1초쯤 다시 해 보고 그래도 안 되면 알린다."""
    for i in range(12):
        try:
            return os.replace(src, dst)
        except PermissionError:
            if i == 11:
                raise ValueError("다른 프로그램이 이 노트를 쓰고 있습니다 — 잠시 뒤 다시 해 주세요")
            time.sleep(0.02 * (i + 1))


def decode(raw):
    """파일 바이트 → (글, 읽을 수 있었나). UTF-8 · UTF-16(BOM) · CP949(옛 메모장). 어느 것도 아니면 False — 저장하면 망가지므로 고치지 못하게."""
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return raw.decode("utf-16"), True
        except UnicodeDecodeError:
            pass
    for enc in ("utf-8-sig", "cp949"):
        try:
            return raw.decode(enc), True
        except UnicodeDecodeError:
            pass
    return raw.decode("utf-8-sig", "replace"), False


def _segment(n):
    n = re.sub(r"\s+", " ", n).strip().rstrip(".")
    if not n:
        raise ValueError("노트 이름이 비었습니다")
    if BAD.search(n) or n.startswith(".") or n.split(".")[0].upper() in RESERVED:
        raise ValueError('노트 이름에 \\ : * ? " < > | 는 쓸 수 없습니다')
    if len(n) > 80:
        raise ValueError("노트 이름은 80자까지입니다")
    return n


def safe_name(name):
    """파일 이름이 될 노트 이름 — 폴더 밖으로 못 나가게, 윈도우가 못 만드는 이름은 거절. 「폴더/이름」 은 폴더 다섯 겹까지."""
    n = str(name or "").strip()
    if n.lower().endswith(EXT):
        n = n[:-len(EXT)]
    segs = n.split("/")
    if len(segs) > 6:
        raise ValueError("폴더는 다섯 겹까지입니다")
    return "/".join(_segment(x) for x in segs)


def front(text):
    """맨 앞 --- 속성 → (태그들, 본문이 시작하는 줄 번호). 속성이 없으면 ([], 0)."""
    if not text.startswith("---\n"):
        return [], 0
    ls = text.split("\n", 400)
    end = next((i for i in range(1, min(len(ls), 400)) if ls[i].strip() in ("---", "...")), 0)
    if not end or not all(not x.strip() or x[:1] in " \t-#" or ":" in x for x in ls[1:end]):
        return [], 0
    tags, on = [], False
    for x in ls[1:end]:
        m = re.match(r"^tags?\s*:\s*(.*)$", x, re.I)
        if m:
            on = True
            tags += re.split(r"[,\s]+", m.group(1).strip().strip("[]"))
        elif on and re.match(r"^\s*-\s+", x):
            tags.append(re.sub(r"^\s*-\s+", "", x))
        elif x[:1] not in " \t-":
            on = False
    return [t for t in (t.strip().strip("\"'").lstrip("#") for t in tags) if t], end + 1


def tag_hit(tag, want):
    tag, want = tag.casefold(), want.casefold()
    return tag == want or tag.startswith(want + "/")          # #출고 는 #출고/오전 도


def parse_query(q):
    """찾기 말 → [(빼기?, 종류, 값)]. 띄어쓰기 = 모두 · "구절" · -빼기 · #태그 · 이름: · 폴더: · /정규식/"""
    out = []
    for m in re.finditer(r'(-?)(?:(이름|file|폴더|path|태그|tag):)?(?:"([^"]*)"|/((?:[^/\\\s]|\\.|(?<!^)[ ])+)/(?=\s|$)|(\S+))', q):
        neg, kind, val = bool(m.group(1)), (m.group(2) or "").lower(), m.group(3) if m.group(3) is not None else m.group(5)
        if m.group(4) is not None:
            try:
                out.append((neg, "re", re.compile(m.group(4), re.I)))
            except re.error:
                raise ValueError("정규식이 틀렸습니다 — /" + m.group(4) + "/")
            continue
        if not val or val == '"':
            continue
        if kind in ("이름", "file"):
            out.append((neg, "name", val.casefold()))
        elif kind in ("폴더", "path"):
            out.append((neg, "path", val.casefold()))
        elif kind in ("태그", "tag") or (m.group(3) is None and re.fullmatch("#[" + TAG_CH + "]+", val)):
            out.append((neg, "tag", val.lstrip("#")))
        else:
            out.append((neg, "text", val.casefold()))
    return out


class Notes:
    def __init__(self, folder):
        self.dir = folder
        self.lock = threading.RLock()
        self._memo = {}                                              # {이름: (고친 때 ns, 크기, 글, 읽혔나, 소문자 글)} — 안 바뀐 파일은 다시 안 읽는다

    def _path(self, name):
        return os.path.join(self.dir, *safe_name(name).split("/")) + EXT

    def _walk(self):
        """모든 파일(점으로 시작하는 것 빼고) → [(폴더까지 든 이름, DirEntry)]"""
        out, todo = [], [(self.dir, "", 0)]
        while todo:
            d, pre, deep = todo.pop()
            try:
                with os.scandir(d) as it:
                    for e in it:
                        if e.name.startswith("."):
                            continue
                        if e.is_dir(follow_symlinks=False):
                            if deep < 5:
                                todo.append((e.path, pre + e.name + "/", deep + 1))
                        else:
                            out.append((pre + e.name, e))
            except OSError:
                continue
        return out

    def _files(self):
        return [n[:-len(EXT)] for n, _e in self._walk() if n.lower().endswith(EXT)]

    def _find(self, name, names=None):
        """대소문자 무시로 실제 이름 찾기(윈도우 파일 이름과 같게) — 없으면 None."""
        want = safe_name(name).casefold()
        return next((n for n in (self._files() if names is None else names) if n.casefold() == want), None)

    @staticmethod
    def _index(names):
        """링크가 가리키는 노트를 찾는 표 — 온 이름, 그리고 폴더를 뺀 이름(여럿이면 얕은 폴더 먼저)."""
        ix = {}
        for n in sorted(names, key=lambda n: (n.count("/"), len(n), n)):
            ix.setdefault(n.rsplit("/", 1)[-1].casefold(), n)
        ix.update({n.casefold(): n for n in names})
        return ix

    def _resolve(self, name, names=None):
        """[[이름]] 이 가리키는 노트 — 온 이름이 먼저, 없으면 폴더 속 같은 이름."""
        names = self._files() if names is None else names
        return self._index(names).get(safe_name(name).casefold())

    def _raw(self, name):
        with open(self._path(name), "rb") as f:
            return f.read()

    def _text(self, name):
        return self._notes_one(name)[2]

    def _notes_one(self, name, st=None):
        st = st or os.stat(self._path(name))
        got = self._memo.get(name)
        if got and got[0] == st.st_mtime_ns and got[1] == st.st_size:
            return got
        text, ok = decode(self._raw(name))
        text = text.replace("\r\n", "\n")
        got = self._memo[name] = (st.st_mtime_ns, st.st_size, text, ok, text.casefold())
        return got

    @staticmethod
    def links(text):
        """본문의 [[링크]] 대상 이름들(나온 순서, 겹침 없이)."""
        out, seen = [], set()
        for m in LINK.finditer(text or ""):
            n = m.group(1).strip()
            if n and n.casefold() not in seen:
                seen.add(n.casefold()); out.append(n)
        return out

    @staticmethod
    def _summary(text):
        for ln in (text or "").splitlines()[front(text or "")[1]:]:
            s = ln.strip().lstrip("#").strip()
            if s:
                return s[:80]
        return ""

    def list(self, q=""):
        """노트 목록(최근 고친 것 먼저). q 가 있으면 이름·본문에서 찾고 맞은 줄(번호와 함께)을 보여 준다."""
        q = str(q or "").strip()
        terms = parse_query(q) if q else []
        plus = [v for neg, k, v in terms if not neg and k in ("text", "re", "tag")]
        out = []
        for n, mt, text, low in self._all(full=True):
            it = {"name": n, "mtime": mt, "size": len(text), "summary": self._summary(text), "links": self.links(text) if "[[" in text else []}
            if terms:
                nm, tags = n.casefold(), None
                ok = True
                for neg, k, v in terms:
                    if k == "tag" and tags is None:
                        tags = self._tags_of(text)
                    got = (v in nm or v in low) if k == "text" else bool(v.search(text) or v.search(n)) if k == "re" else any(tag_hit(t, v) for t in tags) if k == "tag" \
                        else v in nm.rsplit("/", 1)[-1] if k == "name" else v in ("/" + nm.rsplit("/", 1)[0] if "/" in nm else "")
                    if got == neg:
                        ok = False
                        break
                if not ok:
                    continue
                it["hit"], it["line"] = "", -1
                best = 0                                             # 찾는 말이 가장 많이 든 줄
                for i, ln in enumerate(text.split("\n")):
                    c = ln.casefold()
                    k = sum(1 for v in plus if (v.casefold() in c if isinstance(v, str) else v.search(ln)))
                    if k > best:
                        best, it["hit"], it["line"] = k, ln.strip()[:120], i
                        if k == len(plus):
                            break
            out.append(it)
        return {"notes": out, "trash": len(self._trash()), "sig": self.sig()["sig"]}

    def sig(self, name=""):
        """화면이 몇 초마다 묻는 것 — 밖(메모장·옵시디언)에서 바뀌었나. {sig: 전체 표시, mtime: 이 노트}"""
        k, mt = 0, 0
        want = safe_name(name).casefold() if name else None
        for n, e in self._walk():
            if n.lower().endswith(EXT):
                st = e.stat()
                k ^= hash((n, st.st_mtime_ns, st.st_size))
                if want and n[:-len(EXT)].casefold() == want:
                    mt = os.stat(e.path).st_mtime
        return {"sig": str(k), "mtime": mt}

    @staticmethod
    def _tags_of(text):
        got, at = front(text) if text.startswith("---") else ([], 0)
        if "#" in text:
            code = False
            for ln in text.split("\n")[at:]:
                if re.match(r"^\s*(```|~~~)", ln):
                    code = not code
                elif not code and "#" in ln:
                    got += TAG.findall(ln)
        return got

    def tags(self):
        """쓰던 태그와 노트 수 — 많은 것 먼저."""
        cnt, show = {}, {}
        for _n, _mt, text in self._all():
            for t in {x.casefold(): x for x in self._tags_of(text)}.items():
                cnt[t[0]] = cnt.get(t[0], 0) + 1
                show.setdefault(*t)
        return {"tags": [{"tag": show[k], "count": v} for k, v in sorted(cnt.items(), key=lambda x: (-x[1], x[0]))[:1000]]}

    def read(self, name):
        names = self._files()
        real = self._find(name, names) or self._resolve(name, names)
        if real is None:
            return {"name": safe_name(name), "exists": False, "text": "", "mtime": 0, "backlinks": self.backlinks(name), "unlinked": self.unlinked(name)}
        st = os.stat(self._path(real))
        _a, _b, text, ok, _l = self._notes_one(real, st)
        return {"name": real, "exists": True, "text": text, "mtime": st.st_mtime, "ro": not ok, "backlinks": self.backlinks(real), "unlinked": self.unlinked(real),
                "history": len(self._hist(real))}

    def backlinks(self, name):
        """이 노트를 [[ ]] 로 가리키는 다른 노트들 — 그 줄과 함께."""
        rows = self._all(full=True)
        ix = self._index([r[0] for r in rows])
        want = safe_name(name).casefold()
        real = ix.get(want)
        me = (real or want).casefold()
        base = want.rsplit("/", 1)[-1]
        tag = re.compile(r"(?:^|(?<=\s))#" + re.escape(base) + r"(?![" + TAG_CH + r"])", re.I) if " " not in base else None   # #이름 태그도 가리키는 것으로
        to = lambda x: (ix.get(x.strip().casefold()) or x.strip()).casefold() == me
        out = []
        for n, _mt, text, low in rows:
            if n.casefold() == me or base not in low:
                continue
            lines = [ln.strip()[:160] for ln in text.split("\n")
                     if ("[[" in ln and any(to(m.group(1)) for m in LINK.finditer(ln))) or (tag and "#" in ln and tag.search(ln))]
            if lines:
                out.append({"name": n, "lines": lines[:3]})
        out.sort(key=lambda x: x["name"].casefold())
        return out

    # ---------- 12-30 지난 판 — 고치기 전 글을 남긴다(옵시디언 File recovery 결: 5분에 하나). 확 줄어들면 5분 안이라도
    def _hdir(self, real):
        return os.path.join(self.dir, ".history", real.replace("/", SEP))

    def _hist(self, real):
        try:
            return sorted((n for n in os.listdir(self._hdir(real)) if HIST_ID.match(n)), reverse=True)
        except OSError:
            return []

    def _keep(self, real, old, new, force=False):
        have = self._hist(real)
        now = time.time()
        age = lambda n: now - time.mktime(time.strptime(n[:15], "%Y%m%d-%H%M%S"))
        if not old.strip() or old == new or not (force or not have or age(have[0]) >= HIST_GAP or (len(old) - len(new) > 100 and len(new) < len(old) * .7)):
            return
        d = self._hdir(real)
        try:
            os.makedirs(d, exist_ok=True)
            base = time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
            tid, k = base + EXT, 2
            while os.path.exists(os.path.join(d, tid)):
                tid = "%s-%d%s" % (base, k, EXT); k += 1
            with open(os.path.join(d, tid), "w", encoding="utf-8", newline="") as f:
                f.write(old)
            for n in [x for i, x in enumerate(have) if i >= HIST_MAX - 1 or age(x) > HIST_DAYS * 86400]:
                os.remove(os.path.join(d, n))
        except OSError:
            pass                                                     # 지난 판을 못 남겨도 저장은 한다

    def history(self, name):
        real = self._find(name)
        if real is None:
            raise ValueError("없는 노트입니다")
        out = []
        for n in self._hist(real):
            try:
                with open(os.path.join(self._hdir(real), n), encoding="utf-8", errors="replace") as f:
                    t = f.read()
            except OSError:
                continue
            out.append({"id": n, "at": time.mktime(time.strptime(n[:15], "%Y%m%d-%H%M%S")), "size": len(t), "text": t})
            if len(out) >= 60:
                break
        return {"name": real, "items": out}

    def save(self, name, text, base=None, force=False, seen=None):
        """저장. base = 화면이 마지막으로 읽은 mtime — 그 사이 밖(메모장 등)에서 고쳤으면 덮어쓰지 않는다. force = 지난 판을 꼭 남긴다."""
        text = str(text if text is not None else "").replace("\r\n", "\n")
        if len(text.encode("utf-8", "surrogatepass")) > MAX_TEXT:
            raise ValueError("노트가 너무 깁니다(1MB 까지)")
        with self.lock:
            real = self._find(name) or safe_name(name)
            p = self._path(real)
            crlf = False
            if os.path.isfile(p):
                if base and abs(os.stat(p).st_mtime - float(base)) > 0.001:
                    raise ValueError("다른 곳에서 이 노트를 고쳤습니다 — 다시 열어 주세요")
                raw = self._raw(real)
                old, ok = decode(raw)
                if not ok:
                    raise ValueError("이 파일의 글자를 읽을 수 없어 고치지 않습니다(망가질 수 있어요)")
                crlf = "\r\n" in old and old.count("\r\n") * 2 > old.count("\n")
                self._keep(real, old.replace("\r\n", "\n"), text, force)
            elif base:
                raise ValueError("다른 곳에서 이 노트를 옮기거나 지웠습니다 — 다시 열어 주세요")
            os.makedirs(os.path.dirname(p), exist_ok=True)
            tmp = p + ".tmp"
            with open(tmp, "w", encoding="utf-8", errors="replace", newline="") as f:
                f.write(text.replace("\n", "\r\n") if crlf else text)
            calm = seen is not None and self.sig()["sig"] == seen            # 화면이 마지막으로 본 뒤 밖에서 바뀐 것이 없으면 새 표시를 준다
            _move(tmp, p)
            return dict({"ok": True, "name": real, "mtime": os.stat(p).st_mtime, "history": len(self._hist(real))}, **({"sig": self.sig()["sig"]} if calm else {}))

    def keep_mine(self, name, text):
        """부딪쳤을 때 내가 쓰던 글을 따로 — 「이름 (내가 쓴 것)」"""
        n = self._free(safe_name(name)[:70].rstrip() + " (내가 쓴 것)")
        return self.save(n, text)

    def rename(self, old, new):
        """이름 바꾸기·폴더 옮기기 — 다른 노트의 [[옛 이름]] · [[옛 이름#…]] · [[옛 이름|…]] 도 같이 바꾼다."""
        with self.lock:
            names = self._files()
            real = self._find(old, names)
            if real is None:
                raise ValueError("없는 노트입니다")
            new = safe_name(new)
            if new == real:
                return {"ok": True, "name": real, "changed": 0}
            other = self._find(new, names)
            if other is not None and other != real:
                raise ValueError("같은 이름의 노트가 이미 있습니다")
            before = self._index(names)
            os.makedirs(os.path.dirname(self._path(new)), exist_ok=True)
            _move(self._path(real), self._path(new))
            try:
                if os.path.isdir(self._hdir(real)) and not os.path.exists(self._hdir(new)):
                    os.rename(self._hdir(real), self._hdir(new))
            except OSError:
                pass
            now_names = [n for n in names if n != real] + [new]
            after = self._index(now_names)
            short = new.rsplit("/", 1)[-1]
            to = short if after.get(short.casefold()) == new else new
            changed = 0

            def sub(m):
                t = m.group(1).strip()
                hit = before.get(t.casefold())
                if hit != real or (after.get(t.casefold()) == new and t.rsplit("/", 1)[-1] == short and "/" not in t):
                    return m.group(0)
                return "[[" + (new if "/" in t else to) + (m.group(2) or "") + (m.group(3) or "") + "]]"
            for n in now_names:
                try:
                    text = self._text(n)
                except OSError:
                    continue
                got = LINK.sub(sub, text)
                if got != text:
                    self.save(n, got); changed += 1
            return {"ok": True, "name": new, "changed": changed}

    def remove(self, names):
        """하나(이름) 또는 여러 개(목록)를 .trash 로 → gone = 되살릴 때 쓸 휴지통 파일 이름들."""
        reals = []
        have = self._files()
        for n in names if isinstance(names, list) else [names]:
            real = self._find(n, have)
            if real is None:
                raise ValueError("없는 노트입니다")
            if real not in reals:
                reals.append(real)
        if not reals:
            raise ValueError("지울 노트가 없습니다")
        trash = os.path.join(self.dir, ".trash")
        os.makedirs(trash, exist_ok=True)
        gone, base = [], time.strftime("%Y%m%d-%H%M%S")
        for real in reals:
            flat = real.replace("/", SEP)
            tid, k = "%s.%s%s" % (flat, base, EXT), 2
            while os.path.exists(os.path.join(trash, tid)):            # 같은 초에 같은 이름을 또 지워도 앞의 것을 덮지 않게
                tid = "%s.%s-%d%s" % (flat, base, k, EXT); k += 1
            _move(self._path(real), os.path.join(trash, tid))
            gone.append(tid)
        return {"ok": True, "gone": gone}

    # ---------- 12-30 그림 — notes/첨부/ 에 파일로, 글에는 ![[이름.png]]
    def attach(self, name, data):
        ext = str(name or "").rsplit(".", 1)[-1].lower()
        if ext not in IMG:
            raise ValueError("그림 파일만 넣을 수 있습니다(png·jpg·gif·webp·bmp·svg)")
        try:
            raw = base64.b64decode(str(data or ""), validate=True)
        except ValueError:
            raise ValueError("그림을 읽지 못했습니다")
        if not raw or len(raw) > MAX_IMG:
            raise ValueError("그림이 너무 큽니다(15MB 까지)" if raw else "그림이 비었습니다")
        stem = re.sub(r"[\[\]#|^]", " ", BAD.sub(" ", str(name).rsplit(".", 1)[0]))
        stem = re.sub(r"\s+", " ", stem).strip(" .")[:60]
        if not stem or stem.lower() in ("image", "clipboard", "붙여넣기"):
            stem = "그림 " + time.strftime("%Y%m%d-%H%M%S")
        d = os.path.join(self.dir, ATTACH)
        os.makedirs(d, exist_ok=True)
        have, n, k = {x.rsplit("/", 1)[-1].casefold() for x, _e in self._walk()}, stem, 2
        while (n + "." + ext).casefold() in have:
            n = "%s (%d)" % (stem, k); k += 1
        with open(os.path.join(d, n + "." + ext), "xb") as f:
            f.write(raw)
        return {"ok": True, "name": n + "." + ext}

    def image(self, name, note=""):
        """![[그림.png]]·![](폴더/그림.png) → {type, data}. 노트 폴더 안의 그림만."""
        want = str(name or "").replace("\\", "/").strip().casefold()
        while want.startswith("./"):
            want = want[2:]
        if want.rsplit(".", 1)[-1] not in IMG:
            raise ValueError("그림이 아닙니다")
        here = str(note or "").rsplit("/", 1)[0].casefold() + "/" if "/" in str(note or "") else ""
        files = {n.casefold(): e for n, e in self._walk()}
        e = files.get(here + want) or files.get(want) or next((files[n] for n in sorted(files, key=lambda n: (n.count("/"), n)) if n.rsplit("/", 1)[-1] == want), None)
        if e is None:
            raise ValueError("그림이 없습니다 — " + str(name)[:80])
        if e.stat().st_size > MAX_IMG:
            raise ValueError("그림이 너무 큽니다(15MB 까지)")
        with open(e.path, "rb") as f:
            return {"type": IMG[want.rsplit(".", 1)[-1]], "data": base64.b64encode(f.read()).decode()}

    # ---------- 12-23 휴지통 — 저절로 비우지 않는다(사람이 「완전히 지우기」 할 때만)
    def _trash(self):
        try:
            names = os.listdir(os.path.join(self.dir, ".trash"))
        except OSError:
            return []
        return [n for n in names if TRASHED.match(n)]

    def _tid(self, tid):
        tid = str(tid or "")
        if BAD.search(tid) or tid not in self._trash():
            raise ValueError("휴지통에 없습니다 — 다시 불러 주세요")
        return os.path.join(self.dir, ".trash", tid)

    def trash_list(self):
        out = []
        for tid in self._trash():
            m = TRASHED.match(tid)
            try:
                with open(os.path.join(self.dir, ".trash", tid), encoding="utf-8-sig", errors="replace") as f:
                    text = f.read()
                at = time.mktime(time.strptime(m.group(2), "%Y%m%d-%H%M%S"))
            except (OSError, ValueError, OverflowError):
                continue
            out.append({"id": tid, "name": m.group(1).replace(SEP, "/"), "at": at, "summary": self._summary(text)})
        out.sort(key=lambda x: -x["at"])
        return {"items": out}

    def _free(self, name):
        """안 쓰는 이름 — 있으면 「이름 (2)」."""
        have = {n.casefold() for n in self._files()}
        pre, _s, last = name.rpartition("/")
        pre = pre + "/" if pre else ""
        n, k = last, 2
        while (pre + n).casefold() in have:
            tail = " (%d)" % k
            n = last[:80 - len(tail)].rstrip() + tail; k += 1
        return pre + n

    def restore(self, tids):
        """휴지통에서 되살리기 — 그 사이 같은 이름이 생겼으면 「이름 (2)」 로(덮어쓰지 않음)."""
        srcs = [self._tid(t) for t in (tids if isinstance(tids, list) else [tids])]
        if not srcs:
            raise ValueError("되살릴 노트가 없습니다")
        names = []
        for p in srcs:
            n = self._free(safe_name(TRASHED.match(os.path.basename(p)).group(1).replace(SEP, "/")))
            os.makedirs(os.path.dirname(self._path(n)), exist_ok=True)
            _move(p, self._path(n))
            names.append(n)
        return {"ok": True, "names": names}

    def purge(self, tids):
        """휴지통에서 완전히 지우기 — 되돌릴 수 없다(화면이 먼저 묻는다)."""
        srcs = [self._tid(t) for t in (tids if isinstance(tids, list) else [tids])]
        for p in srcs:
            os.remove(p)
            n = TRASHED.match(os.path.basename(p)).group(1)
            if self._find(n.replace(SEP, "/")) is None and not any(TRASHED.match(t).group(1) == n for t in self._trash()):
                shutil.rmtree(os.path.join(self.dir, ".history", n), ignore_errors=True)      # 완전히 지우면 지난 판도
        return {"ok": True, "count": len(srcs)}

    def copy(self, name):
        real = self._find(name)
        if real is None:
            raise ValueError("없는 노트입니다")
        return self.save(self._free(real[:len(real.rpartition("/")[0]) + 74].rstrip() + " 복사본"), self._text(real))

    def zip_all(self, dst):
        """노트 전부를 zip 하나로(.trash 는 빼고)."""
        names = sorted(self._files(), key=str.casefold)
        if not names:
            raise ValueError("내보낼 노트가 없습니다")
        pics = [(n, e.path) for n, e in self._walk() if n.rsplit(".", 1)[-1].lower() in IMG]
        with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
            for n in names:
                z.write(self._path(n), n + EXT)
            for n, p in pics:                                           # 노트에 넣은 그림도
                z.write(p, n)
        return len(names)

    # ---------- 12-14 Logseq 결(기능만) — 할 일 모음 · 쿼리 · 링크 없는 언급
    def _all(self, full=False):
        """(이름, mtime, 본문[, 소문자 본문]) — 최근 고친 노트 먼저."""
        out, live = [], set()
        for n, e in self._walk():
            if not n.lower().endswith(EXT):
                continue
            n = n[:-len(EXT)]
            live.add(n)
            try:
                st = e.stat()
                g = self._memo.get(n)
                if not g or g[0] != st.st_mtime_ns or g[1] != st.st_size:
                    g = self._notes_one(n)
                out.append((n, g[0] / 1e9, g[2], g[4]) if full else (n, g[0] / 1e9, g[2]))
            except OSError:
                continue
        for n in [n for n in list(self._memo) if n not in live]:
            self._memo.pop(n, None)
        out.sort(key=lambda x: -x[1])
        return out

    def tasks(self, limit=300):
        """모든 노트의 안 끝난 - [ ] 줄(내용 있는 것만) → [{name, line, text}]."""
        out = []
        for n, _mt, text in self._all():
            for i, ln in enumerate(text.split("\n")):
                m = TASK.match(ln)
                if m and m.group(2) == " " and m.group(3).strip():
                    out.append({"name": n, "line": i, "text": m.group(3).strip()[:300], "task": " "})
                    if len(out) >= limit:
                        return {"tasks": out, "more": True}
        return {"tasks": out, "more": False}

    def toggle(self, name, line, text, on):
        """다른 화면(할 일 모음·쿼리)에서 체크 — 그 줄 글이 아직 같을 때만 바꾼다(그 사이 고쳤으면 거절)."""
        real = self._find(name)
        if real is None:
            raise ValueError("없는 노트입니다")
        src = self._text(real)
        ls = src.split("\n")
        i = int(line)
        m = TASK.match(ls[i]) if 0 <= i < len(ls) else None
        if not m or m.group(3).strip()[:300] != str(text or "").strip()[:300]:
            raise ValueError("그 사이 노트가 바뀌었습니다 — 다시 불러 주세요")
        ls[i] = ls[i][:m.start(2)] + ("x" if on else " ") + ls[i][m.end(2):]
        return self.save(real, "\n".join(ls))

    def query(self, q, limit=200):
        """{{query …}} — 「#태그」 그 태그가 붙은 줄 · 「할 일」「todo」 안 끝난 할 일 · 「[[이름]]」 그 노트를 가리키는 줄 · 그 밖은 글자가 든 줄."""
        q = " ".join(str(q or "").split())
        tagq = q[1:] if re.fullmatch("#[" + TAG_CH + "]+", q) else ""
        if not q:
            raise ValueError("무엇을 찾을지 적어 주세요 — 예: {{query #회의}}")
        if q.casefold() in ("할 일", "할일", "todo", "task", "tasks"):
            t = self.tasks(limit)
            return {"q": q, "kind": "tasks", "items": t["tasks"], "more": t["more"]}
        m = LINK.fullmatch(q)
        if m:
            want = m.group(1).strip().casefold()
            hit = lambda ln: any(x.group(1).strip().casefold() == want for x in LINK.finditer(ln))
            kind = "link"
        elif tagq:
            hit = lambda ln: "#" in ln and any(tag_hit(t, tagq) for t in TAG.findall(ln))
            kind = "tag"
        else:
            low = q.casefold()
            hit = lambda ln: low in ln.casefold()
            kind = "text"
        items = []
        for n, _mt, text in self._all():
            ftags, at = front(text)
            if kind == "tag" and any(tag_hit(t, tagq) for t in ftags):    # 속성의 tags — 노트 첫 줄로
                items.append({"name": n, "line": at, "text": self._summary("\n".join(text.split("\n")[at:])) or n})
            for i, ln in enumerate(text.split("\n")):
                if i < at or not ln.strip() or QUERY.match(ln.strip()) or not hit(ln):
                    continue
                it = {"name": n, "line": i, "text": ln.strip()[:300]}
                tm = TASK.match(ln)
                if tm:
                    it["task"], it["text"] = tm.group(2), tm.group(3).strip()[:300]
                items.append(it)
                if len(items) >= limit:
                    return {"q": q, "kind": kind, "items": items, "more": True}
        return {"q": q, "kind": kind, "items": items, "more": False}

    @staticmethod
    def _plain_spans(text):
        """[[ ]] 와 `코드` 밖의 구간들 — 링크 없는 언급은 여기서만 찾는다."""
        at = 0
        for m in re.finditer(r"\[\[[^\[\]\n]*\]\]|`[^`\n]*`", text):
            yield at, m.start()
            at = m.end()
        yield at, len(text)

    def unlinked(self, name):
        """이 노트 이름이 [[ ]] 없이 나온 다른 노트들 — 그 줄과 함께(이름 2글자 이상만)."""
        full = self._find(name) or safe_name(name)
        real = full.rsplit("/", 1)[-1]
        if len(real) < 2:
            return []
        low = real.casefold()
        rx = re.compile(r"(?<!#)" + re.escape(real), re.I)       # #이름 태그는 이미 가리키는 것
        out = []
        for n, _mt, text, lt in self._all(full=True):
            if n.casefold() == full.casefold() or low not in lt:
                continue
            lines = []
            for ln in text.split("\n"):
                if low in ln.casefold() and any(rx.search(ln, a, b) for a, b in self._plain_spans(ln)):
                    lines.append(ln.strip()[:160])
            if lines:
                out.append({"name": n, "lines": lines[:3], "count": len(lines)})
        out.sort(key=lambda x: x["name"].casefold())
        return out

    def link_mentions(self, target, name):
        """target 노트 안의 name 언급(링크 밖)을 [[name]] 으로 — 대소문자가 다르면 [[name|보이던 글]]."""
        real = self._find(name)
        tgt = self._find(target)
        if real is None or tgt is None:
            raise ValueError("없는 노트입니다")
        real = real.rsplit("/", 1)[-1]
        rx = re.compile(r"(?<!#)" + re.escape(real), re.I)
        src = self._text(tgt)
        out, n = [], 0
        for ln in src.split("\n"):
            parts, at = [], 0
            for a, b in self._plain_spans(ln):
                parts.append(ln[at:a])
                seg = ln[a:b]

                def sub(m):
                    nonlocal n
                    n += 1
                    return "[[" + real + "]]" if m.group(0) == real else "[[" + real + "|" + m.group(0) + "]]"
                parts.append(rx.sub(sub, seg))
                at = b
            out.append("".join(parts))
        if not n:
            return {"ok": True, "changed": 0}
        self.save(tgt, "\n".join(out))
        return {"ok": True, "changed": n}

    def action(self, data):
        """POST /api/notes 한 곳으로 — {list:q} · {read:name} · {save:{name,text,base}} · {rename:{from,to}} · {remove:name}
        · {trash:1} · {restore:[휴지통 파일]} · {purge:[휴지통 파일]} · {copy:name}(12-23, remove 도 목록으로 여러 개)
        · {tasks:1} · {toggle:{name,line,text,on}} · {query:q} · {link:{target,name}}(12-14)."""
        data = data if isinstance(data, dict) else {}
        if "sig" in data:                                              # 12-30 {sig:이름} · {tags:1} · {history:이름} · {keep:{name,text}} · {attach:{name,data}} · {image:이름, note}
            return self.sig(data.get("sig"))
        if "tags" in data:
            return self.tags()
        if "history" in data:
            return self.history(data.get("history"))
        if isinstance(data.get("keep"), dict):
            return self.keep_mine(data["keep"].get("name"), data["keep"].get("text"))
        if isinstance(data.get("attach"), dict):
            return self.attach(data["attach"].get("name"), data["attach"].get("data"))
        if "image" in data:
            return self.image(data.get("image"), data.get("note"))
        if "tasks" in data:
            return self.tasks()
        if isinstance(data.get("toggle"), dict):
            t = data["toggle"]
            return self.toggle(t.get("name"), t.get("line", -1), t.get("text"), bool(t.get("on")))
        if "query" in data:
            return self.query(data.get("query"))
        if isinstance(data.get("link"), dict):
            k = data["link"]
            return self.link_mentions(k.get("target"), k.get("name"))
        if "list" in data:
            return self.list(data.get("list"))
        if "read" in data:
            return self.read(data.get("read"))
        if isinstance(data.get("save"), dict):
            s = data["save"]
            return self.save(s.get("name"), s.get("text"), s.get("base"), bool(s.get("force")), s.get("seen"))
        if isinstance(data.get("rename"), dict):
            r = data["rename"]
            return self.rename(r.get("from"), r.get("to"))
        if "trash" in data:
            return self.trash_list()
        if "restore" in data:
            return self.restore(data.get("restore"))
        if "purge" in data:
            return self.purge(data.get("purge"))
        if "copy" in data:
            return self.copy(data.get("copy"))
        if "remove" in data:
            return self.remove(data.get("remove"))
        raise ValueError("잘못된 요청")


# ---------- 📤 내보내기(12-03, 묶음 ③) — 대화·노트 → .md 파일. 문서\D&C 내보내기 에 쓰고 탐색기로 그 파일을 보여 준다 ----------
STATUS_KO = {"done": "완료", "error": "오류", "ask": "답할 것", "confirm": "확인 대기", "running": "작업 중", "queued": "대기", "sent": "보냄"}


def file_name(text, limit=60):
    """파일 이름으로 쓸 수 있게 — 못 쓰는 글자는 빼고 길이를 자른다."""
    n = re.sub(r"\s+", " ", BAD.sub(" ", str(text or ""))).strip().strip(".")[:limit].strip()
    return n or "내보내기"


def export_dir():
    """「문서 / D&C 내보내기」 — 원드라이브로 옮겨진 문서 폴더도 찾는다."""
    home = os.path.expanduser("~")
    docs = os.path.join(home, "Documents")
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0 and buf.value:   # CSIDL_PERSONAL
                docs = buf.value
        except Exception:
            pass
    if not os.path.isdir(docs):
        docs = home
    d = os.path.join(docs, "D&C 내보내기")
    os.makedirs(d, exist_ok=True)
    return d


def unique_path(folder, base, ext):
    p = os.path.join(folder, base + ext)
    k = 2
    while os.path.exists(p):
        p = os.path.join(folder, "%s (%d)%s" % (base, k, ext)); k += 1
    return p


def reveal(path):
    """탐색기(맥은 Finder)로 그 파일을 골라 보여 준다 — 못 열어도 내보내기는 끝난 것."""
    try:
        if sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path])
        else:
            subprocess.Popen(["xdg-open", os.path.dirname(path)])
    except OSError:
        pass


def _when(ts):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else ""


def thread_markdown(t, me="나", bot="D&C"):
    """대화 하나 → 마크다운. 말마다 「### 누가 · 언제」 + 본문(메일 본문 그대로)."""
    no = "T%s " % t["no"] if t.get("no") else ""
    mode = "수정 허용" if t.get("mode") == "write" else "읽기"
    head = ["# %s%s" % (no, t.get("title") or "(제목 없음)"), "",
            "- 상태: %s · %s%s" % (STATUS_KO.get(t.get("status"), t.get("status") or ""), mode, " · #" + t["tag"] if t.get("tag") else ""),
            "- 내보낸 때: %s · 말 %d개" % (_when(time.time()), len(t.get("msgs") or [])), ""]
    body = []
    for m in t.get("msgs") or []:
        who = bot if m.get("bot") else me
        text = str(m.get("text") or m.get("rest") or "").replace("\r\n", "\n").strip()
        extra = " · 오류" if m.get("bot") and m.get("status") == "error" else ""
        body += ["---", "", "### %s · %s%s" % (who, _when(m.get("ts")), extra), "", text or "(빈 말)", ""]
    return "\n".join(head + body).rstrip() + "\n"
