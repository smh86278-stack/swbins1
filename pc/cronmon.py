"""작업대 cron 모니터 (12-15 4차 ⑫) — crontab 줄마다 마지막으로 돈 때·빠진 듯한 실행·로그의 오류를 본다. 읽기만 한다.

이 PC 폴더: 안에 있는 crontab 파일(crontab·*.cron·*.crontab·cron.d/*). 원격(SSH) 폴더: 서버의 crontab -l · /etc/crontab · /etc/cron.d.
cron 은 돈 기록을 사람이 볼 수 있게 남기지 않으므로 명령이 쓰는 로그(>> 파일 · tee)가 바뀐 때로 짐작한다 — 로그가 없는 줄은 「모름」.
"""
import os
import posixpath
import re
import shlex
import time
from datetime import datetime, timedelta, timezone

ALIAS = {"@yearly": "0 0 1 1 *", "@annually": "0 0 1 1 *", "@monthly": "0 0 1 * *", "@weekly": "0 0 * * 0", "@daily": "0 0 * * *", "@midnight": "0 0 * * *", "@hourly": "0 * * * *"}
MON = {n: i + 1 for i, n in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
DOW = {n: i for i, n in enumerate("sun mon tue wed thu fri sat".split())}
RANGE = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))
ERR = re.compile(r"\b(fatal error|parse error|uncaught|exception|error|failed|segfault|permission denied|command not found|no such file)\b|오류|실패", re.I)
NOERR = re.compile(r"\b(0|no) (errors?|failed)\b|\b(errors?|failed)\s*[:=]\s*0\b", re.I)
SKIP = {".git", "node_modules", "vendor", ".idea", "storage"}
MAX = 120


def field(s, i):
    lo, hi = RANGE[i]
    names = MON if i == 3 else DOW if i == 4 else {}
    num = lambda x: names[x.lower()] if x.lower() in names else int(x)  # noqa: E731
    out = set()
    for part in s.split(","):
        body, _, step = part.partition("/")
        st = int(step) if step else 1
        if body in ("*", "?"):
            a, b = lo, hi
        elif "-" in body:
            a, b = map(num, body.split("-", 1))
        else:
            a = num(body)
            b = hi if step else a
        if not (lo <= a <= b <= hi and st > 0):
            raise ValueError("cron 칸이 이상합니다: %s" % s)
        out.update(range(a, b + 1, st))
    if i == 4 and 7 in out:
        out = (out - {7}) | {0}
    return out


def parse_expr(s):
    f = ALIAS.get(s.strip().lower(), s).split()
    if len(f) != 5:
        raise ValueError("cron 은 다섯 칸입니다")
    return [field(x, i) for i, x in enumerate(f)] + [f[2].startswith("*") or f[4].startswith("*")]


def _day(e, d):
    dom, dow = d.day in e[2], (d.weekday() + 1) % 7 in e[4]
    return d.month in e[3] and ((dom and dow) if e[5] else (dom or dow))


def around(e, now, step):
    """now 보다 앞(step=-1)/뒤(step=1) 의 가장 가까운 실행 시각 · 4년 안에 없으면 None."""
    t = now.replace(second=0, microsecond=0)
    if step > 0:
        t += timedelta(minutes=1)
    hs, ms = sorted(e[1], reverse=step < 0), sorted(e[0], reverse=step < 0)
    for k in range(0, 366 * 4 + 2):
        d = t + timedelta(days=k * step)
        if not _day(e, d):
            continue
        for h in hs:
            for m in ms:
                x = d.replace(hour=h, minute=m)
                if (x <= t) if step < 0 else (x >= t):
                    return x
    return None


def runs_between(e, a, b, cap=100):
    n, t = 0, b
    while n < cap:
        t = around(e, t, -1)
        if not t or t <= a:
            break
        n, t = n + 1, t - timedelta(minutes=1)
    return n


def parse(text, system=False):
    """crontab 글 → [{expr, cmd, user, env, line, note}]. 앞줄 주석은 설명으로."""
    out, env, note = [], {}, ""
    for i, raw in enumerate(text.splitlines()):
        l = raw.strip()
        if not l:
            note = ""
            continue
        if l.startswith("#"):
            note = l.lstrip("# ").strip()[:120]
            continue
        m = re.match(r"^([A-Za-z_]\w*)\s*=\s*(.*)$", l)
        if m:
            env[m.group(1)] = m.group(2).strip().strip("\"'")
            continue
        n = 1 if l.startswith("@") else 5
        f = l.split(None, n + (1 if system else 0))
        if len(f) <= n + (1 if system else 0):
            continue
        out.append({"expr": " ".join(f[:n]), "cmd": f[-1], "user": f[n] if system else "", "env": dict(env), "line": i + 1, "note": note})
        note = ""
    return out


