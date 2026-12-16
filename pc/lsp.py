# -*- coding: utf-8 -*-
"""D&C 작업대 ⓓ 코드 똑똑하게 — 언어 서버(LSP) 다리 (설계 IDE-DESIGN.md).

이 PC 에 깔린 언어 서버(pyright·intelephense 등)를 작업 폴더에서 띄우고, 작업대 화면과 WebSocket 으로 JSON-RPC 를 그대로 주고받는다.
화면이 자동 완성·정의로 가기·설명·인자 힌트·오류 밑줄을 그린다. 언어 서버는 같이 싣지 않는다(무료 도구를 「설치」 단추로 깔게).

보안: 띄우는 명령은 아래 SERVERS 에 적힌 것뿐(화면이 명령을 보낼 수 없다) · cwd 는 작업 폴더만 · WebSocket 은 chat.py 가
Host·Origin·토큰·작업대 켜짐을 다 본 뒤에만 넘긴다 · 한 번에 MAX_SESS 개까지 · 연결이 끊기면 언어 서버도 끈다.
"""
import glob
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import threading
import time
import zipfile

import term

IS_WIN = os.name == "nt"
_NOWIN = 0x08000000 if IS_WIN else 0
MAX_SESS = 6
MSG_MAX = 32 * 1024 * 1024               # 언어 서버가 보내는 한 통의 한도

# 회사 PC 는 npm 이 사내 저장소를 보게 돼 있기도 하다(밖에선 안 닿음) — 무료 공개 저장소에서 받는다
NPM_REG = "https://registry.npmjs.org"
# 언어 묶음 → 찾아볼 언어 서버(앞의 것부터). 모두 무료. install 은 「설치」 단추가 터미널에서 돌릴 명령.
SERVERS = {
    "python": [
        {"name": "pyright", "cmd": ["pyright-langserver", "--stdio"], "install": ["npm", "install", "-g", "pyright", "--registry", NPM_REG]},
        {"name": "basedpyright", "cmd": ["basedpyright-langserver", "--stdio"], "install": ["pip", "install", "basedpyright"]},
        {"name": "pylsp", "cmd": ["pylsp"], "install": ["pip", "install", "python-lsp-server"]},
        {"name": "jedi-language-server", "cmd": ["jedi-language-server"], "install": ["pip", "install", "jedi-language-server"]},
    ],
    "php": [
        {"name": "intelephense", "cmd": ["intelephense", "--stdio"], "install": ["npm", "install", "-g", "intelephense", "--registry", NPM_REG]},
        {"name": "phpactor", "cmd": ["phpactor", "language-server"], "install": None},
    ],
}
# JS·TS — vtsls 는 TypeScript(5.x)를 품고 있어 프로젝트에 TypeScript 가 없어도 되고, TS 7 로 올라간 PC 에서도 옛 tsconfig 를 읽는다
SERVERS["ts"] = [
    {"name": "vtsls", "cmd": ["vtsls", "--stdio"], "install": ["npm", "install", "-g", "@vtsls/language-server", "--registry", NPM_REG]},
    {"name": "typescript-language-server", "cmd": ["typescript-language-server", "--stdio"], "install": None},
]
# Vue — 서버를 따로 띄우지 않고 vtsls 에 Vue 플러그인을 물린다(템플릿 안의 이름도 TypeScript 가 본다). 그래서 둘 다 있어야 한다
VUE_PKG = "@vue/typescript-plugin"
SERVERS["vue"] = [{"name": "Vue", "cmd": ["vtsls"], "install": ["npm", "install", "-g", "@vtsls/language-server", VUE_PKG, "--registry", NPM_REG]}]
SERVERS["go"] = [{"name": "gopls", "cmd": ["gopls"], "install": ["go", "install", "golang.org/x/tools/gopls@latest"]}]
# Rust — rustup 만 깔면 rust-analyzer 라는 이름은 늘 있지만 속이 비어 있다(부르면 오류) → 진짜가 있는지 find() 가 따로 본다. rust-src 는 표준 라이브러리로 가기에 필요
SERVERS["rust"] = [{"name": "rust-analyzer", "cmd": ["rust-analyzer"], "install": ["rustup", "component", "add", "rust-analyzer", "rust-src", "rustfmt", "clippy"]}]
# Java — 패키지 도구가 없어 Eclipse 공식 자리에서 받아 푼다(판을 못 박고 해시를 맞춰 본다). 이 판은 JDK 25 이상에서만 돈다(프로젝트의 자바 판은 무엇이든 된다)
JDT_V, JDT_SHA = "1.64.0-202612071418", "3621cbc4649c676873676bfde8bcf07bf3ed08da19e04bd98ab8aff5debdf6fd"
JDT_URL = "https://download.eclipse.org/jdtls/milestones/%s/jdt-language-server-%s.tar.gz" % (JDT_V.split("-")[0], JDT_V)
LOM_URL, LOM_SHA = "https://repo.maven.apache.org/maven2/org/projectlombok/lombok/1.18.48/lombok-1.18.48.jar", "85477a4655ebb2c074a9099cfb749be454449fee564d4282610df1b85f7c508b"
JDT_JDK = "JDK 25 이상(무료, adoptium.net)"


