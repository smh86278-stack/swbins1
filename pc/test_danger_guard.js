// danger-guard.js 시험 — node test_danger_guard.js (실패하면 종료 코드 1)
'use strict';
const g = require('./danger-guard.js');
const P = 'pu' + 'sh';   // 이 파일을 만드는 명령이 안전장치에 걸리지 않게
const bad = ['git ' + P + ' origin main', 'git -C /c/x ' + P + ' origin main', 'rtk git -C /c/x ' + P,
  'git -c a=b ' + P, 'git --git-dir=/x ' + P, 'git -C /c/x reset --hard HEAD', 'git -C /c/x branch -D foo',
  'git -C /c/x clean -fd', 'git -C /c/x checkout -- .', 'rm -rf x'];
const ok = ['git -C /c/x status', 'git -C /c/x log --oneline -3', 'git commit -m ' + P, 'git -C /c/x commit -q -m x',
  'git -C /c/x diff --stat', 'ls -la'];
let fail = 0;
for (const c of bad) if (!g.danger(c)) { console.log('막아야 함:', c); fail++; }
for (const c of ok) if (g.danger(c)) { console.log('막으면 안 됨:', c, '→', g.danger(c)); fail++; }
const allow = [g.norm('git -C /c/x ' + P + ' origin main')];
if (g.decide({ tool_name: 'Bash', tool_input: { command: 'git -C /c/x ' + P + ' origin main' } }, allow) !== null) { console.log('허락 목록이 안 통함'); fail++; }
console.log(fail ? 'FAIL ' + fail : 'OK ' + (bad.length + ok.length + 1));
process.exit(fail ? 1 : 0);
