"""Claude Code 세션 본문 찾기 — 12-15, ccsight·ccfullsearch 류에서 기능만.

~/.claude/projects/<폴더>/<세션>.jsonl 의 사람 말·Claude 말·도구 호출 요약(명령·파일)만 뽑아 메모리 색인으로 둔다.
· 처음 한 번 다 훑고(이 PC 880개·4.6GB → 본문 1,250만 자, 13초 남짓), 그 뒤엔 1분마다 커진 파일의 늘어난 부분만 더 읽는다.
· 다음 시작이 빠르게 LOCALDATA/sessfind.json.gz 에 남긴다(이 PC 에만, 세션 기록에서 뽑은 것이라 새 정보는 없다).
· 하위 에이전트 기록(agent-*·subagents)은 뺀다.
"""
import calendar
import glob
import gzip
import json
import os
import re
import threading
import time

ROLE_USER, ROLE_AI, ROLE_TOOL = "u", "a", "t"
MSG_CAP = 4000                       # 말 하나에 남기는 글자
TOOL_KEYS = ("command", "file_path", "path", "pattern", "url", "query", "description", "prompt")
SID_RE = re.compile(r"[0-9A-Za-z\-]{8,80}")
SKIP_USER = ("<command-", "<local-command", "Caveat:", "<system-reminder>", "[Request interrupted")
VERSION = 1


def _ts(s):
    try:
        return calendar.timegm(time.strptime(str(s)[:19], "%Y-%m-%dT%H:%M:%S"))          # 기록 시각은 UTC(…Z)
    except (ValueError, OverflowError):
        return 0


def _text(c):
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(str(x.get("text") or "") for x in c if isinstance(x, dict) and x.get("type") == "text")
    return ""


def _tool_line(x):
    inp = x.get("input") if isinstance(x.get("input"), dict) else {}
    bits = [str(inp[k])[:300] for k in TOOL_KEYS if isinstance(inp.get(k), (str, int)) and str(inp.get(k)).strip()]
    return ("%s %s" % (x.get("name") or "?", " · ".join(bits[:2]))).strip()


def parse_lines(lines, info, msgs):
    """jsonl 줄(bytes) → info(cwd·branch·first·entry) 채우고 msgs 에 [ts, role, text] 덧붙임."""
    for ln in lines:
        if b'"user"' not in ln and b'"assistant"' not in ln:
            continue
        try:
            ev = json.loads(ln)
        except ValueError:
            continue
        if not isinstance(ev, dict) or ev.get("isSidechain"):
            continue
        typ = ev.get("type")
        if typ not in ("user", "assistant"):
            continue
        info["cwd"] = info.get("cwd") or str(ev.get("cwd") or "")
        info["branch"] = info.get("branch") or str(ev.get("gitBranch") or "")
        info["entry"] = info.get("entry") or str(ev.get("entrypoint") or "")
        ts = _ts(ev.get("timestamp"))
        c = (ev.get("message") or {}).get("content")
        if typ == "user":
            if ev.get("isMeta") or ev.get("isCompactSummary"):
                continue
            t = _text(c).strip()
            if not t or t.startswith(SKIP_USER):
                continue
            if not info.get("first"):
                info["first"] = t[:600]
            msgs.append([ts, ROLE_USER, t[:MSG_CAP]])
        else:
            t = _text(c).strip()
            if t:
                msgs.append([ts, ROLE_AI, t[:MSG_CAP]])
            if isinstance(c, list):
                tl = [_tool_line(x) for x in c if isinstance(x, dict) and x.get("type") == "tool_use"]
                if tl:
                    msgs.append([ts, ROLE_TOOL, "\n".join(tl)[:MSG_CAP]])
        if ts:
            info["last"] = max(info.get("last") or 0, ts)


