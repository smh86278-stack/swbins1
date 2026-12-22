"""📝 노트(12-03, 메신저 정리 묶음 ② — 옵시디언 결) — 마크다운 메모 · [[링크]] · 백링크 · 오늘 노트.

노트 하나 = <LOCALDATA>/notes/<이름>.md 파일 하나. 메신저 밖(메모장·옵시디언·VS Code)에서 열어도 그대로 읽힌다.
이 PC 에만 — 메일·다른 PC 와 나누지 않는다. 지우면 notes/.trash/ 로 옮길 뿐(되살릴 수 있게).
화면은 notes.js, 주소는 chat.py 의 POST /api/notes(토큰이 있어야 읽힌다 — 메모는 사적인 글이라 토큰 없는 GET 으로 열지 않는다).
"""
import os
import re
import subprocess
import sys
import time
import zipfile

EXT = ".md"
MAX_TEXT = 1_000_000                  # 노트 하나 1MB — 이보다 크면 메모가 아니라 파일이다
BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
LINK = re.compile(r"\[\[([^\[\]|#\n]+)(#[^\[\]|\n]*)?(\|[^\[\]\n]*)?\]\]")
TRASHED = re.compile(r"^(.+)\.(\d{8}-\d{6})(?:-\d+)?\.md$")                 # .trash 안 파일 — <이름>.<지운 때>[-n].md
TASK = re.compile(r"^(\s*(?:[-*+]|\d+[.)])\s+)\[([ xX])\]\s?(.*)$")          # - [ ] 할 일 — 2 = 표시, 3 = 글
QUERY = re.compile(r"^\{\{\s*(?:query|쿼리)\s+(.+?)\s*\}\}$", re.I)           # {{query #태그}} 줄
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


def safe_name(name):
    """파일 이름이 될 노트 이름 — 폴더 밖으로 못 나가게, 윈도우가 못 만드는 이름은 거절."""
    n = re.sub(r"\s+", " ", str(name or "")).strip().rstrip(".")
    if n.lower().endswith(EXT):
        n = n[:-len(EXT)].strip()
    if not n:
        raise ValueError("노트 이름이 비었습니다")
    if BAD.search(n) or n.startswith(".") or n.upper() in RESERVED:
        raise ValueError('노트 이름에 \\ / : * ? " < > | 는 쓸 수 없습니다')
    if len(n) > 80:
        raise ValueError("노트 이름은 80자까지입니다")
    return n


