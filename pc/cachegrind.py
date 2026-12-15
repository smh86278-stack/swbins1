"""작업대 Xdebug 프로파일 보기 (12-15, webgrind 에서 기능만) — cachegrind.out.* (.gz 도) 를 읽어 함수마다 자기·포함 비용.

형식(Valgrind callgrind, Xdebug 3 이 쓰는 만큼): events: Time_(10ns) Memory_(bytes) · fl=(n) 파일 · fn=(n) 함수 ·
「줄 비용…」(그 함수 자기 비용) · cfl=/cfn= + calls=횟수 대상줄 다음 「줄 비용…」(그 호출의 포함 비용). 이름은 (n) 로 줄여 쓴다.
"""
import gzip
import os
import re
import time

NAME_RE = re.compile(r"^\((\d+)\)(?:\s+(.*))?$")
PROF_RE = re.compile(r"^cachegrind\.out\..+")


def _open(path):
    with open(path, "rb") as f:
        head = f.read(2)
    return gzip.open(path, "rt", encoding="utf-8", errors="replace") if head == b"\x1f\x8b" else open(path, encoding="utf-8", errors="replace")


def parse(path, max_lines=20_000_000):
    names = {"fl": {}, "fn": {}}
    meta, events = {}, []
    funcs = {}                                    # (파일, 함수) → {self[], incl[], calls, line, callers{}, callees{}}
    cur = None
    fl = cfl = cfn = None
    pending_call = None                           # calls= 를 읽었으면 다음 비용 줄은 그 호출의 포함 비용

    def nm(kind, v):
        m = NAME_RE.match(v.strip())
        if not m:
            return v.strip()
        if m.group(2) is not None:
            names[kind][m.group(1)] = m.group(2)
            return m.group(2)
        return names[kind].get(m.group(1), "(" + m.group(1) + ")")

    def get(key):
        f = funcs.get(key)
        if f is None:
            n = len(events) or 1
            f = funcs[key] = {"file": key[0], "name": key[1], "self": [0] * n, "incl": [0] * n, "calls": 0, "line": 0,
                              "callers": {}, "callees": {}}
        return f

    last_line = 0
    with _open(path) as fh:
        for i, ln in enumerate(fh):
            if i > max_lines:
                break
            ln = ln.rstrip("\r\n")
            if not ln or ln.startswith("#"):
                continue
            c = ln[0]
            if c.isdigit() or c in "+-*":
                parts = ln.split()
                pos = parts[0]
                if pos.startswith(("+", "-")):
                    last_line += int(pos)
                elif pos != "*":
                    last_line = int(pos) if pos.isdigit() else last_line
                costs = [int(x) for x in parts[1:1 + len(events)] if x.lstrip("-").isdigit()]
                costs += [0] * (len(events) - len(costs))
                if cur is None:
                    continue
                if pending_call:
                    cnt = pending_call[0]
                    pending_call = None
                    ck = (cfl or cur["file"], cfn or "?")
                    callee = get(ck)
                    callee["calls"] += cnt
                    for k in range(len(events)):
                        cur["incl"][k] += costs[k]
                    e = cur["callees"].setdefault(ck, [0, [0] * len(events)])
                    e[0] += cnt
                    e[1] = [a + b for a, b in zip(e[1], costs)]
                    e2 = callee["callers"].setdefault((cur["file"], cur["name"]), [0, [0] * len(events), last_line])
                    e2[0] += cnt
                    e2[1] = [a + b for a, b in zip(e2[1], costs)]
                    cfn = cfl = None
                else:
                    for k in range(len(events)):
                        cur["self"][k] += costs[k]
                        cur["incl"][k] += costs[k]
                    if not cur["line"]:
                        cur["line"] = last_line
                continue
            k, _, v = ln.partition("=")
            if _ and k in ("fl", "fi", "fe"):
                fl = nm("fl", v)
            elif _ and k == "fn":
                cur = get((fl or "?", nm("fn", v)))
            elif _ and k in ("cfl", "cfi"):
                cfl = nm("fl", v)
            elif _ and k == "cfn":
                cfn = nm("fn", v)
            elif _ and k == "calls":
                p = v.split()
                pending_call = (int(p[0]) if p and p[0].isdigit() else 1, int(p[1]) if len(p) > 1 and p[1].isdigit() else 0)
            elif ":" in ln:
                mk, _, mv = ln.partition(":")
                mk, mv = mk.strip(), mv.strip()
                if mk == "events":
                    events = mv.split()
                elif mk in ("version", "creator", "cmd", "summary", "totals", "part", "positions"):
                    meta[mk] = mv
    if not events:
        raise ValueError("cachegrind 파일이 아닙니다(events: 줄이 없음)")
    for f in funcs.values():                       # 한 번도 안 불린 것({main})은 1번
        if not f["calls"]:
            f["calls"] = 1
    total = [0] * len(events)
    sm = meta.get("summary") or meta.get("totals") or ""
    if sm:
        total = [int(x) for x in sm.split()[:len(events)] if x.lstrip("-").isdigit()]
        total += [0] * (len(events) - len(total))
    if not any(total):
        total = [sum(f["self"][k] for f in funcs.values()) for k in range(len(events))]
    return {"meta": meta, "events": events, "total": total, "funcs": funcs}


