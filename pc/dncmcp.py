"""D&C 를 Claude Code 의 도구로 (12-15, Conductor·Orca CLI 에서 기능만) — 작업대가 모아 둔 것을 에이전트가 직접 읽는다.

  claude ─(stdio MCP)→ 이 파일 serve() ─(HTTP, 127.0.0.1)→ 메신저 /api/mcp
읽기만 한다: 작업대 터미널 목록·출력 · 넣어 둔 로그 끝부분 · HTTP 가로채기 기록 · Mock/웹훅 받은 요청 · SQLite 표 구조·읽기 SQL.
토큰은 메신저가 켤 때마다 새로 만들어 LOCALDATA 의 파일에만 둔다(작업대 화면 토큰과 다른, 읽기 전용 토큰).
메신저가 꺼져 있으면 도구가 「꺼져 있다」고만 답한다.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request

PROTO = "2025-06-18"
NAME = "dnc"
ANSI = re.compile(r"\x1b\[[0-9;?<>]*[A-Za-z~]|\x1b\][^\x07\x1b]*(\x07|\x1b\\)|\x1b[()][A-Za-z0-9]|\x1b[=>78]|\r")

TOOLS = [
    {"name": "terminals", "description": "D&C 작업대에 열린 터미널 목록(id·제목·폴더·살아 있음·claude 상태). 개발 서버·테스트 출력이 어느 터미널에 있는지 찾을 때.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "terminal_output", "description": "작업대 터미널 하나의 최근 출력(색 코드 뺌). 개발 서버 오류·빌드·테스트 결과를 사용자가 복사해 주지 않아도 직접 읽는다.",
     "inputSchema": {"type": "object", "properties": {"id": {"type": "string", "description": "terminals 의 id"},
                                                      "lines": {"type": "integer", "description": "끝에서 몇 줄(기본 120, 최대 1000)"},
                                                      "grep": {"type": "string", "description": "이 정규식이 든 줄만(대소문자 무시)"}}, "required": ["id"]}},
    {"name": "logs", "description": "D&C 「로그 보기」에 넣어 둔 로그 파일 목록, 또는 path 를 주면 그 파일 끝부분(PHP 오류 로그·앱 로그). grep 으로 거르기.",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string", "description": "로그 파일 경로(비우면 목록)"},
                                                      "lines": {"type": "integer", "description": "끝에서 몇 줄(기본 150, 최대 2000)"},
                                                      "grep": {"type": "string", "description": "정규식(대소문자 무시)"}}}},
    {"name": "http_traffic", "description": "D&C HTTP 가로채기가 기록한 내 앱 ↔ 바깥 API 요청·응답. seq 없이 부르면 최근 목록, seq 를 주면 헤더·본문까지.",
     "inputSchema": {"type": "object", "properties": {"seq": {"type": "integer"}, "limit": {"type": "integer", "description": "목록 개수(기본 30)"},
                                                      "grep": {"type": "string", "description": "「메서드 주소 상태」에 맞출 정규식"}}}},
    {"name": "mock_requests", "description": "D&C Mock API·웹훅 수신기가 받은 요청 기록(최근 것부터). seq 를 주면 그 요청 하나를 본문까지.",
     "inputSchema": {"type": "object", "properties": {"seq": {"type": "integer"}, "limit": {"type": "integer", "description": "개수(기본 20)"}}}},
    {"name": "api_changes", "description": "바깥 API(몰 API 등) 응답 모양이 지난번과 달라진 기록 — 필드 빠짐·타입 바뀜(깨질 수 있음)·새 필드. 연동이 갑자기 깨졌을 때 먼저 보기.",
     "inputSchema": {"type": "object", "properties": {"limit": {"type": "integer", "description": "최근 몇 건(기본 20)"},
                                                      "grep": {"type": "string", "description": "주소에 맞출 정규식"}}}},
    {"name": "static_analysis", "description": "작업대가 마지막으로 돌린 PHPStan·Psalm 결과(파일:줄 메시지 [식별자]). baseline 에 든 옛 오류는 빠져 있다.",
     "inputSchema": {"type": "object", "properties": {"root": {"type": "string", "description": "작업 폴더 전체 경로(비우면 모두)"},
                                                      "file": {"type": "string", "description": "이 경로가 든 파일만"},
                                                      "limit": {"type": "integer", "description": "폴더마다 몇 개(기본 200)"}}}},
    {"name": "sqlite_schema", "description": "작업 폴더 안 SQLite 파일의 표·열·기본 키·관계(FK + 이름으로 추정한 것).",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string", "description": ".db·.sqlite 파일 전체 경로(작업대 작업 폴더 안)"}}, "required": ["path"]}},
    {"name": "sqlite_query", "description": "작업 폴더 안 SQLite 파일에 읽기 전용 SQL(SELECT 등, 200줄까지). 쓰기는 막혀 있다.",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}, "sql": {"type": "string"}}, "required": ["path", "sql"]}},
]


def strip(s):
    return ANSI.sub("", str(s or ""))


def last_lines(text, n, grep=""):
    rows = strip(text).split("\n")
    if grep:
        try:
            rx = re.compile(grep, re.I)
        except re.error as e:
            raise ValueError("정규식 오류: %s" % e)
        rows = [r for r in rows if rx.search(r)]
    n = max(1, min(int(n or 120), 2000))
    while rows and not rows[-1].strip():
        rows.pop()
    return "\n".join(rows[-n:])


# ------------------------------------------------------------------ stdio 쪽 (claude 가 띄운다)
def _call(url, token_file, tool, args):
    try:
        with open(token_file, encoding="utf-8") as f:
            tok = f.read().strip()
    except OSError:
        return None, "D&C 메신저가 꺼져 있습니다(토큰 파일 없음) — 메신저를 켠 뒤 다시"
    rq = urllib.request.Request(url.rstrip("/") + "/api/mcp", data=json.dumps({"tool": tool, "args": args}).encode("utf-8"),
                                headers={"Content-Type": "application/json", "X-MCP-Token": tok}, method="POST")
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(rq, timeout=30) as r:
            v = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return None, json.loads(e.read().decode("utf-8")).get("error") or "오류 %d" % e.code
        except ValueError:
            return None, "오류 %d" % e.code
    except OSError as e:
        return None, "D&C 메신저에 닿지 못했습니다(꺼져 있나요?) — %s" % e
    return v.get("text", ""), None


def handle(msg, url, token_file):
    """JSON-RPC 한 통 → 답(알림이면 None)."""
    mid, method = msg.get("id"), msg.get("method")
    if mid is None:
        return None
    if method == "initialize":
        want = (msg.get("params") or {}).get("protocolVersion") or PROTO
        res = {"protocolVersion": want, "capabilities": {"tools": {}}, "serverInfo": {"name": NAME, "version": "1.0"},
               "instructions": "D&C 작업대(이 PC)가 보고 있는 것 — 터미널 출력·로그·가로챈 HTTP·Mock 요청·SQLite — 을 읽기만 하는 도구. "
                               "사용자에게 출력을 복사해 달라고 하기 전에 먼저 이 도구로 보세요."}
    elif method == "ping":
        res = {}
    elif method == "tools/list":
        res = {"tools": TOOLS}
    elif method == "tools/call":
        p = msg.get("params") or {}
        name = str(p.get("name") or "")
        if name not in {t["name"] for t in TOOLS}:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": "모르는 도구: " + name}}
        text, err = _call(url, token_file, name, p.get("arguments") or {})
        res = {"content": [{"type": "text", "text": err or text or "(비어 있음)"}], "isError": bool(err)}
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "모르는 메서드: %s" % method}}
    return {"jsonrpc": "2.0", "id": mid, "result": res}


def serve(url, token_file, inp=None, out=None):
    """줄 단위 JSON-RPC(stdio). 창 모드 exe 는 sys.stdin/stdout 이 None 이라 fd 0·1 을 바로 쓴다."""
    if inp is None:
        inp = sys.stdin.buffer if sys.stdin else os.fdopen(0, "rb")
    if out is None:
        out = sys.stdout.buffer if sys.stdout else os.fdopen(1, "wb")
    for raw in inp:
        raw = raw.strip()
        if not raw:
            continue
        try:
            msg = json.loads(raw.decode("utf-8"))
        except ValueError:
            continue
        msgs = msg if isinstance(msg, list) else [msg]
        for m in msgs:
            if not isinstance(m, dict):
                continue
            ans = handle(m, url, token_file)
            if ans is not None:
                out.write((json.dumps(ans, ensure_ascii=False) + "\n").encode("utf-8"))
                out.flush()
    return 0


def command(port, token_file):
    """claude 가 띄울 명령 — [실행 파일, 인자…]. exe 판은 자기 자신 --mcp."""
    url = "http://127.0.0.1:%d" % port
    if getattr(sys, "frozen", False):
        return [sys.executable, "--mcp", url, token_file]
    return [sys.executable, os.path.abspath(__file__), "--mcp", url, token_file]


def config_file(path, port, token_file):
    """--mcp-config 로 줄 파일을 쓰고 경로를 돌려준다."""
    cmd = command(port, token_file)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"mcpServers": {NAME: {"type": "stdio", "command": cmd[0], "args": cmd[1:]}}}, f, ensure_ascii=False)
    return path


if __name__ == "__main__" and len(sys.argv) > 3 and sys.argv[1] == "--mcp":
    sys.exit(serve(sys.argv[2], sys.argv[3]))
