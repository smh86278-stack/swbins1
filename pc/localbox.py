# -*- coding: utf-8 -*-
"""메일 없이 쓰기 — 이 PC 안의 대화함(12-16). 그리고 폴더 고르기 창.

D&C 메신저는 메일함을 대화 저장소로 쓴다(폰·다른 PC 와 같은 대화를 보려고). 이 PC 에서만 쓸 사람에게까지 메일 계정을
받을 까닭은 없어서, 같은 자리에 들어가는 '폴더로 된 메일함' 을 둔다. chat.imap_connect 가 돌려주는 imaplib 연결과 같은
모양(list · select · uid SEARCH/FETCH · append · logout)만 흉내 내니, 대화 읽기(Box.poll)와 실행기(chat_runner)는 그대로다.

한 통 = LOCALDATA\\localbox\\<8자리 번호>.eml, 받은 시각(INTERNALDATE) = 파일 시각. 밖으로 나가는 통신은 없다.
"""
import ctypes
import imaplib
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime

USER = "me@this-pc.local"                                    # 대화함 안에서만 쓰는 주소 — 어디로도 보내지 않는다
_LOCK = threading.Lock()


class LocalBox:
    def __init__(self, folder):
        self.dir = folder
        self.untagged_responses = {"UIDVALIDITY": [b"1"]}

    # ---- imaplib 과 같은 모양
    def list(self):
        return "OK", [b'(\\HasNoChildren) "." "INBOX"']

    def select(self, _box="INBOX", readonly=False):
        return "OK", [str(len(self._uids())).encode()]

    def append(self, _box, _flags, _when, raw):
        os.makedirs(self.dir, exist_ok=True)
        with _LOCK:
            n = (self._uids() or [0])[-1] + 1
            path = self._path(n)
            with open(path + ".tmp", "wb") as f:
                f.write(raw)
            os.replace(path + ".tmp", path)
        return "OK", [b"APPEND completed"]

    def uid(self, cmd, *a):
        if cmd.upper() == "SEARCH":
            since = _since(a)
            return "OK", [b" ".join(str(n).encode() for n in self._uids() if self._mtime(n) >= since)]
        if cmd.upper() == "FETCH":
            head_only = "HEADER.FIELDS" in a[1].upper()
            out = []
            for n in (int(x) for x in str(a[0]).split(",") if x.strip().isdigit()):
                try:
                    with open(self._path(n), "rb") as f:
                        raw = f.read()
                except OSError:
                    continue
                if head_only:
                    raw = re.split(rb"\r?\n\r?\n", raw, maxsplit=1)[0] + b"\r\n\r\n"
                head = "%d (UID %d INTERNALDATE %s BODY[] {%d}" % (n, n, imaplib.Time2Internaldate(self._mtime(n)), len(raw))
                out += [(head.encode("ascii"), raw), b")"]
            return "OK", out
        return "NO", [b"not supported"]

    def logout(self):
        return "BYE", [b""]

    # ---- 안쪽
    def _path(self, n):
        return os.path.join(self.dir, "%08d.eml" % n)

    def _uids(self):
        try:
            names = os.listdir(self.dir)
        except OSError:
            return []
        return sorted(int(x[:-4]) for x in names if re.fullmatch(r"\d{8}\.eml", x))

    def _mtime(self, n):
        try:
            return os.path.getmtime(self._path(n))
        except OSError:
            return 0.0


def _since(a):
    """("SINCE", "02-Dec-2026") → 그날 0시(epoch). 없거나 못 읽으면 0(모두). 달 이름은 늘 영어라 strptime(지역 설정)을 쓰지 않는다."""
    m = re.search(r"SINCE\s+\"?(\d{1,2})-(\w{3})-(\d{4})", " ".join(str(x) for x in a), re.I)
    mon = "jan feb mar apr may jun jul aug sep oct nov dec".split()
    if not m or m.group(2).lower() not in mon:
        return 0.0
    return time.mktime(datetime(int(m.group(3)), mon.index(m.group(2).lower()) + 1, int(m.group(1))).timetuple())


