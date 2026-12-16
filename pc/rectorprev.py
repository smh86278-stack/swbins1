"""작업대 Rector 미리 보기 (12-15 4차 ⑭) — rector process --dry-run 의 파일별 diff 를 보고, 고른 파일만 진짜로 적용한다.

도구는 작업 폴더 vendor/bin → PATH → rector.phar 순(스스로 받지 않음). 규칙은 그 폴더의 rector.php 그대로.
"""
import json
import os
import shutil
import subprocess
import threading
import time

import stancheck

CONF = ("rector.php", "rector.php.dist")
SAMPLE = """<?php

declare(strict_types=1);

use Rector\\Config\\RectorConfig;

// 무엇을 고칠지 여기서 정합니다 — https://getrector.com/documentation
return RectorConfig::configure()
    ->withPaths([%s])
    ->withSkip([%s])                     // 남의 코드는 건드리지 않기
    // ->withPhpSets()                  // composer.json 의 PHP 판에 맞춰 문법 올리기
    ->withPreparedSets(deadCode: true);
"""


def find(root):
    php = shutil.which("php")
    vb = os.path.join(root, "vendor", "bin", "rector")
    if os.path.isfile(vb) and php:
        return [php, vb], "vendor/bin/rector"
    c = shutil.which("rector")
    if c:
        return [c], "rector"
    if os.path.isfile(os.path.join(root, "rector.phar")) and php:
        return [php, os.path.join(root, "rector.phar")], "php rector.phar"
    return None, "rector 를 찾지 못했습니다 — composer require --dev rector/rector"


def conf(root):
    return next((c for c in CONF if os.path.isfile(os.path.join(root, c))), "")


def make_conf(root):
    p = os.path.join(root, "rector.php")
    if not os.path.exists(p):
        ds = [d for d in ("src", "app", "lib") if os.path.isdir(os.path.join(root, d))]
        with open(p, "w", encoding="utf-8", newline="\n") as f:
            skip = ", ".join("__DIR__ . '/%s'" % d for d in stancheck.SKIP if os.path.isdir(os.path.join(root, d)))
            f.write(SAMPLE % (", ".join("__DIR__ . '/%s'" % d for d in ds) if ds else "__DIR__", skip))
    return "rector.php"


def fatal(text):
    """설정이 틀리면 {"fatal_errors": [...]} 만 나온다 → 사람이 읽을 글."""
    d = stancheck._json_out(text)
    e = d.get("fatal_errors") if isinstance(d, dict) else None
    return "rector 가 돌지 못했습니다: " + " / ".join(str(x) for x in e)[:1200] if e else ""


def parse(text, root):
    """--output-format=json → {files: [{path, diff, rules}], errors: [글]} 또는 None."""
    d = stancheck._json_out(text)
    if not isinstance(d, dict) or not ("totals" in d or "file_diffs" in d):
        return None
    fs = []
    for x in d.get("file_diffs") or []:
        if isinstance(x, dict) and x.get("file"):
            fs.append({"path": stancheck.rel(root, x["file"]), "diff": str(x.get("diff") or "")[:200000],
                       "rules": [str(r).split("\\")[-1] for r in x.get("applied_rectors") or []]})
    errs = []
    for e in d.get("errors") or []:
        errs.append("%s%s — %s" % (stancheck.rel(root, e.get("file")) if e.get("file") else "", ":%s" % e["line"] if e.get("line") else "", e.get("message") or "") if isinstance(e, dict) else str(e))
    return {"files": sorted(fs, key=lambda x: x["path"])[:500], "errors": [x[:500] for x in errs][:50]}


class Rector:
    def __init__(self, log):
        self.log, self.lock, self.st = log, threading.Lock(), {}

    def view(self, root):
        with self.lock:
            s = dict(self.st.get(root) or {})
        b, how = find(root)
        return {"found": how if b else "", "why": "" if b else how, "conf": conf(root), "running": s.get("running", ""), "t": s.get("t", 0), "err": s.get("err", ""),
                "files": s.get("files") or [], "errors": s.get("errors") or [], "done": s.get("done", 0), "applied": s.get("applied", 0)}

    def start(self, root, paths, apply_=False):
        b, how = find(root)
        if not b:
            raise ValueError(how)
        if not conf(root):
            raise ValueError("rector.php 가 없습니다 — 「설정 견본」을 먼저 만드세요")
        paths = stancheck.safe_paths(root, paths)
        if apply_ and not paths:
            raise ValueError("적용할 파일을 고르세요")
        with self.lock:
            s = self.st.setdefault(root, {})
            if s.get("running"):
                raise ValueError("이미 돌고 있습니다")
            s.update(running="apply" if apply_ else "dry", t=time.time(), err="")
        cmd = b + ["process"] + paths + ["--output-format=json", "--no-progress-bar", "--no-interaction", "--no-ansi"] + ([] if apply_ else ["--dry-run"])
        threading.Thread(target=self._go, args=(root, cmd, paths, apply_), daemon=True).start()
        return self.view(root)

    def _go(self, root, cmd, paths, apply_):
        so, se, code = stancheck._run(cmd, root)
        r = parse(so or "", root)
        ko = stancheck.Korean(root)
        for f in (r or {}).get("files") or []:
            f["diff"] = ko.diff(f["path"], f["diff"])
        with self.lock:
            s = self.st[root]
            s.update(running="", done=time.time())
            if r is None:
                s["err"] = (fatal(so) or fatal(se) or se or (so or "")[-1500:] or "결과를 읽지 못했습니다(끝낸 코드 %s)" % code)
            elif apply_:
                s.update(applied=len(r["files"]), errors=r["errors"], files=[f for f in s.get("files") or [] if f["path"] not in set(paths)])
            else:
                s.update(files=r["files"], errors=r["errors"], applied=0)
        self.log("[작업대] rector %s %s" % ("적용" if apply_ else "미리 보기", "안 됨" if r is None else "파일 %d개" % len(r["files"])))
