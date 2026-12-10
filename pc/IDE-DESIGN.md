# D&C 작업대 (IDE) 설계 — 2026-12-01

목표: 오르카처럼 **대화·터미널·파일·변경을 한 화면에서** — 메일로 맡기는 지금 흐름은 그대로 두고, PC 앞에 있을 때 쓰는 「작업대」를 더한다.
원칙: 무료 · 남의 코드 복사 금지(기능·아이디어만, 라이브러리는 MIT 만) · 디자인은 「책등」 변수 그대로 · 화면 이름 「작업대」.

## 1. 지금 구조와 빈 곳

| 있는 것 | 위치 |
|---|---|
| 메신저 서버(파이썬 http.server, 127.0.0.1:8620, 토큰 X-Token, Host 검사) | `chat.py` |
| 대화 화면(2,600줄 한 파일) | `ui.html` |
| 작업 실행(claude -p, 세션 id·--resume) · 진행 카드(세션 jsonl 읽기) | `chat_runner.py` · `chat.py parse_progress` |
| 따로 해 보기 worktree · diff · 줄 코멘트 · 되돌리기 스냅샷 | `dnc_extra.py` · `checkpoint.py` |
| D&C 창(Electron 41, 왼쪽 아이콘 줄 + 탭마다 WebContentsView) | `tools/macro-hub/shell/main.js` |

**없는 것**: 진짜 터미널(PTY) · 파일 트리·편집기 · 여러 세션을 나란히 · 폴더/작업 중심 왼쪽 목록.
(11-30 후보 정리 때 「PTY 전제」라 뺐던 부분이 이번 일.)

## 2. 큰 결정(추천안)

1. **어디에 붙이나 → 메신저 서버(8620)에 `/ide` 새 페이지.**
   브라우저·D&C 창·`DispatchChat.exe` 어디서나 같은 화면. D&C 창에는 아이콘 줄에 「🧰 작업대」 탭 하나만 더한다.
   (대안: Electron 쪽 node-pty — D&C 창에서만 되고 exe·맥판엔 없음, 네이티브 모듈 빌드 부담 → 안 씀)
   `ui.html` 은 이미 커서 **새 파일 `ide.html`** 로 따로 만든다. 대화 기능은 `ui.html` 의 것을 iframe/링크로 재사용.
2. **터미널 → 서버가 PTY 를 열고 화면은 xterm.js(MIT).**
   윈도 `pywinpty`(MIT, ConPTY) · 맥 표준 `pty`. 주고받기는 **표준 라이브러리로 쓴 작은 WebSocket**(새 의존성 없이, 80줄 안팎) — 안 되면 SSE+POST 로 떨어진다.
3. **편집기 → Monaco(MIT, VS Code 와 같은 편집기).** 오프라인으로 돌게 파일을 같이 싣는다(exe 약 +8~10MB).
   (대안 CodeMirror 6 — 가볍지만 묶는 빌드가 필요하고 VS Code 느낌이 덜함)
4. **배포판(swbins1 pc·키트)에도 같은 코드, 설정 「작업대」 기본 꺼짐.** 이 PC 는 켬.

## 3. 화면 배치

```
┌아이콘줄┬──────────── 위: 폴더 · 브랜치 · 한도 ────────────┬───────────┐
│ 🧰     │ 왼쪽 목록        │ 가운데 탭(나눠 보기 가능)      │ 오른쪽     │
│        │ ─ 폴더(@키)      │ [대화 T61] [터미널 1] [a.py]  │ 파일 트리  │
│        │   └ 작업(worktree│                                │ 찾기(이름/ │
│        │      ·브랜치·상태)│                                │  내용)     │
│        │ ─ 돌고 있는 세션 │ ── 아래: 터미널 패널(접기) ──  │ 바뀐 파일  │
└────────┴──────────────────┴────────────────────────────────┴───────────┘
 아래 상태 줄: 세션 n · 한도 % · 절전 막기 · 대기열
```