class Index:
    def __init__(self, root, cache=None):
        self.root, self.cache = root, cache
        self.files = {}                    # 경로 → {size, mtime, off, sid, info{}, msgs[[ts, role, text]]}
        self.lock = threading.RLock()
        self.built_at, self.saved_at, self.dirty = 0.0, 0.0, False
        self.busy, self.err = False, ""
        self._load()

    # ---------- 남겨 두기
    def _load(self):
        if not self.cache:
            return
        try:
            with gzip.open(self.cache, "rt", encoding="utf-8") as f:
                d = json.load(f)
            if d.get("v") == VERSION and d.get("root") == self.root and isinstance(d.get("files"), dict):
                self.files = d["files"]
        except (OSError, ValueError, EOFError):
            pass

    def _save(self):
        if not self.cache or not self.dirty:
            return
        with self.lock:
            d = json.dumps({"v": VERSION, "root": self.root, "files": self.files}, ensure_ascii=False)
            self.dirty = False
        try:
            os.makedirs(os.path.dirname(self.cache), exist_ok=True)
            with gzip.open(self.cache + ".tmp", "wt", encoding="utf-8", compresslevel=3) as f:
                f.write(d)
            os.replace(self.cache + ".tmp", self.cache)
            self.saved_at = time.time()
        except OSError:
            self.dirty = True

    # ---------- 훑기
    def _paths(self):
        return [p for p in glob.glob(os.path.join(self.root, "*", "*.jsonl")) if not os.path.basename(p).startswith("agent-")]

    def refresh(self):
        """새·커진 파일만 읽는다(커졌으면 늘어난 부분만). 사라진 파일은 뺀다. → 바뀐 파일 수."""
        if self.busy:
            return 0
        self.busy, n = True, 0
        try:
            seen = set()
            for p in self._paths():
                seen.add(p)
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                cur = self.files.get(p)
                if cur and cur["size"] == st.st_size and cur["mtime"] == int(st.st_mtime):
                    continue
                grow = bool(cur and st.st_size > cur["size"] and cur.get("off"))
                ent = dict(cur, info=dict(cur["info"]), msgs=list(cur["msgs"])) if grow else \
                    {"sid": os.path.basename(p)[:-6], "info": {}, "msgs": [], "off": 0}
                try:
                    with open(p, "rb") as f:
                        f.seek(ent["off"])
                        data = f.read()
                except OSError:
                    continue
                end = data.rfind(b"\n") + 1                      # 쓰는 중인 마지막 줄은 다음에
                parse_lines(data[:end].splitlines(), ent["info"], ent["msgs"])
                ent.update(off=ent["off"] + end, size=st.st_size, mtime=int(st.st_mtime))
                with self.lock:
                    self.files[p] = ent
                n += 1
            gone = [p for p in self.files if p not in seen]
            with self.lock:
                for p in gone:
                    self.files.pop(p, None)
            if n or gone:
                self.dirty = True
            self.built_at, self.err = time.time(), ""
        except Exception as e:                                   # 색인 실패가 메신저를 멈추지 않게
            self.err = str(e)[:200]
        finally:
            self.busy = False
        if self.dirty and time.time() - self.saved_at > 300:
            self._save()
        return n

    def loop(self, every=60):
        while True:
            self.refresh()
            time.sleep(every)

    # ---------- 찾기
    def search(self, q, regex=False, folder="", days=0, role="", limit=60):
        q = str(q or "").strip()
        if not self.built_at and not self.busy:                  # 아직 한 번도 안 훑었으면 뒤에서 시작(찾기는 지금 있는 것으로)
            threading.Thread(target=self.refresh, daemon=True, name="sessfind-first").start()
        if not q:
            return {"list": [], "total": 0, "sessions": len(self.files), "ready": bool(self.built_at), "busy": self.busy}
        if regex:
            try:
                pats = [re.compile(q[:300], re.I)]
            except re.error as e:
                raise ValueError("정규식이 틀렸습니다: %s" % e)
        else:
            pats = [re.compile(re.escape(w), re.I) for w in q.split()[:8]]
        since = time.time() - int(days) * 86400 if days else 0
        fold = str(folder or "").lower()
        out = []
        with self.lock:
            items = list(self.files.items())
        for p, ent in items:
            info = ent["info"]
            if since and (info.get("last") or ent["mtime"]) < since:
                continue
            if fold and fold not in str(info.get("cwd") or "").lower():
                continue
            need, hits, snips = set(range(len(pats))), 0, []
            for i, (ts, r, text) in enumerate(ent["msgs"]):
                if role and r != role:
                    continue
                first = None
                for k, pt in enumerate(pats):
                    m = pt.search(text)
                    if m:
                        need.discard(k)
                        first = first if first and first.start() < m.start() else m
                if first:
                    hits += 1
                    if len(snips) < 3:
                        snips.append(_snip(i, ts, r, text, first, pats))
            if need or not hits:
                continue
            out.append({"id": ent["sid"], "cwd": info.get("cwd") or "", "folder": os.path.basename(str(info.get("cwd") or "").rstrip("\\/")),
                        "branch": info.get("branch") or "", "first": (info.get("first") or "")[:300], "mtime": info.get("last") or ent["mtime"],
                        "hits": hits, "msgs": len(ent["msgs"]), "snips": snips, "mine": info.get("entry") == "sdk-cli"})
        out.sort(key=lambda x: -x["mtime"])
        return {"list": out[:limit], "total": len(out), "sessions": len(items), "ready": bool(self.built_at), "busy": self.busy}

    def view(self, sid, at=0, around=8):
        """세션 하나의 말들 — at 번째 말 앞뒤로. at<0 이면 처음부터."""
        if not SID_RE.fullmatch(str(sid or "")):
            raise ValueError("세션 번호가 이상합니다")
        with self.lock:
            ent = next((e for e in self.files.values() if e["sid"] == sid), None)
        if not ent:
            raise ValueError("그 세션을 색인에서 찾지 못했습니다")
        n = len(ent["msgs"])
        at = max(0, min(int(at or 0), n - 1)) if n else 0
        a, b = max(0, at - around), min(n, at + around + 1)
        return {"id": sid, "cwd": ent["info"].get("cwd") or "", "branch": ent["info"].get("branch") or "", "total": n,
                "from": a, "at": at, "msgs": [{"i": a + j, "ts": m[0], "role": m[1], "text": m[2]} for j, m in enumerate(ent["msgs"][a:b])]}

    def info(self, sid):
        with self.lock:
            ent = next((e for e in self.files.values() if e["sid"] == sid), None)
        return dict(ent["info"]) if ent else None


def _snip(i, ts, role, text, m, pats, pad=80):
    a, b = max(0, m.start() - pad), min(len(text), m.end() + pad)
    a = text.rfind("\n", a, m.start()) + 1 or a                 # 줄 처음부터 보이게(너무 멀면 그대로)
    s = text[a:b].replace("\r", "")
    marks = []
    for pt in pats:
        for mm in pt.finditer(s):
            if mm.end() > mm.start():
                marks.append([mm.start(), mm.end()])
            if len(marks) > 20:
                break
    return {"i": i, "ts": ts, "role": role, "text": ("…" if a else "") + s + ("…" if b < len(text) else ""),
            "off": 1 if a else 0, "marks": sorted(marks)}
