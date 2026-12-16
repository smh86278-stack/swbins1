# D&C 메신저 — PC 화면 (`pc/`)

메일로 맡긴 일을 **메신저처럼** 보는 PC 앱입니다. 쓰는 법은 [GUIDE.md](GUIDE.md)(받기·처음 설정·지시·선택지·맥). 이 폴더만 있으면 돕니다 —
게이트웨이 저장소(swbins2)가 없는 PC 에서도, **윈도우·맥** 모두.

```
[윈도우]  python chat.py          또는  build.py 로 만든 DispatchChat.exe 더블클릭
[맥]      DispatchChat.command 더블클릭(처음 한 번은 우클릭 → 열기)  또는  python3 chat.py
[아이폰]  이 저장소 루트의 폰 페이지(GitHub Pages)
```

처음 열면 메일 계정을 묻고, 앱 창(Edge — 맥은 Edge 나 크롬, 없으면 기본 브라우저)으로 열립니다. 화면은 `http://127.0.0.1:8620/`.


## 메일 없이 쓰기 (2026-12-16)

처음 열면 메일 대신 **일할 폴더**만 묻습니다. 메일함 자리에 이 PC 폴더(`localbox.py` — imaplib 과 같은 모양, `LOCALDATA/localbox/*.eml`)를 쓰고,
일은 이 PC 의 Claude Code 가 합니다. 설정은 `config.json` 의 `local: true`. 메일을 나중에 연결하면(`user` 가 생기면) 메일이 우선이고 옛 대화는 같이 보입니다.
메일 없이 쓸 때는 이 화면에서만 맡길 수 있어 수정 허용 지시를 다시 확인하지 않습니다.

## 메일

- **IMAP·SMTP 가 되는 메일이면 어디든** 됩니다. 메일 주소를 넣으면 잘 알려진 곳은 서버가 저절로 채워집니다.

  | 메일 | IMAP | SMTP | 비밀번호 |
  |---|---|---|---|
  | Gmail | imap.gmail.com 993 | smtp.gmail.com 587 | 앱 비밀번호(2단계 인증 필요) |
  | 네이버 | imap.naver.com 993 | smtp.naver.com 587 | 메일 설정에서 IMAP/SMTP 켜기 |
  | 다음·카카오 | imap.daum.net 993 | smtp.daum.net 465 | 메일 설정에서 IMAP 켜기 |
  | iCloud | imap.mail.me.com 993 | smtp.mail.me.com 587 | 앱 암호 |
  | 회사 메일 | 회사 안내대로 | 회사 안내대로 | 평소 비밀번호 |

  Outlook.com(개인)은 마이크로소프트가 비밀번호 로그인(IMAP 기본 인증)을 막아 지금은 안 됩니다.
- 앱은 지시를 **내 주소로 나에게** 보내고 그 메일함을 읽습니다. 실제로 일을 하는 건 게이트웨이 PC 의 메일 게이트웨이라,
  **게이트웨이가 그 메일함을 읽어야** 지시가 실행됩니다(지금: 회사 메일 · 게이트웨이 설정의 Gmail).
  회사 밖 메일은 설정의 **암호 단어**를 게이트웨이 `keyed_senders` 와 같게 넣으면 본문 마지막 줄에 `[k:단어]` 로 붙여 보냅니다(화면에는 안 보임).
- 비밀번호는 윈도우는 DPAPI(그 PC 사용자만 풀 수 있음), 맥은 키체인에 둡니다.
- 설정·로그: 윈도우 `%APPDATA%\DispatchChat\config.json` · `%LOCALAPPDATA%\DispatchChat\chat.log`,
  맥 `~/Library/Application Support/DispatchChat/`.

## 이 PC 에서 직접 실행 (게이트웨이 없이, 기본 꺼짐)

게이트웨이 PC 가 없어도 **메신저를 설치한 PC 가 직접 일하게** 할 수 있습니다. ⚙ 설정 아래 「이 PC 에서 직접 실행」 스위치를 켜면
메신저가 내 메일함에 온 지시(`#c` 읽기 · `#cw` 수정 허용 — 게이트웨이와 같은 형식)를 이 PC 의 Claude Code(`claude -p`)로 실행하고,
답을 **같은 메일함에** 넣습니다(IMAP 으로 받은편지함에 써 넣기). 답은 게이트웨이 회신과 같은 제목·머리글(`X-Dispatch-*`)·대화 번호 `[T12]`·선택지
형식이라 이 화면·폰 페이지가 그대로 보여 줍니다. 코드는 `chat_runner.py`(파이썬만 — 윈도우·맥).