def _jdt_install():
    d = os.path.join(os.path.expanduser("~"), ".local", "jdtls")
    if IS_WIN:
        q = d.replace("'", "''")
        return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
                "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; $d='%s'; $f=$d+'.tgz'; New-Item -ItemType Directory -Force $d | Out-Null; 'jdtls 받는 중 (50MB)'; "
                "Invoke-WebRequest -UseBasicParsing '%s' -OutFile $f; if ((Get-FileHash $f -Algorithm SHA256).Hash -ne '%s') { Remove-Item $f; throw '받은 파일이 다릅니다' }; "
                "& ($env:SystemRoot+'\\System32\\tar.exe') -xf $f -C $d; Remove-Item $f; $l=$d+'\\lombok.jar'; Invoke-WebRequest -UseBasicParsing '%s' -OutFile $l; if ((Get-FileHash $l -Algorithm SHA256).Hash -ne '%s') { Remove-Item $l; throw '받은 파일이 다릅니다' }; '끝 — 작업대에서 다시 읽기를 누르세요'" % (q, JDT_URL, JDT_SHA, LOM_URL, LOM_SHA)]
    return ["sh", "-c", "set -e; d='%s'; mkdir -p \"$d\"; curl -fL '%s' -o \"$d.tgz\"; (sha256sum \"$d.tgz\" 2>/dev/null || shasum -a 256 \"$d.tgz\") | grep -q %s; tar -xzf \"$d.tgz\" -C \"$d\"; rm \"$d.tgz\"; curl -fL '%s' -o \"$d/lombok.jar\"; (sha256sum \"$d/lombok.jar\" 2>/dev/null || shasum -a 256 \"$d/lombok.jar\") | grep -q %s || { rm \"$d/lombok.jar\"; exit 1; }; echo 끝" % (d.replace("'", "'\\''"), JDT_URL, JDT_SHA, LOM_URL, LOM_SHA)]


SERVERS["java"] = [{"name": "jdtls", "cmd": ["java"], "install": _jdt_install(), "show": "jdtls(Eclipse 공식, 50MB)와 Lombok 받아서 ~/.local/jdtls 에 풀기"}]
NEEDS = {"npm": "Node.js(무료, nodejs.org)", "pip": "Python", "go": "Go(무료, go.dev)", "rustup": "rustup(무료, rustup.rs)"}
# 스스로 디스크를 지켜보지 않는 서버 — 작업대 밖(claude·git)에서 바뀐 파일을 여기서 알려 준다
WATCH = {"go": (".go", "go.mod", "go.sum", "go.work"), "java": (".java", "pom.xml", ".gradle", ".gradle.kts", "gradle.properties", "libs.versions.toml")}
WATCH_SKIP = {"node_modules", ".git", "vendor", "dist", "build", "target", ".gradle", ".svn", ".idea", ".cache"}


def _go_bins():
    """go 와 go install 로 깐 것이 있는 곳."""
    home = os.path.expanduser("~")
    v = {k: os.environ.get(k) or "" for k in ("GOBIN", "GOPATH")}
    base = (os.environ.get("APPDATA") or os.path.join(home, "AppData", "Roaming")) if IS_WIN else \
        os.path.join(home, "Library", "Application Support") if sys.platform == "darwin" else os.path.join(home, ".config")
    conf = os.path.join(base, "go", "env")
    try:                                                       # go env -w 로 바꿔 둔 값
        with open(conf, encoding="utf-8", errors="replace") as f:
            for k, x in re.findall(r"^(GOBIN|GOPATH)=(.*)$", f.read(20000), re.M):
                v[k] = v[k] or x.strip()
    except OSError:
        pass
    out = [v["GOBIN"]] + [os.path.join(p, "bin") for p in (v["GOPATH"] or os.path.join(home, "go")).split(os.pathsep) if p]
    return out + ([os.path.join(os.environ.get("ProgramFiles") or "C:\\Program Files", "Go", "bin")] if IS_WIN else ["/usr/local/go/bin"])


