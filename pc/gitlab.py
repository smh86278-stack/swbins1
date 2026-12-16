# -*- coding: utf-8 -*-
"""GitLab MR (12-16) — glab 없이 REST API 로. gh 가 주는 모양으로 바꿔 PR 지켜보기·되돌려 맡기기(dnc_more·prback)를 그대로 쓴다.

· 토큰은 서버 주소마다 하나, 메신저 화면의 입력 창으로만 받고 감춰서(윈도 DPAPI · 맥 키체인) 이 PC 에만 둔다. 화면에는 있는지 없는지만.
· 읽기만 한다 — read_api 권한 토큰이면 된다. MR 을 합치거나 글을 쓰지 않는다.
· 다른 서버로 넘어가는 응답(작업 로그를 저장소로 돌리는 것)에는 토큰을 붙이지 않는다.
"""
import json
import os
import re
import subprocess
import threading
import urllib.error
import urllib.parse
import urllib.request

IS_WIN = os.name == "nt"
NOWIN = 0x08000000 if IS_WIN else 0
MR_RE = re.compile(r"^(https?://[^/\s@]+)/([\w.\-~/]+?)/-/merge_requests/(\d{1,8})(?:[/?#].*)?$")
CI = {"failed": "FAILURE", "canceled": "CANCELLED", "success": "SUCCESS", "skipped": "SUCCESS", "manual": "SUCCESS"}


def parse(ref):
    """MR 주소 → (서버, 프로젝트 경로, 번호) 또는 None."""
    m = MR_RE.match(str(ref or "").strip())
    return (m.group(1).lower(), m.group(2), int(m.group(3))) if m else None


class Keys:
    def __init__(self, path, protect, unprotect):
        self.path, self.protect, self.unprotect, self.lock = path, protect, unprotect, threading.Lock()

    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                v = json.load(f)
            return v if isinstance(v, dict) else {}
        except (OSError, ValueError):
            return {}

    def has(self, base):
        return base.lower() in self._load()

    def get(self, base):
        v = self._load().get(base.lower())
        return self.unprotect(v) if v else ""

    def put(self, base, token):
        with self.lock:
            d = self._load()
            if token:
                d[base.lower()] = self.protect(token, "gitlab-" + re.sub(r"\W+", "-", base.lower()))
            else:
                d.pop(base.lower(), None)
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(d, f)
            os.replace(self.path + ".tmp", self.path)


KEYS = None                                                # chat.py 가 켜질 때 넣는다


