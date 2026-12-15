"""작업이 연 포트 — 12-15, cmux 사이드바(브랜치·열린 포트·손 필요)에서 기능만.

일하는 중인 작업의 claude 본체 아래 프로세스와, 따로 돌리기 「▶ 실행」으로 띄운 서버 아래 프로세스가 듣는(LISTEN) TCP 포트를 모은다.
윈도는 프로세스 목록을 ctypes(Toolhelp)로, 듣는 포트는 netstat -ano 로 — 둘 다 1초 안. 맥·리눅스는 ps · lsof.
"""
import os
import re
import subprocess
import threading
import time

IS_WIN = os.name == "nt"
NOWIN = 0x08000000 if IS_WIN else 0


def snapshot():
    """{pid: (ppid, 이름)}"""
    if IS_WIN:
        import ctypes
        from ctypes import wintypes

        class PE(ctypes.Structure):
            _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                        ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                        ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                        ("szExeFile", ctypes.c_wchar * 260)]
        k = ctypes.windll.kernel32
        k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        h = k.CreateToolhelp32Snapshot(0x2, 0)
        if not h or h == wintypes.HANDLE(-1).value:
            return {}
        out, pe = {}, PE()
        pe.dwSize = ctypes.sizeof(PE)
        try:
            ok = k.Process32FirstW(h, ctypes.byref(pe))
            while ok:
                out[int(pe.th32ProcessID)] = (int(pe.th32ParentProcessID), pe.szExeFile)
                ok = k.Process32NextW(h, ctypes.byref(pe))
        finally:
            k.CloseHandle(h)
        return out
    try:
        r = subprocess.run(["ps", "-axo", "pid=,ppid=,comm="], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return {}
    out = {}
    for ln in r.stdout.splitlines():
        p = ln.split(None, 2)
        if len(p) >= 2 and p[0].isdigit() and p[1].isdigit():
            out[int(p[0])] = (int(p[1]), os.path.basename(p[2]) if len(p) > 2 else "")
    return out


NETSTAT_RE = re.compile(r"^\s*TCP\s+(\S+):(\d+)\s+\S+\s+LISTENING\s+(\d+)\s*$", re.I)


def parse_netstat(text):
    """netstat -ano 출력 → {pid: {포트}} (LISTENING 만)."""
    out = {}
    for ln in str(text or "").splitlines():
        m = NETSTAT_RE.match(ln)
        if m:
            out.setdefault(int(m.group(3)), set()).add(int(m.group(2)))
    return out


def parse_lsof(text):
    """lsof -nP -iTCP -sTCP:LISTEN -F pn → {pid: {포트}}"""
    out, pid = {}, None
    for ln in str(text or "").splitlines():
        if ln.startswith("p") and ln[1:].isdigit():
            pid = int(ln[1:])
        elif ln.startswith("n") and pid is not None:
            m = re.search(r":(\d+)$", ln)
            if m:
                out.setdefault(pid, set()).add(int(m.group(1)))
    return out


def listening():
    try:
        if IS_WIN:
            r = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, timeout=15, creationflags=NOWIN)
            r6 = subprocess.run(["netstat", "-ano", "-p", "TCPv6"], capture_output=True, timeout=15, creationflags=NOWIN)
            a = parse_netstat(r.stdout.decode("mbcs", "replace"))
            for pid, ps in parse_netstat(r6.stdout.decode("mbcs", "replace")).items():
                a.setdefault(pid, set()).update(ps)
            return a
        r = subprocess.run(["lsof", "-nP", "-iTCP", "-sTCP:LISTEN", "-F", "pn"], capture_output=True, text=True, timeout=15)
        return parse_lsof(r.stdout)
    except (OSError, subprocess.SubprocessError):
        return {}


def descendants(roots, snap):
    """roots 와 그 아래 모든 프로세스 pid."""
    kids = {}
    for pid, (ppid, _n) in snap.items():
        kids.setdefault(ppid, []).append(pid)
    seen, todo = set(), [int(r) for r in roots if r]
    while todo:
        p = todo.pop()
        if p in seen or p not in snap:
            continue
        seen.add(p)
        todo.extend(kids.get(p, []))
    return seen


def ports_for(roots_by_key, snap=None, listen=None, skip=()):
    """{키: [pid…]} → {키: [{port, pid, name}]} — 포트 순, 같은 포트는 한 번."""
    snap = snapshot() if snap is None else snap
    listen = listening() if listen is None else listen
    out = {}
    for key, roots in roots_by_key.items():
        seen, items = set(), []
        for pid in sorted(descendants(roots, snap)):
            for port in sorted(listen.get(pid, ())):
                if port in seen or port in skip:
                    continue
                seen.add(port)
                items.append({"port": port, "pid": pid, "name": snap.get(pid, (0, ""))[1]})
        if items:
            out[key] = sorted(items, key=lambda x: x["port"])[:8]
    return out


class Watch:
    """작업 키 → 포트. get_roots() 가 {작업 id: [pid…]} 를 돌려주면 every 초마다 새로 센다."""

    def __init__(self, get_roots, skip=(), every=8):
        self.get_roots, self.skip, self.every = get_roots, set(skip), every
        self.ports, self.at, self.err = {}, 0.0, ""

    def once(self):
        try:
            roots = self.get_roots() or {}
            self.ports = ports_for(roots, skip=self.skip) if roots else {}
            self.err = ""
        except Exception as e:                   # 세는 데 실패해도 메신저는 그대로
            self.err = str(e)[:200]
        self.at = time.time()

    def loop(self):
        while True:
            self.once()
            time.sleep(self.every)

    def get(self, key):
        return self.ports.get(key) or []

    def start(self):
        threading.Thread(target=self.loop, daemon=True, name="portwatch").start()