def cargo_home():
    return os.environ.get("CARGO_HOME") or os.path.join(os.path.expanduser("~"), ".cargo")


def rustup_home():
    return os.environ.get("RUSTUP_HOME") or os.path.join(os.path.expanduser("~"), ".rustup")


def _toolchain():
    """rustup 이 기본으로 쓰는 판의 폴더 이름 · 모르면 ""."""
    try:
        with open(os.path.join(rustup_home(), "settings.toml"), encoding="utf-8", errors="replace") as f:
            m = re.search(r'^default_toolchain\s*=\s*"([^"]+)"', f.read(20000), re.M)
        return m.group(1) if m else ""
    except OSError:
        return ""


def rust_at(name):
    """그 이름의 진짜 실행 파일 — 기본 판의 것, 다른 판의 것, rustup 과 상관없이 깐 것 순서. 없으면 ""."""
    tc, ext = os.path.join(rustup_home(), "toolchains"), ".exe" if IS_WIN else ""
    try:
        ds = sorted(os.listdir(tc))
    except OSError:
        ds = []
    for d in sorted(ds, key=lambda d: d != _toolchain()):
        p = os.path.join(tc, d, "bin", name + ext)
        if os.path.isfile(p):
            return p
    p = shutil.which(name, path=_search_path())
    if not p:
        return ""
    up = os.path.join(os.path.dirname(p), "rustup" + ext)      # rustup 옆에 있는 것은 이름만 있는 껍데기
    return "" if os.path.isfile(up) or os.path.basename(os.path.realpath(p)).startswith("rustup") else p


def rust_has(name):
    """기본 판(없으면 rustup 밖)에 그 도구가 있나 — cargo 가 부를 때 쓰는 것과 같은 판만 본다."""
    d = _toolchain()
    return os.path.isfile(os.path.join(rustup_home(), "toolchains", d, "bin", name + (".exe" if IS_WIN else ""))) if d else bool(rust_at(name))


def _search_path():
    """PATH + 흔히 깔리는 곳(메신저를 허브·exe 로 띄우면 PATH 가 짧을 수 있다)."""
    dirs = os.environ.get("PATH", "").split(os.pathsep)
    home = os.path.expanduser("~")
    if IS_WIN:
        ap = os.environ.get("APPDATA") or os.path.join(home, "AppData", "Roaming")
        dirs += [os.path.join(ap, "npm"), os.path.join(os.path.dirname(sys.executable), "Scripts")]
        loc = os.environ.get("LOCALAPPDATA") or ""
        if loc:
            base = os.path.join(loc, "Programs", "Python")
            try:
                dirs += [os.path.join(base, d, "Scripts") for d in os.listdir(base)]
            except OSError:
                pass
            try:
                dirs += [os.path.join(ap, "Python", d, "Scripts") for d in os.listdir(os.path.join(ap, "Python"))]
            except OSError:
                pass
    else:
        dirs += ["/opt/homebrew/bin", "/usr/local/bin", os.path.join(home, ".npm-global", "bin"), os.path.join(home, ".local", "bin")]
    dirs += _go_bins() + [os.path.join(cargo_home(), "bin")]
    seen, out = set(), []
    for d in dirs:
        if d and d not in seen:
            seen.add(d)
            out.append(d)
    return os.pathsep.join(out)


_JDKS = [0.0, []]


