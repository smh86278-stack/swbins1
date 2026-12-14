"""12-15 창·앱 사용 시간 — ActivityWatch 에서 기능만. 5초마다 앞에 있는 창(앱 이름·창 제목)을 보고 구간으로 모아 둔다.

· 3분 넘게 키보드·마우스를 안 건드렸거나 잠금 화면이면 「자리 비움」 — 기록하지 않는다(그 3분도 뺀다)
· 그때 칸반 「할 일」 에서 재고 있는 것이 있으면 구간에 그 할 일을 붙인다 → 할 일별로 어떤 앱에서 얼마나 했는지
· 파일: LOCALDATA/activity/YYYY-MM-DD.jsonl (구간 한 줄씩) · 지금 이어지는 구간은 cur.json · 설정 LOCALDATA/activity.json
· 기본은 꺼짐. 켜야 기록한다. 이 PC 에만 남고 메일·다른 PC 로 나가지 않는다. 30일 지난 날은 지운다
· 비밀번호 관리자 같은 앱은 제목을 남기지 않는다(hide), 아예 안 남길 앱은 skip
윈도에서만 창을 읽는다(다른 OS 는 supported False)."""
import json
import os
import threading
import time

INTERVAL = 5            # 초 — 이만큼마다 본다
IDLE = 180              # 초 — 이보다 오래 손을 안 대면 자리 비움
GAP = INTERVAL * 3      # 표본 사이가 이보다 벌어지면(절전·멈춤) 구간을 잇지 않는다
KEEP_DAYS = 30
DEFAULT_HIDE = ["keepass", "keepassxc", "1password", "bitwarden", "lastpass", "credentialuibroker"]
LOCKED_APPS = {"lockapp", "logonui"}
TITLE_MAX = 200


def _day(ts):
    return time.strftime("%Y-%m-%d", time.localtime(ts))


def _midnight_after(ts):
    lt = time.localtime(ts)
    return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + 1, 0, 0, 0, 0, 0, -1))


def _day_bounds(day):
    t = time.mktime(time.strptime(day, "%Y-%m-%d"))
    return t, _midnight_after(t)


# ---------- 윈도 창 읽기 ----------
def foreground():
    """(앱 이름, 창 제목, 손 안 댄 초) — 못 읽으면 (None, '', idle)."""
    import ctypes
    from ctypes import wintypes
    u32, k32 = ctypes.windll.user32, ctypes.windll.kernel32

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]
    lii = LASTINPUTINFO(); lii.cbSize = ctypes.sizeof(lii)
    idle = 0.0
    if u32.GetLastInputInfo(ctypes.byref(lii)):
        idle = ((k32.GetTickCount() - lii.dwTime) & 0xFFFFFFFF) / 1000.0
    hwnd = u32.GetForegroundWindow()
    if not hwnd:
        return None, "", idle
    n = u32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(min(n, 1000) + 1)
    u32.GetWindowTextW(hwnd, buf, len(buf))
    pid = wintypes.DWORD()
    u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    app = None
    h = k32.OpenProcess(0x1000, False, pid.value)          # PROCESS_QUERY_LIMITED_INFORMATION
    if h:
        try:
            size = wintypes.DWORD(1024)
            pbuf = ctypes.create_unicode_buffer(1024)
            if k32.QueryFullProcessImageNameW(h, 0, pbuf, ctypes.byref(size)):
                app = os.path.splitext(os.path.basename(pbuf.value))[0]
        finally:
            k32.CloseHandle(h)
    return app, buf.value, idle


