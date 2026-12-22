#!/usr/bin/env node
'use strict';
/* 명령 안전장치 — claude -p 의 PreToolUse 훅(matcher Bash). Bash 가 'Bash(git log:*)' 처럼 정해진 명령만 허용된 작업
 * (읽기 지시)에만 붙인다(워커 inbox-worker.ps1 · 메신저 chat_runner.py). Bash 전체가 열린 쓰기 지시엔 붙이지 않는다.
 *
 * 왜: 허용 규칙은 명령 앞부분만 본다. 'git log -1 --format=… --output=.git/config' 로 설정 파일을 쓰고
 * 'git status' 로 fsmonitor 명령을 돌리게 하면 읽기 지시에서 아무 명령이나 실행됐다(2026-10-19 보안 점검, 임시 저장소에서 실측).
 * 막는 것: 명령 잇기·돌려쓰기(; & | ` $( ) > < 줄바꿈), git 의 파일 쓰기·외부 명령·설정 바꾸기 옵션(--output -o --ext-diff
 * --textconv -c --config-env --exec-path --git-dir --work-tree -C --no-index --upload-pack …)과 core.·fsmonitor·alias. 같은 설정 이름.
 * 오류가 나면 막는다(fail-closed) — 이 훅이 죽어서 통과되는 일이 없게. Node 만 쓴다(브라우저 도구와 같은 이유).
 *
 * 읽기 도구(matcher Read|Glob|Grep)에도 붙는다(2026-10-28, 10-19 점검의 남은 낮은 항목): Read 는 경로 제한이 없어
 * 작업 폴더 밖의 비밀(메일 암호 설정·.keys·SSH 키·브라우저 로그인 DB 등)을 읽어 답장에 실을 수 있었다.
 * 보통 파일 읽기는 그대로 두고, 비밀 자리와 홈·드라이브 맨 위 통째 검색만 막는다.
 *
 * 인자로 허용 목록 파일(JSON 배열 — "git log", "git -C my-repo" 같은 명령 앞부분)을 주면
 * 그 목록에 있는 조회 명령만 통과시킨다(2026-12-22, Jira 자리비움 작업). --allowedTools 만으로는 상한이 안 된다 — 작업 폴더의
 * settings.local.json 허용 목록과 스킬의 allowed-tools 가 거기에 더해진다. 훅의 거부는 그 둘보다 앞선다.
 *
 * 인자가 'tools:<base64 JSON 배열>' 이면 그 작업의 허용 도구 목록이다(2026-12-22, 읽기 지시) — 같은 까닭으로 목록에 없는 명령·쓰기 도구·
 * MCP 를 막는다. 재 보니 작업 폴더 설정의 curl 로 밖에 보내기, 비밀 파일 cat, 파일 만들기, PowerShell 이 읽기 지시에서 됐다.
 * 막힌 명령을 사람이 「허용하고 이어서 하기」 로 열면 그 명령이 목록에 들어 있어 통과한다. */