- 가운데 탭 종류: **대화**(기존 대화 화면) · **터미널** · **파일**(Monaco) · **diff**(기존 diff+줄 코멘트 재사용).
- 왼쪽 「작업」 = 따로 해 보기 worktree + 일반 폴더. 누르면 그 폴더로 터미널·파일 트리가 맞춰진다.
- 「대화 → 터미널로 이어 하기」: 그 대화의 세션을 `claude --resume <id>` 로 터미널에서 연다(지금 답장 꼬리의 「PC에서 이어서」 줄을 버튼으로).
- 「새 작업」: 폴더 고르기 → (선택) worktree 만들기 → 터미널에서 `claude` 실행.

## 4. 서버 API (모두 X-Token · Host 검사 · 작업대 켜짐일 때만)

| API | 하는 일 | 막는 것 |
|---|---|---|
| `GET /api/fs/list?root=&path=` | 폴더 한 단계(이름·크기·바뀜·git 상태) | **root 는 설정의 작업 폴더·worktree 만**, `..`·링크 밖 금지, `.git` 숨김 |
| `GET /api/fs/read` | 파일 내용(2MB 까지, 이진은 거절) | 위와 같음 |
| `POST /api/fs/write` | 저장 — 읽을 때 받은 mtime 과 다르면 「다른 곳에서 바뀜」 거절 | 위와 같음, 저장 전 되돌리기 스냅샷 |
| `GET /api/fs/find?q=&mode=name|text` | 이름 찾기 · 내용 찾기(rg 있으면 rg, 없으면 파이썬, 200건) | 위와 같음 |
| `WS /ws/term?id=` · `POST /api/term` {open, cwd, cmd, cols, rows} · {resize} · {close} | 터미널 열기·크기·닫기 | **cwd 도 작업 폴더 안만**, 한 번에 8개까지, 창 닫혀도 30분 살려 두고 다시 붙기 |
| `GET /api/term` | 열린 터미널 목록(폴더·명령·살아 있나) | |

## 5. 보안 (가장 중요)

터미널은 「이 PC 에서 아무 명령이나 실행」이다. 그래서:
- 서버는 지금처럼 **127.0.0.1 만** — 바꾸지 않는다. 폰 페이지·메일 지시로는 작업대 API 에 닿을 길이 없다(폰은 메일만 씀).
- WebSocket 도 **Host·Origin(127.0.0.1:8620 만)·토큰** 셋 다 확인. 토큰은 지금처럼 서버가 켤 때마다 새로 만들어 화면에만 심는다.
- 배포판 기본 꺼짐 · 켜는 건 설정 화면에서만(파일 직접 고치기 말고).
- 파일 API 는 작업 폴더 밖을 못 보게 경로를 실제 경로(realpath)로 풀어 검사.
- 위험 명령 가드(danger-guard)는 claude 가 쓰는 도구에만 걸린다 — 사람이 직접 친 터미널 명령은 막지 않는다(일반 터미널과 같음). 화면에 그렇게 적어 둔다.

## 6. 단계

