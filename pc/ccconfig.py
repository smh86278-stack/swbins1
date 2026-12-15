"""작업대 Claude Code 설정 — 훅 · MCP 서버 · 에이전트 · 권한을 한 화면에 (12-15, opcode·ccboard 에서 기능만).

읽기: ~/.claude/settings.json(사용자) · <작업 폴더>/.claude/settings.json(프로젝트) · settings.local.json(이 PC만),
      ~/.claude.json 의 mcpServers(사용자)와 projects[폴더].mcpServers(이 폴더만) · <작업 폴더>/.mcp.json(프로젝트),
      ~/.claude/agents · <작업 폴더>/.claude/agents 의 *.md, commands 폴더.
쓰기: MCP 는 `claude mcp add/remove` 에 맡긴다(~/.claude.json 은 Claude Code 가 늘 쓰는 파일이라 직접 고치지 않는다).
      훅은 settings 파일을 .dnc-bak 로 남기고 고친다. 에이전트는 agents 폴더의 .md 만.
비밀(env 값·헤더 값)은 화면에 이름만 보낸다.
"""
import json
import os
import re
import shutil
import subprocess

NOWIN = 0x08000000 if os.name == "nt" else 0
NAME_RE = re.compile(r"^[A-Za-z0-9][\w.\-]{0,63}$")
AGENT_RE = re.compile(r"^[a-z0-9][a-z0-9\-]{0,63}$")
EVENT_RE = re.compile(r"^[A-Z][A-Za-z]{2,40}$")
EVENTS = ["PreToolUse", "PostToolUse", "UserPromptSubmit", "Notification", "Stop", "SubagentStop", "SessionStart", "SessionEnd", "PreCompact"]
SCOPES = ("user", "project", "local")