def jdks():
    """이 PC 의 JDK → [(큰 판 번호, 폴더)] — JAVA_HOME·PATH 의 것이 먼저, 나머지는 새것부터. JRE(javac 없는 것)는 뺀다."""
    if time.time() - _JDKS[0] < 60:
        return _JDKS[1]
    home, ext = os.path.expanduser("~"), ".exe" if IS_WIN else ""
    j = shutil.which("java")
    first = [os.environ.get("JAVA_HOME") or "", os.path.dirname(os.path.dirname(os.path.realpath(j))) if j else ""]
    pats = [os.path.join(home, *x) for x in ((".local", "jdk*"), (".jdks", "*"), (".gradle", "jdks", "*"), (".sdkman", "candidates", "java", "*"))]
    if IS_WIN:
        for b in {os.environ.get("ProgramFiles") or "C:\\Program Files", os.environ.get("ProgramW6432") or "C:\\Program Files"}:
            pats += [os.path.join(b, x, "*") for x in ("Java", "Eclipse Adoptium", "Amazon Corretto", "Microsoft", "Zulu", "BellSoft", "Semeru", "RedHat")]
    else:
        pats += ["/usr/lib/jvm/*", "/Library/Java/JavaVirtualMachines/*/Contents/Home", "/opt/homebrew/opt/openjdk*/libexec/openjdk.jdk/Contents/Home", "/usr/local/opt/openjdk*/libexec/openjdk.jdk/Contents/Home"]
    seen, out = set(), []
    for i, d in enumerate(first + [x for p in pats for x in sorted(glob.glob(p))]):
        k = os.path.normcase(os.path.realpath(d)) if d else ""
        if not k or k in seen or not os.path.isfile(os.path.join(d, "bin", "javac" + ext)):
            continue
        seen.add(k)
        try:
            with open(os.path.join(d, "release"), encoding="utf-8", errors="replace") as f:
                m = re.search(r'^JAVA_VERSION="(?:1\.)?(\d+)', f.read(5000), re.M)
        except OSError:
            m = None
        if m:
            out.append((i >= len(first), -int(m.group(1)), d))
    _JDKS[:] = [time.time(), [(-n, d) for _, n, d in sorted(out, key=lambda x: x[:2])]]
    return _JDKS[1]


def jdt_home():
    """jdtls 를 풀어 둔 폴더 · 없으면 ""."""
    p = shutil.which("jdtls", path=_search_path())
    home = os.path.expanduser("~")
    cs = [os.path.join(home, ".local", "jdtls"), os.path.join(home, ".local", "share", "nvim", "mason", "packages", "jdtls"), "/opt/homebrew/opt/jdtls/libexec", "/usr/local/opt/jdtls/libexec", "/usr/share/java/jdtls"]
    if p:
        d = os.path.dirname(os.path.realpath(p))
        cs += [d, os.path.dirname(d), os.path.join(os.path.dirname(d), "libexec")]
    return next((c for c in cs if glob.glob(os.path.join(glob.escape(c), "plugins", "org.eclipse.equinox.launcher_*.jar"))), "")


_JDT_NEED = {}


def jdt_need():
    """깔린 jdtls 가 돌아가려면 JDK 몇 이상이어야 하나 — 판마다 달라(17 → 21 → 25) 묶음들에 적힌 것 가운데 가장 높은 것."""
    ps = glob.glob(os.path.join(glob.escape(jdt_home() or "?"), "plugins", "*.jar"))
    k = tuple(ps)
    if k not in _JDT_NEED:
        v = []
        for p in ps:
            try:
                with zipfile.ZipFile(p) as z:
                    v += re.findall(r"(?:osgi\.ee=JavaSE\)\(version=|RequiredExecutionEnvironment: JavaSE-)(\d+)\b(?!\.)", z.read("META-INF/MANIFEST.MF").decode("utf-8", "replace").replace("\r", "").replace("\n ", ""))
            except (OSError, KeyError, zipfile.BadZipFile):
                pass
        _JDT_NEED[k] = max(map(int, v), default=25)
    return _JDT_NEED[k]


def _certs(java):
    """라이브러리를 받을 때 믿을 인증서 — 회사 망이 제 인증서를 끼워 넣으면 JDK 에 든 것만으로는 못 받는다. 윈도우는 윈도우의 인증서 목록, 나머지는 JAVA_HOME 의 것."""
    if IS_WIN:
        return ["-Djavax.net.ssl.trustStore=NONE", "-Djavax.net.ssl.trustStoreType=Windows-ROOT"]
    h = os.environ.get("JAVA_HOME") or ""
    if not h or os.path.abspath(java).startswith(os.path.abspath(h) + os.sep):
        return []
    return ["-Djavax.net.ssl.trustStore=" + p for p in (os.path.join(h, *x, "lib", "security", "cacerts") for x in ((), ("jre",))) if os.path.isfile(p)][:1]


