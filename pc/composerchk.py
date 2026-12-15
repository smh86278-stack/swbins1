"""작업대 Composer 점검 — 보안 권고(composer audit) · 오래된 패키지(composer outdated) (12-15, Composer 2.4+ 의 명령 그대로).

composer 는 PATH 의 composer(윈도는 composer.bat) → 작업 폴더의 composer.phar(+php) 순으로 찾는다. 없으면 설치 안내만(스스로 받지 않음).
「올리기」는 화면이 터미널에서 돌린다(명령만 만들어 준다).
"""
import json
import os
import re
import shutil
import subprocess

NOWIN = 0x08000000 if os.name == "nt" else 0
TIMEOUT = 180
PKG_RE = re.compile(r"^[a-z0-9]([_.-]?[a-z0-9]+)*/[a-z0-9](([_.]|-{1,2})?[a-z0-9]+)*$")


def find(root):
    """→ (명령 앞부분 리스트, 화면에 쓸 글) 또는 (None, 이유)."""
    c = shutil.which("composer")
    if c:
        return [c], "composer"
    phar = os.path.join(root, "composer.phar")
    php = shutil.which("php")
    if os.path.isfile(phar) and php:
        return [php, phar], "php composer.phar"
    return None, "composer 를 찾지 못했습니다 — getcomposer.org 에서 설치하거나 작업 폴더에 composer.phar 를 두세요"


def _json_out(text):
    """앞에 경고 줄이 붙어도 첫 { 부터 JSON 으로 읽는다."""
    i = str(text or "").find("{")
    if i < 0:
        return None
    try:
        return json.loads(text[i:])
    except ValueError:
        try:
            return json.JSONDecoder().raw_decode(text[i:])[0]
        except ValueError:
            return None


def parse_audit(text):
    """composer audit --format=json → {advisories:[{package, title, cve, link, affected, severity, reported}], abandoned:[{package, replacement}]}"""
    d = _json_out(text)
    if not isinstance(d, dict):
        return None
    adv = []
    src = d.get("advisories") or {}
    if isinstance(src, dict):
        for pkg, lst in src.items():
            items = lst.values() if isinstance(lst, dict) else lst if isinstance(lst, list) else []
            for a in items:
                if not isinstance(a, dict):
                    continue
                adv.append({"package": a.get("packageName") or pkg, "title": str(a.get("title") or "")[:300], "cve": a.get("cve") or "",
                            "link": a.get("link") or "", "affected": a.get("affectedVersions") or "", "severity": a.get("severity") or "",
                            "reported": str(a.get("reportedAt") or "")[:10], "id": a.get("advisoryId") or ""})
    order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    adv.sort(key=lambda a: (order.get(str(a["severity"]).lower(), 4), a["package"]))
    ab = []
    for pkg, rep in (d.get("abandoned") or {}).items() if isinstance(d.get("abandoned"), dict) else []:
        ab.append({"package": pkg, "replacement": rep if isinstance(rep, str) else ""})
    return {"advisories": adv, "abandoned": ab}


def parse_outdated(text):
    """composer outdated --direct --format=json → [{name, version, latest, status, description, abandoned}] (최신인 것은 뺀다)."""
    d = _json_out(text)
    if not isinstance(d, dict):
        return None
    out = []
    for p in d.get("installed") or []:
        if not isinstance(p, dict) or p.get("latest-status") == "up-to-date":
            continue
        out.append({"name": p.get("name") or "", "version": p.get("version") or "", "latest": p.get("latest") or "",
                    "status": p.get("latest-status") or "", "description": str(p.get("description") or "")[:200],
                    "abandoned": p.get("abandoned") or False})
    out.sort(key=lambda p: (p["status"] != "semver-safe-update", p["name"]))
    return out


def upgrade_cmd(base, pkg, latest, safe):
    """올리기 명령 — 같은 큰 판이면 update, 큰 판이 바뀌면 require pkg:^큰.작은."""
    if not PKG_RE.match(str(pkg or "")):
        raise ValueError("패키지 이름이 이상합니다")
    head = base
    if safe:
        return "%s update %s --with-dependencies" % (head, pkg)
    m = re.match(r"v?(\d+)\.(\d+)", str(latest or ""))
    if not m:
        raise ValueError("새 판 번호를 읽지 못했습니다: %s" % latest)
    return "%s require %s:^%s.%s --with-all-dependencies" % (head, pkg, m.group(1), m.group(2))


def _run(cmd, root):
    env = dict(os.environ, COMPOSER_NO_INTERACTION="1", COMPOSER_NO_AUDIT="1")
    try:
        r = subprocess.run(cmd, cwd=root, capture_output=True, timeout=TIMEOUT, env=env, creationflags=NOWIN)
    except subprocess.TimeoutExpired:
        return None, "%d초를 넘겨 끊었습니다(packagist 에 닿지 못하는 듯)" % TIMEOUT
    except OSError as e:
        return None, str(e)
    dec = lambda b: b.decode("utf-8", "replace")
    return dec(r.stdout), dec(r.stderr).strip()[-600:]


def check(root):
    """→ {tool, advisories, abandoned, outdated, locked, errors[]}"""
    if not os.path.isfile(os.path.join(root, "composer.json")):
        raise ValueError("이 작업 폴더 맨 위에 composer.json 이 없습니다")
    base, how = find(root)
    if not base:
        raise ValueError(how)
    out = {"tool": how, "advisories": [], "abandoned": [], "outdated": [], "errors": [],
           "locked": os.path.isfile(os.path.join(root, "composer.lock")),
           "installed": os.path.isfile(os.path.join(root, "vendor", "composer", "installed.json"))}
    if out["locked"]:
        so, se = _run(base + ["audit", "--format=json", "--no-ansi", "--locked"], root)
        a = parse_audit(so) if so is not None else None
        if a is None:
            out["errors"].append("보안 점검(audit)을 읽지 못했습니다: %s" % (se or "출력 없음"))
        else:
            out.update(a)
    else:
        out["errors"].append("composer.lock 이 없어 보안 점검을 건너뛰었습니다 — composer install 뒤에 다시")
    so, se = _run(base + ["outdated", "--direct", "--format=json", "--no-ansi"] + ([] if out["installed"] else ["--locked"]), root)
    o = parse_outdated(so) if so is not None else None
    if o is None:
        out["errors"].append("오래된 패키지(outdated)를 읽지 못했습니다: %s" % (se or "출력 없음"))
    else:
        out["outdated"] = o
    for p in out["outdated"]:
        p["cmd"] = upgrade_cmd(how, p["name"], p["latest"], p["status"] == "semver-safe-update")
    return out
