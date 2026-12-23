# -*- coding: utf-8 -*-
"""작은 JSON 기록 읽기·저장 — 다른 프로그램(백신·백업·OneDrive)이 잠깐 잡고 있어도 잃지 않게 (2026-12-23). 표준 라이브러리만.

- 잡혀 있으면 2초쯤 다시 해 본다(읽기도 바꿔치기도). 한 번만 해 보면 고친 것이 저장되지 않고 사라진다.
- 「못 읽음」은 「없음」이 아니다. 끝내 못 읽은 파일은 기억해 두고, 다시 읽히기 전에는 그 위에 저장하지 않는다(Busy) —
  빈 목록으로 치고 저장하면 있던 것이 모두 날아간다.
- strict=True: 「이미 보냄·이미 처리함」처럼 비어 보이면 같은 일을 또 하게 되는 기록. 못 읽으면 빈 값 대신 Busy 를 낸다.
- 깨진 파일은 빈 값으로 보되, 덮어쓰기 전에 <이름>.broken 으로 사본을 남긴다.
tools/macro-hub 와 tools/dispatch-chat 에 같은 파일이 있다(메신저는 혼자서도 돈다) — 고치면 둘 다.
"""
import json
import os
import shutil
import threading
import time

TRIES = 20
_lock = threading.RLock()
_unread, _broken = set(), set()


class Busy(PermissionError):
    """다른 프로그램이 파일을 잡고 있어 읽거나 쓰지 못함."""


def _key(path):
    return os.path.normcase(os.path.abspath(path))


def _busy(path):
    return Busy("다른 프로그램이 %s 파일을 잡고 있습니다 — 저장된 것은 그대로입니다. 잠시 뒤 다시 해 주세요" % os.path.basename(path))


def _retry(fn):
    for i in range(TRIES):
        try:
            return fn()
        except PermissionError:
            if i == TRIES - 1:
                raise
            time.sleep(0.01 * (i + 1))


def _text(path):
    with open(path, encoding="utf-8-sig") as f:
        return f.read()


def load(path, default=None, strict=False):
    """→ JSON 값. 없거나 깨졌으면 default."""
    k = _key(path)
    try:
        text = None if os.path.isdir(path) else _retry(lambda: _text(path))
        got = default if text is None else json.loads(text)
    except PermissionError:
        _unread.add(k)
        if strict:
            raise _busy(path) from None
        return default
    except ValueError:
        _unread.discard(k)
        _broken.add(k)
        return default
    except OSError:                              # 없음
        got = default
    _unread.discard(k)
    _broken.discard(k)
    return got


def dump(path, obj, indent=None):
    """임시 파일 → 바꿔치기. 못 읽은 채인 파일이면 저장하지 않고 Busy."""
    k = _key(path)
    with _lock:
        if k in _unread:
            raise _busy(path)
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        text = json.dumps(obj, ensure_ascii=False, indent=indent)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        if k in _broken:
            try:
                shutil.copyfile(path, path + ".broken")
            except OSError:
                pass
            _broken.discard(k)
        try:
            _retry(lambda: os.replace(tmp, path))
        except PermissionError:
            raise _busy(path) from None