def lombok(root, big):
    """→ (프로젝트가 Lombok 을 쓰나, 붙일 jar) — 없으면 getter 가 모두 오류로 보인다. 서버를 돌리는 JDK(big)보다 옛 Lombok 은 서버를 망가뜨려 안 붙인다."""
    def uses(d, n):
        for x in ("pom.xml", "build.gradle", "build.gradle.kts", os.path.join("gradle", "libs.versions.toml")):
            try:
                with open(os.path.join(d, x), encoding="utf-8", errors="replace") as f:
                    if "lombok" in f.read(500000):
                        return True
            except OSError:
                pass
        try:
            return n > 0 and any(uses(e.path, n - 1) for e in list(os.scandir(d))[:200] if e.is_dir(follow_symlinks=False) and e.name not in WATCH_SKIP and e.name[0] != "." and e.name != "src")
        except OSError:
            return False
    if not uses(root, 2):
        return False, ""
    h = os.path.expanduser("~")
    js = glob.glob(os.path.join(glob.escape(h), ".m2", "repository", "org", "projectlombok", "lombok", "*", "lombok-*.jar")) + \
        glob.glob(os.path.join(glob.escape(h), ".gradle", "caches", "modules-2", "files-2.1", "org.projectlombok", "lombok", "*", "*", "lombok-*.jar"))
    js = [(tuple(map(int, m.group(1).split("."))), j) for j in js for m in (re.search(r"lombok-([\d.]+)\.jar$", j),) if m]
    js = [x for x in js if x[0] >= ((1, 18, 40) if big >= 25 else (1, 18, 30) if big >= 21 else (0,))]
    own = os.path.join(h, ".local", "jdtls", "lombok.jar")                # 설치 단추가 같이 받아 둔 것
    return True, max(js)[1] if js else own if os.path.isfile(own) else ""


def _jdt_argv(java, root, used):
    """jdtls 를 띄우는 명령 — 공식 실행기와 같은 값. 색인은 작업 폴더마다 따로(창이 둘이면 둘째 것은 -2 …)."""
    home = jdt_home()
    base = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".cache"), "DispatchChat", "jdtls")
    h = hashlib.sha1(os.path.normcase(os.path.abspath(root)).encode("utf-8")).hexdigest()[:16]
    data = next(p for p in (os.path.join(base, h + x) for x in [""] + ["-%d" % i for i in range(2, 99)]) if p not in used)
    big = next((n for n, d in jdks() if os.path.normcase(java).startswith(os.path.normcase(d))), 21)
    lom, ca = lombok(root, big)[1], _certs(java)
    cfg = os.path.join(home, "config_win" if IS_WIN else "config_mac" if sys.platform == "darwin" else "config_linux")
    cfg += "_arm" if not IS_WIN and os.uname().machine in ("arm64", "aarch64") and os.path.isdir(cfg + "_arm") else ""
    av = ["-Declipse.application=org.eclipse.jdt.ls.core.id1", "-Dosgi.bundles.defaultStartLevel=4", "-Declipse.product=org.eclipse.jdt.ls.core.product", "-Dosgi.checkConfiguration=true",
          "-Dosgi.sharedConfiguration.area=" + cfg,
          "-Dosgi.sharedConfiguration.area.readOnly=true", "-Dosgi.configuration.cascaded=true", "-Djava.import.generatesMetadataFilesAtProjectRoot=false", "-Dfile.encoding=UTF-8", "-Xmx2G", "-XX:+UseParallelGC", "--add-modules=ALL-SYSTEM",
          "--add-opens", "java.base/java.util=ALL-UNNAMED", "--add-opens", "java.base/java.lang=ALL-UNNAMED"]
    av += ["-Djdk.xml.maxGeneralEntitySizeLimit=0", "-Djdk.xml.totalEntitySizeLimit=0"] if big >= 24 else []
    av += ["-javaagent:" + lom] if lom else []
    av += ca
    return av + ["-jar", glob.glob(os.path.join(glob.escape(home), "plugins", "org.eclipse.equinox.launcher_*.jar"))[0], "-configuration", os.path.join(base, "config-" + os.path.basename(data)), "-data", data], data