- **필요한 것**: 이 PC 에 Claude Code 설치 + 한 번 로그인(터미널에서 `claude`). `claude` 를 못 찾으면 스위치 옆에 안내만 나오고 켜지지 않습니다.
- **안전**
  - 지시는 **이 계정 자신의 주소에서 온 것만** 받습니다. 설정에 **암호 단어**가 있으면 제목 끝·본문 줄 `[k:단어]` 가 맞는 것만(권장 — 내 주소를 사칭한 메일 막기).
    서버가 붙인 발신 인증(Authentication-Results)이 실패한 메일도 버립니다.
  - **스위치를 켠 시각 이후에** 메일함에 들어온 지시만. 처리한 메일은 앱 데이터 폴더의 `runner/state.json` 에 적어 두 번 실행하지 않습니다.
  - **게이트웨이 PC 에서는 켜지지 않습니다** — 게이트웨이 계정을 쓰는 중이거나 게이트웨이 인박스·저장소(`mail-gateway.py`)가 보이면 스위치가 막히고 이유가 뜹니다.
    켠 뒤에 메일함에 다른 실행기(게이트웨이)의 회신이 보이면 스스로 끄고 화면 위에 알립니다. 게이트웨이가 읽는 계정이면 켜지 마세요.
  - 수정 허용(`#cw`) 새 지시는 실행 전에 확인을 한 번 묻습니다(60분 안에 답이 없으면 취소). 읽기 지시는 읽기 도구만 씁니다.
  - 끄면 하던 일·기다리던 일도 그 자리에서 멈춥니다(회신 없음). claude 는 자식 프로세스까지 한 묶음으로 끊습니다(윈도우 작업 개체 · 맥 프로세스 그룹).
- **되는 것**: 이어서 하기(같은 대화 → `claude --resume`), 선택지 번호 답(`1,3`), 멈춤(대기 중·실행 중 모두, 지시보다 먼저 온 멈춤도), 수정 허용 확인,
  폰·메일 앱 지시에 접수 신호(ack — 폰 페이지의 '1' 이 지워짐), 3분 넘게 걸리면 진행 메일 1통(`X-Dispatch-Kind: progress` — 폰·화면엔 회색 한 줄, 답으로 안 셈.
  설정 파일 `progress_after_min`, 0 이면 끔 — 게이트웨이와 같은 규칙), 진행 카드(작업 파일 + `~/.claude/projects` 세션 기록), 폰이 보낸 사진(`--add-dir`), 제한 시간 15분,
  질문 답 기한(선택지로 물은 뒤 24시간 답이 없으면 질문을 닫는 알림 1통 — `X-Dispatch-Kind: closed`, '답할 것' 에서 빠짐. 늦게 답해도 이어짐.
  설정 파일 `ask_ttl_hours`, 0 이면 끔 — 게이트웨이 `expire_asks` 와 같은 규칙),
  하루 비용 한도(⚙ 칸 · 설정 `daily_cost_usd`, 0 이면 없음 — 오늘 작업들의 cost_usd 합이 닿으면 새 지시·다시 실행은 실행하지 않고 이유만 회신,
  '멈춤' 은 막지 않음. Jira 새 티켓 감시도 이 한도·게이트웨이로 넣을 땐 게이트웨이 `daily_cost_usd` 를 보고 넣지 않음),
  작업 하나 상한(설정 파일 `job_cost_usd`·`job_max_turns`, 0 이면 없음 — `claude -p --max-budget-usd`·`--max-turns`. 도는 중인 작업을 끊고
  "상한에 닿아 멈췄습니다 — '계속' 이라고 답하면 이어서" 를 회신, 세션은 남음. 비용은 턴이 끝날 때 보므로 조금 넘겨 멈춘다),
  브라우저 안전장치(`browser-guard.js`, PreToolUse 훅 — 브라우저 도구가 붙는 작업에만 `--settings` 로. 보내기·삭제·결제·제출·승인·저장 단추,
  입력 후 제출·Enter, 클릭·전송 스크립트는 사람이 '진행해도 됩니다' 라고 답하기 전엔 막는다. 허락 하나는 동작 하나에만. node 로 돈다).
