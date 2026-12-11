# -*- coding: utf-8 -*-
"""12-11 칸반 「할 일」 열 — 내 할 일 · Jira 티켓 가져오기 · 시간 기록 · 타임박스(사용자 ③: Super Productivity 에서 기능만).

할 일 하나 = {id, title, note, url, jira, est(분, 0=없음), spent(초), since(재는 중이면 시작 시각), done(끝낸 시각), created}
시간은 한 번에 하나만 잰다(다른 것을 켜면 앞의 것은 멈춘다). 날짜별 합계는 log {YYYY-MM-DD: 초}.
파일: LOCALDATA/todos.json — 이 PC 에만. 메일·다른 PC 와 나누지 않는다."""
import json
import os
import threading
import time
import uuid

MAX_TODOS = 500


def _day(ts=None):
    return time.strftime("%Y-%m-%d", time.localtime(ts if ts is not None else time.time()))


class Todos:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()

    # ---------- 파일
    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
        except Exception:
            d = {}
        items = [x for x in (d.get("items") or []) if isinstance(x, dict) and x.get("id") and isinstance(x.get("title"), str)]
        log = d.get("log") if isinstance(d.get("log"), dict) else {}
        return {"items": items, "log": log}

    def _save(self, d):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(tmp, self.path)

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
            x["total"] = int(it.get("spent", 0)) + max(0, live)
            if it.get("since") and _day(float(it["since"])) == _day(now):
                today += max(0, live)
            elif it.get("since"):                                    # 어제부터 켜 둔 것 — 오늘 몫만
                today += max(0, int(now - time.mktime(time.localtime(now)[:3] + (0, 0, 0, 0, 0, -1))))
            items.append(x)
        # 끝낸 것은 7일 지난 것을 보여 주지 않는다(파일엔 남김)
        items = [x for x in items if not x.get("done") or now - float(x["done"]) < 7 * 86400]
        return {"items": items, "today": int(today), "now": now}

    # ---------- 바꾸기
    def edit(self, data, now=None):
        now = now or time.time()
        op = data.get("op")
        with self.lock:
            d = self._load()
            items = d["items"]
            it = next((x for x in items if x["id"] == data.get("id")), None)
            if op == "add":
                title = str(data.get("title") or "").strip()
                if not title:
                    raise ValueError("할 일을 적어 주세요")
                if len(items) >= MAX_TODOS:
                    raise ValueError("할 일이 너무 많습니다(%d개) — 끝낸 것을 지워 주세요" % MAX_TODOS)
                items.insert(0, {"id": uuid.uuid4().hex[:10], "title": title[:300], "note": str(data.get("note") or "")[:4000],
                                 "url": str(data.get("url") or "")[:500], "jira": str(data.get("jira") or "")[:40],
                                 "est": max(0, min(24 * 60, int(data.get("est") or 0))), "spent": 0, "since": None,
                                 "done": None, "created": now})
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
                it["done"] = now if data.get("on", True) else None
            elif op == "del":
                self._stop(d, it, now)
                items.remove(it)
            else:
                raise ValueError("모르는 동작: %s" % op)
            self._save(d)
        return self.view(now)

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