def home():
    return os.path.normpath(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude"))


def user_json():
    c = os.environ.get("CLAUDE_CONFIG_DIR")
    return os.path.join(c, ".claude.json") if c else os.path.join(os.path.expanduser("~"), ".claude.json")


def settings_path(scope, root):
    if scope == "user":
        return os.path.join(home(), "settings.json")
    if not root:
        raise ValueError("작업 폴더가 없습니다")
    return os.path.join(root, ".claude", "settings.local.json" if scope == "local" else "settings.json")


def _read(p):
    try:
        with open(p, encoding="utf-8-sig") as f:
            v = json.load(f)
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return None


def _write(p, data):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    if os.path.isfile(p):
        shutil.copy2(p, p + ".dnc-bak")
    tmp = p + ".dnc-tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    os.replace(tmp, p)


def _proj_key(root):
    return os.path.abspath(root).replace("\\", "/") if root else ""


def _mcp_item(name, v, scope, source):
    v = v if isinstance(v, dict) else {}
    typ = v.get("type") or ("stdio" if v.get("command") else "http" if v.get("url") else "?")
    return {"name": name, "scope": scope, "source": source, "type": typ, "command": str(v.get("command") or ""),
            "args": [str(a) for a in v.get("args") or []][:30], "url": str(v.get("url") or ""),
            "env": sorted((v.get("env") or {}).keys()) if isinstance(v.get("env"), dict) else [],
            "headers": sorted((v.get("headers") or {}).keys()) if isinstance(v.get("headers"), dict) else []}


def _front(text):
    """마크다운 앞머리(--- … ---)의 key: value."""
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?", text, re.S)
    out = {}
    if m:
        for ln in m.group(1).splitlines():
            k, sep, v = ln.partition(":")
            if sep and k.strip() and not ln.startswith((" ", "\t")):
                out[k.strip()] = v.strip().strip("'\"")
    return out


def _md_dir(d, scope, kind):
    out = []
    try:
        names = sorted(os.listdir(d))
    except OSError:
        return out
    for fn in names:
        p = os.path.join(d, fn)
        if not fn.endswith(".md") or not os.path.isfile(p):
            continue
        try:
            with open(p, encoding="utf-8-sig") as f:
                fm = _front(f.read(4000))
        except OSError:
            fm = {}
        out.append({"scope": scope, "kind": kind, "file": fn, "path": p, "name": fm.get("name") or fn[:-3],
                    "description": fm.get("description", "")[:300], "tools": fm.get("tools", ""), "model": fm.get("model", "")})
    return out


def overview(root):
    settings = []
    for scope in SCOPES:
        if scope != "user" and not root:
            continue
        p = settings_path(scope, root)
        d = _read(p)
        hooks = []
        for ev, groups in ((d or {}).get("hooks") or {}).items():
            for i, g in enumerate(groups if isinstance(groups, list) else []):
                for j, h in enumerate((g or {}).get("hooks") or []):
                    if isinstance(h, dict):
                        hooks.append({"event": ev, "matcher": str((g or {}).get("matcher") or ""), "type": h.get("type") or "command",
                                      "command": str(h.get("command") or h.get("prompt") or "")[:2000], "timeout": h.get("timeout"), "i": i, "j": j})
        perm = (d or {}).get("permissions") or {}
        settings.append({"scope": scope, "path": p, "exists": d is not None, "hooks": hooks,
                         "allow": list(perm.get("allow") or [])[:300], "deny": list(perm.get("deny") or [])[:300], "ask": list(perm.get("ask") or [])[:300],
                         "defaultMode": perm.get("defaultMode") or "", "model": (d or {}).get("model") or "",
                         "env": sorted(((d or {}).get("env") or {}).keys()), "disableAllHooks": bool((d or {}).get("disableAllHooks"))})
    mcp = []
    uj = _read(user_json()) or {}
    for n, v in (uj.get("mcpServers") or {}).items():
        mcp.append(_mcp_item(n, v, "user", "~/.claude.json"))
    if root:
        pj = ((uj.get("projects") or {}).get(_proj_key(root)) or {})
        for n, v in (pj.get("mcpServers") or {}).items():
            mcp.append(_mcp_item(n, v, "local", "~/.claude.json (이 폴더)"))
        for n, v in ((_read(os.path.join(root, ".mcp.json")) or {}).get("mcpServers") or {}).items():
            mcp.append(_mcp_item(n, v, "project", ".mcp.json"))
    agents = _md_dir(os.path.join(home(), "agents"), "user", "agent")
    cmds = _md_dir(os.path.join(home(), "commands"), "user", "command")
    if root:
        agents += _md_dir(os.path.join(root, ".claude", "agents"), "project", "agent")
        cmds += _md_dir(os.path.join(root, ".claude", "commands"), "project", "command")
    return {"settings": settings, "mcp": mcp, "agents": agents, "commands": cmds, "events": EVENTS,
            "claude": bool(shutil.which("claude")), "home": home()}


# ------------------------------------------------------------------ MCP — claude mcp 명령으로
def _claude(args, root, timeout=90):
    exe = shutil.which("claude")
    if not exe:
        raise ValueError("claude 명령을 찾지 못했습니다 — Claude Code 를 먼저 설치하세요")
    try:
        r = subprocess.run([exe] + args, cwd=root or None, capture_output=True, timeout=timeout, creationflags=NOWIN,
                           stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return 1, "%d초를 넘겨 끊었습니다" % timeout
    out = (r.stdout + b"\n" + r.stderr).decode("utf-8", "replace").strip()
    return r.returncode, re.sub(r"\x1b\[[0-9;]*m", "", out)[-3000:]


def mcp_test(root, name):
    if not NAME_RE.match(str(name or "")):
        raise ValueError("서버 이름이 이상합니다")
    code, out = _claude(["mcp", "get", name], root)
    m = re.search(r"Status:\s*(.+)", out)
    st = m.group(1).strip() if m else ""
    ok = bool(re.search(r"(?i)connected", st)) and not re.search(r"(?i)fail|not ", st)
    return {"ok": ok, "status": st or ("명령 실패" if code else "알 수 없음"), "out": out}


def mcp_add(root, scope, name, transport, target, args=None, env=None, headers=None):
    if scope not in SCOPES:
        raise ValueError("범위는 user·project·local 중 하나")
    if not NAME_RE.match(str(name or "")):
        raise ValueError("서버 이름은 영문·숫자·_.- 만 (64자까지)")
    transport = transport if transport in ("stdio", "http", "sse") else "stdio"
    target = str(target or "").strip()
    if not target:
        raise ValueError("명령(stdio) 또는 주소(http·sse)를 넣어 주세요")
    if transport != "stdio" and not re.match(r"^https?://", target):
        raise ValueError("주소는 http:// 나 https:// 로 시작해야 합니다")
    cmd = ["mcp", "add", "-s", scope]
    for k, v in (env or {}).items():
        if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", str(k)):
            raise ValueError("환경 변수 이름이 이상합니다: %s" % k)
        cmd += ["-e", "%s=%s" % (k, v)]
    if transport == "stdio":
        cmd += [name, "--", target] + [str(a) for a in (args or [])]
    else:
        cmd += ["-t", transport, name, target]
        for k, v in (headers or {}).items():
            if not re.match(r"^[A-Za-z0-9\-]+$", str(k)) or "\n" in str(v):
                raise ValueError("헤더 이름이 이상합니다: %s" % k)
            cmd += ["-H", "%s: %s" % (k, v)]
    code, out = _claude(cmd, root)
    if code:
        raise ValueError("추가하지 못했습니다: " + out[-600:])
    return {"ok": True, "out": out}


def mcp_remove(root, scope, name):
    if scope not in SCOPES or not NAME_RE.match(str(name or "")):
        raise ValueError("범위·이름이 이상합니다")
    code, out = _claude(["mcp", "remove", name, "-s", scope], root)
    if code:
        raise ValueError("지우지 못했습니다: " + out[-600:])
    return {"ok": True, "out": out}


# ------------------------------------------------------------------ 훅 — settings 파일 직접(백업 남김)
def hook_add(root, scope, event, matcher, command, timeout=None):
    if scope not in SCOPES:
        raise ValueError("범위가 이상합니다")
    if not EVENT_RE.match(str(event or "")):
        raise ValueError("이벤트 이름이 이상합니다")
    command = str(command or "").strip()
    if not command or len(command) > 4000:
        raise ValueError("명령을 넣어 주세요(4000자까지)")
    p = settings_path(scope, root)
    d = _read(p)
    if d is None and os.path.isfile(p):
        raise ValueError("%s 가 JSON 으로 읽히지 않아 손대지 않습니다" % p)
    d = d or {}
    h: dict = {"type": "command", "command": command}
    if timeout:
        h["timeout"] = max(1, min(3600, int(timeout)))
    groups = d.setdefault("hooks", {}).setdefault(event, [])
    m = str(matcher or "").strip()
    g = next((x for x in groups if isinstance(x, dict) and str(x.get("matcher") or "") == m), None)
    if g is None:
        g = {"matcher": m, "hooks": []} if m else {"hooks": []}
        groups.append(g)
    g.setdefault("hooks", []).append(h)
    _write(p, d)
    return {"ok": True, "path": p}


def hook_remove(root, scope, event, i, j, command):
    p = settings_path(scope, root)
    d = _read(p)
    if not d:
        raise ValueError("설정 파일을 읽지 못했습니다")
    try:
        groups = d["hooks"][event]
        h = groups[int(i)]["hooks"][int(j)]
    except (TypeError, KeyError, IndexError, ValueError):
        raise ValueError("그 훅을 찾지 못했습니다 — 다시 불러 주세요")
    if str(h.get("command") or h.get("prompt") or "")[:2000] != str(command or ""):
        raise ValueError("그사이 파일이 바뀌었습니다 — 다시 불러 주세요")
    del groups[int(i)]["hooks"][int(j)]
    if not groups[int(i)]["hooks"]:
        del groups[int(i)]
    if not groups:
        del d["hooks"][event]
    if not d["hooks"]:
        del d["hooks"]
    _write(p, d)
    return {"ok": True, "path": p}


# ------------------------------------------------------------------ 에이전트 — agents 폴더의 .md
def _agent_dir(scope, root):
    if scope == "user":
        return os.path.join(home(), "agents")
    if scope == "project" and root:
        return os.path.join(root, ".claude", "agents")
    raise ValueError("범위가 이상합니다")


def _agent_path(scope, root, file):
    if not re.match(r"^[\w.\-]{1,80}\.md$", str(file or "")):
        raise ValueError("파일 이름이 이상합니다")
    return os.path.join(_agent_dir(scope, root), file)


def agent_get(root, scope, file):
    with open(_agent_path(scope, root, file), encoding="utf-8-sig") as f:
        return {"text": f.read(200000)}


def agent_save(root, scope, file, text, new=False):
    p = _agent_path(scope, root, file)
    if new and os.path.exists(p):
        raise ValueError("같은 이름의 에이전트가 이미 있습니다")
    if not new and not os.path.isfile(p):
        raise ValueError("그 파일이 없습니다")
    if not _front(str(text or "")).get("name"):
        raise ValueError("맨 위 --- 앞머리에 name: 이 있어야 Claude Code 가 읽습니다")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(str(text))
    return {"ok": True, "path": p}


def agent_template(name, description, tools="", model=""):
    if not AGENT_RE.match(str(name or "")):
        raise ValueError("에이전트 이름은 영문 소문자·숫자·- 만")
    head = ["---", "name: " + name, "description: " + re.sub(r"\s+", " ", str(description or "")).strip()]
    if tools:
        head.append("tools: " + str(tools).strip())
    if model:
        head.append("model: " + str(model).strip())
    return "\n".join(head + ["---", "", "여기에 이 에이전트가 할 일과 규칙을 적습니다.", ""])


def act(root, data):
    a = data.get("act")
    if a == "overview":
        return overview(root)
    if a == "mcp_test":
        return mcp_test(root, data.get("name"))
    if a == "mcp_add":
        return mcp_add(root, data.get("scope"), data.get("name"), data.get("transport"), data.get("target"),
                       data.get("args") or [], data.get("env") or {}, data.get("headers") or {})
    if a == "mcp_remove":
        return mcp_remove(root, data.get("scope"), data.get("name"))
    if a == "hook_add":
        return hook_add(root, data.get("scope"), data.get("event"), data.get("matcher"), data.get("command"), data.get("timeout"))
    if a == "hook_remove":
        return hook_remove(root, data.get("scope"), data.get("event"), data.get("i"), data.get("j"), data.get("command"))
    if a == "agent_get":
        return agent_get(root, data.get("scope"), data.get("file"))
    if a == "agent_save":
        return agent_save(root, data.get("scope"), data.get("file"), data.get("text"))
    if a == "agent_new":
        name = str(data.get("name") or "")
        return agent_save(root, data.get("scope"), name + ".md",
                          agent_template(name, data.get("description"), data.get("tools") or "", data.get("model") or ""), new=True)
    raise ValueError("모르는 요청입니다")
