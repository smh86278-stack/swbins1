"""작업대 PHP 코드 정리 — 프로젝트에 깔린 Pint · PHP-CS-Fixer · phpcbf 를 그 프로젝트 규칙대로 (12-16).

편집기의 글을 임시 파일로 돌려 결과 글만 돌려준다 — 작업 폴더의 파일은 건드리지 않고(저장은 편집기가), CP949 파일도 UTF-8 로 넘겨 그대로 된다.
도구는 작업 폴더 vendor/bin 만 본다(스스로 받지 않음). 없으면 화면이 언어 서버의 정리로 넘어간다.
"""
import os
import re
import shutil
import subprocess
import tempfile

import stancheck

TOOLS = (("pint", "Pint", ("pint.json",)), ("php-cs-fixer", "PHP-CS-Fixer", (".php-cs-fixer.php", ".php-cs-fixer.dist.php", ".php_cs", ".php_cs.dist")),
         ("phpcbf", "phpcbf", (".phpcs.xml", "phpcs.xml", ".phpcs.xml.dist", "phpcs.xml.dist")))
TIMEOUT = 60


def find(root):
    """→ (이름, 보이는 이름, 실행 파일, 설정 파일) — 설정이 있는 것 먼저, 없으면 깔린 순서대로."""
    got = []
    for name, label, confs in TOOLS:
        p = os.path.join(root, "vendor", "bin", name)
        if os.path.isfile(p):
            c = next((os.path.join(root, x) for x in confs if os.path.isfile(os.path.join(root, x))), "")
            got.append((name, label, p, c))
    return next((g for g in got if g[3]), got[0] if got else None)


def _why(text):
    s = stancheck.decode(text).strip()
    m = re.search(r"(?:PHP )?(?:Parse|Syntax) error[^\n]*", s, re.I)
    return m.group(0)[:300] if m else re.sub(r"\s+", " ", s)[-300:]


def run(root, path, text):
    """→ {"tool": 이름, "text": 정리한 글} · 깔린 것이 없으면 {"tool": ""}."""
    g = find(root)
    php = shutil.which("php")
    if not g or not php:
        return {"tool": ""}
    name, label, exe, conf = g
    d = tempfile.mkdtemp(prefix="dnc-fmt-")
    try:
        f = os.path.join(d, os.path.basename(path) or "a.php")
        src = text.encode("utf-8")
        with open(f, "wb") as h:
            h.write(src)
        p = subprocess.run([php, "-l", f], capture_output=True, timeout=20, creationflags=stancheck.NOWIN)      # 문법이 틀리면 조용히 넘어가거나(pint) 엉뚱하게 고치는(phpcbf) 도구가 있다
        if p.returncode:
            raise ValueError("문법 오류가 있어 정리하지 못했습니다 — " + re.sub(r" in \S.*? on line", " · 줄", _why(p.stdout + p.stderr)))
        if name == "pint":
            cmd = [f] + (["--config=" + conf] if conf else []) + ["--quiet"]
        elif name == "php-cs-fixer":
            cmd = ["fix", f, "--using-cache=no", "--no-interaction", "--no-ansi", "--path-mode=override"] + (["--config=" + conf] if conf else ["--rules=@PSR12"])
        else:
            cmd = ["-q", "--no-colors", "--standard=" + (conf or "PSR12"), f]
        env = dict(os.environ, PHP_CS_FIXER_IGNORE_ENV="1", **stancheck.php_env(php))
        try:
            r = subprocess.run([php, exe] + cmd, cwd=root, capture_output=True, timeout=TIMEOUT, env=env, creationflags=stancheck.NOWIN)
        except subprocess.TimeoutExpired:
            raise ValueError("%s 가 %d초 안에 끝나지 않았습니다" % (label, TIMEOUT)) from None
        with open(f, "rb") as h:
            out = h.read()
        bad = r.returncode != 0 if name != "phpcbf" else r.returncode not in (0, 1, 2)
        if out == src and bad:
            raise ValueError("%s 가 돌지 못했습니다: %s" % (label, _why(r.stderr or r.stdout) or "출력 없음"))
        return {"tool": label, "text": out.decode("utf-8"), "same": out == src}
    finally:
        shutil.rmtree(d, ignore_errors=True)