class Activity:
    def __init__(self, folder, settings_path, todo_fn=None, reader=None):
        self.dir = folder
        self.settings_path = settings_path
        self.todo_fn = todo_fn or (lambda: None)
        self.reader = reader if reader is not None else (foreground if os.name == "nt" else None)
        self.lock = threading.Lock()
        self.cur = None             # {s, e, app, title, todo, tt}
        self.last_flush_cur = 0
        self.last_prune = 0
        self.stop = threading.Event()
        self._recover()

    # ---------- 설정
    def settings(self):
        try:
            with open(self.settings_path, encoding="utf-8") as f:
                d = json.load(f)
        except Exception:
            d = {}
        hide = d.get("hide") if isinstance(d.get("hide"), list) else DEFAULT_HIDE
        skip = d.get("skip") if isinstance(d.get("skip"), list) else []
        keep = d.get("keep_days") if isinstance(d.get("keep_days"), int) and d.get("keep_days") > 0 else KEEP_DAYS
        return {"on": bool(d.get("on")), "hide": [str(x).lower() for x in hide], "skip": [str(x).lower() for x in skip], "keep_days": keep}

    def _save_settings(self, s):
        os.makedirs(os.path.dirname(self.settings_path) or ".", exist_ok=True)
        tmp = self.settings_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(s, f, ensure_ascii=False)
        os.replace(tmp, self.settings_path)

    # ---------- 구간 쌓기
    def _file(self, day):
        return os.path.join(self.dir, day + ".jsonl")

    def _write_seg(self, seg):
        """자정을 넘는 구간은 날마다 나눠 쓴다."""
        s, e = float(seg["s"]), float(seg["e"])
        if e - s < 1:
            return
        os.makedirs(self.dir, exist_ok=True)
        while s < e:
            cut = min(e, _midnight_after(s))
            row = {"s": round(s, 1), "e": round(cut, 1), "app": seg["app"], "title": seg.get("title", "")}
            if seg.get("todo"):
                row["todo"] = seg["todo"]; row["tt"] = seg.get("tt", "")
            with open(self._file(_day(s)), "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            s = cut

    def _flush(self):
        if self.cur:
            self._write_seg(self.cur)
            self.cur = None
        self._save_cur()

    def _save_cur(self):
        p = os.path.join(self.dir, "cur.json")
        try:
            os.makedirs(self.dir, exist_ok=True)
            if self.cur:
                with open(p + ".tmp", "w", encoding="utf-8") as f:
                    json.dump(self.cur, f, ensure_ascii=False)
                os.replace(p + ".tmp", p)
            elif os.path.exists(p):
                os.remove(p)
        except OSError:
            pass

    def _recover(self):
        """지난번 꺼질 때 이어지던 구간 — 마지막으로 남긴 데까지만 기록으로 넘긴다."""
        p = os.path.join(self.dir, "cur.json")
        try:
            with open(p, encoding="utf-8") as f:
                c = json.load(f)
            if isinstance(c, dict) and c.get("app") and c.get("s") and c.get("e"):
                self._write_seg(c)
            os.remove(p)
        except Exception:
            pass

    def tick(self, now, app, title, idle, todo=None):
        """표본 하나. app None·잠금·자리 비움이면 구간을 닫는다."""
        st = self.settings()
        with self.lock:
            if not st["on"]:
                self._flush()
                return
            low = (app or "").lower()
            away = app is None or low in LOCKED_APPS or idle >= IDLE
            if away or low in st["skip"]:
                if self.cur and away:
                    self.cur["e"] = max(self.cur["s"], min(self.cur["e"], now - idle))   # 손 뗀 뒤 시간은 뺀다
                self._flush()
                return
            title = "" if low in st["hide"] else (title or "")[:TITLE_MAX]
            tid, tt = (todo or (None, ""))
            c = self.cur
            if c and c["app"] == app and c.get("title") == title and c.get("todo") == tid and now - c["e"] <= GAP:
                c["e"] = now
            else:
                if c:
                    if now - c["e"] <= GAP:
                        c["e"] = now                                    # 바뀐 건 지난 표본과 지금 사이 — 지금까지 앞 구간으로
                    self._write_seg(c)
                self.cur = {"s": now, "e": now, "app": app, "title": title, "todo": tid, "tt": tt or ""}
            if now - self.last_flush_cur > 60:
                self.last_flush_cur = now
                self._save_cur()
        if now - self.last_prune > 6 * 3600:
            self.last_prune = now
            self.prune(now, st["keep_days"])

    def prune(self, now, keep):
        cutoff = _day(now - keep * 86400)
        try:
            for f in os.listdir(self.dir):
                if f.endswith(".jsonl") and f[:-6] < cutoff:
                    os.remove(os.path.join(self.dir, f))
        except OSError:
            pass

    def loop(self):
        if not self.reader:
            return
        while not self.stop.wait(INTERVAL):
            try:
                if not self.settings()["on"]:
                    with self.lock:
                        if self.cur:
                            self._flush()
                    continue
                app, title, idle = self.reader()
                todo = None
                try:
                    todo = self.todo_fn()
                except Exception:
                    pass
                self.tick(time.time(), app, title, idle, todo)
            except Exception:
                pass

    # ---------- 읽기
    def segments(self, day, now=None):
        lo, hi = _day_bounds(day)
        out = []
        try:
            with open(self._file(day), encoding="utf-8") as f:
                for line in f:
                    try:
                        r = json.loads(line)
                        out.append(r)
                    except ValueError:
                        continue
        except OSError:
            pass
        with self.lock:
            c = dict(self.cur) if self.cur else None
        if c and c["e"] > lo and c["s"] < hi:
            out.append({k: v for k, v in c.items() if v not in (None, "") or k in ("title",)})
        res = []
        for r in out:
            s, e = max(lo, float(r.get("s", 0))), min(hi, float(r.get("e", 0)))
            if e > s:
                res.append(dict(r, s=s, e=e))
        res.sort(key=lambda r: r["s"])
        return res

    def summary(self, day=None, now=None):
        now = now or time.time()
        day = day or _day(now)
        segs = self.segments(day, now)
        lo, _ = _day_bounds(day)
        apps, todos, hours = {}, {}, [dict() for _ in range(24)]
        total = 0.0
        for r in segs:
            d = r["e"] - r["s"]
            total += d
            a = apps.setdefault(r["app"], {"app": r["app"], "sec": 0.0, "titles": {}})
            a["sec"] += d
            t = r.get("title") or ""
            a["titles"][t] = a["titles"].get(t, 0.0) + d
            if r.get("todo"):
                td = todos.setdefault(r["todo"], {"id": r["todo"], "title": r.get("tt") or "", "sec": 0.0, "apps": {}})
                td["sec"] += d
                td["apps"][r["app"]] = td["apps"].get(r["app"], 0.0) + d
            s = r["s"]
            while s < r["e"]:                                           # 시간대별로 나눔
                h = int((s - lo) // 3600)
                cut = min(r["e"], lo + (h + 1) * 3600)
                if 0 <= h < 24:
                    hours[h][r["app"]] = hours[h].get(r["app"], 0.0) + (cut - s)
                s = cut
        app_list = sorted(apps.values(), key=lambda a: -a["sec"])
        for a in app_list:
            a["sec"] = int(a["sec"])
            a["titles"] = [{"title": k, "sec": int(v)} for k, v in sorted(a["titles"].items(), key=lambda kv: -kv[1])[:8]]
        todo_list = sorted(todos.values(), key=lambda t: -t["sec"])
        for t in todo_list:
            t["sec"] = int(t["sec"])
            t["apps"] = [{"app": k, "sec": int(v)} for k, v in sorted(t["apps"].items(), key=lambda kv: -kv[1])[:6]]
        # 그리기용 시간줄 — 같은 앱이 1분 안에 이어지면 한 덩어리
        line = []
        for r in segs:
            if line and line[-1][2] == r["app"] and r["s"] - line[-1][1] < 60:
                line[-1][1] = r["e"]
            else:
                line.append([r["s"], r["e"], r["app"]])
        st = self.settings()
        days = []
        try:
            days = sorted((f[:-6] for f in os.listdir(self.dir) if f.endswith(".jsonl")), reverse=True)[:60]
        except OSError:
            pass
        return {"supported": self.reader is not None, "on": st["on"], "hide": st["hide"], "skip": st["skip"], "keep_days": st["keep_days"],
                "day": day, "start": lo, "now": now, "total": int(total), "apps": app_list, "todos": todo_list,
                "hours": [{k: int(v) for k, v in h.items()} for h in hours],
                "line": [[round(s - lo), round(e - lo), a] for s, e, a in line], "days": days}

    # ---------- 바꾸기
    def edit(self, data):
        op = data.get("op")
        with self.lock:
            st = self.settings()
            if op in ("on", "off"):
                st["on"] = op == "on"
                if not st["on"]:
                    self._flush()
            elif op in ("hide", "unhide", "skip", "unskip") and isinstance(data.get("app"), str) and data["app"].strip():
                key = "hide" if "hide" in op else "skip"
                a = data["app"].strip().lower()[:80]
                st[key] = [x for x in st[key] if x != a] + ([a] if not op.startswith("un") else [])
                if op == "skip" and self.cur and self.cur["app"].lower() == a:
                    self.cur = None
            elif op == "forget" and isinstance(data.get("day"), str) and len(data["day"]) == 10:
                try:
                    _day_bounds(data["day"])
                    os.remove(self._file(data["day"]))
                except (OSError, ValueError):
                    pass
                if self.cur and _day(self.cur["s"]) == data["day"]:
                    self.cur = None
                    self._save_cur()
            else:
                return
            self._save_settings(st)