# ----------------------------------------------------------------- 폴더 고르기 창

_PICK = threading.Lock()


def pick_folder(title="작업 폴더 고르기", start=""):
    """이 PC 화면에 폴더 고르기 창을 띄우고 고른 경로를 준다. 취소면 "". 띄울 수 없는 환경이면 None(화면에서 직접 적게)."""
    if not _PICK.acquire(blocking=False):
        raise ValueError("폴더 고르기 창이 이미 열려 있습니다 — 다른 창 뒤에 가려졌는지 보세요")
    try:
        if os.name == "nt":
            return _pick_win(title, start)
        if sys.platform == "darwin":
            r = subprocess.run(["osascript", "-e", "on run a", "-e", "POSIX path of (choose folder with prompt (item 1 of a))", "-e", "end run", title],
                               capture_output=True, text=True)
            return r.stdout.strip()
        return None
    finally:
        _PICK.release()


def _pick_win(title, start):
    """윈도우 탐색기 모양 폴더 창(IFileOpenDialog). ctypes 로 COM 을 바로 부른다 — exe 에 tkinter 를 넣지 않으려고."""
    ole, shell, user32 = ctypes.OleDLL("ole32"), ctypes.OleDLL("shell32"), ctypes.WinDLL("user32")

    class GUID(ctypes.Structure):
        _fields_ = [("a", ctypes.c_ulong), ("b", ctypes.c_ushort), ("c", ctypes.c_ushort), ("d", ctypes.c_ubyte * 8)]

        def __init__(self, s):
            super().__init__()
            ole.CLSIDFromString(ctypes.c_wchar_p(s), ctypes.byref(self))

    P = ctypes.c_void_p

    def call(obj, idx, *args, types=()):
        vt = ctypes.cast(ctypes.cast(obj, ctypes.POINTER(P))[0], ctypes.POINTER(P))
        return ctypes.WINFUNCTYPE(ctypes.c_long, P, *types)(vt[idx])(obj, *args)

    ole.CoInitializeEx(None, 2)                              # 이 스레드(요청마다 새로 생긴다)에서만
    dlg = P()
    try:
        ole.CoCreateInstance(ctypes.byref(GUID("{DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7}")), None, 1,
                             ctypes.byref(GUID("{D57C7288-D4AD-4768-BE02-9D969532D960}")), ctypes.byref(dlg))
        opt = ctypes.c_ulong()
        call(dlg, 10, ctypes.byref(opt), types=(P,))
        call(dlg, 9, opt.value | 0x20 | 0x40, types=(ctypes.c_ulong,))      # 폴더만 · 실제 경로가 있는 것만
        call(dlg, 17, title, types=(ctypes.c_wchar_p,))
        if start and os.path.isdir(start):
            item = P()
            try:
                shell.SHCreateItemFromParsingName(ctypes.c_wchar_p(os.path.abspath(start)), None,
                                                  ctypes.byref(GUID("{43826D1E-E718-42EE-BC55-A1E261C37BFE}")), ctypes.byref(item))
                call(dlg, 12, item, types=(P,))                             # SetFolder
                call(item, 2)
            except OSError:
                pass
        user32.GetForegroundWindow.restype = P
        if call(dlg, 3, user32.GetForegroundWindow(), types=(P,)) != 0:     # Show — 취소면 0x800704C7
            return ""
        item, name = P(), ctypes.c_wchar_p()
        if call(dlg, 20, ctypes.byref(item), types=(P,)) != 0:
            return ""
        raw = P()
        try:
            if call(item, 5, 0x80058000, ctypes.byref(raw), types=(ctypes.c_ulong, P)) != 0:   # SIGDN_FILESYSPATH
                return ""
            name = ctypes.wstring_at(raw.value)
        finally:
            call(item, 2)
            if raw.value:
                ctypes.WinDLL("ole32").CoTaskMemFree(raw)
        return name
    finally:
        if dlg.value:
            call(dlg, 2)
        ole.CoUninitialize()