| 단계 | 내용 | 끝났다고 보는 기준 |
|---|---|---|
| **1 틀 + 파일 보기** | `ide.html` · D&C 창 「🧰 작업대」 · 왼쪽 폴더 목록 · 오른쪽 파일 트리(git 상태 색) · 파일 탭(Monaco 읽기 전용) · 설정 켜기 | 이 PC 작업 폴더를 열어 파일을 볼 수 있다, 폴더 밖 경로는 거절(시험) |
| **2 터미널** (12-01 끝) | pywinpty + WebSocket + xterm.js · 터미널 탭 여러 개 · 아래 패널 · 「claude 열기」 · 「대화 → 터미널로 이어 하기」 | 터미널에서 `claude` 가 돌고, 창을 닫았다 열어도 다시 붙는다 · exe 에서도 됨 |
| **3 편집·찾기** (12-01 끝) | 저장(mtime 충돌 검사·스냅샷) · 이름/내용 찾기 · 바뀐 파일 목록 → diff 탭(줄 코멘트 재사용) | 고쳐 저장 → diff 에 보임 → 코멘트로 「고쳐 줘」 |
| **4 작업 중심** (12-01 끝) | 왼쪽 「작업」(worktree·브랜치·세션 상태) · 새 작업(worktree+터미널+claude) · 커밋·push 단추(확인 창) · 나눠 보기 | 작업 둘을 나란히 돌리고 각자 합치기/버리기 |
| **5 다듬기** (12-01 끝 — 상태 줄 한도는 허브에 한도를 정했을 때만, 맥판은 코드 검토만) | 상태 줄(세션·한도·절전·대기열) · 단축키(Ctrl+P 파일, Ctrl+` 터미널) · 맥판 확인 · 도움말 | |

| **Ⓘ1 PhpStorm·VS Code 결** (12-10 끝) | 명령 찾기(Ctrl+Shift+P·F1, 「>」·「:줄」) · 최근 파일(Ctrl+E, Ctrl+P 빈칸) · 뒤로/앞으로(Alt+←→) · 모두 저장(Ctrl+K S) · 쓰는 곳·이름 바꾸기(여러 파일 → 탭으로)·구조(오른쪽 「구조」, Ctrl+Shift+O)·코드 정리·빠른 고치기(LSP) · 오른쪽 「문제」 · 폴더에서 바꾸기(대소문자·낱말·정규식 `/api/ide/find` case·word·re, 파일 체크) · TODO 모아 보기 · 북마크(Ctrl+Alt+K·F11, Shift+F11) | pyright·intelephense 로 시험(scratchpad 로컬 설치) |
| **Ⓘ2 git** (12-10 끝) | 줄 끝 마지막 커밋(늘)·줄마다 blame(Ctrl+Alt+B, 저장 전 글도 `--contents`) · 로그 탭(Alt+9, 그래프·모든 브랜치·거르기·더 보기) → 커밋 → 파일 → 지난 판 diff(읽기 전용, 「이 판으로 되돌리기」) · 파일 이력 · 브랜치 바꾸기·새로(Ctrl+Shift+`, 위 「⎇」) · stash 넣기·꺼내기·지우기 · 충돌 CodeLens(내 것·들어온 것·둘 다, 색) → 저장 때 git add 물음 · 로컬 기록(ide-backup 이름에 경로 열쇠 8자). API: GET log·commit·at·refs·history·histread, POST blame·git{act} | Monaco 0.58 은 injected text(before/after content)를 그리지 않음 → `.bzN::after{content}` CSS 규칙으로 |
| **Ⓘ3 실행** (12-10 끝) | 실행 구성(위 「▶」, Shift+F10·Ctrl+F5 마지막 · Alt+Shift+F10 고르기·만들기·지우기 · Ctrl+Shift+F10 지금 파일 — 테스트 파일이면 테스트), 폴더마다 localStorage `runs:경로`, 추천은 package.json·composer.json scripts(`/api/ide/runhints`), 돌리기 전에 저장, 터미널 종류 `run`(셸 + 화면이 명령 입력, 같은 이름이면 ^C 후 다시) · 터미널 출력의 파일:줄(파이썬 File "…", line N · a.php on line N · a.ts(N,M) · a.js:N) 누르면 그 줄 · 테스트 탭(unittest·pytest·phpunit, POST `/api/ide/test` → 따로 프로세스 15분까지·JUnit XML/`unittest -v` 글 → 나무, 실패 먼저·두 번 누르면 그 줄·「실패만 다시」·멈추기) · .http/.rest(`###` 나눔·`@이름 = 값`→`{{이름}}`, 요청 위 「▶ 보내기」·Ctrl+Alt+R → POST `/api/ide/http` urllib 30초·2MB → 「⇠ 응답」 읽기 전용 탭, JSON 이면 정리) · 마크다운 미리 보기(Ctrl+Shift+V, vendor/marked 18.4.1 MIT, sandbox iframe·스크립트 X, 고치면 따라 바뀜) · 그림 파일은 그림으로(`/api/ide/raw`, 20MB) | marked UMD 는 Monaco 의 AMD `define` 이 있으면 전역에 안 붙음 → 읽는 동안 define 을 가림 · 다시 붙을 때 지난 출력의 단말 속성 물음에 xterm 이 답한 `[?1;2c` 가 셸로 새던 것 막음(재접속 1.5초) · unittest 글은 CRLF |
| **Ⓘ4 디버거·DB·설정** (12-10 끝) | 파이썬 디버거(debugpy, 없으면 「pip install --user debugpy」 터미널로 묻고 설치): 터미널에서 `python -m debugpy --listen 127.0.0.1:포트 --wait-for-client 파일`(출력·입력 그대로, 같은 파일이면 그 터미널 다시) ↔ `dap.py`(이 서버가 나눠 준 포트에만 TCP, `/ws/dap`) ↔ 화면 DAP. 중단점(줄 번호 옆·Ctrl+F8·F9, 오른쪽 클릭 조건, 고쳐도 따라감, 못 거는 줄은 빈 점) · 오른쪽 「디버그」(Alt+5: ▶ 계속·⤼·↘·↗·⏸·■, 예외에서 멈추기, 호출 스택·변수 나무·지켜보기·평가·중단점 목록) · 멈춘 줄 표시 · 멈춘 동안 마우스 올리면 값 · 키 PhpStorm(Shift+F9 시작, F9 계속, F8·F7·Shift+F8, Ctrl+F2)·VS Code(F5, F10·F11·Shift+F11, Shift+F5) 둘 다. DB 보기(`/api/ide/db`): 트리에서 .db·.sqlite → 표·열·SQL(Ctrl+Enter, 고른 부분만)·1000줄 표·CSV 복사, 읽기 전용 기본(SQLite mode=ro · MySQL READ ONLY 트랜잭션), 「쓰기 허용」+확인 · MySQL 은 pymysql 있으면(명령 찾기 「DB — MySQL 연결」, 암호는 저장 안 함). 설정 탭(Ctrl+Alt+S·Ctrl+,: 글꼴·크기·줄 높이·줄 바꿈·미니맵·공백·위에 붙는 함수·괄호 색·저장 때 정리) + `.editorconfig`(read_file 이 `ec` 로, 가까운 것 우선·root=true) → 들여쓰기·저장 때 줄 끝 공백·마지막 줄바꿈 | PHP Xdebug 는 아직(확장 설치 필요) · 시험은 debugpy 를 scratchpad 에 `pip --target` 하고 PYTHONPATH 로 시험 서버에만 |
| Ⓘ5 (남음) | AI — 고른 부분 → claude 고쳐 줘 · 오류 밑줄 → 고쳐 줘 · 커밋 메시지 제안 · (Xdebug) | |

각 단계마다: 세 벌(swbins2·swbins1 pc·키트) 맞추기 · 시험 · exe 빌드. 새 .py 는 `pack.py` MAC_FILES 에도.

## 7. 넣을 것 (라이브러리 — 모두 MIT, 화면은 로컬 파일로)

- `vendor/xterm/` — xterm.js + fit 애드온
- `vendor/monaco/` — monaco-editor `min/vs`
- 파이썬: `pywinpty`(윈도만, 허브 venv·PyInstaller 빌드에 포함 — 빌드 스크립트에 hidden import·DLL 확인)

## 8. 사용자 결정 (2026-12-01 확정)

1. 붙일 곳: **메신저 서버 `/ide`** — 브라우저·exe·D&C 창 모두
2. 편집기: **Monaco**(exe +8~10MB 감수)
3. 배포판: **swbins1 pc·키트에도 넣고 기본 꺼짐**
4. 순서: **1단계부터 차례로**