class _Redir(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        r = super().redirect_request(req, fp, code, msg, headers, newurl)
        if r and urllib.parse.urlsplit(newurl)[:2] != urllib.parse.urlsplit(req.full_url)[:2]:
            for k in list(r.headers):
                if k.lower() == "private-token":
                    r.remove_header(k)
        return r


def call(base, path, token=None, raw=False, limit=8 * 1024 * 1024, timeout=30):
    tok = token if token is not None else KEYS.get(base) if KEYS else ""
    req = urllib.request.Request(base + "/api/v4/" + path, headers=dict({"Accept": "*/*"}, **({"PRIVATE-TOKEN": tok} if tok else {})))
    try:
        with urllib.request.build_opener(_Redir).open(req, timeout=timeout) as r:
            b = r.read() if not raw else r.read(limit)
    except urllib.error.HTTPError as e:
        raise RuntimeError({401: "GitLab 토큰이 없거나 만료됐습니다 — 작업대 「GitLab MR」 에서 넣어 주세요", 403: "이 토큰으로는 볼 수 없습니다(read_api 권한 필요)", 404: "찾을 수 없습니다 — 주소나 권한을 확인해 주세요"}.get(e.code, "GitLab 응답 %d" % e.code))
    except (urllib.error.URLError, OSError) as e:
        raise RuntimeError("GitLab 에 잇지 못했습니다: %s" % getattr(e, "reason", e))
    if raw:
        return b.decode("utf-8", "replace")
    try:
        return json.loads(b.decode("utf-8"))
    except ValueError:
        raise RuntimeError("GitLab 답이 아닙니다 — 주소가 맞나요? (%s)" % base)


def pages(base, path, n=5):
    out = []
    for i in range(1, n + 1):
        v = call(base, path + ("&" if "?" in path else "?") + "per_page=100&page=%d" % i)
        out += v
        if len(v) < 100:
            break
    return out


def pid(p):
    return "projects/" + urllib.parse.quote(p, safe="")


def raw(ref):
    """→ gh pr view --json 과 같은 모양(+ lines: 코드 줄에 단 말). 프로젝트 사람(Developer 이상)이 아니면 authorAssociation 을 비운다."""
    base, proj, no = parse(ref)
    at = "%s/merge_requests/%d" % (pid(proj), no)
    mr = call(base, at)
    checks, pl = [], mr.get("head_pipeline") or {}
    if pl.get("id"):
        pj = "projects/%d" % int(pl.get("project_id") or mr.get("source_project_id") or mr["project_id"])
        for j in pages(base, "%s/pipelines/%d/jobs" % (pj, int(pl["id"])), 3):
            st = str(j.get("status") or "")
            checks.append({"name": j.get("name"), "conclusion": "SUCCESS" if st == "failed" and j.get("allow_failure") else CI.get(st, "PENDING"), "detailsUrl": "gitlab-job:%s:%s" % (pj, j.get("id"))})
    try:
        good = {m["id"] for m in pages(base, pid(proj) + "/members/all") if int(m.get("access_level") or 0) >= 30}
    except RuntimeError:
        good = set()
    com, lines = [], []
    for n in pages(base, at + "/notes?sort=asc&order_by=created_at"):
        if n.get("system"):
            continue
        a = n.get("author") or {}
        x = {"id": n.get("id"), "body": n.get("body") or "", "createdAt": n.get("created_at") or "", "author": {"login": a.get("username") or "?"}, "authorAssociation": "MEMBER" if a.get("id") in good else ""}
        com.append(x)
        ps = n.get("position") or {}
        if ps and not n.get("resolved"):
            lines.append(dict(x, where="%s:%s" % (ps.get("new_path") or ps.get("old_path"), ps.get("new_line") or ps.get("old_line") or "?")))
    st = str(mr.get("state") or "")
    return {"state": {"opened": "OPEN", "merged": "MERGED", "closed": "CLOSED", "locked": "CLOSED"}.get(st, st.upper()), "url": mr.get("web_url"), "title": mr.get("title"), "headRefName": mr.get("source_branch"), "headRefOid": mr.get("sha"),
            "baseRefName": mr.get("target_branch"), "mergeable": "CONFLICTING" if mr.get("has_conflicts") else "MERGEABLE", "comments": com, "reviews": [], "statusCheckRollup": checks, "lines": lines}


def clean_log(s):
    """작업 로그 — 접는 표시·되돌아쓰기(\\r)·시각 앞머리를 떼고 gh 로그 자르기가 읽을 모양으로."""
    out = []
    for ln in s.splitlines():
        ln = re.sub(r"section_(?:start|end):\d+:[^\r\x1b]*\r?", "", ln)
        ln = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", ln).rstrip("\r").split("\r")[-1]
        ln = re.sub(r"^\d{4}-\d\d-\d\dT[\d:.]+Z \d\d[OE][+ ]?", "", ln)
        out.append("\t\t" + ln)
    return "\n".join(out)


def job_log(ref, url):
    """detailsUrl(gitlab-job:projects/<id>:<작업>) → 로그 글."""
    m = re.fullmatch(r"gitlab-job:(projects/\d+):(\d+)", str(url or ""))
    if not m:
        raise RuntimeError("로그 주소가 이상합니다")
    return clean_log(call(parse(ref)[0], "%s/jobs/%s/trace" % m.groups(), raw=True))


# ---------------------------------------------------------------- 작업 폴더 ↔ GitLab
def git(root, *a, timeout=60):
    r = subprocess.run(["git", "-C", root] + list(a), capture_output=True, timeout=timeout, creationflags=NOWIN, env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never"))
    return r.returncode, r.stdout.decode("utf-8", "replace").strip(), r.stderr.decode("utf-8", "replace").strip()


def remote(root):
    """→ {remote, base, proj} — origin(없으면 첫 원격). 주소에 든 아이디·비밀번호는 뗀다. ssh 주소면 base 는 https 로 짐작한다."""
    c, o, _e = git(root, "remote")
    if c or not o:
        raise ValueError("git 원격 저장소가 없습니다")
    n = "origin" if "origin" in o.split() else o.split()[0]
    u = git(root, "remote", "get-url", n)[1]
    m = re.match(r"^(https?)://(?:[^@/]*@)?([^/]+)/(.+?)(?:\.git)?/?$", u)
    s = re.match(r"^(?:ssh://)?(?:[^@/]+@)?([^/:]+)(?::\d+(?=/))?[:/](.+?)(?:\.git)?/?$", u)
    if m:
        base, proj = "%s://%s" % (m.group(1), m.group(2).lower()), m.group(3)
    elif s and "\\" not in u and not re.match(r"^[A-Za-z]:", u):
        base, proj = "https://" + s.group(1).lower(), s.group(2)
    else:
        raise ValueError("GitLab 원격 주소가 아닙니다")
    if re.search(r"(^|//)(www\.)?github\.com$", base):
        raise ValueError("GitHub 저장소입니다 — PR 은 메신저 대화의 「PR 지켜보기」 에서")
    return {"remote": n, "base": base, "proj": proj}


def mrs(root, base="", scope=""):
    """열린 MR → [{no, title, who, branch, to, ci, conflict, draft, url, at, mine}]"""
    r = remote(root)
    b = base or r["base"]
    me = {}
    try:
        me = call(b, "user")
    except RuntimeError as e:
        if "토큰" in str(e) or not KEYS or not KEYS.has(b):
            raise
    v = call(b, "%s/merge_requests?state=opened&order_by=updated_at&per_page=50%s" % (pid(r["proj"]), "&scope=created_by_me" if scope == "mine" else ""))
    return [{"no": m["iid"], "title": m.get("title"), "who": (m.get("author") or {}).get("name") or "?", "branch": m.get("source_branch"), "to": m.get("target_branch"), "conflict": bool(m.get("has_conflicts")),
             "draft": bool(m.get("draft") or m.get("work_in_progress")), "url": m.get("web_url"), "at": m.get("updated_at"), "mine": bool(me) and (m.get("author") or {}).get("id") == me.get("id")} for m in v]


def source(root, base, no):
    """같은 프로젝트 안의 MR 이면 「원격 브랜치」(고쳐서 그 MR 로 올릴 곳), 포크에서 온 것이면 ''."""
    r = remote(root)
    m = call(base or r["base"], "%s/merge_requests/%d" % (pid(r["proj"]), int(no)))
    b = str(m.get("source_branch") or "")
    return "%s %s" % (r["remote"], b) if m.get("source_project_id") == m.get("target_project_id") and re.fullmatch(r"[\w][\w./\-+#]*", b) else ""


def fetch(root, no):
    """MR 머리를 받아 온다 → 커밋. git 자격은 평소 쓰던 것으로(토큰을 git 에 넘기지 않는다)."""
    r = remote(root)
    ref = "refs/remotes/%s/mr-%d" % (r["remote"], int(no))
    c, _o, e = git(root, "fetch", "-q", r["remote"], "+refs/merge-requests/%d/head:%s" % (int(no), ref), timeout=180)
    if c:
        raise ValueError("MR 을 받아 오지 못했습니다: %s" % re.sub(r"//[^@/\s]*@", "//", e)[-300:])
    return git(root, "rev-parse", ref)[1]
