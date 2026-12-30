# -*- coding: utf-8 -*-
"""
D&C 메신저(디스패치 대화) — 메일을 메신저처럼 보는 PC 화면. 윈도우·맥.

일을 맡기고 답을 받는 통로는 메일이다(게이트웨이 PC 의 mail-gateway.py 가 지시 메일을 받아 Claude 를 돌리고 회신한다).
이 앱은 그 메일함을 IMAP 으로 읽어 대화 번호 [T12] 별 대화방으로 묶어 말풍선으로 보여 주고, 입력한 말을 메일로 보낸다.
PC 끼리 직접 연결할 필요가 없다 — 메일 서버만 닿으면 어느 PC 에서든 같은 대화를 본다.

    python chat.py              서버를 띄우고 앱 창(Edge, 맥은 Edge·크롬)으로 연다(이미 떠 있으면 창만 연다)
    python chat.py --serve      창 없이 서버만
    python chat.py --inbox <게이트웨이 inbox 폴더>
                                게이트웨이 PC 에서 — 그 계정을 쓰고, 일하는 중인 대화에 진행 상황을 실시간으로 보여 준다
                                (윈도우에서 C:\swbins2\inbox 가 있으면 알아서 쓴다. 없어도 메일만으로 돈다)
    DispatchChat.exe / .app     build.py 로 만든다 — 처음 열면 메일 계정을 묻는다. 맥은 DispatchChat.command 더블클릭도 된다

이 폴더(swbins1/pc)와 옆의 ../pet(폰 페이지와 같이 쓰는 펫)만 있으면 돈다. 표준 라이브러리만 쓴다.

- 화면은 127.0.0.1 에만 연다. 보내기 같은 POST 는 띄울 때마다 새로 만드는 토큰이 있어야 한다(화면에만 심는다).
- 메일: IMAP·SMTP 가 되는 메일이면 어디든(회사·Gmail·네이버·다음·iCloud …). 회사 밖 메일은 암호 단어(key_word)를
  본문 마지막 줄 [k:단어] 로 붙인다 — 게이트웨이가 그 주소·단어를 알아야 지시로 받는다.
- 계정: 게이트웨이 인박스가 있으면 그 설정(mail.local.json)을 그대로, 아니면 이 PC 의 앱 설정
  (윈도우 %APPDATA%\DispatchChat\config.json · 맥 ~/Library/Application Support/DispatchChat/config.json).
  비밀번호는 윈도우 DPAPI · 맥 키체인에 둔다.
- 진행 상황: 워커가 돌리는 작업(inbox/jobs)의 Claude 세션 기록(~/.claude/projects)을 2초마다 읽어 단계로 보여 준다.
- 봇 메일은 게이트웨이가 붙이는 X-Dispatch-* 헤더로 알아본다(선택지는 X-Dispatch-Ask). 표식 이전의 옛 회신은 꼬리말로 짐작한다.
- 이 PC 에서 직접 실행(chat_runner.py, 설정 화면 스위치 — 기본 꺼짐): 켜면 게이트웨이 없이 이 앱이 내 메일함의 지시를 받아
  이 PC 의 Claude Code(claude -p)로 돌리고 같은 형식으로 회신한다. 게이트웨이 PC 에서는 켜지지 않는다.
- Jira 새 티켓 감시(jira_watch.py, 설정 화면 스위치 — 기본 꺼짐): 내게 배정된 새 티켓을 1분마다 보고, 자리비움이 켜져 있으면
  '/jira 키' 작업을 넣는다(게이트웨이 PC 는 그 inbox/jobs, 직접 실행 PC 는 이 앱의 큐). 꺼져 있으면 처리됨으로만 적는다.
"""
import base64
import ctypes
import email
import email.header
import email.policy
import email.utils
import hashlib
import http.server
import imaplib
import json
import mimetypes
import os
import re
import secrets
import smtplib
import socket
import socketserver
import ssl
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from datetime import datetime, timedelta
from email.message import EmailMessage
from urllib.parse import parse_qs, urlparse

import chat_runner
import checkpoint                                         # ↶ 이 작업 전으로 되돌리기(11-26)
import steer                                         # 도는 작업에 말 걸기(12-16)
import prback                                        # PR 되돌려 맡기기(12-16)
import safeio                                             # 기록 파일 읽기·저장 — 잡혀 있어도 잃지 않게(12-23)
import dnc_more                                           # 넷째 묶음(11-30) — 규칙 제안 · 절전 막기
import dnc_extra                                          # 셋째 묶음 뒷부분(11-26) — diff · 따로 해 보기 · 옆 질문 · 한도 · 남은 프로세스
import wtscript                                           # 12-15 따로 돌리기 준비·실행 스크립트·포트 묶음
import sessfind                                           # 12-15 Claude Code 세션 본문 찾기
import httpcoll                                           # 12-15 .http 환경 파일 · OAuth2 토큰
import composerchk                                        # 12-15 composer audit · outdated
import stancheck                                          # 12-15 4차 ③ PHPStan · Psalm 문제 목록
import usagemeter                                         # 12-15 4차 ⑪ Claude 구독 한도 미터
import gitlab                                             # 12-16 GitLab MR
import gatecheck                                          # 12-16 다른 AI 검수
import multidb                                            # 12-16 여러 DB 를 한 SQL 로
import ide4                                               # 12-15 4차 ④~⑮ 작업대 기능 모음(/api/ide/x/<이름>)
import portwatch                                          # 12-15 작업이 연 포트
import ccconfig                                           # 12-15 Claude Code 설정(훅·MCP·에이전트)
import cachegrind                                         # 12-15 Xdebug 프로파일 보기
from html import escape as html_escape
import ide                                                # 작업대(IDE, 12-01) — 작업 폴더 파일 트리·읽기
import dbgp                                               # Ⓘ6 PHP 디버거(Xdebug DBGp ↔ 화면 DAP)
import refactor                                           # Ⓘ8 리팩터링(메서드·변수 뽑기, 인라인 — ast·php 토큰)
import remote                                             # Ⓘ9f 원격(SSH) 작업 폴더 — paramiko SFTP·원격 명령, 키 로그인만
import term                                               # 작업대 2단계 — 터미널(PTY + WebSocket)
import lsp                                                # 작업대 ⓓ — 언어 서버 다리(자동 완성·정의로 가기)
import dap                                                # 작업대 Ⓘ4 — 디버거 다리(debugpy DAP)
import localbox                                           # 12-16 메일 없이 쓰기 — 이 PC 안의 대화함 · 폴더 고르기 창
import linkprev                                           # 링크 미리 보기(12-07 묶음 B)
import notes                                              # 📝 노트(12-03) — 마크다운 메모 · [[링크]] · 백링크 · 오늘 노트
import mock                                               # 2차 ③ 작업대 Mock API(12-14) — 127.0.0.1 가짜 API 서버
import todos                                              # 12-11 칸반 「할 일」 — 내 할 일 · Jira 가져오기 · 시간 기록
import activity                                           # 12-15 창·앱 사용 시간(켜야 기록, 이 PC 에만)
import intercept                                          # 12-15 ⑨ 작업대 HTTP 가로채기 프록시 — 127.0.0.1, 기록은 메모리에만
import apishape                                           # 12-15 ④-2 외부 API 응답 모양 변화 감지 — 필드·타입만 남김
import dncmcp                                             # 12-15 ④-1 D&C 를 Claude Code 도구로(MCP) — 읽기만
import webprev                                            # 12-15 ⑥ 작업대 미리 보기 브라우저 칸 — localhost 개발 서버를 탭 안에서

if len(sys.argv) > 3 and sys.argv[1] == "--mcp":            # 12-15 ④-1 exe 판 — claude 가 띄우는 D&C 도구(MCP stdio)만 하고 끝
    import dncmcp
    sys.exit(dncmcp.serve(sys.argv[2], sys.argv[3]))
if len(sys.argv) > 2 and sys.argv[1] == "--term-hook":     # exe 판 — 작업대 터미널 claude 의 훅(ⓑ 상태)만 하고 바로 끝(창·서버 없음)
    sys.exit(term.hook_main(sys.argv[2:]))
import tokenlocal                                          # 허브 없는 PC 의 화면 펫 × 토큰 사용량(이 PC 기록을 읽기만)

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
if IS_WIN:
    from ctypes import wintypes

FROZEN = getattr(sys, "frozen", False)
HERE = os.path.dirname(sys.executable if FROZEN else os.path.abspath(__file__))
RES = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))     # ui.html 이 있는 곳(exe 면 풀린 임시 폴더)
# 인형 강아지·고양이(D&C 허브와 같은 그림·코드) — exe 면 같이 묶인 pet\, 아니면 폰 페이지와 같이 쓰는 ..\pet\
SRC = os.path.dirname(os.path.abspath(__file__))


def _pet_dir():
    """펫 코드·그림이 있는 곳. exe 면 같이 묶인 pet\(그림은 skin\plush). 소스로 돌 땐 저장소 구조를 알아서 찾는다 —
    swbins1(폰 페이지와 같이 쓰는 ..\pet, 그림 skin\plush) · swbins2(허브의 ..\macro-hub\web, 그림 skins\plush)."""
    if FROZEN:
        return os.path.join(RES, "pet"), "skin"
    for rel, skin in (("../pet", "skin"), ("../macro-hub/web", "skins")):
        d = os.path.normpath(os.path.join(SRC, rel))
        if os.path.isfile(os.path.join(d, "pets.js")):
            return d, skin
    return os.path.normpath(os.path.join(SRC, "../pet")), "skin"


PET_WEB, PET_SKIN = _pet_dir()
PET_FILES = {"pets.js": "text/javascript; charset=utf-8", "petwarp.js": "text/javascript; charset=utf-8", "pets.css": "text/css; charset=utf-8",
             "pettok.js": "text/javascript; charset=utf-8"}                    # pettok.js: 토큰 사용량 판정(허브 화면 펫과 같은 파일)
PET_SKINS = ("plush", "toon")                                                      # 메신저가 그릴 수 있는 스킨
PET_TYPES = {"webp": "image/webp", "png": "image/png", "json": "application/json; charset=utf-8"}
HUB_SKIN = "http://127.0.0.1:8610/api/skin"                                    # 이 PC 에 허브가 있으면 고른 품종을 따른다
HUB_TOKENS = "http://127.0.0.1:8610/api/tokens"                                # Claude Code 토큰 사용량 — 허브가 읽어 둔 것을 서버가 대신 받아 온다
PET_TOK_TTL = 20                                                               # 초 — 창을 여럿 띄워도 허브에 자주 묻지 않게
_pet_tok = {"at": 0.0, "v": {"files": 0}}
_pet_tok_lock = threading.Lock()


def _folder_name(s):
    """세션의 폴더 이름만(동료 펫 이름) — 허브가 준 name, 없으면 cwd 의 마지막 폴더, 그것도 없으면 프로젝트 이름. 전체 경로는 넘기지 않는다."""
    if s.get("name"):
        return str(s["name"]).replace("\\", "/").rstrip("/").split("/")[-1]
    p = str(s.get("cwd") or "").replace("\\", "/").rstrip("/")
    if p:
        return p.split("/")[-1]
    return re.sub(r"^[A-Za-z]--", "", str(s.get("project") or "")) or "세션"


def pet_tokens(raw):
    """허브 /api/tokens(tokenusage.view) 에서 화면 펫(pettok.js)이 쓰는 것만 골라 낸다 — 기록 수·최근 10분 속도·한도 %·켜진 세션
    (폴더 이름·작업 중인지·토큰). 경로·모델·날짜별 집계는 넘기지 않는다. 못 읽으면 {"files": 0} → 펫 기능이 조용히 꺼진다."""
    if not isinstance(raw, dict) or not raw.get("files"):
        return {"files": 0}
    num = lambda x: x if isinstance(x, (int, float)) and not isinstance(x, bool) else 0      # noqa: E731
    m10 = ((raw.get("rate") or {}).get("m10")) or {}
    lim = raw.get("limits") or {}
    st = lambda s: {"pct": num(s.get("pct"))} if isinstance(s, dict) else None              # noqa: E731
    sessions = [{"id": str(s.get("id") or "")[:8], "name": _folder_name(s), "busy": bool(s.get("busy")),
                 "total": num(s.get("total")), "last": num(s.get("last"))}
                for s in (raw.get("sessions") or []) if isinstance(s, dict) and s.get("id")]
    return {"files": num(raw.get("files")) or 1,
            "rate": {"m10": {k: num(m10.get(k)) for k in ("input", "output", "cache_write")}},
            "limits": {"dayState": st(lim.get("dayState")), "monthState": st(lim.get("monthState"))},
            "sessions": sessions}


def token_projects(raw):
    """허브 /api/tokens 의 프로젝트별(이번 달·전체)에서 화면에 쓸 것만 — 폴더 이름과 네 가지 토큰 수. 경로는 넘기지 않는다."""
    if not isinstance(raw, dict):
        return None
    num = lambda x: x if isinstance(x, (int, float)) and not isinstance(x, bool) else 0      # noqa: E731
    keys = ("input", "output", "cache_write", "cache_read", "total")

    def plist(pp):
        return [dict({k: num(p.get(k)) for k in keys}, name=_folder_name(p)) for p in (pp or []) if isinstance(p, dict)]
    if "projects" not in raw:
        return None
    return {"projects": plist(raw.get("projects")), "projectsAll": plist(raw.get("projectsAll")),
            "from": str(raw.get("projectsAllFrom") or "") or None}


def token_projects_now(fetch=None, local=None):
    """허브가 있으면 허브 값, 없으면 이 PC 기록을 메신저가 직접(tokenlocal — 처음엔 읽는 중이라 scanning)."""
    try:
        if fetch:
            raw = fetch()
        else:
            import urllib.request
            with urllib.request.urlopen(HUB_TOKENS, timeout=5) as r:
                raw = json.loads(r.read().decode("utf-8"))
        v = token_projects(raw)
        if v is not None:
            return dict(v, source="hub")
    except Exception:
        pass
    try:
        v = token_projects((local or tokenlocal.project_snapshot)())
    except Exception:
        v = None
    return dict(v, source="local") if v is not None else {"scanning": True}


def pet_tokens_cached(fetch=None, local=None):
    """20초 동안은 받아 둔 것을. 허브가 있으면 허브 값, 허브가 없거나(이 메신저 혼자 도는 PC) 기록을 못 주면
    이 PC 의 Claude Code 기록을 직접 읽기만 해서(tokenlocal — 뒤쪽 스레드, 받아 둔 값을 바로). 그것도 없으면 {"files": 0}(조용히 꺼진다)."""
    with _pet_tok_lock:
        if time.time() - _pet_tok["at"] < PET_TOK_TTL:
            return _pet_tok["v"]
        try:
            if fetch:
                raw = fetch()
            else:
                import urllib.request
                with urllib.request.urlopen(HUB_TOKENS, timeout=5) as r:
                    raw = json.loads(r.read().decode("utf-8"))
            v = pet_tokens(raw)
        except Exception:
            v = {"files": 0}
        if not v.get("files"):
            try:
                v = pet_tokens((local or tokenlocal.snapshot)())
            except Exception:
                v = {"files": 0}
        _pet_tok.update(at=time.time(), v=v)
        return v


GATEWAY_GUESS = r"C:\swbins2\inbox"                       # 게이트웨이 PC 의 인박스 자리 — 있으면 쓰고, 없어도 된다


def _inbox_dir():
    """게이트웨이 PC 의 작업 인박스: --inbox 다음 값 → DISPATCH_INBOX → 게이트웨이 저장소 안에서 돌면 그 inbox(..\..\inbox)
    → (윈도우) 늘 쓰던 자리. 없으면 메일만으로 돈다(진행 상황 카드만 빠진다)."""
    a = sys.argv
    i = a.index("--inbox") + 1 if "--inbox" in a else 0
    v = a[i] if 0 < i < len(a) else os.environ.get("DISPATCH_INBOX", "")
    for cand in ((os.path.normpath(os.path.join(SRC, "../../inbox")),) if not FROZEN else ()) + ((GATEWAY_GUESS,) if IS_WIN else ()):
        if not v and os.path.isdir(os.path.join(cand, "jobs")):
            v = cand
    return os.path.normpath(v) if v else ""


INBOX = _inbox_dir()
GATEWAY_CFG = os.path.join(INBOX, "mail.local.json") if INBOX else ""
JOBS_DIR = os.path.join(INBOX, "jobs") if INBOX else ""
# Claude Code 가 세션마다 남기는 기록(한 일을 한 줄씩 바로 쓴다) — 워커가 돌리는 작업의 진행 상황을 여기서 읽는다
CLAUDE_PROJECTS = os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude"), "projects")
if IS_WIN:
    APPDATA = os.path.join(os.environ.get("APPDATA") or HERE, "DispatchChat")
    LOCALDATA = os.path.join(os.environ.get("LOCALAPPDATA") or HERE, "DispatchChat")
else:                                                      # 맥(리눅스도) — 설정·로그를 한 폴더에
    APPDATA = LOCALDATA = os.path.join(os.path.expanduser("~"), "Library", "Application Support", "DispatchChat") if IS_MAC \
        else os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config"), "DispatchChat")
OWN_CFG = os.path.join(APPDATA, "config.json")
LOG_PATH = os.path.join(LOCALDATA, "chat.log")
HIDDEN_PATH = os.path.join(LOCALDATA, "hidden.json")      # 화면에서 지운 대화(키 목록) — 메일은 그대로, 이 PC 목록에서만 숨긴다
TITLES_PATH = os.path.join(LOCALDATA, "titles.json")      # 12-23 손으로 바꾼 대화 이름 {key: 이름} — 이 PC 화면에서만
CLEARED_PATH = os.path.join(LOCALDATA, "cleared.json")    # 전체 지우기 시각 — 그 전에 끝난 대화를 숨긴다(새 글이 오면 다시 보임)
URGENT_PATH = os.path.join(LOCALDATA, "urgent.json")      # 🔥 급건 표시한 대화(키 목록) — 목록 맨 위
TEMPLATES_PATH = os.path.join(LOCALDATA, "templates.json")  # 📋 지시 템플릿(제목·본문, {{날짜}} 같은 빈칸) — 이 PC 에만
SNIPPETS_PATH = os.path.join(LOCALDATA, "snippets.json")  # 📝 저장해 두는 답(글 목록) — 없으면 기본 몇 개
KEY_RE = re.compile(r"\s*\[k:[^\]\s]{1,64}\]\s*$")       # 폰이 제목 끝에 붙이는 암호 단어 — 화면에는 안 보인다
BODY_KEY_RE = re.compile(r"^[ \t]*\[k:[^\]\s]{1,64}\][ \t\r]*$", re.M)   # 폰(Gmail) 페이지는 본문 마지막 줄에 붙인다
PORT = int(os.environ.get("DISPATCH_CHAT_PORT") or 8620)   # 그 PC 에서 8620 이 이미 쓰이면 바꿔 띄운다