def log_of(job, at, home=""):
    """명령이 쓰는 로그 파일 — 그때(at) 날짜로 이름을 채움. 알 수 없으면 ""."""
    cmd = job["cmd"].replace("\\%", "%")
    env = dict(job["env"])
    if home:
        env.setdefault("HOME", home)

    def date(m):
        return at.strftime(m.group(1)) if re.fullmatch(r"[%YmdHMyj_.\-]*", m.group(1)) else m.group(0)
    cmd = re.sub(r"\$\(\s*date\s+[\"']?\+([^\"')]*)[\"']?\s*\)", date, cmd)
    cmd = re.sub(r"`\s*date\s+[\"']?\+([^\"'`]*)[\"']?\s*`", date, cmd)
    cmd = re.sub(r"\$\{?([A-Za-z_]\w*)\}?", lambda m: env.get(m.group(1), m.group(0)), cmd)
    cand = re.findall(r"(?<![0-9&>])(?:1|&)?>>?\s*(\"[^\"]+\"|'[^']+'|[^\s;|&<>()\"']+)", cmd) + re.findall(r"\|\s*tee\s+(?:-a\s+)?(\"[^\"]+\"|[^\s;|&]+)", cmd) \
        + re.findall(r"2>>?\s*(\"[^\"]+\"|[^\s;|&<>]+)", cmd)
    for c in cand:
        c = c.strip("\"'")
        if c in ("/dev/null", "NUL", "nul") or re.search(r"[$`*?]", c):
            continue
        if c.startswith("~/") and home:
            c = home.rstrip("/") + c[1:]
        if not (c.startswith("/") or re.match(r"^[A-Za-z]:[\\/]", c)):
            cd = re.match(r"\s*cd\s+(\"[^\"]+\"|'[^']+'|[^\s;&|]+)\s*(?:&&|;)", cmd)
            c = posixpath.join(cd.group(1).strip("\"'") if cd else home, c)
        return c
    return ""


def title(cmd):
    m = re.search(r"([\w./\\:-]*\.(?:php|sh|py|js|pl|rb))(?:\s+([\w:./-]+))?", cmd)
    if m:
        n = re.split(r"[\\/]", m.group(1))[-1]
        return n + (" " + m.group(2) if m.group(2) else "")
    m = re.search(r"\bartisan\s+([\w:-]+)", cmd)
    return "artisan " + m.group(1) if m else cmd[:60]


def script(cmd):
    m = re.search(r"[\w./\\:-]+\.(?:php|sh|py|js)\b|[\w./\\:-]*\bartisan\b", cmd)
    return m.group(0).replace("\\", "/") if m else ""


def judge(job, now, off, stat):
    """한 줄 판정 — stat(경로) → (바뀐 시각 초, 크기, 끝부분 글) 또는 None."""
    r = {"expr": job["expr"], "cmd": job["cmd"][:1000], "user": job["user"], "line": job["line"], "note": job["note"], "src": job.get("src", ""), "name": title(job["cmd"]), "script": job.get("script", ""),
         "log": "", "last": 0, "prev": 0, "next": 0, "missed": 0, "errs": [], "state": "unknown", "why": ""}
    if job["expr"].lower() == "@reboot":
        return dict(r, state="boot", why="서버가 켜질 때만 돕니다")
    try:
        e = parse_expr(job["expr"])
    except (ValueError, KeyError) as x:
        return dict(r, state="bad", why=str(x))
    prev, nxt = around(e, now, -1), around(e, now, 1)
    ep = lambda d: int((d - timedelta(seconds=off)).replace(tzinfo=timezone.utc).timestamp()) if d else 0  # noqa: E731
    r.update(prev=ep(prev), next=ep(nxt))
    if not prev:
        return dict(r, why="지난 4년 안에 돌 때가 없었습니다")
    r["log"] = log_of(job, prev, job.get("home", ""))
    if not r["log"]:
        return dict(r, why="명령이 로그를 남기지 않아 돌았는지 알 수 없습니다(끝에 >> 로그파일 2>&1)")
    s = stat(r["log"])
    if not s:
        return dict(r, state="nolog", why="로그 파일이 없습니다 — 한 번도 안 돌았거나 이 자리에서 볼 수 없는 경로")
    r["last"] = int(s[0])
    lines = [l for l in s[2].splitlines() if l.strip()]
    r["tail"] = [l[:300] for l in lines[-5:]]
    r["errs"] = [l.strip()[:300] for l in lines[-60:] if ERR.search(l) and not NOERR.search(l)][-5:]
    if r["last"] >= r["prev"] - 60:
        return dict(r, state="err" if r["errs"] else "ok", why="로그 끝에 오류로 보이는 줄이 있습니다" if r["errs"] else "")
    if ep(now) - r["prev"] < 180:
        return dict(r, state="wait", why="방금 돌 차례 — 아직 로그가 안 바뀜")
    last = datetime.fromtimestamp(r["last"], timezone.utc).replace(tzinfo=None) + timedelta(seconds=off)
    r["missed"] = runs_between(e, last, now)
    return dict(r, state="late", why="로그가 %d번의 차례 동안 안 바뀌었습니다%s — 안 돌았거나 아무것도 안 적는 일" % (r["missed"], "(넘게)" if r["missed"] >= 100 else ""))


