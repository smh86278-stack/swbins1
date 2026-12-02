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
RESERVED = {"CON", "PRN", "AUX", "NUL", *("COM%d" % i for i in range(1, 10)), *("LPT%d" % i for i in range(1, 10))}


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
        return {"notes": out}

    def read(self, name):
        real = self._find(name)
        if real is None:
            return {"name": safe_name(name), "exists": False, "text": "", "mtime": 0, "backlinks": self.backlinks(name)}
        p = os.path.join(self.dir, real + EXT)
        return {"name": real, "exists": True, "text": self._text(real), "mtime": os.stat(p).st_mtime, "backlinks": self.backlinks(real)}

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
            lines = [ln.strip()[:160] for ln in text.splitlines() if any(m.group(1).strip().casefold() == want for m in LINK.finditer(ln))]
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
        os.replace(tmp, p)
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
        os.replace(os.path.join(self.dir, real + EXT), os.path.join(self.dir, new + EXT))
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

    def remove(self, name):
        real = self._find(name)
        if real is None:
            raise ValueError("없는 노트입니다")
        trash = os.path.join(self.dir, ".trash")
        os.makedirs(trash, exist_ok=True)
        dst = os.path.join(trash, "%s.%s%s" % (real, time.strftime("%Y%m%d-%H%M%S"), EXT))
        os.replace(os.path.join(self.dir, real + EXT), dst)
        return {"ok": True}

    def zip_all(self, dst):
        """노트 전부를 zip 하나로(.trash 는 빼고)."""
        names = sorted(self._files(), key=str.casefold)
        if not names:
            raise ValueError("내보낼 노트가 없습니다")
        with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
            for n in names:
                z.write(os.path.join(self.dir, n + EXT), n + EXT)
        return len(names)

    def action(self, data):
        """POST /api/notes 한 곳으로 — {list:q} · {read:name} · {save:{name,text,base}} · {rename:{from,to}} · {remove:name}."""
        data = data if isinstance(data, dict) else {}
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
