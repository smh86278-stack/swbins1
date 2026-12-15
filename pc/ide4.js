/* 작업대 4차 기능 화면(12-15) — ide.html 의 스크립트 다음에 읽힌다(root·tabs·el·post·toast·openFile… 을 같이 쓴다). 서버는 ide4.py.
   탭은 모두 kind 'panel' 하나로 — openPanel(id, 탭 이름, 설명, 그리기). 명령은 X4(이름, 설명, 함수) 로 명령 찾기에 붙는다. */
const X4 = (label, sub, run) => EXTRA_CMDS.push({ label, sub, run });
const x4 = (name, body) => post('/api/ide/x/' + name, body || {});
async function openPanel(id, tab, label, draw, data) {
  let t = tabs.find(x => x.kind === 'panel' && x.id === 'pn::' + id);
  if (!t) { t = { kind: 'panel', id: 'pn::' + id, rootPath: '' }; tabs.push(t); }
  Object.assign(t, { tab, label, draw }, data || {});
  drawer(null); await show(t);
  return t;
}
function panelShow(t) {
  const v = $('#pnView'); v.replaceChildren();
  const bar = el('div', 'lbar'), body = el('div', 'pn-body'); v.append(bar, body);
  t.bar = bar; t.body = body;
  t.draw(t);
}
/* 탭이 살아 있는 동안만 도는 시계 — 보고 있을 때만 부른다 */
function panelTick(t, ms, fn) {
  if (t.timer) return;
  t.timer = setInterval(() => { if (!tabs.includes(t)) { clearInterval(t.timer); t.timer = 0; return; } if (cur === t) fn(); }, ms);
}
const pBtn = (text, title, fn) => { const b = el('button', 'ib', text); b.title = title || ''; b.onclick = fn; return b; };
function localRoot() {
  if (!root) { toast('왼쪽에서 작업 폴더를 먼저 고르세요'); return null; }
  if (root.kind === 'remote') { toast('원격(SSH) 폴더에서는 아직 안 됩니다'); return null; }
  return root;
}
function toClaude(txt) {
  const tm = claudeTerm(); if (!tm) { toast('claude 터미널이 없습니다 — 아래 「claude 열기」를 먼저 누르세요'); return false; }
  tsend(tm, 'i\x1b[200~' + txt + '\x1b[201~'); fold(false); showT(tm); toast('claude 입력 칸에 붙여 넣었습니다 — 확인하고 Enter');
  return true;
}

/* ④ 로컬 이력 — 누가 바꿨든(작업대·claude·다른 편집기) 바뀌기 전 내용이 남는다 · 지운 파일 되살리기 (서버 lochist.py) */
const LH_KIND = { mod: '고침', new: '새 파일', del: '지움' };
setInterval(() => { if (root && root.kind !== 'remote' && !document.hidden) x4('lh.touch', { root: root.key }).catch(() => {}); }, 60000);
setTimeout(() => { if (root && root.kind !== 'remote') x4('lh.touch', { root: root.key }).catch(() => {}); }, 3000);
async function openLocalHistory() {
  const R = localRoot(); if (!R) return;
  await openPanel('lh', '◷ 로컬 이력', '로컬 이력 — ' + R.name + ' (14일, 이 PC 에만)', lhDraw, { R, q: '', only: false });
}
async function lhDraw(t) {
  const q = el('input'); q.type = 'search'; q.placeholder = '거르기 — 파일 이름'; q.value = t.q; q.autocomplete = 'off';
  const lb = el('label'), ck = el('input'); ck.type = 'checkbox'; ck.checked = t.only; lb.append(ck, ' 지운 파일만');
  const stat = el('span', 'k', '읽는 중…');
  t.bar.append(el('b', '', '로컬 이력'), q, lb, pBtn('↻ 지금 훑기', '지금 폴더를 훑어 새로 바뀐 것을 남깁니다', () => load()), stat);
  const list = () => {
    t.body.replaceChildren();
    const ev = (t.ev || []).filter(e => (!t.only || e.kind === 'del') && (!t.q || e.path.toLowerCase().includes(t.q.toLowerCase())));
    stat.textContent = ev.length + '건';
    if (!ev.length) t.body.append(el('div', 'tl-more', '아직 남은 이력이 없습니다 — 이 폴더를 작업대에서 열어 둔 동안 바뀐 것이 쌓입니다(비밀 파일·1MB 넘는 파일은 빼고)'));
    let day = '';
    for (const e of ev) {
      const d = ymd(e.t).slice(0, 10); if (d !== day) { day = d; t.body.append(el('div', 'pn-h', d)); }
      const r = el('div', 'pn-r');
      r.append(el('span', 'n', ymd(e.t).slice(11)), el('span', 'tag ' + e.kind, LH_KIND[e.kind]), el('span', 'm', e.path));
      if (e.kind === 'del' && !e.exists && e.was) r.append(pBtn('되살리기', '지우기 전 내용으로 다시 만듭니다', async ev2 => {
        ev2.stopPropagation();
        try { await x4('lh.undelete', { root: t.R.key, path: e.path, ref: e.was }); } catch (x) { toast(x.message); return; }
        toast('되살렸습니다 — ' + e.path); dirCache = {}; drawTree(); await load(); openFile(e.path, false, 0, t.R);
      }));
      if (e.was || e.now) { r.title = '누르면 그 전 ↔ 바뀐 뒤'; r.onclick = () => lhDiff(t.R, e); }
      t.body.append(r);
    }
  };
  const load = async () => { try { t.ev = (await x4('lh.list', { root: t.R.key, now: true })).list; } catch (e) { stat.textContent = e.message; return; } if (cur === t) list(); };
  q.oninput = () => { t.q = q.value; list(); };
  ck.onchange = () => { t.only = ck.checked; list(); };
  if (t.ev) list();
  await load();
}
async function lhDiff(R, e) {
  await loadMonaco();
  const id = 'lhx::' + R.key + e.path + e.t;
  let x = tabs.find(y => y.id === id);
  if (!x) {
    const rd = async ref => ref ? x4('lh.read', { root: R.key, path: e.path, ref }) : { text: '' };
    let a, b; try { a = await rd(e.was); b = await rd(e.now); } catch (err) { toast(err.message); return; }
    if (a.binary || b.binary) { toast('이진 파일입니다'); return; }
    const lang = await langOf(e.path);
    x = { kind: 'rdiff', id, root: R.key, rootPath: R.path, path: e.path, tab: e.path.split('/').pop() + ' ' + ymd(e.t).slice(5),
      label: e.path + ' — 로컬 이력 ' + ymd(e.t) + ' ' + LH_KIND[e.kind] + '(왼쪽 그 전 · 오른쪽 바뀐 뒤)', restore: e.was ? a.text : null,
      orig: monaco.editor.createModel(a.text, lang), mod: monaco.editor.createModel(b.text, lang) };
    tabs.push(x);
  }
  await show(x);
}
X4('로컬 이력 — 폴더 전체 · 지운 파일 되살리기', 'claude·다른 편집기가 바꾼 것도 그 전 내용이 남음', openLocalHistory);