def unit(ev):
    """이벤트 이름 → (보여 줄 이름, ms·KB 로 바꿀 곱)."""
    e = ev.lower()
    if e.startswith("time_(10ns)"):
        return "시간", 1e-5                        # 10ns → ms
    if e.startswith("time"):
        return "시간", 1e-3                        # Xdebug 2 — µs
    if e.startswith("memory"):
        return "메모리", 1 / 1024.0               # bytes → KB
    return ev, 1.0


def summary(path, top=400):
    """화면용 — 함수 목록(포함 비용 큰 순 top 개)과 부른 쪽·불린 쪽(각 12개)."""
    p = parse(path)
    ev, total = p["events"], p["total"]
    funcs = sorted(p["funcs"].values(), key=lambda f: -f["incl"][0])[:top]
    idx = {(f["file"], f["name"]): i for i, f in enumerate(funcs)}

    def rel(d):
        items = sorted(d.items(), key=lambda kv: -kv[1][1][0])[:12]
        return [{"i": idx.get(k, -1), "file": k[0], "name": k[1], "calls": v[0], "cost": v[1]} for k, v in items]
    out = []
    for f in funcs:
        out.append({"name": f["name"], "file": f["file"], "line": f["line"], "calls": f["calls"], "self": f["self"], "incl": f["incl"],
                    "internal": f["file"].startswith("php:internal"), "callers": rel(f["callers"]), "callees": rel(f["callees"])})
    return {"path": path, "cmd": p["meta"].get("cmd", ""), "creator": p["meta"].get("creator", ""), "events": [unit(e)[0] for e in ev],
            "scale": [unit(e)[1] for e in ev], "total": total, "funcs": out, "count": len(p["funcs"]),
            "size": os.path.getsize(path), "mtime": int(os.path.getmtime(path))}


def find(dirs, limit=60):
    """프로파일 파일 목록(새것부터) — 폴더들 바로 아래의 cachegrind.out.*"""
    out = []
    for d in dirs:
        try:
            names = os.listdir(d)
        except OSError:
            continue
        for n in names:
            p = os.path.join(d, n)
            if PROF_RE.match(n) and os.path.isfile(p):
                st = os.stat(p)
                out.append({"path": p, "name": n, "dir": d, "size": st.st_size, "mtime": int(st.st_mtime)})
    out.sort(key=lambda x: -x["mtime"])
    return out[:limit]


def profile_cmd(php_info, outdir, path, args=""):
    """이 파일을 Xdebug profile 모드로 — 터미널에서 돌릴 명령."""
    if '"' in path or "\n" in path or '"' in outdir:
        raise ValueError("파일 이름이 이상합니다")
    v = php_info or {}
    if not v.get("loaded") and not v.get("dll"):
        raise ValueError("Xdebug 가 없습니다 — 작업대 디버거(F5)를 한 번 켜면 받을지 묻습니다")
    ext = "" if v.get("loaded") else '-d zend_extension="%s" ' % v.get("dll", "")
    os.makedirs(outdir, exist_ok=True)
    args = str(args or "").replace("\n", " ").strip()
    return ('php %s-d xdebug.mode=profile -d xdebug.start_with_request=yes -d xdebug.output_dir="%s" '
            '-d xdebug.profiler_output_name=cachegrind.out.%%t.%%p -d xdebug.use_compression=0 "%s"%s'
            % (ext, outdir.replace("\\", "/"), path, (" " + args) if args else ""))


def stamp(ts):
    return time.strftime("%m-%d %H:%M:%S", time.localtime(ts))
