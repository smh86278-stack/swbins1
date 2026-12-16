"""D&C 메신저 넷째 묶음(2026-11-30) — 서버 쪽 도우미.

  A1 계획 리뷰      화면(「계획 먼저」 칩·계획 카드)과 chat-protocol 「계획 먼저」 절이 맡는다 — 여기 몫 없음
  A2 rule_*        이어 말하기에서 되풀이한 지적을 모아 「규칙 제안」, 수락하면 작업 폴더 CLAUDE.md 에 한 줄 더함
  A3 Awake         일이 도는 동안(또는 「n시간 깨어 있기」) 이 PC 절전 막기 — 윈도우 SetThreadExecutionState, 맥 caffeinate
CLAUDE.md 쓰기는 화면의 확인 창을 거친 요청에서만 부른다. 돈 드는 호출(Claude)은 없다 — 모으기는 글자 비교만.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime

import gitlab

IS_WIN = os.name == "nt"
IS_MAC = sys.platform == "darwin"

# ----------------------------------------------------------------- A3 절전 막기

ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001


class Awake:
    """busy() 가 참인 동안 · 손으로 켠 시각(until)까지 이 PC 가 잠들지 않게 한다(화면은 꺼져도 됨).
    윈도우 SetThreadExecutionState 는 부른 스레드에 붙으니 같은 스레드(loop)에서만 부른다. 설정 auto 는 local 파일에 기억."""

    def __init__(self, busy, store):
        self.busy, self.store = busy, store
        self.until = 0.0
        self.on, self.reason, self.err = False, "", ""
        self.auto = True
        self._cafe = None
        self.wake = threading.Event()
        try:
            with open(store, encoding="utf-8") as f:
                d = json.load(f)
            self.auto = d.get("auto", True) is not False
            self.until = float(d.get("until") or 0)
        except (OSError, ValueError, TypeError):
            pass

    @property
    def supported(self):
        return IS_WIN or IS_MAC

    def _save(self):
        try:
            os.makedirs(os.path.dirname(self.store), exist_ok=True)
            with open(self.store, "w", encoding="utf-8") as f:
                json.dump({"auto": self.auto, "until": self.until}, f)
        except OSError:
            pass

    def want(self):
        if self.until > time.time():
            return "manual"
        if self.auto:
            try:
                if self.busy():
                    return "work"
            except Exception:
                return ""
        return ""

    def _apply(self, on):
        if IS_WIN:
            import ctypes
            flags = ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0)
            if not ctypes.windll.kernel32.SetThreadExecutionState(flags):
                raise OSError("SetThreadExecutionState 실패")
        elif IS_MAC:
            if on and (self._cafe is None or self._cafe.poll() is not None):
                self._cafe = subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
            elif not on and self._cafe is not None:
                self._cafe.terminate()
                self._cafe = None

    def loop(self):
        while True:
            why = self.want()
            try:
                if bool(why) != self.on or why:            # 켜 둔 동안엔 매번 다시 불러도 괜찮다(같은 스레드)
                    self._apply(bool(why))
                self.on, self.reason, self.err = bool(why), why, ""
            except Exception as e:
                self.err = str(e)
            self.wake.wait(20)
            self.wake.clear()

    def info(self):
        left = max(0, int(self.until - time.time()))
        return {"supported": self.supported, "on": self.on, "reason": self.reason, "auto": self.auto,
                "left": left, "err": self.err}

    def configure(self, data):
        if "auto" in data:
            self.auto = bool(data.get("auto"))
        if "hours" in data:
            h = float(data.get("hours") or 0)
            if not 0 <= h <= 24:
                raise ValueError("깨어 있기는 24시간까지입니다")
            self.until = time.time() + h * 3600 if h else 0.0
        self._save()
        self.wake.set()
        time.sleep(0.3)
        return self.info()


# ----------------------------------------------------------------- A2 교정 → 규칙 제안

CUE_RE = re.compile(r"(하지\s*마|하지\s*말|말고|말아|금지|건드리지|쓰지\s*마|빼고|항상|반드시|무조건|꼭\s|먼저|대신|아니라|"
                    r"안\s*돼|안\s*된다|되지\s*않|틀렸|잘못|다시는|앞으로|아닌데|아니잖|아니라고|라니까|했잖|말했|하라고|요청한\s*게\s*아)")
SKIP_RE = re.compile(r"^(멈춤|다시 실행|진행\??|사용자가 메신저에서|끊긴 것 같아|계획 승인|이대로 진행|T\d+ 검토|여기서 멈춤)")
PICK_RE = re.compile(r"^\s*\d+(\s*,\s*\d+)*(\s+|$)")
RULE_HEAD = "## D&C 에서 모은 규칙"


def _norm(s):
    return re.sub(r"[\s\W_]+", "", s.lower())


def _grams(s):
    n = _norm(s)
    return {n[i:i + 2] for i in range(len(n) - 1)} or {n}


def _sim(a, b):
    return len(a & b) / max(1, len(a | b))


def rule_id(text):
    return hashlib.sha1(_norm(text).encode("utf-8")).hexdigest()[:12]


def corrections(threads):
    """대화들 → [{folder, text, no, key, ts}] — 첫 지시는 빼고, 이어 말하기 중 지적 말투인 문장만."""
    out = []
    for t in threads:
        mine = [m for m in t.get("msgs") or [] if not m.get("bot")]
        for m in mine[1:]:
            text = PICK_RE.sub("", str(m.get("text") or "")).strip()
            if not text or SKIP_RE.match(text) or text.startswith("☑"):
                continue
            for s in re.split(r"(?<=[.!?。])\s+|\n+", text):
                s = s.strip(" -·*>\t")
                if 6 <= len(s) <= 160 and CUE_RE.search(s):
                    out.append({"folder": t.get("folder") or "", "text": s, "no": t.get("no"), "key": t.get("key"), "ts": m.get("ts") or 0})
    return out


def suggest(threads, dismissed=(), existing=None, min_count=2, limit=8):
    """되풀이한 지적 묶음 → 제안 목록. existing(folder → CLAUDE.md 글)에 이미 비슷한 줄이 있으면 뺀다."""
    groups = []                                     # [{folder, items, grams}]
    for c in sorted(corrections(threads), key=lambda x: x["ts"]):
        g = _grams(c["text"])
        hit = next((x for x in groups if x["folder"] == c["folder"] and max(_sim(g, y) for y in x["grams"]) >= 0.4), None)
        if hit:
            hit["items"].append(c)
            hit["grams"].append(g)
        else:
            groups.append({"folder": c["folder"], "items": [c], "grams": [g]})
    out = []
    for x in groups:
        nos = {i["no"] for i in x["items"]}
        if len(x["items"]) < min_count:
            continue
        text = min((i["text"] for i in x["items"]), key=len)
        rid = rule_id(x["folder"] + "|" + text)
        if rid in dismissed:
            continue
        have = (existing or {}).get(x["folder"]) or ""
        if have and any(_sim(_grams(text), _grams(line)) >= 0.5 for line in have.splitlines() if len(line.strip()) > 4):
            continue
        out.append({"id": rid, "folder": x["folder"], "text": text, "count": len(x["items"]),
                    "threads": sorted(n for n in nos if n), "last": max(i["ts"] for i in x["items"]),
                    "keys": [i["key"] for i in x["items"]][-3:],
                    "samples": [i["text"] for i in x["items"]][-4:]})
    out.sort(key=lambda r: (-r["count"], -r["last"]))
    return out[:limit]


def read_claude_md(workdir):
    p = os.path.join(workdir, "CLAUDE.md") if workdir else ""
    try:
        with open(p, encoding="utf-8-sig") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return ""


def append_rule(workdir, text):
    """작업 폴더 CLAUDE.md 끝의 「D&C 에서 모은 규칙」 절에 한 줄 — 없으면 절을 만든다(파일이 없으면 새로).
    원래 BOM·줄바꿈(CRLF/LF)을 그대로 지킨다."""
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    if not 2 <= len(text) <= 300:
        raise ValueError("규칙 글이 비었거나 너무 깁니다")
    if not workdir or not os.path.isdir(workdir):
        raise ValueError("작업 폴더를 찾지 못했습니다 — 이 PC 에서 돈 일만 규칙을 더할 수 있어요")
    p = os.path.join(workdir, "CLAUDE.md")
    raw = b""
    if os.path.isfile(p):
        with open(p, "rb") as f:
            raw = f.read()
    bom = raw.startswith(b"\xef\xbb\xbf")
    body = raw[3:].decode("utf-8") if bom else raw.decode("utf-8")
    nl = "\r\n" if "\r\n" in body else "\n"
    line = "- %s (%s)" % (text, datetime.now().strftime("%Y-%m-%d"))
    if RULE_HEAD in body:
        body = body.rstrip("\r\n") + nl + line + nl
    else:
        body = (body.rstrip("\r\n") + nl + nl if body.strip() else "") + RULE_HEAD + nl + nl + \
            "메신저(D&C)에서 여러 번 되풀이한 지적을 사용자가 골라 넣은 줄입니다." + nl + nl + line + nl
    tmp = p + ".dnc.tmp"
    with open(tmp, "wb") as f:
        f.write((b"\xef\xbb\xbf" if bom else b"") + body.encode("utf-8"))
    os.replace(tmp, p)
    return {"ok": True, "path": p, "line": line}


# ----------------------------------------------------------------- B4 서브에이전트·백그라운드 · B17 진행 체크리스트 · B18 지금 상태 한 줄

def _ts(iso):
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def progress_extras(lines, since=0.0):
    """세션 기록 → {todos: 마지막 TodoWrite 목록, bg: 하위 에이전트(Task/Agent)·백그라운드 셸}. 본 흐름만(하위 에이전트 안쪽 말은 뺀다)."""
    todos, bg, by = None, [], {}
    for ln in lines:
        if '"tool_use"' not in ln and '"tool_result"' not in ln:
            continue
        try:
            ev = json.loads(ln)
        except ValueError:
            continue
        if not isinstance(ev, dict) or ev.get("isSidechain") or ev.get("parent_tool_use_id"):
            continue
        ts = _ts(ev.get("timestamp"))
        if since and ts < since:
            continue
        content = (ev.get("message") or {}).get("content")
        for c in content if isinstance(content, list) else []:
            if not isinstance(c, dict):
                continue
            if c.get("type") == "tool_use":
                name, inp = c.get("name"), c.get("input") if isinstance(c.get("input"), dict) else {}
                if name == "TodoWrite":
                    todos = [{"content": str(t.get("content") or "")[:200], "status": t.get("status") or "pending",
                              "active": str(t.get("activeForm") or "")[:200]} for t in inp.get("todos") or [] if isinstance(t, dict)]
                elif name in ("Task", "Agent"):
                    by[c.get("id")] = len(bg)
                    bg.append({"kind": "agent", "name": str(inp.get("subagent_type") or "에이전트")[:40],
                               "text": re.sub(r"\s+", " ", str(inp.get("description") or inp.get("prompt") or ""))[:120],
                               "start": ts, "end": 0, "err": False})
                elif name == "Bash" and inp.get("run_in_background"):
                    bg.append({"kind": "shell", "name": "셸", "text": re.sub(r"\s+", " ", str(inp.get("description") or inp.get("command") or ""))[:120],
                               "start": ts, "end": 0, "err": False})
            elif c.get("type") == "tool_result" and c.get("tool_use_id") in by:
                b = bg[by[c["tool_use_id"]]]
                b["end"], b["err"] = ts or time.time(), bool(c.get("is_error"))
    return {"todos": todos or [], "bg": bg[-12:]}


def now_line(todos):
    """지금 하는 일 한 줄 — 할 일 목록의 진행 중 항목(n/m 붙여)."""
    cur = next((t for t in todos if t.get("status") == "in_progress"), None)
    if not cur:
        return ""
    done = sum(1 for t in todos if t.get("status") == "completed")
    return "%s (%d/%d)" % (cur.get("active") or cur.get("content"), done + 1, len(todos))


# ----------------------------------------------------------------- C7 결과물 미리 보기 · C19 바깥 Claude 세션 찾기

ART_TYPES = {"html": "text/html; charset=utf-8", "htm": "text/html; charset=utf-8", "png": "image/png", "jpg": "image/jpeg",
             "jpeg": "image/jpeg", "gif": "image/gif", "webp": "image/webp", "svg": "image/svg+xml", "pdf": "application/pdf"}
ART_MAX = 20 * 1048576


def safe_file(workdir, path):
    """작업 폴더 안의 결과물 파일만 → (전체 경로, 형식) 또는 None. 폴더 밖(..·다른 드라이브·링크로 빠져나감)은 막는다."""
    if not workdir or not path or not os.path.isdir(workdir):
        return None
    p = str(path).strip().strip("`'\"")
    full = os.path.realpath(p if os.path.isabs(p) else os.path.join(workdir, p))
    root = os.path.realpath(workdir)
    if os.path.normcase(full) != os.path.normcase(root) and not os.path.normcase(full).startswith(os.path.normcase(root) + os.sep):
        return None
    ext = full.rsplit(".", 1)[-1].lower() if "." in os.path.basename(full) else ""
    if ext not in ART_TYPES or not os.path.isfile(full):
        return None
    try:
        if os.path.getsize(full) > ART_MAX:
            return None
    except OSError:
        return None
    return full, ART_TYPES[ext]


SID_RE = re.compile(r"[0-9A-Za-z\-]{8,80}")
_SESS = {}                                             # 경로 → (mtime, 정보)


def _head_info(path):
    """세션 기록 앞부분 → 첫 사람 말·폴더·브랜치·실행 방식."""
    info = {"first": "", "cwd": "", "branch": "", "entry": ""}
    try:
        with open(path, "rb") as f:
            head = f.read(262144).decode("utf-8", "replace").splitlines()
    except OSError:
        return info
    for ln in head[:400]:
        try:
            ev = json.loads(ln)
        except ValueError:
            continue
        if not isinstance(ev, dict):
            continue
        info["cwd"] = info["cwd"] or str(ev.get("cwd") or "")
        info["branch"] = info["branch"] or str(ev.get("gitBranch") or "")
        info["entry"] = info["entry"] or str(ev.get("entrypoint") or "")
        if not info["first"] and ev.get("type") == "user" and not ev.get("isMeta") and not ev.get("isSidechain"):
            c = (ev.get("message") or {}).get("content")
            if isinstance(c, list):
                c = "".join(x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text")
            c = str(c or "").strip()
            if c and not c.startswith("<") and not c.startswith("Caveat:"):
                info["first"] = c[:600]
        if info["first"] and info["cwd"]:
            break
    return info


def sessions_list(root, q="", limit=40, scan=400):
    """~/.claude/projects 의 세션 기록(최근 scan 개) — 찾는 말(빈칸으로 나눠 모두 들어 있어야)로 거른다. 하위 에이전트 기록은 뺀다."""
    files = []
    try:
        for d in os.listdir(root):
            dp = os.path.join(root, d)
            if not os.path.isdir(dp):
                continue
            for fn in os.listdir(dp):
                if fn.endswith(".jsonl") and not fn.startswith("agent-"):
                    p = os.path.join(dp, fn)
                    try:
                        files.append((os.path.getmtime(p), p))
                    except OSError:
                        pass
    except OSError:
        return []
    files.sort(reverse=True)
    words = [w for w in str(q or "").lower().split() if w]
    out = []
    for mt, p in files[:scan]:
        hit = _SESS.get(p)
        if not hit or hit[0] != mt:
            hit = _SESS[p] = (mt, _head_info(p))
        info = hit[1]
        if not info["first"]:
            continue
        hay = ("%s %s %s" % (info["first"], info["cwd"], info["branch"])).lower()
        if words and not all(w in hay for w in words):
            continue
        out.append({"id": os.path.basename(p)[:-6], "mtime": mt, "first": info["first"][:300],
                    "folder": os.path.basename(info["cwd"].rstrip("\/")) or "", "cwd": info["cwd"], "branch": info["branch"],
                    "mine": info["entry"] == "sdk-cli"})
        if len(out) >= limit:
            break
    return out


def session_tail(root, sid, n=3000):
    """세션 하나의 마지막 Claude 말(끝 n 자)과 첫 사람 말 — 「여기서 이어 하기」 머리말용."""
    if not SID_RE.fullmatch(str(sid or "")):
        raise ValueError("세션 번호가 이상합니다")
    path = next((os.path.join(root, d, sid + ".jsonl") for d in os.listdir(root)
                 if os.path.isfile(os.path.join(root, d, sid + ".jsonl"))), "")
    if not path:
        raise ValueError("그 세션 기록을 찾지 못했습니다")
    with open(path, "rb") as f:
        f.seek(max(0, os.path.getsize(path) - 1048576))
        tail = f.read().decode("utf-8", "replace").splitlines()
    last = ""
    for ln in reversed(tail):
        if '"assistant"' not in ln:
            continue
        try:
            ev = json.loads(ln)
        except ValueError:
            continue
        c = (ev.get("message") or {}).get("content") if isinstance(ev, dict) and not ev.get("isSidechain") else None
        txt = "".join(x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text") if isinstance(c, list) else ""
        if txt.strip():
            last = txt.strip()
            break
    info = _head_info(path)
    return {"id": sid, "first": info["first"], "cwd": info["cwd"], "branch": info["branch"], "last": last[-n:]}


# ----------------------------------------------------------------- D13 폴더 더하기 · D8 모델 고르기 (지시 글의 표식 줄)

OPT_RE = re.compile(r"^[ \t]*\[dnc:(dir|model)[ \t]+([^\]\r\n]{1,200})\][ \t]*(?:\r?\n|$)", re.M)
MODELS = ("sonnet", "opus", "haiku", "fable")


def opts_strip(text, keys=None, carry=None):
    """지시 글의 [dnc:dir a,b] · [dnc:model sonnet] 줄 → (뗀 글, {add_dirs: [경로], model}).
    폴더는 설정에 등록된 키만(keys: 키 → 경로, 있는 폴더만, 4개까지). 이어 말하기는 carry(앞 작업)의 값을 잇는다."""
    out = {}
    if isinstance(carry, dict):
        dirs = [d for d in carry.get("add_dirs") or [] if isinstance(d, str) and os.path.isdir(d)]
        if dirs:
            out["add_dirs"] = dirs
        if carry.get("model") in MODELS:
            out["model"] = carry["model"]
    s = str(text or "")
    for kind, val in OPT_RE.findall(s):
        if kind == "model":
            v = val.strip().lower()
            if v in MODELS:
                out["model"] = v
            continue
        dirs = list(out.get("add_dirs") or [])
        for k in re.split(r"[,\s]+", val):
            p = (keys or {}).get(k.strip().lstrip("@")) if isinstance(keys, dict) else None
            p = os.path.normpath(str(p)) if p else ""
            if p and os.path.isdir(p) and '"' not in p and p not in dirs:
                dirs.append(p)
        if dirs:
            out["add_dirs"] = dirs[:4]
    return OPT_RE.sub("", s).strip(), out


# ----------------------------------------------------------------- D14 PR 지켜보기 (GitHub — gh 명령)

PR_RE = re.compile(r"^(?:https://github\.com/)?([\w.\-]+)/([\w.\-]+)(?:/pull/|#)(\d{1,7})/?$")
PR_HOW = "owner/repo#12 · https://github.com/owner/repo/pull/12 · GitLab MR 주소(…/-/merge_requests/12) 로 적어 주세요"
CI_BAD = {"FAILURE", "ERROR", "TIMED_OUT", "CANCELLED", "ACTION_REQUIRED", "STARTUP_FAILURE"}


def pr_parse(ref):
    """「owner/repo#12」·PR 주소 → (owner/repo, 번호) 또는 None."""
    m = PR_RE.match(str(ref or "").strip())
    return ("%s/%s" % (m.group(1), m.group(2)), int(m.group(3))) if m else None