# ------------------------------------------------------ 이 PC 폴더
def find_files(root):
    out = []
    for d, ds, fs in os.walk(root):
        rel = os.path.relpath(d, root)
        depth = 0 if rel == "." else rel.count(os.sep) + 1
        ds[:] = [x for x in ds if x not in SKIP and depth < 5]
        for f in fs:
            if re.search(r"^crontab(\.\w+)?$|\.(cron|crontab)$", f, re.I) or (os.path.basename(d) == "cron.d" and not f.startswith(".")):
                p = os.path.join(d, f)
                if os.path.getsize(p) < 300000 and not f.endswith((".php", ".py", ".js", ".md")):
                    out.append(os.path.relpath(p, root).replace("\\", "/"))
        if len(out) >= 30:
            break
    return sorted(out)


def _read(p):
    with open(p, "rb") as f:
        b = f.read(300000)
    try:
        return b.decode("utf-8-sig")
    except UnicodeDecodeError:
        return b.decode("cp949", "replace")


def _sys(text, name):
    """사용자 칸이 있는 모양인가 — cron.d 와 /etc/crontab 꼴."""
    if "cron.d/" in name:
        return True
    js = parse(text)
    return bool(js) and all(re.match(r"^(root|www-data|apache|nginx|nobody|ubuntu|ec2-user)\s", j["cmd"]) for j in js)


def local(root, now=None):
    jobs, files = [], find_files(root)
    for f in files:
        t = _read(os.path.join(root, f))
        for j in parse(t, _sys(t, f)):
            jobs.append(dict(j, src=f, home=root.replace("\\", "/"), script=_in_root(root, script(j["cmd"]))))

    def stat(p):
        try:
            s = os.stat(p)
            with open(p, "rb") as f:
                f.seek(max(0, s.st_size - 20000))
                return s.st_mtime, s.st_size, f.read(20000).decode("utf-8", "replace")
        except OSError:
            return None
    n = now or datetime.now()
    off = int(n.astimezone().utcoffset().total_seconds())
    return {"jobs": [judge(j, n, off, stat) for j in jobs[:MAX]], "files": files, "more": len(jobs) > MAX, "where": "이 PC"}


def _in_root(root, p):
    """명령 속 스크립트가 이 폴더의 어느 파일인지(뒤에서부터 맞춰 봄)."""
    parts = [x for x in p.split("/") if x not in ("", ".")]
    if ".." in parts:
        return ""
    for i in range(len(parts)):
        rel = "/".join(parts[i:])
        if ":" not in rel and os.path.isfile(os.path.join(root, rel)):
            return rel
    return ""


# ------------------------------------------------------ 원격(SSH) — 읽기 명령만
SEP = "@@dnc@@"


