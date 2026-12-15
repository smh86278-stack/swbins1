#!/usr/bin/env node
'use strict';
/* 도는 작업에 말 걸기(2026-12-16) — claude -p 의 PostToolUse · Stop 훅. 인자 1: 이 작업의 파일 앞머리(<작업 폴더>/<작업 id>).
 *
 * claude -p 는 지시를 시작할 때 한 번만 읽는다. 메신저가 <앞머리>.say-<시각>-<id> 파일을 두면 이 훅이 도구 하나가 끝날 때
 * (또는 답을 끝내려는 순간) 그 말을 Claude 에게 건네고, 파일 이름을 .said-… 로 바꿔 「전했다」는 표시로 남긴다(steer.py 가 본다).
 * 이름 바꾸기가 곧 차지하기라 훅 둘이 같은 말을 두 번 전하지 않는다. 하위 에이전트 안에서는 전하지 않는다 — 본 작업이 받아야 한다.
 * 새로 열어 주는 권한은 없다(허용 도구·안전장치 훅은 그대로). 오류가 나면 아무 말 없이 지나간다 — 말은 대기열에 남아 일이 끝난 뒤 보내진다. */

const fs = require('fs');
const path = require('path');

function take(base) {
  const dir = path.dirname(base), head = path.basename(base) + '.say-', out = [];
  let names = [];
  try { names = fs.readdirSync(dir).filter(n => n.startsWith(head) && !n.endsWith('.tmp')).sort(); } catch (e) { return out; }
  for (const n of names) {
    const from = path.join(dir, n), to = path.join(dir, path.basename(base) + '.said-' + n.slice(head.length));
    try {
      const text = fs.readFileSync(from, 'utf8').trim();
      fs.renameSync(from, to);
      if (text) out.push(text);
    } catch (e) { /* 그사이 거둬 갔거나 잠김 — 다음 기회에 */ }
  }
  return out;
}

function answer(d, base) {
  if (!d || typeof d !== 'object' || d.agent_id || !base) return null;
  const stop = d.hook_event_name === 'Stop';
  if (!stop && d.hook_event_name !== 'PostToolUse') return null;
  const said = take(base);
  if (!said.length) return null;
  const msg = '사용자가 일하는 도중에 보낸 말입니다(D&C 메신저). 하던 일에 지금부터 반영하고, 앞 지시와 어긋나면 이 말을 따르세요. '
    + '무엇을 바꿨는지 마지막 답에 한 줄로 적어 주세요.\n\n' + said.join('\n\n');
  return stop ? { decision: 'block', reason: msg } : { hookSpecificOutput: { hookEventName: 'PostToolUse', additionalContext: msg } };
}

if (require.main === module) {
  let buf = '';
  process.stdin.setEncoding('utf8');
  process.stdin.on('data', c => { buf += c; });
  process.stdin.on('end', () => {
    let out = null;
    try { out = answer(JSON.parse(buf), process.argv[2]); } catch (e) { out = null; }
    if (out) process.stdout.write(JSON.stringify(out));
    process.exitCode = 0;
  });
}

module.exports = { take, answer };
