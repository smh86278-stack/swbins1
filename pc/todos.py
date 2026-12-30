# -*- coding: utf-8 -*-
"""12-11 칸반 「할 일」 열 — 내 할 일 · Jira 티켓 가져오기 · 시간 기록 · 타임박스(사용자 ③: Super Productivity 에서 기능만).

할 일 하나 = {id, title, note, url, jira, est(분, 0=없음), spent(초), since(재는 중이면 시작 시각), done(끝낸 시각), created,
             due(마감 ts 또는 None), allday(날만 정한 마감), pomos(채운 뽀모도로 수),   — due·pomos 는 12-14
             repeat(되풀이 {kind: weekday|week|month, wd|day}), next(끝내서 새로 생긴 다음 것 id)}   — 12-30
시간은 한 번에 하나만 잰다(다른 것을 켜면 앞의 것은 멈춘다). 날짜별 합계는 log {YYYY-MM-DD: 초}.
파일: LOCALDATA/todos.json — 이 PC 에만. 메일·다른 PC 와 나누지 않는다."""
import datetime as _dt
import json
import os
import re
import threading
import time
import uuid
import safeio

MAX_TODOS = 500
SUB = re.compile(r"^(\s*(?:[-*+]|\d+[.)])\s+)\[([^\[\]])\]\s(.*)$")            # 메모 속 - [ ] 할 일
TRASH_DAYS, MAX_TRASH = 30, 1000                              # 12-23 지운 할 일·습관은 30일 두었다 버린다(되돌리기)

# ---------- 12-14 자연어 마감(TickTick 에서 기능만) — 「보고서 내일 3시」 → 제목 「보고서」, 마감 내일 15:00
_WD = "월화수목금토일"
_DAYWORD = {"오늘": 0, "내일": 1, "모레": 2, "글피": 3}
_RX_REL = re.compile(r"(?<!\S)(\d{1,3})\s*(일|시간|분)\s*(?:뒤|후)(?:에|까지)?(?!\S)")
_RX_DAY = re.compile(r"(?<!\S)(오늘|내일|모레|글피)(?:까지)?(?!\S)")
_RX_ISO = re.compile(r"(?<!\S)(20\d\d)[-./](\d{1,2})[-./](\d{1,2})(?:까지)?(?!\S)")
# 「3일 휴가 신청」「월말 정산」「주말 근무표」 는 제목 — 까지·에·「이번/다음」 이 붙거나, 맨 끝이거나, 바로 뒤가 시각일 때만 날로 본다
_END = r"(?:(?:까지|에)(?!\S)|(?=\s*$|\s+(?:오전|오후|아침|낮|저녁|밤|정오|\d{1,2}\s*시(?!간)|\d{1,2}:\d{2})))"
_RX_MDAY = re.compile(r"(?<!\S)(?:(이번|다음|담)\s*달\s*(?:(\d{1,2})\s*일|(말일|말))(?:까지|에)?(?!\S)|(?:(\d{1,2})\s*일|(말일|월말))" + _END + ")")
_RX_WEND = re.compile(r"(?<!\S)(?:(이번|다음|담)\s*(?:주\s*)?주말(?:까지|에)?(?!\S)|주말" + _END + ")")
_RX_NWEEK = re.compile(r"(?<!\S)(다음|담)\s*주(?:까지|에)?(?!\S)")
_RX_AMPM = re.compile(r"(?<!\S)(?:(오전|오후)(?:에|까지)?(?!\S)|(아침|점심|저녁|밤)(?:(?:에|까지)(?!\S)|$))")
_AMPM = {"오전": 10, "아침": 9, "점심": 12, "오후": 14, "저녁": 18, "밤": 21}
# 되풀이 — 「매주 월요일 …」「매주 월·수 …」「평일마다 …」「매달 25일 …」「매달 말일 …」(「매일 …」 은 습관, 「평일 배송 정책」 은 그냥 제목)
_RX_REP = re.compile(r"^(?:(매\s*평일(?:마다|에)?|평일\s*(?:마다|매일))|매주\s*(?!일일)([월화수목금토일]+(?:요일)?(?:\s*[·,/]\s*[월화수목금토일]+(?:요일)?)*)(?:마다|에)?|(?:매달|매월)\s*(?:(\d{1,2})\s*일|(말일|말))(?:마다|에)?)\s+(.+)$")
_RX_WEEK = re.compile(r"(?<!\S)(?:(이번|다음|담)\s*주\s*)?([월화수목금토일])요일(?:까지)?(?!\S)")
_RX_DATE = re.compile(r"(?<!\S)(?:(\d{1,2})\s*월\s*(\d{1,2})\s*일|(\d{1,2})/(\d{1,2}))(?:까지)?(?!\S)")
_RX_TIME = re.compile(r"(?<!\S)(?:(오전|오후|아침|낮|저녁|밤)\s*)?(?:(\d{1,2})\s*시(?!간)(?:\s*(\d{1,2})\s*분|\s*(반))?|(\d{1,2}):(\d{2})|(정오))(?:에|까지)?(?!\S)")