def vue_at():
    """Vue 플러그인이 있는 곳(그 아래 node_modules 에서 찾게 할 폴더) · 없으면 "". 전역으로 깐 것만 쓴다(프로젝트 것은 남의 코드)."""
    p = shutil.which("vtsls", path=_search_path())
    if not p:
        return ""
    d = os.path.dirname(p)
    for base in (d, os.path.join(os.path.dirname(d), "lib")):
        for b in (base, os.path.join(base, "node_modules", "@vue", "language-server")):
            if os.path.isfile(os.path.join(b, "node_modules", *VUE_PKG.split("/"), "package.json")):
                return b.replace("\\", "/")
    return ""


def find(group):
    """그 묶음에서 이 PC 에 있는 첫 언어 서버 → {name, cmd, install, path} · 없으면 None."""
    sp = _search_path()
    if group == "vue" and not vue_at():
        return None
    if group == "java":
        v = next((x for x in jdks() if x[0] >= jdt_need()), None)
        return dict(SERVERS["java"][0], path=os.path.join(v[1], "bin", "java.exe" if IS_WIN else "java")) if v and jdt_home() else None
    for s in SERVERS.get(group) or []:
        p = rust_at("rust-analyzer") if group == "rust" else shutil.which(s["cmd"][0], path=sp)
        if p:
            return dict(s, path=p)
    return None


def status():
    """화면용 — {묶음: {ok, name, install(글), need}}. 설치 단추가 무엇을 돌릴지 미리 보여 준다."""
    out = {}
    for g, lst in SERVERS.items():
        s = find(g)
        first = next((x for x in lst if x["install"]), None)
        if s:
            out[g] = {"ok": True, "name": s["name"]}
            if g == "ts" and s["name"] == "vtsls":
                out[g]["vue"] = vue_at()
        else:
            tool = first["install"][0] if first else ""
            out[g] = {"ok": False, "name": first["name"] if first else "", "install": first.get("show") or " ".join(first["install"]) if first else "",
                      "need": NEEDS.get(tool, "") if tool and not shutil.which(tool, path=_search_path()) else ""}
            if g == "java" and not any(n >= jdt_need() for n, _ in jdks()):
                out[g]["need"] = JDT_JDK
    return out


def install_cmd(group):
    """「설치」 단추 — 그 묶음 첫 언어 서버의 설치 명령(목록). 화면은 묶음 이름만 보내고 명령은 여기서 정한다."""
    first = next((x for x in SERVERS.get(group) or [] if x["install"]), None)
    if not first:
        raise ValueError("설치할 언어 서버가 없는 언어입니다")
    cmd = list(first["install"])
    p = shutil.which(cmd[0], path=_search_path())
    if not p:
        raise ValueError("%s 이(가) 없어 설치할 수 없습니다 — 먼저 %s 를 깔아 주세요" % (cmd[0], NEEDS.get(cmd[0], cmd[0])))
    return [p] + cmd[1:], first["name"]


def _stamps(root, exts, cap=60000):
    """지켜볼 파일들 → {경로: (바뀐 때, 크기)}."""
    out, st = {}, [root]
    while st and len(out) < cap:
        try:
            es = list(os.scandir(st.pop()))
        except OSError:
            continue
        for e in es:
            try:
                if e.is_dir(follow_symlinks=False):
                    if e.name not in WATCH_SKIP:
                        st.append(e.path)
                elif e.name.endswith(exts):
                    s = e.stat()
                    out[e.path] = (s.st_mtime_ns, s.st_size)
            except OSError:
                pass
    return out


def _changes(was, now):
    """→ LSP 의 [{uri, type}] — 1 생김 · 2 바뀜 · 3 없어짐."""
    ch = [(p, 1 if p not in was else 2) for p, v in now.items() if was.get(p) != v] + [(p, 3) for p in was if p not in now]
    return [{"uri": pathlib.Path(p).as_uri(), "type": t} for p, t in ch]


_LOCK = threading.Lock()
_LIVE = set()