const CHAIN = /[;&|`<>\r\n]|\$\(/;
const GIT_OPT = /(^|\s)(--output|-o|--ext-diff|--textconv|-c|--config-env|--exec-path|--git-dir|--work-tree|-C|--no-index|--upload-pack|--receive-pack|--exec|--super-prefix|--namespace)(=|\s|$)/i;
const GIT_WORD = /\b(core\.|fsmonitor|alias\.|sshcommand|hookspath|diff\.external|textconv|filter\.|credential\.helper)/i;   // --no-pager 는 둔다(-c core.pager 는 -c 로 막힌다)

const LONG = ['--output', '--ext-diff', '--textconv', '--config-env', '--exec-path', '--git-dir', '--work-tree', '--no-index',
  '--upload-pack', '--receive-pack', '--exec', '--super-prefix', '--namespace'];

// 셸이 따옴표·역슬래시를 떼고 git 에 넘기는 모습 그대로 — "--output=x" · --out""put=x · \\--output 이 비켜 가지 않게(2026-12-22)
function bare(c) { return c.replace(/["'\\]/g, ''); }

// git 은 긴 옵션을 줄여 써도 받는다(--outp=x) — 막는 옵션의 앞부분이면 그 옵션으로 본다. --text 는 따로 있는 옵션이라 둔다
function shortened(c) {
  for (const tok of c.toLowerCase().split(/\s+/)) {
    const name = tok.split('=')[0];
    if (name.length < 5 || !name.startsWith('--') || name === '--text') continue;
    const hit = LONG.find(o => o.startsWith(name));
    if (hit) return hit;
  }
  return '';
}

// 막을 이유(사람이 읽을 글), 괜찮으면 ''
function reason(cmd) {
  const c = String(cmd || '').trim().replace(/^rtk\s+/, '');
  if (!c) return '';
  if (CHAIN.test(c)) return '명령 잇기·돌려쓰기(; & | ` $( ) > < 줄바꿈)는 이 작업에서 쓰지 않습니다';
  const b = bare(c);
  if (/^git(\s|$)/i.test(b) || /\bgit(\.exe)?\s/i.test(b)) {
    const m = b.match(GIT_OPT), opt = m ? m[2] : shortened(b);
    if (opt) return 'git 의 ' + opt + ' 옵션은 파일을 쓰거나 다른 명령을 부를 수 있어 이 작업에서 쓰지 않습니다';
    const w = b.match(GIT_WORD);
    if (w) return 'git 설정(' + w[1] + ')을 건드리는 명령은 이 작업에서 쓰지 않습니다';
    // git diff <아무 파일> <비밀 파일> 은 저장소 밖 파일도 보여 준다 — 인자도 읽기 도구와 같은 비밀 자리 검사
    for (const tok of c.replace(/["']/g, '').split(/\s+/)) {
      const why = secretReason(tok) || secretReason(tok.split(':').pop());
      if (why) return why;
    }
  }
  return '';
}

// 비밀이 사는 자리 — 경로를 / 로 바꾸고 소문자로 맞춘 뒤 본다
const SECRET_DIR = /(^~|\/users\/[^/]+|\/home\/[^/]+)\/\.config(\/|$)|\/(\.ssh|\.aws|\.gnupg|\.azure|\.kube|\.keys|chrome-profile|pw-profile)(\/|$)|\/(google\/chrome|microsoft\/edge|bravesoftware\/brave-browser)\/user data(\/|$)|\/mozilla\/firefox\/profiles(\/|$)|\/microsoft\/(credentials|protect|vault)(\/|$)|\/windows\/system32\/config(\/|$)/;
const SECRET_FILE = /(^|\/)(mail\.local\.json|creds\.json|\.credentials\.json|\.git-credentials|[._]netrc|\.env(\.[^/]*)?|[^/]+\.env|login data( for account)?|cookies|web data|local state|id_(rsa|dsa|ecdsa|ed25519)[^/]*|[^/]*\.(key|pfx|p12|kdbx|keychain(-db)?)|secrets?(\.local)?\.json|[^/]*(secret|credential|password|passwd)[^/]*\.(json|txt|ini|ya?ml|xml))$/;

function norm(p) {
  return String(p || '').replace(/\\/g, '/').replace(/\/+/g, '/').replace(/\/$/, '').toLowerCase();
}

// 홈·드라이브 맨 위·AppData 통째로 훑는 검색 — 비밀 파일까지 같이 훑는다
function tooWide(p) {
  const n = norm(p);
  return /^[a-z]:$/.test(n) || n === '' || n === '~' || /^([a-z]:)?\/users(\/[^/]+)?$/.test(n) ||
    /^([a-z]:)?\/users\/[^/]+\/appdata(\/(local|roaming))?$/.test(n) || /^\/(home(\/[^/]+)?)?$/.test(n);
}

function secretReason(p) {
  const n = norm(p);
  if (!n) return '';
  if (SECRET_DIR.test(n) || SECRET_FILE.test(n.split('/').pop())) return '비밀이 든 자리(' + String(p) + ')는 이 작업에서 읽지 않습니다';
  return '';
}

// 'mail.loc*' 처럼 비밀 파일 이름을 겨눈 glob — '*.json' 같은 넓은 것은 두고, 이름 글자가 3자 넘게 적힌 것만 견준다
const SECRET_NAMES = ['mail.local.json', 'creds.json', '.credentials.json', '.git-credentials', '.env', 'login data', 'cookies',
  'id_rsa', 'id_ed25519', 'secrets.json', 'secret.json', 'secrets.local.json'];
function globReason(g) {
  for (const one of String(g || '').replace(/[{}]/g, ',').split(',')) {
    const why = secretReason(one);
    if (why) return why;
    const n = norm(one).split('/').pop();
    if (!/[*?\[]/.test(n) || n.replace(/\.[a-z]+$/, '').replace(/\[[^\]]*\]|[^a-z]/g, '').length < 3) continue;
    const re = new RegExp('^' + n.replace(/[.+^$()|\\{}]/g, '\\$&').replace(/\[[^\]]*\]|\?/g, '.').replace(/[\[\]]/g, '.').replace(/\*+/g, '.*') + '$');
    if (SECRET_NAMES.some(x => re.test(x))) return '비밀이 든 파일을 겨눈 패턴(' + one + ')은 이 작업에서 쓰지 않습니다';
  }
  return '';
}

// 읽기 도구(Read·Glob·Grep)를 막을 이유, 괜찮으면 ''
function readReason(tool, inp) {
  const i = inp || {};
  if (tool === 'Read') return secretReason(i.file_path);
  const why = secretReason(i.path) || globReason(tool === 'Glob' ? i.pattern : i.glob);
  if (why) return why;
  if (i.path && tooWide(i.path)) return '홈·드라이브 맨 위(' + i.path + ')를 통째로 훑는 검색은 이 작업에서 쓰지 않습니다 — 폴더를 좁혀 주세요';
  if (tool === 'Glob' && /^([a-z]:)?[\\/]/i.test(String(i.pattern || '')) && tooWide(String(i.pattern).replace(/[\\/]\*.*$/, ''))) {
    return '홈·드라이브 맨 위를 통째로 훑는 패턴(' + i.pattern + ')은 이 작업에서 쓰지 않습니다';
  }
  return '';
}

