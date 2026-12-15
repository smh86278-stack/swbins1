# -*- coding: utf-8 -*-
"""도는 작업에 말 걸기 (2026-12-16) — 멈추지 않고 지금 하는 일에 말을 전한다.

작업 폴더에 <작업 id>.say-<시각>-<말 id> 파일을 두면 그 작업에 붙은 say-hook.js 가 도구 하나가 끝날 때 Claude 에게 건네고
이름을 .said-… 로 바꾼다. 여기는 두기(put) · 거두기(withdraw) · 전해졌나(state)만 한다. 말 자체는 메신저의 대기열(held.json)에
그대로 남겨 두고, 전해진 것이 확인돼야 뺀다 — 일이 먼저 끝나 못 전하면 평소처럼 이어서 보내므로 말이 사라지지 않는다.
"""
import json
import os
import re
import time

NAME_RE = re.compile(r"\d{13}-[0-9a-f]{1,16}")
TEXT_MAX = 8000                                      # 훅이 건네는 글은 길면 Claude Code 가 파일로 빼 버린다
LOG_KEEP = 100                                       # 대화 하나에 남기는 「하는 중에 전한 말」


def _p(jd, jid, kind, name):
    if not re.fullmatch(r"[\w\-]{1,80}", str(jid or "")) or not NAME_RE.fullmatch(str(name or "")):
        raise ValueError("작업 번호가 올바르지 않습니다")
    return os.path.join(jd, "%s.%s-%s" % (jid, kind, name))


def put(jd, jid, hid, text):
    """전할 말을 둔다 → 파일 이름 꼬리(name)."""
    text = str(text or "").strip()
    if not text:
        raise ValueError("전할 말이 없습니다")
    if len(text) > TEXT_MAX:
        raise ValueError("하는 중에 전하는 말은 %d자까지입니다 — 일이 끝나면 보내 주세요" % TEXT_MAX)
    name = "%013d-%s" % (int(time.time() * 1000), hid)
    dst = _p(jd, jid, "say", name)
    with open(dst + ".tmp", "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(dst + ".tmp", dst)
    return name


def state(jd, jid, name):
    """"said" 전해짐 · "wait" 아직 · "" 둘 다 없음."""
    if os.path.isfile(_p(jd, jid, "said", name)):
        return "said"
    return "wait" if os.path.isfile(_p(jd, jid, "say", name)) else ""


def withdraw(jd, jid, name):
    """아직 안 전했으면 거두고 True. 이미 전해졌으면 False(거두는 사이에 훅이 가져간 것도)."""
    try:
        os.remove(_p(jd, jid, "say", name))
        return True
    except FileNotFoundError:
        return state(jd, jid, name) != "said"


def clear(jd, jid, name):
    for kind in ("say", "said"):
        try:
            os.remove(_p(jd, jid, kind, name))
        except OSError:
            pass


def load_log(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def add_log(path, key, row):
    """대화에 「하는 중에 전한 말」로 보일 기록 — 메일이 아니라서 따로 남긴다(이 PC 에만)."""
    d = load_log(path)
    d[key] = (d.get(key) or [])[-(LOG_KEEP - 1):] + [row]
    if len(d) > 300:                                 # 오래된 대화부터 버린다
        for k in sorted(d, key=lambda k: d[k][-1].get("ts") or 0)[:len(d) - 300]:
            d.pop(k)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(path + ".tmp", path)