class Notes:
    def __init__(self, folder):
        self.dir = folder

    def _path(self, name):
        return os.path.join(self.dir, safe_name(name) + EXT)

    def _files(self):
        try:
            names = os.listdir(self.dir)
        except OSError:
            return []
        return [n[:-len(EXT)] for n in names if n.lower().endswith(EXT) and not n.startswith(".")
                and os.path.isfile(os.path.join(self.dir, n))]

    def _find(self, name):
        """대소문자 무시로 실제 이름 찾기(윈도우 파일 이름과 같게) — 없으면 None."""
        want = safe_name(name).casefold()
        return next((n for n in self._files() if n.casefold() == want), None)

    def _text(self, name):
        with open(os.path.join(self.dir, name + EXT), encoding="utf-8-sig", errors="replace", newline="") as f:
            return f.read()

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
        for ln in (text or "").splitlines():
            s = ln.strip().lstrip("#").strip()
            if s:
                return s[:80]
        return ""

    def list(self, q=""):
        """노트 목록(최근 고친 것 먼저). q 가 있으면 이름·본문에서 찾고 맞은 줄을 보여 준다."""
        q = str(q or "").strip().casefold()
        out = []
        for n in self._files():
            p = os.path.join(self.dir, n + EXT)
            try:
                st = os.stat(p); text = self._text(n)
            except OSError:
                continue
            it = {"name": n, "mtime": st.st_mtime, "size": st.st_size, "summary": self._summary(text), "links": self.links(text)}
            if q:
                if q in n.casefold():
                    it["hit"] = ""
                else:
                    line = next((ln.strip() for ln in text.splitlines() if q in ln.casefold()), None)
                    if line is None:
                        continue
                    it["hit"] = line[:120]
            out.append(it)
        out.sort(key=lambda x: -x["mtime"])
        return {"notes": out, "trash": len(self._trash())}

    def read(self, name):
        real = self._find(name)
        if real is None:
            return {"name": safe_name(name), "exists": False, "text": "", "mtime": 0, "backlinks": self.backlinks(name),
                    "unlinked": self.unlinked(name)}
        p = os.path.join(self.dir, real + EXT)
        return {"name": real, "exists": True, "text": self._text(real), "mtime": os.stat(p).st_mtime, "backlinks": self.backlinks(real),
                "unlinked": self.unlinked(real)}

    def backlinks(self, name):
        """이 노트를 [[ ]] 로 가리키는 다른 노트들 — 그 줄과 함께."""
        want = safe_name(name).casefold()
        out = []
        for n in self._files():
            if n.casefold() == want:
                continue
            try:
                text = self._text(n)
            except OSError:
                continue
            tag = re.compile(r"(?:^|(?<=\s))#" + re.escape(want) + r"(?![0-9A-Za-z가-힣_\-/])", re.I) if " " not in want else None   # #이름 태그도 가리키는 것으로
            lines = [ln.strip()[:160] for ln in text.splitlines()
                     if any(m.group(1).strip().casefold() == want for m in LINK.finditer(ln)) or (tag and tag.search(ln))]
            if lines:
                out.append({"name": n, "lines": lines[:3]})
        out.sort(key=lambda x: x["name"].casefold())
        return out

    def save(self, name, text, base=None):
        """저장. base = 화면이 마지막으로 읽은 mtime — 그 사이 밖(메모장 등)에서 고쳤으면 덮어쓰지 않는다."""
        text = str(text if text is not None else "")
        if len(text.encode("utf-8")) > MAX_TEXT:
            raise ValueError("노트가 너무 깁니다(1MB 까지)")
        real = self._find(name) or safe_name(name)
        p = os.path.join(self.dir, real + EXT)
        if base and os.path.isfile(p) and abs(os.stat(p).st_mtime - float(base)) > 0.001:
            raise ValueError("다른 곳에서 이 노트를 고쳤습니다 — 다시 열어 주세요")
        os.makedirs(self.dir, exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        _move(tmp, p)
        return {"ok": True, "name": real, "mtime": os.stat(p).st_mtime}

    def rename(self, old, new):
        """이름 바꾸기 — 다른 노트의 [[옛 이름]] · [[옛 이름#…]] · [[옛 이름|…]] 도 같이 바꾼다."""
        real = self._find(old)
        if real is None:
            raise ValueError("없는 노트입니다")
        new = safe_name(new)
        if new == real:
            return {"ok": True, "name": real, "changed": 0}
        other = self._find(new)
        if other is not None and other != real:
            raise ValueError("같은 이름의 노트가 이미 있습니다")
        _move(os.path.join(self.dir, real + EXT), os.path.join(self.dir, new + EXT))
        want, changed = real.casefold(), 0

        def sub(m):
            if m.group(1).strip().casefold() != want:
                return m.group(0)
            return "[[" + new + (m.group(2) or "") + (m.group(3) or "") + "]]"
        for n in self._files():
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
        for n in names if isinstance(names, list) else [names]:
            real = self._find(n)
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
            tid, k = "%s.%s%s" % (real, base, EXT), 2
            while os.path.exists(os.path.join(trash, tid)):            # 같은 초에 같은 이름을 또 지워도 앞의 것을 덮지 않게
                tid = "%s.%s-%d%s" % (real, base, k, EXT); k += 1
            _move(os.path.join(self.dir, real + EXT), os.path.join(trash, tid))
            gone.append(tid)
        return {"ok": True, "gone": gone}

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
            out.append({"id": tid, "name": m.group(1), "at": at, "summary": self._summary(text)})
        out.sort(key=lambda x: -x["at"])
        return {"items": out}

    def _free(self, name):
        """안 쓰는 이름 — 있으면 「이름 (2)」."""
        n, k = name, 2
        while self._find(n) is not None:
            tail = " (%d)" % k
            n = name[:80 - len(tail)].rstrip() + tail; k += 1
        return n

    def restore(self, tids):
        """휴지통에서 되살리기 — 그 사이 같은 이름이 생겼으면 「이름 (2)」 로(덮어쓰지 않음)."""
        srcs = [self._tid(t) for t in (tids if isinstance(tids, list) else [tids])]
        if not srcs:
            raise ValueError("되살릴 노트가 없습니다")
        names = []
        for p in srcs:
            n = self._free(safe_name(TRASHED.match(os.path.basename(p)).group(1)))
            _move(p, os.path.join(self.dir, n + EXT))
            names.append(n)
        return {"ok": True, "names": names}

    def purge(self, tids):
        """휴지통에서 완전히 지우기 — 되돌릴 수 없다(화면이 먼저 묻는다)."""
        srcs = [self._tid(t) for t in (tids if isinstance(tids, list) else [tids])]
        for p in srcs:
            os.remove(p)
        return {"ok": True, "count": len(srcs)}

    def copy(self, name):
        real = self._find(name)
        if real is None:
            raise ValueError("없는 노트입니다")
        return self.save(self._free(real[:76].rstrip() + " 복사본"), self._text(real))

    def zip_all(self, dst):
        """노트 전부를 zip 하나로(.trash 는 빼고)."""
        names = sorted(self._files(), key=str.casefold)
        if not names:
            raise ValueError("내보낼 노트가 없습니다")
        with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
            for n in names:
                z.write(os.path.join(self.dir, n + EXT), n + EXT)
        return len(names)

    # ---------- 12-14 Logseq 결(기능만) — 할 일 모음 · 쿼리 · 링크 없는 언급
    def _all(self):
        """(이름, mtime, 본문) — 최근 고친 노트 먼저."""
        out = []
        for n in self._files():
            try:
                out.append((n, os.stat(os.path.join(self.dir, n + EXT)).st_mtime, self._text(n)))
            except OSError:
                continue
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
        elif re.fullmatch(r"#[0-9A-Za-z가-힣_\-/]+", q):
            rx = re.compile(r"(?:^|(?<=\s))" + re.escape(q) + r"(?![0-9A-Za-z가-힣_\-/])", re.I)
            hit = lambda ln: bool(rx.search(ln))
            kind = "tag"
        else:
            low = q.casefold()
            hit = lambda ln: low in ln.casefold()
            kind = "text"
        items = []
        for n, _mt, text in self._all():
            for i, ln in enumerate(text.split("\n")):
                if not ln.strip() or QUERY.match(ln.strip()) or not hit(ln):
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
        real = self._find(name) or safe_name(name)
        if len(real) < 2:
            return []
        rx = re.compile(r"(?<!#)" + re.escape(real), re.I)       # #이름 태그는 이미 가리키는 것
        out = []
        for n, _mt, text in self._all():
            if n.casefold() == real.casefold():
                continue
            lines = []
            for ln in text.split("\n"):
                if any(rx.search(ln, a, b) for a, b in self._plain_spans(ln)):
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
            return self.save(s.get("name"), s.get("text"), s.get("base"))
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