// ---- 허용 목록이 있는 작업(자리비움)
const GIT_READ = new Set(['log', 'show', 'diff', 'blame', 'merge-base', 'ls-files']);

function strictReason(cmd, allow) {
  const c = String(cmd || '').trim().replace(/^rtk\s+/, '');
  if (!allow.some(a => c === a || c.startsWith(a + ' '))) {
    return '이 작업은 정해진 조회 명령만 씁니다(' + allow.join(' · ') + ')';
  }
  const m = c.match(/^git(?: -C [\w.\/-]+)?( --no-pager)? ([a-z-]+)(?=\s|$)/);
  if (!m || !GIT_READ.has(m[2])) return 'git 은 ' + [...GIT_READ].join('·') + ' 만 됩니다';
  return reason('git ' + m[2] + c.slice(m[0].length));     // -C 는 목록에 적힌 레포라 떼고, 나머지는 읽기 지시와 같은 검사
}

// ---- 허용 도구 목록이 있는 작업(읽기 지시)
const GIT_LOOK = /^git (--no-pager )?(blame|ls-files|merge-base|rev-parse)(\s|$)/;   // 목록엔 없지만 읽기만 한다 — 될지는 claude 가 정한다
const squash = s => String(s || '').trim().replace(/^rtk\s+/, '').replace(/[ \t]+/g, ' ');

function ruleFits(rule, c) {
  const m = rule.match(/^Bash\((.+)\)$/);
  if (!m) return rule === 'Bash';
  const r = squash(m[1]), head = r.replace(/(:| )\*$/, '');
  if (r === '*') return true;
  return c === head || (head !== r && c.startsWith(head + ' '));
}

function toolsReason(tool, inp, tools) {
  if (tool === 'Bash') {
    const c = squash((inp || {}).command);
    if (!tools.some(t => ruleFits(t, c)) && !GIT_LOOK.test(c) && c !== 'pwd') return '이 명령은 이 작업에 허용된 목록에 없습니다';
    return reason((inp || {}).command);
  }
  const ok = tools.some(t => { const b = t.split('(')[0]; return b === tool || tool.startsWith(b + '__'); });
  return ok ? '' : tool + ' 도구는 이 작업에 허용된 목록에 없습니다';
}

function deny(why, tail) {
  return { hookSpecificOutput: { hookEventName: 'PreToolUse', permissionDecision: 'deny',
    permissionDecisionReason: '명령 안전장치: ' + why + '. ' + (tail || '읽기만 하는 같은 명령(옵션 없이)으로 다시 하거나, 꼭 필요하면 무엇이 필요한지 적고 멈추세요.') } };
}

function decide(d, allow) {
  if (!d || typeof d !== 'object') return deny('훅 입력을 읽지 못했습니다');
  if (d.tool_name === 'Read' || d.tool_name === 'Glob' || d.tool_name === 'Grep') {
    const why = readReason(d.tool_name, d.tool_input);
    return why ? deny(why, '다른 방법으로 우회하지 말고, 꼭 필요하면 무엇이 필요한지 적고 멈추세요.') : null;
  }
  if (allow && allow.tools) {
    const why = toolsReason(String(d.tool_name || ''), d.tool_input, allow.tools);
    return why ? deny(why, '파일 보기·찾기는 Read·Glob·Grep 으로 하세요. 다른 방법으로 우회하지 말고, 꼭 필요하면 무엇이 필요한지 적고 멈추세요.') : null;
  }
  if (d.tool_name !== 'Bash') return null;
  const cmd = (d.tool_input || {}).command;
  const why = allow ? strictReason(cmd, allow) : reason(cmd);
  return why ? deny(why) : null;
}

if (require.main === module) {
  let buf = '';
  process.stdin.setEncoding('utf8');
  process.stdin.on('data', c => { buf += c; });
  process.stdin.on('end', () => {
    let out;
    try {
      const arg = process.argv[2] || '', given = arg.startsWith('tools:');
      const list = given ? JSON.parse(Buffer.from(arg.slice(6), 'base64').toString('utf8')) : arg ? JSON.parse(require('fs').readFileSync(arg, 'utf8')) : null;
      if (arg && !Array.isArray(list)) throw new Error('허용 목록이 배열이 아님');
      out = decide(JSON.parse(buf), given ? { tools: list.map(String) } : list);
    } catch (e) { out = deny('훅이 입력을 처리하지 못했습니다(' + e.message + ')'); }
    if (out) process.stdout.write(JSON.stringify(out));
    process.exit(0);
  });
}

module.exports = { reason, readReason, strictReason, toolsReason, decide };