def gh_path():
    """gh 위치 — PATH 에 없으면(메신저가 gh 설치 전에 켜진 허브 환경을 물려받은 경우) 기본 설치 폴더에서 찾는다."""
    import shutil
    found = shutil.which("gh")
    if found:
        return found
    if IS_WIN:
        for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")):
            p = os.path.join(base or "", "GitHub CLI", "gh.exe")
            if base and os.path.isfile(p):
                return p
    else:
        for p in ("/opt/homebrew/bin/gh", "/usr/local/bin/gh"):
            if os.path.isfile(p):
                return p
    return "gh"


def pr_fetch(ref, run=None):
    """gh pr view → {state, url, comments:[{who,text,at}], reviews:[...], ci}. gh 가 없거나 로그인 전이면 RuntimeError."""
    if run is None and gitlab.parse(ref):                       # 12-16 GitLab MR — 같은 모양으로 바꿔 받는다
        run = lambda _a: gitlab.raw(ref)                        # noqa: E731
    p = pr_parse(ref) or (gitlab.parse(ref) or ())[1:]
    if not p:
        raise ValueError(PR_HOW)
    args = ["gh", "pr", "view", str(p[1]), "--repo", p[0], "--json", "state,url,title,comments,reviews,statusCheckRollup"]
    if run is None:
        args[0] = gh_path()
        try:
            r = subprocess.run(args, capture_output=True, timeout=40, creationflags=0x08000000 if IS_WIN else 0)
        except (OSError, subprocess.SubprocessError) as e:
            raise RuntimeError("gh 명령을 실행하지 못했습니다(GitHub CLI 설치·gh auth login 필요): %s" % e)
        if r.returncode != 0:
            raise RuntimeError((r.stderr or r.stdout).decode("utf-8", "replace").strip()[:300] or "gh 실패")
        raw = json.loads(r.stdout.decode("utf-8", "replace"))
    else:
        raw = run(args)
    who = lambda x: str(((x or {}).get("author") or {}).get("login") or "?")        # noqa: E731
    items = lambda k: [{"who": who(c), "text": re.sub(r"\s+", " ", str(c.get("body") or ""))[:300],
                        "at": str(c.get("createdAt") or c.get("submittedAt") or ""), "state": str(c.get("state") or "")}
                       for c in raw.get(k) or [] if isinstance(c, dict)]
    checks = [c for c in raw.get("statusCheckRollup") or [] if isinstance(c, dict)]
    concl = [str(c.get("conclusion") or c.get("state") or "").upper() for c in checks]
    bad = [str(c.get("name") or c.get("context") or "?") for c, x in zip(checks, concl) if x in CI_BAD]
    pend = any(x in ("", "PENDING", "QUEUED", "IN_PROGRESS", "EXPECTED") for x in concl)
    return {"state": raw.get("state"), "url": raw.get("url"), "title": raw.get("title"), "comments": items("comments"),
            "reviews": [r for r in items("reviews") if r["text"] or r["state"] in ("CHANGES_REQUESTED", "APPROVED")],
            "ci": "FAILURE" if bad else "PENDING" if pend else ("SUCCESS" if checks else ""), "ci_bad": bad[:8]}


def pr_events(old, new):
    """지난번 본 것(old: {comments, reviews, ci}) 과 비교한 새 일 — 새 코멘트·리뷰, CI 가 실패로 바뀜, 닫힘/합쳐짐."""
    ev, old = [], old or {}
    for k, name in (("comments", "코멘트"), ("reviews", "리뷰")):
        for c in new[k][int(old.get(k) or 0):]:
            ev.append({"kind": name, "text": "%s%s: %s" % (c["who"], " (%s)" % c["state"] if c.get("state") and k == "reviews" else "", c["text"])})
    if new["ci"] == "FAILURE" and old.get("ci") != "FAILURE":
        ev.append({"kind": "CI", "text": "실패: " + ", ".join(new["ci_bad"])})
    if new["state"] in ("MERGED", "CLOSED") and old.get("state") not in ("MERGED", "CLOSED", None):
        ev.append({"kind": "상태", "text": "PR 이 %s" % ("합쳐졌습니다" if new["state"] == "MERGED" else "닫혔습니다")})
    return ev