# 회사 값 — 이 코드는 어느 회사든 같고, 회사마다 다른 것(메일 서버·Jira 접두어·설정 화면 프리셋)만 옆의 company.json 에 둔다.
# 공개 저장소(swbins1)에는 그 파일이 없고(설정 화면에서 넣는다), 회사 저장소(swbins2)에는 담겨 있다. exe 에도 있으면 같이 묶인다.
def read_json_quiet(path):
    """있으면 JSON, 없거나 깨졌으면 None(로그 없이 — 모듈을 읽는 중에도 부른다)."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


COMPANY = read_json_quiet(os.path.join(RES, "company.json")) or {}

DEFAULTS = {
    "user": "", "login_user": "", "password_enc": "",
    "imap_host": "", "imap_port": 993, "imap_mode": "ssl",                 # 서버는 설정 화면에서 — 메일 주소를 넣으면 알려진 곳은 채워진다
    "smtp_host": "", "smtp_port": 587, "smtp_mode": "starttls",
    # 보내는 방법: smtp = 실제 발송(내게 보내기). append = 받은편지함에 바로 써 넣기(발송이 막힌 곳에서)
    "send_mode": "smtp",
    # 내가 나에게 보낸 메일은 메일 규칙이 'Inbox.본인' 으로 옮긴다 — 게이트웨이와 같은 두 폴더를 본다
    "folders": ["INBOX", "Inbox.본인"],
    "tags": ["#c", "c"], "write_tags": ["#cw", "cw"],
    "workdir_keys": [],                                                   # 지시에 @키 로 고를 폴더 이름(게이트웨이 PC 면 그 설정에서)
    "jira_prefix": "",
    "run_jira_url": "",                                                     # 직접 실행 Jira 처리 — 회사 값 jira_url 이 있으면 그것(각자 토큰만 넣게)
    # Jira 새 티켓 감시(jira_watch.py) 제외 규칙 — 회사마다 다르니 코드 기본값은 비우고 company.json 에 둔다
    "jira_watch_exclude_account": "", "jira_watch_exclude_linked": "",
    "lookback_days": 14,
    "poll_sec": 20,
}
DEFAULTS.update({k: COMPANY[k] for k in ("imap_host", "imap_port", "imap_mode", "smtp_host", "smtp_port", "smtp_mode", "jira_prefix",
                                         "jira_watch_exclude_account", "jira_watch_exclude_linked")
                 if COMPANY.get(k) not in (None, "")})
if COMPANY.get("jira_url"):
    DEFAULTS["run_jira_url"] = str(COMPANY["jira_url"]).rstrip("/")

for _s in (sys.stdout, sys.stderr):
    try:
        if _s is not None:
            _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def log(msg):
    line = "[%s] %s" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg)
    try:
        os.makedirs(LOCALDATA, exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass
    if sys.stdout is not None:
        try:
            print(line, flush=True)
        except Exception:
            pass


def read_json(path):
    return safeio.load(path)                                 # 메모장·PowerShell 이 붙인 BOM 도 읽는다


def write_json(path, obj):
    safeio.dump(path, obj, indent=2)


# ----------------------------------------------------------------- 비밀번호 보관
# 윈도우는 DPAPI(그 PC 사용자만 풀 수 있다, mail-gateway.py 와 같은 코드), 맥은 키체인(설정 파일엔 표식만 남는다).

KEYCHAIN_MARK = "keychain"
KEYCHAIN_SERVICE = "DispatchChat"


def protect_secret(text, account="mail"):
    """account — 키체인 항목 이름(메일 비밀번호 'mail', Jira 토큰 'jira'). 표식은 'keychain' / 'keychain:jira'."""
    if IS_WIN:
        return dpapi_protect(text)
    if IS_MAC:
        r = subprocess.run(["security", "add-generic-password", "-U", "-s", KEYCHAIN_SERVICE, "-a", account, "-w", text],
                           capture_output=True, text=True)
        if r.returncode:
            raise OSError("키체인에 넣지 못했습니다 — %s" % (r.stderr or r.stdout).strip())
        return KEYCHAIN_MARK if account == "mail" else "%s:%s" % (KEYCHAIN_MARK, account)
    raise OSError("비밀번호를 안전하게 둘 곳이 없습니다(윈도우·맥만 됩니다)")


def unprotect_secret(enc):
    if enc == KEYCHAIN_MARK or enc.startswith(KEYCHAIN_MARK + ":"):
        account = enc.partition(":")[2] or "mail"
        r = subprocess.run(["security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-a", account, "-w"],
                           capture_output=True, text=True)
        if r.returncode:
            raise OSError("키체인에서 비밀번호를 찾지 못했습니다 — 계정을 다시 넣어 주세요.")
        return r.stdout.rstrip("\n")
    if not IS_WIN:
        raise OSError("윈도우에서 만든 설정입니다 — 이 PC 에서 계정을 다시 넣어 주세요.")
    return dpapi_unprotect(enc)


if IS_WIN:
    class _Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data):
    buf = ctypes.create_string_buffer(data, len(data))
    return _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def dpapi_protect(text):
    blob_in, _keep = _blob(text.encode("utf-8"))
    blob_out = _Blob()
    if not ctypes.windll.crypt32.CryptProtectData(ctypes.byref(blob_in), "DispatchChat", None, None, None, 0, ctypes.byref(blob_out)):
        raise OSError("CryptProtectData 실패")
    try:
        return base64.b64encode(ctypes.string_at(blob_out.pbData, blob_out.cbData)).decode("ascii")
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


def dpapi_unprotect(b64):
    blob_in, _keep = _blob(base64.b64decode(b64))
    blob_out = _Blob()
    if not ctypes.windll.crypt32.CryptUnprotectData(ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out)):
        raise OSError("CryptUnprotectData 실패 — 다른 사용자/PC 에서 만든 설정입니다. 계정을 다시 넣어 주세요.")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData).decode("utf-8")
    finally:
        ctypes.windll.kernel32.LocalFree(blob_out.pbData)


# ----------------------------------------------------------------- 설정

LOCAL_DIR = os.path.join(LOCALDATA, "localbox")               # 메일 없이 쓸 때의 대화함
LOCAL_DAYS = 365


def load_cfg():
    """(설정, 출처). 게이트웨이 인박스를 받았으면 그 계정을, 아니면 이 PC 의 앱 설정을 쓴다."""
    cfg = dict(DEFAULTS)
    own = read_json(OWN_CFG) or {}
    gw = read_json(GATEWAY_CFG) if GATEWAY_CFG and not own.get("user") else None
    src = "own"
    if gw and gw.get("user"):
        src = "gateway"
        for k in ("user", "login_user", "password_enc", "imap_host", "imap_port", "imap_mode",
                  "smtp_host", "smtp_port", "smtp_mode", "folders", "tags", "write_tags", "jira_prefix"):
            if gw.get(k) not in (None, ""):
                cfg[k] = gw[k]
        if isinstance(gw.get("workdir_keys"), dict):
            # 기본 폴더(default_workdir)와 같은 곳·이미 나온 곳을 가리키는 키는 칩에서 뺀다 — 기본 폴더 칩에 그 이름을 붙인다
            norm = lambda p: os.path.normcase(os.path.normpath(str(p or ""))).rstrip("\\/")
            home, seen, keys = norm(gw.get("default_workdir")), set(), []
            for k, p in gw["workdir_keys"].items():
                if norm(p) == home and home:
                    cfg.setdefault("default_label", k)
                elif norm(p) not in seen:
                    seen.add(norm(p))
                    keys.append(k)
            cfg["workdir_keys"] = keys
            if gw.get("default_workdir"):
                cfg["default_path"] = gw["default_workdir"]
    cfg.update({k: v for k, v in own.items() if v not in (None, "")})
    if own.get("local") and not cfg.get("user"):                # 메일 없이 이 PC 에서만(12-16) — 메일함 자리에 이 PC 폴더(localbox)를 쓴다
        cfg.update(user=localbox.USER, login_user="", password_enc="local", key_word="", require_word_all=False, folders=["INBOX"],
                   send_mode="append", mail_via="local", poll_sec=5, lookback_days=LOCAL_DAYS)
        return cfg, "own"
    # 게이트웨이 PC 면 — 앱 설정에 같은 회사 계정을 따로 넣어 둔 경우(src=own)도 — 회사 메일이 막혔을 때 Gmail 로
    fb = gw if src == "gateway" else (read_json(GATEWAY_CFG) if GATEWAY_CFG else None)
    same = fb and str(fb.get("user") or "").strip().lower() == str(cfg.get("user") or "").strip().lower()
    if same:                                                    # 봇 메일을 보낼 수 있는 내 주소 — own_bot 이 본다
        cfg["own_addrs"] = [fb.get("user"), (fb.get("gmail") or {}).get("user")]
    if not webmail_fallback(cfg) and same:
        gmail_fallback(cfg, fb)
    return cfg, src


def _webmail_module():
    """portal_webmail.py(게이트웨이 저장소 맨 위)를 불러온다. 없으면(배포판 등) None."""
    for d in ([os.path.dirname(INBOX)] if INBOX else []) + ([os.path.normpath(os.path.join(SRC, "..", ".."))] if not FROZEN else []):
        if d and os.path.isfile(os.path.join(d, "portal_webmail.py")):
            if d not in sys.path:
                sys.path.insert(0, d)
            try:
                import portal_webmail
                return portal_webmail
            except Exception as e:
                log("[메일] 웹메일 모듈을 못 불렀습니다 — %s" % e)
                return None
    return None


def webmail_fallback(cfg):
    """회사 메일 서버(IMAP)가 막혔고 company.json 에 웹메일 포털(webmail_portal)이 있으면 그 웹메일 API 로 같은 계정을 읽고
    쓴다(보내기는 받은편지함에 써 넣기). 게이트웨이도 같은 길로 회사 메일함을 쓰므로 대화·결과가 그대로 보인다. 됐으면 True."""
    portal = str(COMPANY.get("webmail_portal") or cfg.get("webmail_portal") or "").strip()
    if not portal or not cfg.get("imap_host") or not cfg.get("password_enc") or not cfg.get("user"):
        return False
    if reachable(cfg["imap_host"], cfg.get("imap_port") or 993):
        return False
    if _webmail_module() is None:
        return False
    cfg.update(webmail_portal=portal, send_mode="append", mail_via="webmail")
    return True


_REACH = {}                                                  # (호스트, 포트) → (시각, 닿는가)


def reachable(host, port, ttl=60):
    """메일 서버에 TCP 로 닿는가(60초 기억). 연결 거부·시간 초과면 False — 이름 풀이가 안 되는 것도 False."""
    key = (str(host), int(port or 0))
    hit = _REACH.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    try:
        socket.create_connection(key, timeout=4).close()
        ok = True
    except OSError:
        ok = False
    if hit is None or hit[1] != ok:
        log("[메일] %s:%s %s" % (key[0], key[1], "다시 닿음" if ok else "안 닿음"))
    _REACH[key] = (time.time(), ok)
    return ok


def gmail_fallback(cfg, gw):
    """게이트웨이 PC 에서 회사 메일 서버(IMAP)가 막혔으면 게이트웨이에 등록된 Gmail(mail.local.json 의 gmail — 앱 비밀번호,
    keyed_senders 의 그 주소 단어)로 읽고 보낸다. 게이트웨이는 Gmail 받은편지함의 '자기가 보낸 + 암호 단어' 메일을 지시로 받고,
    회신은 폰 주소(= 이 Gmail)로 보내므로 대화가 이어진다. 회사 모드 폴더의 일은 이쪽엔 '끝남' 알림만 온다(내용은 회사 메일함).
    2026-12 회사 메일 서버가 IMAP·SMTP 연결을 거부했을 때 붙였다. 회사 서버가 다시 닿으면 저절로 돌아간다."""
    g = gw.get("gmail") or {}
    user = str(g.get("user") or "").strip().lower()
    if not user or not g.get("password_enc") or not cfg.get("imap_host"):
        return
    if reachable(cfg["imap_host"], cfg.get("imap_port") or 993):
        return
    ks = {str(a).strip().lower(): str(w).strip() for a, w in (gw.get("keyed_senders") or {}).items()}
    if not ks.get(user):
        return                                               # 게이트웨이가 이 Gmail 의 지시를 받지 않는다
    cfg.update(user=user, login_user="", password_enc=g["password_enc"],
               imap_host="imap.gmail.com", imap_port=993, imap_mode="ssl",
               smtp_host="smtp.gmail.com", smtp_port=465, smtp_mode="ssl",
               send_mode="smtp", folders=g.get("folders") or ["INBOX"], key_word=ks[user], mail_via="gmail")


def folders_info():
    """⚙ 작업 폴더 칸 — 게이트웨이 설정을 따르는 메신저면 그 기본 폴더·키=폴더(고칠 수 있음). 아니면 직접 실행 칸을 쓴다."""
    _cfg, src = load_cfg()
    if src != "gateway" or not GATEWAY_CFG:
        return {"mode": "own"}
    gw = read_json(GATEWAY_CFG) or {}
    keys = gw.get("workdir_keys") if isinstance(gw.get("workdir_keys"), dict) else {}
    return {"mode": "gateway", "workdir": gw.get("default_workdir") or "", "file": GATEWAY_CFG,
            "dirs": "\n".join("%s=%s" % kv for kv in keys.items()),
            "company": gw.get("company_workdirs"),
            "setup": "\n".join("%s=%s" % kv for kv in (gw.get("folder_setup") or {}).items()) if isinstance(gw.get("folder_setup"), dict) else ""}


def save_gateway_folders(data):
    """게이트웨이 설정(mail.local.json)의 기본 폴더·키=폴더를 고친다 — 게이트웨이는 폴링마다 설정을 다시 읽어 바로 따른다.
    회사 모드(company_workdirs)를 따로 안 정했으면 기본 폴더를 따라가므로, 기본 폴더를 바꿀 때 옛 기본 폴더를 회사 폴더로 박아 둔다
    (폰으로 회사 소스가 나가지 않게 막던 폴더가 조용히 바뀌지 않게)."""
    if load_cfg()[1] != "gateway" or not GATEWAY_CFG:
        raise ValueError("게이트웨이 설정을 따르는 메신저가 아닙니다 — 아래 '이 PC 에서 직접 실행' 칸에서 폴더를 정하세요.")
    wd = str(data.get("workdir") or "").strip()
    if not wd or not os.path.isdir(wd):
        raise ValueError("기본 폴더가 없습니다: %s" % (wd or "(비어 있음)"))
    dirs = chat_runner.parse_dirs(data.get("dirs"))
    with open(GATEWAY_CFG, "rb") as f:
        raw = f.read()
    gw = json.loads(raw.decode("utf-8-sig"))
    old, new = gw.get("default_workdir") or "", os.path.abspath(wd)
    same = lambda a, b: os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))
    note = ""
    if old and not same(old, new) and gw.get("company_workdirs") is None:
        gw["company_workdirs"] = [old]
        note = "회사 모드 폴더는 옛 기본 폴더(%s) 그대로 둡니다." % old
    gw["default_workdir"], gw["workdir_keys"] = new, dirs
    if "setup" in data:                                     # ⑧ 폴더별 시작 명령 — 게이트웨이가 작업에 setup_cmd 로 실어 워커가 돌린다
        gw["folder_setup"] = chat_runner.parse_setup(data.get("setup"), list(dirs) + ["default"])
    txt = json.dumps(gw, ensure_ascii=False, indent=2) + "\n"
    tmp = GATEWAY_CFG + ".tmp"
    with open(tmp, "wb") as f:
        f.write((b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b"") + txt.encode("utf-8"))
    os.replace(tmp, GATEWAY_CFG)
    log("[폴더] 게이트웨이 작업 폴더를 바꿨습니다 — 기본 %s · 키 %s%s" % (new, ", ".join(dirs) or "없음", " · " + note if note else ""))
    return dict(folders_info(), note=note)


def default_folder(cfg, active):
    """(이름, 경로) — 폴더를 고르지 않은 지시가 도는 곳. 직접 실행 중이면 그 기본 작업 폴더, 게이트웨이면 default_workdir."""
    path = (cfg.get("run_workdir") if active else cfg.get("default_path")) or ""
    label = "" if active else (cfg.get("default_label") or "")
    return label or os.path.basename(str(path).rstrip("\\/")), path


def password(cfg):
    if cfg.get("mail_via") == "local":
        return ""
    return unprotect_secret(cfg["password_enc"]) if cfg.get("password_enc") else ""


# ----------------------------------------------------------------- 메일 연결

def imap_utf7_decode(s):
    out, i = [], 0
    while i < len(s):
        if s[i] == "&":
            j = s.find("-", i)
            if j < 0:
                out.append(s[i:])
                break
            if j == i + 1:
                out.append("&")
            else:
                chunk = s[i + 1:j].replace(",", "/")
                try:
                    out.append(base64.b64decode(chunk + "=" * ((4 - len(chunk) % 4) % 4)).decode("utf-16-be"))
                except Exception:
                    out.append(s[i:j + 1])
            i = j + 1
        else:
            out.append(s[i])
            i += 1
    return "".join(out)


def resolve_folders(m, wanted):
    typ, boxes = m.list()
    actual = []
    for b in (boxes or []):
        mt = re.search(r'"([^"]*)"\s*$', b.decode("utf-8", "replace"))
        if mt and mt.group(1) not in (".", ""):
            actual.append(mt.group(1))
    out = []
    for w in wanted:
        for a in actual:
            if a == w or a.lower() == w.lower() or imap_utf7_decode(a).lower() == w.lower():
                if a not in out:
                    out.append(a)
                break
    return out or ["INBOX"]


def login_id(cfg):
    return cfg.get("login_user") or cfg["user"]


def imap_connect(cfg, pw):
    if cfg.get("mail_via") == "local":                      # 메일 없이 — 이 PC 폴더
        return localbox.LocalBox(LOCAL_DIR)
    if cfg.get("mail_via") == "webmail":                    # 회사 IMAP 이 막혀 웹메일 API 로(webmail_fallback)
        return _webmail_module().WebMail(cfg["webmail_portal"], login_id(cfg), pw)
    ctx = ssl.create_default_context()
    if cfg.get("imap_mode", "ssl") == "ssl":
        m = imaplib.IMAP4_SSL(cfg["imap_host"], int(cfg["imap_port"]), ssl_context=ctx, timeout=20)
    else:
        m = imaplib.IMAP4(cfg["imap_host"], int(cfg["imap_port"]), timeout=20)
        if cfg.get("imap_mode") == "starttls":
            m.starttls(ctx)
    m.login(login_id(cfg), pw)
    return m


def smtp_send(cfg, pw, msg):
    if cfg.get("mail_via") == "local":
        raise ValueError("메일 계정이 없어 보낼 수 없습니다 — 설정에서 메일을 연결하세요")
    if cfg.get("mail_via") == "webmail":                    # 회사 SMTP 도 막혔다 — 웹메일 보내기로(직접 넣은 헤더·첨부는 빠진다)
        return _webmail_module().WebSMTP(cfg["webmail_portal"], login_id(cfg), pw).send_message(msg)
    ctx = ssl.create_default_context()
    if cfg.get("smtp_mode") == "ssl":
        s = smtplib.SMTP_SSL(cfg["smtp_host"], int(cfg["smtp_port"]), context=ctx, timeout=30)
    else:
        s = smtplib.SMTP(cfg["smtp_host"], int(cfg["smtp_port"]), timeout=30)
        s.ehlo()
        if cfg.get("smtp_mode", "starttls") == "starttls":
            s.starttls(context=ctx)
            s.ehlo()
    try:
        s.login(login_id(cfg), pw)
        s.send_message(msg)
    finally:
        try:
            s.quit()
        except Exception:
            pass


# ----------------------------------------------------------------- 메일 → 대화

THREAD_RE = re.compile(r"\[T(\d{1,6})\]")
REPLY_PREFIX_RE = re.compile(r"(?i)^\s*(re|fw|fwd|회신|답장)\s*[:：]\s*")
# 서명·인용 머리줄(아이폰 '2026. 10. 6. 오후 4:12, 이름 <a@b> 작성:' 포함) — mail-gateway.SIG_RE 와 같은 규칙
SIG_RE = re.compile(
    r"(?m)^\s*(--\s*$|보낸 사람:|보낸사람:|From:|-----Original Message-----|iPhone에서 보냄|내 iPhone에서 보냄|나의 iPhone에서 보냄|"
    r"Sent from my |Get Outlook for |\d{4}\.\s*\d{1,2}\.\s*\d{1,2}\..*작성:\s*$|On .+ wrote:\s*$)")
ASK_SPLIT = "─" * 16


def decode_hdr(raw):
    if not raw:
        return ""
    out = []
    for part, cs in email.header.decode_header(str(raw)):
        out.append(part.decode(cs or "utf-8", "replace") if isinstance(part, bytes) else part)
    return "".join(out).replace("\r", "").replace("\n", " ").strip()


def strip_re(subject):
    s = subject
    for _ in range(5):
        n = REPLY_PREFIX_RE.sub("", s)
        if n == s:
            break
        s = n
    return s.strip()


def match_tag(subject, cfg):
    cands = [(t, "write") for t in cfg.get("write_tags") or []] + [(t, "read") for t in cfg.get("tags") or []]
    for t, mode in sorted(cands, key=lambda x: len(x[0]), reverse=True):
        if subject == t or (subject.startswith(t) and subject[len(t):len(t) + 1].isspace()):
            return t, mode
    return None, None


def plain_body(msg):
    def payload(part):
        try:
            data = part.get_payload(decode=True) or b""
            return data.decode(part.get_content_charset() or "utf-8", "replace")
        except Exception:
            return ""
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain" and "attachment" not in str(part.get("Content-Disposition", "")):
                return payload(part)
        for part in msg.walk():
            if part.get_content_type() == "text/html":
                return re.sub(r"<[^>]+>", " ", payload(part))
        return ""
    return payload(msg)


def said_text(body):
    """사람이 쓴 메일에서 새로 쓴 부분만(서명·인용 아래, '>' 줄 버림)."""
    body = (body or "").replace("\r", "")
    cut = SIG_RE.search(body)
    if cut:
        body = body[:cut.start()]
    return "\n".join(l for l in body.splitlines() if not l.lstrip().startswith(">")).strip()


def bot_parts(body):
    """봇 회신 글자 본문 → (본문, 꼬리말). 맨 위 ☐ 선택지 줄은 X-Dispatch-Ask 로 따로 받으므로 뗀다."""
    body = (body or "").replace("\r", "")
    if ASK_SPLIT in body:
        body = body.split(ASK_SPLIT, 1)[1]
    i = body.rfind("\n--\n")
    text, foot = (body[:i], body[i + 4:]) if i >= 0 else (body, "")
    return text.strip(), foot.strip()


def own_bot(msg, cfg):
    """봇 표식이 붙은 메일이 정말 내 쪽(게이트웨이·메신저)이 보낸 것인가 — 표식은 누구나 붙일 수 있다(2026-12-29 보안 점검).
    From 이 정확히 하나이고 내 주소일 때만. 받는 서버가 맨 위에 dmarc=fail 이라고 적었으면 내 주소라도 아니다."""
    addrs = [a.lower() for _n, a in email.utils.getaddresses([str(v) for v in msg.get_all("From") or []]) if a]
    mine = {str(a).strip().lower() for a in [cfg.get("user"), cfg.get("login_user")] + list(cfg.get("own_addrs") or []) if a}
    if len(addrs) != 1 or addrs[0] not in mine:
        return False
    return "dmarc=fail" not in str((msg.get_all("Authentication-Results") or [""])[0]).lower()


def parse_message(raw, cfg):
    """메일 원문 → 대화 메시지 dict. 지시 태그로 시작하지 않는 메일이면 None."""
    msg = email.message_from_bytes(raw)
    subject = decode_hdr(msg.get("Subject"))
    clean = KEY_RE.sub("", strip_re(subject))
    tag, mode = match_tag(clean, cfg)
    if not tag:
        return None
    try:
        ts = email.utils.parsedate_to_datetime(msg.get("Date")).timestamp()
    except Exception:
        ts = time.time()
    refs = re.findall(r"<[^<>]+>", " ".join(str(msg.get(h) or "") for h in ("In-Reply-To", "References")))
    body = BODY_KEY_RE.sub("", plain_body(msg))
    tm = THREAD_RE.search(clean)
    th = decode_hdr(msg.get("X-Dispatch-Thread"))
    thread = int(th if th.isdigit() else (tm.group(1) if tm else 0)) or None
    rest = THREAD_RE.sub("", clean[len(tag):]).strip()
    is_bot = msg.get("X-Dispatch") == "bot" or (
        subject.lower().startswith("re:") and "\n--\n" in body.replace("\r", "") and "작업 폴더 " in body)
    m = {"id": (msg.get("Message-ID") or "").strip(), "ts": ts, "subject": clean, "rest": rest, "mode": mode, "tag": tag,
         "thread": thread, "refs": refs, "bot": is_bot}
    if is_bot:
        m["kind"] = msg.get("X-Dispatch-Kind") or ("confirm" if "실행 전에 확인합니다" in body else "reply")
        m["status"] = msg.get("X-Dispatch-Status") or ""
        m["text"], m["foot"] = bot_parts(body)
        ask = None
        if msg.get("X-Dispatch-Ask"):
            try:
                # 긴 헤더는 메일 규칙대로 =?utf-8?q?…?= 로 접혀 오므로 먼저 푼다
                ask = json.loads(base64.b64decode(re.sub(r"\s+", "", decode_hdr(msg["X-Dispatch-Ask"]))).decode("utf-8"))
            except Exception:
                ask = None
        m["ask"] = ask
        if not own_bot(msg, cfg):                # 남이 보낸 가짜 질문·답 — 누를 단추를 주지 않고 그렇다고 적는다
            m.update(ask=None, kind="reply", status="", text="⚠ 내 주소에서 온 답이 아닙니다 — 믿지 마세요.\n\n" + m["text"])
    else:
        said = said_text(body)
        is_reply = subject.lower().startswith("re:") or tm is not None
        # 첫 지시는 제목+본문이 지시문이고, 이어지는 말은 본문이 곧 말이다(비면 제목)
        m["text"] = said if (is_reply and said) else "\n".join(x for x in (rest, said) if x).strip()
    return m


def build_threads(msgs, jobs=None, by_mid=None):
    """메시지들을 대화방으로 묶는다. 번호가 아직 없는 첫 지시는 그 지시에 답한 봇 메일(In-Reply-To)로 번호를 찾는다.
    게이트웨이 PC 에선 접수된 작업도 본다 — jobs: 번호 → {id, status}, by_mid: 지시 메일 Message-ID → {id, status, thread}.
    게이트웨이는 번호를 회신할 때 붙이므로 첫 지시는 일하는 내내 번호가 없다 — 그래도 작업 id 로 '작업 중'·진행 카드가 붙는다."""
    # 접수 신호(X-Dispatch-Kind: ack — PC 가 지시를 받았다는 표시)는 말풍선이 아니다. 가리키는 내 말을 '대기' 로만 바꾼다
    # 진행 메일(progress — 몇 분 넘게 걸리는 일의 중간 한 줄)도 답이 아니다(완료·번호·안 읽음에 안 셈). 가리키는 내 말을 '작업 중' 으로 두고
    # 그 한 줄만 대화에 붙인다(t["progress"]) — 최종 답이 오면 마지막 말이 봇 답이 되어 사라진다
    signal = ("ack", "progress")
    acked = {r for m in msgs if m.get("bot") and m.get("kind") in signal for r in m.get("refs") or []}
    progress = {}
    for m in sorted((m for m in msgs if m.get("bot") and m.get("kind") == "progress"), key=lambda x: x["ts"]):
        for r in m.get("refs") or []:
            progress[r] = m
    sigs = [m for m in msgs if m.get("bot") and m.get("kind") in signal]      # 상세 패널 활동 기록용(접수·진행 시각)
    msgs = [m for m in msgs if not (m.get("bot") and m.get("kind") in signal)]
    by_id = {m["id"]: m for m in msgs if m["id"]}
    jobs, by_mid = jobs or {}, by_mid or {}
    for m in msgs:
        j = by_mid.get(m["id"])
        if j and j.get("thread") and not m["thread"]:
            m["thread"] = j["thread"]
    for m in msgs:                               # 봇 회신이 가리키는 원본 지시에 번호를 물려준다
        if m["thread"]:
            for r in m["refs"]:
                o = by_id.get(r)
                if o and not o["thread"]:
                    o["thread"] = m["thread"]
    threads = {}
    for m in sorted(msgs, key=lambda x: x["ts"]):
        key = "T%d" % m["thread"] if m["thread"] else "m:" + (m["id"] or str(m["ts"]))
        if not m["thread"] and m["bot"]:
            continue                             # 번호 없는 옛 봇 메일은 붙일 곳이 없다
        t = threads.setdefault(key, {"key": key, "no": m["thread"], "msgs": [], "mode": m["mode"], "tag": m["tag"], "title": ""})
        t["msgs"].append(m)
        if m["mode"] == "write":
            t["mode"], t["tag"] = "write", m["tag"]
    out = []
    for t in threads.values():
        first = next((m for m in t["msgs"] if not m["bot"]), None)
        title = (first["text"].split("\n", 1)[0] if first else "") or (t["msgs"][0]["rest"] if t["msgs"] else "")
        title = re.sub(r"^@\w+\s+", "", title)          # 제목에선 작업 폴더 표시(@hub)를 뺀다
        t["title"] = re.sub(r"^\[Jira 자동화\]\s*", "Jira · ", title)[:80] or "(제목 없음)"
        last = t["msgs"][-1]
        pm = None if last["bot"] or not last["id"] else progress.get(last["id"])
        if last["bot"]:
            if last.get("kind") == "confirm":
                st = "confirm"
            elif last.get("status") == "error":
                st = "error"
            elif last.get("ask"):
                st = "ask"
            else:
                st = "done"
        else:
            st = "running" if pm else "queued" if last["id"] and last["id"] in acked else "sent"
        job = jobs.get(t["no"]) if t["no"] else None
        if not job:                              # 번호가 아직 없는 첫 지시 — 그 메일로 접수된 작업
            job = next((by_mid[m["id"]] for m in t["msgs"] if not m["bot"] and m["id"] in by_mid), None)
        if isinstance(job, str):                 # 옛 호출 방식(번호 → 상태 문자열)도 받는다
            job = {"status": job}
        if job and job.get("status") in ("queued", "running"):
            st = job["status"]
        t["job"] = (job or {}).get("id") or ""
        mine = {m["id"] for m in t["msgs"] if not m["bot"] and m["id"]}
        t["events"] = [{"ts": x["ts"], "k": x["kind"], "text": (x.get("text") or "").split("\n", 1)[0][:120]}
                       for x in sigs if mine & set(x.get("refs") or [])]
        t["status"] = st
        t["progress"] = (pm.get("text") or "").split("\n", 1)[0][:160] if pm and st in ("sent", "queued", "running") else ""
        t["ts"] = last["ts"]
        t["ask"] = last.get("ask") if last["bot"] else None
        t["last"] = (last["text"] or "").split("\n", 1)[0][:90]
        t["last_bot"] = last["bot"]
        t["reply_to"] = next((m["id"] for m in reversed(t["msgs"]) if m["bot"] and m["id"]), "")
        out.append(t)
    out.sort(key=lambda x: x["ts"], reverse=True)
    return out


def search_threads(threads, q):
    """대화 찾기 — 낱말을 모두 담은 대화의 key(제목·번호·주고받은 말 어디든, 대소문자 무시)."""
    words = (q or "").lower().split()
    if not words:
        return [t["key"] for t in threads]
    out = []
    for t in threads:
        hay = " ".join([t.get("title") or "", t.get("title0") or "", "t%s" % t["no"] if t.get("no") else ""] +
                       [m.get("text") or "" for m in t.get("msgs") or []]).lower()
        if all(w in hay for w in words):
            out.append(t["key"])
    return out


def jobs_dir():
    """진행 상황을 읽을 작업 폴더 — 게이트웨이 PC 면 그 inbox/jobs, '이 PC 에서 직접 실행' 이 켜져 있으면 그 작업 폴더, 아니면 ""."""
    if JOBS_DIR:
        return JOBS_DIR
    return RUNNER.jobs_dir if RUNNER.on() else ""


def port_roots():
    """포트를 셀 작업 → [pid…] — 일하는 중인 작업의 claude 본체 · 따로 돌리기 「▶ 실행」으로 띄운 서버(최근 80개 작업에서)."""
    out, runs = {}, wtscript._load("wt-ports.json", {})
    for d in {x for x in (jobs_dir(), getattr(RUNNER, "jobs_dir", "")) if x}:
        try:
            names = sorted((n for n in os.listdir(d) if n.endswith(".json")), reverse=True)[:80]
        except OSError:
            continue
        for fn in names:
            j = read_json_quiet(os.path.join(d, fn))
            if not isinstance(j, dict) or not j.get("id"):
                continue
            roots = []
            if j.get("status") == "running" and str(j.get("claude_pid") or "").isdigit():
                roots.append(int(j["claude_pid"]))
            wt = j.get("wt")
            if isinstance(wt, dict) and wt.get("path"):
                pid = (runs.get(wtscript._key(wt["path"])) or {}).get("pid")
                if pid and wtscript._alive(pid):
                    roots.append(int(pid))
            if roots:
                out[j["id"]] = roots
    return out


def local_jobs():
    """이 PC 에서 돌면 작업 인박스(최근 80개)를 읽어 (번호 → 작업, 지시 메일 Message-ID → 작업)을 돌려준다.
    작업은 {id, status, thread} 만. 다른 PC 에선 둘 다 빈 것."""
    by_no, by_mid = {}, {}
    jd = jobs_dir()
    try:
        names = sorted(os.listdir(jd), reverse=True)[:80] if jd else []
    except OSError:
        return by_no, by_mid
    for fn in names:
        j = read_json(os.path.join(jd, fn)) if fn.endswith(".json") else None
        if not j or not j.get("id"):
            continue
        brief = {"id": j["id"], "status": j.get("status"), "thread": j.get("thread")}
        if j.get("thread"):
            by_no.setdefault(j["thread"], brief)
        if j.get("mail_msgid"):
            by_mid.setdefault(j["mail_msgid"], brief)
    return by_no, by_mid


def tool_line(name, inp):
    """도구 호출 한 줄 요약 — Bash 는 설명(없으면 명령), 파일 도구는 경로, 할 일 목록은 지금 하는 항목."""
    inp = inp if isinstance(inp, dict) else {}
    if name == "TodoWrite":
        todos = inp.get("todos") or []
        now = next((t for t in todos if isinstance(t, dict) and t.get("status") == "in_progress"), None)
        done = sum(1 for t in todos if isinstance(t, dict) and t.get("status") == "completed")
        return "할 일 %d/%d%s" % (done, len(todos), (" — " + str(now.get("activeForm") or now.get("content") or "")) if now else "")
    for k in ("description", "command", "file_path", "notebook_path", "pattern", "url", "query", "skill", "prompt", "path"):
        v = inp.get(k)
        if isinstance(v, str) and v.strip():
            return re.sub(r"\s+", " ", v.strip())[:160]
    return ""


DETAIL_MAX = 2000                                     # 자세히 보기 한 칸의 글자 수 — 2초마다 다시 받으니 너무 크게 두지 않는다


def _clip(text, n=DETAIL_MAX):
    text = str(text or "")
    return text if len(text) <= n else text[:n] + "\n… (%d자 더)" % (len(text) - n)


def tool_detail(name, inp):
    """도구에 넘긴 전체 입력 — 고친 내용은 -/+ 줄로, 나머지는 값 그대로(긴 건 자른다)."""
    inp = inp if isinstance(inp, dict) else {}
    if name in ("Edit", "MultiEdit") and ("old_string" in inp or "new_string" in inp):
        old, new = str(inp.get("old_string") or ""), str(inp.get("new_string") or "")
        return _clip("%s\n%s\n%s" % (inp.get("file_path") or "", "\n".join("- " + l for l in old.splitlines()),
                                      "\n".join("+ " + l for l in new.splitlines())))
    if name == "Write":
        return _clip("%s\n%s" % (inp.get("file_path") or "", inp.get("content") or ""))
    if name == "TodoWrite":
        marks = {"completed": "✓", "in_progress": "▶", "pending": "·"}
        return _clip("\n".join("%s %s" % (marks.get(t.get("status"), "·"), t.get("content") or "")
                               for t in inp.get("todos") or [] if isinstance(t, dict)))
    if len(inp) == 1 and isinstance(next(iter(inp.values())), str):
        return _clip(next(iter(inp.values())))
    return _clip("\n".join("%s: %s" % (k, v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)) for k, v in inp.items()))


def result_text(content):
    """tool_result 의 내용 — 문자열이거나 {type:text} 조각 목록."""
    if isinstance(content, list):
        content = "\n".join(str(x.get("text") or "") for x in content if isinstance(x, dict) and x.get("type") == "text")
    return _clip(content)


def _ts(iso):
    """세션 기록의 시각(UTC, ...Z) → epoch 초."""
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


WRITE_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")


def changed_file(name, inp):
    """파일을 고치는 도구면 그 파일 경로(아니면 빈 값)."""
    inp = inp if isinstance(inp, dict) else {}
    return str(inp.get("file_path") or inp.get("notebook_path") or "") if name in WRITE_TOOLS else ""


def read_file(name, inp):
    """12-11 칸반 카드 「파일」 — Read 로 읽은 파일 경로(없으면 None)"""
    if name == "Read" and isinstance(inp, dict) and isinstance(inp.get("file_path"), str):
        return inp["file_path"]
    return None


def read_files(steps):
    """읽은 파일 — 처음 읽은 순서, 읽은 횟수(바꾼 파일은 빼지 않는다)."""
    out, at = [], {}
    for x in steps:
        f = x.get("read")
        if not f:
            continue
        if f not in at:
            at[f] = len(out); out.append({"path": f, "n": 0})
        out[at[f]]["n"] += 1
    return out[:80]


def changed_files(steps):
    """바뀐 파일 — 처음 고친 순서, 고친 횟수, 실패만 있었는지."""
    out, at = [], {}
    for x in steps:
        f = x.get("file")
        if not f:
            continue
        if f not in at:
            at[f] = len(out); out.append({"path": f, "n": 0, "ok": 0, "new": x.get("name") == "Write"})
        r = out[at[f]]; r["n"] += 1; r["ok"] += x.get("state") != "err"
    return out[:80]


def parse_progress(lines, since=0.0):
    """Claude 세션 기록(.jsonl) 줄들 → 화면에 띄울 단계 목록.
    since 보다 앞선 줄(이어받은 세션의 지난 대화)과 하위 에이전트 안쪽 말은 뺀다(본 흐름만)."""
    steps, by_id = [], {}
    for ln in lines:
        try:
            ev = json.loads(ln)
        except ValueError:
            continue                                  # 아직 다 안 쓰인 마지막 줄
        if not isinstance(ev, dict) or ev.get("isSidechain") or ev.get("parent_tool_use_id"):
            continue
        typ = ev.get("type")
        if typ not in ("assistant", "user") or (since and _ts(ev.get("timestamp")) < since):
            continue
        content = (ev.get("message") or {}).get("content")
        for c in content if isinstance(content, list) else []:
            if not isinstance(c, dict):
                continue
            if typ == "assistant" and c.get("type") == "text" and (c.get("text") or "").strip():
                full = c["text"].strip()
                steps.append({"kind": "text", "text": full[:400], "detail": _clip(full) if len(full) > 400 else ""})
            elif typ == "assistant" and c.get("type") == "tool_use":
                by_id[c.get("id")] = len(steps)
                steps.append({"kind": "tool", "name": c.get("name") or "?", "text": tool_line(c.get("name"), c.get("input")),
                              "state": "run", "detail": tool_detail(c.get("name"), c.get("input")), "result": "",
                              "file": changed_file(c.get("name"), c.get("input")), "read": read_file(c.get("name"), c.get("input"))})
            elif typ == "user" and c.get("type") == "tool_result" and c.get("tool_use_id") in by_id:
                st = steps[by_id[c["tool_use_id"]]]
                st["state"] = "err" if c.get("is_error") else "ok"
                st["result"] = result_text(c.get("content"))
    return steps


def _first_prompt(lines, since):
    """그 세션에서 since 이후 처음 들어온 사람 말(워커가 넘긴 지시문)."""
    for ln in lines:
        if '"type":"user"' not in ln.replace(" ", ""):
            continue
        try:
            ev = json.loads(ln)
        except ValueError:
            continue
        if ev.get("entrypoint") and ev.get("entrypoint") != "sdk-cli":
            return ""                                  # 대화형 세션(사람이 연 claude) — 워커가 맡긴 일의 기록이 아니다
        if ev.get("type") == "user" and not ev.get("isSidechain") and _ts(ev.get("timestamp")) >= since:
            c = (ev.get("message") or {}).get("content")
            if isinstance(c, list):
                c = "".join(x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text")
            if isinstance(c, str) and c.strip():
                return c
    return ""


_TRANSCRIPT = {}                                      # 작업 id → 찾아 둔 세션 기록 파일


def _read_lines(path):
    with open(path, "rb") as f:
        return f.read().decode("utf-8", "replace").splitlines()


def find_transcript(job, since):
    """워커가 돌리는 작업의 세션 기록. 작업 폴더의 기록 중 시작 뒤에 바뀐 것에서, 첫 사람 말이 그 지시문인 것을 고른다."""
    if job["id"] in _TRANSCRIPT:
        return _TRANSCRIPT[job["id"]]
    d = os.path.join(CLAUDE_PROJECTS, re.sub(r"[^A-Za-z0-9]", "-", str(job.get("workdir") or "")))
    want = re.sub(r"\s+", " ", str(job.get("prompt") or "")).strip()[:60]
    try:
        files = [os.path.join(d, f) for f in os.listdir(d) if f.endswith(".jsonl")]
    except OSError:
        return ""
    files = sorted((f for f in files if os.path.getmtime(f) >= since), key=os.path.getmtime, reverse=True)[:12]
    if job.get("resume_id"):                          # 이어받은 세션이면 그 파일부터 본다
        files.sort(key=lambda f: os.path.basename(f) != "%s.jsonl" % job["resume_id"])
    for f in files:
        try:
            got = re.sub(r"\s+", " ", _first_prompt(_read_lines(f), since)).strip()
        except OSError:
            continue
        if want and got.startswith(want):
            _TRANSCRIPT[job["id"]] = f
            return f
    return ""


def job_sessions(max_age=6 * 3600):
    """지금 일하는 맡긴 일 → 그 Claude 세션 id 앞 8자리 {세션: 작업 id}. 세션 목록에서 그 대화로 가는 데 쓴다(이 PC 에 인박스가 있을 때만)."""
    jd, out, now = jobs_dir(), {}, time.time()
    if not jd:
        return out
    try:
        names = [f for f in os.listdir(jd) if f.endswith(".json")]
    except OSError:
        return out
    for f in names:
        p = os.path.join(jd, f)
        try:
            if now - os.path.getmtime(p) > max_age:
                continue
        except OSError:
            continue
        job = read_json(p)
        if not job or job.get("status") != "running" or not job.get("id"):
            continue
        try:
            since = datetime.strptime(job.get("started_at") or "", "%Y-%m-%d %H:%M:%S").timestamp() - 5
        except ValueError:
            continue
        tp = find_transcript(job, since)
        if tp:
            out[os.path.basename(tp)[:8]] = job["id"]
    return out


def job_progress(job_id):
    """작업 하나의 진행 상황(이 PC 에 게이트웨이 인박스가 있거나 이 PC 에서 직접 실행할 때만). 작업 파일 이름이 곧 id 다."""
    jd = jobs_dir()
    if not jd or not re.fullmatch(r"[\w\-]{1,80}", str(job_id or "")):
        return None
    job = read_json(os.path.join(jd, "%s.json" % job_id))
    if not job or not job.get("id"):
        return None
    try:
        since = datetime.strptime(job.get("started_at") or "", "%Y-%m-%d %H:%M:%S").timestamp() - 5
    except ValueError:
        return None
    path, steps, mtime, extras = find_transcript(job, since), [], 0, {}
    if path:
        try:
            lines = _read_lines(path)
            steps, mtime = parse_progress(lines, since), os.path.getmtime(path)
            extras = dnc_more.progress_extras(lines, since)                 # 할 일 목록 · 하위 에이전트·백그라운드 셸(11-30)
        except OSError:
            pass
    return {"id": job["id"], "status": job.get("status"), "started_at": job.get("started_at") or "",
            "finished_at": job.get("finished_at") or "",
            "count": len(steps), "steps": steps[-40:], "files": changed_files(steps), "reads": read_files(steps), "updated": mtime, "now": time.time(),
            "todos": extras.get("todos") or [], "bg": extras.get("bg") or [],
            "checkpoint": checkpoint.info(job.get("workdir"), job["id"]) if job.get("status") in ("done", "error") else None}


# ----------------------------------------------------------------- 되돌리기 · 맡아 둔 이어 말하기 · 태그/대화 잇기 (11-26)

def revert_job(job_id):
    """↶ 이 작업 전으로 — 그 작업이 바꾼 파일만, 작업 뒤 또 바뀐 파일은 건너뛴다(checkpoint.restore)."""
    jd = jobs_dir()
    if not jd or not re.fullmatch(r"[\w\-]{1,80}", str(job_id or "")):
        raise ValueError("되돌릴 작업이 없습니다")
    job = read_json(os.path.join(jd, "%s.json" % job_id))
    if not job or not job.get("id"):
        raise ValueError("되돌릴 작업이 없습니다")
    if job.get("status") not in ("done", "error"):
        raise ValueError("작업이 끝난 뒤에 되돌릴 수 있습니다")
    r = checkpoint.restore(job.get("workdir") or "", job["id"])
    log("되돌림 %s — 되돌림 %d · 지움 %d · 건너뜀 %d" % (job["id"], len(r["reverted"]), len(r["removed"]), len(r["skipped"])))
    return r


def redo_job(job_id):
    """↷ 다시 적용 — 되돌린 작업을 되돌리기 직전으로(checkpoint.redo)."""
    job = job_read(job_id)
    if not job:
        raise ValueError("다시 적용할 작업이 없습니다")
    r = checkpoint.redo(job.get("workdir") or "", job["id"])
    log("다시 적용 %s — %d · 지움 %d · 건너뜀 %d" % (job["id"], len(r["reapplied"]), len(r["removed"]), len(r["skipped"])))
    return r


def thread_jobs(key):
    """그 대화의 끝난 작업들(오래된 것 먼저) — 작업 JSON 의 thread 번호로, 번호 없는 첫 지시는 그 작업 하나."""
    t = thread_by_key(key)
    jd = jobs_dir()
    if not t or not jd:
        return []
    no = str(t.get("no") or "")
    try:
        names = sorted((f for f in os.listdir(jd) if f.endswith(".json")), reverse=True)[:400]
    except OSError:
        return []
    out = []
    for fn in names:
        j = read_json(os.path.join(jd, fn))
        if not isinstance(j, dict) or not j.get("id"):
            continue
        if (no and str(j.get("thread") or "") == no) or j["id"] == t.get("job"):
            out.append(j)
    out.sort(key=lambda j: j["id"])
    return [j for j in out if j.get("status") in ("done", "error")]


def thread_timeline(key):
    """⏱ 대화 시간줄 — 작업마다 시각·지시 첫 줄·바꾼 파일 수·되돌림 여부."""
    rows = []
    for j in thread_jobs(key):
        c = checkpoint.info(j.get("workdir"), j["id"])
        rows.append({"id": j["id"], "at": j.get("finished_at") or j.get("started_at") or "", "status": j.get("status"),
                     "text": (j.get("prompt") or "").strip().split("\n", 1)[0][:100], "folder": j.get("workdir_label") or "",
                     "repo": c["repo"], "n": c["n"] if c["before"] and c["after"] else 0, "undo": c["undo"]})
    return {"key": key, "jobs": rows}


def timeline_action(data):
    """⏱ 「이 시점으로」 {key, job} — 그 작업과 그 뒤 작업을 최신부터 되돌림 · {key, job, undo} — 그 작업부터 다시 적용."""
    js = thread_jobs(data.get("key"))
    i = next((n for n, j in enumerate(js) if j["id"] == data.get("job")), None)
    if i is None:
        raise ValueError("이 대화의 작업이 아닙니다")
    undo = bool(data.get("undo"))
    r = checkpoint.chain([(j.get("workdir") or "", j["id"]) for j in js[i:]], undo=undo)
    log("시간줄 %s %s %s — 작업 %d · 파일 %d" % (data.get("key"), "다시 적용" if undo else "되돌림", data.get("job"), len(r["jobs"]), r["n"]))
    return r


HELD_PATH = os.path.join(LOCALDATA, "held.json")   # 일하는 중인 대화에 보낸 이어 말하기 {대화 key: [{id, ts, data}]} — 끝나면 차례로 보낸다
HOLD_STATUSES = ("sent", "queued", "running")      # 이 동안 보낸 말은 맡아 둔다 — 바로 보내면 지금 일의 세션이 아니라 그 전 세션으로 이어져 맥락이 빠진다
HELD_LOCK = threading.Lock()


def load_held():
    try:
        with open(HELD_PATH, encoding="utf-8") as f:
            h = json.load(f)
        return h if isinstance(h, dict) else {}
    except (OSError, ValueError):
        return {}


def save_held(h):
    os.makedirs(LOCALDATA, exist_ok=True)
    with open(HELD_PATH, "w", encoding="utf-8") as f:
        json.dump({k: v for k, v in h.items() if v}, f, ensure_ascii=False)


def hold_add(data, t):
    item = {"id": secrets.token_hex(4), "ts": time.time(), "data": {k: data[k] for k in ("text", "picks", "files") if data.get(k)}}
    with HELD_LOCK:
        h = load_held()
        h.setdefault(t["key"], []).append(item)
        save_held(h)
        n = len(h[t["key"]])
    BOX.version += 1
    log("맡아 둠 T%s — 지금 일이 끝나면 보냄(대기 %d)" % (t.get("no"), n))
    return {"ok": True, "held": n, "id": item["id"]}


SCHED_MAX = 30 * 86400                               # ⏰ 예약 보내기는 30일 안쪽만


def sched_add(data):
    """⏰ 예약 보내기(12-07 묶음 B) — 이 말을 at(초) 에 보낸다. 맡아 둔 말 대기열(held.json)에 sched·until 로 넣고 hold_flush 가 그 시각에 보낸다.
    이어 말하기는 그 대화 key 로, 새 지시는 「new:<id>」 로 — 새 지시는 그때까지 목록에 「예약」 대화로 보인다. 메신저가 꺼져 있던 동안 시각이 지나면 켜지자마자 보낸다."""
    at = float(data.get("at") or 0)
    if at > time.time() + SCHED_MAX:
        raise ValueError("예약은 30일 안쪽으로만 할 수 있습니다")
    clean_files(data.get("files"))                   # 형식·크기는 지금 막는다 — 그 시각에 실패하지 않게
    keep = ("text", "picks", "files") if data.get("key") else ("text", "files", "mode", "folder")
    item = {"id": secrets.token_hex(4), "ts": time.time(), "until": at, "sched": True, "data": {k: data[k] for k in keep if data.get(k)}}
    if data.get("key"):
        t = next((x for x in BOX.threads() if x["key"] == data["key"]), None)
        if not t or not t.get("no"):
            raise ValueError("아직 번호가 없는 대화입니다 — 첫 회신이 오면 예약할 수 있습니다")
        key = t["key"]
    else:
        if not str(data.get("text") or "").strip():
            raise ValueError("보낼 말이 없습니다")
        key = "new:" + item["id"]
    with HELD_LOCK:
        h = load_held()
        h.setdefault(key, []).append(item)
        save_held(h)
    BOX.version += 1
    log("예약 %s — %s" % (key, datetime.fromtimestamp(at).strftime("%m-%d %H:%M")))
    return {"ok": True, "scheduled": at, "key": key, "id": item["id"]}


SAID_PATH = os.path.join(LOCALDATA, "said.json")   # 하는 중에 전한 말 {대화 key: [{ts, text, job}]} — 메일이 아니라 따로 남긴다


def say_job(t):
    """지금 말을 전할 수 있는 작업(이 PC 에서 도는 중이고 전하는 훅이 붙은 것), 없으면 None."""
    if not t or t.get("status") != "running" or not t.get("job"):
        return None
    j = job_read(t["job"])
    return j if j and j.get("status") == "running" and j.get("say_ok") else None


def job_home(jid):
    return next((d for d in (jobs_dir(), getattr(RUNNER, "jobs_dir", "")) if d and os.path.isfile(os.path.join(d, "%s.json" % jid))), "")


def hold_say(key, hid):
    """맡아 둔 말을 지금 하는 일에 바로 전한다(steer.py) — 멈추지 않는다. 전해진 게 확인되면 say_settle 이 대기열에서 뺀다."""
    t = next((x for x in BOX.threads() if x["key"] == key), None)
    j = say_job(t)
    if not j:
        raise ValueError("지금 이 PC 에서 도는 중인 일에만 바로 전할 수 있습니다 — 대기열에 두면 끝나고 이어서 보냅니다")
    with HELD_LOCK:
        h = load_held()
        x = next((y for y in h.get(key, []) if y.get("id") == hid), None)
        if not x:
            raise ValueError("이미 보냈거나 지운 말입니다")
        d = x.get("data") or {}
        if d.get("files") or d.get("picks"):
            raise ValueError("파일·선택지가 붙은 말은 바로 전할 수 없습니다 — 일이 끝나면 보냅니다")
        if not x.get("say"):
            x["say"] = {"job": j["id"], "name": steer.put(job_home(j["id"]), j["id"], hid, d.get("text"))}
            x.pop("sched", None)
            x.pop("until", None)
            save_held(h)
    BOX.version += 1
    log("바로 전하기 T%s — 다음 도구가 끝날 때 (%s)" % (t.get("no"), j["id"]))
    return {"ok": True, "say": True, "id": hid}


def say_take_back(x):
    """전하려던 말을 거둔다 → True 거둠(대기열로) · False 이미 전해짐."""
    s = x.get("say")
    if not s:
        return True
    home = job_home(s.get("job"))
    return steer.withdraw(home, s["job"], s["name"]) if home else True


def say_settle():
    """전한 말을 대기열에서 빼 대화 기록으로 옮기고, 일이 끝나도록 못 전한 말은 표시를 떼어 평소처럼 보내게 한다. → 바뀐 개수"""
    if not any(x.get("say") for v in load_held().values() for x in v):
        return 0
    n, done = 0, []
    with HELD_LOCK:
        h = load_held()
        for key, items in h.items():
            keep = []
            for x in items:
                s = x.get("say")
                if not s:
                    keep.append(x)
                    continue
                home, j = job_home(s.get("job")), job_read(s.get("job"))
                said = bool(home) and steer.state(home, s["job"], s["name"]) == "said"
                if not said and j and j.get("status") == "running":
                    keep.append(x)                   # 아직 — 도구 하나가 길게 도는 중일 수 있다
                    continue
                if said or not say_take_back(x):
                    done.append((key, {"ts": time.time(), "text": str((x.get("data") or {}).get("text") or ""), "job": s["job"]}))
                else:
                    x.pop("say", None)
                    keep.append(x)
                if home:
                    steer.clear(home, s["job"], s["name"])
                n += 1
            h[key] = keep
        for key, row in done:
            steer.add_log(SAID_PATH, key, row)
        if n:
            save_held(h)
    if n:
        BOX.version += 1
        log("바로 전하기 — 전함 %d · 못 전해 이어서 보냄 %d" % (len(done), n - len(done)))
    return n


def sched_threads(held):
    """새 지시 예약(new:…) — 목록에 보일 「예약」 대화. 메일이 아직 없으니 말은 비어 있고 맡아 둔 말 칸에만 나온다."""
    out = []
    for key, items in held.items():
        if not key.startswith("new:") or not items:
            continue
        x, d = items[0], items[0].get("data") or {}
        text = str(d.get("text") or "")
        out.append({"key": key, "no": None, "title": (text.strip().split("\n")[0] or "(예약)")[:120], "mode": d.get("mode") or "read",
                    "status": "scheduled", "ts": float(x.get("ts") or 0), "last": "⏰ " + datetime.fromtimestamp(float(x.get("until") or 0)).strftime("%m-%d %H:%M") + " 에 보냄",
                    "last_bot": None, "progress": None, "urgent": False, "unread": False, "archived": False, "job": None, "msgs": [],
                    "tags": [], "refs": [], "held": [{"id": x.get("id"), "ts": x.get("ts"), "until": x.get("until"), "go": bool(x.get("go")), "sched": True,
                                                      "text": text[:400]}], "held_paused": False, "stall": 0, "now": None,
                    "folder": str(d.get("folder") or "")})
    return out


def hold_cancel(key, hid):
    with HELD_LOCK:
        h = load_held()
        x = next((y for y in h.get(str(key or ""), []) if y.get("id") == hid), None)
        if x and not say_take_back(x):
            raise ValueError("이미 전한 말입니다")
        h[str(key or "")] = [x for x in h.get(str(key or ""), []) if x.get("id") != hid]
        save_held(h)
        n = len(h.get(str(key or ""), []))
    BOX.version += 1
    return {"ok": True, "held": n}


HELD_GONE = {}                                       # 방금 취소한 말 {id: (key, 자리, 말)} — 화면의 「되돌리기」용, 메신저를 다시 켜면 잊는다


def hold_edit(key, hid, data):
    """맡아 둔 말·예약 고치기 — {get} 전문 보기(목록에는 400자까지만 실린다) · {text, at} 바꾸기 · {undo} 취소한 것 되살리기."""
    with HELD_LOCK:
        h = load_held()
        items = h.setdefault(key, [])
        x = next((y for y in items if y.get("id") == hid), None)
        if data.get("undo"):
            gone = HELD_GONE.get(hid)
            if not gone or gone[0] != key or x:
                raise ValueError("되돌릴 것이 없습니다")
            if gone[2].get("sched") and float(gone[2].get("until") or 0) <= time.time():
                raise ValueError("예약한 시각이 이미 지나 되돌리지 않았습니다")
            items.insert(min(gone[1], len(items)), gone[2])
            HELD_GONE.pop(hid)
        elif not x:
            raise ValueError("이미 보냈거나 지운 말입니다")
        elif data.get("get"):
            d = x.get("data") or {}
            return {"ok": True, "text": str(d.get("text") or ""), "until": x.get("until"), "sched": bool(x.get("sched"))}
        else:
            if x.get("say"):
                raise ValueError("이미 전하는 중인 말은 고칠 수 없습니다")
            d = dict(x.get("data") or {})
            if data.get("text") is not None:
                d["text"] = str(data["text"]).strip()
                if not d["text"] and (key.startswith("new:") or not (d.get("files") or d.get("picks"))):
                    raise ValueError("보낼 말이 없습니다")
            if data.get("at") is not None:
                at = float(data["at"])
                if not x.get("sched"):
                    raise ValueError("시각은 예약한 말만 바꿀 수 있습니다")
                if not time.time() < at <= time.time() + SCHED_MAX:
                    raise ValueError("예약은 지금부터 30일 안쪽으로만 할 수 있습니다")
                x["until"] = at
                x.pop("tries", None)
            x["data"] = d
        save_held(h)
        n = len(items)
    BOX.version += 1
    return {"ok": True, "held": n}


def held_paused(t, items):
    """오류로 끝난 대화의 대기열은 멈춘다 — 실패한 일 위에 다음 지시를 쌓지 않게. 한도 재전송·「이어서 보내기」·「지금 끼워 넣기」 한 것은 통과."""
    return bool(items) and (t or {}).get("status") == "error" and not (items[0].get("limit") or items[0].get("go"))


def hold_action(data):
    """맡아 둔 말 다루기 — {key,id} 취소 · {key,id,move:-1|1} 순서 · {key,id,jump} 맨 앞으로 + 지금 일 멈춤 · {key,id,say} 지금 하는 일에 바로 전하기
    · {key,resume} 멈춘 대기열 이어서."""
    key, hid = str(data.get("key") or ""), data.get("id")
    if data.get("say"):
        return hold_say(key, hid)
    if data.get("get") or data.get("undo") or data.get("text") is not None or data.get("at") is not None:
        return hold_edit(key, hid, data)
    if not (data.get("move") or data.get("jump") or data.get("resume")):
        with HELD_LOCK:
            was = next(((key, i, dict(x)) for i, x in enumerate(load_held().get(key, [])) if x.get("id") == hid), None)
        r = hold_cancel(key, hid)
        if was:
            was[2].pop("say", None)
            HELD_GONE[hid] = was
            while len(HELD_GONE) > 50:
                HELD_GONE.pop(next(iter(HELD_GONE)))
        return r
    stop = False
    with HELD_LOCK:
        h = load_held()
        items = h.get(key, [])
        i = next((n for n, x in enumerate(items) if x.get("id") == hid), -1)
        if data.get("resume"):
            if not items:
                raise ValueError("맡아 둔 말이 없습니다")
            items[0]["go"] = True
        elif i < 0:
            raise ValueError("이미 보냈거나 지운 말입니다")
        elif data.get("jump"):
            if not say_take_back(items[i]):
                raise ValueError("이미 전한 말입니다")
            x = items.pop(i)
            x.pop("say", None)
            x["go"] = True
            x.pop("until", None)
            x.pop("limit", None)
            x.pop("sched", None)                       # ⏰ 예약도 「지금 보내기」면 시각을 버린다
            items.insert(0, x)
            t = next((y for y in BOX.threads() if y["key"] == key), None)
            stop = bool(t and t.get("no") and t.get("status") in HOLD_STATUSES)
        else:
            j = max(0, min(len(items) - 1, i + (1 if int(data.get("move")) > 0 else -1)))
            items[i], items[j] = items[j], items[i]
        h[key] = items
        save_held(h)
    if stop:                                         # 지금 하던 일을 멈추게 하고, 멈추면 hold_loop 가 이 말을 먼저 보낸다
        send({"key": key, "stop": True})
    BOX.version += 1
    return {"ok": True, "held": len(items), "stopped": stop}


def hold_flush():
    """맡아 둔 말 — 그 대화의 일이 끝났으면 맨 앞 하나를 보낸다(보내면 다시 '보냄' 이라 다음 것은 또 기다린다)."""
    say_settle()
    h = load_held()
    if not any(h.values()):
        return 0
    threads, sent = {t["key"]: t for t in BOX.threads()}, 0
    for key, items in h.items():
        if not items:
            continue
        if key.startswith("new:"):                       # ⏰ 새 지시 예약 — 그 시각이 되면 새 대화로
            item = items[0]
            if float(item.get("until") or 0) > time.time():
                continue
            try:
                send(dict(item.get("data") or {}, now=True))
                sent += 1
                log("예약한 새 지시 보냄 %s" % key)
            except Exception as e:
                tries = int(item.get("tries") or 0) + 1
                log("예약한 새 지시 보내기 실패 %s (%d번째) — %s" % (key, tries, e))
                if tries < 3:
                    with HELD_LOCK:
                        cur = load_held()
                        for x in cur.get(key, []):
                            if x.get("id") == item.get("id"):
                                x["tries"] = tries
                        save_held(cur)
                    continue
            hold_cancel(key, item.get("id"))
            continue
        t = threads.get(key)
        # ⏰ 아직 시각이 안 된 예약은 건너뛰고 그 뒤의 맡아 둔 말부터 — 예약이 대기열을 막지 않게
        item = next((x for x in items if not (x.get("sched") and float(x.get("until") or 0) > time.time())), None)
        if item is None:
            continue
        if float(item.get("until") or 0) > time.time():    # P7 한도 풀리면 보내기 — 그 시각까지 기다린다
            continue
        if not t:
            if time.time() - float(item.get("ts") or 0) > 86400:     # 대화가 사라지고 하루 — 버린다
                hold_cancel(key, item.get("id"))
            continue
        if t.get("status") in HOLD_STATUSES or held_paused(t, items) or item.get("say"):   # 전하는 중인 말은 say_settle 이 정리한 뒤에
            continue
        try:
            send(dict(item.get("data") or {}, key=key, now=True))
            sent += 1
        except Exception as e:
            tries = int(item.get("tries") or 0) + 1
            log("맡아 둔 말 보내기 실패 T%s (%d번째) — %s" % (t.get("no"), tries, e))
            if tries < 3:                                # 다음 바퀴에 다시 — 세 번 실패하면 버린다
                with HELD_LOCK:
                    cur = load_held()
                    for x in cur.get(key, []):
                        if x.get("id") == item.get("id"):
                            x["tries"] = tries
                    save_held(cur)
                continue
        hold_cancel(key, item.get("id"))
    return sent


def hold_loop():
    time.sleep(10)
    while True:
        try:
            limit_scan()
            hold_flush()
        except Exception:
            log("맡아 둔 말 확인 실패 — %s" % traceback.format_exc(limit=2))
        time.sleep(6)


TAG_RE = re.compile(r"(?<![\w&#/])#([0-9A-Za-z가-힣_][0-9A-Za-z가-힣_\-]{0,19})")
TAG_SKIP = {"c", "cw", "hub", "k"}                  # 지시 표식(#c 읽기 · #cw 수정 허용)은 태그가 아니다
TREF_RE = re.compile(r"(?<![A-Za-z0-9])T(\d{1,5})(?![0-9])")


STALL_MIN = 10                                      # 일하는 중인데 세션 기록이 이만큼(분) 조용하면 「멈춘 듯」 — 설정 stall_minutes


def stall_minutes(t):
    """멈춘 일 감지(11-26) — 일하는 중인 대화의 세션 기록(jsonl)이 N분 넘게 안 바뀌었으면 그 분 수, 아니면 0.
    이 PC 에 게이트웨이 인박스가 있거나 직접 실행할 때만(작업 파일을 읽어야 해서)."""
    if t.get("status") != "running" or not t.get("job"):
        return 0
    jd = jobs_dir()
    if not jd or not re.fullmatch(r"[\w\-]{1,80}", str(t["job"])):
        return 0
    job = read_json(os.path.join(jd, "%s.json" % t["job"]))
    if not isinstance(job, dict) or job.get("status") != "running" or not job.get("id"):
        return 0
    try:
        since = datetime.strptime(job.get("started_at") or "", "%Y-%m-%d %H:%M:%S").timestamp() - 5
    except ValueError:
        return 0
    path = find_transcript(job, since)
    try:
        ref = os.path.getmtime(path) if path else since
    except OSError:
        ref = since
    try:
        lim = max(1, int(load_cfg()[0].get("stall_minutes") or STALL_MIN))
    except (TypeError, ValueError):
        lim = STALL_MIN
    mins = int((time.time() - ref) / 60)
    return mins if mins >= lim else 0


_NOW_CACHE = {}                                     # 세션 기록 경로 → (mtime, 지금 하는 일 한 줄)


def job_now(t):
    """B18 지금 상태 한 줄 — 일하는 중인 대화의 할 일 목록에서 진행 중 항목. 이 PC 에서 도는 일만, 기록이 바뀔 때만 다시 읽는다."""
    if t.get("status") != "running" or not t.get("job"):
        return ""
    jd = jobs_dir()
    if not jd or not re.fullmatch(r"[\w\-]{1,80}", str(t["job"])):
        return ""
    job = read_json(os.path.join(jd, "%s.json" % t["job"]))
    if not isinstance(job, dict) or not job.get("id"):
        return ""
    try:
        since = datetime.strptime(job.get("started_at") or "", "%Y-%m-%d %H:%M:%S").timestamp() - 5
        path = find_transcript(job, since)
        mt = os.path.getmtime(path) if path else 0
    except (ValueError, OSError):
        return ""
    if not path:
        return ""
    hit = _NOW_CACHE.get(path)
    if hit and hit[0] == mt:
        return hit[1]
    try:
        v = dnc_more.now_line(dnc_more.progress_extras(_read_lines(path), since)["todos"])
    except OSError:
        v = ""
    _NOW_CACHE[path] = (mt, v)
    return v


def worktrees_list():
    """C22 작업 공간 정리 — 이 PC 작업 기록 중 아직 남아 있는 따로 해 보기 worktree(합칠 커밋·안 커밋 파일 수)."""
    out, seen = [], set()
    for d in {jobs_dir(), getattr(RUNNER, "jobs_dir", "")}:
        try:
            names = sorted(os.listdir(d), reverse=True)[:400] if d else []
        except OSError:
            continue
        for fn in names:
            j = read_json(os.path.join(d, fn)) if fn.endswith(".json") else None
            wt = (j or {}).get("wt")
            if not isinstance(wt, dict) or not wt.get("path") or wt["path"] in seen:
                continue
            seen.add(wt["path"])
            st = dnc_extra.wt_state(wt)
            if not st.get("exists"):
                continue
            out.append({"job": j.get("id"), "thread": j.get("thread"), "prompt": str(j.get("prompt") or "")[:90], "status": j.get("status"),
                        "branch": wt.get("branch"), "path": wt.get("path"), "repo": os.path.basename(str(wt.get("repo") or "")),
                        "ahead": st.get("ahead", 0), "dirty": st.get("dirty", 0), "at": j.get("finished_at") or j.get("created_at") or ""})
    return {"list": out}


def worktree_cleanup(data):
    """{job, force} — 그 작업의 worktree 를 지운다. 안 합친 커밋·안 커밋 파일이 있으면 force 일 때만."""
    _ROOTS_CACHE[0] = 0.0
    j = job_read(data.get("job"))
    wt = (j or {}).get("wt")
    if not isinstance(wt, dict):
        raise ValueError("따로 해 본 작업이 아닙니다")
    st = dnc_extra.wt_state(wt)
    if (st.get("ahead") or st.get("dirty")) and not data.get("force"):
        raise ValueError("안 합친 커밋 %d개 · 안 커밋 파일 %d개가 있어요 — 정말 버릴 때만 「그래도 버리기」" % (st.get("ahead", 0), st.get("dirty", 0)))
    r = dnc_extra.wt_drop(wt)
    log("[정리] 따로 해 보기 작업 공간을 지웠습니다 — %s (%s)" % (wt.get("path"), wt.get("branch")))
    return r


def ide_on():
    """설정 「작업대」 — 이 PC 앱 설정(config.json)의 ide_on. 정한 적이 없으면 켜짐(12-16 — 꺼져 있으면 있는 줄도 모른다). 끈 사람은 그대로."""
    return (read_json(OWN_CFG) or {}).get("ide_on") is not False


def ide_set(on):
    own = read_json(OWN_CFG) or {}
    own["ide_on"] = bool(on)
    write_json(OWN_CFG, own)
    if not on:
        TERMS.close_all()                                      # 끄면 열린 터미널도 모두 닫는다
    log("[작업대] %s" % ("켬" if on else "끔"))
    return {"ok": True, "on": bool(on)}


def ide_roots():
    """작업대 왼쪽 폴더 목록 — 게이트웨이 기본 폴더·키=폴더 · 직접 실행 기본 폴더·키=폴더 · 남아 있는 따로 해 보기 worktree."""
    src = []
    gw = read_json(GATEWAY_CFG) if GATEWAY_CFG else None
    if isinstance(gw, dict):
        cfg = load_cfg()[0]
        if gw.get("default_workdir"):
            src.append((cfg.get("default_label") or "기본 폴더", gw["default_workdir"], "folder"))
        for k, p in (gw.get("workdir_keys") or {}).items() if isinstance(gw.get("workdir_keys"), dict) else []:
            src.append(("@" + k, p, "folder"))
    own = read_json(OWN_CFG) or {}
    if own.get("run_workdir"):
        src.append((os.path.basename(str(own["run_workdir"]).rstrip("\\/")), own["run_workdir"], "folder"))
    for k, p in (own.get("run_dirs") or {}).items() if isinstance(own.get("run_dirs"), dict) else []:
        src.append(("@" + k, p, "folder"))
    for p in own.get("ide_dirs") or [] if isinstance(own.get("ide_dirs"), list) else []:
        src.append((os.path.basename(str(p).rstrip("\\/")), p, "folder"))
    for tk in ide_tasks():
        src.append((tk.get("title") or tk["wt"].get("branch"), tk["wt"].get("path"), "task"))
    for w in worktrees_list().get("list", []):
        src.append(("따로 해 보기 · %s" % (w.get("branch") or ""), w.get("path"), "worktree"))
    out = ide.roots(src)
    mine = {_same_dir(p) for p in list((own.get("run_dirs") or {}).values() if isinstance(own.get("run_dirs"), dict) else []) + list(own.get("ide_dirs") or [])}
    for r in out:                                                # 「폴더 열기」로 넣은 것 — 목록에서 뺄 수 있다(기본 폴더는 설정에서)
        if r["kind"] == "folder" and _same_dir(r["path"]) in mine and _same_dir(r["path"]) != _same_dir(own.get("run_workdir")):
            r["mine"] = True
    return out + ide_remote_roots()


def _same_dir(p):
    return os.path.normcase(os.path.normpath(str(p))) if p else ""


def folder_action(data):
    """폴더 열기 {act: add, path} · 목록에서 빼기 {act: remove, path}. 이 앱 설정(config.json)에만 적는다 — 폴더와 파일은 그대로.
    메신저가 혼자 쓰는 PC 면 일을 맡길 때 고르는 폴더(run_dirs)에, 게이트웨이 설정을 따르는 PC 면 작업대에만(ide_dirs)."""
    _ROOTS_CACHE[0] = 0.0                                       # 폴더 목록이 바뀐다 — 작업대가 담아 둔 목록을 버린다
    own = read_json(OWN_CFG) or {}
    dirs = dict(own.get("run_dirs") or {}) if isinstance(own.get("run_dirs"), dict) else {}
    extra = list(own.get("ide_dirs") or []) if isinstance(own.get("ide_dirs"), list) else []
    path = str(data.get("path") or "").strip().strip('"')
    if data.get("act") == "remove":
        own["run_dirs"] = {k: v for k, v in dirs.items() if _same_dir(v) != _same_dir(path)}
        own["ide_dirs"] = [p for p in extra if _same_dir(p) != _same_dir(path)]
        write_json(OWN_CFG, own)
        log("[폴더] 목록에서 뺌 %s" % path)
        return {"ok": True}
    if data.get("act") != "add":
        raise ValueError("모르는 요청입니다")
    if not path or not os.path.isdir(path):
        raise ValueError("폴더가 없습니다: %s" % (path or "(비어 있음)"))
    path = os.path.abspath(path)
    have = next((r for r in ide_roots() if r["kind"] == "folder" and _same_dir(r["path"]) == _same_dir(path)), None)
    key = next((k for k, v in dirs.items() if _same_dir(v) == _same_dir(path)), "")
    if have:
        return {"ok": True, "path": have["path"], "key": key, "already": True}
    if load_cfg()[1] == "own":
        base = re.sub(r"\W+", "_", os.path.basename(path.rstrip("\\/"))).strip("_")[:28] or "folder"
        key, i = base, 2
        while key.lower() in {k.lower() for k in dirs}:
            key, i = "%s_%d" % (base, i), i + 1
        dirs[key] = path
        own["run_dirs"] = dirs
    else:
        own["ide_dirs"] = extra + [path]
    write_json(OWN_CFG, own)
    log("[폴더] 더함 %s%s" % (path, " (@%s)" % key if key else ""))
    return {"ok": True, "path": path, "key": key}


def ide_remote_roots():
    """Ⓘ9f 원격(SSH) 폴더 — config.json ide_remote [{spec, name}] → {key, name, path(ssh://…), kind: remote, spec}."""
    out = []
    own = read_json(OWN_CFG) or {}
    for it in own.get("ide_remote") or [] if isinstance(own.get("ide_remote"), list) else []:
        try:
            sp = remote.parse_spec(it.get("spec"))
        except (ValueError, AttributeError):
            continue
        url = remote.root_url(sp)
        out.append({"key": "s" + hashlib.sha1(url.encode("utf-8")).hexdigest()[:10], "name": str(it.get("name") or sp["host"]),
                    "path": url, "kind": "remote", "spec": remote.spec_text(sp)})
    return out


def ide_remote(key):
    """원격 폴더 key → 접속 정보(sp) · 아니면 None."""
    r = next((x for x in ide_remote_roots() if x["key"] == key), None)
    return remote.parse_spec(r["spec"]) if r else None


def ide_remote_action(data):
    """🌐 {act: add, spec, name} · {act: trust, spec, fingerprint} · {act: remove, key}. 처음 보는 서버는 UnknownHost(→ 409, 지문)."""
    act = data.get("act")
    own = read_json(OWN_CFG) or {}
    lst = [x for x in (own.get("ide_remote") or []) if isinstance(x, dict)]
    if act == "remove":
        keep = [x for x in lst if not any(r["key"] == data.get("key") and r["spec"] == remote.spec_text(remote.parse_spec(x.get("spec")))
                                          for r in ide_remote_roots())]
        own["ide_remote"] = keep
        write_json(OWN_CFG, own)
        log("[작업대] 원격 폴더 뺌 %s" % data.get("key"))
        return {"ok": True}
    sp = remote.parse_spec(data.get("spec"))
    if act == "trust":
        r = remote.trust(sp, data.get("fingerprint"))
        log("[작업대] 원격 서버 믿음 %s %s" % (sp["host"], r["fingerprint"]))
        return r
    if act != "add":
        raise ValueError("모르는 요청입니다")
    if not remote.HAVE:
        raise ValueError(remote.WHY)
    remote.check(sp)                                            # 접속·폴더 확인 — 처음 보는 서버면 UnknownHost
    spec = remote.spec_text(sp)
    if not any(remote.spec_text(remote.parse_spec(x.get("spec"))) == spec for x in lst if x.get("spec")):
        name = re.sub(r"\s+", " ", str(data.get("name") or "")).strip()[:40] or "%s · %s" % (sp["host"], sp["path"].rstrip("/").split("/")[-1] or "/")
        lst.append({"spec": spec, "name": name})
        own["ide_remote"] = lst
        write_json(OWN_CFG, own)
    log("[작업대] 원격 폴더 더함 %s" % spec)
    return {"ok": True, "path": remote.root_url(sp)}


IDE_TASKS = os.path.join(LOCALDATA, "ide-tasks.json")     # 작업대 「새 작업」 [{id, title, base, wt{repo,path,branch,links}, at}]
IDE_LOCK = threading.Lock()


def ide_tasks():
    """남아 있는 작업대 작업만(폴더가 지워졌으면 뺀다)."""
    v = read_json(IDE_TASKS)
    return [t for t in (v if isinstance(v, list) else []) if isinstance(t, dict) and isinstance(t.get("wt"), dict)
            and os.path.isdir(str(t["wt"].get("path") or ""))]


def ide_wt_of(path):
    """작업 폴더 경로 → (worktree dict, 작업대 작업 id 또는 None). 작업대 작업 · 메신저 따로 해 보기 둘 다."""
    n = ide._norm(path or "")
    for tk in ide_tasks():
        if ide._norm(tk["wt"]["path"]) == n:
            return tk["wt"], tk["id"]
    for w in worktrees_list().get("list", []):
        if ide._norm(w.get("path") or "") == n:
            wt = (job_read(w.get("job")) or {}).get("wt")
            if isinstance(wt, dict):
                return wt, None
    raise ValueError("작업(worktree) 폴더가 아닙니다")


def ide_terms_close(path):
    """그 폴더 안에서 열린 터미널을 닫는다 — 윈도는 쓰는 중인 폴더를 못 지운다."""
    n = ide._norm(path)
    for t in TERMS.list():
        c = ide._norm(t["cwd"])
        if c == n or c.startswith(n.rstrip("\\/") + os.sep):
            TERMS.close(t["id"])


def ide_task_action(data):
    """🧰 작업 {act: new, root, title} · {act: merge|drop, root, message, force} · {act: commit, root, message} · {act: push, root}."""
    act = data.get("act")
    if act in ("new", "mr"):
        r = next((x for x in ide_roots() if x["key"] == data.get("root")), None)
        if not r:
            raise ValueError("작업 폴더 목록에 없는 폴더입니다")
        at, to = "HEAD", ""
        if act == "mr":                                   # 12-16 GitLab MR 을 떨어진 폴더로
            try:
                to = gitlab.source(r["path"], str(data.get("base") or ""), int(data.get("no") or 0))
            except RuntimeError as e:
                raise ValueError(str(e))
            at = gitlab.fetch(r["path"], int(data["no"]))
        title = re.sub(r"\s+", " ", str(data.get("title") or "")).strip()[:60]
        tid = "ide-" + time.strftime("%m%d-%H%M%S")
        wt = dnc_extra.wt_add(r["path"], tid, at)
        if not wt:
            raise ValueError("작업 공간(git worktree)을 만들지 못했습니다 — git 저장소인지, 커밋이 하나라도 있는지 봐 주세요")
        if to:                                            # 고쳐서 올리면 새 브랜치가 아니라 그 MR 로
            gitlab.git(wt["repo"], "config", "branch.%s.dncmr" % wt["branch"], to)
        with IDE_LOCK:
            v = ide_tasks()
            v.append({"id": tid, "title": title or wt["branch"], "base": r["path"], "wt": wt, "at": time.strftime("%Y-%m-%d %H:%M")})
            write_json(IDE_TASKS, v)
        log("[작업대] 새 작업 %s · %s" % (wt["branch"], wt["path"]))
        if wtscript.approved(wt["repo"]):              # 허락한 준비 스크립트(.dnc-worktree.json setup)는 뒤에서
            threading.Thread(target=lambda: log("[작업대] %s %s" % (wt["branch"], wtscript.setup(wt, chat_runner.setup_blocked))), daemon=True).start()
        return {"ok": True, "path": wt["workdir"], "branch": wt["branch"], "copied": wt.get("copied", 0), "links": len(wt.get("links") or [])}
    root = ide_root(data.get("root"))
    if act == "commit":
        r = ide.git_commit(root, data.get("message"))
        log("[작업대] 커밋 %s · %s" % (r["commit"], root))
        return r
    if act == "push":
        r = ide.git_push(root)
        log("[작업대] 올림 %s → %s" % (r["branch"], r["to"]))
        return r
    if act in ("merge", "drop"):
        wt, tid = ide_wt_of(root)
        if act == "drop":
            st = dnc_extra.wt_state(wt)
            if (st.get("ahead") or st.get("dirty")) and not data.get("force"):
                raise ValueError("안 합친 커밋 %d개 · 안 커밋 파일 %d개가 있어요 — 정말 버릴 때만" % (st.get("ahead", 0), st.get("dirty", 0)))
        ide_terms_close(wt["path"])
        time.sleep(0.5)                                   # 터미널 프로세스가 폴더를 놓을 틈
        r = dnc_extra.wt_merge(wt, str(data.get("message") or "").strip() or "작업대: %s" % wt["branch"]) if act == "merge" else dnc_extra.wt_drop(wt)
        if tid:
            with IDE_LOCK:
                write_json(IDE_TASKS, [t for t in ide_tasks() if t["id"] != tid])
        log("[작업대] %s %s" % ("합침" if act == "merge" else "버림", wt["branch"]))
        return r
    raise ValueError("모르는 요청입니다")


def ide_http_env(data):
    return httpcoll.envs(ide_root(data.get("root")), str(data.get("path") or ""))


def ide_oauth(data):
    """{act: token|status|forget|code, root, path, env, id, force, state, code}."""
    act = data.get("act") or "token"
    if act == "code":                                      # 돌아온 주소(또는 code)를 붙여 넣음 — 등록된 redirect 가 https 라 여기로 못 올 때
        code, st = str(data.get("code") or "").strip(), str(data.get("state") or "")
        if "code=" in code:
            q = parse_qs(urlparse(code).query or code)
            code, st = (q.get("code") or [""])[0], (q.get("state") or [st])[0]
        if not code:
            raise ValueError("code 가 없습니다")
        OAUTH.finish(st, code)
        return {"ok": True}
    c = httpcoll.auth_cfg(ide_root(data.get("root")), str(data.get("path") or ""), str(data.get("env") or ""), str(data.get("id") or ""))
    if act == "status":
        return OAUTH.status(data["env"], data["id"], c)
    if act == "forget":
        OAUTH.forget(data["env"], data["id"], c)
        return {"ok": True}
    r = OAUTH.token(data["env"], data["id"], c, bool(data.get("force")))
    log("[작업대] OAuth %s/%s — %s" % (data["env"], data["id"], r.get("how") or "인가 필요"))
    return r


_ROOTS_CACHE = [0.0, []]


def ide_root(key):
    # 12-19 작업대 요청마다(읽기·찾기·F12…) 폴더 목록을 새로 만들면 작업 기록 JSON 200여 개를 읽어 50~160ms 가 붙었다 — 5초 담아 둔다.
    # 목록에 없는 key 면 바로 새로 만든다(방금 연 폴더도 곧장 된다)
    now = time.time()
    rs = _ROOTS_CACHE[1] if now - _ROOTS_CACHE[0] < 5 else None
    r = next((x for x in rs or [] if x["key"] == key), None)
    if r is None:
        rs = ide_roots()
        _ROOTS_CACHE[:] = [now, rs]
        r = next((x for x in rs if x["key"] == key), None)
    if r and r["kind"] == "remote":
        raise ValueError("원격(SSH) 폴더에서는 아직 안 되는 기능입니다 — 파일·찾기·바뀐 파일·diff·저장·터미널만 됩니다")
    if not r:
        raise ValueError("작업 폴더 목록에 없는 폴더입니다 — 목록을 다시 불러 주세요")
    return r["path"]


_IDE4 = None


def ide4_get():
    """4차 기능 모음 — 처음 부를 때 하나 만든다."""
    global _IDE4
    if _IDE4 is None:
        _IDE4 = ide4.Ide4(LOCALDATA, ide_root, ide_roots, TERMS, log, ide_ai_run, chat_runner.setup_blocked, ide_remote)
    return _IDE4


IDE_LOGS = os.path.join(LOCALDATA, "ide-logs.json")          # 2차 ② 로그 보기 — 사용자가 넣은 로그 파일·폴더

LOGS_MAX = 60


def ide_logs():
    v = read_json(IDE_LOGS)
    return [str(x) for x in v if isinstance(x, str)][:60] if isinstance(v, list) else []


def ide_logs_edit(data):
    """로그 파일·폴더 넣기 {add} · 빼기 {del} · 그 자리에서 고치기 {was, add} · 차례 {move, to}. at 은 되돌리기 — 그 자리에, 지금 없는 파일이어도."""
    cur, same = ide_logs(), lambda a, b: ide._norm(a) == ide._norm(b)
    spot = lambda p: next((i for i, x in enumerate(cur) if same(x, str(p))), -1)  # noqa: E731
    if data.get("add"):
        p = os.path.realpath(os.path.expandvars(str(data["add"]).strip().strip('"')))
        if data.get("at") is None and not os.path.exists(p):
            raise ValueError("그런 파일·폴더가 없습니다 — " + p)
        had = spot(p)
        if data.get("was"):
            i = spot(data["was"])
            if i < 0:
                raise ValueError("목록에 없는 로그입니다 — 다시 열어 주세요")
            if had not in (-1, i):
                raise ValueError("이미 목록에 있습니다 — " + p)
            cur[i] = p
        else:
            if had >= 0:
                cur.pop(had)
            elif len(cur) >= LOGS_MAX:
                raise ValueError("로그 목록이 꽉 찼습니다(%d개) — 안 쓰는 것을 빼 주세요" % LOGS_MAX)
            cur.insert(max(0, int(data.get("at") or 0)), p)
        log("[작업대] 로그 넣음 %s" % p)
    elif data.get("del"):
        cur = [x for x in cur if not same(x, str(data["del"]))]
    elif data.get("move"):
        i = spot(data["move"])
        if i < 0:
            raise ValueError("목록에 없는 로그입니다 — 다시 열어 주세요")
        cur.insert(max(0, int(data.get("to") or 0)), cur.pop(i))
    write_json(IDE_LOGS, cur)
    return ide_logs_view()


def ide_logs_view():
    out = []
    for p in ide_logs():
        d = os.path.isdir(p)
        out.append({"path": p, "dir": d, "exists": os.path.exists(p), "files": ide.log_dir(p) if d else []})
    return {"list": out}


def ide_log_ok(path):
    """읽어도 되는 로그 — 넣어 둔 파일 · 넣어 둔 폴더 바로 아래 · 작업 폴더 안(로컬). 실제 경로로 풀어서 본다."""
    full = os.path.realpath(str(path or ""))
    n = ide._norm(full)
    for p in ide_logs():
        b = ide._norm(os.path.realpath(p))
        if n == b or (os.path.isdir(p) and ide._norm(os.path.dirname(full)) == b):
            return full
    for r in ide_roots():
        if r.get("kind") == "remote":
            continue
        b = ide._norm(os.path.realpath(r["path"]))
        if n.startswith(b.rstrip("\\/") + os.sep):
            return full
    raise ValueError("로그 목록에 넣은 파일·폴더나 작업 폴더 안 파일만 볼 수 있습니다")


MOCK = mock.Mock(os.path.join(LOCALDATA, "ide-mock.json"), os.path.join(LOCALDATA, "ide-mock-log.jsonl"))
ICPT = intercept.Intercept(os.path.join(LOCALDATA, "ide-intercept.json"), block=(PORT,))   # 12-15 ⑨ 메신저를 다시 켜면 꺼진 채로
SHAPES = apishape.Shapes(os.path.join(LOCALDATA, "api-shapes.json"))   # 12-15 ④-2 .http·가로채기를 지난 JSON 응답의 모양
STAN = stancheck.Stan()                                    # 12-15 4차 ③ 작업 폴더마다 마지막 정적 분석 결과
ICPT.on_done = lambda m, u, st, body, ct: SHAPES.observe(m, u, st, body.decode("utf-8", "replace") if isinstance(body, bytes) else body, ct, "가로채기")
WEBPREV = webprev.Preview(block=(PORT,))                  # 12-15 ⑥ 메신저 포트는 미리 보기로 못 열게  # 2차 ③ Mock API — 메신저를 다시 켜면 꺼진 채로(기록은 남음, 12-15)


dbgp.DIR = os.path.join(LOCALDATA, "xdebug")                 # Ⓘ6 받은 Xdebug DLL 자리
TERMS = term.Manager()                                      # 작업대 터미널(2단계) — 창을 닫아도 30분 살려 둔다
term.LIMITS = usagemeter.PATH = os.path.join(LOCALDATA, "claude-limits.json")   # ⑪ 구독 한도(5시간·한 주)
term.STATE_DIR = os.path.join(LOCALDATA, "term")            # ⓑ claude 훅 상태·settings 파일


def ide_root_of(path):
    """path 가 들어 있는 작업 폴더(가장 깊은 것) — 없으면 None. 대화 → 터미널로 이어 하기에서 그 일의 폴더가 작업 폴더 안인지 본다."""
    if not path or not os.path.isdir(path):
        return None
    p = ide._norm(path)
    best = None
    for r in ide_roots():
        b = ide._norm(r["path"])
        if (p == b or p.startswith(b.rstrip("\\/") + os.sep)) and (not best or len(b) > len(ide._norm(best["path"]))):
            best = r
    return best


def term_job(key):
    """대화 key → (대화, 작업) — 이어 할 Claude 세션이 있는 끝난 작업일 때만."""
    t = thread_by_key(key)
    job = job_read(t.get("job")) if t and t.get("job") else None
    if not job or job.get("status") not in ("done", "error"):
        return t, None
    sid = str(job.get("session_id") or "")
    return t, (job if re.fullmatch(r"[A-Za-z0-9-]{8,80}", sid) else None)


def term_action(data):
    """🧰 터미널 {act: open, root, path, cmd: shell|claude|resume, thread, cols, rows} · {act: close, id} · {act: rename, id, title}."""
    act = data.get("act") or "open"
    if act == "close":
        return TERMS.close(data.get("id"))
    if act == "rename":
        return TERMS.rename(data.get("id"), data.get("title"))
    if act in ("plan", "plan_answer"):                      # 12-15 ③ 계획 검토 — 터미널 claude 가 ExitPlanMode 에서 기다리는 계획
        tm = TERMS.get(data.get("id"))
        if not tm:
            raise ValueError("그 터미널이 없습니다")
        if act == "plan":
            return tm.plan() or {}
        log("[작업대] 계획 %s %s" % (data.get("decision"), tm.title))
        return tm.plan_answer(str(data.get("plan_id") or ""), data.get("decision"), data.get("feedback") or "")
    if act != "open":
        raise ValueError("모르는 요청입니다")
    kind = data.get("cmd") or "shell"
    if kind == "resume" and data.get("session"):            # 12-15 세션 찾기 — 아무 Claude 세션이나 그 폴더에서 claude --resume
        sid = str(data["session"])
        inf = SESS.info(sid) if sessfind.SID_RE.fullmatch(sid) else None
        if not inf or not os.path.isdir(inf.get("cwd") or ""):
            raise ValueError("그 세션의 폴더를 찾지 못했습니다")
        r = ide_root_of(inf["cwd"])
        if not r:
            raise ValueError("그 세션의 폴더가 작업대 작업 폴더 목록에 없습니다: %s" % inf["cwd"])
        job = {"session_id": sid}
        cwd, title = inf["cwd"], "이어 하기 " + sid[:8]
    elif kind == "resume":
        t, job = term_job(data.get("thread"))
        if not job:
            raise ValueError("이어 할 Claude 세션이 없는 대화입니다(끝난 일만 이어 할 수 있어요)")
        r = ide_root_of(job.get("workdir") or "")
        if not r:
            raise ValueError("그 일의 폴더가 작업대 작업 폴더 목록에 없습니다: %s" % (job.get("workdir") or "?"))
        cwd, title = job["workdir"], "T%s 이어 하기" % (t.get("no") or "?")
    elif kind == "install":                                 # ⓓ 언어 서버 설치 — 명령은 lsp.SERVERS 에 적힌 것만
        r = next((x for x in ide_roots() if x["key"] == data.get("root")), None) or (ide_roots() or [None])[0]
        if not r:
            raise ValueError("작업 폴더가 없습니다")
        inst, name = dap.install_cmd() if data.get("lang") == "debugpy" else lsp.install_cmd(data.get("lang"))
        cwd, title = r["path"], "설치 " + name
    elif kind in ("shell", "claude", "run"):
        r = next((x for x in ide_roots() if x["key"] == data.get("root")), None)
        if not r:
            raise ValueError("작업 폴더 목록에 없는 폴더입니다 — 목록을 다시 불러 주세요")
        if r["kind"] == "remote":                           # Ⓘ9f 이 PC 의 ssh 로 서버의 그 폴더에 — claude 는 서버에서 직접 치기
            if kind == "claude":
                raise ValueError("원격 폴더에서는 터미널을 열고 서버에서 claude 를 직접 실행해 주세요")
            argv = remote.term_argv(remote.parse_spec(r["spec"]), data.get("path") or "")
            title = "🌐 " + r["name"] if kind == "shell" else "▶ " + (re.sub(r"\s+", " ", str(data.get("title") or "")).strip()[:30] or "실행")
            tm = TERMS.open(os.path.expanduser("~"), argv, title, data.get("cols"), data.get("rows"), r["path"], term.new_id(), "")
            log("[작업대] 원격 터미널 열기 %s" % r["path"])
            return tm.info()
        cwd = ide.resolve(r["path"], data.get("path") or "")
        if not os.path.isdir(cwd):
            raise ValueError("폴더가 아닙니다")
        title = "claude" if kind == "claude" else (os.path.basename(cwd.rstrip("\\/")) or cwd)
        if kind == "run":                                   # Ⓘ3 실행 구성 — 보통 셸을 열고, 명령은 화면이 사람이 친 것처럼 넣는다
            title = (re.sub(r"\s+", " ", str(data.get("title") or "")).strip()[:30] or "실행")
            title = title if title.startswith("🐞") else "▶ " + title      # Ⓘ4 디버그 터미널은 🐞 만
    else:
        raise ValueError("모르는 터미널 종류입니다")
    tid, state_file = term.new_id(), ""
    if kind in ("shell", "run"):
        argv = term.default_shell()
    elif kind == "install":
        argv = term.shell_running(inst)
    else:
        claude = RUNNER.claude_cmd()
        if not claude:
            raise ValueError("이 PC 에서 claude 를 찾지 못했습니다 — Claude Code 설치 뒤 다시 해 주세요")
        settings, state_file = term.hook_settings(tid)      # ⓑ 일하는 중·답 기다림·끝 — 이 claude 에만 붙는 훅
        mcp = ["--mcp-config", MCP_CONFIG] if os.path.isfile(MCP_CONFIG) else []   # 12-15 ④-1 D&C 도구(읽기만, 허락 없이 — settings 에서 허용)
        argv = term.shell_running(claude + ["--settings", settings] + mcp + (["--resume", job["session_id"]] if kind == "resume" else []))
    tm = TERMS.open(cwd, argv, title, data.get("cols"), data.get("rows"), r["path"], tid, state_file)
    log("[작업대] 터미널 열기 %s · %s" % (title, cwd))
    return tm.info()


PR_PATH = os.path.join(LOCALDATA, "pr-watch.json")   # 대화 key → {ref, seen{comments,reviews,ci,state}, events[], err, at}
PR_LOCK = threading.Lock()
PR_EVERY = 300                                      # 5분마다


def pr_load():
    d = _read_local(PR_PATH, {})
    return d if isinstance(d, dict) else {}


def pr_check(key, w):
    """한 대화의 PR 을 gh 로 보고 새 일(코멘트·리뷰·CI 실패·닫힘)을 events 에 쌓는다. 처음 볼 땐 지금 것을 본 것으로."""
    try:
        cur = dnc_more.pr_fetch(w["ref"])
    except Exception as e:
        w.update(err=str(e)[:300], at=time.time())
        return w
    first = not w.get("seen")
    ev = [] if first else dnc_more.pr_events(w.get("seen"), cur)
    for e in ev:
        e["at"] = time.time()
    w.update(seen={"comments": len(cur["comments"]), "reviews": len(cur["reviews"]), "ci": cur["ci"], "state": cur["state"]},
             events=(w.get("events") or []) + ev, err="", at=time.time(), url=cur.get("url"), title=cur.get("title"), ci=cur["ci"])
    if ev:
        log("[PR] %s 새 일 %d개 — %s" % (w["ref"], len(ev), ev[0]["text"][:80]))
    if w.get("auto"):
        pr_back(key, w)
    return w


def pr_thread(key):
    """되돌려 맡길 수 있는 대화 — 번호가 있고 수정 허용이어야 한다."""
    t = next((x for x in BOX.threads() if x["key"] == key), None)
    if not t or not t.get("no"):
        raise ValueError("아직 번호가 없는 대화입니다 — 첫 회신이 오면 맡길 수 있습니다")
    if t.get("mode") != "write":
        raise ValueError("읽기 전용 대화라 고칠 수 없습니다 — 수정 허용 대화에서 쓰세요")
    return t


def pr_back(key, w, once=False):
    """되돌려 맡기기(12-16) — CI 실패·충돌·리뷰를 이 대화의 대기열에 넣는다(지금 일이 있으면 끝난 뒤에). once 면 「지금 맡기기」 — 지난 기록과 상관없이 지금 걸린 것."""
    try:
        t = pr_thread(key)
        cur = prback.look(w["ref"])
        todo, back, why = prback.plan({} if once else w.get("back"), cur)
        if once:
            back = dict(w.get("back") or {}, **{k: v for k, v in back.items() if k != "tries"}, tries=0)   # 사람이 눌렀으면 횟수를 새로 센다
        if todo["ci"] or todo["conflict"] or todo["said"]:
            lg = prback.logs(w["ref"], todo["ci"])
            hold_add({"text": prback.prompt(w["ref"], cur, todo, lg)}, t)
            what = " · ".join(x for x in ("CI 실패" if todo["ci"] else "", "충돌" if todo["conflict"] else "", "리뷰 %d" % len(todo["said"]) if todo["said"] else "") if x)
            w["backs"] = ((w.get("backs") or []) + [{"at": time.time(), "what": what}])[-20:]
            log("[PR] %s 되돌려 맡김 T%s — %s" % (w["ref"], t["no"], what))
        elif once:
            raise ValueError("아직 검사가 도는 중입니다 — 끝난 뒤에 맡기세요" if cur["pending"] else "지금 실패한 검사나 충돌이 없습니다")
        if why:
            w["events"] = (w.get("events") or []) + [{"kind": "멈춤", "text": why, "at": time.time()}]
        w.update(back=back, back_err="")
    except Exception as e:
        if once:
            raise
        w["back_err"] = str(e)[:300]
    return w


# ----------------------------------------------------------------- 다른 AI 검수 (12-16, gatecheck.py) — 켜 둔 대화의 일이 끝날 때마다
GATE_PATH = os.path.join(LOCALDATA, "gate.json")     # 대화 key → {on, cmd, model, job(마지막으로 본 작업), tries, state, log[{at, pass, brief, …}]}
GATE_LOCK = threading.Lock()


def gate_load():
    d = _read_local(GATE_PATH, {})
    return d if isinstance(d, dict) else {}


def gate_put(key, **kw):
    with GATE_LOCK:
        d = gate_load()
        d[key] = dict(d.get(key) or {}, **kw)
        _write_local(GATE_PATH, d)
    BOX.version += 1
    return d[key]


def gate_want(t):
    """검수하는 쪽이 볼 맡긴 일 — 내가 쓴 말만(처음 것과 마지막 다섯), 검수가 되돌린 말은 빼고."""
    ms = [str(m.get("text") or "").strip() for m in t.get("msgs") or [] if not m.get("bot")]
    ms = [m for m in ms if m and gatecheck.MARK not in m[:200]]
    return "\n\n[이어서 한 말]\n".join([ms[0][:6000]] + [m[:1500] for m in ms[1:][-5:]]) if ms else ""


def gate_due(t, g):
    """지금 검수할 작업 — 끝난 수정 작업이고, 되물음·대기 중인 말이 없고, 아직 안 본 것."""
    if not g.get("on") or t.get("mode") != "write" or t.get("status") != "done" or not t.get("job") or t["job"] == g.get("job") or t.get("ask") or load_held().get(t["key"]):
        return None
    j = job_read(t["job"])
    return j if j and j.get("status") == "done" and os.path.isdir(str(j.get("workdir") or "")) else None


def gate_run(t, g, job):
    key = t["key"]
    last = next((str(m.get("text") or "") for m in reversed(t.get("msgs") or []) if not m.get("bot")), "")
    tries = int(g.get("tries") or 0) if gatecheck.MARK in last[:200] else 0      # 사람이 새로 시킨 일이면 처음부터 센다
    gate_put(key, job=t["job"], state="running", tries=tries, t0=time.time())
    wd = job["workdir"]
    try:
        root = checkpoint.root_of(wd)
        b, a = (checkpoint._rev(root, checkpoint.ref(job["id"], x)) for x in ("before", "after")) if root else (None, None)
        if not (a and b):
            raise ValueError("이 작업의 전후 기록이 없어 검수할 수 없습니다")
        first = next((x for x in g.get("bases") or [] if x["no"] == tries), None) if tries else None
        base = (first or {}).get("rev") or b                                     # 되돌려 맡긴 뒤에는 처음 시작한 곳부터 본다
        diff = gatecheck.selfrev.text(checkpoint._git(root, "-c", "core.quotepath=false", "diff", "--no-color", "--no-ext-diff", "-U6", base, a, timeout=120))
        if not diff.strip():
            return gate_put(key, state="")
        r = gatecheck.look(ide_ai_run, wd, gate_want(t), diff, g.get("cmd") or "", g.get("model") or "")
    except Exception as e:
        r, base = {"pass": False, "test": None, "items": [], "problems": [], "err": str(e)[:300]}, ""
    row = dict(r, at=time.time(), job=t["job"], brief=gatecheck.brief(r), back=False)
    kw = {"state": "", "tries": 0 if r["pass"] else tries}
    if not r["pass"] and not r["err"] and gate_load().get(key, {}).get("on"):
        if tries < gatecheck.TRIES:
            hold_add({"text": gatecheck.feedback(r)}, t)
            row["back"], kw["tries"], kw["bases"] = True, tries + 1, [{"no": tries + 1, "rev": base}]
        else:
            row["brief"] += " — %d번 고쳐도 안 돼 멈췄습니다. 직접 봐 주세요" % gatecheck.TRIES
    log("[검수] T%s %s" % (t.get("no"), row["brief"]))
    return gate_put(key, log=((gate_load().get(key) or {}).get("log") or [])[-9:] + [row], **kw)


def gate_loop():
    time.sleep(20)
    for k, g in gate_load().items():
        if g.get("state") == "running":                                          # 메신저가 다시 떠서 끊긴 것 — 다시 본다
            gate_put(k, state="", job="")
    while True:
        try:
            on = {k: g for k, g in gate_load().items() if g.get("on")}
            for t in BOX.threads() if on else []:
                j = gate_due(t, on[t["key"]]) if t["key"] in on else None
                if j:
                    gate_run(t, on[t["key"]], j)
        except Exception:
            log("검수 실패 — %s" % traceback.format_exc(limit=2))
        time.sleep(10)


def gate_action(data):
    """{key, on, cmd, model} 켜기·바꾸기 · {key, on: false} 끄기 · {key, now} 마지막 작업을 지금 검수."""
    t = thread_by_key(str(data.get("key") or ""))
    if not t or t.get("mode") != "write":
        raise ValueError("수정 허용 대화에서만 쓸 수 있습니다")
    cmd = str(data.get("cmd") or "").strip()[:500]
    if cmd and chat_runner.setup_blocked(cmd):
        raise ValueError("시험 명령에 지우기·올리기 같은 위험한 것이 있습니다")
    if data.get("now"):
        return gate_put(t["key"], on=True, job="")
    if data.get("on") is False:
        return gate_put(t["key"], on=False)
    g = gate_load().get(t["key"]) or {}
    return gate_put(t["key"], on=True, cmd=cmd, model=data.get("model") if data.get("model") in ("haiku", "sonnet", "opus") else "",
                    job=g.get("job") or (t.get("job") if t.get("status") == "done" else ""))   # 켜기 전에 끝난 일은 「지금 검수」 로만


def pr_loop():
    time.sleep(30)
    while True:
        try:
            for key in list(pr_load()):
                with PR_LOCK:                                                  # 보는 동안 켜고 끄면 덮어쓰거나 두 번 맡기지 않게 끝까지 잡는다
                    d = pr_load()
                    if key in d:
                        d[key] = pr_check(key, dict(d[key]))
                        _write_local(PR_PATH, d)
        except Exception:
            log("PR 확인 실패 — %s" % traceback.format_exc(limit=2))
        time.sleep(PR_EVERY)


def pr_action(data):
    """{key, ref} 지켜보기 시작 · {key, clear} 그만 · {key, ack} 쌓인 일 지우기 · {key, now} 지금 확인 · {key, auto: true|false} 저절로 되돌려 맡기기 · {key, fix} 지금 걸린 것 한 번 맡기기."""
    key = str(data.get("key") or "")
    if not key:
        raise ValueError("대화가 없습니다")
    with PR_LOCK:
        d = pr_load()
        if data.get("clear"):
            d.pop(key, None)
        elif data.get("ack") and key in d:
            d[key]["events"] = []
        elif data.get("ref"):
            if not dnc_more.pr_parse(data["ref"]) and not gitlab.parse(data["ref"]):
                raise ValueError(dnc_more.PR_HOW)
            d[key] = pr_check(key, {"ref": str(data["ref"]).strip()})
        elif "auto" in data and key in d:
            if data["auto"]:
                pr_thread(key)
                d[key].update(auto=True, back={})
                pr_back(key, d[key])
            else:
                d[key].update(auto=False, back_err="")
        elif data.get("fix") and key in d:
            pr_back(key, d[key], once=True)
        elif data.get("now") and key in d:
            d[key] = pr_check(key, d[key])
        _write_local(PR_PATH, d)
        return {"watch": d.get(key)}


def thread_commits(key):
    """커밋에 T번호(11-26) — 그 대화의 작업 폴더에서 메시지에 「D&C: T<번호>」가 든 커밋 최근 10개."""
    t = next((x for x in BOX.threads() if x["key"] == key), None)
    if not t or not t.get("no"):
        return {"commits": []}
    jd, wd = jobs_dir(), ""
    if jd and t.get("job") and re.fullmatch(r"[\w\-]{1,80}", str(t["job"])):
        wd = str((read_json(os.path.join(jd, "%s.json" % t["job"])) or {}).get("workdir") or "")
    if not wd or not os.path.isdir(wd):
        return {"commits": []}
    try:
        r = subprocess.run(["git", "-C", wd, "log", "--branches", "-n", "40", "--fixed-strings", "--grep", "D&C: T%d" % t["no"],
                            "--format=%h\x1f%H\x1f%s\x1f%cr\x1f%B\x1e"], capture_output=True, timeout=20,
                           creationflags=0x08000000 if IS_WIN else 0)
    except (OSError, subprocess.SubprocessError):
        return {"commits": []}
    out, want = [], re.compile(r"D&C: T%d\b" % t["no"])
    for rec in r.stdout.decode("utf-8", "replace").split("\x1e"):
        p = rec.strip("\n").split("\x1f")
        if len(p) >= 5 and want.search(p[4]):
            out.append({"h": p[0], "hash": p[1], "subject": p[2][:120], "when": p[3]})
    return {"commits": out[:10]}


GIT_CACHE = {}                                              # 작업 폴더 → (시각, {branch, dirty})


def thread_workdir(t):
    """그 대화가 맡긴 작업의 작업 폴더 — 게이트웨이 작업 폴더·직접 실행 작업 폴더 어느 쪽이든."""
    jid = str(t.get("job") or "")
    if not re.fullmatch(r"[\w\-]{1,80}", jid):
        return ""
    for d in (jobs_dir(), getattr(RUNNER, "jobs_dir", "")):
        if d and os.path.isfile(os.path.join(d, "%s.json" % jid)):
            wd = str((read_json(os.path.join(d, "%s.json" % jid)) or {}).get("workdir") or "")
            if wd and os.path.isdir(wd):
                return wd
    return ""


def thread_gitinfo(key):
    """P8(11-26) — 그 대화 작업 폴더의 지금 git 브랜치 · 안 커밋한 파일 수. git 저장소가 아니면 빈 값."""
    t = next((x for x in BOX.threads() if x["key"] == key), None)
    wd = thread_workdir(t) if t else ""
    if not wd:
        return {}
    hit = GIT_CACHE.get(wd)
    if hit and time.time() - hit[0] < 20:
        return hit[1]
    info, nw = {}, {"creationflags": 0x08000000} if IS_WIN else {}
    try:
        b = subprocess.run(["git", "-C", wd, "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, timeout=10, **nw)
        if b.returncode == 0:
            st = subprocess.run(["git", "-C", wd, "status", "--porcelain=v1"], capture_output=True, timeout=15, **nw)
            info = {"branch": b.stdout.decode("utf-8", "replace").strip()[:80],
                    "dirty": len([ln for ln in st.stdout.decode("utf-8", "replace").splitlines() if ln.strip()]) if st.returncode == 0 else None}
    except (OSError, subprocess.SubprocessError):
        info = {}
    GIT_CACHE[wd] = (time.time(), info)
    return info


def thread_extra(t, held):
    """목록·상세용 — 내가 쓴 말의 #태그, 주고받은 말에 나온 다른 대화 번호(T12), 맡아 둔 이어 말하기."""
    tags, refs = [], set()
    for m in t.get("msgs") or []:
        text = str(m.get("text") or "")
        if not m.get("bot"):
            for g in TAG_RE.findall(text):
                if g.lower() not in TAG_SKIP and not g.isdigit() and g not in tags:
                    tags.append(g)
        refs.update(int(x) for x in TREF_RE.findall(text))
    refs.discard(t.get("no"))
    items = held.get(t["key"], [])
    hl = [{"id": x.get("id"), "ts": x.get("ts"), "until": x.get("until"), "go": bool(x.get("go")), "sched": bool(x.get("sched")), "say": bool(x.get("say")),
           "plain": not ((x.get("data") or {}).get("files") or (x.get("data") or {}).get("picks")),
           "text": str((x.get("data") or {}).get("text") or "")[:400]}
          for x in items]
    first = next((m for m in t.get("msgs") or [] if not m.get("bot")), None)
    fm = re.match(r"^@([\w.\-]+)", str((first or {}).get("text") or ""))
    return {"tags": tags[:8], "refs": sorted(refs)[:30], "held": hl, "held_paused": held_paused(t, items), "folder": fm.group(1) if fm else ""}



# ----------------------------------------------------------------- 넷째 묶음(11-30) — A2 교정 → 규칙 제안 · A3 일하는 동안 절전 막기

RULES_SKIP_PATH = os.path.join(LOCALDATA, "rules-dismissed.json")   # 「아니요」 한 제안·이미 넣은 제안 id
RULES_CACHE = [0.0, None]


def awake_busy():
    """이 PC 에서 맡은 일이 대기·실행 중인가 — 게이트웨이 인박스나 직접 실행 작업 폴더를 읽을 수 있을 때만(다른 PC 는 늘 아님)."""
    by_no, by_mid = local_jobs()
    return any(j.get("status") in ("queued", "running") for j in list(by_no.values()) + list(by_mid.values()))


AWAKE = dnc_more.Awake(awake_busy, os.path.join(LOCALDATA, "awake.json"))


def folder_workdirs(threads):
    """폴더 키 → 이 PC 작업 폴더(그 폴더 최근 대화의 작업 기록에서). 따로 해 보기였으면 원래 폴더."""
    out = {}
    for t in sorted(threads, key=lambda x: x.get("ts") or 0, reverse=True):
        f = t.get("folder") or ""
        if f in out or not t.get("job"):
            continue
        wt = thread_wt(t) or {}
        wd = wt.get("origin") or wt.get("repo") or thread_workdir(t)
        if wd and os.path.isdir(wd) and ".dnc-wt" not in wd.replace("\\", "/"):
            out[f] = wd
    return out


def rules_info():
    """「규칙 제안」 — 이어 말하기에서 두 번 넘게 되풀이한 지적(폴더별). 1분 캐시."""
    if RULES_CACHE[1] is not None and time.time() - RULES_CACHE[0] < 60:
        return RULES_CACHE[1]
    with BOX.lock:                                  # 지우거나 비운 대화도 — 지적한 기록은 남아 있다
        msgs = [dict(m) for m in BOX.msgs.values()]
    threads = build_threads(msgs, *local_jobs())
    for t in threads:
        t.update(thread_extra(t, {}))
    wds = folder_workdirs(threads)
    existing = {f: dnc_more.read_claude_md(wd) for f, wd in wds.items()}
    rows = dnc_more.suggest(threads, set(_read_local(RULES_SKIP_PATH, [])), existing)
    for r in rows:
        r["workdir"] = wds.get(r["folder"], "")
    RULES_CACHE[:] = [time.time(), {"rules": rows}]
    return RULES_CACHE[1]


def rules_action(data):
    """{id, dismiss} 제안 접기 · {id, folder, text} 그 폴더 CLAUDE.md 에 한 줄(폴더 경로는 화면이 아니라 여기서 찾는다)."""
    rid = str(data.get("id") or "")[:20]
    RULES_CACHE[0] = 0.0
    skip = _read_local(RULES_SKIP_PATH, [])
    if data.get("dismiss"):
        _write_local(RULES_SKIP_PATH, (skip + [rid])[-500:])
        return {"ok": True}
    folder = str(data.get("folder") or "")
    rules_info()
    wd = next((r.get("workdir") for r in (RULES_CACHE[1] or {}).get("rules", []) if r.get("folder") == folder and r.get("workdir")), "")
    r = dnc_more.append_rule(wd or folder_workdirs(BOX.threads()).get(folder, ""), data.get("text"))
    _write_local(RULES_SKIP_PATH, (skip + [rid])[-500:])
    log("[규칙] %s 에 한 줄 더함 — %s" % (r["path"], r["line"]))
    return r


# ----------------------------------------------------------------- 셋째 묶음 뒷부분(11-26) — ④ diff · ⑤⑥ 따로 해 보기 · P4 옆 질문 · P7 한도 · P10 남은 프로세스

def job_read(jid):
    """작업 JSON — 게이트웨이 인박스·직접 실행 어느 쪽이든."""
    jid = str(jid or "")
    if not re.fullmatch(r"[\w\-]{1,80}", jid):
        return None
    for d in (jobs_dir(), getattr(RUNNER, "jobs_dir", "")):
        if d and os.path.isfile(os.path.join(d, "%s.json" % jid)):
            j = read_json(os.path.join(d, "%s.json" % jid))
            if isinstance(j, dict) and j.get("id"):
                return j
    return None


def thread_by_key(key):
    return next((x for x in BOX.threads() if x["key"] == key), None)


def job_diff(data):
    """④ 바뀐 파일 하나의 차이 — 되돌리기 스냅샷(before..after)으로. 토큰 있는 POST 로만(파일 내용이 실린다)."""
    job = job_read(data.get("job"))
    if not job or job.get("status") not in ("done", "error"):
        raise ValueError("끝난 작업만 차이를 볼 수 있습니다")
    return dnc_extra.diff_file(job.get("workdir") or "", job["id"], data.get("path"))


def thread_wt(t):
    job = job_read(t.get("job")) if t else None
    wt = (job or {}).get("wt")
    return wt if isinstance(wt, dict) else None


JOBX_CACHE = {}                                             # 대화 key → (시각, 값)


def thread_jobx(key):
    """상세 패널용 — 따로 해 본 작업 공간 상태(⑤⑥) · 옆 질문(P4)."""
    t = thread_by_key(key)
    if not t:
        return {}
    hit = JOBX_CACHE.get(key)
    if hit and time.time() - hit[0] < 10 and hit[1].get("job") == t.get("job"):
        out = dict(hit[1])
    else:
        wt = thread_wt(t)
        out = {"job": t.get("job"), "wt": dict(dnc_extra.wt_state(wt), origin=wt.get("origin") or wt.get("repo")) if wt else None}
        if out["wt"] and out["wt"].get("exists"):
            out["wt"]["script"] = wtscript.status(wt)
        JOBX_CACHE[key] = (time.time(), out)
        out = dict(out)
    out["side"] = side_load().get(key, [])[-10:]
    out["term"] = bool(ide_on() and term.HAVE and term_job(key)[1])          # 🧰 「터미널로 이어 하기」 단추를 보일지
    return out


def wtscript_action(data):
    """따로 돌리기 준비·실행 스크립트 — 허락(이 PC 에서 이 내용만) · ▶ 실행 · ■ 멈춤 · 로그."""
    t = thread_by_key(data.get("key"))
    wt = thread_wt(t)
    if not wt or not os.path.isdir(str(wt.get("path") or "")):
        raise ValueError("따로 해 본 작업 공간이 없습니다")
    act = data.get("act")
    if act == "approve":
        c = wtscript.approve(wt["repo"])
        log("[따로] 스크립트 허락 %s · setup=%s · run=%s" % (wt["repo"], c["setup"][:60], c["run"][:60]))
        r = wtscript.status(wt)
        if data.get("setup") and c["setup"]:
            r["note"] = wtscript.setup(wt, chat_runner.setup_blocked)
            r = dict(wtscript.status(wt), note=r["note"])
    elif act == "run":
        r = wtscript.run(wt)
        log("[따로] 실행 %s · 포트 %s" % (wt["branch"], r.get("ports")))
    elif act == "stop":
        r = wtscript.stop(wt)
    elif act == "log":
        r = {"text": wtscript.tail(wt, data.get("kind") or "run")}
    else:
        raise ValueError("모르는 동작입니다")
    JOBX_CACHE.pop(t.get("key"), None)
    return r


def worktree_action(data):
    """⑤ [합치기] · [버리기] — 화면의 확인 창을 거친 요청만 온다."""
    t = thread_by_key(data.get("key"))
    wt = thread_wt(t)
    if not wt:
        raise ValueError("따로 해 본 작업이 아닙니다")
    if t.get("status") in HOLD_STATUSES:
        raise ValueError("일이 끝난 뒤에 합치거나 버릴 수 있습니다")
    act = data.get("action")
    if act == "merge":
        r = dnc_extra.wt_merge(wt, "D&C: T%s 따로 해 보기 합치기 — %s" % (t.get("no") or "?", str(t.get("title") or "")[:60]))
    elif act == "drop":
        r = dnc_extra.wt_drop(wt)
    else:
        raise ValueError("알 수 없는 동작입니다")
    JOBX_CACHE.pop(t["key"], None)
    log("따로 해 보기 %s T%s — %s" % (act, t.get("no"), r))
    BOX.version += 1
    return r


SIDE_PATH = os.path.join(LOCALDATA, "side.json")           # P4 옆 질문 {대화 key: [{id, q, ts, status, a}]} — 이 PC 에만
SIDE_LOCK = threading.Lock()


def side_load():
    try:
        with open(SIDE_PATH, encoding="utf-8") as f:
            h = json.load(f)
        return h if isinstance(h, dict) else {}
    except (OSError, ValueError):
        return {}


def side_put(key, item):
    with SIDE_LOCK:
        h = side_load()
        lst = [x for x in h.get(key, []) if x.get("id") != item["id"]] + [dict(item)]
        h[key] = lst[-20:]
        os.makedirs(LOCALDATA, exist_ok=True)
        with open(SIDE_PATH, "w", encoding="utf-8") as f:
            json.dump(h, f, ensure_ascii=False)
    JOBX_CACHE.pop(key, None)
    BOX.version += 1


def side_ask(data):
    """P4 옆 질문 — 일하는 세션을 --fork-session 으로 갈라 읽기 전용으로 답한다(본 작업은 그대로)."""
    t, q = thread_by_key(data.get("key")), str(data.get("q") or "").strip()[:2000]
    if not t or not q:
        raise ValueError("물을 말을 적어 주세요")
    job = job_read(t.get("job"))
    if not job:
        raise ValueError("이 PC 에서 맡긴 일만 옆에서 물을 수 있습니다")
    sid = str(job.get("session_id") or "")
    if not sid:
        try:
            since = datetime.strptime(job.get("started_at") or "", "%Y-%m-%d %H:%M:%S").timestamp() - 5
            path = find_transcript(job, since)
            sid = os.path.splitext(os.path.basename(path))[0] if path else ""
        except ValueError:
            sid = ""
    if not chat_runner.SESSION_RE.match(sid):
        raise ValueError("이 작업의 Claude 세션을 아직 못 찾았습니다 — 조금 뒤 다시 물어 주세요")
    claude = RUNNER.claude_cmd()
    if not claude:
        raise ValueError(chat_runner.NO_CLAUDE)
    item = {"id": secrets.token_hex(4), "q": q, "ts": time.time(), "status": "running", "a": ""}
    side_put(t["key"], item)
    threading.Thread(target=side_run, args=(t["key"], item, claude, sid, job), daemon=True).start()
    log("옆 질문 T%s — %s" % (t.get("no"), q[:60]))
    return {"ok": True, "id": item["id"]}


def ide_ai_run(prompt, rp, kind, tools=("Read", "Glob", "Grep"), turns=40, model="", edit=False):
    """4차 기능이 쓰는 claude -p 한 번 — 읽기 도구만, 도구 안전장치(guard) 그대로. → AiRun (진행은 /api/ide/ai?id=)"""
    claude = RUNNER.claude_cmd()
    if not claude:
        raise ValueError(chat_runner.NO_CLAUDE)
    tools = [t for t in tools if t in ("Read", "Glob", "Grep")]
    base = os.path.join(LOCALDATA, "ide-ai-" + secrets.token_hex(4))
    guard = chat_runner.guard_settings(tools, base, sys.modules[__name__]) if tools else ""
    args = list(claude) + (["--settings", guard] if guard else []) + (["--model", model] if model else []) + [
        "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages", "--permission-mode", "dontAsk", "--max-turns", str(turns)]
    if edit:                                                 # ⑦ 고치기 — 따로 만든 작업 공간 안에서만. 명령·웹·MCP 없음, 폴더 밖 쓰기는 거절됨
        args[args.index("dontAsk")] = "acceptEdits"
        args[args.index("--max-turns") + 1] = "100"
        args += ["--restricted", "--strict-mcp-config", "--permission-prompts", "none", "--tools", ",".join(tools + ["Edit", "Write"])]
    else:
        args += (["--allowedTools"] + tools) if tools else ["--tools", ""]
    log("[작업대] AI %s" % kind)
    return ide.AiRun(args, prompt, rp, kind, [base + ".guard.json"])


def ide_ai_start(data):
    """Ⓘ5 작업대 AI — claude -p(stream-json)를 작업 폴더에서 읽기 도구만(커밋 메시지는 도구 없이) 열어 둔다. 파일은 화면이 받기 눌러야 바뀐다."""
    claude = RUNNER.claude_cmd()
    if not claude:
        raise ValueError(chat_runner.NO_CLAUDE)
    kind, rp = str(data.get("kind") or ""), ide_root(data.get("root"))
    if kind == "commit":
        prompt, tools = ide.ai_commit_prompt(rp), []
    elif kind == "complete":                                 # Ⓘ9 이어 쓰기 — 도구 없이 빠른 모델로(부를 때만 돈다)
        prompt, tools = ide.ai_prompt(kind, data), []
    else:
        prompt, tools = ide.ai_prompt(kind, data), ["Read", "Glob", "Grep"]
    base = os.path.join(LOCALDATA, "ide-ai-" + secrets.token_hex(4))
    args = list(claude) + ["-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
                           "--permission-mode", "dontAsk", "--max-turns", "12" if tools else "2"]
    args += (["--allowedTools"] + tools) if tools else ["--tools", ""]
    if kind == "complete":
        args[args.index("-p"):args.index("-p")] = ["--model", "haiku"]
    guard = chat_runner.guard_settings(tools, base, sys.modules[__name__]) if tools else ""
    if guard:
        args[args.index("-p"):args.index("-p")] = ["--settings", guard]
    ar = ide.AiRun(args, prompt, rp, kind, [base + ".guard.json"])
    log("[작업대] AI %s %s" % (kind, str(data.get("path") or "")[:80]))
    return {"id": ar.id}


def side_run(key, item, claude, sid, job):
    base = os.path.join(LOCALDATA, "side-" + item["id"])
    try:
        guard = chat_runner.guard_settings(["Read", "Glob", "Grep"], base, sys.modules[__name__])
        if dnc_extra.fork_supported(claude):
            args, prompt = dnc_extra.side_args(claude, sid, guard), dnc_extra.SIDE_NOTE + item["q"]
        else:                                                # 세션을 못 가르는 claude — 맡긴 일을 붙인 새 읽기 전용 질문
            args = list(claude) + ["-p", "--output-format", "json", "--permission-mode", "dontAsk", "--allowedTools", "Read", "Glob", "Grep"]
            if guard:
                args[args.index("-p"):args.index("-p")] = ["--settings", guard]
            prompt = dnc_extra.SIDE_NOTE + item["q"] + "\n\n[본 작업에 맡긴 일]\n" + str(job.get("prompt") or "")[:3000]
        wd = job.get("workdir") if os.path.isdir(job.get("workdir") or "") else None
        p = subprocess.run(args, input=prompt.encode("utf-8"), capture_output=True, timeout=900, cwd=wd,
                           creationflags=0x08000000 if IS_WIN else 0)
        out, res = p.stdout.decode("utf-8", "replace").strip(), None
        for cand in [out] + out.splitlines()[::-1]:
            try:
                res = json.loads(cand)
                break
            except ValueError:
                continue
        if isinstance(res, dict) and res.get("result"):
            item.update(status="done", a=str(res.get("result"))[:8000])
        else:
            item.update(status="error", a=(p.stderr.decode("utf-8", "replace").strip() or out or "답을 받지 못했습니다")[-800:])
    except Exception as e:
        item.update(status="error", a="%s" % e)
    finally:
        try:
            os.remove(base + ".guard.json")
        except OSError:
            pass
    side_put(key, item)


LIMIT_SEEN_PATH = os.path.join(LOCALDATA, "limit-seen.json")


def limit_scan():
    """P7 — 사용 한도 오류로 끝난 대화는 마지막 지시를 한도 풀리는 시각까지 맡아 뒀다가 보낸다(답 하나에 한 번)."""
    try:
        with open(LIMIT_SEEN_PATH, encoding="utf-8") as f:
            seen = json.load(f)
    except (OSError, ValueError):
        seen = {}
    try:
        wait = max(5, int(load_cfg()[0].get("limit_retry_minutes") or 60))
    except (TypeError, ValueError):
        wait = 60
    changed = False
    for t in BOX.threads():
        msgs = t.get("msgs") or []
        if t.get("status") not in ("done", "error") or not t.get("no") or not msgs or not msgs[-1].get("bot"):
            continue
        last = msgs[-1]
        mid = str(last.get("id") or last.get("ts"))
        if seen.get(t["key"]) == mid:
            continue
        until = dnc_extra.limit_reset(str(last.get("text") or "") + "\n" + str(last.get("foot") or ""), default_min=wait)
        if until is None:
            continue
        seen[t["key"]], changed = mid, True
        ask = next((m for m in reversed(msgs) if not m.get("bot") and str(m.get("text") or "").strip()), None)
        if not ask:
            continue
        with HELD_LOCK:
            h = load_held()
            h.setdefault(t["key"], []).append({"id": secrets.token_hex(4), "ts": time.time(), "until": until, "limit": True,
                                               "data": {"text": str(ask.get("text"))[:4000]}})
            save_held(h)
        log("한도 — T%s 지시를 %s 에 다시 보냄" % (t.get("no"), datetime.fromtimestamp(until).strftime("%m-%d %H:%M")))
    if changed:
        os.makedirs(LOCALDATA, exist_ok=True)
        with open(LIMIT_SEEN_PATH, "w", encoding="utf-8") as f:
            json.dump(seen, f)
        BOX.version += 1


def thread_leftovers(data, kill=False):
    """P10 끝난 작업이 남긴 프로세스 — 목록(kill=False) · 고른 PID 끄기(kill=True, 다시 골라 본 것만)."""
    t = thread_by_key(data.get("key"))
    job = job_read(t.get("job")) if t else None
    if not job:
        raise ValueError("이 PC 에서 맡긴 일이 아닙니다")
    if job.get("status") not in ("done", "error"):
        raise ValueError("일이 끝난 뒤에 확인할 수 있습니다")
    if kill:
        r = dnc_extra.kill_leftovers(job, data.get("pids"))
        log("남은 프로세스 정리 T%s — 끔 %d · 실패 %d" % (t.get("no"), len(r["killed"]), len(r["failed"])))
        return r
    return {"procs": dnc_extra.leftovers(job), "supported": IS_WIN}


# ----------------------------------------------------------------- 메일함 감시

class Box:
    def __init__(self):
        self.lock = threading.Lock()
        self.msgs = {}            # Message-ID(또는 폴더#uid) → 메시지
        self.seen = {}            # (폴더, uidvalidity) → 이미 본 uid 집합
        self.echo = []            # 보냈지만 아직 메일함에서 못 본 내 말(바로 화면에 보이게)
        self.error = ""
        self.polled = 0.0
        self.wake = threading.Event()
        self.version = 0

    def poll(self):
        cfg, _src = load_cfg()
        if cfg.get("mail_via") != "local" and os.path.isdir(LOCAL_DIR):     # 메일 없이 쓰다가 메일을 연결한 PC — 그때 대화도 이어 보이게
            if self._read(localbox.LocalBox(LOCAL_DIR), dict(cfg, folders=["INBOX"], lookback_days=LOCAL_DAYS)):
                self.version += 1
        if not cfg.get("user") or not cfg.get("password_enc"):
            self.error = "setup"
            return
        changed = self._read(imap_connect(cfg, password(cfg)), cfg)
        self.error = ""
        self.polled = time.time()
        if changed:
            self.version += 1

    def _read(self, m, cfg):
        """연결 m 에서 새 글을 읽어 담는다. 담은 것이 있으면 True."""
        since = (datetime.now() - timedelta(days=int(cfg.get("lookback_days", 14)))).strftime("%d-%b-%Y")
        changed = False
        try:
            for box in resolve_folders(m, cfg.get("folders") or ["INBOX"]):
                typ, _ = m.select('"%s"' % box, readonly=True)
                if typ != "OK":
                    continue
                uv = (m.untagged_responses.get("UIDVALIDITY") or [b"0"])[0]
                seen = self.seen.setdefault((box, uv), set())
                typ, data = m.uid("SEARCH", "SINCE", since)
                if typ != "OK" or not data or not data[0]:
                    continue
                new = [u.decode() for u in data[0].split() if u.decode() not in seen]
                for i in range(0, len(new), 50):
                    chunk = new[i:i + 50]
                    typ, hdrs = m.uid("FETCH", ",".join(chunk), "(UID BODY.PEEK[HEADER.FIELDS (SUBJECT)])")
                    want = []
                    for item in hdrs or []:
                        if not isinstance(item, tuple):
                            continue
                        mu = re.search(rb"UID (\d+)", item[0])
                        subj = strip_re(decode_hdr(email.message_from_bytes(item[1]).get("Subject")))
                        if mu and match_tag(subj, cfg)[0]:
                            want.append(mu.group(1).decode())
                    for u in want:
                        typ, full = m.uid("FETCH", u, "(BODY.PEEK[])")
                        if typ == "OK" and full and isinstance(full[0], tuple):
                            pm = parse_message(full[0][1], cfg)
                            if pm:
                                with self.lock:
                                    self.msgs[pm["id"] or "%s#%s" % (box, u)] = pm
                                    self.echo = [e for e in self.echo if e["id"] != pm["id"]]
                                changed = True
                    seen.update(chunk)
        finally:
            try:
                m.logout()
            except Exception:
                pass
        return changed

    def loop(self):
        while True:
            try:
                self.poll()
            except Exception as e:
                self.error = "%s" % e
                log("메일함 읽기 실패 — %s" % e)
            cfg, _ = load_cfg()
            self.wake.wait(max(5, int(cfg.get("poll_sec", 20))))
            self.wake.clear()

    def threads(self):
        with self.lock:
            msgs = [dict(m) for m in self.msgs.values()] + [dict(e) for e in self.echo]
        hidden, urgent, cleared, held = load_hidden(), load_urgent(), load_cleared(), load_held()
        rd, arch, names = load_read(), load_archived(), load_titles()
        out = []
        for t in build_threads(msgs, *local_jobs()):
            ids = _thread_ids(t)
            if hidden & ids:
                continue
            name = next((names[k] for k in ids if k in names), "")
            if name:
                t["title0"], t["title"] = t["title"], name     # title0 — 메일 제목·찾기에는 원래 이름
            if cleared and (t.get("ts") or 0) <= cleared and not kept_on_clear(t, cleared):
                continue
            t["urgent"] = t["key"] in urgent
            t["unread"] = is_unread(t, rd)
            t["archived"] = t["key"] in arch and (t.get("ts") or 0) <= float(arch[t["key"]] or 0)
            t.update(thread_extra(t, held))
            t["stall"] = stall_minutes(t)
            t["can_say"] = bool(say_job(t))         # 「바로 전하기」 를 보일지(12-16)
            t["now"] = job_now(t)
            t["ports"] = PORTS.get(t.get("job")) if t.get("job") else []
            out.append(t)
        return out + sched_threads(held)               # ⏰ 예약한 새 지시


def load_hidden():
    try:
        with open(HIDDEN_PATH, encoding="utf-8") as f:
            return set(json.load(f))
    except (OSError, ValueError):
        return set()


HIDE_LOCK = threading.Lock()


def _thread_ids(t):
    """이 대화를 가리키는 key 들 — 번호를 받기 전(m:메일)에 지우거나 이름을 바꾼 것이 번호(T12)를 받은 뒤에도 그대로 가게."""
    return {t["key"]} | {"m:" + m["id"] for m in t.get("msgs") or [] if m.get("id")}


def hide_threads(keys, undo=False):
    """대화 지우기(여러 개) — 메일은 그대로, 이 PC 목록에서만 뺀다. undo 면 되살린다(지운 뒤 새 글이 와도 저절로 나오지는 않는다)."""
    keys = {str(k).strip() for k in (keys if isinstance(keys, list) else [keys]) if str(k or "").strip()}
    if not keys:
        raise ValueError("고른 대화가 없습니다")
    if not undo and any(k.startswith("new:") for k in keys):
        raise ValueError("아직 안 보낸 예약입니다 — 숨기면 그대로 보내지니 예약을 취소해 주세요")
    if undo:                                                   # 지울 때와 되살릴 때의 key 가 다를 수 있다(그 사이 번호를 받음)
        with BOX.lock:
            msgs = [dict(m) for m in BOX.msgs.values()] + [dict(e) for e in BOX.echo]
        for t in build_threads(msgs, *local_jobs()):
            ids = _thread_ids(t)
            if ids & keys:
                keys |= ids
    with HIDE_LOCK:
        have = load_hidden()
        have = have - keys if undo else have | keys
        _write_local(HIDDEN_PATH, sorted(have))
    BOX.version += 1
    return {"ok": True, "hidden": len(have)}


def hidden_list():
    """지운 대화 목록(최근 것부터) — 되살리기 화면. 「비우기」로 한꺼번에 치운 것은 빼고 하나씩 지운 것만."""
    hidden, names, cleared = load_hidden(), load_titles(), load_cleared()
    with BOX.lock:
        msgs = [dict(m) for m in BOX.msgs.values()] + [dict(e) for e in BOX.echo]
    out = []
    for t in build_threads(msgs, *local_jobs()):
        ids = _thread_ids(t)
        if hidden & ids and not (cleared and (t.get("ts") or 0) <= cleared):
            out.append({"key": t["key"], "no": t.get("no"), "ts": t.get("ts"), "title": next((names[k] for k in ids if k in names), "") or t["title"], "last": str(t.get("last") or "")[:120]})
    return {"list": sorted(out, key=lambda x: -(x["ts"] or 0))}


def load_titles():
    got = _read_local(TITLES_PATH, {})
    return {k: v for k, v in got.items() if isinstance(v, str) and v} if isinstance(got, dict) else {}


def rename_thread(key, title):
    """대화 이름 바꾸기 — 이 PC 화면에서만(메일 제목은 그대로). 빈칸이면 원래 이름으로."""
    title = re.sub(r"\s+", " ", str(title or "")).strip()[:80]
    t = next((x for x in BOX.threads() if x["key"] == str(key or "")), None)
    if not t or t["key"].startswith("new:"):
        raise ValueError("이름을 바꿀 수 없는 대화입니다")
    with HIDE_LOCK:
        got = {k: v for k, v in load_titles().items() if k not in _thread_ids(t)}
        if title and title != (t.get("title0") or t["title"]):
            got[t["key"]] = title
        _write_local(TITLES_PATH, got)
    BOX.version += 1
    return {"ok": True, "title": title or t.get("title0") or t["title"]}


ACTIVE_STATUSES = ("sent", "queued", "running", "confirm")   # 전체 지우기에서 남기는 대화 — 일하는 중이거나 내 확인을 기다린다
WORKING_STATUSES = ("queued", "running")                     # 이건 언제나 남긴다
STALE_SEC = 6 * 3600   # 보냄·확인 기다림도 지우기 6시간 전보다 오래됐으면 같이 지운다 — 시험하다 남은 옛 대화가 안 지워져 '지우기가 안 된다'(2026-10-22 사용자)


def kept_on_clear(t, cleared):
    status = t.get("status")
    if status in WORKING_STATUSES:
        return True
    return status in ACTIVE_STATUSES and (t.get("ts") or 0) > cleared - STALE_SEC


def load_cleared():
    try:
        with open(CLEARED_PATH, encoding="utf-8") as f:
            return float((json.load(f) or {}).get("before") or 0)
    except (OSError, ValueError, TypeError, AttributeError):
        return 0.0


def clear_threads(undo=False):
    """대화 전체 지우기 — 지금 시각 이전에 마지막 글이 있는 대화를 이 PC 목록에서 뺀다(메일은 그대로).
    일하는 중·확인 기다리는 대화는 남기고, 지운 대화에 새 글이 오면 다시 보인다. undo 면 지우기 전으로 되돌린다."""
    os.makedirs(LOCALDATA, exist_ok=True)
    if undo:
        prev = None
        try:
            with open(CLEARED_PATH, encoding="utf-8") as f:
                prev = (json.load(f) or {}).get("prev")
        except (OSError, ValueError, AttributeError):
            pass
        state = {"before": float(prev or 0)}
    else:
        n = len(BOX.threads())
        state = {"before": time.time(), "prev": load_cleared() or None}
    with open(CLEARED_PATH, "w", encoding="utf-8") as f:
        json.dump(state, f)
    log("대화 전체 지우기%s" % (" — 되돌림" if undo else " (%d개, 메일은 그대로)" % n))
    return {"ok": True, "left": len(BOX.threads())}


# 급건 표시와 저장해 두는 답 — 대화 지우기처럼 이 PC 에만 남긴다(메일·다른 PC 와 나누지 않는다)
def _read_local(path, default):
    return safeio.load(path, default)


def _write_local(path, data):
    safeio.dump(path, data, indent=1)


def load_urgent():
    got = _read_local(URGENT_PATH, [])
    return set(got) if isinstance(got, list) else set()


def set_urgent(key, on):
    """🔥 급건 표시 — 목록 맨 위에 고정하고 눈에 띄게 보인다."""
    key = str(key or "").strip()
    if not key:
        raise ValueError("대화가 없습니다")
    keys = load_urgent()
    (keys.add if on else keys.discard)(key)
    _write_local(URGENT_PATH, sorted(keys))
    BOX.version += 1
    return {"ok": True, "urgent": bool(on)}


# 12-02 메신저 정리 — 안 읽음 · 보관 · 저장한 말 · 반응(슬랙 결). 모두 이 PC 에만, 메일·다른 PC 와 나누지 않는다
READ_PATH = os.path.join(LOCALDATA, "read.json")          # {"base": 처음 켠 시각, "seen": {key: 마지막으로 연 시각}}
ARCHIVE_PATH = os.path.join(LOCALDATA, "archived.json")   # {key: 보관한 시각} — 그 뒤 새 말이 오면 다시 목록에
SAVED_PATH = os.path.join(LOCALDATA, "saved.json")        # [{key, mts, title, text, at}] — 말풍선 북마크(글은 저장 때 복사)
REACT_PATH = os.path.join(LOCALDATA, "reactions.json")    # {key: {mts: [이모지]}}
REACTS = ["👍", "✅", "👀", "❗", "❓", "❤️", "🎉"]            # 옛 반응(이모지) — 화면은 기본 캐릭터 그림으로 바꿔 보여 준다
EMOTE_DIR = os.path.join(RES, "emotes")                      # 12-02 반응 이모티콘(그림 공방 Animagine) — <캐릭터>/<이름>.png + emotes.json
SAVED_MAX = 500
NOTES = notes.Notes(os.path.join(LOCALDATA, "notes"))      # 📝 노트 — <이름>.md 파일, 이 PC 에만
TODOS = todos.Todos(os.path.join(LOCALDATA, "todos.json"))  # 12-11 칸반 「할 일」 열


def _todo_running():
    """지금 재고 있는 할 일 (id, 제목) — 창 사용 시간 구간에 붙인다."""
    with TODOS.lock:
        d = TODOS._load()
    for it in d["items"]:
        if it.get("since") and not it.get("done"):
            return it["id"], it["title"][:120]
    return None


wtscript.DATA = LOCALDATA
OAUTH = httpcoll.Tokens(os.path.join(LOCALDATA, "oauth-tokens.json"), dpapi_protect if IS_WIN else None,
                        dpapi_unprotect if IS_WIN else None, PORT)          # 토큰은 윈도만 DPAPI 로 감싸 남김(그 밖은 메모리만)
PORTS = portwatch.Watch(lambda: port_roots(), skip=(PORT, 8610, 8611))   # 12-15 대화 목록의 열린 포트(8초마다)
SESS = sessfind.Index(CLAUDE_PROJECTS, os.path.join(LOCALDATA, "sessfind.json.gz"))
ACT = activity.Activity(os.path.join(LOCALDATA, "activity"), os.path.join(LOCALDATA, "activity.json"), _todo_running)


_WORK = [0.0, []]                                                      # 세션 파일 50개·프로세스를 보는 일이라 3초는 다시 쓴다(할 일 하나 누를 때마다 기다리지 않게)


def todos_state():
    """칸반 「할 일」 열 + 「작업 중」 에 함께 보일 이 PC 의 Claude Code 세션(메신저 밖)."""
    st = TODOS.view()
    try:
        if not 0 <= time.time() - _WORK[0] < 3:
            _WORK[1] = office_work()
            _WORK[0] = time.time()
        st["work"] = _WORK[1]
    except Exception:
        st["work"] = []
    return st


def todos_jira_pull():
    """내게 맡겨진 안 끝난 Jira 티켓(최근 고친 순 30개)을 할 일로 — Jira 새 티켓 감시와 같은 주소·토큰을 쓴다."""
    jw = getattr(RUNNER, "jira", None)
    if jw is None:                                                     # 키트 판 — Jira 감시가 없다
        raise ValueError("이 판에서는 Jira 가져오기를 쓸 수 없습니다.")
    import jira_watch
    cfg, _src = load_cfg()
    url = str(cfg.get("run_jira_url") or "").strip()
    token, _how = jw.token(cfg)
    if not url:
        raise ValueError("Jira 주소가 없습니다 — ⚙ 설정의 Jira 주소를 넣어 주세요.")
    if not token:
        raise ValueError("Jira 토큰이 없습니다 — ⚙ 설정에 개인 토큰을 넣거나 환경변수 JIRA_TOKEN 을 두세요.")
    issues = jira_watch.jira_search(url, token, todos.jira_jql(), jw.ca_bundle())[:30]
    for i in issues:
        i["url"] = url.rstrip("/") + "/browse/" + i["key"]
    n = TODOS.add_jira(issues)
    st = todos_state()
    st["pulled"], st["found"] = n, len(issues)
    return st


def export_action(data):
    """📤 내보내기(12-03) — {thread:key, to:file|note} · {note:이름} · {notes_all:1} · {open:notes|export}. 파일은 「문서 / D&C 내보내기」 폴더에."""
    data = data if isinstance(data, dict) else {}
    if data.get("open") in ("notes", "export"):
        d = NOTES.dir if data["open"] == "notes" else notes.export_dir()
        os.makedirs(d, exist_ok=True)
        notes.reveal(os.path.join(d, "."))
        return {"ok": True, "path": d}
    if data.get("thread"):
        t = next((x for x in BOX.threads() if x["key"] == str(data["thread"])), None)
        if not t:
            raise ValueError("없는 대화입니다")
        md = notes.thread_markdown(t)
        base = notes.file_name(("T%s " % t["no"] if t.get("no") else "") + (t.get("title") or ""))
        if data.get("to") == "note":                     # 노트로 — 같은 이름이 있으면 (2)·(3)
            name, k = base, 2
            while NOTES.read(name)["exists"]:
                name = "%s (%d)" % (base, k); k += 1
            return dict(NOTES.save(name, md), note=name)
        p = notes.unique_path(notes.export_dir(), base, ".md")
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(md)
        notes.reveal(p)
        return {"ok": True, "path": p}
    if data.get("note"):
        r = NOTES.read(data["note"])
        if not r["exists"]:
            raise ValueError("없는 노트입니다")
        p = notes.unique_path(notes.export_dir(), notes.file_name(r["name"], 80), ".md")
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(r["text"])
        notes.reveal(p)
        return {"ok": True, "path": p}
    if data.get("notes_all"):
        p = notes.unique_path(notes.export_dir(), "노트 " + time.strftime("%Y-%m-%d %H%M"), ".zip")
        n = NOTES.zip_all(p)
        notes.reveal(p)
        return {"ok": True, "path": p, "count": n}
    raise ValueError("잘못된 요청")


def emote_ids():
    """고를 수 있는 이모티콘 값 「캐릭터/이름」 — emotes.json 에서."""
    got = _read_local(os.path.join(EMOTE_DIR, "emotes.json"), {})
    if not isinstance(got, dict):
        return set()
    return {"%s/%s" % (c.get("id"), e.get("id")) for c in got.get("chars") or [] for e in got.get("emotes") or []}


def load_read():
    got = _read_local(READ_PATH, None)
    if not isinstance(got, dict) or not got.get("base"):
        got = {"base": time.time(), "seen": {}}        # 처음 켤 때 — 지금까지 온 답은 다 읽은 것으로(한꺼번에 안 읽음 수백 개가 뜨지 않게)
        _write_local(READ_PATH, got)
    if not isinstance(got.get("seen"), dict):
        got["seen"] = {}
    return got


def is_unread(t, rd):
    """답(봇 말)이 마지막인데 그 뒤로 이 대화를 열지 않았다."""
    return bool(t.get("last_bot")) and (t.get("ts") or 0) > max(float(rd.get("base") or 0), float(rd["seen"].get(t["key"]) or 0))


def mark_read(key=None, all_=False):
    rd = load_read()
    if all_:
        rd = {"base": max([time.time()] + [float(x.get("ts") or 0) for x in BOX.threads()]), "seen": {}}
    else:
        key = str(key or "").strip()
        if not key:
            raise ValueError("대화가 없습니다")
        t = next((x for x in BOX.threads() if x["key"] == key), None)     # 메일 시각이 PC 시계보다 앞서도 읽은 게 남게
        rd["seen"][key] = max(time.time(), float((t or {}).get("ts") or 0))
        if len(rd["seen"]) > 3000:                     # 옛 것은 base 로 접는다
            rd["seen"] = dict(sorted(rd["seen"].items(), key=lambda kv: kv[1])[-2000:])
    _write_local(READ_PATH, rd)
    BOX.version += 1
    return {"ok": True}


def load_archived():
    got = _read_local(ARCHIVE_PATH, {})
    return got if isinstance(got, dict) else {}


def set_archived(key, on):
    """🗄 보관 — 목록(전체)에서 치우고 「보관」 탭에서만. 보관 뒤에 새 말이 오면 저절로 다시 목록에 나온다."""
    key = str(key or "").strip()
    if not key:
        raise ValueError("대화가 없습니다")
    got = load_archived()
    if on:
        t = next((x for x in BOX.threads() if x["key"] == key), None)     # 메일 시각이 PC 시계보다 앞서도 보관이 되게
        got[key] = max(time.time(), float((t or {}).get("ts") or 0))
    else:
        got.pop(key, None)
    _write_local(ARCHIVE_PATH, got)
    BOX.version += 1
    return {"ok": True, "archived": bool(on)}


def _msg_of(key, mts):
    t = next((x for x in BOX.threads() if x["key"] == key), None)
    if not t:
        raise ValueError("없는 대화입니다")
    m = next((m for m in t.get("msgs") or [] if str(m.get("ts")) == str(mts)), None)
    if not m:
        raise ValueError("없는 말입니다")
    return t, m


def load_saved():
    got = _read_local(SAVED_PATH, [])
    return [x for x in got if isinstance(x, dict) and x.get("key")] if isinstance(got, list) else []


def edit_saved(data):
    """☆ 저장한 말 — {"add": {key, mts}} 이면 그 말풍선 글을 복사해 맨 앞에, {"remove": {key, mts}} 이면 뺀다."""
    items = load_saved()
    add, rem = data.get("add"), data.get("remove")
    if isinstance(add, dict):
        key, mts = str(add.get("key") or ""), str(add.get("mts") or "")
        t, m = _msg_of(key, mts)
        items = [x for x in items if not (x["key"] == key and str(x.get("mts")) == mts)]
        items.insert(0, {"key": key, "mts": mts, "no": t.get("no"), "title": t.get("title") or "", "bot": bool(m.get("bot")),
                         "text": str(m.get("text") or "")[:4000], "at": time.time()})
    if isinstance(rem, dict):
        key, mts = str(rem.get("key") or ""), str(rem.get("mts") or "")
        items = [x for x in items if not (x["key"] == key and str(x.get("mts")) == mts)]
    items = items[:SAVED_MAX]
    _write_local(SAVED_PATH, items)
    BOX.version += 1
    return {"ok": True, "saved": items}


# 🏢 사무실(12-02) — 끝낸 일로 건물을 키우는 게임. 끝난 한 바퀴(대화+마지막 시각)를 한 번씩만 세어 경험치를 쌓는다(이 PC 에만)
OFFICE_PATH = os.path.join(LOCALDATA, "office.json")
ROOM_TYPES = [("work", "업무방"), ("pantry", "탕비실"), ("lounge", "휴게실"), ("arcade", "오락실"), ("garden", "옥상 정원"),
              ("meeting", "회의실"), ("nap", "낮잠방"), ("karaoke", "노래방"), ("gym", "헬스장"), ("library", "서재")]
MAX_FLOORS = 100                           # 12-18 사용자 「최종층은 100층」 — 11층부터는 같은 방 종류를 돌려 쓰고 이름에 몇 번째인지만 붙인다(그림·가구는 종류별 한 벌)
ROOMS = [(ROOM_TYPES[i % len(ROOM_TYPES)][0],
          ROOM_TYPES[i % len(ROOM_TYPES)][1] + ("" if i < len(ROOM_TYPES) else " %d" % (i // len(ROOM_TYPES) + 1)))
         for i in range(MAX_FLOORS)]
QUESTS = [("q3", "오늘 일 3건 끝내기", 20), ("q10", "오늘 일 10건 끝내기", 50), ("clean", "오류 없이 5건", 20), ("empty", "답할 것 비우기", 10)]


# 12-09 레벨업 = 기업 성장(사용자 「현재는 소기업이어야해」) — 층은 Lv 마다 하나씩(100층까지), 회사 단계마다 직원이 는다(대기업 = 모두)
OFFICE_STAGES = [(1, "소기업", 4), (4, "중소기업", 7), (8, "중견기업", 11), (15, "대기업", 99)]


def office_stage(lv):
    i = max(k for k, s in enumerate(OFFICE_STAGES) if lv >= s[0])
    nxt = OFFICE_STAGES[i + 1] if i + 1 < len(OFFICE_STAGES) else None
    return {"no": i + 1, "name": OFFICE_STAGES[i][1], "staff": OFFICE_STAGES[i][2],
            "next": {"lv": nxt[0], "name": nxt[1]} if nxt else None}


def office_need(lv):
    """Lv 에 닿는 누적 경험치 — 2층 50(일 5건) · 3층 150 · 5층 500 · 10층 2250."""
    return 25 * lv * (lv - 1)


OFFICE_LIVE = {"at": 0, "pets": {}}       # 12-09 사무실 화면이 알려 준 캐릭터별 하는 일(POST /api/office/live)


def _pid_alive(pid):
    """그 프로세스가 살아 있나 — 윈도는 OpenProcess(os.kill 은 윈도에서 프로세스를 끝내 버린다)."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if IS_WIN:
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)              # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = k.GetExitCodeProcess(h, ctypes.byref(code))
        k.CloseHandle(h)
        return bool(ok) and code.value == 259            # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def office_work():
    """12-10 사무실 「일하는 중」 — 메신저 대화 말고도 이 PC 에서 일하는(busy) Claude Code 세션(작업대 터미널 claude 포함).
    ~/.claude/sessions/*.json 의 status 만 읽는다(대화 내용은 안 봄). 메신저가 돌리는 일의 세션은 대화로 이미 세니 뺀다.
    → [{key, title, status: running, ts}]"""
    d = os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude"), "sessions")
    try:
        names = [n for n in os.listdir(d) if n.endswith(".json")]
    except OSError:
        return []
    mine = set()
    for t in BOX.threads():
        if t.get("status") in ("running", "queued", "sent") and t.get("job"):
            sid = (job_read(t.get("job")) or {}).get("session_id")
            if sid:
                mine.add(sid)
    out = []
    for n in sorted(names)[:50]:
        try:
            with open(os.path.join(d, n), "rb") as f:
                s = json.loads(f.read().decode("utf-8-sig"))
        except (OSError, ValueError):
            continue
        if not isinstance(s, dict) or s.get("status") != "busy" or s.get("kind") == "bg" or s.get("sessionId") in mine:
            continue
        if not _pid_alive(s.get("pid")):
            continue
        cwd = str(s.get("cwd") or "")
        base = os.path.basename(cwd.rstrip("\\/")) or cwd
        out.append({"key": "cc:" + str(s.get("sessionId"))[:40], "title": "Claude Code · " + (base or "세션"), "status": "running",
                    "ts": (s.get("startedAt") or 0) / 1000.0, "session": True})
    return out[:12]


def office_state():
    st = _read_local(OFFICE_PATH, None)
    if not isinstance(st, dict) or not isinstance(st.get("seen"), dict):
        st = {"since": time.time(), "seen": {}, "bonus": {}}
    st.setdefault("bonus", {})
    emo = _read_local(os.path.join(EMOTE_DIR, "emotes.json"), {}) or {}
    chars = [c.get("id") for c in (emo.get("chars") or []) + (emo.get("room_chars") or [])]      # room_chars = 사무실에만 나오는 직원
    order = emo.get("office_order") or []
    chars.sort(key=lambda i: order.index(i) if i in order else 99)                                  # 출근 순서 — office.js 와 같게
    threads = BOX.threads()
    changed = False
    for t in threads:
        if t.get("status") not in ("done", "error") or not t.get("msgs"):
            continue
        rid = "%s@%d" % (t["key"], int(t.get("ts") or 0))
        if rid in st["seen"]:
            continue
        last_me = next((m["ts"] for m in reversed(t["msgs"]) if not m.get("bot")), None)
        st["seen"][rid] = {"key": t["key"], "at": t.get("ts") or time.time(), "ok": t["status"] == "done",
                           "dur": max(0, int((t.get("ts") or 0) - (last_me or t.get("ts") or 0))), "title": (t.get("title") or "")[:60],
                           "pet": chars[sum(map(ord, t["key"])) % len(chars)] if chars else ""}
        changed = True
    day = time.strftime("%Y-%m-%d")
    seen = sorted(st["seen"].values(), key=lambda x: x["at"])
    todays = [x for x in seen if time.strftime("%Y-%m-%d", time.localtime(x["at"])) == day]
    ok_t, err_t = sum(1 for x in todays if x["ok"]), sum(1 for x in todays if not x["ok"])
    waiting = sum(1 for t in threads if t.get("status") in ("ask", "confirm"))
    have = {"q3": (ok_t, 3), "q10": (ok_t, 10), "clean": (ok_t if not err_t else 0, 5), "empty": (1 if ok_t and not waiting else 0, 1)}
    got = st["bonus"].setdefault(day, [])
    for k in list(st["bonus"]):                         # 지난 날 보상 기록은 30일만
        if k < time.strftime("%Y-%m-%d", time.localtime(time.time() - 30 * 86400)):
            st["bonus"].pop(k)
    quests = []
    for qid, name, rew in QUESTS:
        h, goal = have[qid]
        if h >= goal and qid not in got:
            got.append(qid); changed = True
        quests.append({"id": qid, "name": name, "have": min(h, goal), "goal": goal, "reward": rew, "done": qid in got})
    rewards = dict((q[0], q[2]) for q in QUESTS)
    exp = sum(10 if x["ok"] else 2 for x in seen) + sum(rewards.get(q, 0) for v in st["bonus"].values() for q in v) + int(st.get("bonus_old") or 0)
    if changed:
        _write_local(OFFICE_PATH, st)
    lv = 1
    while office_need(lv + 1) <= exp:
        lv += 1
    days = {time.strftime("%Y-%m-%d", time.localtime(x["at"])) for x in seen if x["ok"]}
    streak, d = 0, time.time()
    if day not in days:
        d -= 86400                                      # 오늘 아직 안 했어도 어제까지 이어졌으면 연속으로
    while time.strftime("%Y-%m-%d", time.localtime(d)) in days:
        streak += 1; d -= 86400
    per_day = {}
    for x in seen:
        if x["ok"]:
            k = time.strftime("%Y-%m-%d", time.localtime(x["at"])); per_day[k] = per_day.get(k, 0) + 1
    total = sum(1 for x in seen if x["ok"])
    oks = [x for x in seen if x["ok"]]
    first_at = lambda n: oks[n - 1]["at"] if total >= n else None
    ach = [("첫 일", "처음으로 일을 끝냈다", first_at(1)), ("열 건", "일 10건", first_at(10)), ("쉰 건", "일 50건", first_at(50)),
           ("백 건", "일 100건", first_at(100)), ("삼백 건", "일 300건", first_at(300)),
           ("바쁜 하루", "하루에 10건", 1 if per_day and max(per_day.values()) >= 10 else None),
           ("사흘 연속", "3일 이어서 일함", 1 if streak >= 3 else None), ("한 주 연속", "7일 이어서 일함", 1 if streak >= 7 else None),
           ("야근왕", "밤 10시 넘어 끝낸 일", next((x["at"] for x in seen if x["ok"] and time.localtime(x["at"]).tm_hour >= 22), None)),
           ("번개", "5분 안에 끝낸 일", next((x["at"] for x in seen if x["ok"] and 0 < x["dur"] <= 300), None)),
           ("3층 건물", "Lv 3", 1 if lv >= 3 else None), ("5층 건물", "Lv 5", 1 if lv >= 5 else None), ("10층 건물", "Lv 10", 1 if lv >= 10 else None),
           ("50층 건물", "Lv 50", 1 if lv >= 50 else None), ("100층 건물", "Lv 100 — 최종층", 1 if lv >= 100 else None)]
    pets = {}
    for x in seen:
        if x.get("pet"):
            p = pets.setdefault(x["pet"], {"exp": 0, "today": 0, "done": 0})
            p["exp"] += 10 if x["ok"] else 2
            p["done"] += 1 if x["ok"] else 0
            p["today"] += 1 if x in todays else 0
    for p in pets.values():
        p["lv"] = 1
        while office_need(p["lv"] + 1) <= p["exp"] * 3:    # 펫은 혼자 맡은 몫이라 세 배 빨리 오른다
            p["lv"] += 1
    durs = [x["dur"] for x in todays if x["ok"] and x["dur"] > 0]
    return {"lv": lv, "exp": exp, "cur": office_need(lv), "next": office_need(lv + 1), "rooms": [{"id": r[0], "name": r[1]} for r in ROOMS],
            "floors": min(lv, len(ROOMS)), "stage": office_stage(lv),
            "today": {"done": ok_t, "err": err_t, "avg": int(sum(durs) / len(durs)) if durs else 0}, "streak": streak, "total": total,
            "quests": quests, "ach": [{"name": a, "desc": b, "got": bool(c)} for a, b, c in ach], "pets": pets,
            "recent": [{"key": x["key"], "title": x["title"], "at": x["at"], "ok": x["ok"], "pet": x.get("pet")} for x in seen[-12:][::-1]]}


def load_reacts():
    got = _read_local(REACT_PATH, {})
    return got if isinstance(got, dict) else {}


def toggle_react(key, mts, emoji):
    """😀 반응 — 말풍선에 붙였다 뗐다(같은 걸 다시 누르면 뗀다)."""
    key, mts = str(key or ""), str(mts or "")
    if emoji not in REACTS and emoji not in emote_ids():
        raise ValueError("고를 수 있는 반응이 아닙니다")
    _msg_of(key, mts)
    got = load_reacts()
    cur = got.setdefault(key, {}).setdefault(mts, [])
    (cur.remove if emoji in cur else cur.append)(emoji)
    if not cur:
        got[key].pop(mts, None)
    if not got[key]:
        got.pop(key, None)
    _write_local(REACT_PATH, got)
    BOX.version += 1
    return {"ok": True, "reacts": got.get(key, {})}


DEFAULT_SNIPPETS = ["진행 상황을 짧게 알려 줘", "여기까지 한 것을 정리해서 보고해 줘",
                    "추천한 것으로 진행해 줘", "고친 다음 테스트까지 돌려서 결과 알려 줘"]
SNIPPET_MAX = 40


def load_snippets():
    got = _read_local(SNIPPETS_PATH, None)
    return [str(x) for x in got if str(x).strip()] if isinstance(got, list) else list(DEFAULT_SNIPPETS)


def _slot(data, items, key, new, limit, what):
    """12-23 넣기·고치기·되돌리기의 자리 — was = 고칠 옛것(그 자리에), at = 넣을 자리(지운 것 되돌리기), 둘 다 없으면 맨 앞(같은 것은 바꿈).
    → (새 것과 옛것을 뺀 목록, 넣을 자리). 꽉 차면 거절한다(맨 뒤 것이 말없이 사라지지 않게)."""
    names = [key(x) for x in items]
    was = str(data.get("was") or "")
    if was and was not in names:
        raise ValueError("그 사이 지워진 %s입니다 — 다시 열어 주세요" % what)
    if key(new) in names and key(new) != was and (was or "at" in data):
        raise ValueError("같은 %s이 이미 있습니다" % what)
    at = names.index(was) if was else 0
    if isinstance(data.get("at"), int):
        at = max(0, data["at"])
    left = [x for x in items if key(x) not in (was, key(new))]
    if len(left) >= limit:
        raise ValueError("%s은 %d개까지입니다 — 안 쓰는 것을 지워 주세요" % (what, limit))
    return left, at


def _reorder(data, items, key):
    """{"move": 이름, "to": 자리} — 차례 바꾸기."""
    it = next((x for x in items if key(x) == str(data.get("move"))), None)
    if it is None:
        raise ValueError("그 사이 지워졌습니다 — 다시 열어 주세요")
    items = [x for x in items if x is not it]
    items.insert(max(0, int(data.get("to") or 0)), it)
    return items


def edit_snippets(data):
    """📝 저장해 두는 답 — {"add": 글} 이면 맨 앞에 넣고(같은 글은 하나만), {"remove": 글} 이면 뺀다. was·at·move 는 _slot·_reorder."""
    items = load_snippets()
    add = str(data.get("add") or "").strip()
    rem = str(data.get("remove") or "").strip()
    if add:
        if len(add) > 2000:
            raise ValueError("저장할 글이 너무 깁니다(2000자까지)")
        items, at = _slot(data, items, str, add, SNIPPET_MAX, "답")
        items.insert(at, add)
    if rem:
        items = [x for x in items if x.strip() != rem]
    if data.get("move"):
        items = _reorder(data, items, str)
    _write_local(SNIPPETS_PATH, items)
    return {"ok": True, "snippets": items}


TEMPLATE_MAX = 40


def load_templates():
    got = _read_local(TEMPLATES_PATH, None)
    if not isinstance(got, list):
        return []
    return [{"title": str(x.get("title")).strip()[:60], "body": str(x.get("body"))} for x in got
            if isinstance(x, dict) and str(x.get("title") or "").strip() and str(x.get("body") or "").strip()]


def edit_templates(data):
    """📋 지시 템플릿 — {"add": {title, body}} 이면 맨 앞에(같은 이름은 바꿈), {"remove": 이름} 이면 뺀다. was·at·move 는 _slot·_reorder."""
    name = lambda x: x["title"]
    items = load_templates()
    add = data.get("add")
    if isinstance(add, dict):
        title, body = str(add.get("title") or "").strip()[:60], str(add.get("body") or "").strip()
        if not title or not body:
            raise ValueError("템플릿 이름과 내용을 넣어 주세요")
        if len(body) > 4000:
            raise ValueError("템플릿이 너무 깁니다(4000자까지)")
        new = {"title": title, "body": body}
        items, at = _slot(data, items, name, new, TEMPLATE_MAX, "이름의 템플릿" if data.get("was") or "at" in data else "템플릿")
        items.insert(at, new)
    rem = str(data.get("remove") or "").strip()
    if rem:
        items = [x for x in items if x["title"] != rem]
    if data.get("move"):
        items = _reorder(data, items, name)
    _write_local(TEMPLATES_PATH, items)
    return {"ok": True, "templates": items}


BOX = Box()
RUNNER = chat_runner.Runner(sys.modules[__name__])          # 이 PC 에서 직접 실행(기본 꺼짐) — main() 에서 돌리기 시작한다


def compose(cfg, data, threads):
    """화면에서 온 말 → (제목, 본문, In-Reply-To, 화면용 메시지)."""
    text = (data.get("text") or "").strip()
    picks = [int(x) for x in data.get("picks") or [] if str(x).isdigit()]
    key = data.get("key") or ""
    tag_read = (cfg.get("tags") or ["#c"])[0]
    tag_write = (cfg.get("write_tags") or ["#cw"])[0]
    if key:                                         # 이어서 말하기 / 선택지 답
        t = next((x for x in threads if x["key"] == key), None)
        if not t or not t["no"]:
            raise ValueError("아직 번호가 없는 대화입니다 — 첫 회신이 오면 이어서 말할 수 있습니다")
        if data.get("stop"):
            body = "멈춤"
        elif data.get("retry"):                     # 🔁 실패한 지시를 그대로 다시 — 받는 쪽(게이트웨이·직접 실행)이 RETRY_WORDS 로 알아본다
            body = "다시 실행"
        else:
            body = (",".join(str(p) for p in sorted(set(picks))) + (" " if picks and text else "") + text).strip()
        if not body:
            raise ValueError("보낼 말이 없습니다")
        subject = "Re: %s [T%d] %s" % (t["tag"] or tag_read, t["no"], t.get("title0") or t["title"])[:160]
        shown = "멈춤" if data.get("stop") else "🔁 다시 실행" if data.get("retry") else ((("☑ " + " ☑ ".join(str(p) for p in sorted(set(picks)))) if picks else "") +
                                                 ("\n" if picks and text else "") + text)
        return subject, body, t.get("reply_to") or "", {"thread": t["no"], "mode": t["mode"], "tag": t["tag"], "text": shown}
    if not text:
        raise ValueError("보낼 말이 없습니다")
    mode = "write" if data.get("mode") == "write" else "read"
    tag = tag_write if mode == "write" else tag_read
    folder = (data.get("folder") or "").strip().lstrip("@")
    first, _, rest = text.partition("\n")
    head = tag + (" @" + folder if folder else "")
    subject = "%s %s" % (head, first.strip()[:120])
    body = ((first.strip() + "\n") if len(first.strip()) > 120 else "") + rest.strip()
    return subject, body, "", {"thread": None, "mode": mode, "tag": tag, "text": text}


def instruction_word(cfg, src):
    """지시·답 메일 본문 끝에 붙일 암호 단어. 이 앱 설정의 key_word(회사 밖 메일), 없으면 — 게이트웨이 설정을 따르는
    메신저이고 게이트웨이가 모든 지시에 단어를 요구하면(require_word_all) — 게이트웨이의 company_word, 그다음 keyed_senders 의
    내 주소 단어. 요구하지 않으면 붙이지 않는다(단어가 지시문에 섞여 기록에 남지 않게). 2026-10-19 보안 점검."""
    key = str(cfg.get("key_word") or "").strip()
    if key or src != "gateway" or not GATEWAY_CFG:
        return key
    gw = read_json(GATEWAY_CFG) or {}
    if not gw.get("require_word_all"):
        return ""
    me = str(cfg.get("user") or "").strip().lower()
    ks = {str(a).strip().lower(): str(w).strip() for a, w in (gw.get("keyed_senders") or {}).items()}
    return str(gw.get("company_word") or "").strip() or ks.get(me, "")


SEND_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp"} | chat_runner.DOC_EXTS   # 받는 쪽(attach_ext)이 저장하는 것만
SEND_TOTAL = 20 * 1024 * 1024                       # 메일 하나에 — 회사 메일 서버 한도(보통 20~25MB) 밑으로


def clean_files(files):
    """메신저 「파일」로 고른 첨부 [{"name", "data"(base64)}] → [(이름, 바이트)]. 받는 쪽이 버릴 형식·너무 큰 것은 여기서 막는다."""
    if not files:
        return []
    if not isinstance(files, list) or len(files) > chat_runner.MAX_IMAGES:
        raise ValueError("파일은 한 번에 %d개까지 붙일 수 있습니다" % chat_runner.MAX_IMAGES)
    out, total = [], 0
    for f in files:
        name = os.path.basename(str((f or {}).get("name") or "").replace("\\", "/")).strip()[:100]
        if os.path.splitext(name)[1].lower() not in SEND_EXTS:
            raise ValueError("붙일 수 없는 형식입니다: %s — 사진·pdf·문서·표(xlsx·csv)·텍스트만" % (name or "(이름 없음)"))
        try:
            raw = base64.b64decode(str(f.get("data") or ""), validate=True)
        except ValueError:
            raise ValueError("파일을 읽지 못했습니다: %s" % name)
        if not raw or len(raw) > chat_runner.MAX_IMAGE_BYTES:
            raise ValueError("파일 하나는 %dMB 까지입니다: %s" % (chat_runner.MAX_IMAGE_BYTES // 1048576, name))
        total += len(raw)
        out.append((name, raw))
    if total > SEND_TOTAL:
        raise ValueError("파일을 합쳐 %dMB 까지 보낼 수 있습니다" % (SEND_TOTAL // 1048576))
    return out


def send(data):
    if data.get("at") and not data.get("now") and float(data["at"]) > time.time() + 20:
        return sched_add(data)                      # ⏰ 예약 보내기 — 그 시각에 hold_flush 가 보낸다
    if data.get("key") and not (data.get("stop") or data.get("retry") or data.get("now")):
        # 일하는 중인 대화에 이어 말하면 — 지금 일이 끝날 때까지 맡아 뒀다가 같은 대화로 보낸다(hold_loop)
        t = next((x for x in BOX.threads() if x["key"] == data["key"]), None)
        if t and t.get("no") and t.get("status") in HOLD_STATUSES:
            r = hold_add(data, t)
            if data.get("say"):                     # 바로 전하기 — 못 전하면 이유를 알리고 대기열에 그대로 둔다
                try:
                    r.update(hold_say(t["key"], r["id"]))
                except (ValueError, OSError) as e:
                    r["say_error"] = str(e)
            return r
    cfg, _ = load_cfg()
    if not cfg.get("user"):
        raise ValueError("메신저가 아직 시작 전입니다 — 메신저를 열어 일할 폴더를 골라 주세요")
    files = clean_files(data.get("files"))
    subject, body, reply_to, shown = compose(cfg, data, BOX.threads())
    if files:                                      # 본문에도 이름을 남겨 대화 화면·기록에 보이게 — 파일은 게이트웨이가 저장해 경로를 지시문에 붙인다
        line = "📎 " + ", ".join(n for n, _ in files)
        body = ((body or "").rstrip() + "\n\n" + line).strip()
        shown = dict(shown, text=((shown.get("text") or "").rstrip() + "\n" + line).strip())
    msg = EmailMessage(policy=chat_runner.MAIL_POLICY)
    msg["Subject"], msg["From"], msg["To"] = subject, cfg["user"], cfg["user"]
    msg["Date"] = email.utils.formatdate(localtime=True)
    mid = email.utils.make_msgid(domain=cfg["user"].split("@", 1)[-1] if "@" in cfg["user"] else None)
    msg["Message-ID"] = mid
    msg["X-Dispatch-Client"] = "chat"
    if reply_to:
        msg["In-Reply-To"] = msg["References"] = reply_to
    key = instruction_word(cfg, _)
    if key:                                        # 게이트웨이는 본문 마지막 줄 [k:단어] 가 맞아야 받는다(화면에서는 뗀다)
        body = (body or "").rstrip() + "\n\n[k:%s]" % key
    msg.set_content(body or " ")
    for name, raw in files:
        ext = os.path.splitext(name)[1].lower()      # 사진은 받는 쪽이 내용 형식으로 알아보니 정확히(윈도우 레지스트리에 webp 가 없을 수 있다)
        ctype = ("image/jpeg" if ext in (".jpg", ".jpeg") else "image/" + ext[1:] if ext in SEND_EXTS - chat_runner.DOC_EXTS
                 else mimetypes.guess_type(name)[0] or "application/octet-stream")
        msg.add_attachment(raw, maintype=ctype.split("/")[0], subtype=ctype.split("/")[1], filename=name)
    pw = password(cfg)
    if cfg.get("send_mode") == "append":
        m = imap_connect(cfg, pw)
        try:
            m.append("INBOX", "", imaplib.Time2Internaldate(time.time()), msg.as_bytes())
        finally:
            m.logout()
    else:
        smtp_send(cfg, pw, msg)
    echo = dict(shown, id=mid, ts=time.time(), subject=subject, rest="", refs=[reply_to] if reply_to else [], bot=False, pending=True)
    with BOX.lock:
        BOX.echo.append(echo)
    BOX.version += 1
    log("보냄 %s" % subject[:80])
    here = cfg.get("mail_via") == "local"          # 이 PC 안에서만 오가면 배달을 기다릴 것이 없다
    threading.Timer(0.1 if here else 3, BOX.wake.set).start()       # 게이트웨이가 받아 회신하면 곧 보이게
    threading.Timer(0.1 if here else 4, RUNNER.wake.set).start()    # 이 PC 에서 직접 실행 중이면 곧 받아 간다
    return {"ok": True, "subject": subject, "id": mid}


def find_by_msgid(threads, mid):
    """보낸 메일 Message-ID 가 든 대화의 요약 — 허브 「말로 부탁하기」 진행 칸. 번호를 받아 key 가 T## 로 바뀌어도 따라간다."""
    for t in threads:
        if any(m.get("id") == mid for m in t.get("msgs") or []):
            return {k: t.get(k) for k in ("key", "no", "title", "status", "ts", "last", "last_bot", "progress")}
    return None


# ----------------------------------------------------------------- 화면 서버

TOKEN = secrets.token_urlsafe(24)
MCP_TOKEN = secrets.token_urlsafe(24)                       # 12-15 ④-1 D&C 도구(MCP) 전용 — 읽기만 되는 /api/mcp 에만 통한다. 켤 때마다 새로
MCP_TOKEN_FILE = os.path.join(LOCALDATA, "dnc-mcp.token")
MCP_CONFIG = os.path.join(LOCALDATA, "term", "dnc-mcp.json")  # 작업대 터미널 claude 의 --mcp-config


def mcp_setup():
    try:
        os.makedirs(LOCALDATA, exist_ok=True)
        with open(MCP_TOKEN_FILE, "w", encoding="utf-8") as f:
            f.write(MCP_TOKEN)
        dncmcp.config_file(MCP_CONFIG, PORT, MCP_TOKEN_FILE)
    except OSError as e:
        log("[D&C 도구] 준비 못 함: %s" % e)


def mcp_call(tool, a):
    """D&C 도구(MCP) 한 번 → 글. 읽기만."""
    a = a if isinstance(a, dict) else {}
    if not ide_on():
        raise ValueError("D&C 작업대가 꺼져 있습니다 — 메신저 설정에서 켜야 이 도구들이 보입니다")
    if tool == "terminals":
        rows = TERMS.list()
        if not rows:
            return "열린 터미널이 없습니다"
        return "\n".join("%s  %s  %s  %s%s" % (t["id"], "살아 있음" if t["alive"] else "끝남(%s)" % t.get("code"), t["title"], t["cwd"],
                                               "  claude=" + str((t.get("claude") or {}).get("state")) if t.get("claude") else "") for t in rows)
    if tool == "terminal_output":
        t = TERMS.get(a.get("id"))
        if not t:
            raise ValueError("그 터미널이 없습니다 — terminals 로 id 를 보세요")
        return dncmcp.last_lines(t._tail(400000), a.get("lines") or 120, str(a.get("grep") or ""))
    if tool == "logs":
        if not a.get("path"):
            v = ide_logs_view()["list"]
            if not v:
                return "넣어 둔 로그가 없습니다(작업대 「로그 보기」에서 넣음). 작업 폴더 안 파일은 path 로 바로 볼 수 있습니다"
            return "\n".join(x["path"] + ("  (폴더) " + ", ".join(f.get("name", "") if isinstance(f, dict) else str(f) for f in x["files"][:10]) if x["dir"] else "")
                             for x in v)
        r = ide.log_read(ide_log_ok(a["path"]), -1, maxb=1 << 20)
        return dncmcp.last_lines(r["text"], a.get("lines") or 150, str(a.get("grep") or ""))
    if tool == "http_traffic":
        if a.get("seq"):
            x = ICPT.get(a["seq"])
            hd = lambda hs: "\n".join("%s: %s" % (k, v) for k, v in hs or [])  # noqa: E731
            return ("%s %s\n상태: %s %s · %sms\n\n[요청 헤더]\n%s\n\n[요청 본문]\n%s\n\n[응답 헤더]\n%s\n\n[응답 본문]\n%s" % (
                x.get("method"), x.get("url"), x.get("state"), x.get("status"), x.get("ms"), hd(x.get("req_headers")), (x.get("req_body") or "")[:20000],
                hd(x.get("resp_headers")), (x.get("resp_body") or "")[:40000]))
        rows = ICPT.log_after(0)["log"]
        if a.get("grep"):
            rx = re.compile(str(a["grep"]), re.I)
            rows = [x for x in rows if rx.search("%s %s %s" % (x["method"], x["url"], x["status"]))]
        rows = rows[-max(1, min(int(a.get("limit") or 30), 300)):]
        if not rows:
            return "가로챈 요청이 없습니다" + ("" if ICPT.srv else " — 작업대 「HTTP 가로채기」가 꺼져 있습니다")
        return "\n".join("#%s %s %s → %s %s%s" % (x["seq"], x["method"], x["url"], x["state"], x["status"] or "", " · %sms" % x["ms"] if x["ms"] else "") for x in rows)
    if tool == "mock_requests":
        items = MOCK.log_after(0)["items"]
        if a.get("seq"):
            x = next((y for y in items if y["seq"] == int(a["seq"])), None)
            if not x:
                raise ValueError("그 기록이 없습니다")
            return json.dumps({k: v for k, v in x.items() if k != "raw_b64"}, ensure_ascii=False, indent=1)[:60000]
        rows = items[-max(1, min(int(a.get("limit") or 20), 300)):]
        if not rows:
            return "받은 요청이 없습니다"
        return "\n".join("#%s %s %s%s → %s (%s)" % (x["seq"], x.get("method"), x.get("path"), "?" + x["query"] if x.get("query") else "", x.get("status"), x.get("kind"))
                         for x in rows)
    if tool == "api_changes":                                   # 12-15 ④-2 외부 API 응답 모양이 바뀐 기록
        v = SHAPES.view()
        evs = v["events"][-max(1, min(int(a.get("limit") or 20), 200)):]
        if a.get("grep"):
            rx = re.compile(str(a["grep"]), re.I)
            evs = [e for e in evs if rx.search(e["ep"])]
        if not evs:
            return "바뀐 기록이 없습니다(지켜보는 주소 %d개 — .http 보내기·HTTP 가로채기를 지난 JSON 응답)" % len(v["eps"])
        out = []
        for e in evs:
            out.append("%s %s%s (%s)" % (time.strftime("%m-%d %H:%M", time.localtime(e["t"])), e["ep"], "  ⚠ 깨질 수 있음" if e["breaking"] else "", e["src"]))
            out += ["  %s %s %s" % ({"removed": "빠짐", "type": "타입", "added": "새 필드"}[c["kind"]], c["path"],
                                    "%s → %s" % (c["was"], c["now"]) if c["kind"] == "type" else c["was"] or c["now"]) for c in e["changes"][:30]]
        return "\n".join(out)
    if tool == "static_analysis":                               # 12-15 4차 ③ 작업대가 마지막으로 돌린 PHPStan·Psalm 결과
        rows = [x for x in ide_roots() if x.get("kind") != "remote"]
        if a.get("root"):
            want = os.path.realpath(str(a["root"])).lower()
            rows = [x for x in rows if os.path.realpath(x["path"]).lower() == want]
        out = []
        for x in rows:
            v = STAN.view(x["path"])
            if not v["seq"] and not v["running"]:
                continue
            ps = v["problems"]
            if a.get("file"):
                ps = [p for p in ps if str(a["file"]).replace("\\", "/").lstrip("/") in p["file"]]
            out.append("%s — %s%s 문제 %d개%s" % (x["path"], v["tool"], " (돌고 있음)" if v["running"] else "", v["total"],
                                                 " · baseline 있음(옛 오류 빠짐)" if v["baseline"] else ""))
            out += ["  " + g for g in v["general"][:10]]
            out += ["  %s:%d  %s%s" % (p["file"], p["line"], p["msg"], "  [%s]" % p["id"] if p["id"] else "") for p in ps[:int(a.get("limit") or 200)]]
        return "\n".join(out) or "아직 돌린 정적 분석이 없습니다 — 작업대 명령 찾기 「PHPStan」으로 돌립니다"
    if tool in ("sqlite_schema", "sqlite_query"):
        full = os.path.realpath(str(a.get("path") or ""))
        r = ide_root_of(os.path.dirname(full))
        if not r or r.get("kind") == "remote":
            raise ValueError("작업대 작업 폴더 안의 SQLite 파일만 볼 수 있습니다")
        rel = os.path.relpath(full, r["path"]).replace("\\", "/")
        if tool == "sqlite_schema":
            v = ide.db_schema("sqlite", r["path"], rel)
            out = ["%s %s(%s)" % ("뷰" if t["type"] == "view" else "표", t["name"], ", ".join(c["name"] + " " + (c["type"] or "") + (" PK" if c["pk"] else "") for c in t["cols"]))
                   for t in v["tables"]]
            out += ["%s.%s → %s.%s%s" % (x["from"], ",".join(x["cols"]), x["to"], ",".join(x["to_cols"]), "  (이름으로 추정)" if x.get("guess") else "") for x in v["rels"]]
            return "\n".join(out) or "표가 없습니다"
        try:
            v = ide.db_query("sqlite", a.get("sql"), r["path"], rel, write=False)
        except ValueError as e:
            raise ValueError(str(e).split(" — 읽기 전용입니다")[0] + (" — D&C 도구는 읽기만 합니다" if "readonly" in str(e).lower() else ""))
        rows = v["rows"][:200]
        return "\t".join(v["cols"]) + "\n" + "\n".join("\t".join("" if c is None else str(c) for c in row) for row in rows) + (
            "\n… (더 있음)" if v["more"] or len(v["rows"]) > 200 else "") if v["cols"] else "결과 없음"
    raise ValueError("모르는 도구")



class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj, ctype="application/json; charset=utf-8", hub_frame=False):
        data = obj if isinstance(obj, bytes) else json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        # 클릭재킹 막기 — 다른 웹 페이지가 메신저 화면을 투명 iframe 으로 덮어 보내기를 누르게 하지 못하게(2026-10-19 보안 점검)
        # 12-01 작업대 대화 탭 — 같은 주소(127.0.0.1:포트)의 /ide 안에서만 iframe 허용(SAMEORIGIN · 'self'). 다른 사이트는 그대로 막힌다
        if hub_frame:   # 12-03 D&C 홈(같은 PC 허브 8610)에 심는 작은 업무방(/?office=1&mini=1)만 — 다른 사이트는 그대로 막힌다
            self.send_header("Content-Security-Policy", "frame-ancestors 'self' http://127.0.0.1:8610 http://localhost:8610")
        else:
            self.send_header("X-Frame-Options", "SAMEORIGIN")
            self.send_header("Content-Security-Policy", "frame-ancestors 'self'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def _host_ok(self):                             # DNS 리바인딩 막기 — 이 PC 주소로 온 요청만
        return self.headers.get("Host", "") in ("127.0.0.1:%d" % PORT, "localhost:%d" % PORT)

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, {"error": "forbidden"})
        u = urlparse(self.path)
        if u.path == "/":
            with open(os.path.join(RES, "ui.html"), encoding="utf-8") as f:
                html = f.read().replace("__TOKEN__", TOKEN)
            q = parse_qs(u.query)
            mini = q.get("mini") == ["1"] and q.get("office") == ["1"]
            return self._send(200, html.encode("utf-8"), "text/html; charset=utf-8", hub_frame=mini)
        if u.path == "/notes.js":                                                    # 📝 노트 화면 스크립트
            with open(os.path.join(RES, "notes.js"), "rb") as f:
                return self._send(200, f.read(), "text/javascript; charset=utf-8")
        if u.path == "/httpcode.js":                                                 # 🧰 작업대 요청 ↔ 코드(12-15)
            with open(os.path.join(RES, "httpcode.js"), "rb") as f:
                return self._send(200, f.read(), "text/javascript; charset=utf-8")
        if u.path == "/gqlhttp.js":                                                  # 🧰 .http 의 GraphQL·WebSocket(12-16)
            with open(os.path.join(RES, "gqlhttp.js"), "rb") as f:
                return self._send(200, f.read(), "text/javascript; charset=utf-8")
        if u.path == "/ide4.js":                                                     # 🧰 작업대 4차 기능 화면(12-15)
            with open(os.path.join(RES, "ide4.js"), "rb") as f:
                return self._send(200, f.read(), "text/javascript; charset=utf-8")
        if u.path == "/board.js":                                                    # 🖍 노트 화이트보드(12-15)
            with open(os.path.join(RES, "board.js"), "rb") as f:
                return self._send(200, f.read(), "text/javascript; charset=utf-8")
        if u.path == "/office.js":                                                   # 🏢 사무실 화면 스크립트
            with open(os.path.join(RES, "office.js"), "rb") as f:
                return self._send(200, f.read(), "text/javascript; charset=utf-8")
        if u.path == "/ide":                                                         # 🧰 작업대 화면(켜짐 여부는 화면이 /api/ide 로 묻는다)
            with open(os.path.join(RES, "ide.html"), encoding="utf-8") as f:
                html = f.read().replace("__TOKEN__", TOKEN)
            return self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
        if u.path == "/oauth/cb":                                                    # 12-15 .http OAuth2 인가 코드 — 브라우저가 돌아오는 곳(state 로만 받는다)
            q = parse_qs(u.query)
            g = lambda k: (q.get(k) or [""])[0]
            try:
                if g("error"):
                    raise ValueError("%s %s" % (g("error"), g("error_description")))
                OAUTH.finish(g("state"), g("code"))
                msg, ok = "토큰을 받았습니다. 이 창을 닫고 작업대에서 다시 보내 주세요.", True
            except ValueError as e:
                msg, ok = "토큰을 받지 못했습니다 — %s" % e, False
            page = ("<!DOCTYPE html><meta charset=utf-8><title>D&amp;C OAuth</title><body style='font:15px sans-serif;padding:40px;background:#f6f1e7'>"
                    "<h3>%s</h3><p>%s</p></body>") % ("✔" if ok else "✘", html_escape(msg))
            return self._send(200 if ok else 400, page.encode("utf-8"), "text/html; charset=utf-8")
        if u.path.startswith("/vendor/") or u.path.startswith("/emotes/"):           # 작업대 라이브러리(Monaco 등, MIT) · 반응 이모티콘 — 그 폴더 밖은 못 나감
            top = u.path.split("/")[1]
            base = os.path.realpath(os.path.join(RES, top))
            p = os.path.realpath(os.path.join(base, *[x for x in u.path[len(top) + 2:].split("/") if x]))
            if not p.startswith(base + os.sep) or not os.path.isfile(p):
                return self._send(404, {"error": "없는 파일"})
            ext = os.path.splitext(p)[1].lower()
            ctype = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".ttf": "font/ttf",
                     ".json": "application/json", ".map": "application/json", ".png": "image/png",
                     ".webp": "image/webp"}.get(ext, "application/octet-stream")
            with open(p, "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            # 이모티콘·방 그림은 세트를 늘리거나 다시 그리면 같은 이름이 바뀐다 — 하루 캐시하면 옛 목록·그림이 남는다(12-03). 라이브러리만 캐시
            self.send_header("Cache-Control", "max-age=86400" if top == "vendor" and "/office3d/" not in u.path else "no-cache")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)
            return
        if u.path == "/ws/term":                                                     # 🧰 터미널 WebSocket — Host·Origin·토큰(하위 프로토콜)·켜짐 넷 다
            origin = self.headers.get("Origin", "")
            protos = [p.strip() for p in self.headers.get("Sec-WebSocket-Protocol", "").split(",")]
            want = "dnc." + TOKEN
            if (origin not in ("http://127.0.0.1:%d" % PORT, "http://localhost:%d" % PORT) or want not in protos or not ide_on()
                    or self.headers.get("Upgrade", "").lower() != "websocket"):
                return self._send(403, {"error": "forbidden"})
            tm = TERMS.get((parse_qs(u.query).get("id") or [""])[0])
            if not tm:
                return self._send(404, {"error": "없는 터미널입니다(닫혔거나 메신저가 다시 떴어요)"})
            term.ws_handshake(self, want)
            term.ws_serve(self, tm)
            return
        if u.path == "/ws/lsp":                                                      # 🧰 ⓓ 언어 서버 WebSocket — 터미널과 같은 넷 검사
            origin = self.headers.get("Origin", "")
            protos = [p.strip() for p in self.headers.get("Sec-WebSocket-Protocol", "").split(",")]
            want = "dnc." + TOKEN
            if (origin not in ("http://127.0.0.1:%d" % PORT, "http://localhost:%d" % PORT) or want not in protos or not ide_on()
                    or self.headers.get("Upgrade", "").lower() != "websocket"):
                return self._send(403, {"error": "forbidden"})
            q = parse_qs(u.query)
            try:
                sess = lsp.Session(ide_root((q.get("root") or [""])[0]), (q.get("lang") or [""])[0])
            except ValueError as e:
                return self._send(400, {"error": str(e)})
            log("[작업대] 언어 서버 %s · %s" % (sess.name, sess.root))
            term.ws_handshake(self, want)
            lsp.ws_serve(self, sess)
            return
        if u.path == "/ws/dap":                                                      # Ⓘ4 디버거 WebSocket — 터미널과 같은 넷 검사 + 나눠 준 포트만
            origin = self.headers.get("Origin", "")
            protos = [p.strip() for p in self.headers.get("Sec-WebSocket-Protocol", "").split(",")]
            want = "dnc." + TOKEN
            if (origin not in ("http://127.0.0.1:%d" % PORT, "http://localhost:%d" % PORT) or want not in protos or not ide_on()
                    or self.headers.get("Upgrade", "").lower() != "websocket"):
                return self._send(403, {"error": "forbidden"})
            try:
                qs = parse_qs(u.query)
                dport = int((qs.get("port") or ["0"])[0])
                if qs.get("web"):                                                    # Ⓘ6 멈춰 있는 PHP 웹 요청을 넘겨받기
                    sess = dbgp.WEB.take(qs["web"][0])
                else:
                    sess = dbgp.Session(dport) if dbgp.has(dport) else dap.Session(dport)   # Ⓘ6 PHP 면 Xdebug 통역
            except ValueError as e:
                return self._send(400, {"error": str(e)})
            log("[작업대] 디버거 붙음 :%s" % (sess.port or "웹 요청"))
            term.ws_handshake(self, want)
            dap.ws_serve(self, sess)
            return
        if u.path.startswith("/api/ide"):                                            # 🧰 작업대 API — 토큰 · 켜짐일 때만
            if self.headers.get("X-Token") != TOKEN:
                return self._send(403, {"error": "forbidden"})
            q = parse_qs(u.query)
            arg = lambda k: (q.get(k) or [""])[0]                                # noqa: E731
            if u.path == "/api/ide":
                return self._send(200, {"on": ide_on(), "roots": ide_roots() if ide_on() else [],
                                        "term": term.HAVE, "term_why": term.WHY, "claude": bool(RUNNER.claude_cmd()),
                                        "lsp": lsp.status() if ide_on() else {}})
            if not ide_on():
                return self._send(403, {"error": "작업대가 꺼져 있습니다 — 메신저 설정에서 켜 주세요"})
            if u.path == "/api/ide/term":
                return self._send(200, {"list": TERMS.list()})
            if u.path == "/api/ide/status":                                          # 아래 상태 줄 — 일하는 대화 · 맡아 둔 말 · 한도 · 절전
                ts = BOX.threads()
                lim = (pet_tokens_cached() or {}).get("limits") or {}
                pick = lambda s: round(s["pct"]) if isinstance(s, dict) and s.get("pct") is not None else None   # noqa: E731
                return self._send(200, {
                    "running": [{"no": t.get("no"), "title": str(t.get("title") or "")[:40]} for t in ts if t.get("status") == "running"],
                    "waiting": sum(1 for t in ts if t.get("status") in ("sent", "queued")),
                    "held": sum(len(t.get("held") or []) for t in ts),
                    "day": pick(lim.get("dayState")), "month": pick(lim.get("monthState")),
                    "awake": AWAKE.info(), "runner": RUNNER.summary().get("active")})
            try:
                rs = ide_remote(arg("root")) if arg("root") else None              # Ⓘ9f 원격(SSH) 폴더 — 파일·찾기·바뀐 파일·diff 만
                if rs and u.path in ("/api/ide/list", "/api/ide/read", "/api/ide/find", "/api/ide/changes", "/api/ide/base"):
                    if u.path == "/api/ide/list":
                        return self._send(200, remote.list_dir(rs, arg("path")))
                    if u.path == "/api/ide/read":
                        return self._send(200, dict(remote.read_file(rs, arg("path")), lang=ide.lang_of(arg("path").split("/")[-1])))
                    if u.path == "/api/ide/find":
                        return self._send(200, remote.find(rs, arg("q"), "text" if arg("mode") == "text" else "name",
                                                           case=arg("case") == "1", word=arg("word") == "1", regex=arg("re") == "1"))
                    if u.path == "/api/ide/changes":
                        return self._send(200, {"list": remote.changes(rs)})
                    return self._send(200, remote.head_text(rs, arg("path")))
                if u.path == "/api/ide/list":
                    return self._send(200, ide.list_dir(ide_root(arg("root")), arg("path")))
                if u.path == "/api/ide/read":
                    r = ide.read_file(ide_root(arg("root")), arg("path"))
                    return self._send(200, dict(r, lang=ide.lang_of(arg("path").split("/")[-1])))
                if u.path == "/api/ide/find":                                        # 이름·내용 찾기 {root, q, mode: name|text}
                    return self._send(200, ide.find(ide_root(arg("root")), arg("q"), "text" if arg("mode") == "text" else "name",
                                                    case=arg("case") == "1", word=arg("word") == "1", regex=arg("re") == "1"))
                if u.path == "/api/ide/shelf":                                       # 12-25 첫 화면 책장 {root, recent: 최근에 연 파일들(줄마다)}
                    return self._send(200, ide.shelf(ide_root(arg("root")), [x for x in arg("recent").split("\n") if x][:20]))
                if u.path == "/api/ide/changes":                                     # 바뀐 파일(git)
                    return self._send(200, {"list": ide.changes(ide_root(arg("root")))})
                if u.path == "/api/ide/info":                                        # 왼쪽 목록 — 폴더마다 브랜치·바뀜·올릴 것 {roots: "k1,k2"}
                    keys = [k for k in arg("roots").split(",") if k][:30]
                    by = {r["key"]: r for r in ide_roots()}
                    tasks = {ide._norm(t["wt"]["path"]): t for t in ide_tasks()}
                    out = {}
                    for k in keys:
                        if k in by and by[k]["kind"] == "remote":                   # Ⓘ9f 원격 — 접속 안 되면 그 줄만 오류
                            try:
                                out[k] = remote.git_info(remote.parse_spec(by[k]["spec"]))
                            except ValueError as e:
                                out[k] = {"git": False, "remote": True, "error": str(e)}
                            continue
                        if k in by:
                            gi = ide.git_info(by[k]["path"])
                            tk = tasks.get(ide._norm(by[k]["path"]))
                            if by[k]["kind"] in ("task", "worktree"):
                                try:
                                    gi["wt"] = dnc_extra.wt_state(ide_wt_of(by[k]["path"])[0])
                                except ValueError:
                                    pass
                            if tk:
                                gi["task"] = {"at": tk.get("at"), "base": tk.get("base")}
                            out[k] = gi
                    return self._send(200, out)
                if u.path == "/api/ide/base":                                        # diff 왼쪽 — HEAD 의 내용
                    return self._send(200, ide.head_text(ide_root(arg("root")), arg("path")))
                if u.path == "/api/ide/log":                                         # Ⓘ2 커밋 목록 {root, path?, skip, all}
                    return self._send(200, ide.git_log(ide_root(arg("root")), arg("path"), int(arg("skip") or 0) if arg("skip").isdigit() else 0, arg("all") == "1"))
                if u.path == "/api/ide/rework":                                      # 12-18 달마다 되돌림·고침 커밋(DORA 어림) {root, months}
                    return self._send(200, ide.git_rework(ide_root(arg("root")), int(arg("months")) if arg("months").isdigit() else 6))
                if u.path == "/api/ide/commit":                                      # Ⓘ2 커밋 하나 — 메시지·바뀐 파일 {root, sha}
                    return self._send(200, ide.git_commit_info(ide_root(arg("root")), arg("sha")))
                if u.path == "/api/ide/at":                                          # Ⓘ2 그 판의 파일 {root, rev, path}
                    return self._send(200, ide.git_file_at(ide_root(arg("root")), arg("rev"), arg("path")))
                if u.path == "/api/ide/refs":                                        # Ⓘ2 브랜치·stash
                    return self._send(200, ide.git_refs(ide_root(arg("root"))))
                if u.path == "/api/ide/history":                                     # Ⓘ2 로컬 기록 — 저장 때 남긴 원본 목록 {root, path}
                    return self._send(200, {"list": ide.local_history(os.path.join(LOCALDATA, "ide-backup"), ide_root(arg("root")), arg("path"))})
                if u.path == "/api/ide/histread":                                    # Ⓘ2 로컬 기록 하나 {name}
                    return self._send(200, ide.local_read(os.path.join(LOCALDATA, "ide-backup"), arg("name")))
                if u.path == "/api/ide/runhints":                                    # Ⓘ3 실행 구성 추천 {root}
                    rp = ide_root(arg("root"))
                    return self._send(200, {"list": ide.run_hints(rp), "tests": ide.test_kinds(rp)})
                if u.path == "/api/ide/test":                                        # Ⓘ3 테스트 진행·결과 {id}
                    tr = ide.TestRun.RUNS.get(arg("id"))
                    return self._send(200, tr.info()) if tr else self._send(404, {"error": "그 테스트 실행이 없습니다(메신저가 다시 떴을 수 있음)"})
                if u.path == "/api/ide/mock":                                        # 2차 ③ Mock API 설정·켜짐
                    return self._send(200, MOCK.info())
                if u.path == "/api/ide/shapes":                                      # 12-15 ④-2 API 모양 — 주소 목록·변화 {after}
                    return self._send(200, SHAPES.view(int(arg("after")) if arg("after").isdigit() else 0))
                if u.path == "/api/ide/icpt":                                        # 12-15 ⑨ 가로채기 설정·기록 {after}
                    return self._send(200, ICPT.log_after(int(arg("after")) if arg("after").isdigit() else 0))
                if u.path == "/api/ide/mocklog":                                     # 2차 ③ 받은 요청 {after}
                    return self._send(200, MOCK.log_after(int(arg("after")) if arg("after").isdigit() else 0))
                if u.path == "/api/ide/logs":                                        # 2차 ② 넣어 둔 로그 파일·폴더
                    return self._send(200, ide_logs_view())
                if u.path == "/api/ide/logtail":                                     # 2차 ② 로그 한 덩이 {path, from(-1=끝), before}
                    fr, mx = arg("from"), arg("max")
                    return self._send(200, ide.log_read(ide_log_ok(arg("path")), int(fr) if fr.lstrip("-").isdigit() else -1,
                                                        int(arg("before")) if arg("before").isdigit() else None,
                                                        max(4096, min(int(mx), ide.LOG_CHUNK)) if mx.isdigit() else ide.LOG_CHUNK, sig=arg("sig")))
                if u.path == "/api/ide/logfind":                                     # 12-30 파일 전체에서 거르기 {path, q}
                    return self._send(200, ide.log_find(ide_log_ok(arg("path")), arg("q")))
                if u.path == "/api/ide/phpweb":                                      # Ⓘ6 PHP 웹 요청 받기 상태·멈춘 요청
                    return self._send(200, dbgp.WEB.info())
                if u.path == "/api/ide/ai":                                          # Ⓘ5 AI 진행·답 {id}
                    ar = ide.AiRun.RUNS.get(arg("id"))
                    return self._send(200, ar.info()) if ar else self._send(404, {"error": "그 AI 요청이 없습니다(메신저가 다시 떴을 수 있음)"})
                if u.path == "/api/ide/raw":                                         # Ⓘ3 그림 미리 보기 {root, path}
                    data, ct = ide.raw_image(ide_root(arg("root")), arg("path"))
                    return self._send(200, data, ct)
            except ValueError as e:
                return self._send(400, {"error": str(e)})
            return self._send(404, {"error": "없는 작업대 API"})
        if u.path == "/favicon.ico":
            return self._send(204, b"", "image/x-icon")
        if u.path == "/sunflower-medium-ks.woff2":                                          # 화면 글꼴 Sunflower Medium(OFL) — exe 안에도 묶는다(build.py)
            p = os.path.join(RES, "sunflower-medium-ks.woff2")
            if os.path.isfile(p):
                with open(p, "rb") as f:
                    return self._send(200, f.read(), "font/woff2")
            return self._send(404, {"error": "no font"})
        if u.path.startswith("/pet/") and u.path[5:] in PET_FILES:                 # 펫 코드(허브 web\ 과 같은 파일)
            p = os.path.join(PET_WEB, u.path[5:])
            if os.path.isfile(p):
                with open(p, "rb") as f:
                    return self._send(200, f.read(), PET_FILES[u.path[5:]])
            return self._send(404, {"error": "no pet"})
        m = re.fullmatch(r"/skin/(plush|toon)/([\w\-]+\.(webp|png|json))", u.path)   # 펫 그림(인형·만화 스킨)
        if m:
            p = os.path.join(PET_WEB, PET_SKIN, m.group(1), m.group(2))
            if os.path.isfile(p):
                with open(p, "rb") as f:
                    return self._send(200, f.read(), PET_TYPES[m.group(3)])
            return self._send(404, {"error": "no pet"})
        if u.path == "/api/pet":                                                    # 고른 품종·소품 — 허브가 없으면 기본(첫 번째 품종·계절 소품)
            try:
                import urllib.request
                with urllib.request.urlopen(HUB_SKIN, timeout=0.6) as r:
                    j = json.loads(r.read().decode("utf-8"))
                skin = j.get("skin") if j.get("skin") in PET_SKINS else "plush"           # 허브가 고른 스킨(인형·만화), 그 밖이면 인형
                return self._send(200, {"skin": skin, "breed": (j.get("breed") or {}) if j.get("skin") in PET_SKINS else {}, "petx": j.get("petx")})
            except Exception:
                return self._send(200, {"breed": {}})
        if u.path == "/api/tokens/projects":                                        # 「비용」 칸 — Claude Code 토큰 프로젝트별(이번 달·전체, 읽기 전용)
            return self._send(200, token_projects_now())
        if u.path == "/api/tokens":                                                 # 화면 펫 × Claude Code 토큰(읽기 전용, 허브가 없으면 files 0)
            return self._send(200, dict(pet_tokens_cached(), jobs=job_sessions()))
        if u.path == "/api/state":
            cfg, src = load_cfg()
            run = RUNNER.summary()
            return self._send(200, {
                "user": cfg.get("user"), "source": src, "mail_via": cfg.get("mail_via") or "", "error": BOX.error, "polled": BOX.polled, "version": BOX.version,
                "local": bool(jobs_dir()), "runner": run, "jira_watch": RUNNER.jira.summary(),
                "folders": list((cfg.get("run_dirs") or {}).keys()) if run["active"] else (cfg.get("workdir_keys") or []),
                "default_folder": dict(zip(("label", "path"), default_folder(cfg, run["active"]))),
                "jira_prefix": cfg.get("jira_prefix") or "",
                "jira_on": bool(cfg.get("jira_prefix") or cfg.get("run_jira") or cfg.get("run_jira_url")),   # Jira 를 쓰는 사람에게만 그 칸을 보인다
                "support_email": str(COMPANY.get("support_email") or "").strip(),    # 실패 카드의 ✉ 문의 — 없으면 기록 복사만
                "threads": [{k: t.get(k) for k in ("key", "no", "title", "mode", "status", "ts", "last", "last_bot", "progress", "urgent", "unread", "archived",
                                                    "job", "tags", "refs", "held", "stall", "folder", "now", "can_say")} for t in BOX.threads()],
            })
        if u.path == "/api/thread":
            key = (parse_qs(u.query).get("key") or [""])[0]
            t = next((x for x in BOX.threads() if x["key"] == key), None)
            if not t:
                return self._send(404, {"error": "없는 대화"})
            saved = {str(x.get("mts")) for x in load_saved() if x["key"] == key}
            return self._send(200, dict(t, reacts=load_reacts().get(key, {}), saved=sorted(saved),
                                        said=steer.load_log(SAID_PATH).get(key, [])))
        if u.path == "/api/hidden":                                                 # 지운 대화 — 되살리기
            return self._send(200, hidden_list())
        if u.path == "/api/saved":                                                  # ☆ 저장한 말 목록
            return self._send(200, {"saved": load_saved(), "reacts": REACTS})
        if u.path == "/api/office":                                                 # 🏢 사무실 — Lv·경험치·퀘스트·기록
            st = office_state()
            try:
                st["work"] = office_work()                                       # 12-10 이 PC 에서 일하는 Claude Code 세션도 「일하는 중」
            except Exception:                                                    # noqa: BLE001 — 사무실 화면은 그래도 뜨게
                st["work"] = []
            if time.time() - OFFICE_LIVE["at"] < 60:                                # 사무실 화면이 열려 있으면 캐릭터마다 하는 일(D&C 창 「내 오피스」 사이드바용)
                st["live"] = OFFICE_LIVE["pets"]
            return self._send(200, st)
        if u.path == "/api/by-msgid":                                               # 보낸 메일 하나의 대화 요약(없으면 thread null)
            mid = (parse_qs(u.query).get("id") or [""])[0]
            return self._send(200, {"thread": find_by_msgid(BOX.threads(), mid) if mid else None})
        if u.path == "/api/search":                                              # 대화 찾기 — 맞는 대화 key 목록
            q = (parse_qs(u.query).get("q") or [""])[0]
            return self._send(200, {"keys": search_threads(BOX.threads(), q)})
        if u.path == "/api/costs":                                                  # 비용 내역 — 이 PC 작업 기록(게이트웨이·직접 실행)에서만
            dirs = sorted({d for d in (JOBS_DIR, RUNNER.jobs_dir) if d and os.path.isdir(d)})
            audit = os.path.join(INBOX, "job-audit.jsonl") if INBOX else ""
            if not dirs and not os.path.isfile(audit):
                return self._send(200, {"local": False})
            rep = chat_runner.cost_report(dirs, audit)
            gw = read_json_quiet(GATEWAY_CFG) if GATEWAY_CFG else None
            rep.update(local=True, limit=chat_runner.cost_limit(gw if isinstance(gw, dict) else load_cfg()[0]))
            return self._send(200, rep)
        if u.path == "/api/commits":                                                # 이 대화의 커밋(메시지에 D&C: T번호)
            return self._send(200, thread_commits((parse_qs(u.query).get("key") or [""])[0]))
        if u.path == "/api/progress":                                               # 일하는 중인 대화의 실시간 진행(게이트웨이 PC 만)
            job_id = (parse_qs(u.query).get("job") or [""])[0]
            return self._send(200, {"progress": job_progress(job_id), "local": bool(jobs_dir())})
        if u.path == "/api/claude-check":                                           # 시작 화면 — 설치·로그인 확인
            return self._send(200, RUNNER.claude_check())
        if u.path == "/api/runner":                                                 # 이 PC 에서 직접 실행 — 스위치 상태
            return self._send(200, RUNNER.info())
        if u.path == "/api/jira-watch":                                             # Jira 새 티켓 감시 — 설정·마지막 결과
            return self._send(200, RUNNER.jira.info())
        if u.path == "/api/snippets":
            return self._send(200, {"snippets": load_snippets()})
        if u.path == "/api/todos":                                                  # 12-11 칸반 「할 일」
            return self._send(200, todos_state())
        if u.path == "/api/activity":                                               # 12-15 창·앱 사용 시간 ?day=YYYY-MM-DD
            day = (parse_qs(u.query).get("day") or [""])[0]
            if day and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
                return self._send(400, {"error": "day"})
            return self._send(200, ACT.summary(day or None))
        if u.path == "/api/templates":                                              # 📋 지시 템플릿
            return self._send(200, {"templates": load_templates()})
        if u.path == "/api/jobx":                                                   # ⑤ 따로 해 보기 상태 · P4 옆 질문
            return self._send(200, thread_jobx((parse_qs(u.query).get("key") or [""])[0]))
        if u.path == "/api/gitinfo":                                                # P8 대화 작업 폴더의 브랜치·안 커밋
            return self._send(200, thread_gitinfo((parse_qs(u.query).get("key") or [""])[0]))
        if u.path == "/api/folders":                                                # ⚙ 작업 폴더(게이트웨이 설정을 따를 때)
            return self._send(200, folders_info())
        if u.path == "/api/usage-stats":                                            # 사용량 통계 — 최근 N일 모델·폴더·날짜별(이 PC 기록)
            if tokenlocal.project_snapshot() is None:
                return self._send(200, {"scanning": True})
            return self._send(200, tokenlocal.stats_view(int((parse_qs(u.query).get("days") or ["7"])[0] or 7)))
        if u.path == "/api/file":                                                   # C7 결과물 — 그 작업 폴더 안의 html·그림·pdf 만
            q = parse_qs(u.query)
            job = job_read((q.get("job") or [""])[0])
            got = dnc_more.safe_file((job or {}).get("workdir") or "", (q.get("path") or [""])[0]) if job else None
            if not got:
                return self._send(404, {"error": "열 수 없는 파일"})
            with open(got[0], "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", got[1])
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            # 만든 html·svg 는 따로 떨어진 출처로(sandbox) — 메신저 화면의 토큰·API 에 손대지 못하게
            self.send_header("Content-Security-Policy", "sandbox allow-scripts allow-popups; frame-ancestors 'self'")
            self.end_headers()
            self.wfile.write(data)
            return
        if u.path == "/api/sessfind":                                               # 12-15 세션 본문 찾기 ?q&re&folder&days&role
            qs = parse_qs(u.query)
            g = lambda k: (qs.get(k) or [""])[0]
            try:
                return self._send(200, dict(SESS.search(g("q"), g("re") == "1", g("folder"), int(g("days") or 0), g("role")), term=bool(ide_on() and term.HAVE)))
            except ValueError as e:
                return self._send(400, {"error": str(e)})
        if u.path == "/api/sessview":                                               # 12-15 세션 하나 보기 ?id&at
            qs = parse_qs(u.query)
            try:
                return self._send(200, SESS.view((qs.get("id") or [""])[0], int((qs.get("at") or ["0"])[0] or 0)))
            except ValueError as e:
                return self._send(400, {"error": str(e)})
        if u.path == "/api/sessions":                                               # C19 다른 Claude 세션 찾기
            return self._send(200, {"list": dnc_more.sessions_list(CLAUDE_PROJECTS, (parse_qs(u.query).get("q") or [""])[0]), "term": bool(ide_on() and term.HAVE)})
        if u.path == "/api/session-tail":                                           # C19 그 세션의 첫 지시·마지막 답
            return self._send(200, dnc_more.session_tail(CLAUDE_PROJECTS, (parse_qs(u.query).get("id") or [""])[0]))
        if u.path == "/api/worktrees":                                              # C22 남은 작업 공간
            return self._send(200, worktrees_list())
        if u.path == "/api/pr":                                                     # D14 PR 지켜보기 — 대화 하나 · 전체(새 일 수)
            key = (parse_qs(u.query).get("key") or [""])[0]
            d = pr_load()
            return self._send(200, {"watch": d.get(key)} if key else {"counts": {k: len(v.get("events") or []) for k, v in d.items()}})
        if u.path == "/api/gate":                                                   # 12-16 다른 AI 검수 — 대화 하나 · 전체(상태만)
            key = (parse_qs(u.query).get("key") or [""])[0]
            d = gate_load()
            return self._send(200, {"gate": d.get(key)} if key else {"all": {k: "run" if v.get("state") == "running" else "" if not v.get("log") else "ok" if v["log"][-1]["pass"] else "back" if v["log"][-1].get("back") else "bad" for k, v in d.items() if v.get("on")}})
        if u.path == "/api/more":                                                   # 넷째 묶음 — 절전 막기 상태 · 규칙 제안
            return self._send(200, dict(rules_info(), awake=AWAKE.info()))
        if u.path == "/api/setup":
            cfg, src = load_cfg()
            # 암호 단어는 비밀번호처럼 — 있는지만(토큰 없는 GET 이라 이 PC 의 아무 프로그램이나 읽을 수 있다)
            return self._send(200, {k: cfg.get(k) for k in ("user", "login_user", "imap_host", "imap_port", "smtp_host", "smtp_port",
                                                           "send_mode", "jira_prefix")}
                              | ({"user": "", "login_user": "", "send_mode": "smtp"} if cfg.get("mail_via") == "local" else {})
                              | {"source": src, "local": cfg.get("mail_via") == "local", "local_why": local_why(), "workdir": cfg.get("run_workdir") or "",
                                 "has_password": bool(cfg.get("password_enc")), "has_key_word": bool(cfg.get("key_word")),
                                 "presets": COMPANY.get("presets") or []})
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path == "/api/mcp" and self._host_ok() and secrets.compare_digest(self.headers.get("X-MCP-Token") or "", MCP_TOKEN):   # 12-15 ④-1 D&C 도구 — 읽기만
            try:
                n = int(self.headers.get("Content-Length") or 0)
                d = json.loads(self.rfile.read(min(n, 1 << 16)) or b"{}") if n else {}
                return self._send(200, {"text": mcp_call(str(d.get("tool") or ""), d.get("args"))})
            except (ValueError, re.error, KeyError, TypeError) as e:
                return self._send(400, {"error": str(e)})
        if not self._host_ok() or self.headers.get("X-Token") != TOKEN:
            return self._send(403, {"error": "forbidden"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            data = json.loads(self.rfile.read(n) or b"{}") if n else {}
        except ValueError:
            return self._send(400, {"error": "잘못된 요청"})
        u = urlparse(self.path)
        try:
            if u.path == "/api/office/live":                                        # 12-09 사무실 화면(office.js)이 10초마다 — 캐릭터별 「하는 일」, 메모리에만
                pets = data.get("pets") if isinstance(data.get("pets"), dict) else {}
                OFFICE_LIVE["pets"] = {str(k)[:40]: {"text": str((v or {}).get("text") or "")[:80], "floor": int((v or {}).get("floor") or 0)}
                                       for k, v in list(pets.items())[:40] if isinstance(v, dict)}
                OFFICE_LIVE["at"] = time.time()
                return self._send(200, {"ok": True})
            if u.path == "/api/send":
                return self._send(200, send(data))
            if u.path == "/api/linkpreview":                                       # 링크 미리 보기 {url} — 공개 주소만(linkprev.py)
                try:
                    return self._send(200, linkprev.fetch(data.get("url")))
                except ValueError as e:
                    return self._send(200, {"url": data.get("url"), "error": str(e), "skip": True})
            if u.path == "/api/hide":
                return self._send(200, hide_threads(data.get("keys") or data.get("key"), bool(data.get("undo"))))
            if u.path == "/api/rename":                                             # 대화 이름 {key, title} — 빈칸이면 원래대로
                return self._send(200, rename_thread(data.get("key"), data.get("title")))
            if u.path == "/api/clear":                                              # 대화 전체 지우기 {undo}
                return self._send(200, clear_threads(bool(data.get("undo"))))
            if u.path == "/api/revert":                                             # ↶ 이 작업 전으로 되돌리기 {job}
                return self._send(200, revert_job(data.get("job")))
            if u.path == "/api/redo":                                               # ↷ 되돌린 작업 다시 적용 {job}
                return self._send(200, redo_job(data.get("job")))
            if u.path == "/api/timeline":                                           # ⏱ 대화 시간줄 {key} · 그 시점으로 {key, job, act: revert|redo}
                if data.get("act") in ("revert", "redo"):
                    return self._send(200, timeline_action(dict(data, undo=data["act"] == "redo")))
                return self._send(200, thread_timeline(data.get("key")))
            if u.path == "/api/diff":                                               # ④ 바뀐 파일 차이 {job, path}
                return self._send(200, job_diff(data))
            if u.path == "/api/worktree":                                           # ⑤ 따로 해 보기 {key, action: merge|drop}
                return self._send(200, worktree_action(data))
            if u.path == "/api/wtscript":                                           # 12-15 {key, act: approve|run|stop|log, kind}
                return self._send(200, wtscript_action(data))
            if u.path == "/api/side":                                               # P4 옆 질문 {key, q}
                return self._send(200, side_ask(data))
            if u.path == "/api/leftover":                                           # P10 남은 프로세스 {key} · {key, pids, kill}
                return self._send(200, thread_leftovers(data, bool(data.get("kill"))))
            if u.path == "/api/worktrees":                                          # C22 작업 공간 지우기 {job, force}
                return self._send(200, worktree_cleanup(data))
            if u.path == "/api/gate":
                try:
                    return self._send(200, {"gate": gate_action(data)})
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
            if u.path == "/api/pr":                                                 # D14 {key, ref} · {key, clear} · {key, ack} · {key, now}
                return self._send(200, pr_action(data))
            if u.path == "/api/ide":                                                # 🧰 작업대 켜기·끄기 {on}
                return self._send(200, ide_set(data.get("on")))
            if u.path == "/api/ide/term":                                           # 🧰 터미널 열기·닫기 — 작업대 켜짐일 때만
                if not ide_on():
                    return self._send(403, {"error": "작업대가 꺼져 있습니다 — 메신저 설정에서 켜 주세요"})
                return self._send(200, term_action(data))
            if u.path == "/api/ide/remote":                                         # Ⓘ9f 원격(SSH) 폴더 더하기·빼기·서버 믿기
                if not ide_on():
                    return self._send(403, {"error": "작업대가 꺼져 있습니다 — 메신저 설정에서 켜 주세요"})
                try:
                    return self._send(200, ide_remote_action(data))
                except remote.UnknownHost as e:
                    return self._send(409, {"error": str(e), "unknown_host": True, "host": e.host, "fingerprint": e.fingerprint})
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
            if u.path == "/api/ide/task":                                           # 🧰 작업 새로·합치기·버리기·커밋·올리기 — 화면의 확인 창 뒤에만
                if not ide_on():
                    return self._send(403, {"error": "작업대가 꺼져 있습니다 — 메신저 설정에서 켜 주세요"})
                return self._send(200, ide_task_action(data))
            if u.path == "/api/ide/stage":                                          # 🧰 ⓒ diff 덩어리 받기 {root, path, text, encoding, bom, eol} · 되돌리기 {root, path, reset}
                if not ide_on():
                    return self._send(403, {"error": "작업대가 꺼져 있습니다 — 메신저 설정에서 켜 주세요"})
                try:
                    if data.get("reset"):
                        r = ide.unstage(ide_root(data.get("root")), data.get("path"))
                    else:
                        r = ide.stage_text(ide_root(data.get("root")), data.get("path"), data.get("text"),
                                           data.get("encoding") or "utf-8", bool(data.get("bom")), data.get("eol") or "lf")
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
                log("[작업대] %s %s" % ("받은 것 되돌리기" if data.get("reset") else "덩어리 받기", data.get("path")))
                return self._send(200, r)
            if u.path == "/api/ide/db":                                             # Ⓘ4 DB 보기 {kind: sqlite|mysql, root, path | conn, sql | tables, write}
                if not ide_on():
                    return self._send(403, {"error": "작업대가 꺼져 있습니다 — 메신저 설정에서 켜 주세요"})
                try:
                    kind = str(data.get("kind") or "sqlite")
                    if data.get("stop"):                                        # 12-30 도는 문장 멈추기 {stop: 화면이 붙인 번호}
                        return self._send(200, ide.db_stop(data.get("stop")))
                    if kind == "multi":                                         # 12-16 여러 DB 한 SQL {srcs:[{name, kind, root, path | conn}], sql | tables} — 읽기만
                        if data.get("tables"):
                            return self._send(200, {"tables": multidb.tables(data.get("srcs"), ide_root)})
                        if data.get("write") or not data.get("sql"):
                            raise ValueError("여러 DB 를 묶을 때는 읽기만 됩니다")
                        return self._send(200, multidb.query(data.get("sql"), data.get("srcs"), ide_root))
                    rp = ide_root(data.get("root")) if kind == "sqlite" else ""
                    conn = data.get("conn") if kind == "mysql" else None
                    if data.get("tables"):
                        return self._send(200, {"tables": ide.db_tables(kind, rp, data.get("path"), conn), "mysql": ide.db_has_mysql()})
                    if data.get("schema"):                                      # 12-15 ⑮ ER 그림 — 표·열·관계(FK + 이름으로 추정)
                        return self._send(200, ide.db_schema(kind, rp, data.get("path"), conn, data.get("guess", True) is not False))
                    if data.get("edit"):                                        # Ⓘ9 표 편집 {table, edit:[…], run} — run 없으면 문장 보기만
                        run = bool(data.get("run"))
                        r = ide.db_edit(kind, data.get("table"), data.get("edit"), rp, data.get("path"), conn, run)
                        if run:
                            log("[작업대] DB 표 편집 %s %s: %d문장" % (kind, data.get("table"), r["count"]))
                        return self._send(200, r)
                    if data.get("full"):                                        # 12-30 잘린 칸 통째로 {full: {table, key, col}}
                        x = data["full"]
                        return self._send(200, ide.db_full(kind, x.get("table"), x.get("key"), x.get("col"), rp, data.get("path"), conn))
                    if data.get("save"):                                        # 12-30 결과 전체를 파일로 {save: csv|json|sql, table}
                        return self._send(200, ide.db_save(kind, data.get("sql"), rp, data.get("path"), conn, data.get("view"), data["save"], str(data.get("table") or ""), data.get("run")))
                    w = bool(data.get("write"))
                    if w:
                        log("[작업대] DB 쓰기 %s %s: %s" % (kind, data.get("path") or (conn or {}).get("host"), str(data.get("sql"))[:200]))
                    return self._send(200, ide.db_query(kind, data.get("sql"), rp, data.get("path"), conn, w, data.get("view"), data.get("run")))
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
                except Exception as e:                                       # noqa: BLE001 — 접속 실패 등(pymysql 오류)도 글로
                    return self._send(400, {"error": "DB: %s" % e})
            if u.path == "/api/ide/debug":                                          # Ⓘ4 디버그 시작 준비 {root, path, args} → {port, cmd} · debugpy 없으면 {need}
                if not ide_on():
                    return self._send(403, {"error": "작업대가 꺼져 있습니다 — 메신저 설정에서 켜 주세요"})
                try:
                    if data.get("get") == "xdebug":                                     # Ⓘ6 Xdebug 받기 — 화면 확인 창 뒤에만
                        log("[작업대] Xdebug 받기")
                        return self._send(200, {"ok": True, "path": dbgp.download()})
                    full = ide.resolve(ide_root(data.get("root")), str(data.get("path") or ""))
                    ts, tk = data.get("test") if isinstance(data.get("test"), dict) else None, ""     # 12-23 시험 하나를 디버그 {kind, target}
                    if ts:
                        rt, tk, tg = ide_root(data.get("root")), str(ts.get("kind") or ""), str(ts.get("target") or "")
                        if not re.match(r"^[\w\-./\\: ]+$", tg) or tg.startswith("-"):
                            raise ValueError("이 이름의 시험은 하나만 골라 디버그할 수 없습니다 — 파일째 해 주세요: %s" % tg[:80])
                    if ts and tk == "phpunit":
                        exe = os.path.join(rt, "vendor", "bin", "phpunit")
                        if not os.path.isfile(exe):
                            raise ValueError("vendor/bin/phpunit 이 없습니다 — composer install 을 먼저 해 주세요")
                        nd = dbgp.need()
                        if nd:
                            return self._send(200, nd)
                        port = dbgp.listen()
                        return self._send(200, {"port": port, "cmd": dbgp.launch_cmd(port, exe, '--filter "%s"' % tg), "file": full, "php": True})
                    if ts and tk in ("pytest", "unittest"):
                        if not dap.debugpy_ok():
                            return self._send(200, {"need": "debugpy"})
                        port = dap.new_port()
                        if tk == "pytest":
                            return self._send(200, {"port": port, "cmd": dap.launch_cmd(port, "", '-q -s "%s"' % tg, "pytest"), "file": full})
                        ds, ns = ide.ut_targets(rt, [tg])
                        return self._send(200, {"port": port, "file": full, "cmd": dap.launch_cmd(port, ide.utrun_path(), "- " + " ".join('"%s"' % x for x in ["--path=" + d for d in ds] + ns))})
                    if os.path.isfile(full) and full.lower().endswith(".php"):       # Ⓘ6 PHP — 포트를 먼저 열어 두고 Xdebug 가 붙어 오게
                        nd = dbgp.need()
                        if nd:
                            return self._send(200, nd)
                        port = dbgp.listen()
                        return self._send(200, {"port": port, "cmd": dbgp.launch_cmd(port, full, data.get("args")), "file": full, "php": True})
                    if not os.path.isfile(full) or not full.lower().endswith(".py"):
                        raise ValueError("파이썬(.py)·PHP(.php) 파일만 디버그합니다")
                    if not dap.debugpy_ok():
                        return self._send(200, {"need": "debugpy"})
                    port = dap.new_port()
                    return self._send(200, {"port": port, "cmd": dap.launch_cmd(port, full, data.get("args")), "file": full})
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
            if u.path == "/api/ide/refactor":                                       # Ⓘ8 {kind method·var·inline, lang, text, sl, sc, el, ec, name} · {suggest:1, …}
                if not ide_on():
                    return self._send(403, {"error": "작업대가 꺼져 있습니다 — 메신저 설정에서 켜 주세요"})
                try:
                    pos = [int(data.get(k) or 1) for k in ("sl", "sc", "el", "ec")]
                    if data.get("kind") in ("sig", "move"):                         # Ⓘ9 인자 바꾸기 {params?} · 옮기기 {target?} — {lang, text, sl, sc, root, path}
                        if len(str(data.get("text") or "")) > 2000000:
                            return self._send(400, {"error": "파일이 너무 큽니다(2MB)"})
                        rk, cp = data.get("root"), str(data.get("path") or "")

                        rrs = ide_remote(rk) if rk else None                   # Ⓘ9f 원격 폴더 — 다른 파일 고치기는 빼고 이 파일·옮길 파일만

                        def others(name, ext):
                            if not rk or rrs:
                                return []
                            base, out, nb = ide_root(rk), [], name.lower().encode("utf-8")
                            for rel, full in ide._walk(base):
                                if rel == cp or not rel.lower().endswith(ext):
                                    continue
                                try:
                                    if os.path.getsize(full) > ide.TEXT_FILE_MAX:
                                        continue
                                    with open(full, "rb") as f:
                                        raw = f.read()
                                except OSError:
                                    continue
                                if nb not in raw.lower():
                                    continue
                                dec = ide.decode(raw)
                                if not dec.get("binary"):
                                    out.append((rel, dec["text"]))
                                if len(out) >= refactor.SIG_FILES:
                                    break
                            return out
                        if data.get("kind") == "move":
                            tg = data.get("target")

                            def read_target(rel):
                                if rrs:
                                    try:
                                        d = remote.read_file(rrs, rel)
                                    except ValueError as e:
                                        if "없는" in str(e) or "거절" in str(e):
                                            return None
                                        raise
                                    if d.get("binary"):
                                        raise ValueError("글 파일이 아닙니다: %s" % rel)
                                    return d["text"]
                                if not rk:
                                    return None
                                full = ide.resolve(ide_root(rk), rel)
                                if not os.path.isfile(full):
                                    return None
                                dec = ide.read_file(ide_root(rk), rel)
                                if dec.get("binary"):
                                    raise ValueError("글 파일이 아닙니다: %s" % rel)
                                return dec["text"]
                            return self._send(200, refactor.move(str(data.get("lang")), data.get("text") or "", pos[0], pos[1],
                                                                 None if tg is None else str(tg), cp, others if tg is not None else None, read_target))
                        prm = data.get("params")
                        return self._send(200, refactor.signature(str(data.get("lang")), data.get("text") or "", pos[0], pos[1],
                                                                  None if prm is None else str(prm), others if prm is not None else None, cp))
                    if data.get("suggest"):
                        return self._send(200, {"name": refactor.suggest(str(data.get("kind")), str(data.get("lang")), data.get("text") or "", *pos)})
                    if len(str(data.get("text") or "")) > 2000000:
                        return self._send(400, {"error": "파일이 너무 큽니다(2MB)"})
                    return self._send(200, refactor.run(str(data.get("kind")), str(data.get("lang")), data.get("text") or "", *pos, name=data.get("name") or ""))
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
            if u.path == "/api/ide/phpweb":                                         # Ⓘ6 PHP 웹 요청 받기 {on, port} · {off} · {bps, exc} · {serve: root, http_port} · {ini}
                if not ide_on():
                    return self._send(403, {"error": "작업대가 꺼져 있습니다 — 메신저 설정에서 켜 주세요"})
                try:
                    if "maps" in data:                                              # Ⓘ7 경로 맞추기(도커·원격) [{remote, local}]
                        dbgp.WEB.set_maps(data.get("maps") or [])
                    if "bps" in data:
                        return self._send(200, dbgp.WEB.set_bps(data.get("bps") or [], data.get("exc")))
                    if "maps" in data:
                        return self._send(200, dbgp.WEB.info())
                    if data.get("guess"):                                           # Ⓘ7 서버 파일 경로 → 작업 폴더에서 짝 추측
                        return self._send(200, {"map": dbgp.guess_map(str(data.get("guess")), ide_root(data.get("root")))})
                    if data.get("off"):
                        log("[작업대] PHP 웹 요청 받기 끔")
                        return self._send(200, dbgp.WEB.off())
                    nd = dbgp.need()
                    if nd:
                        return self._send(200, nd)
                    if data.get("on"):
                        log("[작업대] PHP 웹 요청 받기 켬 %s" % (data.get("port") or 9003))
                        return self._send(200, dbgp.WEB.on(int(data.get("port") or 9003)))
                    if data.get("serve"):
                        return self._send(200, {"cmd": dbgp.serve_cmd(ide_root(data.get("serve")), int(data.get("http_port") or 8000), dbgp.WEB.port or 9003)})
                    if data.get("ini"):
                        return self._send(200, {"text": dbgp.ini_lines(dbgp.WEB.port or 9003)})
                    return self._send(400, {"error": "무엇을 할지 없습니다"})
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
            if u.path == "/api/ide/ai":                                             # Ⓘ5 AI {kind: ask|fix|commit, root, path, lang, sel, line, before, after, q, diag} · 멈추기 {id, stop}
                if not ide_on():
                    return self._send(403, {"error": "작업대가 꺼져 있습니다 — 메신저 설정에서 켜 주세요"})
                try:
                    if data.get("stop"):
                        ar = ide.AiRun.RUNS.get(data.get("id"))
                        if ar:
                            ar.stop()
                        return self._send(200, {"ok": True})
                    return self._send(200, ide_ai_start(data))
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
            if u.path == "/api/ide/mock":                                           # 2차 ③ Mock {act: save(conf)·start·stop·clear}
                if not ide_on():
                    return self._send(403, {"error": "작업대가 꺼져 있습니다 — 메신저 설정에서 켜 주세요"})
                try:
                    act = data.get("act")
                    if act == "save":
                        return self._send(200, MOCK.save(data.get("conf")))
                    if act in ("start", "stop"):
                        log("[작업대] Mock API %s" % act)
                        return self._send(200, MOCK.start() if act == "start" else MOCK.stop())
                    if act == "clear":
                        return self._send(200, MOCK.clear())
                    if act == "replay":                                             # 12-15 웹훅 다시 보내기 {seq, url}
                        log("[작업대] Mock 다시 보내기 #%s → %s" % (data.get("seq"), data.get("url")))
                        return self._send(200, MOCK.replay(data.get("seq") or 0, data.get("url")))
                    if act == "verify":                                             # 12-15 서명 확인 {seq, secret, header, scheme, algo}
                        return self._send(200, MOCK.verify(data.get("seq") or 0, data.get("secret"), data.get("header"),
                                                           data.get("scheme") or "hex", data.get("algo") or "sha256"))
                    return self._send(400, {"error": "모르는 act"})
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
            if u.path.startswith("/api/ide/x/"):                                     # 12-15 4차 ④~⑮ {root, …} — ide4.Ide4.do_<이름>
                if not ide_on():
                    return self._send(403, {"error": "작업대가 꺼져 있습니다 — 메신저 설정에서 켜 주세요"})
                try:
                    return self._send(200, ide4_get().handle(u.path[len("/api/ide/x/"):], data))
                except (ValueError, OSError) as e:
                    return self._send(400, {"error": str(e)})
            if u.path == "/api/ide/shapes":                                         # 12-15 ④-2 {act: fields(key)·reset(key?)·specdiff(root, a, b)}
                if not ide_on():
                    return self._send(403, {"error": "작업대가 꺼져 있습니다 — 메신저 설정에서 켜 주세요"})
                try:
                    act = data.get("act")
                    if act == "fields":
                        return self._send(200, SHAPES.fields(str(data.get("key") or "")))
                    if act == "reset":
                        return self._send(200, SHAPES.reset(str(data.get("key") or "") or None))
                    if act == "specdiff":
                        rp = ide_root(data.get("root"))
                        txt = []
                        for k in ("a", "b"):
                            full = ide.resolve(rp, data.get(k))
                            if not os.path.isfile(full) or os.path.getsize(full) > 20 * 1024 * 1024:
                                raise ValueError("파일이 없거나 너무 큽니다: %s" % data.get(k))
                            with open(full, encoding="utf-8-sig", errors="replace") as f:
                                txt.append(f.read())
                        return self._send(200, {"items": apishape.spec_diff(txt[0], txt[1])})
                    return self._send(400, {"error": "모르는 act"})
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
            if u.path == "/api/ide/icpt":                                           # 12-15 ⑨ 가로채기 {act: save·start·stop·clear·get·answer·curl}
                if not ide_on():
                    return self._send(403, {"error": "작업대가 꺼져 있습니다 — 메신저 설정에서 켜 주세요"})
                try:
                    act = data.get("act")
                    if act == "save":
                        return self._send(200, ICPT.save(data.get("conf")))
                    if act in ("start", "stop"):
                        log("[작업대] 가로채기 %s" % act)
                        return self._send(200, ICPT.start() if act == "start" else ICPT.stop())
                    if act == "clear":
                        return self._send(200, ICPT.clear())
                    if act == "get":
                        return self._send(200, ICPT.get(data.get("seq") or 0))
                    if act == "curl":
                        return self._send(200, {"text": intercept.curl_of(ICPT.get(data.get("seq") or 0))})
                    if act == "answer":                                             # 멈춘 요청 {seq, how: send·pass·drop, method, url, headers, body}
                        return self._send(200, ICPT.answer(data.get("seq") or 0, data.get("how"), data.get("method"), data.get("url"),
                                                           data.get("headers"), data.get("body")))
                    return self._send(400, {"error": "모르는 act"})
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
            if u.path == "/api/ide/web":                                            # 12-15 ⑥ 미리 보기 칸 {act: open(url)·stop}
                if not ide_on():
                    return self._send(403, {"error": "작업대가 꺼져 있습니다 — 메신저 설정에서 켜 주세요"})
                try:
                    act = data.get("act")
                    if act == "open":
                        return self._send(200, WEBPREV.start(data.get("url")))
                    if act == "stop":
                        return self._send(200, WEBPREV.stop())
                    return self._send(400, {"error": "모르는 act"})
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
            if u.path == "/api/ide/logs":                                           # 2차 ② 로그 넣기 {add} · 빼기 {del}
                if not ide_on():
                    return self._send(403, {"error": "작업대가 꺼져 있습니다 — 메신저 설정에서 켜 주세요"})
                try:
                    return self._send(200, ide_logs_edit(data))
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
            if u.path == "/api/ide/prof":                                           # 12-15 Xdebug 프로파일 {root, act: list|open|cmd, path, args}
                if not ide_on():
                    return self._send(403, {"error": "작업대가 꺼져 있습니다 — 메신저 설정에서 켜 주세요"})
                try:
                    rp = ide_root(data.get("root"))
                    pdir = os.path.join(LOCALDATA, "profiles")
                    act = data.get("act") or "list"
                    if act == "cmd":
                        f = ide.resolve(rp, data.get("path") or "")
                        if not os.path.isfile(f) or not f.lower().endswith(".php"):
                            raise ValueError("PHP 파일을 열고 해 주세요")
                        log("[작업대] PHP 프로파일 %s" % f)
                        return self._send(200, {"cmd": cachegrind.profile_cmd(dbgp.php_info(), pdir, f.replace("\\", "/"), data.get("args") or ""), "dir": pdir})
                    found = cachegrind.find([pdir, rp])
                    if act == "open":
                        want = os.path.normcase(os.path.abspath(str(data.get("path") or "")))
                        hit = next((x for x in found if os.path.normcase(os.path.abspath(x["path"])) == want), None)
                        if not hit:
                            raise ValueError("목록에 없는 파일입니다")
                        return self._send(200, cachegrind.summary(hit["path"]))
                    return self._send(200, {"files": found, "dir": pdir})
                except (ValueError, OSError) as e:
                    return self._send(400, {"error": str(e)})
            if u.path == "/api/ide/cc":                                             # 12-15 Claude Code 설정 {root, act, …}
                if not ide_on():
                    return self._send(403, {"error": "작업대가 꺼져 있습니다 — 메신저 설정에서 켜 주세요"})
                try:
                    if data.get("act") not in ("overview", "mcp_test", "agent_get"):
                        log("[작업대] Claude Code 설정 %s %s %s" % (data.get("act"), data.get("scope"), data.get("name") or data.get("event") or data.get("file") or ""))
                    if data.get("act") == "dnc_register":                           # 12-15 ④-1 D&C 도구를 모든 claude 세션에(사용자 범위)
                        cmd = dncmcp.command(PORT, MCP_TOKEN_FILE)
                        return self._send(200, ccconfig.mcp_add(ide_root(data.get("root")), "user", dncmcp.NAME, "stdio", cmd[0], cmd[1:]))
                    if data.get("act") == "dnc_unregister":
                        return self._send(200, ccconfig.mcp_remove(ide_root(data.get("root")), "user", dncmcp.NAME))
                    return self._send(200, ccconfig.act(ide_root(data.get("root")), data))
                except (ValueError, OSError) as e:
                    return self._send(400, {"error": str(e)})
            if u.path in ("/api/ide/httpenv", "/api/ide/oauth", "/api/ide/composer", "/api/ide/stan"):   # 12-15 .http 환경 {root, path} · OAuth2 {root, path, env, id, act} · composer 점검 {root}
                if not ide_on():
                    return self._send(403, {"error": "작업대가 꺼져 있습니다 — 메신저 설정에서 켜 주세요"})
                try:
                    if u.path == "/api/ide/stan":                                     # 12-15 4차 ③ {root, act: status·run·baseline, tool, paths, level}
                        rp = ide_root(data.get("root"))
                        act = data.get("act") or "status"
                        if act == "status":
                            return self._send(200, STAN.view(rp))
                        if act not in ("run", "baseline"):
                            return self._send(400, {"error": "모르는 act"})
                        log("[작업대] 정적 분석 %s %s %s" % (act, data.get("tool") or "", rp))
                        lv = data.get("level")
                        return self._send(200, STAN.start(rp, str(data.get("tool") or ""), data.get("paths") or [],
                                                          int(lv) if str(lv or "").isdigit() else None, act == "baseline"))
                    if u.path == "/api/ide/composer":
                        log("[작업대] composer 점검 %s" % data.get("root"))
                        return self._send(200, composerchk.check(ide_root(data.get("root"))))
                    return self._send(200, ide_http_env(data) if u.path == "/api/ide/httpenv" else ide_oauth(data))
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
            if u.path in ("/api/ide/test", "/api/ide/http"):                        # Ⓘ3 테스트 돌리기 {root, kind, targets} · 멈추기 {id, stop} · .http 요청 {method, url, headers, body}
                if not ide_on():
                    return self._send(403, {"error": "작업대가 꺼져 있습니다 — 메신저 설정에서 켜 주세요"})
                try:
                    if u.path == "/api/ide/http":
                        ck = str(data.get("root") or "")                             # 쿠키는 작업 폴더마다 따로
                        if data.get("act") == "nocookies":
                            return self._send(200, {"ok": True, "n": httpcoll.clear_cookies(ck)})
                        log("[작업대] http %s %s" % (data.get("method"), str(data.get("url")).split("?")[0][:120]))   # 물음표 뒤에는 키가 있을 수 있다
                        sv, sp, keep = data.get("save"), ide_remote(ck) if data.get("parts") or data.get("save") else None, None
                        if isinstance(sv, dict) and sv.get("path"):                 # 12-23 「>> 파일」 — 자리가 틀렸으면 보내기 전에 알린다
                            to, over = str(sv["path"]), sv.get("over") is True
                            if sp:
                                remote.resolve(sp, to)
                                keep = lambda raw: remote.save_bytes(sp, to, raw, over)     # noqa: E731
                            else:
                                base = ide_root(ck)
                                ide.resolve(base, to)
                                keep = lambda raw: ide.save_bytes(base, to, raw, over)      # noqa: E731
                        r = httpcoll.send(data.get("method"), data.get("url"), data.get("hlist") or data.get("headers") or {}, data.get("body"), data.get("parts"),
                                          (lambda p: remote.read_bytes(sp, p, httpcoll.UPLOAD_MAX)) if sp else lambda p: ide.resolve(ide_root(ck), p), data.get("timeout"),
                                          None if data.get("nojar") else httpcoll.jar(ck), not data.get("noredirect"), keep)
                        g = data.get("gql")                                         # GraphQL 은 주소가 하나라 연산 이름마다 따로 본다(이름이 없으면 안 봄)
                        if g is not None:
                            if g and not r.get("cut"):
                                r["shape"] = SHAPES.observe("GRAPHQL", str(data.get("url")).split("?")[0].rstrip("/") + "/" + re.sub(r"\W", "", str(g))[:80], r.get("status"), r.get("body"), r.get("type") or "", ".http")
                        elif not r.get("cut"):                                      # 12-15 ④-2 응답 모양 — 지난번과 달라진 것
                            r["shape"] = SHAPES.observe(data.get("method"), data.get("url"), r.get("status"), r.get("body"), r.get("type") or "", ".http")
                        return self._send(200, r)
                    if data.get("stop"):
                        tr = ide.TestRun.RUNS.get(data.get("id"))
                        if tr:
                            tr.stop()
                        return self._send(200, {"ok": True})
                    tr = ide.TestRun(ide_root(data.get("root")), str(data.get("kind") or ""), data.get("targets") or [])
                    log("[작업대] 테스트 %s %s" % (tr.kind, " ".join(tr.targets)[:120]))
                    return self._send(200, {"id": tr.id})
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
            if u.path in ("/api/ide/blame", "/api/ide/git"):                        # Ⓘ2 줄 이력 {root, path, text?, encoding, bom, eol} · git 바꾸기 {root, act, …}(확인 창 뒤)
                if not ide_on():
                    return self._send(403, {"error": "작업대가 꺼져 있습니다 — 메신저 설정에서 켜 주세요"})
                try:
                    rp = ide_root(data.get("root"))
                    if u.path == "/api/ide/blame":
                        return self._send(200, ide.git_blame(rp, data.get("path"), data.get("text"), data.get("encoding") or "utf-8",
                                                             bool(data.get("bom")), data.get("eol") or "lf"))
                    r = ide.git_act(rp, str(data.get("act") or ""), data)
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
                log("[작업대] git %s %s" % (data.get("act"), data.get("name") or data.get("ref") or data.get("path") or ""))
                return self._send(200, r)
            if u.path == "/api/ide/write":                                          # 🧰 저장 {root, path, text, mtime_ns, encoding, bom, eol, force}
                if not ide_on():
                    return self._send(403, {"error": "작업대가 꺼져 있습니다 — 메신저 설정에서 켜 주세요"})
                rs = ide_remote(data.get("root"))                                       # Ⓘ9f 원격(SSH) 폴더 — SFTP 로
                if rs:
                    try:
                        if data.get("create"):
                            r = remote.create_file(rs, data.get("path"), data.get("text") or "")
                        else:
                            r = remote.write_file(rs, data.get("path"), data.get("text"), data.get("mtime_ns"), data.get("encoding") or "utf-8",
                                                  bool(data.get("bom")), data.get("eol") or "lf", os.path.join(LOCALDATA, "ide-backup"), bool(data.get("force")))
                    except ide.Conflict as e:
                        return self._send(409, {"error": str(e), "conflict": True})
                    except ValueError as e:
                        return self._send(400, {"error": str(e)})
                    log("[작업대] 원격 저장 %s" % data.get("path"))
                    return self._send(200, r)
                if data.get("create"):                                                  # Ⓘ9 새 파일(옮기기 대상) — 있으면 거절
                    try:
                        r = ide.create_file(ide_root(data.get("root")), data.get("path"), data.get("text") or "")
                    except (ValueError, OSError) as e:
                        return self._send(400, {"error": str(e)})
                    log("[작업대] 새 파일 %s" % data.get("path"))
                    return self._send(200, r)
                try:
                    r = ide.write_file(ide_root(data.get("root")), data.get("path"), data.get("text"), data.get("mtime_ns"),
                                       data.get("encoding") or "utf-8", bool(data.get("bom")), data.get("eol") or "lf",
                                       os.path.join(LOCALDATA, "ide-backup"), bool(data.get("force")))
                except ide.Conflict as e:
                    return self._send(409, {"error": str(e), "conflict": True})
                log("[작업대] 저장 %s" % data.get("path"))
                return self._send(200, r)
            if u.path == "/api/awake":                                              # 절전 막기 {hours} · {auto}
                return self._send(200, AWAKE.configure(data))
            if u.path == "/api/rules":                                              # 규칙 제안 {id, dismiss} · {id, folder, text}
                return self._send(200, rules_action(data))
            if u.path == "/api/held":                                               # 맡아 둔 이어 말하기 {key,id} 취소 · move · jump · say · resume
                return self._send(200, hold_action(data))
            if u.path == "/api/urgent":                                             # 🔥 급건 표시 {key, on}
                return self._send(200, set_urgent(data.get("key"), bool(data.get("on"))))
            if u.path == "/api/read":                                               # 안 읽음 지우기 {key} · {all: true}
                return self._send(200, mark_read(data.get("key"), bool(data.get("all"))))
            if u.path == "/api/archive":                                            # 🗄 보관 {key, on}
                return self._send(200, set_archived(data.get("key"), bool(data.get("on"))))
            if u.path == "/api/export":                                             # 📤 내보내기 — 대화·노트 → .md(문서\D&C 내보내기)
                return self._send(200, export_action(data))
            if u.path == "/api/notes":                                              # 📝 노트 {list} · {read} · {save} · {rename} · {remove} — 토큰 있는 POST 만
                return self._send(200, NOTES.action(data))
            if u.path == "/api/saved":                                              # ☆ 저장한 말 {add:{key,mts}} · {remove:{key,mts}}
                return self._send(200, edit_saved(data))
            if u.path == "/api/react":                                              # 😀 반응 {key, mts, emoji}
                return self._send(200, toggle_react(data.get("key"), data.get("mts"), data.get("emoji")))
            if u.path == "/api/snippets":                                           # 📝 저장해 두는 답 {add} · {remove}
                return self._send(200, edit_snippets(data))
            if u.path == "/api/activity":                                           # 12-15 {op: on·off·hide·unhide·skip·unskip·forget}
                ACT.edit(data)
                return self._send(200, ACT.summary(data.get("day") if isinstance(data.get("day"), str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", data["day"]) else None))
            if u.path == "/api/todos":                                              # 12-11 {op: add·update·timer·done·del·jira}
                if data.get("op") == "jira":
                    return self._send(200, todos_jira_pull())
                gone = TODOS.edit(data)["gone"]
                return self._send(200, dict(todos_state(), gone=gone))
            if u.path == "/api/templates":                                          # 📋 지시 템플릿 {add:{title,body}} · {remove}
                return self._send(200, edit_templates(data))
            if u.path == "/api/refresh":
                BOX.wake.set()
                return self._send(200, {"ok": True})
            if u.path == "/api/setup":
                return self._send(200, save_setup(data))
            if u.path == "/api/setup-local":                                        # 메일 없이 이 PC 에서만 {workdir}
                return self._send(200, setup_local(data))
            if u.path == "/api/pick-folder":                                        # 폴더 고르기 창 {title, start} → {path} · 못 띄우면 manual
                p = localbox.pick_folder(str(data.get("title") or "작업 폴더 고르기")[:80], str(data.get("start") or ""))
                return self._send(200, {"path": p or "", "manual": p is None})
            if u.path == "/api/folder":                                             # 폴더 열기·목록에서 빼기 {act, path}
                return self._send(200, folder_action(data))
            if u.path == "/api/runner":
                return self._send(200, RUNNER.configure(data))
            if u.path == "/api/folders":                                            # {workdir, dirs} — 게이트웨이 설정에 저장
                return self._send(200, save_gateway_folders(data))
            if u.path == "/api/jira-watch":                                      # {enabled, away, 규칙…, check_now, dismiss}
                return self._send(200, RUNNER.jira.configure(data))
            if u.path == "/api/browser-login":                                      # 직접 실행 — 전용 브라우저에 로그인해 두기
                return self._send(200, RUNNER.browser_login())
        except ValueError as e:
            return self._send(400, {"error": str(e)})
        except Exception as e:
            log("요청 실패 %s — %s" % (u.path, traceback.format_exc(limit=3)))
            return self._send(500, {"error": "%s" % e})
        return self._send(404, {"error": "not found"})


def local_why():
    """「이 PC 에서 바로 시작」 을 못 하는 이유(없으면 "")."""
    cfg, src = load_cfg()
    if src == "own" and cfg.get("user"):
        return "" if cfg.get("mail_via") == "local" else "이미 메일 계정을 쓰고 있습니다"
    return RUNNER.blocked(dict(cfg, user=localbox.USER, password_enc="local"), src)


def setup_local(data):
    """메일 없이 시작 — 폴더 하나만 고르면 된다. 대화는 이 PC 폴더에 쌓이고 일은 이 PC 의 Claude Code 가 한다.
    claude 가 아직 없어도 켜 둔다(작업대는 쓸 수 있고, 설치하면 그때부터 일한다 — 그 전까지는 화면 위에 이유가 보인다)."""
    why = local_why()
    if why:
        raise ValueError(why)
    wd = str(data.get("workdir") or "").strip().strip('"')
    if not wd or not os.path.isdir(wd):
        raise ValueError("폴더가 없습니다: %s" % wd if wd else "일할 폴더를 골라 주세요")
    own = read_json(OWN_CFG) or {}
    own.update(local=True, run_workdir=os.path.abspath(wd), run_here=True, run_since=own.get("run_since") if own.get("run_here") else time.time(),
               run_id=own.get("run_id") or secrets.token_hex(8))
    own.pop("run_conflict", None)
    write_json(OWN_CFG, own)
    log("[시작] 메일 없이 이 PC 에서만 — %s" % own["run_workdir"])
    BOX.wake.set()
    RUNNER.wake.set()
    return {"ok": True, "workdir": own["run_workdir"]}


def save_setup(data):
    """다른 PC 에서 처음 열 때 넣는 메일 계정. 연결을 먼저 확인하고, 되면 비밀번호를 감춰(윈도우 DPAPI · 맥 키체인) 저장한다."""
    own = read_json(OWN_CFG) or {}
    was_local = bool(own.get("local")) and not own.get("user")
    for k in ("user", "login_user", "imap_host", "smtp_host", "send_mode", "jira_prefix"):
        if k in data:
            own[k] = str(data[k]).strip()
    # 암호 단어 — 화면은 원문을 받지 않으니(has_key_word) 비워 두면 그대로, '-' 하나면 지운다
    kw = str(data.get("key_word") or "").strip()
    if kw == "-":
        own.pop("key_word", None)
    elif kw:
        own["key_word"] = kw
    for k in ("imap_port", "smtp_port"):
        if str(data.get(k) or "").isdigit():
            own[k] = int(data[k])
    if not own.get("user") or "@" not in own["user"]:
        raise ValueError("메일 주소를 넣어 주세요")
    if own.get("key_word") and not re.fullmatch(r"[^\]\s]{1,64}", own["key_word"]):
        raise ValueError("암호 단어에는 빈칸과 ] 를 쓸 수 없습니다")
    # 어느 메일이든 표준 IMAP·SMTP — 포트로 암호화 방식을 정한다(465 는 처음부터 SSL, 그 밖은 STARTTLS)
    own["smtp_mode"] = "ssl" if int(own.get("smtp_port") or 0) == 465 else "starttls"
    own["imap_mode"] = "ssl" if int(own.get("imap_port") or 993) == 993 else "starttls"
    trial = dict(DEFAULTS, **own)
    pw = data.get("password") or ""
    if pw:
        imap_connect(trial, pw).logout()             # 틀리면 여기서 예외 — 저장하지 않는다
        own["password_enc"] = protect_secret(pw)
    elif not own.get("password_enc"):
        raise ValueError("비밀번호를 넣어 주세요")
    if was_local and own.get("run_here"):           # 이 PC 에서만 쓰다 메일을 연결했다 — 그 메일함에 전부터 있던 지시를 새 일로 알고 돌리지 않게
        own["run_since"] = time.time()
    write_json(OWN_CFG, own)
    BOX.seen.clear()
    BOX.wake.set()
    return {"ok": True}


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    request_queue_size = 64                                                          # 12-23 기본 5개는 사무실 그림을 한꺼번에 받을 때 넘쳐 한두 장이 거절됐다
    allow_reuse_address = False


def port_in_use():
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def open_window():
    url = "http://127.0.0.1:%d/" % PORT
    if IS_WIN:
        cands = [os.path.join(b, "Microsoft", "Edge", "Application", "msedge.exe")
                 for b in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")) if b]
    elif IS_MAC:                                         # 맥은 Edge 가 없으면 크롬으로 같은 앱 창을 연다
        cands = [os.path.join(r, "%s.app" % n, "Contents", "MacOS", n) for n in ("Microsoft Edge", "Google Chrome")
                 for r in ("/Applications", os.path.expanduser("~/Applications"))]
    else:
        cands = []
    exe = next((c for c in cands if os.path.isfile(c)), None)
    if exe:
        # 따로 둔 프로필이라 평소 브라우저 창과 섞이지 않고, 창 크기도 따로 기억한다
        subprocess.Popen([exe, "--app=" + url, "--user-data-dir=" + os.path.join(LOCALDATA, "edge"), "--window-size=1100,760"])
        return
    webbrowser.open(url)


def main():
    serve_only = "--serve" in sys.argv
    if port_in_use():
        if not serve_only:
            open_window()                            # 이미 떠 있다 — 창만 연다
        return 0
    srv = Server(("127.0.0.1", PORT), Handler)
    threading.Thread(target=BOX.loop, daemon=True).start()
    threading.Thread(target=hold_loop, daemon=True, name="hold").start()   # 맡아 둔 이어 말하기 — 그 대화의 일이 끝나면 보낸다
    threading.Thread(target=AWAKE.loop, daemon=True, name="awake").start()
    threading.Thread(target=ACT.loop, daemon=True, name="activity").start()
    threading.Thread(target=SESS.loop, daemon=True, name="sessfind").start()
    ide4_get().procs.begin()                                                   # 12-16 작업대 프로세스 — 꺼진 것 살피기
    threading.Thread(target=lambda: ide4_get().agents.loop(ide_on), daemon=True, name="agents").start()   # 4차 ⑦ 예약 에이전트 — 정해 둔 것이 없으면 할 일 없음
    mcp_setup()                                                                # 12-15 ④-1 D&C 도구 토큰·설정 파일
    PORTS.start()                                                              # 12-15 작업이 연 포트   # 12-15 세션 본문 색인(1분마다 늘어난 부분만)   # 12-15 창·앱 사용 시간(설정에서 켰을 때만 기록)
    gitlab.KEYS = gitlab.Keys(os.path.join(LOCALDATA, "gitlab-keys.json"), protect_secret, unprotect_secret)
    threading.Thread(target=gate_loop, daemon=True, name="gate").start()    # 다른 AI 검수 — 켜 둔 대화가 없으면 할 일 없음
    threading.Thread(target=pr_loop, daemon=True, name="pr").start()        # PR 지켜보기 — 걸어 둔 대화가 없으면 할 일 없음   # 일하는 동안 절전 막기(스레드 하나에서만 켜고 끈다)
    RUNNER.start()                                   # 꺼져 있으면 아무것도 하지 않는다(설정만 가끔 본다)
    log("D&C 메신저 시작 — http://127.0.0.1:%d/" % PORT)
    if not serve_only:
        threading.Timer(0.8, open_window).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