class Session:
    """언어 서버 프로세스 하나 — WebSocket 연결 하나에 붙고, 끊기면 끈다."""

    def __init__(self, root_path, group):
        s = find(group) if group != "vue" else None            # .vue 도 ts 묶음의 vtsls 하나가 본다
        if not s:
            raise ValueError("이 PC 에 %s 언어 서버가 없습니다" % group)
        with _LOCK:
            if len(_LIVE) >= MAX_SESS:
                raise ValueError("언어 서버가 이미 %d개 돌고 있습니다 — 작업대 창을 몇 개 닫아 주세요" % MAX_SESS)
            _LIVE.add(self)
        self.name, self.group, self.root, self.data, argv = s["name"], group, root_path, "", s["cmd"][1:]
        if group == "java":
            with _LOCK:
                argv, self.data = _jdt_argv(s["path"], root_path, {getattr(x, "data", "") for x in _LIVE})
        env = dict(os.environ)
        env["PATH"] = _search_path()
        for k in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SSE_PORT"):
            env.pop(k, None)
        try:
            self.p = subprocess.Popen([s["path"]] + argv, cwd=root_path, env=env, stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=_NOWIN)
        except OSError as e:
            with _LOCK:
                _LIVE.discard(self)
            raise ValueError("언어 서버를 띄우지 못했습니다: %s" % e)
        self.wlock, self.hello, self.done = threading.Lock(), False, threading.Event()
        if group in WATCH:
            threading.Thread(target=self._watch, daemon=True, name="lsp-watch").start()

    def _watch(self):
        """바깥에서 바뀐 파일을 알린다 — 3초마다, 큰 폴더면 훑는 데 걸린 시간의 20배씩 쉰다."""
        was, rest = None, 0.0
        while not self.done.wait(rest):
            t = time.time()
            now = _stamps(self.root, WATCH[self.group])
            rest = max(3.0, (time.time() - t) * 20)
            if was is None:
                was = now
            elif self.hello:
                ch, was = _changes(was, now), now
                try:
                    if ch:
                        self.write(json.dumps({"jsonrpc": "2.0", "method": "workspace/didChangeWatchedFiles", "params": {"changes": ch}}))
                except (OSError, ValueError):
                    return

    def write(self, text):
        if not self.hello and '"method":"initialized"' in text[:120]:
            self.hello = True
        data = text.encode("utf-8")
        with self.wlock:
            self.p.stdin.write(b"Content-Length: %d\r\n\r\n" % len(data) + data)
            self.p.stdin.flush()

    def read_loop(self, send):
        """언어 서버 → 화면. 머리(Content-Length)를 읽고 본문을 글 프레임 하나로."""
        f = self.p.stdout
        try:
            while True:
                n = None
                while True:
                    line = f.readline()
                    if not line:
                        return
                    line = line.strip()
                    if not line:
                        break
                    k, _, v = line.partition(b":")
                    if k.strip().lower() == b"content-length":
                        n = int(v.strip())
                if n is None or n < 0 or n > MSG_MAX:
                    return
                body = f.read(n)
                if len(body) < n:
                    return
                send(body.decode("utf-8", "replace"))
        except (OSError, ValueError):
            return

    def close(self):
        self.done.set()
        with _LOCK:
            _LIVE.discard(self)
        try:
            self.p.stdin.close()
        except OSError:
            pass
        if self.p.poll() is None:
            if IS_WIN:                                   # npm 의 .cmd → node 로 이어지니 그 아래까지(이 언어 서버만)
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(self.p.pid)], capture_output=True, creationflags=_NOWIN)
            else:
                self.p.kill()
        try:
            self.p.wait(5)
        except subprocess.TimeoutExpired:
            pass
        try:
            self.p.stdout.close()
        except OSError:
            pass


def ws_serve(h, sess):
    """연결 하나를 언어 서버 하나에 붙여 끊길 때까지 돈다(요청 스레드 안에서)."""
    wlock = threading.Lock()

    def send(msg, op=0x1):
        data = msg.encode("utf-8") if isinstance(msg, str) else msg
        with wlock:
            h.wfile.write(term._frame(op, data))
            h.wfile.flush()

    def pump():
        sess.read_loop(send)
        try:
            send(b"", 0x8)                               # 언어 서버가 죽으면 화면에 알린다(닫기)
        except OSError:
            pass

    threading.Thread(target=pump, daemon=True).start()
    parts = []
    try:
        while True:
            fin, op, data = term._read_frame(h.rfile)
            if op == 0x8:
                break
            if op == 0x9:
                send(data, 0xA)
                continue
            if op == 0xA:
                continue
            if op in (0x1, 0x2):
                parts = [data]
            elif op == 0x0:
                parts.append(data)
            if not fin:
                continue
            msg = b"".join(parts).decode("utf-8", "replace")
            parts = []
            if msg:
                sess.write(msg)
    except (EOFError, OSError, ValueError):
        pass
    finally:
        sess.close()
        try:
            send(b"", 0x8)
        except OSError:
            pass