def remote(sp, run):
    """run(명령) → 출력 글. 서버 시각·시간대 기준으로 판정한다."""
    o = run("date '+%%s %%z'; echo \"$HOME\"; echo %s; crontab -l 2>/dev/null; echo %s; for f in /etc/crontab /etc/cron.d/*; do [ -r \"$f\" ] && [ -f \"$f\" ] && echo \"%s$f\" && cat \"$f\" && echo; done; true" % (SEP, SEP + "sys", SEP + "f:"))
    head, _, rest = o.partition(SEP + "\n")
    mine, _, sys_ = rest.partition(SEP + "sys\n")
    h = head.strip().splitlines()
    ts, z = h[0].split()
    off = (int(z[1:3]) * 3600 + int(z[3:5]) * 60) * (-1 if z[0] == "-" else 1)
    home = h[1] if len(h) > 1 else ""
    now = datetime.fromtimestamp(int(ts), timezone.utc).replace(tzinfo=None) + timedelta(seconds=off)
    jobs = [dict(j, src="crontab -l", home=home) for j in parse(mine)]
    files = ["crontab -l"]
    for b in sys_.split(SEP + "f:")[1:]:
        n, _, t = b.partition("\n")
        files.append(n)
        jobs += [dict(j, src=n, home="/root" if j["user"] == "root" else "") for j in parse(t, True)]
    jobs = jobs[:MAX]
    want = []
    for j in jobs:
        try:
            p = around(parse_expr(j["expr"]), now, -1)
            l = log_of(j, p, j["home"]) if p else ""
        except (ValueError, KeyError):
            l = ""
        if l.startswith("/") and "\n" not in l and l not in want:
            want.append(l)
    st = {}
    for i in range(0, len(want), 20):
        part = want[i:i + 20]
        o = run("; ".join("echo '%s'%d; stat -c '%%Y %%s' -- %s 2>/dev/null && tail -c 20000 -- %s 2>/dev/null; echo" % (SEP, k, shlex.quote(p), shlex.quote(p)) for k, p in enumerate(part)) + "; true")
        for b in o.split(SEP)[1:]:
            k, _, t = b.partition("\n")
            m = re.match(r"(\d+) (\d+)\n?", t)
            if k.strip().isdigit() and m:
                st[part[int(k)]] = (int(m.group(1)), int(m.group(2)), t[m.end():])
    return {"jobs": [judge(j, now, off, st.get) for j in jobs], "files": files, "more": False, "where": "서버 " + sp.get("host", "") + " · 서버 시각 " + now.strftime("%m-%d %H:%M") + " (" + z + ")"}


# ------------------------------------------------------ 큐 — 열린 DB 의 흔한 큐 표
def queue(query, names):
    """query(sql) → rows. 라라벨 jobs/failed_jobs · 심포니 messenger_messages."""
    low, out, now = {n.lower(): n for n in names}, [], int(time.time())
    ok = lambda n: n if re.fullmatch(r"\w+", n) else None  # noqa: E731
    for l, n in low.items():
        if not ok(n):
            continue
        try:
            if l.endswith("failed_jobs"):
                rows = query("SELECT COUNT(*), MAX(failed_at) FROM %s" % n)
                last = query("SELECT queue, failed_at, SUBSTR(exception, 1, 300) FROM %s ORDER BY id DESC LIMIT 5" % n)
                out.append({"table": n, "kind": "failed", "count": int(rows[0][0]), "last": str(rows[0][1] or ""), "rows": [[str(c or "") for c in r] for r in last]})
            elif l == "jobs" or l.endswith("_jobs") and l != "job_batches":
                rows = query("SELECT queue, COUNT(*), SUM(CASE WHEN reserved_at IS NULL THEN 0 ELSE 1 END), MIN(available_at), MAX(attempts) FROM %s GROUP BY queue ORDER BY 2 DESC LIMIT 50" % n)
                out.append({"table": n, "kind": "jobs", "queues": [{"name": str(r[0]), "count": int(r[1]), "busy": int(r[2] or 0), "wait": max(0, now - int(r[3] or now)), "tries": int(r[4] or 0)} for r in rows]})
            elif l == "messenger_messages":
                rows = query("SELECT queue_name, COUNT(*), SUM(CASE WHEN delivered_at IS NULL THEN 0 ELSE 1 END), MIN(available_at) FROM %s GROUP BY queue_name LIMIT 50" % n)
                out.append({"table": n, "kind": "jobs", "queues": [{"name": str(r[0]), "count": int(r[1]), "busy": int(r[2] or 0), "wait": 0, "tries": 0, "since": str(r[3] or "")} for r in rows]})
        except Exception as e:  # noqa: BLE001 — 이름만 같고 모양이 다른 표
            out.append({"table": n, "kind": "skip", "why": str(e)[:200]})
    return out