- **작업 폴더**: 기본 작업 폴더 하나(설정에서 고름) + `키=폴더` 목록(지시에 `@키`). 다른 PC 의 게이트웨이 폴더 키(@hub 등)는 여기 목록에 있어야 통합니다.
- **폰에서**: 폰 페이지·폰 메일 앱이 **같은 계정에서 자기 자신에게** 보내야 받습니다(예: 메신저 계정이 Gmail 이면 폰 페이지도 그 Gmail 로 '나에게').
- **전용 브라우저(설정 스위치, 기본 꺼짐)**: 켜면 수정 허용(`#cw`) 새 지시에 `mcp__browser` 를 허용하고 `--mcp-config` 로
  Playwright MCP(`npx @playwright/mcp@0.0.83`, 워커와 같은 판·같은 이름)를 붙입니다. 윈도우는 `cmd /c npx`.
  프로필은 상태 폴더의 `runner/browser/profile` — 설정의 **로그인 창 열기**로 그 프로필 Chrome(없으면 윈도우 Edge)을 `127.0.0.1:9333` 디버깅 포트로 열어
  한 번 로그인해 둡니다(게이트웨이 `browser-login.bat`). 그 창이 떠 있으면 지시는 새로 띄우지 않고 거기 붙습니다(`--cdp-endpoint`).
  켤 때 npx·Chrome 이 없으면 막힙니다. 읽기 지시·Jira 지시에는 붙지 않습니다.
- **Jira 처리(설정 스위치, 기본 꺼짐)**: 켜면 수정 허용으로 보낸 `/jira 키`(`#cw /jira 키`)를 게이트웨이 jira-mail 과 같은 도구
  (`mcp__jira__jira_get_issue`·`_search`·`_get_transitions` + 읽기·고치기·Bash)와 거부 목록(curl·wget·ssh 등 밖으로 내보내는 명령, `rtk` 붙은 것까지)으로 돌립니다.
  Jira 주소는 회사 값 `jira_url`(company.json)이 있으면 미리 채워집니다.
  토큰을 넣으면 `uvx mcp-atlassian@0.23.1` 을 그 주소(`JIRA_URL`)·토큰(`JIRA_PERSONAL_TOKEN`)으로 붙이고(토큰은 메일 비밀번호처럼 DPAPI·키체인,
  MCP 설정 파일은 작업이 끝나면 지움, 회사 TLS 검사 장비가 있어도 받게 `UV_SYSTEM_CERTS`), 비우면 이 PC 의 Claude Code 에 이미 있는 `jira` MCP 를 씁니다.
  처음 열리는 Jira 도구는 읽기(조회·검색·상태 목록)뿐이고, 댓글·필드·상태 바꾸기는 막혔을 때 메신저의 **🔓 허용**을 골라야 그 대화에서만 열립니다.
  작업 폴더(기본, 또는 Jira 작업 폴더)나 `~/.claude` 에 설정의 **Jira 스킬**(기본 `jira`) 스킬·명령이 있으면 `/<스킬> 키` 로, 없으면 이슈를 읽고 방향을 묻는 지시로 풀어서 넘깁니다
  (플러그인 스킬은 찾지 못합니다). 스킬이 다음 스킬로 이어 가고 하위 에이전트를 쓸 수 있게 `Skill`·`Agent` 도 허용합니다.
  **curl·ssh 허용**을 켜면 거부 목록을 빼고 돌립니다 — 스킬이 curl 로 Jira REST 를 부를 때. 예: bo-workspace 는 Jira 작업 폴더 = bo-workspace,
  Jira 스킬 = `task-input`(티켓을 `.claude/claude.env` 의 `JIRA_PAT` 로 REST 조회), curl·ssh 허용 켬, 토큰 칸은 비움.
