"""작업대 Claude 사용량 미터 (12-15 4차 ⑪) — 구독 한도(5시간·한 주)를 Claude Code 가 알려 주는 값 그대로.

값이 오는 곳 둘: ① 작업대 터미널 claude 의 상태 줄(statusLine) 입력 rate_limits — term.py 가 감싸서 남기고, 사용자의 원래 상태 줄을 그대로 보여 준다
② claude -p 의 rate_limit_event. 따로 묻지 않는다(사용량을 더 쓰지 않음). LOCALDATA/claude-limits.json 하나에만.
"""
import json
import os
import shutil
import subprocess
import threading
import time

NOWIN = 0x08000000 if os.name == "nt" else 0
NAMES = {"five_hour": "5시간", "seven_day": "한 주"}
SPAN = {"five_hour": 5 * 3600, "seven_day": 7 * 86400}
KEEP = 8 * 86400
_LOCK = threading.Lock()
PATH = ""                                                        # chat.py 가 정한다


def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            v = json.load(f)
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def put(wins, path="", now=None):
    """{이름: (쓴 %, 풀리는 시각)} → 남기기. 같은 창에서 줄어든 옛 값(다른 세션이 늦게 낸 것)은 무시."""
    path, now = path or PATH, now or time.time()
    if not path:
        return False
    with _LOCK:
        d, ch = _load(path), False
        hist = d.get("hist") if isinstance(d.get("hist"), list) else []
        for k, (pct, reset) in wins.items():
            if k not in NAMES:
                continue
            o = d.get(k) or {}
            if o and (reset < o["reset"] - 120 or (abs(reset - o["reset"]) <= 120 and pct < o["pct"])):
                continue
            if not o or pct != o["pct"] or abs(reset - o["reset"]) > 120:
                hist.append([int(now), k, pct, int(reset)])
            elif now - o.get("at", 0) < 20:
                continue
            d[k], ch = {"pct": pct, "reset": int(reset), "at": int(now)}, True
        if not ch:
            return False
        d["hist"] = [h for h in hist if h[0] > now - KEEP][-4000:]
        tmp = "%s.%d.tmp" % (path, os.getpid())
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f)
            os.replace(tmp, path)
        except OSError:
            return False
        return True


def from_status(v):
    """상태 줄 입력 JSON → put 에 넣을 모양."""
    out = {}
    for k, w in ((v or {}).get("rate_limits") or {}).items():
        try:
            out[k] = (round(float(w["used_percentage"]), 1), float(w["resets_at"]))
        except (TypeError, KeyError, ValueError):
            pass
    return out


def from_event(info):
    """rate_limit_event 의 rate_limit_info → put 에 넣을 모양."""
    out = {}
    for k, w in ((info or {}).get("unifiedWindows") or {}).items():
        try:
            out[k] = (round(float(w["utilization"]) * 100, 1), float(w["resetsAt"]))
        except (TypeError, KeyError, ValueError):
            pass
    return out


def view(path="", now=None):
    """→ {wins:[{name, pct, reset, at, over, rate(시간당 %), full(풀리기 전에 다 차면 그 시각), time(지난 시간 %)}], hist}."""
    d, now, out = _load(path or PATH), now or time.time(), []
    for k in NAMES:
        o = d.get(k)
        if not o:
            continue
        over = o["reset"] <= now
        look = 3600 if k == "five_hour" else 86400
        pts = [h for h in d.get("hist") or [] if h[1] == k and abs(h[3] - o["reset"]) <= 120]
        rate = full = 0
        if not over and pts:
            old = [h for h in pts if h[0] <= now - look]
            a = old[-1] if old else pts[0]
            t0 = now - look if old else a[0]
            if now - t0 >= 600 and o["pct"] > a[2]:
                rate = (o["pct"] - a[2]) / ((now - t0) / 3600)
                full = now + (100 - o["pct"]) / rate * 3600
        gone = 1 - max(0, o["reset"] - now) / SPAN[k]
        out.append({"id": k, "name": NAMES[k], "pct": 0 if over else o["pct"], "reset": o["reset"], "at": o["at"], "over": over, "rate": round(rate, 1),
                    "full": int(full) if full and full < o["reset"] else 0, "time": round(min(1, max(0, gone)) * 100)})
    return {"wins": out, "hist": [h[:3] for h in d.get("hist") or [] if h[0] > now - 7 * 86400][-1500:]}


# ------------------------------------------------------------------ 상태 줄 감싸기
def user_statusline():
    """사용자의 원래 상태 줄 명령(없으면 '')."""
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    s = _load(os.path.join(base, "settings.json")).get("statusLine")
    return str(s.get("command") or "") if isinstance(s, dict) and s.get("type", "command") == "command" else ""


def status_main(path, raw):
    """상태 줄로 불렸을 때 — 한도를 남기고, 원래 상태 줄이 있으면 그 출력을, 없으면 간단한 한 줄을 낸다."""
    try:
        v = json.loads(raw.decode("utf-8", "replace"))
        v = v if isinstance(v, dict) else {}
    except ValueError:
        v = {}
    try:
        put(from_status(v), path)
    except Exception:  # noqa: BLE001 — 상태 줄이 깨지면 안 된다
        pass
    cmd = user_statusline()
    if cmd and "--term-hook" not in cmd:
        bash = shutil.which("bash")                              # Claude Code 가 Git Bash 로 부르므로 그 bash 가 먼저 잡힌다
        try:
            r = subprocess.run([bash, "-c", cmd] if bash else cmd, shell=not bash, input=raw, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               timeout=15, creationflags=NOWIN)
            return r.stdout
        except (OSError, subprocess.TimeoutExpired):
            return b""
    bits = [str((v.get("model") or {}).get("display_name") or "")]
    c = (v.get("context_window") or {}).get("used_percentage")
    if c is not None:
        bits.append("대화 %d%%" % c)
    bits += ["%s %d%%" % (NAMES[k], p) for k, (p, _) in from_status(v).items() if k in NAMES]
    return " · ".join(b for b in bits if b).encode("utf-8")