def _cut(text, m):
    return (text[:m.start()] + " " + text[m.end():]).strip()


def _month_day(y, mo, d):
    """그 달의 d 일 — 없는 날(2월 30일)이면 말일. d=0 은 말일."""
    last = (_dt.date(y + mo // 12, mo % 12 + 1, 1) - _dt.timedelta(days=1)).day
    return _dt.date(y, mo, min(d or last, last))


def next_day(rep, after):
    """되풀이의 다음 날 — after(날짜) 뒤의 첫 날."""
    if rep["kind"] == "month":
        y, mo = after.year, after.month
        d = _month_day(y, mo, rep["day"])
        return d if d > after else _month_day(y + mo // 12, mo % 12 + 1, rep["day"])
    wd = range(5) if rep["kind"] == "weekday" else rep["wd"]
    return next(d for d in (after + _dt.timedelta(days=i) for i in range(1, 9)) if d.weekday() in wd)


def parse_repeat(text):
    """「매주 월요일 9시 주간 보고」 → (남은 글, 되풀이 또는 None)"""
    t = " ".join(str(text or "").split())
    m = _RX_REP.match(t)
    if not m:
        return t, None
    if m.group(1):
        return m.group(5), {"kind": "weekday"}
    if m.group(2):
        return m.group(5), {"kind": "week", "wd": sorted({_WD.index(c) for c in m.group(2).replace("요일", "") if c in _WD})}
    d = 0 if m.group(4) else int(m.group(3))
    return (m.group(5), {"kind": "month", "day": d}) if d <= 31 and (d or m.group(4)) else (t, None)


def repeat_text(rep):
    if not rep:
        return ""
    return "평일" if rep["kind"] == "weekday" else "매주 " + "·".join(_WD[i] for i in rep["wd"]) if rep["kind"] == "week" else "매달 " + ("%d일" % rep["day"] if rep["day"] else "말일")


def parse_due(text, now=None):
    """제목에서 마감 말을 찾아 뗀다 → (남은 제목, 마감 ts 또는 None, 하루 종일 여부).
    날만 있으면 그날 23:59(하루 종일), 시각만 있으면 오늘(지났으면 내일). 시(1~7)만 쓰면 오후로 본다(일하는 시간)."""
    now = now or time.time()
    base = _dt.datetime.fromtimestamp(now)
    t = " ".join(str(text or "").split())
    day = None
    m = _RX_REL.search(t)
    if m:
        n, u = int(m.group(1)), m.group(2)
        if u == "일":
            day = (base + _dt.timedelta(days=n)).date()
            title = _cut(t, m)
        else:
            due = base + (_dt.timedelta(hours=n) if u == "시간" else _dt.timedelta(minutes=n))
            title = _cut(t, m)
            return (title or t), due.replace(second=0, microsecond=0).timestamp(), False
        t = title
    if day is None and (m := _RX_DAY.search(t)):
        day = (base + _dt.timedelta(days=_DAYWORD[m.group(1)])).date()
        t = _cut(t, m)
    if day is None and (m := _RX_ISO.search(t)):
        try:
            day = _dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            t = _cut(t, m)
        except ValueError:
            day = None
    if day is None and (m := _RX_WEND.search(t)):                   # 주말 = 토요일(일요일에 「이번 주말」 이면 오늘)
        wd = base.weekday()
        day = (base + _dt.timedelta(days=(12 - wd) if m.group(1) in ("다음", "담") else (0 if wd == 6 else 5 - wd))).date()
        t = _cut(t, m)
    if day is None and (m := _RX_WEEK.search(t)):
        wd = _WD.index(m.group(2))
        if m.group(1) in ("다음", "담"):                      # 다음 주 = 다음 월요일부터 7일
            day = (base + _dt.timedelta(days=7 - base.weekday() + wd)).date()
        else:
            day = (base + _dt.timedelta(days=(wd - base.weekday()) % 7)).date()
        t = _cut(t, m)
    if day is None and (m := _RX_DATE.search(t)):
        mo, d = int(m.group(1) or m.group(3)), int(m.group(2) or m.group(4))
        try:
            day = _dt.date(base.year, mo, d)
            if day < base.date() - _dt.timedelta(days=1):       # 이미 지난 날짜면 내년
                day = _dt.date(base.year + 1, mo, d)
            t = _cut(t, m)
        except ValueError:
            day = None
    if day is None and (m := _RX_MDAY.search(t)):                   # 25일까지 · 다음 달 3일 · 말일 — 이번 달에 지난 날이면 다음 달
        y, mo, d = base.year, base.month, int(m.group(2) or m.group(4) or 0)
        nx = m.group(1) in ("다음", "담")
        if m.group(3) or m.group(5) or 1 <= d <= 31:
            if nx:
                y, mo = y + mo // 12, mo % 12 + 1
            day = _month_day(y, mo, d)
            if day < base.date() and not m.group(1):
                day = _month_day(y + mo // 12, mo % 12 + 1, d)
            t = _cut(t, m)
    if day is None and (m := _RX_NWEEK.search(t)):                  # 다음 주 = 다음 월요일
        day = (base + _dt.timedelta(days=7 - base.weekday())).date()
        t = _cut(t, m)
    hm = None
    if day is not None and not _RX_TIME.search(t) and (m := _RX_AMPM.search(t)):   # 내일 오후 — 날이 있을 때만
        hm = (_AMPM[m.group(1) or m.group(2)], 0)
        t = _cut(t, m)
    m = None if hm else _RX_TIME.search(t)
    if m:
        ap = m.group(1)
        if m.group(7):
            h, mi = 12, 0
        elif m.group(5):
            h, mi = int(m.group(5)), int(m.group(6))
        else:
            h, mi = int(m.group(2)), (30 if m.group(4) else int(m.group(3) or 0))
        if ap in ("오후", "저녁", "밤", "낮") and h < 12:
            h += 12
        elif ap in ("오전", "아침") and h == 12:
            h = 0
        elif not ap and 1 <= h <= 7:
            h += 12
        if h <= 23 and mi <= 59:
            hm = (h, mi)
            t = _cut(t, m)
    if day is None and hm is None:
        return " ".join(str(text or "").split()), None, False
    title = " ".join(t.split()) or " ".join(str(text or "").split())
    if hm is None:
        return title, _dt.datetime.combine(day, _dt.time(23, 59)).timestamp(), True
    if day is None:
        due = base.replace(hour=hm[0], minute=hm[1], second=0, microsecond=0)
        if due <= base:
            due += _dt.timedelta(days=1)
        return title, due.timestamp(), False
    return title, _dt.datetime.combine(day, _dt.time(hm[0], hm[1])).timestamp(), False


def _day(ts=None):
    return time.strftime("%Y-%m-%d", time.localtime(ts if ts is not None else time.time()))


class Todos:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()

    # ---------- 파일
    def _load(self):
        d = safeio.load(self.path, {}, strict=True)          # 못 읽으면 빈 목록이 아니라 알림
        d = d if isinstance(d, dict) else {}
        items = [x for x in (d.get("items") or []) if isinstance(x, dict) and x.get("id") and isinstance(x.get("title"), str)]
        log = d.get("log") if isinstance(d.get("log"), dict) else {}
        pomo = d.get("pomo") if isinstance(d.get("pomo"), dict) else {}
        habits = [h for h in (d.get("habits") or []) if isinstance(h, dict) and h.get("id") and isinstance(h.get("title"), str)]
        trash = [t for t in (d.get("trash") or []) if isinstance(t, dict) and isinstance(t.get("x"), dict) and t["x"].get("id")]
        return {"items": items, "log": log, "pomo": pomo, "habits": habits, "trash": trash}

    def _save(self, d):
        safeio.dump(self.path, d)

    # ---------- 지운 것
    @staticmethod
    def _drop(d, kind, xs, now):
        """목록에서 빼 휴지통으로(있던 자리도 적어 둔다) → 지운 id 들"""
        src = d["habits" if kind == "habit" else "items"]
        gone = [{"at": now, "kind": kind, "pos": src.index(x), "x": x} for x in xs]
        for x in xs:
            src.remove(x)
        d["trash"] = [t for t in d["trash"] if now - float(t.get("at") or 0) < TRASH_DAYS * 86400]
        d["trash"] = (d["trash"] + gone)[-MAX_TRASH:]
        return [x["id"] for x in xs]

    # ---------- 시간
    @staticmethod
    def _add_log(log, start, end):
        """start~end 를 날짜별로 나눠 더한다(자정을 넘겨 재도 맞게)."""
        t = start
        while t < end:
            lt = time.localtime(t)
            midnight = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + 1, 0, 0, 0, 0, 0, -1))
            seg = min(end, midnight)
            k = _day(t)
            log[k] = int(log.get(k, 0) + (seg - t))
            t = seg

    def _stop(self, d, it, now):
        if it.get("since"):
            start = float(it["since"])
            if now > start:
                it["spent"] = int(it.get("spent", 0) + (now - start))
                self._add_log(d["log"], start, now)
            it["since"] = None

    # ---------- 보기
    def view(self, now=None):
        now = now or time.time()
        with self.lock:
            d = self._load()
        today = d["log"].get(_day(now), 0)
        items = []
        for it in d["items"]:
            x = dict(it)
            live = int(now - float(it["since"])) if it.get("since") else 0
            if it.get("repeat"):
                x["rtext"] = repeat_text(it["repeat"])
            x["total"] = int(it.get("spent", 0)) + max(0, live)
            if it.get("since") and _day(float(it["since"])) == _day(now):
                today += max(0, live)
            elif it.get("since"):                                    # 어제부터 켜 둔 것 — 오늘 몫만
                today += max(0, int(now - time.mktime(time.localtime(now)[:3] + (0, 0, 0, 0, 0, -1))))
            items.append(x)
        # 끝낸 것은 7일 지난 것을 보여 주지 않는다(파일엔 남김)
        items = [x for x in items if not x.get("done") or now - float(x["done"]) < 7 * 86400]
        habits = []
        for h in d["habits"]:
            days = set(h.get("days") or [])
            k, run = 0, 0                                            # 연속 — 오늘 안 했으면 어제부터 센다
            if _day(now) not in days:
                k = 1
            while _day(now - (k + run) * 86400) in days:
                run += 1
            habits.append({"id": h["id"], "title": h["title"], "today": _day(now) in days, "streak": run,
                           "week": [_day(now - i * 86400) in days for i in range(6, -1, -1)], "total": len(days)})
        return {"items": items, "today": int(today), "now": now, "pomos": int(d["pomo"].get(_day(now), 0)), "habits": habits,
                "log": {k: int(v) for k, v in d["log"].items() if k >= _day(now - 13 * 86400)},
                "trash": [{"id": t["x"]["id"], "kind": t.get("kind") or "item", "title": str(t["x"].get("title") or ""), "at": t.get("at")}
                          for t in reversed(d["trash"]) if now - float(t.get("at") or 0) < TRASH_DAYS * 86400]}

    # ---------- 바꾸기
    def edit(self, data, now=None):
        now = now or time.time()
        op = data.get("op")
        gone = []
        with self.lock:
            d = self._load()
            items = d["items"]
            it = next((x for x in items if x["id"] == data.get("id")), None)
            if op == "restore":                                     # 12-23 되돌리기 {ids} — 있던 자리로
                ids = {str(i) for i in (data.get("ids") or [])}
                back = [t for t in d["trash"] if t["x"]["id"] in ids]
                if not back:
                    raise ValueError("되살릴 것이 없습니다")
                for t in sorted(back, key=lambda t: int(t.get("pos") or 0)):
                    dst = d["habits" if t.get("kind") == "habit" else "items"]
                    if not any(x["id"] == t["x"]["id"] for x in dst):
                        dst.insert(int(t.get("pos") or 0), t["x"])
                d["trash"] = [t for t in d["trash"] if t["x"]["id"] not in ids]
            elif op == "clear_done":                                # 끝낸 것 모두(7일 지나 안 보이는 것도)
                gone = self._drop(d, "item", [x for x in items if x.get("done")], now)
                if not gone:
                    raise ValueError("끝낸 할 일이 없습니다")
            elif op in ("habit_add", "habit_check", "habit_del", "habit_name"):           # 12-14 습관(TickTick 에서 기능만) — 날마다 체크·연속 일수
                hs = d["habits"]
                h = next((x for x in hs if x["id"] == data.get("id")), None)
                if op == "habit_add":
                    title = str(data.get("title") or "").strip()[:100]
                    if not title:
                        raise ValueError("습관 이름을 적어 주세요")
                    if len(hs) >= 30:
                        raise ValueError("습관은 30개까지입니다")
                    hs.append({"id": uuid.uuid4().hex[:10], "title": title, "days": [], "created": now})
                elif not h:
                    raise ValueError("없는 습관입니다")
                elif op == "habit_check":
                    day = str(data.get("day") or _day(now))
                    days = set(h.get("days") or [])
                    on = data.get("on", day not in days)
                    days.add(day) if on else days.discard(day)
                    h["days"] = sorted(days)[-1000:]
                elif op == "habit_name":
                    title = str(data.get("title") or "").strip()[:100]
                    if not title:
                        raise ValueError("습관 이름을 적어 주세요")
                    h["title"] = title
                else:
                    gone = self._drop(d, "habit", [h], now)
            elif op == "add":
                title = str(data.get("title") or "").strip()
                if not title:
                    raise ValueError("할 일을 적어 주세요")
                rep = None
                if data.get("parse", True):
                    title, rep = parse_repeat(title)
                if len(items) >= MAX_TODOS:
                    raise ValueError("할 일이 너무 많습니다(%d개) — 끝낸 것을 지워 주세요" % MAX_TODOS)
                due, allday = None, False
                if data.get("parse", True):                         # 「보고서 내일 3시」 → 마감
                    title, due, allday = parse_due(title, now)
                if rep:                                             # 되풀이 — 첫 날은 오늘부터 가장 가까운 날, 시각은 적은 것
                    today = _dt.datetime.fromtimestamp(now)
                    hm = None if allday or not due else _dt.datetime.fromtimestamp(due).time()
                    d1 = next_day(rep, today.date() - _dt.timedelta(days=1))
                    if hm and d1 == today.date() and hm <= today.time():
                        d1 = next_day(rep, today.date())
                    due, allday = _dt.datetime.combine(d1, hm or _dt.time(23, 59)).timestamp(), hm is None
                items.insert(0, {"id": uuid.uuid4().hex[:10], "title": title[:300], "note": str(data.get("note") or "")[:4000],
                                 "url": str(data.get("url") or "")[:500], "jira": str(data.get("jira") or "")[:40],
                                 "est": max(0, min(24 * 60, int(data.get("est") or 0))), "spent": 0, "since": None,
                                 "done": None, "created": now, "due": due, "allday": allday, "pomos": 0, "repeat": rep})
            elif not it:
                raise ValueError("없는 할 일입니다")
            elif op == "update":
                for k, n in (("title", 300), ("note", 4000), ("url", 500)):
                    if k in data:
                        it[k] = str(data[k] or "")[:n]
                if not it["title"].strip():
                    raise ValueError("할 일을 적어 주세요")
                if "est" in data:
                    it["est"] = max(0, min(24 * 60, int(data.get("est") or 0)))
                if "run" in data:                                   # 2차 ④ 따로 돌린 메신저 일 — 보낸 메일 Message-ID(빈 말 = 떼기)
                    it["run"] = str(data.get("run") or "")[:300]
                    it["run_at"] = now if it["run"] else None
                if "due_text" in data:                              # 빈 말 = 마감 없애기
                    dt = str(data.get("due_text") or "").strip()
                    if not dt:
                        it["due"], it["allday"] = None, False
                    else:
                        _, due, allday = parse_due(dt, now)
                        if due is None:
                            raise ValueError("마감을 알아듣지 못했습니다 — 예: 내일 3시 · 금요일 · 12월 20일 · 2시간 뒤")
                        it["due"], it["allday"] = due, allday
            elif op == "sub":                                       # 메모 속 - [ ] 한 줄 체크 {line, text, on} — 글이 그대로일 때만
                ls = str(it.get("note") or "").split("\n")
                i = int(data.get("line", -1))
                m = SUB.match(ls[i]) if 0 <= i < len(ls) else None
                if not m or m.group(3) != str(data.get("text")):
                    raise ValueError("그 사이 메모가 바뀌었습니다 — 다시 해 주세요")
                ls[i] = m.group(1) + ("[x] " if data.get("on") else "[ ] ") + m.group(3)
                it["note"] = "\n".join(ls)
            elif op == "move":                                      # 순서 {before: 이 앞으로 | after: 이 뒤로}
                to = next((x for x in items if x["id"] == (data.get("before") or data.get("after"))), None)
                if to is None or to is it:
                    raise ValueError("옮길 자리를 찾지 못했습니다")
                items.remove(it)
                items.insert(items.index(to) + (0 if data.get("before") else 1), it)
            elif op == "repeat":                                    # 되풀이 바꾸기·없애기 {text: 「매주 월요일」, 빈 말 = 없음}
                t = str(data.get("text") or "").strip()
                rep = ({"kind": "weekday"} if t.replace(" ", "") in ("평일", "평일마다", "매평일") else parse_repeat(t + " x")[1]) if t else None
                if t and not rep:
                    raise ValueError("되풀이를 알아듣지 못했습니다 — 예: 매주 월요일 · 매주 월·수 · 평일 · 매달 25일 · 매달 말일")
                it["repeat"] = rep
                if rep and not it.get("due"):
                    it["due"], it["allday"] = _dt.datetime.combine(next_day(rep, _dt.date.fromtimestamp(now) - _dt.timedelta(days=1)), _dt.time(23, 59)).timestamp(), True
            elif op == "pomo":                                      # 뽀모도로 한 번 채움
                it["pomos"] = int(it.get("pomos") or 0) + 1
                pl = d.setdefault("pomo", {})
                pl[_day(now)] = int(pl.get(_day(now), 0)) + 1
            elif op == "timer":
                if data.get("on"):
                    for x in items:
                        if x is not it:
                            self._stop(d, x, now)
                    if not it.get("since"):
                        it["since"] = now
                    it["done"] = None
                else:
                    self._stop(d, it, now)
            elif op == "done":
                self._stop(d, it, now)
                on = data.get("on", True)
                nx = next((x for x in items if x["id"] == it.get("next")), None) if it.get("next") else None
                if not on and nx and not nx.get("done") and not nx.get("spent") and not nx.get("since"):   # 끝냄을 물리면 새로 생긴 다음 것도
                    items.remove(nx)
                    it["repeat"], it["next"] = nx.get("repeat"), None
                elif on and it.get("repeat") and not it.get("done"):    # 되풀이 — 끝내면 다음 것(밀렸으면 오늘 뒤의 첫 날 하나만)
                    old = _dt.datetime.fromtimestamp(it["due"]) if it.get("due") else _dt.datetime.fromtimestamp(now)
                    d1 = next_day(it["repeat"], max(old.date(), _dt.date.fromtimestamp(now) - _dt.timedelta(days=0 if old.date() < _dt.date.fromtimestamp(now) else 1)))
                    x = dict(it, id=uuid.uuid4().hex[:10], note=re.sub(r"(?m)^(\s*(?:[-*+]|\d+[.)])\s+)\[[^\[\]\s]\]", r"\1[ ]", it.get("note") or ""), spent=0, since=None, done=None, created=now, pomos=0,
                             due=_dt.datetime.combine(d1, old.time() if it.get("due") else _dt.time(23, 59)).timestamp(), next=None, run="", run_at=None)
                    items.insert(items.index(it) + 1, x)
                    it["next"], it["repeat"] = x["id"], None
                it["done"] = now if on else None
            elif op == "del":
                self._stop(d, it, now)
                gone = self._drop(d, "item", [it], now)
            else:
                raise ValueError("모르는 동작: %s" % op)
            self._save(d)
        return dict(self.view(now), gone=gone)

    def add_jira(self, issues, now=None):
        """Jira 티켓 → 할 일. 이미 있는 키(끝낸 것 포함)는 건너뛴다. → 더한 개수"""
        now = now or time.time()
        with self.lock:
            d = self._load()
            have = {x.get("jira") for x in d["items"] if x.get("jira")}
            n = 0
            for i in issues:
                if i["key"] in have or len(d["items"]) >= MAX_TODOS:
                    continue
                d["items"].append({"id": uuid.uuid4().hex[:10], "title": ("%s %s" % (i["key"], i.get("summary") or "")).strip()[:300],
                                   "note": "", "url": i.get("url") or "", "jira": i["key"], "est": 0, "spent": 0,
                                   "since": None, "done": None, "created": now})
                have.add(i["key"])
                n += 1
            if n:
                self._save(d)
        return n


def jira_jql(project=""):
    """내게 맡겨진 안 끝난 티켓 — 최근 고친 순"""
    p = ('project = "%s" AND ' % project.replace('"', "")) if project else ""
    return p + "assignee = currentUser() AND resolution = Unresolved ORDER BY updated DESC"