- **회신 사본(⚙ 칸, 기본 비움)**: 설정 `run_copy_to` 에 주소(iCloud·Gmail 등)를 넣으면 폰·메일 앱에서 온 지시(`client` 가 chat 이 아닌 것)의
  회신과 수정 허용 확인 대기를 그 주소로 SMTP 한 통씩(`X-Dispatch-Kind: copy`) 보냅니다. 결과 전문은 싣지 않고 끝남·실패·질문 수만 —
  `run_copy_detail` 이면 앞 5줄 요약(메일 주소·긴 숫자 가림, 게이트웨이 `company_phone_detail: summary` 와 같은 규칙). 사본 주소에서 답장하면
  실행되지 않습니다(내 주소의 지시만). 보내는 방법이 append 이거나 SMTP 서버가 없으면 보내지 않고 ⚙ 에 이유. 실패해도 다시 보내지 않습니다.
- **빠진 것(게이트웨이·워커 대비)**: 다른 주소의 암호 단어 발신자(`keyed_senders`)·Gmail 따로 읽기·스팸함 보기 · 작업 일시정지 깃발·알림 큐 · 회신 자체를 SMTP 로 보내기(늘 메일함에 써 넣기).
- 상태 파일: 윈도우 `%LOCALAPPDATA%\DispatchChat\runner\`, 맥 `~/Library/Application Support/DispatchChat/runner/`. 대화 규칙은 이 폴더의 `chat-protocol.md`(exe 에 같이 묶임).

## Jira 새 티켓 감시 · 자리비움 (설정 스위치, 기본 꺼짐)

⚙ 설정 아래 「Jira 새 티켓 감시」를 켜면 1분마다 **내게 배정된 새 Jira 티켓**을 봅니다(`jira_watch.py`, 옛 `jira-mail` 폴러를 옮겨 옴).
대화 목록 위에 **🏃 자리비움** 단추가 생깁니다.

- **자리비움 켜짐** → 새 티켓마다 `/jira 키` 작업을 넣어 자동으로 처리합니다(한 번에 최대 3건). 게이트웨이 PC 면 그 `inbox/jobs` 에
  옛 폴러와 같은 작업 파일을 쓰고(실행은 워커, 회신은 게이트웨이), 아니면 이 PC 에서 직접 실행 큐에 넣습니다(직접 실행이 켜져 있어야 함).
- **자리비움 꺼짐** → 실행하지도 묻지도 않고 '처리됨'으로만 적고, 단추 아래에 '새 티켓 N건 — 직접 처리' 를 작게 띄웁니다
  (나중에 켰을 때 몰려 돌지 않게).
- 처음 켤 때 지금 있는 티켓은 **본 것으로만** 적습니다. 옛 폴러의 `processed.json`·`away.flag` 가 보이면 가져옵니다 —
  **옛 폴러(허브 `svc_jira_mail`)는 먼저 끄세요**, 둘 다 돌면 같은 티켓이 두 번 처리됩니다.
- Jira 주소·토큰·작업 폴더·스킬은 위 「Jira 처리」 칸을 같이 씁니다(토큰이 비면 환경변수 `JIRA_TOKEN`). 제외 규칙(발생환경 계정 · 연결 이슈 제목, 정규식)은
  회사마다 다르니 `company.json` 의 `jira_watch_exclude_account`·`jira_watch_exclude_linked` 로 미리 채웁니다(코드 기본값은 비어 있음).
- 자리비움을 켜고 끈 것·넣은 작업은 메신저 로그의 `[Jira 감시]` 줄에 남습니다. 상태는 `runner/jira-watch.json`.

## 진행 상황(실시간)

게이트웨이 PC 에서 돌리거나 **이 PC 에서 직접 실행**을 켜면, **일하는 중인 대화**에 Claude 가 지금 무엇을 하는지(쓰는 도구·중간 말·할 일 목록)가 2초마다 카드로 올라옵니다.
워커가 만든 작업(`inbox/jobs/*.json`)과 Claude Code 가 스스로 남기는 세션 기록(`~/.claude/projects/<작업 폴더>/*.jsonl`)을 읽기만 합니다 —
게이트웨이·워커는 고칠 것이 없습니다.

- 게이트웨이 인박스: `--inbox <폴더>` → `DISPATCH_INBOX` → (윈도우) `C:\swbins2\inbox` 가 있으면 그것. 셋 다 없으면 진행 카드만 빠지고 나머지는 그대로 돕니다.
- 단계를 누르면 **자세히** — 도구에 넘긴 전체 입력(명령 전문, 고친 내용은 -/+ 줄)과 결과 출력(2,000자까지)이 그 자리에 펼쳐집니다. 펼쳐 둔 건 갱신돼도 유지됩니다.
- 다른 PC 에서는 진행 기록이 없으니 '작업 중' 표시만 보입니다.

## 펫 × Claude Code 토큰 사용량

이 PC 에서 Claude Code 를 쓰면 왼쪽 아래 인형 펫이 **사용량을 따라 컨디션**이 바뀌고(바쁨 = 땀방울·빠르게), **내 답을 기다리는 세션이 있으면 강아지 옆에 ✋ 표**가 붙고(옛 동료 펫은 2026-11-17 없앰) 막 기다리기 시작하면 강아지가
「〈폴더〉 기다려요」 하고 알려 줍니다(✋ 를 누르면 폴더 이름·세션 토큰, 여럿이면 ✋2).
→ **2026-12-02 떠 있는 펫은 없애고 🏢 「사무실」(office.js)로 바꿨습니다.** 위 펫 설명은 옛 기록입니다.

- 숫자: 이 PC 에 D&C 허브가 있으면 허브 값을, 없으면 메신저가 **이 PC 의 Claude Code 기록을 직접 읽기만** 합니다(`tokenlocal.py` —
  `~/.claude/sessions`(켜진 세션)·`~/.claude/projects/**/*.jsonl` 중 최근 1시간 안에 바뀐 것과 켜진 세션 것, 늘어난 부분만, 뒤쪽 스레드에서).
  허브 없이는 한도 설정이 없어 지침·탈진은 나오지 않습니다.
- 화면으로는 폴더 이름·작업 중인지·토큰 수만 갑니다 — 전체 경로·대화 내용은 내보내지 않습니다. 기록이 없으면 조용히 꺼집니다.
- 미리 보기: 주소 끝에 `?tok=busy`(또는 `tired`·`spent`) · `?buddies=demo`.

## 회사마다 세팅

- 설정 화면(⚙)에서 메일 서버·Jira 접두어·암호 단어를 넣으면 됩니다 — 어느 회사든.
- 회사 값을 처음부터 채워 두려면 `company.example.json` 을 `company.json` 으로 복사해 채웁니다(설정 화면 기본값 + 메일 주소 프리셋).
  `build.py` 가 있으면 exe 에 같이 묶습니다. 공개 저장소에는 커밋하지 않습니다(`.gitignore`).
- **같은 코드가 두 곳에 있습니다** — 여기(swbins1/pc, 모든 회사용)와 회사 저장소 swbins2 의 `tools/dispatch-chat`(우리 회사 `company.json` 포함).
  차이는 `company.json` 뿐이어야 합니다. 한쪽을 고치면 다른 쪽에도 복사하고 `diff` 로 확인합니다:
  `diff -rq --exclude=company.json --exclude=dist --exclude=build --exclude=__pycache__ C:/swbins1/pc C:/swbins2/tools/dispatch-chat`

## 그 밖

- 화면은 127.0.0.1 에만 열리고, 보내기 같은 요청은 띄울 때마다 새로 만드는 토큰이 있어야 합니다.
- 포트가 겹치면 `DISPATCH_CHAT_PORT` 환경변수로 바꿉니다(이미 같은 포트에 메신저가 떠 있으면 새로 띄우지 않고 창만 엽니다).
- 대화 규칙(선택지·멈춤)은 게이트웨이 쪽 `chat-protocol.md`. 이 PC 에서 직접 실행할 땐 이 폴더의 사본(회사 값 없음)을 씁니다.

## 만들기 · 확인

```
python build.py                 → 윈도우 dist\DispatchChat.exe · 맥 dist/DispatchChat.app   (pip install pyinstaller, dist·build 는 git 제외)
python -m unittest test_chat test_chat_runner
                                → 진행 상황 풀기·세션 기록 찾기 · 이 PC 에서 직접 실행(가짜 메일함·가짜 claude — 진짜 메일 서버 없이)
python -m unittest test_chat_pet_tokens
                                → 펫 × 토큰 사용량(허브 값 거르기 · 허브 없을 때 가짜 Claude Code 기록 읽기 · pettok.js 판정, node 있으면)
```
