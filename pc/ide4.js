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

/* 파일 나무 고치기(12-23) — 새 파일·새 폴더·이름·옮기기·복사본·지우기(휴지통, 30일). 서버 filetree.py. 묻기보다 되돌리기 */
const treeNode = p => [...document.querySelectorAll('#tree .node')].find(n => n.title === p);
const dirOf = p => p.includes('/') ? p.slice(0, p.lastIndexOf('/')) : '', inDir = (p, a) => p === a || p.startsWith(a + '/');
const treeRedraw = async () => { dirCache = {}; await drawTree(); drawTabs(); saveTabs(); if (sidePane === 'chg') loadChanges(); };
const openUp = d => { while (d) { openDirs.add(d); d = dirOf(d); } store.set('open.' + root.path, [...openDirs]); };
function treePicking(rp, e) {                              // Ctrl·Shift+누르기 — 여러 개. 보통 누르기면 고른 것을 푼다
  const ns = [...document.querySelectorAll('#tree .node')].filter(n => !n.hidden).map(n => n.title), paint = () => { for (const n of document.querySelectorAll('#tree .node')) n.classList.toggle('pick', treePick.has(n.title)); };
  if (e.shiftKey && treePicking.last) { const a = ns.indexOf(treePicking.last), b = ns.indexOf(rp); if (a >= 0) for (const p of ns.slice(Math.min(a, b), Math.max(a, b) + 1)) treePick.add(p); paint(); return true; }
  treePicking.last = rp;
  if (e.ctrlKey || e.metaKey) { treePick.has(rp) ? treePick.delete(rp) : treePick.add(rp); paint(); return true; }
  if (treePick.size) { treePick.clear(); paint(); } return false;
}
let popOff = () => {};
function popMenu(x, y, items) {                            // [글, 할 일, 키, 빨강] · null 은 줄 · false 는 건너뜀
  popOff(); const m = el('div', 'pmenu'), back = document.activeElement; m.setAttribute('role', 'menu');
  for (const it of items) { if (it === false) continue; if (!it) { m.append(el('hr')); continue; } const b = el('button', it[3] ? 'bad' : ''); b.setAttribute('role', 'menuitem'); b.append(el('span', '', it[0])); if (it[2]) b.append(el('small', '', it[2])); b.onclick = () => { popOff(); it[1](); }; m.append(b); }
  document.body.append(m); m.style.left = Math.max(4, Math.min(x, innerWidth - m.offsetWidth - 4)) + 'px'; m.style.top = Math.max(4, Math.min(y, innerHeight - m.offsetHeight - 4)) + 'px';
  const out = e => { if (!m.contains(e.target)) popOff(); }, key = e => { const bs = [...m.querySelectorAll('button')], i = bs.indexOf(document.activeElement);
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); popOff(); back && back.isConnected && back.focus(); } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); e.stopPropagation(); bs[(i + (e.key === 'ArrowDown' ? 1 : -1) + bs.length) % bs.length].focus(); } else if (e.key === 'Tab') popOff(); };
  popOff = () => { m.remove(); document.removeEventListener('mousedown', out, true); document.removeEventListener('keydown', key, true); popOff = () => {}; };
  document.addEventListener('mousedown', out, true); document.addEventListener('keydown', key, true); m.querySelector('button').focus();
}
function treeMenu(rp, dir, x, y) {
  const far = root.kind === 'remote', many = treePick.size > 1 && treePick.has(rp); if (!many) { treeAt = rp; const n = treeNode(rp); n && n.focus(); }
  if (many) return popMenu(x, y, [!far && [treePick.size + '개 지우기', () => treeTrash([...treePick]), 'Delete', 1], ['고르기 그만', () => { treePick.clear(); drawTree(); }]]);
  const d = dir ? rp : dirOf(rp);
  popMenu(x, y, [rp && !dir && ['열기', () => openFile(rp), 'Enter'], ['새 파일', () => treeNew(d)], ['새 폴더', () => treeNew(d, true)], rp && null, rp && ['이름 바꾸기', () => treeRename(rp), 'F2'], rp && ['옮기기…', () => treeRename(rp, true)], rp && !dir && !far && ['복사본 만들기', () => treeCopy(rp)],
    rp && ['경로 복사', () => navigator.clipboard.writeText(rp).then(() => toast('복사했습니다 — ' + rp), () => {})], rp && !far && null, rp && !far && ['지우기', () => treeTrash([rp]), 'Delete', 1], !rp && !far && ['휴지통 보기', treeBin]]);
}
async function treeNew(d, folder) {
  if (!root) return; const R = root, v = await askText((folder ? '새 폴더' : '새 파일') + ' — ' + (d || R.name) + ' 안에(「a/b」처럼 폴더째도 됩니다)', ''); if (!v || !v.trim()) return;
  const p = (d ? d + '/' : '') + v.trim().replace(/\\/g, '/').replace(/^\/+|\/+$/g, '');
  try { const r = folder ? await x4('fs.mkdir', { root: R.key, path: p }) : (await post('/api/ide/write', { create: true, root: R.key, path: p, text: '' }), { path: p }); if (root !== R) return; openUp(folder ? r.path : dirOf(r.path)); treeAt = r.path; await treeRedraw(); if (!folder) await openFile(r.path, false, 1, R); else toast('폴더를 만들었습니다 — ' + r.path); } catch (e) { toast(e.message); }
}
const openIn = (R, a) => Object.values(files).filter(f => f.rootPath === R.path && inDir(f.path, a));
async function treeMove(R, a, b) {                         // 고치던 파일은 먼저 저장하고, 열린 탭은 새 이름으로 다시 연다
  undoOff();
  for (const f of openIn(R, a)) if (isDirty(f)) { await save(f, false, true); if (isDirty(f)) throw new Error('저장하지 못한 파일이 있어 이름은 그대로 두었습니다 — ' + f.path); }
  const r = await x4('fs.move', { root: R.key, path: a, to: b }), now = cur, seen = tabs.filter(t => t.kind === 'file' && t.rootPath === R.path && inDir(t.path, a)).map(t => t.path), mv = p => r.path + p.slice(r.from.length);
  treeDrop(R, r.from);
  if (root === R) { openDirs = new Set([...openDirs].map(p => inDir(p, r.from) ? mv(p) : p)); openUp(dirOf(r.path)); treePick.clear(); treeAt = r.path; await treeRedraw(); }   // 나무부터 — 탭을 다시 여는 동안 옛 이름이 보이지 않게
  for (const p of seen) await openFile(mv(p), true, 0, R);
  if (now && tabs.includes(now)) await show(now); else if (now && now.kind === 'file' && inDir(now.path, r.from)) await openFile(mv(now.path), true, 0, R);
  return r;
}
function treeDrop(R, a) { for (const f of openIn(R, a)) { if (f.model) f.saved = f.model.getAlternativeVersionId(); for (const t of tabs.filter(t => t.id === fid(R.path, f.path))) close(t); dropFile(fid(R.path, f.path)); } }
async function treeRename(a, whole) {
  const R = root, v = await askText(whole ? '옮길 자리 — 작업 폴더부터의 경로' : '새 이름', whole ? a : a.split('/').pop()); if (v == null || !v.trim()) return;
  if (!whole && /[\\/]/.test(v)) return toast('이름에 / 는 못 씁니다 — 다른 폴더로는 「옮기기」를 쓰세요');
  const b = whole ? v.trim().replace(/\\/g, '/').replace(/^\/+|\/+$/g, '') : (dirOf(a) ? dirOf(a) + '/' : '') + v.trim(); if (b === a) return;
  try { const r = await treeMove(R, a, b); toastUndo((whole ? '옮겼습니다 — ' : '이름을 바꿨습니다 — ') + r.path, () => treeMove(R, r.path, a)); } catch (e) { toast(e.message); }
}
async function treeCopy(p) { undoOff(); try { const r = await x4('fs.copy', { root: root.key, path: p }); treeAt = r.path; await treeRedraw(); toastUndo('복사본을 만들었습니다 — ' + r.path, () => treeTrash([r.path])); } catch (e) { toast(e.message); } }
async function treeTrash(ps, then) {                       // then — 지운 뒤·되살린 뒤 다시 그릴 것(스펙 창)
  if (!ps.length || !root) return; if (root.kind === 'remote') return toast('원격(SSH) 폴더에서는 아직 지울 수 없습니다 — 터미널에서 해 주세요');
  const R = root, ds = ps.flatMap(p => openIn(R, p)).filter(isDirty); if (ds.length && !confirm('저장하지 않은 고침이 있습니다: ' + ds.map(f => f.path).join(', ') + '\n\n휴지통에는 마지막으로 저장한 내용만 남습니다. 지울까요?')) return;
  undoOff(); let r; try { r = await x4('fs.trash', { root: R.key, paths: ps }); } catch (e) { toast(e.message); return; }
  const was = tabs.filter(t => t.kind === 'file' && t.rootPath === R.path && r.items.some(x => inDir(t.path, x.path))).map(t => t.path); for (const x of r.items) treeDrop(R, x.path); treePick.clear(); await treeRedraw(); if (then) await then();
  toastUndo((r.items.length > 1 ? r.items.length + '개를' : '「' + r.items[0].path.split('/').pop() + '」 을(를)') + ' 지웠습니다' + (r.errors.length ? ' · ' + r.errors.length + '개는 못 지움: ' + r.errors[0] : ''), async () => { const v = await x4('fs.restore', { root: R.key, ids: r.items.map(x => x.id) }); await treeRedraw(); for (const p of was) await openFile(p, true, 0, R); if (then) await then(); toast(v.errors.length ? v.errors[0] : '되살렸습니다'); });
}
async function treeBin() { const R = localRoot(); if (R) await openPanel('bin', '휴지통', '휴지통 — ' + R.name, async t => {
  let v; try { v = await x4('fs.list', { root: t.R.key }); } catch (e) { t.body.append(el('div', 'tl-more', e.message)); return; }
  t.bar.append(el('b', '', '휴지통'), el('span', 'k', '작업대에서 지운 것 ' + v.list.length + '개 · ' + v.days + '일 뒤 비웁니다')); if (!v.list.length) t.body.append(el('div', 'tl-more', '비어 있습니다'));
  for (const x of v.list) { const r = el('div', 'pn-r'); r.append(el('span', 'n', ymd(x.t).slice(5, 16)), el('span', 'm', x.path + (x.dir ? '/' : '')), pBtn('되살리기', '원래 자리로', async () => { try { await x4('fs.restore', { root: t.R.key, ids: [x.id] }); r.remove(); toast('되살렸습니다 — ' + x.path); if (root === t.R) { openUp(dirOf(x.path)); treeRedraw(); } } catch (e) { toast(e.message); } })); t.body.append(r); }
}, { R }); }
$('#tfNew').onclick = () => treeNew(treeHere()); $('#tfDir').onclick = () => treeNew(treeHere(), true); $('#tfTrash').onclick = treeBin;
function treeHere() { const n = treeAt && treeNode(treeAt); return !n ? '' : n.dataset.dir ? treeAt : dirOf(treeAt); }
$('#tree').oncontextmenu = e => { if (root && e.target === $('#tree')) { e.preventDefault(); treeAt = ''; treeMenu('', true, e.clientX, e.clientY); } };
$('#tree').onkeydown = e => {
  const n = e.target.closest('.node'); if (!n || e.target !== n) return; const p = n.title, ns = [...document.querySelectorAll('#tree .node')].filter(x => !x.hidden), i = ns.indexOf(n), C = e.ctrlKey || e.metaKey || e.altKey;
  const go = x => { if (x) { treeAt = x.title; x.focus(); } }, open = () => openDirs.has(p); let hit = true;
  if (C) return;
  if (e.key === 'F2') treeRename(p); else if (e.key === 'Delete') treeTrash(treePick.size ? [...treePick] : [p]);
  else if (e.key === 'ArrowDown') go(ns[i + 1]); else if (e.key === 'ArrowUp') go(ns[i - 1]); else if (e.key === 'Enter') n.click();
  else if (e.key === 'ArrowRight' && n.dataset.dir && !open()) n.click(); else if (e.key === 'ArrowLeft') { if (n.dataset.dir && open()) n.click(); else go(treeNode(dirOf(p))); }
  else if (e.key === 'ContextMenu' || (e.key === 'F10' && e.shiftKey)) { const b = n.getBoundingClientRect(); treeMenu(p, !!n.dataset.dir, b.left + 20, b.bottom); }
  else if (e.key === 'Escape' && treePick.size) { treePick.clear(); drawTree(); } else hit = false;
  if (hit) { e.preventDefault(); e.stopPropagation(); }
};
document.addEventListener('keydown', e => { if (undoNow && (e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 'z' && !(e.target.closest && e.target.closest('input,textarea,select,.monaco-editor,.xterm'))) { e.preventDefault(); undoNow(); } });
X4('새 파일', '고른 폴더 안에', () => treeNew(treeHere())); X4('새 폴더', '고른 폴더 안에', () => treeNew(treeHere(), true)); X4('휴지통 — 지운 파일 되살리기', '작업대에서 지운 것, 30일', treeBin);
X4('지금 파일 이름 바꾸기', '열린 탭도 새 이름으로', () => cur && cur.kind === 'file' && root && cur.rootPath === root.path ? treeRename(cur.path) : toast('왼쪽에서 고른 작업 폴더의 파일을 연 뒤에 부르세요'));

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

/* ⑤ 커버리지 — 보고서(clover·cobertura·lcov)를 읽어 줄 번호 옆에 초록(지나감)·빨강(안 지나감) (서버 covread.py) */
const cov = { R: null, v: null, on: false };
function covPaint(f) {
  if (!f.model || f.model.isDisposed()) return;
  const c = cov.on && cov.R && f.root === cov.R.key && cov.v ? cov.v.files.find(x => x.path === f.path) : null;
  const n = f.model.getLineCount(), mk = (l, cls, tip) => ({ range: new monaco.Range(l, 1, l, 1), options: { linesDecorationsClassName: 'cov-g ' + cls, linesDecorationsTooltip: tip, stickiness: 1 } });
  f.covIds = f.model.deltaDecorations(f.covIds || [], c ? c.hit.filter(l => l <= n).map(l => mk(l, 'cov-hit', '테스트가 지나감')).concat(c.miss.filter(l => l <= n).map(l => mk(l, 'cov-miss', '테스트가 지나가지 않음'))) : []);
}
ON_LOAD.push(covPaint);
const covAll = () => Object.values(files).forEach(covPaint);
async function openCov() {
  const R = localRoot(); if (!R) return;
  cov.R = R; cov.on = true;
  await openPanel('cov', '▤ 커버리지', '커버리지 — ' + R.name, covDraw, { R });
}
async function covDraw(t) {
  const sel = el('select'), stat = el('span', 'k', '읽는 중…'), lb = el('label'), ck = el('input'); ck.type = 'checkbox'; ck.checked = cov.on; lb.append(ck, ' 편집기에 칠하기');
  sel.title = '보고서 파일'; t.bar.append(el('b', '', '커버리지'), sel, pBtn('↻ 다시 읽기', '', () => load(sel.value)), lb, stat);
  ck.onchange = () => { cov.on = ck.checked; covAll(); };
  sel.onchange = () => load(sel.value);
  const load = async name => {
    let v; try { v = await x4('cov', { root: t.R.key, name: name || '' }); } catch (e) { stat.textContent = e.message; return; }
    cov.v = v; covAll(); t.body.replaceChildren(); sel.replaceChildren(...v.reports.map(r => { const o = el('option', '', r); o.selected = r === v.name; return o; })); sel.hidden = !v.reports.length;
    const h = v.files.reduce((a, f) => a + f.hit.length, 0), m = v.files.reduce((a, f) => a + f.miss.length, 0), nw = v.files.reduce((a, f) => a + f.new.length, 0);
    stat.textContent = v.name ? (h + m ? Math.round(h * 1000 / (h + m)) / 10 + '% · ' : '') + '파일 ' + v.files.length + '개 · ' + ago(v.at) + (nw ? ' · 이번에 고친 줄 중 안 지나간 것 ' + nw + '줄' : '') : '보고서 없음';
    if (!v.name) t.body.append(el('div', 'tl-more', '커버리지 보고서(clover.xml · coverage.xml · lcov.info)가 없습니다 — 아래 명령으로 만들거나 CI 에서 받은 파일을 이 폴더에 두세요'));
    if (v.hints.length) { const r = el('div', 'pn-r'); r.append(el('span', 'm', '보고서 만들기(터미널)'), ...v.hints.map(x => pBtn('▶ ' + x.name, x.cmd + (x.name === 'phpunit' ? '\nXdebug 또는 PCOV 가 있어야 합니다' : ''), () => runCfg({ name: '커버리지 ' + x.name, cmd: x.cmd }, t.R)))); t.body.append(r); }
    if (v.lost) t.body.append(el('div', 'tl-more', '보고서에는 있지만 이 폴더에서 못 찾은 파일 ' + v.lost + '개는 뺐습니다'));
    for (const f of v.files.slice(0, 800)) {
      const all = f.hit.length + f.miss.length, p = all ? Math.round(f.hit.length * 100 / all) : 0, r = el('div', 'pn-r');
      const bar = el('span', 'cov-bar'), i = el('i'); i.style.width = p + '%'; bar.append(i);
      r.append(el('span', 'n', String(p).padStart(3) + '%'), bar, el('span', 'm', f.path));
      if (f.new.length) r.append(el('span', 'tag bad', '고친 줄 ' + f.new.length + '줄 안 지나감'));
      if (f.stale) r.append(el('span', 'tag warn', '보고서 뒤에 고침'));
      r.append(el('span', 'k', '안 지나감 ' + f.miss.length + '줄'));
      r.title = '누르면 안 지나간 첫 줄로'; r.onclick = () => openFile(f.path, false, f.new[0] || f.miss[0] || 1, t.R);
      t.body.append(r);
    }
  };
  await load(cov.v && cov.v.name);
}
X4('커버리지 — 테스트가 지나간 줄 보기', 'clover · cobertura · lcov 보고서를 줄 옆에', openCov);

/* ⑥ AI 셀프 리뷰 — 바뀐 줄만 claude 가 읽기 전용으로 검토 → 줄 댓글(💬 리뷰)로 (서버 selfrev.py) */
const SR_SEV = { high: ['심각', 'bad'], mid: ['주의', 'warn'], low: ['가벼움', ''] };
async function openSelfReview() {
  const R = localRoot(); if (!R) return;
  await openPanel('sr:' + R.key, '✓ 셀프 리뷰', 'AI 셀프 리뷰 — ' + R.name, srDraw, { R });
}
function srDraw(t) {
  const sel = el('select'), fast = el('select'), stat = el('span', 'k', t.stat || '아직 안 돌림 — Claude 사용량을 씁니다');
  for (const [v, n] of [['work', '커밋 안 한 것'], ['branch', '이 브랜치 전체']]) { const o = el('option', '', n); o.value = v; sel.append(o); }
  for (const [v, n] of [['', '꼼꼼히(기본 모델)'], ['1', '빠르게(haiku)']]) { const o = el('option', '', n); o.value = v; fast.append(o); }
  sel.value = t.scope || 'work'; fast.value = t.fast || ''; sel.onchange = () => { t.scope = sel.value; }; fast.onchange = () => { t.fast = fast.value; };
  const go = pBtn(t.run ? '■ 멈추기' : '▶ 검토', '바뀐 줄만 claude 가 읽고 검토합니다(파일은 안 고침)', async () => {
    if (t.run) { post('/api/ide/ai', { id: t.run, stop: true }).catch(() => {}); t.run = ''; t.stat = '멈췄습니다'; panelShow(t); return; }
    let v; try { v = await x4('sr.start', { root: t.R.key, scope: sel.value, fast: !!fast.value }); } catch (e) { toast(e.message); return; }
    t.info = v; t.list = null; t.run = v.id; t.stat = v.id ? '검토 중… 파일 ' + v.files.length + '개' : '검토할 바뀐 줄이 없습니다';
    if (cur === t) panelShow(t);
    if (v.id) srWait(t, v.id);
  });
  const list = t.list || [], open = list.filter(x => !x.gone);
  t.bar.append(el('b', '', '셀프 리뷰'), sel, fast, go);
  if (open.length) t.bar.append(pBtn('모두 💬 댓글로', '각 줄에 리뷰 댓글로 — 「💬 리뷰」에서 한 번에 claude 로', async () => { for (const x of open) await srNote(t, x); panelShow(t); rvPanel(); }));
  t.bar.append(pBtn('규칙 파일', '.claude/review.md — 없으면 견본을 만듭니다', async () => { try { const r = await x4('sr.rules', { root: t.R.key }); dirCache = {}; drawTree(); openFile(r.path, false, 0, t.R); } catch (e) { toast(e.message); } }), stat);
  const i = t.info;
  if (i) t.body.append(el('div', 'tl-more', (i.base ? i.base + ' 에서 갈라진 뒤 · ' : '') + '파일 ' + i.files.length + '개' + (i.rules ? ' · 규칙 ' + i.rules : ' · 규칙 파일 없음') + (i.skipped.length ? ' · 안 보낸 파일 ' + i.skipped.length + '개(비밀·잠금·vendor)' : '') + (i.cut ? ' · 변경분이 커서 앞 160KB 만' : '')));
  if (t.list && !list.length) t.body.append(el('div', 'tl-more', '찾은 문제가 없습니다'));
  for (const x of list) {
    const r = el('div', 'pn-r'), m = el('div', 'm'), [n, c] = SR_SEV[x.sev];
    if (x.gone) r.style.opacity = .45;
    m.append(el('b', '', x.title), el('div', 'k', x.path + ':' + x.line + (x.near ? ' (가까운 줄)' : '')), el('div', '', x.why)); if (x.fix) m.append(el('div', '', '→ ' + x.fix));
    r.append(el('span', 'tag ' + c, n), m);
    if (x.gone) r.append(el('span', 'k', x.gone)); else r.append(pBtn('댓글로', '그 줄에 💬 리뷰 댓글로', async e => { e.stopPropagation(); await srNote(t, x); panelShow(t); }), pBtn('넘기기', '이 목록에서 흐리게', e => { e.stopPropagation(); x.gone = '넘김'; panelShow(t); }));
    r.title = '누르면 그 줄로'; r.onclick = () => openFile(x.path, false, x.line, t.R);
    t.body.append(r);
  }
}
async function srWait(t, id) {
  while (tabs.includes(t) && t.run === id) {
    await new Promise(r => setTimeout(r, 1500));
    let v; try { v = await x4('sr.result', { id }); } catch (e) { v = { state: 'error', error: e.message }; }
    if (t.run !== id) return;
    if (v.state === 'running') { t.stat = '검토 중… ' + v.sec + '초' + (v.tools.length ? ' · ' + v.tools[v.tools.length - 1] : ''); const k = t.bar && t.bar.querySelector(':scope > .k'); if (cur === t && k) k.textContent = t.stat; continue; }
    t.run = ''; t.list = v.list || null; t.stat = v.state === 'done' ? '찾은 것 ' + v.list.length + '개' : '안 됨 — ' + v.error;
    if (cur === t) panelShow(t); else toast('셀프 리뷰 — ' + t.stat);
  }
}
async function srNote(t, x) {
  const f = await loadFile(t.R, x.path, true), m = f && f.model, ln = m ? Math.min(x.line, m.getLineCount()) : x.line, list = rvAll(t.R);
  list.push({ id: Date.now().toString(36) + Math.random().toString(36).slice(2, 5), path: x.path, line: ln, end: ln, code: m ? m.getLineContent(ln).trim().slice(0, 200) : '', snip: m ? m.getLineContent(ln).slice(0, 500) : '',
    text: x.title + (x.why ? ' — ' + x.why : '') + (x.fix ? ' / 고치는 법: ' + x.fix : ''), at: Date.now() });
  rvSave(list, t.R); x.gone = '💬 댓글로';
}
X4('AI 셀프 리뷰 — 합치기 전 바뀐 줄 검토', 'claude 가 읽기만 · 줄 댓글로 · 우리 규칙 파일', openSelfReview);

/* ⑧ 이벤트 훅 — 저장 · 커밋 · claude 일 끝 → 명령 (서버 idehooks.py, 설정은 이 PC 에만) */
const HK_HAS = {};                                           // 폴더마다 켜 둔 이벤트 — 훅이 없으면 저장할 때 묻지도 않는다
async function hkLoad(key) { const v = await x4('hk.view', { root: key }); HK_HAS[key] = new Set(v.hooks.filter(h => h.on).map(h => h.event)); return v; }
ON_EVENT.push(async (ev, key, path, f) => {
  const R = roots.find(r => r.key === key); if (!R || R.kind === 'remote') return;
  try {
    if (!HK_HAS[key]) await hkLoad(key);
    if (!HK_HAS[key].has(ev)) return;
    const ids = (await x4('hk.fire', { root: key, event: ev, path })).ids; if (!ids.length) return;
    for (let i = 0; i < 240; i++) {
      await new Promise(r => setTimeout(r, i < 10 ? 400 : 1000));
      const rs = (await x4('hk.view', { root: key })).runs.filter(r => ids.includes(r.seq));
      if (rs.some(r => r.state === 'running')) continue;
      const bad = rs.filter(r => r.state === 'fail');
      if (bad.length) toast('훅 실패 — ' + bad[0].cmd + '\n' + bad[0].out.trim().split('\n').slice(-3).join('\n'));
      if (f && f.model && !f.model.isDisposed() && !isDirty(f)) await refreshQuiet(f);
      const t = tabs.find(x => x.id === 'pn::hk'); if (t && cur === t) panelShow(t);
      return;
    }
  } catch (e) { /* 훅 때문에 저장이 막히면 안 된다 */ }
});
async function openHooks() { const R = localRoot(); if (R) await openPanel('hk', '↯ 이벤트 훅', '이벤트 훅 — ' + R.name + ' (설정은 이 PC 에만)', hkDraw, { R }); }
async function hkDraw(t) {
  t.bar.append(el('b', '', '이벤트 훅'), pBtn('↻', '다시 읽기', () => panelShow(t)), el('span', 'k', t.R.name + ' — 작업대 창이 열려 있을 때만 돕니다'));
  let v; try { v = await hkLoad(t.R.key); } catch (e) { t.body.append(el('div', 'pn-t err', e.message)); return; }
  const put = async hs => { try { await x4('hk.save', { root: t.R.key, hooks: hs }); } catch (e) { toast(e.message); return; } panelShow(t); };
  t.body.append(el('div', 'pn-h', '정해 둔 것 ' + v.hooks.length + '개'));
  for (const h of v.hooks) {
    const r = el('div', 'pn-r'), ck = el('input'); ck.type = 'checkbox'; ck.checked = h.on; ck.title = '켜기·끄기'; ck.onchange = () => { h.on = ck.checked; put(v.hooks); };
    r.append(ck, el('span', 'tag', v.events[h.event] + (h.glob ? ' ' + h.glob : '')), el('span', 'm', h.cmd), pBtn('지우기', '', () => put(v.hooks.filter(x => x !== h))));
    t.body.append(r);
  }
  const r = el('div', 'pn-r'), ev = el('select'), gl = el('input'), cm = el('input');
  for (const k in v.events) { const o = el('option', '', v.events[k]); o.value = k; ev.append(o); }
  gl.placeholder = '*.php (비우면 모두)'; gl.title = '파일 저장일 때만 — 쉼표로 여럿'; cm.placeholder = '명령 — 예: php -l {file}'; cm.style.flex = 1; gl.style.width = '12em';
  ev.onchange = () => { gl.hidden = ev.value !== 'save'; };
  const add = () => put(v.hooks.concat({ event: ev.value, glob: gl.value, cmd: cm.value })); cm.onkeydown = e => { if (e.key === 'Enter') add(); };
  r.append(ev, gl, cm, pBtn('＋ 넣기', '', add)); t.body.append(r);
  const eg = el('div', 'pn-r'); eg.append(el('span', 'k', '보기:'));
  for (const [e, g, c] of [['save', '*.php', 'php -l {file}'], ['save', '*.php', 'php vendor/bin/pint {file}'], ['claude_done', '', 'php vendor/bin/phpunit'], ['commit', '', 'php vendor/bin/phpstan analyse']])
    eg.append(pBtn(c, v.events[e], () => { ev.value = e; gl.hidden = e !== 'save'; gl.value = g; cm.value = c; cm.focus(); }));
  t.body.append(eg, el('div', 'pn-h', '최근에 돈 것'));
  if (!v.runs.length) t.body.append(el('div', 'tl-more', '아직 없습니다'));
  for (const x of v.runs) {
    const d = el('div', 'pn-r'), m = el('div', 'm'), pre = el('div', 'pn-t', x.out.trim() || '(출력 없음)'); pre.style.fontFamily = 'var(--mono)'; pre.hidden = x.state !== 'fail';
    m.append(el('div', '', x.cmd + (x.path ? '  —  ' + x.path : '')), pre);
    d.append(el('span', 'n', ymd(x.t).slice(11)), el('span', 'tag ' + ({ ok: 'good', fail: 'bad' }[x.state] || ''), { ok: '됨', fail: '실패 ' + x.code, running: '도는 중' }[x.state]), m, el('span', 'k', (x.ms / 1000).toFixed(1) + '초'));
    d.title = '누르면 출력 펴기·접기'; d.onclick = () => { pre.hidden = !pre.hidden; };
    t.body.append(d);
  }
}
X4('이벤트 훅 — 저장·커밋·claude 끝에 명령 돌리기', 'php -l · 포매터 · 테스트', openHooks);

/* ⑩ 세션 지도 — 어느 세션이 어느 파일을 고쳤나 · 같이 고친 파일 · 작업 공간끼리 부딪침 미리 보기 (서버 sessmap.py) */
async function openSessMap() { const R = localRoot(); if (R) await openPanel('sm', '⧉ 세션 지도', '세션 지도 — ' + R.name, smDraw, { R }); }
async function smDraw(t) {
  const hr = el('select'), stat = el('span', 'k', '읽는 중…');
  for (const [v, n] of [[6, '6시간'], [24, '하루'], [72, '사흘'], [168, '한 주']]) { const o = el('option', '', n); o.value = v; hr.append(o); }
  hr.value = t.hours || 24; hr.onchange = () => { t.hours = +hr.value; panelShow(t); };
  t.bar.append(el('b', '', '세션 지도'), hr, pBtn('↻', '다시 읽기', () => panelShow(t)), pBtn('⑂ 작업 공간 합쳐 보기', '실제로 합치지 않고 부딪칠 파일만 봅니다(커밋 안 한 것까지)', clash), stat);
  const cl = el('div'); t.body.append(cl);
  async function clash() {
    cl.replaceChildren(el('div', 'tl-more', '합쳐 보는 중…'));
    let v; try { v = await x4('sm.clash', { root: t.R.key }); } catch (e) { cl.replaceChildren(el('div', 'pn-t err', e.message)); return; }
    cl.replaceChildren(el('div', 'pn-h', '작업 공간 ' + v.n + '개 합쳐 보기' + (v.cut ? ' (앞 10개만)' : '')));
    if (v.n < 2) cl.append(el('div', 'tl-more', '작업 공간이 하나뿐입니다 — 왼쪽 「＋ 새 작업」으로 나눠 돌릴 때 씁니다'));
    else if (!v.pairs.length) cl.append(el('div', 'tl-more', '부딪치는 파일이 없습니다'));
    for (const p of v.pairs) {
      const r = el('div', 'pn-r'), m = el('div', 'm'); m.append(el('b', '', p.a + '  ↔  ' + p.b));
      for (const f of p.files) m.append(el('div', '', f));
      for (const f of p.new) m.append(el('div', '', f + '  (양쪽에서 새로 만든 같은 이름)'));
      if (p.error) m.append(el('div', 'k', p.error));
      r.append(el('span', 'tag bad', p.error ? '모름' : '부딪침'), m); cl.append(r);
    }
  }
  let v; try { v = await x4('sm.view', { root: t.R.key, hours: t.hours || 24 }); } catch (e) { stat.textContent = e.message; return; }
  stat.textContent = '세션 ' + v.sessions.length + '개 · 같이 고친 파일 ' + v.shared.length + '개';
  const open = (tree, path) => { const tr = v.trees[tree], R = roots.find(r => r.path.toLowerCase().replace(/\\/g, '/') === tr.path.toLowerCase().replace(/\\/g, '/')) || (tr.path.length <= t.R.path.length ? null : t.R); if (R) openFile(path, false, 0, R); else toast('작업 폴더 목록에 없는 곳입니다 — ' + tr.path); };
  const tn = i => v.trees.length > 1 ? ' · ' + (v.trees[i].branch || v.trees[i].name) : '';
  if (v.shared.length) t.body.append(el('div', 'pn-h', '둘 이상이 고친 파일'));
  for (const f of v.shared) {
    const r = el('div', 'pn-r'), m = el('div', 'm'); m.append(el('b', '', f.path));
    for (const w of f.who) m.append(el('div', 'k', v.sessions[w.s].title.slice(0, 70) + tn(w.tree) + ' · ' + w.n + '번 · ' + ago(w.t)));
    r.append(el('span', 'tag ' + (f.same_tree ? 'bad' : 'warn'), f.same_tree ? '같은 폴더' : '다른 작업 공간'), m); r.title = '누르면 파일 열기'; r.onclick = () => open(f.who[0].tree, f.path); t.body.append(r);
  }
  if (!v.sessions.length) t.body.append(el('div', 'tl-more', '이 기간에 이 저장소 파일을 고친 claude 세션이 없습니다(Bash 로 바꾼 것은 안 보입니다)'));
  for (const s of v.sessions) {
    const h = el('div', 'pn-h'); h.append(el('span', 'g', s.title), s.live ? el('span', 'tag good', '지금 도는 중') : '', el('span', 'k', '파일 ' + s.files.length + '개 · ' + ago(s.last))); t.body.append(h);
    for (const f of s.files.slice(0, 60)) { const r = el('div', 'pn-r'); r.append(el('span', 'm', f.path), el('span', 'k', f.n + '번' + tn(f.tree) + ' · ' + ago(f.t))); r.title = '누르면 파일 열기'; r.onclick = () => open(f.tree, f.path); t.body.append(r); }
    if (s.files.length > 60) t.body.append(el('div', 'tl-more', '… ' + (s.files.length - 60) + '개 더'));
  }
}
X4('세션 지도 — 누가 어느 파일을 고쳤나 · 부딪침 미리 보기', 'claude 세션·작업 공간', openSessMap);

/* ⑪ Claude 구독 한도 미터 — 아래 상태 줄 + 탭 (서버 usagemeter.py) */
const umLeft = t => { const m = Math.max(0, Math.round((t * 1000 - Date.now()) / 60000)); return m >= 1440 ? Math.floor(m / 1440) + '일 ' + Math.floor(m % 1440 / 60) + '시간' : m >= 60 ? Math.floor(m / 60) + '시간 ' + m % 60 + '분' : m + '분'; };
STATUS_EXTRA.push(async sp => {
  let v; try { v = await x4('um.view'); } catch (e) { return; }
  if (!v.wins.length) return;
  const hot = v.wins.some(w => w.pct >= 85 || w.full);
  const s = sp((hot ? '⚠ ' : '') + v.wins.map(w => w.name + ' ' + Math.round(w.pct) + '%').join(' · '), hot ? 'hi' : '',
    'Claude 구독 한도\n' + v.wins.map(w => w.name + ' ' + w.pct + '% — ' + (w.over ? '새로 시작됨' : umLeft(w.reset) + ' 뒤 풀림') + (w.full ? ' · 이 속도면 ' + umLeft(w.full) + ' 뒤 다 참' : '')).join('\n') + '\n누르면 자세히');
  s.style.cursor = 'pointer'; s.onclick = openUsage;
});
const openUsage = () => openPanel('um', '◔ 한도', 'Claude 구독 한도', umDraw);
async function umDraw(t) {
  panelTick(t, 30000, () => panelShow(t));
  t.bar.append(el('b', '', 'Claude 구독 한도'), pBtn('↻', '다시 읽기', () => panelShow(t)), el('span', 'k', 'Claude Code 가 알려 준 마지막 값 — 작업대에서 claude 를 쓰면 바뀝니다'));
  let v; try { v = await x4('um.view'); } catch (e) { t.body.append(el('div', 'pn-t err', e.message)); return; }
  if (!v.wins.length) { t.body.append(el('div', 'tl-more', '아직 받은 값이 없습니다 — 작업대 터미널에서 claude 에게 한 번 말을 걸면 나옵니다(구독 로그인일 때만)')); return; }
  for (const w of v.wins) {
    t.body.append(el('div', 'pn-h', w.name + ' 한도'));
    const b = el('div', 'um-bar'), i = el('i', w.pct >= 85 || w.full ? 'hi' : ''), n = el('u'); i.style.width = Math.min(100, w.pct) + '%'; n.style.left = w.time + '%'; n.title = '지난 시간 ' + w.time + '%'; b.append(i, n);
    t.body.append(b, el('div', 'pn-t', w.pct + '% 씀 · ' + (w.over ? '창이 새로 시작됐습니다(다음 응답에서 새 값)' : ymd(w.reset).slice(5) + ' 에 풀림(' + umLeft(w.reset) + ' 뒤) · 시간은 ' + w.time + '% 지남') + (w.rate ? ' · 요즘 시간당 ' + w.rate + '%' : '') +
      (w.full ? '\n⚠ 이 속도면 풀리기 전인 ' + ymd(w.full).slice(5) + ' 쯤 다 찹니다' : '') + '\n' + ago(w.at) + ' 받은 값'));
  }
  const h = v.hist.filter(x => x[1] === 'five_hour').slice(-400);
  if (h.length > 2) {
    const NS = 'http://www.w3.org/2000/svg', W = 900, H = 120, t1 = Date.now() / 1000, t0 = t1 - 7 * 86400, sv = document.createElementNS(NS, 'svg');
    sv.setAttribute('viewBox', '0 0 ' + W + ' ' + (H + 18)); sv.setAttribute('class', 'um-svg');
    const mk = (n, a, txt) => { const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, a[k]); if (txt) e.textContent = txt; sv.append(e); return e; };
    for (const y of [0, 50, 100]) { mk('line', { x1: 0, x2: W, y1: H - y / 100 * H, y2: H - y / 100 * H, class: 'g' }); if (y) mk('text', { x: 2, y: H - y / 100 * H + 11 }, y + '%'); }
    for (let d = Math.ceil(t0 / 86400) * 86400 - 9 * 3600; d < t1; d += 86400) if (d > t0) mk('text', { x: (d - t0) / (t1 - t0) * W, y: H + 14 }, ymd(d).slice(5, 10));
    for (const x of h) mk('line', { x1: (x[0] - t0) / (t1 - t0) * W, x2: (x[0] - t0) / (t1 - t0) * W, y1: H, y2: H - Math.min(100, x[2]) / 100 * H, class: x[2] >= 85 ? 'b hi' : 'b' }).append(Object.assign(document.createElementNS(NS, 'title'), { textContent: ymd(x[0]) + ' — ' + x[2] + '%' }));
    t.body.append(el('div', 'pn-h', '지난 7일 — 5시간 한도를 쓴 정도'), sv);
  }
}
X4('Claude 구독 한도 — 5시간·한 주 얼마나 썼나', '풀리는 시각 · 이 속도면 언제 다 차나', openUsage);

/* ⑦ 예약 에이전트 + 검토함 (서버 agenttask.py) */
STATUS_EXTRA.push(async sp => {
  let v; try { v = await x4('ag.view', { short: true }); } catch (e) { return; }
  if (!v.new && !v.now) return;
  const s = sp((v.now ? '에이전트 도는 중' : '') + (v.now && v.new ? ' · ' : '') + (v.new ? '검토함 ' + v.new : ''), v.new ? 'wait' : 'on', (v.now ? '「' + v.now + '」 하는 중\n' : '') + '누르면 예약 에이전트·검토함');
  s.style.cursor = 'pointer'; s.onclick = openAgents;
});
const openAgents = () => openPanel('ag', '⏰ 에이전트', '예약 에이전트 · 검토함', agDraw);
const AG_DOW = ['월', '화', '수', '목', '금', '토', '일'];
const agWhen = t => ({ day: '매일 ', weekday: '평일 ', week: '매주 ' + AG_DOW[t.dow] + '요일 ', hours: t.at + ' 부터 ' })[t.every] + (t.every === 'hours' ? t.hours + '시간마다' : t.at);
const AG_EG = [
  ['아침 TODO 모음', '이 저장소에서 최근 일주일 안에 새로 생긴 TODO·FIXME 를 찾아 파일:줄과 함께 중요한 순서로 알려 줘.', 'read'],
  ['로그 오류 훑기', '이 폴더의 로그 파일(*.log, logs 폴더)에서 어제부터 새로 나온 오류를 종류별로 묶고, 원인으로 보이는 코드 자리를 찾아 줘.', 'read'],
  ['주석·문서 맞추기', 'README 와 실제 코드(설정 이름·명령·파일 자리)가 어긋난 곳을 찾아 README 를 고쳐 줘. 확실한 것만.', 'edit'],
];
async function agDraw(t) {
  const call = async (name, b) => { try { const v = await x4(name, b); if (cur === t) agBody(t, v); return v; } catch (e) { toast(e.message); } };
  t.call = call;
  t.bar.append(el('b', '', '예약 에이전트'), pBtn('＋ 새로', '', () => { if (!localRoot()) return; t.form = { every: 'weekday', at: '09:00', mode: 'read', hours: 6, dow: 0, on: true, R: root }; agBody(t, t.v); }), pBtn('모두 확인함', '검토함의 새 결과를 모두 확인한 것으로', () => call('ag.act', { act: 'done', id: '*' })), pBtn('확인한 것 지우기', '검토함에서 확인한 결과를 모두 뺍니다(고친 브랜치가 남은 것은 두고)', () => t.v && !t.v.runs.some(r => r.state === 'done' && !r.branch) ? toast('확인한 결과가 없습니다') : agDel(t, { act: 'droprun', id: '*' }, '확인한 결과를 지웠습니다')), el('span', 'k', '메신저가 켜져 있을 때 돕니다 · Claude 사용량을 씁니다'));
  panelTick(t, 4000, async () => { if (t.form) return; let v; try { v = await x4('ag.view'); } catch (e) { return; } const sig = JSON.stringify([v.tasks, v.runs.map(r => r.id + r.state), v.now, v.queue, v.hold]); if (sig !== t.sig && cur === t && !t.form) agBody(t, v); });
  await call('ag.view', {});
}
async function agDel(t, b, msg, undo) {                    // 묻지 않고 지우고 되돌리기
  undoOff(); const v = await t.call('ag.act', b); if (!v) return; if (!v.undo) { toast(msg); return; }
  toastUndo(msg, async () => { const w = await x4('ag.act', { act: undo || 'undo', id: v.undo }); if (cur === t && !t.form) agBody(t, w); });
}
function agBody(t, v) {
  if (!v) return; t.v = v; t.sig = JSON.stringify([v.tasks, v.runs.map(r => r.id + r.state), v.now, v.queue, v.hold]);
  const B = t.body, top = B.scrollTop; B.replaceChildren();
  if (t.form) B.append(agForm(t));
  if (v.now) { const r = el('div', 'pn-r'); r.append(el('span', 'tag good', '도는 중'), el('span', 'm', v.now.name + (v.now.tools.length ? ' — ' + v.now.tools[v.now.tools.length - 1] : '')), el('span', 'k', Math.round(Date.now() / 1000 - v.now.t) + '초'), pBtn('멈추기', '', () => t.call('ag.act', { act: 'stop' }))); B.append(r); }
  if (v.queue.length && !v.now && v.hold) B.append(el('div', 'tl-more', '구독 5시간 한도를 ' + v.hold + '% 써서 예약 ' + v.queue.length + '개를 미뤘습니다 — 풀리면 돕니다'));
  B.append(el('div', 'pn-h', '정해 둔 일 ' + v.tasks.length + '개'));
  if (!v.tasks.length) B.append(el('div', 'tl-more', '아직 없습니다 — 「＋ 새로」로 매일 아침 시킬 일을 넣어 보세요'));
  for (const k of v.tasks) {
    const r = el('div', 'pn-r'), ck = el('input'), m = el('div', 'm'); ck.type = 'checkbox'; ck.checked = k.on; ck.title = '켜기·끄기'; ck.onchange = () => t.call('ag.act', { act: ck.checked ? 'on' : 'off', id: k.id });
    m.append(el('b', '', k.name), el('div', 'k', agWhen(k) + ' · ' + k.root.split(/[\\/]/).pop() + (k.on ? ' · 다음 ' + ymd(k.next).slice(5) : ' · 꺼짐') + (k.model ? ' · ' + k.model : '')));
    const R = roots.find(x => x.path === k.root);
    r.append(ck, el('span', 'tag ' + (k.mode === 'edit' ? 'warn' : ''), k.mode === 'edit' ? '고치기' : '보고만'), m, pBtn('▶ 지금', '', () => t.call('ag.act', { act: 'run', id: k.id })), pBtn('고침', '내용 바꾸기', () => { if (!R) { toast('작업 폴더 목록에 없는 폴더입니다'); return; } t.form = Object.assign({}, k, { R }); agBody(t, t.v); }), pBtn('지우기', '검토함의 결과는 남습니다', () => agDel(t, { act: 'drop', id: k.id }, '「' + k.name + '」 을(를) 지웠습니다')));
    B.append(r);
  }
  const box = v.runs.filter(r => r.state !== 'quiet'), quiet = v.runs.length - box.length;
  B.append(el('div', 'pn-h', '검토함' + (v.new ? ' — 새 결과 ' + v.new + '개' : '')));
  if (!box.length) B.append(el('div', 'tl-more', '결과가 없습니다'));
  for (const x of box) {
    const r = el('div', 'pn-r'), m = el('div', 'm'), tx = el('div', 'pn-t', x.text), open = x.state === 'new' || (t.openRun === x.id);
    tx.hidden = !open; m.append(el('b', '', x.name), el('div', 'k', ymd(x.t) + ' · ' + x.root.split(/[\\/]/).pop() + ' · ' + Math.round((x.ms || 0) / 1000) + '초' + (x.dropped ? ' · 고친 것 버림' : x.branch ? ' · ' + x.branch : '')));
    if (x.stat) m.append(Object.assign(el('div', 'pn-t', x.stat.trim()), { style: 'font-family:var(--mono);font-size:12px' })); m.append(tx);
    const R = roots.find(q => q.path === x.root), ac = el('div');
    if (x.branch) ac.append(pBtn('diff 보기', '', async () => { try { const d = await x4('ag.act', { act: 'diff', id: x.id }); await loadMonaco(); openPanel('agd', '≠ ' + x.name, x.branch, agDiff, { diff: d.diff }); } catch (e) { toast(e.message); } }),
      pBtn('합치기…', '터미널에서 git merge', () => { if (!R) { toast('작업 폴더 목록에 없는 폴더입니다'); return; } if (confirm('지금 브랜치에 합칩니다:\n\ngit merge --no-ff ' + x.branch)) runCfg({ name: '합치기', cmd: 'git merge --no-ff "' + x.branch + '"' }, R); }),
      pBtn('버리기', '고친 브랜치를 지웁니다', () => agDel(t, { act: 'discard', id: x.id }, '브랜치를 버렸습니다 — ' + x.branch, 'undiscard')));
    if (x.ok) ac.append(pBtn('claude 로', '이 결과를 claude 터미널 입력 칸에', () => toClaude('예약 에이전트 「' + x.name + '」 결과입니다. 이어서 봐 주세요:\n' + x.text.slice(0, 6000))));
    ac.append(x.state === 'new' ? pBtn('확인함', '', () => t.call('ag.act', { act: 'done', id: x.id })) : pBtn(open ? '접기' : '펴기', '', () => { t.openRun = open ? '' : x.id; agBody(t, t.v); }));
    ac.append(pBtn('지우기', '검토함에서 이 결과를 뺍니다' + (x.branch ? '(고친 브랜치는 남습니다)' : ''), () => agDel(t, { act: 'droprun', id: x.id }, '결과를 지웠습니다 — ' + x.name + (x.branch ? ' · 브랜치 ' + x.branch + ' 는 남아 있습니다' : ''))));
    r.append(el('span', 'tag ' + (!x.ok ? 'bad' : x.state === 'new' ? 'good' : ''), !x.ok ? '안 됨' : x.state === 'new' ? '새 결과' : '확인함'), m, ac); B.append(r);
  }
  if (quiet) B.append(el('div', 'tl-more', '할 말이 없어 안 쌓은 것 ' + quiet + '번'));
  B.scrollTop = top; if (!t.form) loadStatus();
}
function agDiff(t) {
  t.bar.append(el('b', '', t.label)); const p = el('div', 'pn-t'); p.style.fontFamily = 'var(--mono)';
  for (const l of t.diff.split('\n')) p.append(el('div', /^\+(?!\+\+ )/.test(l) ? 'ag-p' : /^-(?!-- )/.test(l) ? 'ag-m' : /^(diff|@@)/.test(l) ? 'k' : '', l || ' '));
  t.body.append(p);
}
function agForm(t) {
  const f = t.form, d = el('div', 'ag-f'), nm = el('input'), pr = el('textarea'), ev = el('select'), tm = el('input'), dw = el('select'), hr = el('input'), md = el('select'), ml = el('select');
  const opt = (s, xs, v) => { for (const [k, n] of xs) { const o = el('option', '', n); o.value = k; s.append(o); } s.value = v; };
  nm.placeholder = '이름'; nm.value = f.name || ''; pr.placeholder = '시킬 일 — 무엇을 보고 무엇을 알려 줄지'; pr.value = f.prompt || ''; pr.rows = 5;
  opt(ev, [['weekday', '평일'], ['day', '매일'], ['week', '매주'], ['hours', '몇 시간마다']], f.every); tm.type = 'time'; tm.value = f.at; opt(dw, AG_DOW.map((x, i) => [i, x + '요일']), f.dow);
  hr.type = 'number'; hr.min = 1; hr.max = 24; hr.value = f.hours; hr.title = '시간마다'; opt(md, [['read', '보고만(읽기)'], ['edit', '고치기(따로 브랜치로)']], f.mode); opt(ml, [['', '기본 모델'], ['haiku', 'haiku(가볍게)']], f.model || '');
  const vis = () => { dw.hidden = ev.value !== 'week'; hr.hidden = ev.value !== 'hours'; }; ev.onchange = vis; vis();
  const r1 = el('div'), r2 = el('div'), eg = el('div', 'k'); r1.append(nm, ev, dw, tm, hr, md, ml, el('span', 'k', ' ' + f.R.name));
  r2.append(pBtn(f.id ? '저장' : '넣기', '', async () => {
    let v; try { v = await x4('ag.put', { root: f.R.key, task: { id: f.id, name: nm.value, prompt: pr.value, every: ev.value, at: tm.value, dow: +dw.value, hours: +hr.value, mode: md.value, model: ml.value, on: f.on } }); } catch (e) { toast(e.message); return; }
    t.form = null; agBody(t, v);
  }), pBtn('그만', '', () => { t.form = null; agBody(t, t.v); }));
  eg.append('보기: ', ...AG_EG.map(([n, p, m]) => pBtn(n, p, () => { nm.value = n; pr.value = p; md.value = m; })));
  d.append(r1, pr, eg, r2); return d;
}
X4('예약 에이전트 — 정해 둔 때에 claude 에게 시키기 · 검토함', '매일·평일·매주 · 보고만/고치기(따로 브랜치)', openAgents);

/* ⑨ 스펙 3단 문서 — 요구 → 설계 → 할 일 (서버 specdoc.py) */
async function openSpec() {
  const R = localRoot(); if (!R) return;
  await openPanel('sp' + R.key, '▤ 스펙', '스펙 문서 — ' + R.name, spDraw, { R });
}
async function spLoad(t) { try { t.list = (await x4('sp.view', { root: t.R.key })).list; } catch (e) { toast(e.message); return; } if (cur === t) panelShow(t); }
function spDraw(t) {
  const list = t.list || []; if (!t.list) { spLoad(t); return; }
  const s = list.find(x => x.name === t.pick) || list[0];
  t.bar.append(el('b', '', '스펙'));
  if (list.length) { const sel = el('select'); for (const x of list) { const o = el('option', '', x.title); o.value = x.name; sel.append(o); } sel.value = s.name; sel.onchange = () => { t.pick = sel.value; panelShow(t); }; t.bar.append(sel); }
  const fast = el('select'); for (const [v, n] of [['', '기본 모델'], ['1', 'haiku(가볍게)']]) { const o = el('option', '', n); o.value = v; fast.append(o); } fast.value = t.fast || ''; fast.onchange = () => { t.fast = fast.value; };
  t.bar.append(pBtn('＋ 새 스펙', '', () => { t.form = !t.form; panelShow(t); }), ...(s ? [pBtn('고침', '이름·바라는 것 바꾸기', () => { t.form = { s }; panelShow(t); }), pBtn('지우기', '문서까지 휴지통으로(30일)', () => t.run ? toast('쓰는 중입니다 — 먼저 멈춰 주세요') : root !== t.R ? toast('왼쪽에서 「' + t.R.name + '」 폴더를 고른 뒤 지워 주세요') : treeTrash([s.stages[0].path.replace(/\/[^/]+$/, '')], () => spLoad(t)))] : []), fast, pBtn('↻', '다시 읽기', () => spLoad(t)), el('span', 'k', t.stat || ''));
  if (t.form) {
    const f = el('div', 'ag-f'), nm = el('input'), id = el('textarea'), r = el('div'); nm.placeholder = '이름 — 예: 주문 검색'; id.placeholder = '바라는 것 — 무엇이 어떻게 되면 좋은지 편하게'; id.rows = 5; const E = t.form.s; if (E) { nm.value = E.title; id.value = E.idea; }
    r.append(E ? pBtn('저장', '쓴 문서는 그대로 둡니다', async () => { try { t.list = (await x4('sp.edit', { root: t.R.key, name: E.name, title: nm.value, idea: id.value })).list; } catch (e) { toast(e.message); return; } t.form = false; t.pick = E.name; panelShow(t); toast('고쳤습니다 — 문서에도 넣으려면 「다시 쓰기…」'); }) : pBtn('만들기', '만들고 요구 초안을 씁니다', async () => { let v; try { v = await x4('sp.new', { root: t.R.key, title: nm.value, idea: id.value }); } catch (e) { toast(e.message); return; } t.form = false; t.pick = v.name; await spLoad(t); spMake(t, v.name, 'requirements', ''); }), pBtn('그만', '', () => { t.form = false; panelShow(t); }));
    f.append(nm, id, r); t.body.append(f);
  }
  if (!s) { if (!t.form) t.body.append(el('div', 'tl-more', '아직 없습니다 — 「＋ 새 스펙」에 바라는 것을 적으면 요구 → 설계 → 할 일 순서로 문서를 만듭니다')); return; }
  t.body.append(el('div', 'tl-more', s.idea.slice(0, 400)));
  for (const g of s.stages) {
    const h = el('div', 'pn-r'), m = el('div', 'm'), run = t.run && t.run.name === s.name && t.run.stage === g.id;
    const [tag, cls] = run ? ['쓰는 중', 'warn'] : !g.has ? ['없음', ''] : g.ok ? ['확인함', 'good'] : g.changed ? ['확인 뒤 고침', 'warn'] : ['초안', 'warn'];
    m.append(el('b', '', g.name), el('div', 'k', g.has ? g.path : g.can ? '아직 안 썼습니다' : '앞 단계를 확인하면 쓸 수 있습니다')); if (g.stale) m.append(el('div', 'k', '⚠ 이 문서를 쓴 뒤 앞 문서가 바뀌었습니다'));
    h.append(el('span', 'tag ' + cls, tag), m);
    if (run) h.append(pBtn('멈추기', '', () => post('/api/ide/ai', { id: t.run.id, stop: true }).catch(() => {})));
    else if (!t.run && g.can) h.append(pBtn(g.has ? '다시 쓰기…' : '초안 쓰기', g.has ? '고쳐 달라는 말을 적으면 claude 가 고쳐 씁니다' : 'claude 가 코드를 읽고 씁니다(파일은 안 고침)', async () => {
      let note = ''; if (g.has) { note = await askText('「' + g.name + '」 을(를) 어떻게 고칠까요?', '', { multi: true }); if (note == null) return; }
      spMake(t, s.name, g.id, note);
    }));
    if (g.has) h.append(pBtn('열기', '', () => openFile(g.path, false, 0, t.R)), pBtn(g.ok ? '확인 풀기' : '확인', g.ok ? '' : '지금 내용으로 확정하고 다음 단계로', async () => { try { t.list = (await x4('sp.ok', { root: t.R.key, name: s.name, stage: g.id, on: !g.ok })).list; } catch (e) { toast(e.message); return; } panelShow(t); }));
    t.body.append(h);
    if (g.has && !g.ok && g.id !== 'tasks') t.body.append(el('div', 'pn-t', g.text));
  }
  const tk = s.tasks; if (!tk.length) return;
  const ok = s.stages[2].ok;
  const th = el('div', 'pn-h', '할 일 ' + tk.filter(x => x.done).length + '/' + tk.length + (ok ? '' : ' — 확인하면 시작할 수 있습니다')); t.body.append(th);
  if (ok && tk.some(x => !x.done)) th.append(pBtn('나눠서 동시에…', '남은 할 일을 하나씩 떨어진 작업 공간의 claude 여럿에게', () => openPlan(s.stages[2].text, s.title, '먼저 이 문서들을 읽고 그대로 따릅니다(문서는 고치지 않음). 커밋 안 된 문서는 작업 공간에 없으니 아래 내용을 씁니다.\n\n[요구]\n' + s.stages[0].text.slice(0, 1600) + '\n\n[설계]\n' + s.stages[1].text.slice(0, 2200))));
  for (const k of tk) {
    const r = el('div', 'pn-r'), c = el('input'), m = el('div', 'm'); c.type = 'checkbox'; c.checked = k.done; c.disabled = !k.box; if (k.done) r.style.opacity = .55;
    c.onchange = async () => { try { t.list = (await x4('sp.tick', { root: t.R.key, name: s.name, n: k.n, done: c.checked })).list; } catch (e) { toast(e.message); } panelShow(t); };
    m.append(el('b', '', k.n + '. ' + k.title)); if (k.detail && !k.done) m.append(Object.assign(el('div', 'k', k.detail.replace(/^ {2}/gm, '')), { style: 'white-space:pre-wrap' }));
    r.append(c, m); if (ok && !k.done) r.append(pBtn('claude 로', '이 일만 claude 터미널 입력 칸에', async () => { try { toClaude((await x4('sp.task', { root: t.R.key, name: s.name, n: k.n })).text); } catch (e) { toast(e.message); } }));
    t.body.append(r);
  }
}
async function spMake(t, name, stage, note) {
  let v; try { v = await x4('sp.make', { root: t.R.key, name, stage, note, fast: !!t.fast }); } catch (e) { toast(e.message); return; }
  t.run = { id: v.id, name, stage }; t.stat = '쓰는 중…'; if (cur === t) panelShow(t);
  for (;;) {
    await new Promise(r => setTimeout(r, 1000));
    let q; try { q = await x4('sp.result', { id: v.id }); } catch (e) { t.run = null; t.stat = e.message.slice(0, 200); toast(e.message); break; }
    if (q.state === 'done') { t.run = null; t.stat = ''; dirCache = {}; drawTree(); break; }
    t.stat = '쓰는 중… ' + q.sec + '초' + (q.tools.length ? ' · ' + q.tools[q.tools.length - 1] : ''); if (cur === t) t.bar.lastChild.textContent = t.stat;
  }
  await spLoad(t);
}
X4('스펙 문서 — 요구 → 설계 → 할 일', '단계마다 claude 초안 · 고치고 확인 · .claude/specs/', openSpec);

/* ⑫ cron · 큐 모니터 (서버 cronmon.py — 읽기만) */
const CR_ST = { ok: ['돌았음', 'good'], err: ['오류 줄', 'bad'], late: ['빠진 듯', 'bad'], wait: ['차례', 'warn'], nolog: ['로그 없음', 'warn'], unknown: ['모름', ''], boot: ['켜질 때', ''], bad: ['표기 이상', 'bad'] };
async function openCron() {
  if (!root) { toast('왼쪽에서 작업 폴더를 먼저 고르세요'); return; }
  await openPanel('cr' + root.key, '◴ cron', 'cron · 큐 — ' + root.name, crDraw, { R: root });
}
const crAgo = s => { const d = Math.max(0, Date.now() / 1000 - s); return d < 90 ? '방금' : d < 5400 ? Math.round(d / 60) + '분 전' : d < 129600 ? Math.round(d / 3600) + '시간 전' : Math.round(d / 86400) + '일 전'; };
async function crDraw(t) {
  const stat = el('span', 'k', ''), only = el('input'), lb = el('label'); only.type = 'checkbox'; only.checked = !!t.only; lb.append(only, ' 볼 것만'); only.onchange = () => { t.only = only.checked; show_(); };
  t.bar.append(el('b', '', 'cron · 큐'), pBtn('↻', '다시 읽기', () => load()), lb, stat);
  const show_ = () => {
    const v = t.v, B = t.body; B.replaceChildren(); if (!v) return;
    B.append(el('div', 'pn-h', 'cron ' + v.jobs.length + '줄 — ' + v.where));
    if (!v.jobs.length) B.append(el('div', 'tl-more', t.R.kind === 'remote' ? '이 계정의 crontab 과 /etc/cron.d 에서 읽을 수 있는 줄이 없습니다' : '폴더 안에 crontab 파일이 없습니다 — 서버의 cron 은 왼쪽 「원격(SSH)」 폴더를 고르고 여세요'));
    const order = { late: 0, err: 1, bad: 2, nolog: 3, wait: 4, ok: 5, unknown: 6, boot: 7 };
    for (const j of v.jobs.slice().sort((a, b) => order[a.state] - order[b.state])) {
      if (t.only && order[j.state] > 3) continue;
      const r = el('div', 'pn-r'), m = el('div', 'm'), [n, c] = CR_ST[j.state];
      m.append(el('b', '', j.note || j.name), el('div', 'k', j.expr + ' · ' + (j.note ? j.name + ' · ' : '') + (j.user ? j.user + ' · ' : '') + j.src + ':' + j.line), el('div', 'k', (j.last ? '마지막 ' + ymd(j.last).slice(5) + ' (' + crAgo(j.last) + ')' : '마지막 모름') + (j.prev ? ' · 지난 차례 ' + ymd(j.prev).slice(5) : '') + (j.next ? ' · 다음 ' + ymd(j.next).slice(5) : '')));
      if (j.why) m.append(el('div', '', j.why));
      if (j.errs.length) m.append(Object.assign(el('div', 'pn-t err', j.errs.join('\n')), { style: 'font-family:var(--mono);font-size:12px' }));
      const more = el('div', 'pn-t', j.cmd + (j.log ? '\n로그: ' + j.log : '') + (j.tail && j.tail.length ? '\n\n' + j.tail.join('\n') : '')); more.style.fontFamily = 'var(--mono)'; more.hidden = true; m.append(more);
      r.append(el('span', 'tag ' + c, n), m);
      if (j.script) r.append(pBtn('코드', j.script, e => { e.stopPropagation(); openFile(j.script, false, 0, t.R); }));
      if (j.errs.length || j.state === 'late') r.append(pBtn('claude 로', '이 줄과 로그 끝을 claude 터미널 입력 칸에', e => { e.stopPropagation(); toClaude('cron 작업을 봐 주세요. 원인을 찾아 설명하고, 고치기 전에 물어봐 주세요.\n' + j.expr + ' ' + j.cmd + '\n상태: ' + j.why + (j.tail ? '\n로그 끝(' + j.log + '):\n' + j.tail.concat(j.errs).join('\n') : '')); }));
      r.title = '누르면 명령과 로그 끝'; r.onclick = () => { more.hidden = !more.hidden; }; B.append(r);
    }
    B.append(el('div', 'pn-h', '큐'));
    if (!t.qs.length) B.append(el('div', 'tl-more', '열어 둔 DB 탭에서 찾습니다 — MySQL 연결이나 SQLite 파일을 먼저 열고 ↻'));
    for (const [name, q] of t.qs) {
      if (q.error) { B.append(el('div', 'tl-more', name + ' — ' + q.error)); continue; }
      if (!q.list.length) { B.append(el('div', 'tl-more', name + ' — 큐 표(jobs·failed_jobs·messenger_messages)가 없습니다')); continue; }
      for (const x of q.list) {
        if (x.kind === 'skip') continue;
        if (x.kind === 'failed') { const r = el('div', 'pn-r'), m = el('div', 'm'); m.append(el('b', '', '실패 ' + x.count + '건'), el('div', 'k', name + ' · ' + x.table + (x.last ? ' · 마지막 ' + x.last : ''))); if (x.rows.length) m.append(Object.assign(el('div', 'pn-t', x.rows.map(z => z[1] + ' [' + z[0] + '] ' + z[2].split('\n')[0]).join('\n')), { style: 'font-family:var(--mono);font-size:12px' })); r.append(el('span', 'tag ' + (x.count ? 'bad' : 'good'), x.count ? '실패' : '없음'), m); B.append(r); continue; }
        if (!x.queues.length) B.append(el('div', 'tl-more', name + ' · ' + x.table + ' — 비어 있음'));
        for (const z of x.queues) { const r = el('div', 'pn-r'), m = el('div', 'm'), old = z.wait > 600; m.append(el('b', '', z.name + ' — ' + z.count + '개'), el('div', 'k', name + ' · ' + x.table + ' · 하는 중 ' + z.busy + (z.wait ? ' · 가장 오래 기다린 것 ' + Math.round(z.wait / 60) + '분' : z.since ? ' · 가장 오래된 것 ' + z.since : '') + (z.tries > 1 ? ' · 많게는 ' + z.tries + '번 시도' : ''))); r.append(el('span', 'tag ' + (old ? 'bad' : 'good'), old ? '밀림' : '큐'), m); B.append(r); }
      }
    }
  };
  const load = async () => {
    if (t.busy) return; t.busy = true; stat.textContent = '읽는 중…';
    try { t.v = await x4('cr.view', { root: t.R.key }); stat.textContent = ''; } catch (e) { stat.textContent = e.message; }
    t.qs = [];
    for (const d of tabs.filter(x => x.kind === 'db')) { try { t.qs.push([d.tab, await x4('cr.queue', dbBody(d))]); } catch (e) { t.qs.push([d.tab, { error: e.message }]); } }
    t.busy = false; if (cur === t) show_();
  };
  t.qs = t.qs || []; t.reload = load; if (t.v) show_();
  panelTick(t, 60000, () => t.reload());
  await load();
}
X4('cron · 큐 모니터 — 마지막 실행 · 빠진 실행 · 밀린 큐', 'crontab 파일 또는 원격(SSH) 서버 · 읽기만', openCron);

/* 프로세스 (12-16, 서버 procs.py) — 개발 서버·큐 워커·npm dev 를 한곳에서 켜고 끄고 출력 보기 */
const PR_ST = { on: ['도는 중', 'good'], off: ['꺼짐', ''], fell: ['저절로 꺼짐', 'bad'] };
async function openProcs() {
  const R = localRoot(); if (!R) return;
  await openPanel('pr' + R.key, '▷ 프로세스', '프로세스 — ' + R.name, prDraw, { R });
}
async function prDraw(t) {
  const stat = el('span', 'k', '읽는 중…'), only = el('input'), lb = el('label'); only.type = 'checkbox'; only.checked = !!t.only; lb.append(only, ' 오류 줄만'); lb.title = '아래 출력에서 오류처럼 보이는 줄만';
  const list = el('div'), head = el('div', 'pn-h'), out = el('pre', 'pn-t pr-log'); out.tabIndex = 0;
  t.body.append(list, head, out); t.body.classList.add('pr-body');
  t.at = 0; t.text = '';
  const act = async (a, id) => { stat.textContent = '…'; try { t.v = await x4('pr.act', { root: t.R.key, act: a, id }); if (id && a !== 'auto' && a !== 'noauto') { t.pick = a === 'drop' ? '' : id; t.at = 0; t.text = ''; } } catch (e) { toast(e.message); } show_(); await log(); };
  const put = async o => { try { t.v = await x4('pr.put', Object.assign({ root: t.R.key }, o)); t.pick = t.v.id; t.at = 0; t.text = ''; } catch (e) { toast(e.message); } show_(); await log(); };
  const add = async x => {
    const cmd = await askText('명령 — ' + t.R.path + ' 에서 계속 켜 둡니다 (예: php artisan serve · npm run dev)', x ? x.cmd : ''); if (!cmd || !cmd.trim()) return;
    const name = await askText('이름', x ? x.name : cmd.trim().slice(0, 30)); if (name == null) return;
    await put({ id: x && x.id, cmd: cmd.trim(), name: name.trim(), start: !x });
    if (x && x.state === 'on' && x.cmd !== cmd.trim()) toast('바꾼 명령은 「다시」 를 누르면 적용됩니다');
  };
  t.bar.append(el('b', '', '프로세스'), pBtn('▶ 모두', '이 폴더의 것을 모두 켭니다', () => act('allon')), pBtn('■ 모두', '이 폴더의 것을 모두 끕니다', () => act('alloff')), pBtn('＋', '명령 더하기', () => add()), lb, stat);
  const paint = () => {
    const stick = out.scrollHeight - out.scrollTop - out.clientHeight < 40, rx = /\b(error|exception|fatal|failed|fail|panic|traceback|unhandled|EADDRINUSE|SQLSTATE)\b|오류|실패/i, no = /\b(0|no) (errors?|fail(ed|ures?)?)\b|\berrors?: 0\b/i;
    const frag = document.createDocumentFragment();
    for (const ln of t.text.split('\n')) { const bad = rx.test(ln) && !no.test(ln) && !ln.startsWith('── '); if (t.only && !bad) continue; const d = el('div', bad ? 'bad' : ln.startsWith('── ') ? 'k' : '', ln || ' '); frag.append(d); }
    out.replaceChildren(frag); if (stick || t.jump) { out.scrollTop = out.scrollHeight; t.jump = false; }
  };
  only.onchange = () => { t.only = only.checked; t.jump = true; paint(); };
  const show_ = () => {
    const v = t.v; if (!v) return; list.replaceChildren();
    const on = v.list.filter(x => x.state === 'on').length; stat.textContent = v.list.length ? on + '/' + v.list.length + ' 도는 중' : '';
    if (!v.list.some(x => x.id === t.pick)) { t.pick = (v.list.find(x => x.state !== 'off') || v.list[0] || {}).id || ''; t.at = 0; t.text = ''; }
    for (const x of v.list) {
      const r = el('div', 'pn-r' + (x.id === t.pick ? ' on' : '')), m = el('div', 'm'), [n, c] = PR_ST[x.state], k = el('div', 'k', x.cmd);
      const top = el('div'); top.append(el('b', '', x.name));
      for (const p of x.ports) { const a = el('a', '', ':' + p); a.href = 'http://127.0.0.1:' + p + '/'; a.target = '_blank'; a.rel = 'noopener'; a.title = '브라우저로 열기'; a.onclick = e => e.stopPropagation(); top.append(' ', a); }
      m.append(top, k);
      const why = [];
      if (x.state === 'on') why.push(crAgo(x.at) + (crAgo(x.at) === '방금' ? ' 켬' : '부터'));
      if (x.state === 'fell') why.push(crAgo(x.at) + ' 꺼짐' + (x.code != null ? ' (종료 코드 ' + x.code + ')' : x.lost ? ' — 메신저가 다시 뜬 사이에' : '') + (x.gave_up ? ' · 자꾸 꺼져서 다시 켜기를 그만뒀습니다' : x.auto ? ' · 곧 다시 켭니다' : ''));
      if (why.length) m.append(el('div', 'k', why.join(' · ')));
      if (x.stale) { const w = el('div', 'pr-stale', '코드가 바뀌었습니다 — ' + x.stale + ' · 다시 켜야 새 코드로 돕니다'); w.title = '이 명령은 켤 때 읽은 코드를 계속 씁니다. 하던 일을 끊을 수 있어 저절로 다시 켜지는 않습니다'; m.append(w); }
      if (x.err) m.append(Object.assign(el('div', 'k pr-err', '오류 줄 ' + x.errs + ' · ' + x.err), { title: x.err }));
      const b = (tx, ti, a) => pBtn(tx, ti, e => { e.stopPropagation(); act(a, x.id); });
      r.append(el('span', 'tag ' + c, n), m);
      if (x.state === 'on') r.append(b('다시', '껐다가 다시 켭니다', 'restart'), b('끄기', '이 명령과 그 아래 프로세스를 끕니다', 'stop')); else r.append(b('켜기', '켭니다 — 출력은 새로 시작', 'start'));
      const au = b(x.auto ? '저절로 켜기 ✓' : '저절로 켜기', '저절로 꺼지면 다시 켭니다(5분에 다섯 번 꺼지면 그만). PC 를 껐다 켠 뒤에는 켜지 않습니다', x.auto ? 'noauto' : 'auto'); au.setAttribute('aria-pressed', String(x.auto)); r.append(au);
      r.append(pBtn('✎', '이름·명령 고치기', e => { e.stopPropagation(); add(x); }), pBtn('×', '목록에서 빼기(돌고 있으면 끕니다)', e => { e.stopPropagation(); if (confirm('「' + x.name + '」 을(를) 목록에서 뺄까요?' + (x.state === 'on' ? ' 돌고 있는 것도 끕니다.' : ''))) act('drop', x.id); }));
      r.title = '누르면 아래에 출력'; r.onclick = () => { t.pick = x.id; t.at = 0; t.text = ''; t.jump = true; show_(); log(); };
      list.append(r);
    }
    if (!v.list.length && !v.suggest.length) list.append(el('div', 'tl-more', '계속 켜 둘 명령이 없습니다 — ＋ 로 더하세요(개발 서버·큐 워커·npm run dev)'));
    if (v.suggest.length) {
      list.append(el('div', 'pn-h', '이 폴더에서 찾은 것'));
      for (const s of v.suggest) { const r = el('div', 'pn-r'), m = el('div', 'm'); m.append(el('b', '', s.name), el('div', 'k', s.cmd + ' · ' + s.why)); r.append(m, pBtn('더하고 켜기', s.cmd, () => put({ cmd: s.cmd, name: s.name, start: true }))); list.append(r); }
    }
    if (v.others.length) list.append(el('div', 'tl-more', '다른 폴더에서 도는 것 — ' + v.others.map(o => o.name + ' (' + o.root.replace(/\\/g, '/').split('/').pop() + ')').join(' · ')));
    const p = v.list.find(x => x.id === t.pick); head.replaceChildren(); head.hidden = out.hidden = !p;
    if (p) head.append(el('span', '', p.name + ' 출력'), el('span', 'g'), pBtn('claude 로', '상태와 출력 끝을 claude 터미널 입력 칸에', () => toClaude('계속 켜 둔 프로세스를 봐 주세요. 원인을 찾아 설명하고, 고치기 전에 물어봐 주세요.\n명령: ' + p.cmd + '\n상태: ' + PR_ST[p.state][0] + (p.code != null ? ' (종료 코드 ' + p.code + ')' : '') + '\n출력 끝:\n' + t.text.trim().split('\n').slice(-60).join('\n'))));
  };
  const log = async () => {
    if (!t.pick || t.logging) return; t.logging = true; const id = t.pick;
    try { const r = await x4('pr.log', { id, at: t.at }); if (id === t.pick) { const ch = r.reset || r.text; t.text = ((r.reset ? '' : t.text) + r.text).slice(-400000); t.at = r.at; if (ch) paint(); } } catch (e) { out.textContent = e.message; }
    t.logging = false; if (id !== t.pick) log();
  };
  t.reload = async () => { if (t.busy) return; t.busy = true; try { t.v = await x4('pr.view', { root: t.R.key }); show_(); } catch (e) { stat.textContent = e.message; } t.busy = false; await log(); };
  t.logNow = log; t.jump = true;
  panelTick(t, 1500, () => { t.n = (t.n || 0) + 1; t.n % 3 ? t.logNow() : t.reload(); });
  if (t.v) show_();
  await t.reload();
}
STATUS_EXTRA.push(async sp => {
  let v; try { v = await x4('pr.view', { short: true }); } catch (e) { return; }
  if (v.fell) sp('프로세스 꺼짐 ' + v.fell, 'hi', '켜 둔 프로세스가 저절로 꺼졌습니다 — 명령 찾기 「프로세스」'); else if (v.on) sp('프로세스 ' + v.on, '', '작업대가 켜 둔 개발 서버·큐 워커');
});
X4('프로세스 — 개발 서버 · 큐 워커 · npm dev 켜고 끄기', '출력 · 포트 · 저절로 다시 켜기 · 코드 바뀜 알림', openProcs);

/* ⑭ 리팩터링 미리 보기 — 이름 바꾸기(언어 서버 + 글자만 같은 곳) · Rector diff (서버 rectorprev.py) */
function rnSplit(m, te) {                                                       // 여러 줄을 한 덩어리로 주는 서버(jdtls)의 고침 → 낱말 하나씩, 보고 고를 수 있게
  const was = m.getValueInRange(te.range), a = was.split(/([^\p{L}\p{N}_$]+)/u), b = te.text.split(/([^\p{L}\p{N}_$]+)/u); if (a.length < 2 || a.length !== b.length || a.some((x, i) => i % 2 && x !== b[i])) return [[te.range, te.text]];
  const out = [], base = m.getOffsetAt(monaco.Range.getStartPosition(te.range)); let o = base; a.forEach((x, i) => { if (x !== b[i]) out.push([monaco.Range.fromPositions(m.getPositionAt(o), m.getPositionAt(o + x.length)), b[i]]); o += x.length; }); return out;
}
async function renamePreview(ed) {
  ed = ed || editor; const m = ed && ed.getModel(), f = m && fileOfModel(m), pos = ed && ed.getPosition(), w = f && m.getWordAtPosition(pos);
  if (!w) { toast('바꿀 이름 위에 커서를 두고 부르세요'); return; }
  const R = roots.find(x => x.path === f.rootPath); if (!R) return;
  if (f.r.lang === 'php' && R.kind !== 'remote' && await phpRename(ed, R, f, pos, w.word)) return;
  const old = w.word.replace(/^\$/, ''), nn = await askText('「' + old + '」 의 새 이름 — 바뀔 곳을 먼저 보여 줍니다', old);
  if (!nn || nn === old) return;
  if (!/^[\p{L}_][\p{L}\p{N}_]*$/u.test(nn)) { toast('이름으로 쓸 수 없는 글자가 있습니다'); return; }
  toast('바뀔 곳을 찾는 중…');
  const hits = [], seen = new Set(); let note = '', moves = [];
  const add = (g, rg, text, lsp) => {
    const k = g.path + ':' + rg.startLineNumber + ':' + rg.startColumn; if (seen.has(k)) return; seen.add(k);
    hits.push({ f: g, rg, text, was: g.model.getValueInRange(rg), lsp, on: lsp, line: g.model.getLineContent(rg.startLineNumber) });
  };
  const g0 = await lspReady(m);
  if (g0 && g0.lsp.caps.renameProvider) {
    try {
      const r = await lspReq(g0.lsp, 'textDocument/rename', { textDocument: { uri: g0.lspUri }, position: lspPos(pos), newName: nn }, 30000), we = await lspWsEdit(g0, r); if (f.r.lang === 'csharp') csMoves(we, { word: old }, nn); moves = we.moves || []; if (moves.length) note = '파일 이름도 ' + moves.map(x => x[1].split('/').pop()).join(', ') + ' (으)로 바꿉니다';
      if (we.rejectReason) note = we.rejectReason;
      for (const e of we.edits) { const g = fileOfModel(monaco.editor.getModel(e.resource)); if (g) for (const x of rnSplit(g.model, e.textEdit)) add(g, x[0], x[1], true); }
    } catch (e) { note = e.message; }
  } else note = '이 파일은 언어 서버의 이름 바꾸기가 없어 글자만 같은 곳을 보여 줍니다';
  let more = false;
  try {
    const v = R.kind === 'remote' ? { items: [{ path: f.path }] } : await get('/api/ide/find', { root: R.key, q: old, mode: 'text', case: 1, word: 1, re: '' }); more = v.more || v.cut;
    const web = LSP_GROUP[f.r.lang] === 'ts' ? /\.([mc]?[jt]sx?|vue|svelte|astro|html?|json|mdx?)$/i : f.r.lang === 'go' ? /\.(go|tmpl|gohtml|gotmpl|ya?ml|json|md)$/i : f.r.lang === 'rust' ? /\.(rs|toml|md)$/i : f.r.lang === 'java' ? /\.(java|kt|groovy|xml|jsp|ya?ml|properties|gradle|md)$/i : f.r.lang === 'csharp' ? /\.(cs|razor|cshtml|xaml|csproj|props|json|md)$/i : null;                  // JS·TS 이름을 PHP 의 같은 글자와 섞지 않는다
    for (const p of new Set([f.path].concat(v.items.map(i => i.path).filter(p => !web || web.test(p))))) {
      const g = await loadFile(R, p, true); if (!g || !g.model) continue;
      if (!tabs.some(x => x.id === fid(R.path, p)) && !isDirty(g)) await refreshQuiet(g);
      for (const x of g.model.getValue().matchAll(findRx(old, { word: true, case: true }))) { const a = g.model.getPositionAt(x.index), b = g.model.getPositionAt(x.index + x[0].length), rg = new monaco.Range(a.lineNumber, a.column, b.lineNumber, b.column);
        if (!hits.some(h => h.lsp && h.f === g && monaco.Range.areIntersecting(h.rg, rg))) add(g, rg, nn, false); }
    }
  } catch (e) { note = (note ? note + ' · ' : '') + e.message; }
  if (!hits.length) { toast(note || '바뀔 곳이 없습니다'); return; }
  await openPanel('rn', '⇄ 이름 바꾸기', old + ' → ' + nn, rnDraw, { R, old, nn, hits, note, more, after: moves.length ? async (_by, saved) => { if (saved) await lspMoves(f, { moves, edits: [] }, true); else toast('저장 안 된 파일이 있어 파일 이름은 그대로 두었습니다'); } : null });
}
function rnDraw(t) {
  const n = () => t.hits.filter(h => h.on).length, go = pBtn('', '고른 곳만 바꾸고 저장합니다(원본은 백업, 열린 탭에서 Ctrl+Z)', () => rnApply(t)), lab = () => { go.textContent = '고른 ' + n() + '곳 바꾸기'; go.disabled = !n(); }; lab();
  t.bar.append(el('b', '', t.old + ' → ' + t.nn), go, el('span', 'k', t.groups ? t.groups.map(([g, s]) => s.split(' — ')[0] + ' ' + t.hits.filter(h => h.lsp === g).length).join(' · ') : '언어 서버 ' + t.hits.filter(h => h.lsp).length + ' · 글자만 ' + t.hits.filter(h => !h.lsp).length));
  if (t.note) t.body.append(el('div', 'tl-more', t.note)); if (t.more) t.body.append(el('div', 'tl-more', '⚠ 글자만 같은 곳은 찾기 한도(200줄·6초)까지만 나왔습니다'));
  for (const [lsp, title] of t.groups || [[true, '언어 서버가 찾은 곳'], [false, '글자만 같은 곳 — 다른 것일 수 있으니 보고 체크']]) {
    const hs = t.hits.filter(h => h.lsp === lsp); if (!hs.length) continue;
    t.body.append(el('div', 'pn-h', title + ' ' + hs.length));
    for (const f of new Set(hs.map(h => h.f))) {
      const mine = hs.filter(h => h.f === f), r = el('div', 'pn-r'), all = el('input'), boxes = []; all.type = 'checkbox'; all.checked = mine.every(h => h.on);
      all.onchange = () => { mine.forEach(h => { h.on = all.checked; }); boxes.forEach(b => { b.checked = all.checked; }); lab(); };
      r.append(all, el('span', 'm', f.path), el('span', 'k', mine.length + '곳')); r.style.cursor = 'default'; t.body.append(r);
      for (const h of mine) {
        const x = el('div', 'pn-r'), c = el('input'), s = h.rg.startColumn - 1, e = h.rg.endColumn - 1, m = el('span', 'm'), from = Math.max(0, s - 60); c.type = 'checkbox'; c.checked = h.on; boxes.push(c); x.style.paddingLeft = '34px';
        c.onclick = ev => ev.stopPropagation(); c.onchange = () => { h.on = c.checked; all.checked = mine.every(q => q.on); lab(); };
        m.style.fontFamily = 'var(--mono)'; m.append((from ? '…' : '') + h.line.slice(from, s).trimStart(), el('span', 'ag-m', h.was), el('span', 'ag-p', h.text), h.line.slice(e, e + 120));
        x.append(c, el('span', 'n', h.rg.startLineNumber), m); x.title = '누르면 그 줄로'; x.onclick = () => openFile(f.path, false, h.rg.startLineNumber, t.R); t.body.append(x);
      }
    }
  }
}
async function rnApply(t) {
  const hs = t.hits.filter(h => h.on), by = new Map(); for (const h of hs) { if (!by.has(h.f)) by.set(h.f, []); by.get(h.f).push(h); }
  for (const [f, xs] of by) if (f.model.isDisposed() || xs.some(h => f.model.getValueInRange(h.rg) !== h.was)) { toast('그사이 바뀐 파일이 있습니다 — 다시 불러 주세요: ' + f.path); return; }
  const dirty = [...by.keys()].filter(isDirty).length;
  if (!confirm(by.size + '개 파일 ' + hs.length + '곳을 「' + t.nn + '」 (으)로 바꾸고 저장할까요?' + (dirty ? '\n저장 안 한 고침이 있는 ' + dirty + '개 파일은 바꾸기만 합니다.' : ''))) return;
  let saved = 0;
  for (const [f, xs] of by) {
    const was = isDirty(f); f.model.pushStackElement(); f.model.pushEditOperations([], xs.map(h => ({ range: h.rg, text: h.text })), () => null); f.model.pushStackElement();
    if (!was) { await save(f, false, true); if (!isDirty(f)) saved++; }
  }
  if (t.after) await t.after(by, saved === by.size);
  tabs = tabs.filter(x => x !== t); if (cur === t && [...by.keys()].every(x => x.model.isDisposed())) { cur = null; drawTabs(); } else if (cur === t) { cur = null; const g = [...by.keys()].find(x => !x.model.isDisposed()); await openFile(g.path, false, by.get(g)[0].rg.startLineNumber, t.R); }
  dirCache = {}; drawTree(); drawTabs(); if (sidePane === 'chg') loadChanges();
  toast(hs.length + '곳을 바꿨습니다 — ' + saved + '개 파일 저장' + (by.size - saved ? ' · ' + (by.size - saved) + '개는 저장 안 함' : ''));
}
EXTRA_CMDS.push({ label: '이름 바꾸기 미리 보기 — 바뀔 곳을 보고 고르기', sub: '커서 밑 이름 · 문자열·주석의 같은 글자도', key: 'Ctrl+Shift+F6', run: () => renamePreview(editor) });

async function openRector() {
  const R = localRoot(); if (!R) return;
  await openPanel('rc' + R.key, '⟲ Rector', 'Rector 미리 보기 — ' + R.name, rcDraw, { R, off: {} });
}
function rcDraw(t) {
  const v = t.v, set = x => { t.v = x; if (cur === t) panelShow(t); }, call = async (name, b) => { try { set(await x4(name, Object.assign({ root: t.R.key }, b))); } catch (e) { toast(e.message); } };
  if (!v) { call('rc.view'); return; }
  const on = v.files.filter(f => !t.off[f.path]);
  t.bar.append(el('b', '', 'Rector'));
  if (v.found && v.conf) t.bar.append(pBtn(v.running ? '도는 중…' : '▶ 미리 보기', '파일은 안 바뀝니다(--dry-run)', () => { if (!v.running) { t.off = {}; call('rc.run', {}); } }));
  if (v.files.length && !v.running) t.bar.append(pBtn('고른 ' + on.length + '개 파일에 적용', '고른 파일만 rector 로 진짜 고칩니다 — 그 전 내용은 로컬 이력에', async () => {
    const d = on.filter(f => { const g = files[fid(t.R.path, f.path)]; return g && isDirty(g); }); if (d.length) { toast('저장 안 한 고침이 있습니다 — 먼저 저장하세요: ' + d[0].path); return; }
    if (on.length > 50) { toast('한 번에 50개 파일까지 — 나눠서 적용하세요'); return; }
    if (!on.length || !confirm('파일 ' + on.length + '개를 rector 로 고칠까요?\n\n' + on.slice(0, 12).map(f => '  ' + f.path).join('\n') + (on.length > 12 ? '\n  …' : ''))) return;
    t.touch = on.map(f => f.path); await call('rc.run', { apply: true, paths: t.touch });
  }));
  t.bar.append(v.conf ? pBtn(v.conf, '규칙 파일 열기', () => openFile(v.conf, false, 0, t.R)) : pBtn('설정 견본', 'rector.php 를 만듭니다', async () => { try { const r = await x4('rc.conf', { root: t.R.key }); dirCache = {}; drawTree(); await call('rc.view'); openFile(r.path, false, 0, t.R); } catch (e) { toast(e.message); } }), el('span', 'k', v.running ? (v.running === 'apply' ? '고치는 중… ' : '보는 중… ') + Math.round(Date.now() / 1000 - v.t) + '초' : v.applied ? '파일 ' + v.applied + '개를 고쳤습니다' : v.found));
  if (v.running) setTimeout(async () => { if (!tabs.includes(t)) return; let q; try { q = await x4('rc.view', { root: t.R.key }); } catch (e) { return; } if (!q.running && t.touch) { for (const p of t.touch) { const g = files[fid(t.R.path, p)]; if (g) await refreshQuiet(g); } t.touch = null; dirCache = {}; drawTree(); } set(q); }, 1500);
  if (!v.found) t.body.append(el('div', 'tl-more', v.why)); else if (!v.conf) t.body.append(el('div', 'tl-more', 'rector.php 가 없습니다 — 「설정 견본」으로 만들고 무엇을 고칠지 정하세요'));
  if (v.err) t.body.append(el('div', 'pn-t err', v.err)); for (const e of v.errors) t.body.append(el('div', 'pn-t err', e));
  if (v.done && !v.files.length && !v.err && !v.running) t.body.append(el('div', 'tl-more', v.applied ? '남은 파일이 없습니다' : '고칠 것이 없습니다'));
  for (const f of v.files) {
    const r = el('div', 'pn-r'), c = el('input'), d = el('div', 'pn-t'); c.type = 'checkbox'; c.checked = !t.off[f.path]; c.onclick = e => e.stopPropagation(); c.onchange = () => { t.off[f.path] = !c.checked; panelShow(t); };
    r.append(c, el('span', 'm', f.path), el('span', 'k', f.rules.join(' · ')), pBtn('열기', '', e => { e.stopPropagation(); openFile(f.path, false, 0, t.R); })); d.style.fontFamily = 'var(--mono)'; d.hidden = (t.fold || {})[f.path];
    for (const l of f.diff.split('\n')) if (!/^(---|\+\+\+) /.test(l)) d.append(el('div', l[0] === '+' ? 'ag-p' : l[0] === '-' ? 'ag-m' : l.startsWith('@@') ? 'k' : '', l || ' '));
    r.onclick = () => { (t.fold = t.fold || {})[f.path] = d.hidden = !d.hidden; }; t.body.append(r, d);
  }
}
X4('Rector 미리 보기 — diff 를 보고 고른 파일만', 'rector process --dry-run · rector.php', openRector);

/* ⑬ 의존성 그래프 — 폴더 그림 · 순환 · 계층 규칙 · 영향 (서버 depgraph.py) */
async function openDeps(impact) {
  const R = localRoot(); if (!R) return;
  const t = await openPanel('dg' + R.key, '⬡ 의존성', '의존성 그래프 — ' + R.name, dgDraw, { R });
  if (impact) dgImpact(t, impact === true ? [] : impact);
}
const dgCall = (t, act, b) => x4('dg.view', Object.assign({ root: t.R.key, depth: t.depth || 2, act }, b));
async function dgLoad(t) { t.stat = '읽는 중…'; if (cur === t && t.bar) t.bar.lastChild.textContent = t.stat; try { t.v = await dgCall(t, ''); t.stat = ''; } catch (e) { t.stat = e.message; } if (cur === t) panelShow(t); }
async function dgImpact(t, paths) { try { const v = await dgCall(t, 'impact', { paths }); t.side = { title: paths.length ? paths[0] + ' 을(를) 바꾸면' : '커밋 안 한 파일 ' + v.starts.length + '개의 영향', impact: v }; } catch (e) { toast(e.message); return; } if (cur === t) { panelShow(t); const s = $('#dgSide'); if (s) s.scrollIntoView(); } }
function dgDraw(t) {
  const v = t.v, dep = el('select'); for (const n of [1, 2, 3, 4]) { const o = el('option', '', '폴더 ' + n + '단계'); o.value = n; dep.append(o); } dep.value = t.depth || 2; dep.onchange = () => { t.depth = +dep.value; t.side = null; t.on = ''; dgLoad(t); };
  const f = curFilePath(t);
  t.bar.append(el('b', '', '의존성'), dep, pBtn('↻', '다시 읽기(바뀐 파일만)', () => dgLoad(t)), pBtn('커밋 안 한 것의 영향', '지금 바뀐 파일을 쓰는 파일들과 돌려 볼 테스트', () => dgImpact(t, [])));
  if (f) t.bar.append(pBtn('「' + f.split('/').pop() + '」의 영향', f, () => dgImpact(t, [f])));
  t.bar.append(pBtn(v && v.rules ? '규칙 고치기' : '규칙 만들기', '.claude/layers.json — 견본은 지금 모습 그대로 허용', async () => { try { const r = await dgCall(t, 'rules'); dirCache = {}; drawTree(); openFile(r.path, false, 0, t.R); } catch (e) { toast(e.message); } }), el('span', 'k', t.stat || ''));
  if (!v) { if (!t.stat) dgLoad(t); return; }
  const B = t.body;
  B.append(el('div', 'tl-more', '파일 ' + v.files + '개 · 이어짐 ' + v.links + ' · 순환 ' + v.ncycles + (v.rules ? ' · 규칙 어김 ' + v.nvio : '') + (v.cut ? ' · ⚠ 커서 다 못 읽음' : '') + (v.gmore ? ' · 많이 이어진 폴더 60개만 그림' : '')));
  if (v.ruleerr) B.append(el('div', 'pn-t err', v.ruleerr));
  if (v.gedges.length) B.append(dgSvg(t, v)); else B.append(el('div', 'tl-more', '폴더끼리 이어진 것이 없습니다 — 단계를 바꿔 보세요'));
  const jump = (p, l) => openFile(p, false, l || 0, t.R), row = (tag, cls, main, sub, fn) => { const r = el('div', 'pn-r'), m = el('div', 'm'); m.append(el('div', '', main)); if (sub) m.append(el('div', 'k', sub)); if (tag) r.append(el('span', 'tag ' + cls, tag)); r.append(m); if (fn) r.onclick = fn; return r; };
  if (t.side) {
    const h = el('div', 'pn-h', t.side.title); h.id = 'dgSide'; h.append(pBtn('닫기', '', () => { t.side = null; t.on = ''; panelShow(t); })); B.append(h);
    const s = t.side;
    if (s.impact) {
      const L = s.impact.list, tests = L.filter(x => x.test);
      B.append(el('div', 'tl-more', L.length ? '바로 쓰는 파일 ' + L.filter(x => x.d === 1).length + ' · 거쳐서 ' + L.filter(x => x.d > 1).length + ' · 그중 테스트 ' + tests.length : '이 파일을 쓰는 곳을 찾지 못했습니다(동적 호출은 안 나옵니다)'));
      if (L.length) { const r = el('div', 'pn-r'); r.append(pBtn('claude 에게 영향 검토', '바뀐 파일과 쓰는 파일 목록을 claude 터미널 입력 칸에', () => toClaude('아래 파일을 바꿨습니다(또는 바꾸려 합니다). 이 파일들을 쓰는 곳이 깨지지 않는지 실제 코드를 읽고 확인해 주세요. 고치기 전에 먼저 알려 주세요.\n[바뀌는 파일]\n' + s.impact.starts.join('\n') + '\n[쓰는 파일 — 거리]\n' + L.slice(0, 80).map(x => x.d + ' ' + x.path).join('\n')))); B.append(r); }
      for (const x of tests.concat(L.filter(x => !x.test))) B.append(row(x.test ? '테스트' : x.d === 1 ? '바로' : x.d + '단계', x.test ? 'good' : x.d === 1 ? 'warn' : '', x.path, x.d > 1 ? x.via + ' 을(를) 거쳐' : '', () => jump(x.path)));
    } else if (s.pairs) for (const x of s.pairs) B.append(row('', '', x.from + ':' + x.line, '→ ' + x.to, () => jump(x.from, x.line)));
    else for (const [p, i, o] of s.files) { const r = row('', '', p, '쓰는 곳 ' + i + ' · 쓰는 것 ' + o, () => jump(p)); r.append(pBtn('영향', '', e => { e.stopPropagation(); dgImpact(t, [p]); })); B.append(r); }
  }
  if (v.vio.length) { B.append(el('div', 'pn-h', '계층 규칙을 어긴 곳 ' + v.nvio)); for (const x of v.vio) B.append(row(x.a + ' → ' + x.b, 'bad', x.from + ':' + x.line, '→ ' + x.to, () => jump(x.from, x.line))); }
  if (v.cycles.length) {
    B.append(el('div', 'pn-h', '순환 ' + v.ncycles + ' — 서로 물고 있어 따로 떼거나 시험하기 어려운 묶음'));
    for (const c of v.cycles) { const r = el('div', 'pn-r'), m = el('div', 'm'); m.append(el('b', '', c.n + '개 파일')); for (const x of c.ring) { const a = el('div', 'k', x.from + ':' + x.line + ' → ' + x.to); a.style.cursor = 'pointer'; a.onclick = e => { e.stopPropagation(); jump(x.from, x.line); }; m.append(a); } if (c.n > c.ring.length) m.append(el('div', 'k', '가장 짧은 고리만 보임 · 묶음 전체: ' + c.files.slice(0, 12).map(p => p.split('/').pop()).join(', ') + (c.n > 12 ? ' …' : '')));
      r.append(el('span', 'tag bad', '순환'), m, pBtn('claude 로', '끊을 방법을 물어봅니다', () => toClaude('아래 순환 참조를 끊을 가장 작은 방법을 코드를 읽고 제안해 주세요. 아직 고치지는 마세요.\n' + c.ring.map(x => x.from + ':' + x.line + ' → ' + x.to).join('\n')))); B.append(r); }
  }
  if (v.top.length) { B.append(el('div', 'pn-h', '많이 쓰이는 파일 — 바꿀 때 조심')); for (const [p, i, o] of v.top.slice(0, 15)) { const r = row(i + '곳', '', p, '이 파일이 쓰는 것 ' + o, () => jump(p)); r.append(pBtn('영향', '', e => { e.stopPropagation(); dgImpact(t, [p]); })); B.append(r); } }
}
function curFilePath(t) { const x = [...tabs].reverse().find(q => q.kind === 'file' && q.rootPath === t.R.path && q.id === t.last) || tabs.filter(q => q.kind === 'file' && q.rootPath === t.R.path).pop(); return x ? x.path : ''; }
function dgSvg(t, v) {
  const NS = 'http://www.w3.org/2000/svg', S = (n, a, tx) => { const e = document.createElementNS(NS, n); for (const k in a) e.setAttribute(k, a[k]); if (tx != null) e.textContent = tx; return e; };
  const names = new Set(v.groups.filter(g => g.in + g.out).map(g => g.name)), E = v.gedges.filter(([a, b]) => names.has(a) && names.has(b)), G = v.groups.filter(g => names.has(g.name));
  const comp = {}; v.gcycles.forEach((c, i) => c.forEach(n => { comp[n] = 'c' + i; }));
  const rank = {}, left = new Set(G.map(g => g.name)), tail = []; let k0 = 0;                                     // 거꾸로 가는 선이 가장 적게 되는 차례(들어오는 것이 없으면 앞, 나가는 것이 없으면 뒤, 나머지는 나감-들어옴이 큰 것부터)
  while (left.size) {
    const o = {}, i = {}; for (const [a, b, n] of E) if (left.has(a) && left.has(b)) { o[a] = (o[a] || 0) + n; i[b] = (i[b] || 0) + n; }
    const L = [...left], sink = L.find(n => !o[n]), src = L.find(n => !i[n]);
    if (sink != null) { tail.unshift(sink); left.delete(sink); } else { const p = src != null ? src : L.sort((x, y) => (o[y] - i[y]) - (o[x] - i[x]))[0]; rank[p] = k0++; left.delete(p); }
  }
  tail.forEach(n => { rank[n] = k0++; });
  const lev = {}, back = (a, b) => rank[b] < rank[a];                                                             // 쓰는 쪽이 왼쪽, 쓰이는 쪽이 오른쪽 — 거꾸로 가는 선이 순환을 만드는 선
  for (const g of G.slice().sort((x, y) => rank[y.name] - rank[x.name])) lev[g.name] = Math.max(0, ...E.filter(e => e[0] === g.name && !back(e[0], e[1])).map(e => lev[e[1]] + 1));
  const top = Math.max(0, ...G.map(g => lev[g.name]));
  const cols = []; for (const g of G) { const c = top - lev[g.name]; (cols[c] = cols[c] || []).push(g); }
  const used = cols.filter(Boolean), pos = {}, W = 170, H = 40, GX = 64, GY = 16;
  used.forEach((c, i) => {                                                                                       // 앞 칸 이웃의 가운데로 줄 세우기 — 선이 덜 꼬이게
    const mid = g => { const ys = E.filter(e => e[1] === g.name && pos[e[0]]).map(e => pos[e[0]].y); return ys.length ? ys.reduce((a, b) => a + b, 0) / ys.length : 1e9; };
    c.map(g => [comp[g.name] || '', mid(g), g]).sort((a, b) => a[1] - b[1] || (a[0] < b[0] ? -1 : 1)).forEach(([, , g], j) => { pos[g.name] = { x: 14 + i * (W + GX), y: 14 + j * (H + GY) }; });
  });
  const w = 28 + used.length * (W + GX) - GX, h = 28 + Math.max(1, ...used.map(c => c.length)) * (H + GY), box = el('div', 'dg-w'), svg = S('svg', { viewBox: `0 0 ${w} ${h}`, style: `display:block;width:100%;max-width:${w}px;min-width:${Math.round(w * 0.62)}px` });
  const vio = new Set(v.vio.map(x => x.from.split('/').slice(0, -1).slice(0, v.depth).join('/') + '>' + x.to.split('/').slice(0, -1).slice(0, v.depth).join('/')));
  for (const [a, b, n] of E) {
    const p = pos[a], q = pos[b], rev = q.x <= p.x, x1 = rev ? p.x : p.x + W, x2 = rev && q.x < p.x ? q.x + W : q.x, y1 = p.y + H / 2 + (rev ? 8 : 0), y2 = q.y + H / 2 + (rev ? 8 : 0), k = rev ? -46 : 46;
    const same = p.x === q.x, d = same ? `M${p.x} ${y1} C${p.x - 46} ${y1} ${q.x - 46} ${y2} ${q.x} ${y2}` : `M${x1} ${y1} C${x1 + k} ${y1} ${x2 - k} ${y2} ${x2} ${y2}`;
    const cyc = comp[a] && comp[a] === comp[b] && back(a, b), bad = cyc || vio.has(a + '>' + b), e = S('path', { d, 'stroke-width': Math.min(6, 1 + Math.log2(n)), class: (bad ? 'bad' : '') + (t.on && t.on !== a && t.on !== b ? ' dim' : '') });
    e.append(S('title', {}, a + ' → ' + b + ' · ' + n + '곳' + (bad ? (vio.has(a + '>' + b) ? ' · 규칙 어김' : '') + (cyc ? ' · 순환을 만드는 선' : '') : '')));
    e.onclick = async () => { try { t.side = { title: a + ' → ' + b, pairs: (await dgCall(t, 'pair', { a, b })).list }; panelShow(t); } catch (x) { toast(x.message); } };
    svg.append(e);
  }
  for (const g of G) {
    const p = pos[g.name], n = S('g', { class: 'n' + (comp[g.name] ? ' cy' : '') + (t.on === g.name ? ' on' : ''), transform: `translate(${p.x},${p.y})` }), nm = g.name.length > 24 ? '…' + g.name.slice(-23) : g.name;
    n.append(S('rect', { width: W, height: H }), S('text', { x: 8, y: 16 }, nm), S('text', { x: 8, y: 32, class: 'k' }, '파일 ' + g.files + ' · 쓰임 ' + g.in + ' · 씀 ' + g.out), S('title', {}, g.name));
    n.onclick = async () => { if (t.on === g.name) { t.on = ''; t.side = null; panelShow(t); return; } t.on = g.name; try { t.side = { title: g.name, files: (await dgCall(t, 'inside', { a: g.name })).list }; } catch (x) { toast(x.message); } panelShow(t); };
    svg.append(n);
  }
  box.append(svg); if (svg.querySelector('path.bad')) { const z = el('div'); z.append(el('div', 'tl-more', '빨간 선 = 거꾸로 가서 순환을 만들거나 규칙을 어기는 곳 — 누르면 그 줄들'), box); return z; } return box;
}
X4('의존성 그래프 — 폴더 그림 · 순환 · 계층 규칙', 'PHP · JS/TS · 파이썬 · .claude/layers.json', () => openDeps());
X4('영향 보기 — 커밋 안 한 것이 어디까지 번지나', '바뀐 파일을 쓰는 파일 · 돌려 볼 테스트', () => openDeps(true));
X4('영향 보기 — 지금 파일을 쓰는 곳 전부', '거쳐서 쓰는 곳까지', () => { if (cur && cur.kind === 'file') openDeps([cur.path]); else toast('파일 탭에서 쓸 수 있습니다'); });

/* ⑮ 계획 할 일 → 각각 병렬 에이전트 (서버 plantask.py) */
const PL_ST = { wait: ['기다림', ''], run: ['하는 중', 'warn'], ok: ['끝남', 'good'], none: ['바꾼 것 없음', ''], err: ['안 됨', 'bad'], stop: ['멈춤', ''], skip: ['건너뜀', 'warn'], bad: ['검수에 걸림', 'bad'] };
STATUS_EXTRA.push(async sp => { let v; try { v = await x4('pl.view', { short: true }); } catch (e) { return; } if (!v.run) return; const s = sp('병렬 할 일 ' + v.run, 'on', '누르면 병렬 할 일'); s.style.cursor = 'pointer'; s.onclick = () => openPlan(); });
async function openPlan(text, title, extra) {
  const R = localRoot(); if (!R) return;
  const t = await openPanel('pl' + R.key, '⫴ 병렬', '병렬 할 일 — ' + R.name, plDraw, { R });
  if (text != null) { t.form = { text, title: title || '', extra: extra || '', off: {} }; await plSplit(t); }
}
async function plSplit(t) { try { Object.assign(t.form, await x4('pl.split', { text: t.form.text })); } catch (e) { toast(e.message); } if (cur === t) panelShow(t); }
const plSig = v => JSON.stringify([v.hold, v.list.map(p => [p.id, p.sum && p.sum.t, p.items.map(x => x.state + (x.phase || '') + (x.gate ? x.gate.n : ''))])]);
async function plCall(t, name, b) { try { const v = await x4(name, Object.assign({ root: t.R.key }, b)); t.v = v; t.sig = plSig(v); if (cur === t) panelShow(t); loadStatus(); return v; } catch (e) { toast(e.message); } }
function plDraw(t) {
  const v = t.v, B = t.body;
  t.bar.append(el('b', '', '병렬 할 일'), pBtn('＋ 할 일 목록', '', () => { t.form = t.form ? null : { text: '', title: '', extra: '', off: {} }; panelShow(t); }), el('span', 'k', '파일 고치기만 · 지금 폴더는 그대로 · Claude 사용량을 일마다 씁니다'));
  panelTick(t, 2500, async () => { let q; try { q = await x4('pl.view', { root: t.R.key }); } catch (e) { return; } if (plSig(q) !== t.sig) { t.v = q; t.sig = plSig(q); if (cur === t && !t.form) panelShow(t); } else for (const p of q.list) for (const x of p.items) { const m = document.getElementById('pl-' + p.id + '-' + x.n); if (m && x.sec != null) m.textContent = x.sec + '초 ' + ((x.tools || [])[0] || ''); } });
  if (t.form) B.append(plForm(t));
  if (!v) { plCall(t, 'pl.view', {}); return; }
  if (v.hold) B.append(el('div', 'tl-more', '구독 5시간 한도를 ' + v.hold + '% 써서 새 일은 기다립니다 — 풀리면 이어서 합니다'));
  if (!v.list.length && !t.form) B.append(el('div', 'tl-more', '아직 없습니다 — 「＋ 할 일 목록」에 붙여 넣거나, 「스펙 문서」·계획 검토 창의 「나눠서 동시에」'));
  for (const p of v.list) {
    const act = (a, b) => plCall(t, 'pl.act', Object.assign({ act: a, id: p.id }, b)), live = p.items.some(x => x.state === 'wait' || x.state === 'run'), oks = p.items.filter(x => x.state === 'ok'), h = el('div', 'pn-h', p.title + ' — ' + oks.length + '/' + p.items.length + ' ');
    const showDiff = async (n, name) => { try { const d = await x4('pl.act', { root: t.R.key, act: 'diff', id: p.id, n }); openPanel('agd', '≠ ' + name, name, agDiff, { diff: d.diff }); } catch (e) { toast(e.message); } };
    h.append(el('span', 'k', ymd(p.t).slice(5) + ' · 동시에 ' + p.par + '개 '));
    if (live) h.append(pBtn('모두 멈추기', '', () => act('stop')));
    else {
      if (oks.length > 1) h.append(pBtn('부딪치나 보기', '끝난 것끼리 같은 곳을 고쳤는지(git merge-tree)', async () => { try { const c = (await x4('pl.act', { root: t.R.key, act: 'clash', id: p.id })).list; (t.clash = t.clash || {})[p.id] = c; if (cur === t) panelShow(t); } catch (e) { toast(e.message); } }));
      if (oks.length) h.append(pBtn(p.sum ? '다시 모으기' : '하나로 모으기', '끝난 것을 새 브랜치 하나에 차례로 합칩니다 — 지금 폴더는 그대로', () => act('gather')));
      h.append(pBtn('치우기', '이 계획과 dnc/plan-' + p.id + '… 브랜치를 지웁니다', () => { if (confirm('「' + p.title + '」 과 그 결과 브랜치를 모두 지울까요? 합치지 않은 고침은 사라집니다.')) act('drop'); }));
    }
    B.append(h);
    if (p.dirty) B.append(el('div', 'tl-more', '시작할 때 커밋 안 한 파일 ' + p.dirty + '개는 들어가지 않았습니다(마지막 커밋에서 시작)'));
    const c = (t.clash || {})[p.id]; if (c) B.append(el('div', 'tl-more', c.length ? '부딪침 — ' + c.map(x => x.a + '번 ↔ ' + x.b + '번 (' + x.files.slice(0, 3).join(', ') + ')').join(' · ') : '끝난 것끼리 부딪치지 않습니다'));
    if (p.sum) {
      const r = el('div', 'pn-r'), m = el('div', 'm'); m.append(el('b', '', p.sum.branch + ' 에 모음 — ' + p.sum.got.join(', ') + '번'), Object.assign(el('div', 'pn-t', p.sum.stat.trim()), { style: 'font-family:var(--mono);font-size:12px' }));
      for (const b of p.sum.bad) m.append(el('div', 'pn-t err', b.n + '번은 부딪쳐서 뺐습니다: ' + b.files.join(', ') + ' — 그 일을 「다시」 하거나 손으로 합치세요'));
      r.append(el('span', 'tag ' + (p.sum.bad.length ? 'warn' : 'good'), '모음'), m, pBtn('전체 diff', '', () => showDiff(0, p.title)), pBtn('합치기…', '터미널에서 git merge', () => { if (confirm('지금 브랜치에 합칩니다:\n\ngit merge --no-ff ' + p.sum.branch)) runCfg({ name: '합치기', cmd: 'git merge --no-ff "' + p.sum.branch + '"' }, t.R); })); B.append(r);
    }
    for (const x of p.items) {
      const r = el('div', 'pn-r'), m = el('div', 'm'), [n, cl] = PL_ST[x.state], k = p.id + '-' + x.n, tx = el('div', 'pn-t', x.text); tx.hidden = !((t.open || {})[k] || x.state === 'err');
      m.append(el('b', '', x.n + '. ' + x.title), el('div', 'k', (x.deps.length ? '먼저 ' + x.deps.join(', ') + '번 · ' : '') + (x.ms ? Math.round(x.ms / 1000) + '초' : '') + (x.note ? ' · 덧붙인 말 있음' : '')));
      if (x.state === 'run') { const s = el('div', 'k', ''); s.id = 'pl-' + k; m.append(s); }
      if (x.phase) m.append(el('div', 'k', x.phase + (x.gate ? ' — 앞 검수: ' + x.gate.brief : ''))); else if (x.gate) m.append(gateView(x.gate, x.byhand));
      if (x.stat) m.append(Object.assign(el('div', 'pn-t', x.stat.trim()), { style: 'font-family:var(--mono);font-size:12px' })); if (x.text) m.append(tx);
      r.append(el('span', 'tag ' + cl, n), m);
      if (x.state === 'bad') r.append(pBtn('그래도 받기', '검수에 걸렸지만 내가 보고 받습니다', () => { if (confirm(x.n + '번은 검수에 걸렸습니다 — ' + (x.gate || {}).brief + '\n그래도 끝난 것으로 칠까요?')) act('accept', { n: x.n }); }));
      if (x.state === 'ok' || x.state === 'bad') r.append(pBtn('diff', '', () => showDiff(x.n, x.n + '. ' + x.title)));
      if (x.state === 'run' || x.state === 'wait') r.append(pBtn('멈추기', '', () => act('stop', { n: x.n }))); else r.append(pBtn('다시…', '덧붙일 말을 적고 처음부터 다시', async () => { const q = await askText(x.n + '번을 다시 — 덧붙일 말(없으면 비워 두기)', '', { multi: true }); if (q != null) act('again', { n: x.n, note: q }); }));
      if (x.text) { m.style.cursor = 'pointer'; m.onclick = () => { (t.open = t.open || {})[k] = tx.hidden; tx.hidden = !tx.hidden; }; m.title = '누르면 보고 펴기·접기'; }
      B.append(r);
    }
  }
}
function plForm(t) {
  const f = t.form, d = el('div', 'ag-f'), nm = el('input'), tx = el('textarea'), r = el('div'), par = el('select'), ml = el('select'); nm.placeholder = '이름(선택)'; nm.value = f.title; nm.oninput = () => { f.title = nm.value; };
  tx.rows = f.list && f.list.length ? 5 : 9; tx.value = f.text; tx.placeholder = '- [ ] 1. 할 일\n  - 파일: src/A.php\n- [ ] 2. 다른 할 일\n  - 먼저: 1'; tx.onchange = () => { f.text = tx.value; plSplit(t); };
  for (const n of [1, 2, 3, 4]) { const o = el('option', '', '동시에 ' + n + '개'); o.value = n; par.append(o); } par.value = f.par || 2; par.onchange = () => { f.par = +par.value; };
  for (const [v, n] of [['', '기본 모델'], ['haiku', 'haiku(가볍게)']]) { const o = el('option', '', n); o.value = v; ml.append(o); } ml.value = f.model || ''; ml.onchange = () => { f.model = ml.value; };
  const gk = el('input'), gc = el('input'), gm = gateModel(f.gm, v => { f.gm = v; }), gl = el('label', 'm'); gk.type = 'checkbox'; gk.checked = f.gate !== false; gk.onchange = () => { f.gate = gk.checked; gc.disabled = gm.disabled = !gk.checked; }; gl.append(gk, ' 다른 AI 가 검수해 통과해야 끝'); gc.placeholder = '시험 명령(선택) — npm test · pytest -q · vendor/bin/phpunit'; gc.value = f.cmd == null ? store.get('gateCmd::' + t.R.path, '') : f.cmd; gc.oninput = () => { f.cmd = gc.value; }; gc.disabled = gm.disabled = !gk.checked;
  d.append(nm, tx);
  const L = f.list || []; if (f.text.trim() && !L.length) d.append(el('div', 'k', '할 일 목록을 찾지 못했습니다 — 줄 맨 앞이 「- [ ] 」 나 「1. 」 이어야 합니다'));
  for (const x of L) { const z = el('label', 'm'), c = el('input'); c.type = 'checkbox'; c.checked = f.off[x.n] == null ? !x.done : !f.off[x.n]; c.onchange = () => { f.off[x.n] = !c.checked; }; z.append(c, ' ' + x.n + '. ' + x.title + (x.deps.length ? ' (먼저 ' + x.deps.join(', ') + ')' : '') + (x.files.length ? ' — ' + x.files.slice(0, 4).join(', ') : '')); d.append(z); }
  for (const w of f.warn || []) d.append(el('div', 'k', '⚠ ' + w));
  const gr = el('div'); gr.append(gl, gc, gm); d.append(gr, el('div', 'k', '걸리면 까닭을 만든 쪽에 되돌려 두 번까지 고치게 합니다 — 검수마다 사용량을 더 씁니다'));
  r.append(par, ml, pBtn('시작', '', async () => {
    if (tx.value !== f.text) { f.text = tx.value; await plSplit(t); return; }
    const picks = L.filter(x => f.off[x.n] == null ? !x.done : !f.off[x.n]).map(x => x.n); if (!picks.length) { toast('시킬 할 일을 고르세요'); return; }
    if (!confirm('할 일 ' + picks.length + '개를 claude 에게 맡깁니다(동시에 ' + par.value + '개). 일마다 구독 사용량을 씁니다. 시작할까요?')) return;
    const v = await plCall(t, 'pl.start', { title: f.title, text: f.text, picks, par: +par.value, model: ml.value, extra: f.extra, check: gk.checked ? { cmd: gc.value, model: gm.value } : null }); if (v) store.set('gateCmd::' + t.R.path, gc.value); if (v) { t.form = null; panelShow(t); }
  }), pBtn('그만', '', () => { t.form = null; panelShow(t); })); d.append(r); return d;
}
X4('병렬 할 일 — 목록을 나눠 claude 여럿에게 동시에', '차례(먼저)·부딪침 미리 보기 · 새 브랜치 하나로 모으기', () => openPlan());

/* ===== PHP 깊이 (12-15) — 구현·재정의로 가기 · 클래스 계층 · 호출 계층 · 타입까지 보는 이름 바꾸기 (서버 phpindex.py) =====
   색인이 먼저 답하고, 변수 타입을 모르는 자리만 언어 서버의 「정의」 로 가린다. 그래도 모르면 모른다고 보여 준다. */
const phWarm = {};
ON_LOAD.push(f => {
  if (f.r.lang !== 'php' || !f.model || /^ssh:/.test(f.rootPath || '') || phWarm[f.rootPath]) return;
  phWarm[f.rootPath] = 1; x4('ph.warm', { root: f.root }).catch(() => { delete phWarm[f.rootPath]; });
});
/* 12-19 F12 정의로 가기 — PHP 는 색인이 먼저(회사 .inc 몰 소스 300곳: 색인 67% · intelephense 1%, .php 는 둘 다 97~98%·같은 곳 99%).
   색인이 아직 만드는 중이거나 모르면 null — 그때는 언어 서버에 묻는다 */
async function phIdxDef(model, pos) {
  const f = Object.values(files).find(x => x.model === model); if (!f || !f.r || f.r.big) return null;
  const R = roots.find(x => x.path === f.rootPath); if (!R || R.kind === 'remote' || /^ssh:/.test(f.rootPath || '')) return null;
  const w = model.getWordAtPosition(pos); if (!w) return null;
  let v; try { if ((await x4('ph.warm', { root: R.key })).state !== 'on') return null;
    v = await x4('ph.sym', { root: R.key, path: f.path, line: pos.lineNumber, col: w.startColumn + (w.word[0] === '$' ? 1 : 0), word: w.word, text: model.getValue() }); } catch (_) { return null; }
  if (!v.sym || !v.at || !v.at.length) return null;
  const out = [];
  for (const p of v.at.slice(0, 12)) {                                       // 순위는 서버(_rank)가 — 이 파일·include 한 파일이 먼저. 나머지는 12곳까지만 읽는다
    if (!p.path || p.path === '<php>') continue;                            // PHP 내장 — 열 파일이 없다
    const g = await loadFile(R, p.path, true); if (!g || !g.model) continue;
    const c = Math.max(1, p.col || 1); out.push({ uri: g.model.uri, range: new monaco.Range(p.line, c, p.line, c) });
  }
  return out.length ? out : null;
}
/* 고르기 창 — items {label, sub, note}. multi 면 체크해서 여러 개 → 배열, 아니면 하나 */
function phPick(title, items, multi) {
  return new Promise(res => {
    const back = el('div', 'ph-back'), box = el('div', 'ph-pick'), q = el('input'), ls = el('div', 'ph-ls'), on = new Set(multi ? items.filter(i => i.on) : []); let sel = 0, view = items;
    q.placeholder = title; q.setAttribute('aria-label', title); box.append(el('b', '', title), q, ls); back.append(box); document.body.append(back);
    const done = v => { back.remove(); if (editor && cur && cur.kind === 'file') editor.focus(); res(v); };
    const draw = () => {
      ls.replaceChildren();
      view.slice(0, 300).forEach((it, i) => {
        const r = el('div', 'ph-i' + (i === sel ? ' on' : '')); if (multi) { const c = el('input'); c.type = 'checkbox'; c.checked = on.has(it); c.tabIndex = -1; r.append(c); }
        r.append(el('span', 'm', it.label), el('span', 'k', it.sub || '')); r.onmousedown = e => { e.preventDefault(); sel = i; if (multi) { on.has(it) ? on.delete(it) : on.add(it); draw(); } else done(it); }; ls.append(r);
        if (i === sel) setTimeout(() => r.scrollIntoView({ block: 'nearest' }), 0);
      });
      if (!view.length) ls.append(el('div', 'pn-t', '맞는 것이 없습니다'));
    };
    q.oninput = () => { const s = q.value.toLowerCase(); view = items.filter(i => (i.label + ' ' + (i.sub || '')).toLowerCase().includes(s)); sel = 0; draw(); };
    q.onkeydown = e => {
      e.stopPropagation();
      if (e.key === 'Escape') { e.preventDefault(); done(null); } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); sel = Math.max(0, Math.min(view.length - 1, sel + (e.key === 'ArrowDown' ? 1 : -1))); draw(); }
      else if (multi && e.key === ' ' && e.ctrlKey && view[sel]) { e.preventDefault(); on.has(view[sel]) ? on.delete(view[sel]) : on.add(view[sel]); draw(); }
      else if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); done(multi ? items.filter(i => on.has(i)) : view[sel] || null); }
    };
    if (multi) { const b = pBtn('고른 것 넣기', 'Enter · Ctrl+Space 로 체크', () => done(items.filter(i => on.has(i)))), a = pBtn('모두', '모두 체크·풀기', () => { const all = view.every(i => on.has(i)); view.forEach(i => all ? on.delete(i) : on.add(i)); draw(); }), ft = el('div', 'ph-ft'); ft.append(a, b); box.append(ft); }
    back.onmousedown = e => { if (e.target === back) done(null); };
    draw(); setTimeout(() => q.focus(), 0);
  });
}
function phHere(ed) {
  ed = ed || editor; const m = ed && ed.getModel(), f = m && fileOfModel(m), pos = ed && ed.getPosition();
  if (!f || f.r.lang !== 'php') { toast('PHP 파일에서 쓸 수 있습니다'); return null; }
  const R = roots.find(x => x.path === f.rootPath); if (!R || R.kind === 'remote') { toast('원격(SSH) 폴더에서는 아직 안 됩니다'); return null; }
  return { ed, m, f, R, pos, w: m.getWordAtPosition(pos) };
}
async function phDef(f, line, col) {                                        // 언어 서버의 정의 → 작업 폴더 안 [{path, line}] · 모르면 null
  const g = await lspReady(f.model); if (!g) return null;
  let r; try { r = await lspReq(g.lsp, 'textDocument/definition', { textDocument: { uri: g.lspUri }, position: { line: line - 1, character: col - 1 } }, 5000); } catch (_) { return null; }
  const a = (r ? (Array.isArray(r) ? r : [r]) : []).map(l => { const t = lspTarget(g, l.targetUri || l.uri), q = l.targetSelectionRange || l.range; return { path: t ? t.rel : '', line: q ? q.start.line + 1 : 0 }; });
  return a.length ? a : null;
}
/* 커서 밑 이름 → {sym} — 색인이 모르면 언어 서버, 그래도 모르면 둘러싼 메서드(encl) */
async function phSym(h, encl) {
  if (h.w) {
    const v = await x4('ph.sym', { root: h.R.key, path: h.f.path, line: h.pos.lineNumber, col: h.w.startColumn + (h.w.word[0] === '$' ? 1 : 0), word: h.w.word, text: h.m.getValue() });
    if (v.sym) return { sym: v.sym };
    h.k = v.k;
    if (v.k && v.k !== 'v') for (const d of await phDef(h.f, h.pos.lineNumber, h.w.startColumn) || []) if (d.path) return { def: d };
  }
  return encl ? { encl: { path: h.f.path, line: h.pos.lineNumber } } : null;
}
const phShort = n => String(n || '').split('\\').pop();
const phLabel = p => p.name ? phShort(p.cls) + '::' + p.name : phShort(p.cls);
const phOpen = (R, p) => p.path && p.path !== '<php>' ? openFile(p.path, false, p.line, R).then(() => { if (p.col > 1 && editor && cur && cur.path === p.path) editor.setPosition({ lineNumber: p.line, column: p.col }); }) : toast('PHP 내장 — ' + phLabel(p));
async function phGo(R, list, title) {
  const p = list.length < 2 ? list[0] : await phPick(title, list.map(p => ({ label: phLabel(p), sub: (p.path === '<php>' ? 'PHP 내장' : p.path + ':' + p.line) + (p.abs ? ' · 추상' : ''), p }))).then(x => x && x.p);
  if (p) await phOpen(R, p);
}
async function phpImpl(ed) {
  const h = phHere(ed); if (!h) return;
  try {
    const s = await phSym(h, 1), v = await x4('ph.impl', Object.assign({ root: h.R.key }, s));
    if (!v.list.length) { toast(v.sym.kind === 'c' ? '이 클래스를 잇는 클래스가 없습니다' : '다시 적은 곳이 없습니다'); return; }
    await phGo(h.R, v.list, (v.sym.kind === 'c' ? '잇는 클래스 ' : '구현·재정의 ') + v.list.length);
  } catch (e) { toast(e.message); }
}
async function phpSuper(ed) {
  const h = phHere(ed); if (!h) return;
  try {
    const v = await x4('ph.impl', { root: h.R.key, encl: { path: h.f.path, line: h.pos.lineNumber } });
    if (!v.up.length) { toast('부모·인터페이스에 같은 것이 없습니다'); return; }
    await phGo(h.R, v.up, '부모 쪽 정의 ' + v.up.length);
  } catch (e) { toast(e.message); }
}
async function phpTree(ed) {
  const h = phHere(ed); if (!h) return;
  try {
    let s = await phSym(h), v; try { if (s) v = await x4('ph.tree', Object.assign({ root: h.R.key }, s)); } catch (_) {}
    if (!v) v = await x4('ph.tree', { root: h.R.key, cls: 1, encl: { path: h.f.path, line: h.pos.lineNumber } });
    await openPanel('pht', '⋔ 클래스 계층', '클래스 계층 — ' + v.me.cls, phTreeDraw, { R: h.R, v });
  } catch (e) { toast(e.message); }
}
const PH_CK = { class: '클래스', interface: '인터페이스', trait: '트레이트', enum: 'enum', '?': '색인에 없음' }, PH_HOW = { extends: '부모', implements: '구현', use: '트레이트' };
function phTreeDraw(t) {
  const v = t.v, R = t.R;
  t.bar.append(el('b', '', v.me.cls), pBtn('⟳', '다시 읽기', async () => { try { t.v = await x4('ph.tree', { root: R.key, sym: { cls: v.me.key, kind: 'c', name: v.me.cls } }); if (cur === t) panelShow(t); } catch (e) { toast(e.message); } }), el('span', 'k', '아래 ' + v.total + '개 · 누르면 그 파일, 오른쪽 「중심」 은 그 클래스부터'));
  const row = (n, d, me) => {
    const r = el('div', 'pn-r' + (me ? ' ph-me' : '')); r.style.paddingLeft = 20 + d * 20 + 'px';
    r.append(el('span', 'm', n.cls), el('span', 'k', (n.how ? PH_HOW[n.how] + ' · ' : '') + (n.abs && n.ck === 'class' ? '추상 ' : '') + (PH_CK[n.ck] || n.ck)), el('span', 'n', n.path === '<php>' ? 'PHP 내장' : n.path ? n.path + ':' + n.line : ''));
    if (n.path && n.path !== '<php>') { r.title = '누르면 그 줄로'; r.onclick = () => phOpen(R, n); }
    if (!me && n.ck !== '?') { const b = pBtn('중심', '이 클래스를 가운데로', async e => { e.stopPropagation(); try { t.v = await x4('ph.tree', { root: R.key, sym: { cls: n.key, kind: 'c', name: n.cls } }); t.label = '클래스 계층 — ' + n.cls; panelShow(t); } catch (x) { toast(x.message); } }); r.append(b); }
    t.body.append(r);
  };
  const walk = (ns, d) => ns.forEach(n => { row(n, d); walk(n.kids || [], d + 1); });
  if (v.up.length) { t.body.append(el('div', 'pn-h', '위 — 부모·인터페이스·트레이트')); walk(v.up, 0); }
  t.body.append(el('div', 'pn-h', '이 클래스')); row(v.me, 0, true);
  t.body.append(el('div', 'pn-h', '아래 — 이것을 잇는 것 ' + v.total)); walk(v.down, 0); if (!v.down.length) t.body.append(el('div', 'pn-t', '없습니다'));
}
async function phpCalls(ed) {
  const h = phHere(ed); if (!h) return;
  try {
    const s = await phSym(h, 1), v = await x4('ph.callers', Object.assign({ root: h.R.key }, s));
    await openPanel('phc', '⇄ 호출 계층', '호출 계층', phCallsDraw, { R: h.R, sym: v.sym, me: v.me, dir: 'callers', first: v.list });
  } catch (e) { toast(e.message); }
}
const phName = s => s.kind === 'f' || s.kind === 'c' ? s.name : phShort(s.cls) + '::' + s.name;
function phCallsDraw(t) {
  const sw = dir => async () => { t.dir = dir; t.first = null; panelShow(t); };
  const a = pBtn('부르는 쪽', '누가 이것을 부르나', sw('callers')), b = pBtn('불리는 쪽', '이것이 무엇을 부르나(PHP 내장 함수는 뺌)', sw('callees')); (t.dir === 'callers' ? a : b).classList.add('on');
  t.bar.append(el('b', '', t.me ? phLabel(t.me) : phName(t.sym)), a, b, el('span', 'k', '▸ 를 누르면 한 단계 더'));
  const kids = async (sym, box, d, path, first) => {
    let ls; try { ls = first || (await x4('ph.' + t.dir, { root: t.R.key, sym })).list; } catch (e) { box.append(el('div', 'pn-t err', e.message)); return; }
    if (!ls.length) { const r = el('div', 'pn-r k', t.dir === 'callers' ? '부르는 곳이 없습니다' : '부르는 것이 없습니다'); r.style.paddingLeft = 20 + d * 20 + 'px'; box.append(r); return; }
    for (const n of ls) {
      const r = el('div', 'pn-r'), sub = el('div'), key = n.sym && n.sym.kind !== 'c' ? n.sym.cls + '::' + n.sym.name : '', loop = path.includes(key); r.style.paddingLeft = 8 + d * 20 + 'px';
      const tw = el('button', 'ph-tw', key && !loop ? '▸' : ''); tw.disabled = !key || loop; tw.setAttribute('aria-label', '펼치기');
      tw.onclick = async e => { e.stopPropagation(); if (sub.childNodes.length) { sub.replaceChildren(); tw.textContent = '▸'; return; } tw.textContent = '▾'; await kids(n.sym, sub, d + 1, path.concat(key)); };
      const at = t.dir === 'callers' ? n.at[0] : n, nm = t.dir === 'callers' ? (n.fn ? (n.cls ? phShort(n.cls) + '::' : '') + n.fn : n.path.split('/').pop() + ' (맨 바깥)') : n.to ? (n.new ? 'new ' + phShort(n.to.cls) : phLabel(n.to)) : n.name;
      const sure = t.dir === 'callers' ? n.sure : !!n.to;
      r.append(tw, el('span', 'm', nm + (loop ? ' ↻' : ''))); if (!sure) { const g = el('span', 'tag warn', '이름만 같음'); g.title = '변수 타입을 몰라 이름만 맞춘 것입니다'; r.append(g); } if (n.lib) r.append(el('span', 'tag', 'vendor'));
      r.append(el('span', 'k', t.dir === 'callers' && n.at.length > 1 ? n.at.length + '곳' : ''), el('span', 'n', n.path + ':' + at.line)); r.title = at.text; r.onclick = () => openFile(n.path, false, at.line, t.R);
      box.append(r, sub);
    }
  };
  kids(t.sym, t.body, 0, [t.sym.cls + '::' + t.sym.name], t.first);
}
/* Laravel — 새 메서드 이름을 부르는 모양으로: scopeLive → live · getFullNameAttribute → full_name(원래 낙타 모양이면 fullName). 모양이 안 맞으면 '' */
function phElo(via, nn, was) {
  if (via === 'rel') return nn;
  const m = via === 'scope' ? /^scope([A-Za-z_]\w*)$/i.exec(nn) : /^[gs]et(\w+)Attribute$/i.exec(nn); if (!m) return '';
  const c = m[1][0].toLowerCase() + m[1].slice(1); return via === 'scope' || /[A-Z]/.test(was) ? c : c.replace(/(.)(?=[A-Z])/g, '$1_').toLowerCase();
}
/* 이름 바꾸기 — true 면 여기서 처리함(취소 포함), false 면 예전 방식(글자 찾기)으로 */
async function phpRename(ed, R, f, pos, word) {
  let old = word.replace(/^\$/, ''); const dirty = Object.values(files).filter(x => x.rootPath === R.path && x.r.lang === 'php' && isDirty(x));
  if (dirty.length) { toast('저장 안 한 PHP 파일이 ' + dirty.length + '개 있습니다 — 모두 저장(Ctrl+K S)한 뒤 다시 불러 주세요'); return true; }
  const h = phHere(ed); if (!h) return true;
  let s; try { s = await phSym(h); } catch (e) { toast(e.message); return false; }
  if (!s && h.k === 'v') return phpRenameVar(R, f, pos, old);
  if (!s) return false;
  const el0 = s.sym && s.sym.kind === 'm' && s.sym.name.toLowerCase() !== old.toLowerCase() ? s.sym.name : ''; if (el0) old = el0;   // Laravel — ->active() 에서 불러도 scopeActive 를 바꾼다
  const nn = await askText('「' + old + '」 의 새 이름 — 바뀔 곳을 먼저 보여 줍니다', old); if (!nn || nn === old) return true;
  if (!/^[A-Za-z_\x80-\uffff][\w\x80-\uffff]*$/.test(nn)) { toast('이름으로 쓸 수 없는 글자가 있습니다'); return true; }
  toast('바뀔 곳을 찾는 중…');
  let v; try { v = await x4('ph.uses', Object.assign({ root: R.key }, s)); } catch (e) { toast(e.message); return true; }
  const lib = v.fam.filter(p => p.lib), kind = v.sym.kind;
  if (lib.length) { alert('「' + old + '」 은 ' + (lib[0].path === '<php>' ? 'PHP 내장' : 'vendor 패키지') + ' 의 ' + phLabel(lib[0]) + ' 와 이어져 있어 이름을 바꾸면 깨집니다. 바꾸지 않았습니다.'); return true; }
  if (kind === 'm' && /^__/.test(old)) { toast('매직 메서드는 이름을 바꾸지 않습니다'); return true; }
  const fam = new Set(v.fam.map(p => p.path + ':' + p.line)), hits = []; let asked = 0, away = 0, dropped = 0, elo = 0, odd = 0;
  const own = v.list.filter(o => !o.lib), txt = own.filter(o => o.st === 'text'), many = txt.length > 500, ls = many ? own.filter(o => o.st !== 'text') : own, vend = v.list.length - own.length, fs = [...new Set(ls.map(o => o.path))];
  for (const p of fs.slice(0, 400)) {
    const g = await loadFile(R, p, true); if (!g || !g.model) continue;
    if (!tabs.some(x => x.id === fid(R.path, p)) && !isDirty(g)) await refreshQuiet(g);
    for (const o of ls.filter(o => o.path === p)) {
      let st = o.st;
      if (st === 'ask' && (o.far ? away++ < 300 : asked++ < 500)) { const d = await phDef(g, o.line, o.col); if (d) st = d.some(q => fam.has(q.path + ':' + q.line)) ? 'sure' : 'no'; }
      if (st === 'no') { dropped++; continue; }
      if (st === 'ask' && o.far) st = 'far';
      const rg = new monaco.Range(o.line, o.col, o.line, o.col + o.len), was = g.model.getValueInRange(rg); if (was.toLowerCase() !== (o.via ? o.got : old).toLowerCase()) continue;
      const text = o.via ? phElo(o.via, nn, was) : nn; if (o.via) { elo++; if (!text) { odd++; st = 'ask'; } }
      hits.push({ f: g, rg, text: text || was, was, lsp: st, on: st === 'sure', line: g.model.getLineContent(o.line) });
    }
  }
  if (!hits.length) { toast('바뀔 곳이 없습니다'); return true; }
  const note = [];
  if (v.fam.length > 1) note.push('같이 바뀌는 정의 ' + v.fam.length + '곳(인터페이스·부모·재정의)');
  if (elo) note.push('Laravel 이 다른 모양으로 부르는 곳 ' + elo + '곳도 봅니다(관계 속성·scope·접근자) — with(\'…\') 같은 문자열은 「글자만」 에서');
  if (odd) note.unshift('⚠ 「' + nn + '」 은 ' + (/^scope/i.test(old) ? 'scope…' : 'get…Attribute') + ' 모양이 아니라서 부르는 ' + odd + '곳을 어떻게 바꿀지 알 수 없습니다 — 그대로 둡니다');
  if (dropped) note.push('이름은 같지만 다른 클래스의 것 ' + dropped + '곳은 뺐습니다');
  if (vend) note.push('vendor 안의 ' + vend + '곳은 바꾸지 않습니다');
  if (asked > 500) note.push('⚠ 흔한 이름이라 타입 확인은 500곳까지만 했습니다 — 나머지 ' + (asked - 500) + '곳은 「이름만 같은 곳」 에');
  if (many) note.push('문자열·주석의 같은 글자 ' + txt.length + '곳은 너무 많아 뺐습니다');
  if (fs.length > 400) note.push('⚠ 파일이 많아 앞의 400개만 보여 줍니다');
  const same = await x4('ph.taken', { root: R.key, sym: v.sym, name: nn }).catch(() => ({ list: [] }));
  if (same.list.length) note.unshift('⚠ 「' + nn + '」 이 이미 있습니다 — ' + same.list.map(phLabel).join(', '));
  const me = kind === 'c' && v.fam[0] && v.fam[0].path.split('/').pop().toLowerCase() === (old + '.php').toLowerCase() ? v.fam[0].path : '';
  if (me) note.push('파일 이름도 ' + nn + '.php 로 바꿉니다');
  await openPanel('rn', '⇄ 이름 바꾸기', old + ' → ' + nn, rnDraw, { R, old, nn, hits, note: note.join(' · '), more: v.more, groups: [['sure', '타입까지 맞는 곳'], ['ask', '이름만 같은 곳 — 변수 타입을 몰라 확인이 필요합니다'], ['far', '적힌 타입은 다른 클래스인 곳 — 대개 그대로 둡니다'], ['text', '글자만 같은 곳 — 문자열·주석, 보고 체크']], after: me ? async (_by, saved) => {
    if (!saved) { toast('저장 안 된 파일이 있어 파일 이름은 그대로 두었습니다'); return; }
    try { const r = await x4('ph.mvfile', { root: R.key, path: me, name: nn }), id = fid(R.path, me), had = tabs.some(x => x.id === id); tabs = tabs.filter(x => x.id !== id); dropFile(id); if (had) await openFile(r.path, true, 0, R); } catch (e) { toast(e.message); }
  } : null });
  return true;
}
/* 클래스를 다른 네임스페이스로(12-16, phpmove.py) — 파일도 psr-4 자리로. 바뀔 곳은 이름 바꾸기와 같은 화면에서 고른다 */
async function phpMoveClass(ed) {
  const h = phHere(ed); if (!h) return; const R = h.R;
  const dirty = Object.values(files).filter(x => x.rootPath === R.path && isDirty(x)); if (dirty.length) { toast('저장 안 한 파일이 ' + dirty.length + '개 있습니다 — 모두 저장(Ctrl+K S)한 뒤 다시 불러 주세요'); return; }
  let s, v; try { s = await phSym(h).catch(() => null); if (!s || !s.sym || s.sym.kind !== 'c') s = { encl: { path: h.f.path, line: h.pos.lineNumber }, cls: 1 }; v = await x4('ph.move', Object.assign({ root: R.key }, s)); } catch (e) { toast(e.message); return; }
  const t = await askText('「' + v.old.split('\\').pop() + '」 을 옮길 곳 — 네임스페이스(App\\Domain) 또는 폴더(src/Domain)', v.old); if (!t || t === v.old) return;
  toast('바뀔 곳을 찾는 중…'); try { v = await x4('ph.move', Object.assign({ root: R.key, target: t }, s)); } catch (e) { toast(e.message); return; }
  const hits = []; let g = null;
  for (const e of v.edits) {
    if (!g || g.path !== e.path) { g = await loadFile(R, e.path, true); if (g && g.model && !isDirty(g)) await refreshQuiet(g); } if (!g || !g.model) { v.notes.unshift('⚠ 열지 못한 파일 — ' + e.path); continue; }
    const rg = new monaco.Range(e.line, e.col, e.line, e.col + e.len); hits.push({ f: g, rg, text: e.text, was: g.model.getValueInRange(rg), lsp: e.g, on: true, line: g.model.getLineContent(e.line) });
  }
  if (v.move) v.notes.unshift('파일도 ' + v.move + ' 로 옮깁니다');
  await openPanel('rn', '⇄ 클래스 옮기기', v.old + ' → ' + v.new, rnDraw, { R, old: v.old, nn: v.new, hits, note: v.notes.join(' · '), groups: [['sure', '코드 — 네임스페이스·use·온전한 이름'], ['doc', '문서 주석'], ['str', '문자열·설정 파일에 적힌 온전한 이름']], after: v.move ? async (_by, saved) => {
    if (!saved) { toast('저장 안 된 파일이 있어 파일은 그대로 두었습니다'); return; }
    try { const r = await x4('ph.mvcls', { root: R.key, path: v.path, to: v.move }), id = fid(R.path, v.path); tabs = tabs.filter(x => x.id !== id); dropFile(id); await openFile(r.path, true, 0, R); } catch (e) { toast(e.message); }
  } : null });
}
/* 테스트로 가기·만들기(Ctrl+Shift+T) */
async function phpTest(ed) {
  const h = phHere(ed); if (!h) return; const at = { root: h.R.key, path: h.f.path, line: h.pos.lineNumber };
  let v; try { v = await x4('ph.test', at); } catch (e) { toast(e.message); return; }
  const go = p => openFile(p.path, false, p.line || 1, h.R), mk = async () => { try { const r = await x4('ph.testnew', at); await post('/api/ide/write', { create: true, root: h.R.key, path: r.path, text: r.text }); dirCache = {}; drawTree(); await openFile(r.path, false, 1, h.R); toast('시험을 만들었습니다 — Ctrl+Shift+F10 으로 돌려 보세요'); } catch (e) { toast(e.message); } };
  if (v.list.length === 1) return go(v.list[0]);
  const xs = v.list.map(p => ({ label: p.cls.split('\\').pop(), sub: p.path, run: () => go(p) })); if (v.make && !v.list.length) xs.push({ label: '＋ 새 시험 만들기', sub: v.make, run: mk }); v.use.forEach(p => xs.push({ label: p.split('/').pop().replace(/\.php$/, ''), sub: p + ' — ' + v.me + ' 을 씀', run: () => go({ path: p }) }));
  if (!xs.length) { toast(v.test ? '이 시험이 보는 클래스를 이름으로 찾지 못했습니다' : '시험이 없습니다'); return; }
  const i = await phPick(v.list.length ? '어느 것으로 갈까요' : v.me + ' 의 시험', xs); if (i) i.run();
}
async function phpRenameVar(R, f, pos, old) {                               // 함수 안 변수 — 언어 서버가 같은 변수로 보는 자리만
  const g = await lspReady(f.model); if (!g) return false;
  let r; try { r = await lspReq(g.lsp, 'textDocument/documentHighlight', { textDocument: { uri: g.lspUri }, position: lspPos(pos) }, 8000); } catch (_) { return false; }
  if (!r || !r.length) return false;
  if (old === 'this') { toast('$this 는 바꿀 수 없습니다'); return true; }
  const nn = await askText('변수 「$' + old + '」 의 새 이름', old); if (!nn || nn.replace(/^\$/, '') === old) return true;
  const n2 = nn.replace(/^\$/, ''); if (!/^[A-Za-z_\x80-\uffff][\w\x80-\uffff]*$/.test(n2)) { toast('이름으로 쓸 수 없는 글자가 있습니다'); return true; }
  const es = r.map(x => lspRange(x.range)).map(rg => ({ rg, t: f.model.getValueInRange(rg) })).filter(x => x.t.replace(/^\$/, '') === old).map(x => ({ range: x.rg, text: (x.t[0] === '$' ? '$' : '') + n2 }));
  f.model.pushStackElement(); f.model.pushEditOperations([], es, () => null); f.model.pushStackElement(); toast('$' + old + ' → $' + n2 + ' ' + es.length + '곳(Ctrl+Z 로 되돌림)');
  return true;
}
/* 줄 위 표시 — ↑ 부모 · ↓ 구현 n */
let phLensOn = store.get('phLens', 1), phLensEv = null;
function phSetup() {                                                       // loadMonaco 가 편집기를 만든 뒤 부른다
  vueSetup(); phFixSetup(); sqSetup(); fwSetup(); pvSetup(); jsSetup(); goSetup(); rsSetup(); jvSetup(); csSetup(); phLensEv = new monaco.Emitter();
  monaco.editor.registerCommand('dnc.ph.down', (_a, R, sym) => x4('ph.impl', { root: R.key, sym }).then(v => phGo(R, v.list, '구현·재정의 ' + v.list.length)).catch(e => toast(e.message)));
  monaco.editor.registerCommand('dnc.ph.up', (_a, R, sym) => x4('ph.impl', { root: R.key, sym }).then(v => phGo(R, v.up, '부모 쪽 정의 ' + v.up.length)).catch(e => toast(e.message)));
  monaco.languages.registerCodeLensProvider('php', { onDidChange: phLensEv.event, async provideCodeLenses(model) {
    const f = fileOfModel(model), R = f && roots.find(x => x.path === f.rootPath), none = { lenses: [], dispose() {} }; if (!phLensOn || !R || R.kind === 'remote') return none;
    if (!f.phLens || !isDirty(f)) try { f.phLens = (await x4('ph.lens', { root: R.key, path: f.path })).list; f.phLensV = model.getVersionId(); } catch (_) { return none; }
    if (isDirty(f) && f.phLensV !== model.getVersionId()) return none;      // 고치는 동안은 줄이 어긋나니 숨겼다가 저장하면 다시
    const out = [];
    for (const l of f.phLens) {
      const range = new monaco.Range(l.line, 1, l.line, 1), sym = { cls: l.cls, kind: l.kind, name: l.name };
      if (l.up) out.push({ range, command: { id: 'dnc.ph.up', title: '↑ 부모' + (l.up > 1 ? ' ' + l.up : ''), arguments: [R, sym] } });
      if (l.down) out.push({ range, command: { id: 'dnc.ph.down', title: '↓ ' + (l.kind === 'c' ? '잇는 클래스 ' : l.abs ? '구현 ' : '재정의 ') + l.down, arguments: [R, sym] } });
    }
    return { lenses: out, dispose() {} };
  } });
}
/* Alt+Enter — 무료 언어 서버는 잘못만 알려 준다. 고치는 것은 phpfix.py 가 만든다(편집기에 넣기만, Ctrl+Z 한 번) */
const phEdits = es => es.map(e => ({ range: new monaco.Range(e.line, e.col, e.endLine, e.endCol), text: e.text }));
async function phMake(f, body, from) {
  const R = roots.find(x => x.path === f.rootPath), ver = f.model.getVersionId();
  try {
    if (body.ask) {
      const v = await x4('ph.choices', Object.assign({ root: R.key, path: f.path, text: f.model.getValue() }, from, { ask: body.ask }));
      if (!v.list.length) { toast('고를 것이 없습니다'); return; }
      const p = await phPick({ override: '다시 적을 메서드', ctor: '생성자로 받을 속성', access: '만들 getter · setter' }[body.ask] + ' — Ctrl+Space 체크', v.list, true); if (!p || !p.length) return;
      body = { act: body.ask, picks: p.map(i => i.id) };
    }
    const r = await x4('ph.make', Object.assign({ root: R.key, path: f.path, text: f.model.getValue() }, from, body));
    if (f.model.getVersionId() !== ver) { toast('그사이 글이 바뀌었습니다 — 다시 불러 주세요'); return; }
    if (!r.edits.length) { toast(body.act === 'uses' ? '정리할 use 가 없습니다' : '넣을 것이 없습니다'); return; }
    f.model.pushStackElement(); f.model.pushEditOperations([], phEdits(r.edits), () => null); f.model.pushStackElement();
    const last = r.edits[r.edits.length - 1], shift = r.edits.slice(0, -1).reduce((n, e) => n + e.text.split('\n').length - 1, 0);
    if (editor.getModel() === f.model && body.act !== 'uses') { const ln = Math.min(f.model.getLineCount(), last.line + shift + (last.text.startsWith('\n') ? 1 : 0)); editor.revealLineInCenterIfOutsideViewport(ln); editor.setPosition({ lineNumber: ln, column: f.model.getLineFirstNonWhitespaceColumn(ln) || 1 }); }
  } catch (e) { toast(e.message); }
}
const phGen = ask => ed => { const h = phHere(ed); if (h) phMake(h.f, ask === 'uses' || ask === 'implement' ? { act: ask } : { ask }, { line: h.pos.lineNumber }); };
let phHintOn = store.get('phHint', 1), phHintEv = null;
function phFixSetup() {
  monaco.editor.registerCommand('dnc.ph.make', (_a, id, body, from) => { const f = files[id]; if (f) phMake(f, body, from); });
  monaco.languages.registerCodeActionProvider('php', { async provideCodeActions(model, range, ctx) {
    const f = fileOfModel(model), R = f && roots.find(x => x.path === f.rootPath), none = { actions: [], dispose() {} }; if (!R || R.kind === 'remote') return none;
    if (ctx.trigger === 2 && !ctx.markers.length) return none;               // 커서만 옮길 때는 밑줄이 있는 자리에서만 묻는다
    const pos = range.getStartPosition ? range.getStartPosition() : { lineNumber: range.startLineNumber, column: range.startColumn }, w = model.getWordAtPosition(pos);
    let v; try { v = await x4('ph.actions', { root: R.key, path: f.path, text: model.getValue(), line: pos.lineNumber, col: pos.column, word: w ? w.word : '' }); } catch (_) { return none; }
    const from = { line: pos.lineNumber, word: w ? w.word : '' };
    return { dispose() {}, actions: v.list.map(a => Object.assign({ title: a.title, kind: a.fix ? 'quickfix' : 'refactor', isPreferred: !!a.fix }, a.fix ? { diagnostics: ctx.markers } : {},
      a.edits ? { edit: { edits: phEdits(a.edits).map(e => ({ resource: model.uri, textEdit: e, versionId: model.getVersionId() })) } } : { command: { id: 'dnc.ph.make', title: a.title, arguments: [fid(f.rootPath, f.path), a.ask ? { ask: a.ask } : { act: a.act }, from] } })) };
  } }, { providedCodeActionKinds: ['quickfix', 'refactor'] });
  phHintEv = new monaco.Emitter();
  monaco.languages.registerInlayHintsProvider('php', { onDidChangeInlayHints: phHintEv.event, async provideInlayHints(model, range, tk) {
    const f = fileOfModel(model), R = f && roots.find(x => x.path === f.rootPath), none = { hints: [], dispose() {} }; if (!phHintOn || !R || R.kind === 'remote') return none;
    await new Promise(r => setTimeout(r, 150)); if (tk.isCancellationRequested) return none;   // 치는 동안 몰아 부르지 않게
    let v; try { v = await x4('ph.hints', { root: R.key, path: f.path, text: model.getValue(), from: range.startLineNumber, to: range.endLineNumber }); } catch (_) { return none; }
    return { dispose() {}, hints: v.list.map(h => ({ position: { lineNumber: h[0], column: h[1] }, label: h[2] + ':', kind: 2, paddingRight: true })) };
  } });
}
X4('PHP — 인자 이름 힌트 켜기·끄기', '부르는 자리 앞에 흐리게', () => { phHintOn = phHintOn ? 0 : 1; store.set('phHint', phHintOn); if (phHintEv) phHintEv.fire(); toast('인자 이름 힌트를 ' + (phHintOn ? '켰습니다' : '껐습니다')); });
const PH_CMDS = [['impl', '구현·재정의로 가기', phpImpl, () => [monaco.KeyMod.CtrlCmd | monaco.KeyMod.Alt | monaco.KeyMod.Shift | monaco.KeyCode.KeyB], 'Ctrl+Alt+Shift+B'],
  ['super', '부모 쪽 정의로 가기', phpSuper, () => [monaco.KeyMod.CtrlCmd | monaco.KeyCode.KeyU], 'Ctrl+U'],
  ['tree', '클래스 계층', phpTree, () => [], ''], ['calls', '호출 계층 — 누가 부르나', phpCalls, () => [monaco.KeyMod.CtrlCmd | monaco.KeyMod.Alt | monaco.KeyCode.KeyH], 'Ctrl+Alt+H'],
  ['override', '부모 메서드 다시 적기', phGen('override'), () => [monaco.KeyMod.CtrlCmd | monaco.KeyCode.KeyO], 'Ctrl+O'], ['implement', '빠진 메서드 구현', phGen('implement'), () => [], ''],
  ['ctor', '생성자 만들기', phGen('ctor'), () => [], ''], ['access', 'getter · setter 만들기', phGen('access'), () => [], ''],
  ['move', '클래스를 다른 네임스페이스로 옮기기', phpMoveClass, () => [], ''], ['test', '테스트로 가기 · 만들기', phpTest, () => [monaco.KeyMod.CtrlCmd | monaco.KeyMod.Shift | monaco.KeyCode.KeyT], 'Ctrl+Shift+T'],
  ['uses', 'use 정리(안 쓰는 것 빼고 정렬)', phGen('uses'), () => [monaco.KeyMod.CtrlCmd | monaco.KeyMod.Alt | monaco.KeyCode.KeyO], 'Ctrl+Alt+O']];
PH_CMDS.forEach(([, l, fn, , key]) => EXTRA_CMDS.push({ label: 'PHP — ' + l, sub: '커서 자리 기준', key: key || undefined, run: () => fn(editor) }));
X4('PHP — 줄 위 표시(↑ 부모 · ↓ 구현) 켜기·끄기', '지금 보는 PHP 파일에', () => { phLensOn = phLensOn ? 0 : 1; store.set('phLens', phLensOn); if (phLensEv) phLensEv.fire(); toast('줄 위 표시를 ' + (phLensOn ? '켰습니다' : '껐습니다')); });
/* ===== JS·TS 도구 (12-16, 서버 jstool.py) — 프로젝트에 깔린 Biome·Prettier 로 정리, ESLint 밑줄·고치기, Vitest·Jest 시험 오가기 ===== */
const JS_FMT = /\.([mc]?[jt]sx?|vue|svelte|astro|css|scss|less|html?|jsonc?|json5|ya?ml|mdx?|graphql|gql)$/i, JS_SRC = /\.([mc]?[jt]sx?|vue|svelte)$/i;
const jsRoot = f => { const R = f && f.model && roots.find(x => x.path === f.rootPath); return R && R.kind !== 'remote' ? R : null; };
function setWhole(m, text) {                                                  // 바뀐 줄만 갈아 끼운다 — 커서·접기·책갈피가 남는다
  const a = m.getValue().split(/\r?\n/), b = text.replace(/\r\n/g, '\n').split('\n'); let i = 0, j = 0;
  while (i < a.length && i < b.length && a[i] === b[i]) i++;
  while (j < a.length - i && j < b.length - i && a[a.length - 1 - j] === b[b.length - 1 - j]) j++;
  if (i === a.length && i === b.length) return false;
  const last = a.length - j, mid = b.slice(i, b.length - j);
  const rg = j ? new monaco.Range(i + 1, 1, last + 1, 1) : i ? new monaco.Range(i, m.getLineMaxColumn(i), a.length, m.getLineMaxColumn(a.length)) : m.getFullModelRange();
  m.pushStackElement(); m.pushEditOperations([], [{ range: rg, text: j ? mid.map(l => l + '\n').join('') : i ? mid.map(l => '\n' + l).join('') : mid.join('\n') }], () => null); m.pushStackElement(); return true;
}
async function fmtCode(ed) {                                                  // 코드 정리(Ctrl+Alt+L) — 프로젝트 규칙이 있으면 그대로, 없으면 편집기·언어 서버가
  const f = fileOfModel(ed.getModel()), R = jsRoot(f);
  if (R && (JS_FMT.test(f.path) || /\.(go|rs)$/i.test(f.path))) {
    const ver = f.model.getVersionId(); let v; try { v = await x4(/\.go$/i.test(f.path) ? 'go.format' : /\.rs$/i.test(f.path) ? 'rs.format' : 'js.format', { root: R.key, path: f.path, text: f.model.getValue().replace(/\r\n/g, '\n') }); } catch (e) { toast(e.message); return; }
    if (v.tool) { if (f.model.isDisposed() || f.model.getVersionId() !== ver) { toast('그사이 글이 바뀌었습니다 — 다시 불러 주세요'); return; } toast(setWhole(f.model, v.text) ? v.tool + ' 로 정리했습니다' : v.tool + ' — 고칠 것이 없습니다'); return; }
  }
  ed.trigger('dnc', 'editor.action.formatDocument', {});
}
const esOk = R => store.get('eslint:' + R.path, null);                         // 1 켬 · 0 끔 · null 아직 안 물음
async function esScan(f) {
  const R = jsRoot(f); if (!R || f.model.isDisposed() || !JS_SRC.test(f.path)) return;
  if (f.esAt == null) { f.esAt = 0; try { f.esAt = (await x4('js.lintat', { root: R.key, path: f.path })).ok ? 1 : 0; } catch (_) {} if (f.esAt && cur && files[cur.id] === f) loadStatus(); }
  if (!f.esAt || f.model.isDisposed()) return;
  if (!esOk(R)) { monaco.editor.setModelMarkers(f.model, 'eslint', []); f.esFix = []; f.esN = null; f.esErr = ''; return; }
  if (f.esBusy) { f.esMore = 1; return; }
  f.esBusy = 1; const ver = f.model.getVersionId(); let v; try { v = await x4('js.lint', { root: R.key, path: f.path, text: f.model.getValue() }); } catch (e) { v = { list: [], err: e.message }; } f.esBusy = 0;
  if (f.esMore) { f.esMore = 0; return esScan(f); }
  if (f.model.isDisposed() || f.model.getVersionId() !== ver) return;
  const S = monaco.MarkerSeverity; f.esErr = v.err; f.esN = v.list.length;
  f.esFix = v.list.filter(x => x[7]).map(x => ({ key: x[0] + ':' + x[1] + ':' + x[6], rule: x[6], ver, range: monaco.Range.fromPositions(f.model.getPositionAt(x[7][0]), f.model.getPositionAt(x[7][1])), text: x[7][2] }));
  monaco.editor.setModelMarkers(f.model, 'eslint', v.list.map(x => ({ startLineNumber: x[0], startColumn: x[1], endLineNumber: x[2], endColumn: x[3], severity: x[4] === 2 ? S.Error : S.Warning, message: x[5], code: x[6] || undefined, source: 'ESLint' })));
  if (cur && files[cur.id] === f) loadStatus();
}
async function esFixAll(ed) {
  const f = fileOfModel((ed || editor).getModel()), R = jsRoot(f); if (!R || !f.esAt) { toast('이 파일에 쓸 ESLint 설정이나 설치가 없습니다'); return; }
  if (!esOk(R) && !esAsk(R)) return;
  let n = 0; for (let i = 0; i < 8; i++) {                                     // 겹치는 고침은 다음 바퀴에 — ESLint --fix 와 같은 차례
    const ver = f.model.getVersionId(); let v; try { v = await x4('js.lint', { root: R.key, path: f.path, text: f.model.getValue() }); } catch (e) { toast(e.message); return; }
    if (v.err) { toast('ESLint — ' + v.err); return; } if (f.model.getVersionId() !== ver) { toast('그사이 글이 바뀌었습니다 — 다시 불러 주세요'); return; }
    let end = -1; const es = v.list.map(x => x[7]).filter(Boolean).sort((a, b) => a[0] - b[0] || a[1] - b[1]).filter(x => x[0] > end && (end = x[1], true)); if (!es.length) break;
    if (!i) f.model.pushStackElement(); n += es.length; f.model.pushEditOperations([], es.map(x => ({ range: monaco.Range.fromPositions(f.model.getPositionAt(x[0]), f.model.getPositionAt(x[1])), text: x[2] })), () => null);
  }
  f.model.pushStackElement(); toast(n ? 'ESLint 로 ' + n + '곳 고쳤습니다(Ctrl+Z 로 되돌림)' : 'ESLint 가 스스로 고칠 것은 없습니다'); esScan(f);
}
function esAsk(R) {
  if (!confirm('「' + R.name + '」 에서 ESLint 를 켤까요?\n\n이 폴더의 eslint.config.js 와 플러그인은 코드라서 켜면 내 PC 에서 실행됩니다. 믿는 프로젝트만 켜세요.')) return false;
  store.set('eslint:' + R.path, 1); Object.values(files).forEach(esScan); loadStatus(); return true;
}
ON_LOAD.push(f => { if (!jsRoot(f) || !JS_SRC.test(f.path)) return; f.model.onDidChangeContent(() => { clearTimeout(f.esT); f.esT = setTimeout(() => esScan(f), 1200); }); esScan(f); });
STATUS_EXTRA.push(sp => {
  const f = cur && cur.kind === 'file' && files[cur.id], R = jsRoot(f); if (!R || !f.esAt) return; const on = esOk(R);
  const s = sp(on ? f.esErr ? 'ESLint ⚠' : f.esN == null ? 'ESLint 보는 중…' : 'ESLint' + (f.esN ? ' ' + f.esN : ' ✓') : 'ESLint 켜기', on && f.esErr ? 'hi' : '', on ? f.esErr || '누르면 이 폴더에서 끕니다' : '이 프로젝트의 ESLint 로 밑줄 긋기'); s.style.cursor = 'pointer';
  s.onclick = () => { if (!on) esAsk(R); else if (confirm('이 폴더에서 ESLint 를 끌까요?' + (f.esErr ? '\n\n지금 오류: ' + f.esErr : ''))) { store.set('eslint:' + R.path, 0); Object.values(files).forEach(esScan); loadStatus(); } };
});
async function jsTest(ed) {                                                   // 시험 ↔ 소스(Ctrl+Shift+T), 없으면 만들기
  const f = fileOfModel((ed || editor).getModel()), R = jsRoot(f); if (!R) return; if (f.r.lang === 'rust') return rsTest(f, R, ed || editor); const at = { root: R.key, path: f.path }, api = f.r.lang === 'go' ? 'go.' : f.r.lang === 'java' ? 'jv.' : f.r.lang === 'csharp' ? 'cs.' : 'js.';
  let v; try { v = await x4(api + 'test', at); } catch (e) { toast(e.message); return; }
  const go = p => openFile(p, false, 1, R), nm = p => p.split('/').pop(); if (v.list.length === 1) return go(v.list[0]);
  const xs = v.list.map(p => ({ label: nm(p), sub: p, run: () => go(p) }));
  if (v.make) xs.push({ label: '＋ 새 시험 만들기', sub: v.make, run: async () => { try { const r = await x4(api + 'testnew', at); await post('/api/ide/write', { create: true, root: R.key, path: r.path, text: r.text }); dirCache = {}; drawTree(); await openFile(r.path, false, 1, R); toast('시험을 만들었습니다 — Ctrl+Shift+F10 으로 돌려 보세요'); } catch (e) { toast(e.message); } } });
  v.use.forEach(p => xs.push({ label: nm(p), sub: p + ' — ' + v.me + ' 을 씀', run: () => go(p) }));
  if (!xs.length) { toast(v.test ? '이 시험이 보는 파일을 이름으로 찾지 못했습니다' : '시험이 없습니다'); return; }
  const i = await phPick(v.list.length ? '어느 것으로 갈까요' : v.me + ' 의 시험', xs); if (i) i.run();
}
async function jsRunTests(R, path) {                                          // 지금 시험 파일 돌리기(Ctrl+Shift+F10)
  let ks = []; try { ks = (await get('/api/ide/runhints', { root: R.key })).tests; } catch (_) {}
  const k = ks.find(k => k === 'vitest' || k === 'jest'); if (!k) { toast('이 폴더에 Vitest 나 Jest 가 깔려 있지 않습니다 — npm install 을 먼저 하세요'); return; }
  openTests(R, k, path);
}
function jsSetup() {
  for (const g of ['typescript', 'javascript', 'html', 'vue']) monaco.languages.registerCodeActionProvider(g, { provideCodeActions(model, _r, ctx) {
    const f = fileOfModel(model), ms = ctx.markers.filter(m => m.source === 'ESLint'); if (!f || !ms.length) return { actions: [], dispose() {} };
    const out = []; for (const m of ms) { const x = (f.esFix || []).find(x => x.key === m.startLineNumber + ':' + m.startColumn + ':' + (m.code && m.code.value || m.code || '')); if (x && x.ver === model.getVersionId()) out.push({ title: 'ESLint 로 고치기 — ' + x.rule, kind: 'quickfix', isPreferred: true, diagnostics: [m], edit: { edits: [{ resource: model.uri, textEdit: { range: x.range, text: x.text }, versionId: model.getVersionId() }] } }); }
    if ((f.esFix || []).length) out.push({ title: '이 파일 전체를 ESLint 로 고치기', kind: 'quickfix', diagnostics: ms, command: { id: 'dnc.es.all', title: '' } });
    const ln = ms[0].startLineNumber, rules = [...new Set(ms.filter(m => m.startLineNumber === ln).map(m => m.code && m.code.value || m.code).filter(Boolean))], ind = /^\s*/.exec(model.getLineContent(ln))[0], up = model.getLanguageId() === 'vue' && model.getValueInRange(new monaco.Range(1, 1, ln, 1)), tpl = up && up.lastIndexOf('<script') <= up.lastIndexOf('</script');
    if (rules.length) out.push({ title: '이 줄만 넘어가기 — eslint-disable-next-line', kind: 'quickfix', diagnostics: ms, edit: { edits: [{ resource: model.uri, textEdit: { range: new monaco.Range(ln, 1, ln, 1), text: ind + (tpl ? '<!-- eslint-disable-next-line ' + rules.join(', ') + ' -->' : '// eslint-disable-next-line ' + rules.join(', ')) + '\n' }, versionId: model.getVersionId() }] } });
    return { actions: out, dispose() {} };
  } }, { providedCodeActionKinds: ['quickfix'] });
  monaco.editor.registerCommand('dnc.es.all', () => esFixAll(editor));
}
X4('JS·TS — 이 폴더에서 ESLint 켜기·끄기', '설정 파일이 코드라서 폴더마다 정합니다', () => { const f = cur && files[cur.id], R = jsRoot(f) || localRoot(); if (!R) return; if (!esOk(R)) { esAsk(R); return; } store.set('eslint:' + R.path, 0); Object.values(files).forEach(esScan); loadStatus(); toast('ESLint 를 껐습니다'); });
X4('JS·TS — 이 파일을 ESLint 로 고치기', '프로젝트 규칙 · 스스로 고칠 수 있는 것만', () => esFixAll(editor));
X4('JS·TS·Go·Rust·Java·C# — 테스트로 가기 · 만들기', 'Ctrl+Shift+T', () => jsTest(editor));
/* ===== Go(12-16, 서버 gotool.py) — gopls 는 ide.html 의 언어 서버 다리로, 여기는 golangci-lint · 시험 · 원본 보기 ===== */
const goOk = R => store.get('golint:' + R.path, null), goRes = {}, goKey = f => f.rootPath + '|' + f.path.split('/').slice(0, -1).join('/');
const goDir = p => p.split('/').slice(0, -1).join('/');
function goRunCmd(path) {                                                      // main 패키지는 파일 하나가 아니라 폴더로 돌린다(//go:build ignore 는 파일로)
  const f = cur && files[cur.id], s = f && f.path === path && f.model ? f.model.getValue() : ''; if (s && !/^package main\b/m.test(s)) return '';
  return /^\/\/go:build ignore\b/m.test(s) ? 'go run "' + path + '"' : 'go run "./' + goDir(path) + '"';
}
async function goTests(R, path, name) {                                        // 시험 파일 하나, 또는 시험 하나
  const f = files[fid(R.path, path)]; if (f && isDirty(f)) await save(f, false, true);
  if (/\.rs$/i.test(path)) return openTests(R, 'cargo', path + (name ? '::' + name : ''));
  openTests(R, 'go', name ? (goDir(path) || '.') + '::' + name : path);
}
async function goSrc(uri, sel) {                                               // 작업 폴더 밖의 정의(Go·Rust) — 표준 라이브러리·받아 둔 모듈만, 읽기 전용
  const f = cur && files[cur.id], R = jsRoot(f) || localRoot(); if (!R) return; const jdt = lspRaw[uri.toString()], full = jdt ? uri.path.split('/').slice(-2).join('.').replace(/\.class$/, '') : uri.fsPath, id = 'gosrc::' + (jdt ? jdt[1] : full);
  let t = tabs.find(x => x.id === id);
  if (!t) { let v; try { v = jdt ? { name: full.split('.').pop() + '.java', text: await lspReq(jdt[0], 'java/classFileContents', { uri: jdt[1] }, 20000) || '// 내용을 읽지 못했습니다' } : await x4(/\.rs$/.test(full) ? 'rs.src' : /\.cs$/.test(full) ? 'cs.src' : 'go.src', { root: R.key, full }); } catch (e) { toast(e.message); return; } t = { kind: 'view', id, root: R.key, rootPath: R.path, tab: v.name, label: full + ' — 읽기 전용', model: monaco.editor.createModel(v.text, jdt ? 'java' : /\.rs$/.test(full) ? 'rust' : /\.cs$/.test(full) ? 'csharp' : 'go') }; tabs.push(t); }
  await show(t); const l = sel && (sel.startLineNumber || sel.lineNumber); if (l) { editor.revealLineInCenter(l); editor.setPosition({ lineNumber: l, column: sel.startColumn || sel.column || 1 }); } editor.focus();
}
function goPaint(f) {
  const v = goRes[goKey(f)]; if (!v || !f.model || f.model.isDisposed() || isDirty(f)) return; const xs = v.files[f.path] || [], ver = f.model.getVersionId(), S = monaco.MarkerSeverity;   // 저장된 것을 본 결과라 고치는 중인 파일엔 안 그린다
  f.glN = xs.length; f.glErr = v.err; f.glFix = xs.filter(x => x[5]).map(x => ({ key: x[0] + ':' + x[1] + ':' + x[4], rule: x[4], ver, edits: x[5].map(e => ({ range: new monaco.Range(e[0], e[1], e[2], e[3]), text: e[4] })) }));
  monaco.editor.setModelMarkers(f.model, 'golangci', xs.map(x => { const w = f.model.getWordAtPosition({ lineNumber: Math.min(x[0], f.model.getLineCount()), column: x[1] }); return { startLineNumber: x[0], startColumn: x[1], endLineNumber: x[0], endColumn: w ? w.endColumn : x[1] + 1, severity: x[2] === 2 ? S.Warning : S.Info, message: x[3], code: x[4], source: 'golangci-lint' }; }));
}
async function goScan(f, saved) {
  const R = jsRoot(f); if (!R || f.r.lang !== 'go' || f.model.isDisposed()) return; const k = goKey(f), draw = () => { if (cur && files[cur.id] === f) loadStatus(); };
  if (f.glAt == null) { f.glAt = 0; try { f.glAt = (await x4('go.lintat', { root: R.key, path: f.path })).ok ? 1 : 0; } catch (_) {} if (f.glAt) draw(); }
  if (!f.glAt || !goOk(R)) return; const v = goRes[k] = goRes[k] || { files: {}, err: '' };
  if (v.busy) { v.more = v.more || saved; return; } if (v.done && !saved) { goPaint(f); draw(); return; }
  v.busy = 1; draw(); let r; try { r = await x4('go.lint', { root: R.key, path: f.path }); } catch (e) { r = { files: {}, err: e.message }; } v.busy = 0;
  if (v.more) { v.more = 0; return goScan(f, true); } if (!goOk(R)) return; v.done = 1; v.files = r.files; v.err = r.err;
  for (const g of Object.values(files)) if (g.model && g.r && g.r.lang === 'go' && goKey(g) === k) goPaint(g); draw();
}
function goAsk(R) {
  if (!confirm('「' + R.name + '」 에서 golangci-lint 를 켤까요?\n\n저장할 때마다 그 패키지를 내 PC 에서 검사합니다. 설정 파일이 플러그인을 부를 수도 있으니 믿는 프로젝트만 켜세요.')) return false;
  store.set('golint:' + R.path, 1); Object.values(files).forEach(f => { if (f.model) goScan(f); }); loadStatus(); return true;
}
function goOff(R) { store.set('golint:' + R.path, 0); for (const f of Object.values(files)) if (f.rootPath === R.path && f.model) { monaco.editor.setModelMarkers(f.model, 'golangci', []); f.glFix = []; delete goRes[goKey(f)]; } loadStatus(); }
ON_LOAD.push(f => { if (f.model && f.r.lang === 'go') goScan(f); }); ON_SAVE.push(f => { if (f.model && f.r.lang === 'go') goScan(f, true); });
STATUS_EXTRA.push(sp => {
  const f = cur && cur.kind === 'file' && files[cur.id], R = jsRoot(f); if (!R || !f.glAt) return; const on = goOk(R), v = goRes[goKey(f)] || {};
  const s = sp(on ? v.busy ? 'golangci-lint 보는 중…' : f.glErr ? 'golangci-lint ⚠' : 'golangci-lint' + (f.glN ? ' ' + f.glN : ' ✓') : 'golangci-lint 켜기', on && f.glErr ? 'hi' : '', on ? f.glErr || '저장할 때 이 패키지를 봅니다 — 누르면 이 폴더에서 끕니다' : '이 프로젝트의 .golangci 규칙으로 밑줄 긋기'); s.style.cursor = 'pointer';
  s.onclick = () => { if (!on) goAsk(R); else if (confirm('이 폴더에서 golangci-lint 를 끌까요?' + (f.glErr ? '\n\n지금 오류: ' + f.glErr : ''))) goOff(R); };
});
function goSetup() {
  monaco.languages.registerCodeActionProvider('go', { provideCodeActions(model, _r, ctx) {
    const f = fileOfModel(model), ms = ctx.markers.filter(m => m.source === 'golangci-lint'), none = { actions: [], dispose() {} }; if (!f || !ms.length) return none; const out = [], ver = model.getVersionId(), code = m => m.code && m.code.value || m.code || '';
    for (const m of ms) { const x = (f.glFix || []).find(x => x.ver === ver && x.key === m.startLineNumber + ':' + m.startColumn + ':' + code(m)); if (x) out.push({ title: 'golangci-lint 로 고치기 — ' + x.rule, kind: 'quickfix', isPreferred: true, diagnostics: [m], edit: { edits: x.edits.map(e => ({ resource: model.uri, textEdit: e, versionId: ver })) } }); }
    const ln = ms[0].startLineNumber, s = model.getLineContent(ln), rules = [...new Set(ms.filter(m => m.startLineNumber === ln).map(code))];
    if (!/\/\//.test(s)) out.push({ title: '이 줄만 넘어가기 — //nolint:' + rules.join(','), kind: 'quickfix', diagnostics: ms, edit: { edits: [{ resource: model.uri, textEdit: { range: new monaco.Range(ln, s.length + 1, ln, s.length + 1), text: ' //nolint:' + rules.join(',') }, versionId: ver }] } });
    return { actions: out, dispose() {} };
  } }, { providedCodeActionKinds: ['quickfix'] });
  monaco.editor.registerCommand('dnc.go.test', (_a, R, p, n) => goTests(R, p, n)); monaco.editor.registerCommand('dnc.go.bench', (_a, R, p, n) => runCfg({ name: n, cmd: 'go test -run=NONE -bench=' + n + ' -benchmem "./' + goDir(p) + '"' }, R));
  monaco.languages.registerCodeLensProvider('go', { provideCodeLenses(model) {   // 시험 함수 위의 「▶ 돌리기」
    const f = fileOfModel(model), R = jsRoot(f), out = []; if (!R || !/_test\.go$/.test(f.path)) return { lenses: [], dispose() {} };
    model.getLinesContent().forEach((s, i) => { const m = /^func ((Test|Example|Fuzz|Benchmark)(?![a-z])[^\s(\[]*)\s*\(/.exec(s); if (m && m[1] !== 'TestMain') out.push({ range: new monaco.Range(i + 1, 1, i + 1, 1), command: { id: m[2] === 'Benchmark' ? 'dnc.go.bench' : 'dnc.go.test', title: m[2] === 'Benchmark' ? '▶ 재 보기' : '▶ 돌리기', arguments: [R, f.path, m[1]] } }); });
    return { lenses: out, dispose() {} };
  } });
}
X4('Go — 이 폴더에서 golangci-lint 켜기·끄기', '저장할 때 그 패키지를 검사', () => { const f = cur && files[cur.id], R = jsRoot(f) || localRoot(); if (!R) return; if (!goOk(R)) goAsk(R); else { goOff(R); toast('golangci-lint 를 껐습니다'); } });
/* ===== Rust(12-16, 서버 rusttool.py) — rust-analyzer 는 ide.html 의 언어 서버 다리로(clippy 밑줄도 그쪽), 여기는 켜기 묻기 · 시험 · 실행 ===== */
const ASK1 = { rust: ['ralsp:', 'rust-analyzer', 'build.rs 와 매크로를', '크레이트'], java: ['jdtls:', 'jdtls', 'Gradle·Maven 설정을', '라이브러리'], csharp: ['roslyn:', 'Roslyn', '빌드 설정(csproj)을', 'NuGet 패키지'] };
const askKey = f => (ASK1[f.r.lang] || ASK1.rust)[0], rsOk = f => !!store.get(askKey(f) + f.rootPath, null);   // 빌드 코드를 돌리는 서버를 이 폴더에서 켜 두었나(Java·C# 도)
async function rsInit(s) {                                                      // 켜기 전에 — 프로젝트가 작업 폴더 바로 위가 아니면 어디 있는지, clippy 가 있는지
  const c = JSON.parse(JSON.stringify(LSP_CFG.rust)); s.cfg = c; let v; try { v = await x4('rs.info', { root: s.root }); } catch (_) { return; }
  if (v.projects.length) c['rust-analyzer'].linkedProjects = v.projects; if (v.clippy) c['rust-analyzer'].check.command = 'clippy';
}
function rsAsk(f) {
  const R = jsRoot(f), k = ASK1[f.r.lang] || ASK1.rust; if (!R || !confirm('「' + R.name + '」 에서 ' + k[1] + ' 를 켤까요?\n\n이 서버는 프로젝트의 ' + k[2] + ' 내 PC 에서 돌립니다. 믿는 프로젝트만 켜세요. ' + k[3] + '를 아직 안 받았으면 받습니다.')) return;
  store.set(askKey(f) + R.path, 1); for (const g of Object.values(files)) if (g.model && g.r && g.r.lang === f.r.lang && g.rootPath === R.path && !g.lsp) lspOpen(g); loadStatus();
}
function rsOff(R, g) { store.set((ASK1[g] || ASK1.rust)[0] + R.path, 0); const s = lspSess[R.path + '|' + (g || 'rust')]; if (s) { s.state = 'off'; try { s.ws.close(); } catch (_) {} } setTimeout(() => { lspDraw(); loadStatus(); }, 300); }
function rsRunCmd(path) {                                                       // main 이 있는 파일만 — 나머지는 ''(그 파일의 시험을 돌린다)
  const m = /^(?:(.+)\/)?(?:(src)\/main|src\/bin\/([^/]+?)(?:\/main)?|examples\/([^/]+?)(?:\/main)?)\.rs$/.exec(path); if (!m) return '';
  return 'cargo run' + (m[1] ? ' --manifest-path "' + m[1] + '/Cargo.toml"' : '') + (m[3] ? ' --bin ' + m[3] : m[4] ? ' --example ' + m[4] : '');
}
async function rsTest(f, R, ed) {                                               // Ctrl+Shift+T — 시험이 같은 파일에 있어 그 줄로 오간다, 없으면 파일 끝에 틀
  let v; try { v = await x4('rs.test', { root: R.key, path: f.path, text: f.model.getValue(), line: ed.getPosition().lineNumber }); } catch (e) { toast(e.message); return; }
  const jump = n => { ed.revealLineInCenter(n); ed.setPosition({ lineNumber: n, column: ed.getModel().getLineFirstNonWhitespaceColumn(n) || 1 }); ed.focus(); }; if (v.go) return jump(v.go);
  const go = p => openFile(p, false, 1, R), xs = v.list.map(p => ({ label: p.split('/').pop(), sub: p, run: () => go(p) })); if (!v.make && xs.length === 1) return go(v.list[0]);
  if (v.make) xs.push({ label: '＋ 이 파일 끝에 시험 만들기', sub: 'mod tests', run: () => { const m = f.model, n = m.getLineCount(), c = m.getLineMaxColumn(n); ed.pushUndoStop(); ed.executeEdits('dnc', [{ range: new monaco.Range(n, c, n, c), text: v.make }]); ed.pushUndoStop(); jump(Math.min(n + 6, m.getLineCount())); toast('시험 틀을 붙였습니다 — #[ignore] 를 지우고 채우세요'); } });
  if (!xs.length) { toast('이 파일의 시험이나 소스를 찾지 못했습니다'); return; }
  const i = await phPick(v.list.length ? '어느 것으로 갈까요' : v.me + ' 의 시험', xs); if (i) i.run();
}
function rsSetup() {
  monaco.editor.registerCommand('dnc.rs.run', (_a, R, p) => runCfg({ name: p.split('/').pop(), cmd: rsRunCmd(p) }, R));
  monaco.languages.registerCodeLensProvider('rust', { async provideCodeLenses(model) {   // 시험 함수와 main 위의 「▶」
    const none = { lenses: [], dispose() {} }, f = fileOfModel(model), R = jsRoot(f), s = R && model.getValue(); if (!R || !/#\[|fn main\b/.test(s)) return none; let v; try { v = await x4('rs.tests', { text: s }); } catch (_) { return none; }
    if (model.isDisposed()) return none; const at = (l, id, title, a) => ({ range: new monaco.Range(l, 1, l, 1), command: { id, title, arguments: [R, f.path].concat(a) } });
    return { lenses: v.tests.map(t => at(t[0], 'dnc.go.test', '▶ 돌리기', [t[1]])).concat(v.main && rsRunCmd(f.path) ? [at(v.main, 'dnc.rs.run', '▶ 실행', [])] : []), dispose() {} };
  } });
}
X4('Rust — 이 폴더에서 rust-analyzer 켜기·끄기', '프로젝트의 build.rs·매크로를 돌립니다', () => { const f = cur && files[cur.id], R = jsRoot(f) || localRoot(); if (!R) return; if (store.get('ralsp:' + R.path, null)) { rsOff(R); toast('rust-analyzer 를 껐습니다'); } else if (f && f.r && f.r.lang === 'rust') rsAsk(f); else toast('.rs 파일을 열고 켜 주세요'); });
/* ===== Java(12-16, 서버 javatool.py) — jdtls 는 ide.html 의 언어 서버 다리로, 여기는 실행 · 시험 · 이름 바꾸기에 딸린 파일 옮기기 ===== */
async function jvInit(s) {                                                      // 켜기 전에 — 이 PC 의 JDK 들과 프로젝트의 정리 규칙
  const c = JSON.parse(JSON.stringify(LSP_CFG.java)); s.cfg = c; let v; try { v = await x4('jv.info', { root: s.root }); } catch (_) { return; }
  if (v.lombok) s.warn = s.warnL = '이 프로젝트는 Lombok 을 쓰는데 맞는 판(1.18.40 이상)이 이 PC 에 없어 getter 따위가 오류로 보일 수 있습니다 — projectlombok.org 에서 lombok.jar 를 받아 내 사용자 폴더의 .local/jdtls/lombok.jar 로 두고 다시 켜 주세요.';
  c.java.configuration.runtimes = v.runtimes; if (v.formatter) c.java.format = { settings: { url: v.formatter } };
}
function jvWarn(s) {                                                            // 빌드 파일의 문제(라이브러리를 못 받음 따위) → 상태 줄 ⚠. 까닭이 적힌 것을 먼저
  const ds = Object.entries(s.later).filter(([k]) => /(pom\.xml|\.gradle(\.kts)?)$/.test(k)).flatMap(([, p]) => p.diagnostics || []).filter(d => d.severity === 1), d = ds.find(x => /PKIX|transfer|resolve/i.test(x.message)) || ds[0];
  s.warn = d ? (/PKIX/.test(d.message) ? '라이브러리를 받지 못했습니다 — 회사 망의 인증서를 믿지 못합니다(윈도우의 신뢰할 수 있는 루트 인증서 목록 — 맥·리눅스는 JAVA_HOME 의 JDK — 에 있어야 합니다). ' : '빌드 파일 — ') + d.message.split('\n')[0].slice(0, 300) : s.warnL || '';
}
async function lspMoves(f, w, sure) {                                           // 클래스 이름을 바꾸면 파일 이름도 — 바뀐 파일을 저장한 뒤에 옮긴다
  const R = jsRoot(f) || roots.find(x => x.path === f.rootPath); if (!R) return; const fs = [...new Set(w.edits.map(e => e.resource.toString()))].map(u => Object.values(files).find(x => x.model && x.model.uri.toString() === u)).filter(Boolean);
  if (!sure && !confirm('파일 이름도 바꿀까요?\n\n' + w.moves.map(m => m[0].split('/').pop() + ' → ' + m[1]).join('\n') + '\n\n바뀐 파일 ' + fs.length + '개를 저장하고 옮깁니다.')) return;
  for (const g of fs) if (isDirty(g)) { await save(g, false, true); if (isDirty(g)) { toast('저장하지 못한 파일이 있어 이름은 그대로 두었습니다 — ' + g.path); return; } }
  for (const [a, b] of w.moves) try { const r = await x4('ls.mv', { root: R.key, path: a, to: b }), id = fid(R.path, a), had = cur && cur.id === id, o = files[id]; if (o && o.model && !o.model.isDisposed()) monaco.editor.setModelMarkers(o.model, 'lsp', []); tabs = tabs.filter(x => x.id !== id); dropFile(id); if (had) cur = null; await openFile(r.path, true, 0, R); } catch (e) { toast(e.message); return; }
  dirCache = {}; drawTree(); drawTabs(); saveTabs();
}
async function jvTests(R, path, name) {                                         // 시험 하나 · 클래스 · 파일 — Gradle 인지 Maven 인지는 서버가 안다
  const f = files[fid(R.path, path)]; if (f && isDirty(f)) await save(f, false, true);
  let ks = []; try { ks = (await get('/api/ide/runhints', { root: R.key })).tests.filter(k => k === 'gradle' || k === 'maven'); } catch (_) {}
  if (!ks.length) { toast('build.gradle 이나 pom.xml 이 있어야 시험을 돌립니다'); return; } openTests(R, ks[0], path + (name ? '::' + name : ''));
}
async function jvRun(R, path, main) {                                           // main — 프로젝트면 언어 서버가 아는 클래스패스로, 아니면 파일 하나로
  const f = files[fid(R.path, path)], s = f && f.lsp; if (f && isDirty(f)) await save(f, false, true); const name = main.split('.').pop();
  if (s && s.state === 'on' && !s.busy) {
    const ask = (c, a) => lspReq(s, 'workspace/executeCommand', { command: c, arguments: a }, 60000);
    try { await new Promise(r => setTimeout(r, 300)); await lspReq(s, 'java/buildWorkspace', [false], 120000).catch(() => {}); const v = await ask('java.project.getClasspaths', [f.lspUri, JSON.stringify({ scope: /(^|\/)src\/\w*test\w*\//i.test(path) ? 'test' : 'runtime' })]), cp = (v.classpaths || []).concat(v.modulepaths || []); if (cp.length) return runCfg({ name, cmd: (await x4('jv.run', { root: R.key, cp, main })).cmd }, R); } catch (e) { toast(e.message); }
  } else if (s && s.busy) { toast('jdtls 가 프로젝트를 읽는 중입니다 — 끝나면 다시 눌러 주세요'); return; }
  runCfg({ name, cmd: 'java "' + path + '"' }, R);
}
async function jvHere(path) {                                                   // Ctrl+Shift+F10 — 시험이면 그 파일의 시험, main 이 있으면 실행
  const R = rootOf(cur), f = files[cur.id]; let v; try { v = await x4('jv.tests', { text: f.model.getValue() }); } catch (e) { toast(e.message); return; }
  if (v.tests.length) return jvTests(R, path); if (v.main) return jvRun(R, path, v.main[1]); toast('이 파일에는 main 도 시험도 없습니다');
}
function jvSetup() {
  monaco.editor.registerCommand('dnc.jv.test', (_a, R, p, n) => jvTests(R, p, n)); monaco.editor.registerCommand('dnc.jv.run', (_a, R, p, n) => jvRun(R, p, n));
  monaco.languages.registerCodeLensProvider('java', { async provideCodeLenses(model) {   // 시험 · 시험 클래스 · main 위의 「▶」
    const none = { lenses: [], dispose() {} }, f = fileOfModel(model), R = jsRoot(f), s = R && model.getValue(); if (!R || !/@\w*(Test|Property)|\bmain\s*\(/.test(s)) return none; let v; try { v = await x4('jv.tests', { text: s }); } catch (_) { return none; }
    if (model.isDisposed()) return none; const at = (l, id, title, a) => ({ range: new monaco.Range(l, 1, l, 1), command: { id, title, arguments: [R, f.path].concat(a) } });
    return { lenses: v.tests.map(t => at(t[0], 'dnc.jv.test', '▶ 돌리기', [t[1]])).concat(v.classes.map(c => at(c[0], 'dnc.jv.test', '▶ 이 클래스 모두', [c[1]])), v.main ? [at(v.main[0], 'dnc.jv.run', '▶ 실행', [v.main[1]])] : []), dispose() {} };
  } });
}
X4('Java — 이 폴더에서 jdtls 켜기·끄기', '프로젝트의 Gradle·Maven 설정을 돌립니다', () => { const f = cur && files[cur.id], R = jsRoot(f) || localRoot(); if (!R) return; if (store.get('jdtls:' + R.path, null)) { rsOff(R, 'java'); toast('jdtls 를 껐습니다'); } else if (f && f.r && f.r.lang === 'java') rsAsk(f); else toast('.java 파일을 열고 켜 주세요'); });
/* ===== C#(12-17, 서버 cstool.py) — Roslyn 서버는 ide.html 의 다리로, 여기는 그 서버만의 사정 · 시험(xUnit·NUnit·MSTest) · 실행 ===== */
async function csInit(s) { s.cs = { open: '', projects: [], solutions: [] }; try { s.cs = await x4('cs.info', { root: s.root }); } catch (_) {} }
function csLoad(s) {                                                            // 솔루션 하나(고른 것 · 맨 위 것), 정할 수 없으면 프로젝트를 모두
  const u = p => lspUriOf(p, '', 'csharp'), pick = store.get('cssln:' + s.rootPath, ''), one = s.cs.solutions.includes(pick) ? pick : s.cs.open;
  if (one) lspSend(s, { method: 'solution/open', params: { solution: u(one) } }); else if (s.cs.projects.length) lspSend(s, { method: 'project/open', params: { projects: s.cs.projects.map(u) } });
  else { s.warn = '이 폴더에 .sln 이나 .csproj 가 없어 파일 하나씩만 봅니다'; return; } s.busy = true;
}
function csOn(s, m) {                                                           // 이 서버가 보내는 알림 — 처리했으면 true
  if (m.method === 'workspace/projectInitializationComplete') { s.busy = false; if (lspInlay) lspInlay.fire(); for (const d of Object.values(s.docs)) { csPull(d, 50); csWarm(d); } lspDraw(); return true; }
  if (m.method === 'window/_roslyn_showToast' || m.method === 'window/logMessage' || m.method === 'window/showMessage') { const p = m.params || {}, t = p.type || p.messageType; if (t === 1 && p.message) { if (/^\[(solution|project)\/open\]/.test(p.message)) s.busy = false; s.warn = String(p.message).slice(0, 600); lspDraw(); } return true; }
  return false;
}
const csBr = /\r\n|[\n\r\u0085\u2028\u2029]/g;                                  // Roslyn 이 줄바꿈으로 세는 것들
function csPosAt(t, o) { let n = 0, at = 0, m; const r = new RegExp(csBr); while ((m = r.exec(t)) && m.index + m[0].length <= o) { n++; at = m.index + m[0].length; } return { line: n, character: o - at }; }
function csDiff(a, b) {                                                         // 앞뒤의 같은 부분을 뺀 가운데 하나
  if (a === b) return null; let i = 0, x = a.length, y = b.length; while (i < x && i < y && a[i] === b[i]) i++; while (x > i && y > i && a[x - 1] === b[y - 1]) { x--; y--; }
  if (i && a[i - 1] === '\r') i--; if (a[x] === '\n' && a[x - 1] === '\r' || b[y] === '\n' && b[y - 1] === '\r') { x++; y++; }   // \r\n 을 가르지 않게
  return { range: { start: csPosAt(a, i), end: csPosAt(a, x) }, text: b.slice(i, y) };
}
const csNl = t => String(t).replace(/\r\n/g, '\n').replace(/\r$/, '');          // 끝의 \r 은 뒤에 남은 \n 과 한 줄바꿈이다 — Monaco 는 둘로 센다
const csWarm = f => lspReq(f.lsp, 'textDocument/completion', { textDocument: { uri: f.lspUri }, position: { line: 0, character: 0 }, context: { triggerKind: 1 } }, 60000).catch(() => {});   // using 하지 않은 이름의 목록은 첫 물음 뒤에야 준비된다 — 미리 한 번
function csPull(f, ms) { clearTimeout(f.csT); f.csT = setTimeout(() => csDiag(f), ms); }
async function csDiag(f) {                                                      // 밑줄 — 이 서버는 보내 주지 않고 물어야 답한다
  const s = f.lsp; if (!s || s.state !== 'on' || !f.model || f.model.isDisposed() || !s.docs[lspKey(f.lspUri)]) return; const v = f.model.getVersionId(); if (v !== f.lspSent) return;   // 또 바뀌었으면 그때 다시 묻는다
  let r; try { r = await lspReq(s, 'textDocument/diagnostic', { textDocument: { uri: f.lspUri } }, 60000); } catch (_) { return; }
  if (r && r.items && f.lsp === s && !f.model.isDisposed() && f.model.getVersionId() === v) { const seen = new Set(); lspPaint(s, f, r.items.filter(d => { const k = JSON.stringify([d.range, d.code]); return !seen.has(k) && seen.add(k); })); }
}
function csActs(f, r) {                                                         // 빠른 고치기 — 내용은 고른 뒤에 받는다. 묶음은 펴서
  const out = [], add = (title, a, all) => { const x = (a.kind || 'refactor').split('.')[0]; out.push({ title, kind: x === 'quickfix' ? 'quickfix' : a.kind || 'refactor', command: { id: 'dnc.cs.act', title, arguments: [f, a, all] } }); };
  for (const a of r) {
    const c = a.command && a.command.command, d = a.data || {};
    if (c === 'roslyn.client.nestedCodeAction') for (const x of d.NestedCodeActions || []) { const p = (x.data || {}).CodeActionPath || [a.title, x.title], fx = (x.data || {}).FixAllFlavors; if (!/구성|Configure/.test(p[1] || '') && !fx) add(p.join(' › '), x); }   // 심각도 바꾸기 열다섯 줄은 뺀다
    else if (c === 'roslyn.client.fixAllCodeAction') { if ((d.FixAllFlavors || []).includes('Document')) add(a.title + ' — 이 파일', a, 'Document'); if ((d.FixAllFlavors || []).includes('Solution')) add(a.title + ' — 솔루션', a, 'Solution'); }
    else if (!c) add(a.title, a);
  }
  return out.slice(0, 40);
}
async function csAct(f, a, all) {
  const s = f.lsp; if (!s || s.state !== 'on') return; lspFlush(f); let r;
  try { r = await lspReq(s, all ? 'codeAction/resolveFixAll' : 'codeAction/resolve', all ? { title: a.title, data: a.data, scope: all } : { title: a.title, kind: a.kind, data: a.data }, 60000); } catch (e) { toast(e.message); return; }
  if (!r || !r.edit) { toast('고칠 것이 없습니다'); return; } const w = await lspWsEdit(f, r.edit, true); if (w.rejectReason) { toast(w.rejectReason); return; }
  lspApply(w.edits); if (w.moves && w.moves.length) lspMoves(f, w);
}
async function csComplex(f, it) {                                               // override 따위 — 넣을 글과 커서 자리를 따로 받는다. 목록을 띄운 뒤 더 쳤을 수 있어 지금 자리에서 다시 묻는다
  const s = f.lsp, ed = editor, m = f.model; if (!s || s.state !== 'on' || !ed || ed.getModel() !== m) return; lspFlush(f); const v = m.getVersionId(), td = { uri: f.lspUri }; let a;
  try {
    const l = await lspReq(s, 'textDocument/completion', { textDocument: td, position: lspPos(ed.getPosition()), context: { triggerKind: 1 } }, 8000), x = ((l && l.items) || []).find(i => i.label === it.label && i.kind === it.kind); if (!x) return;
    const r = await lspReq(s, 'completionItem/resolve', x, 8000); a = r && r.command && r.command.arguments;
  } catch (e) { toast(e.message); return; }
  if (!a || !a[1] || ed.getModel() !== m || m.getVersionId() !== v) return; const rg = lspRange(a[1].range), raw = String(a[1].newText), sn = a[2] && ed.getContribution('snippetController2');
  ed.pushUndoStop(); if (sn) { ed.setSelection(rg); sn.insert(csNl(raw), { adjustWhitespace: false }); ed.pushUndoStop(); return; }
  const at = m.getOffsetAt(rg.getStartPosition()), head = csNl(raw.slice(0, Math.max(0, (a[3] || 0) - at))).split('\n');
  ed.executeEdits('dnc', [{ range: rg, text: csNl(raw) }]); ed.pushUndoStop();
  if (a[3] > 0) { const p = { lineNumber: rg.startLineNumber + head.length - 1, column: (head.length > 1 ? 1 : rg.startColumn) + head[head.length - 1].length }; ed.setPosition(p); ed.revealPositionInCenterIfOutsideViewport(p); }
}
function csMoves(w, wd, nn) {                                                   // 클래스 이름과 파일 이름이 같았으면 파일도 같이
  const old = wd && wd.word; if (!old || w.moves && w.moves.length) return; const rx = new RegExp('\\b(class|struct|interface|enum|record)\\s+' + old + '\\b');
  for (const e of w.edits) { const g = fileOfModel(monaco.editor.getModel(e.resource)); if (g && g.path.split('/').pop() === old + '.cs' && rx.test(g.model.getLineContent(e.textEdit.range.startLineNumber))) { w.moves = [[g.path, g.path.slice(0, -old.length - 3) + nn + '.cs']]; return; } }
}
async function csDoc(ed, m) {                                                   // /// → 설명 틀
  const f = fileOfModel(m), s = f && f.lsp, p = ed.getPosition(); if (!s || s.state !== 'on' || !/^\s*\/\/\/$/.test(m.getLineContent(p.lineNumber))) return; lspFlush(f); const v = m.getVersionId();
  let r; try { r = await lspReq(s, 'textDocument/_vs_onAutoInsert', { _vs_textDocument: { uri: f.lspUri }, _vs_position: lspPos(p), _vs_ch: '/', _vs_options: { tabSize: m.getOptions().tabSize, insertSpaces: m.getOptions().insertSpaces } }, 3000); } catch (_) { return; }
  const e = r && r._vs_textEdit, sn = e && ed.getContribution('snippetController2'); if (!e || m.getVersionId() !== v) return; ed.setSelection(lspRange(e.range)); if (r._vs_textEditFormat === 2 && sn) sn.insert(csNl(e.newText), { adjustWhitespace: false }); else ed.executeEdits('dnc', [{ range: lspRange(e.range), text: csNl(e.newText) }]);
}
async function csPick() {                                                       // 솔루션 고르기 — 다시 켜서 연다
  const f = cur && files[cur.id], R = jsRoot(f) || localRoot(); if (!R) return; let v; try { v = await x4('cs.info', { root: R.key }); } catch (e) { toast(e.message); return; } if (!v.solutions.length) { toast('이 폴더에 솔루션(.sln)이 없습니다'); return; }
  const xs = v.solutions.map(p => ({ label: p.split(/[\\/]/).pop(), sub: p, v: p })), i = await phPick('어느 솔루션을 열까요', xs); if (!i) return; store.set('cssln:' + R.path, i.v);
  const s = lspSess[R.path + '|csharp']; if (s) { s.state = 'off'; try { s.ws.close(); } catch (_) {} } setTimeout(() => { for (const g of Object.values(files)) if (g.model && g.r && g.r.lang === 'csharp' && g.rootPath === R.path && !g.lsp) lspOpen(g); }, 1000);
}
X4('C# — 솔루션 고르기', '솔루션이 여럿일 때', csPick);
X4('C# — 이 폴더에서 Roslyn 켜기·끄기', '프로젝트의 빌드 설정을 돌립니다', () => { const f = cur && files[cur.id], R = jsRoot(f) || localRoot(); if (!R) return; if (store.get('roslyn:' + R.path, null)) { rsOff(R, 'csharp'); toast('Roslyn 을 껐습니다'); } else if (f && f.r && f.r.lang === 'csharp') rsAsk(f); else toast('.cs 파일을 열고 켜 주세요'); });
async function csTests(R, path, name) { const f = files[fid(R.path, path)]; if (f && isDirty(f)) await save(f, false, true); openTests(R, 'dotnet', path + (name ? '::' + name : '')); }
async function csRun(R, path) {
  const f = files[fid(R.path, path)]; if (f && isDirty(f)) await save(f, false, true);
  try { runCfg({ name: path.split('/').pop(), cmd: (await x4('cs.run', { root: R.key, path })).cmd }, R); } catch (e) { toast(e.message); }
}
async function csHere(path) {                                                   // Ctrl+Shift+F10 — 시험이면 그 파일의 시험, Main 이나 최상위 문이 있으면 실행
  const R = rootOf(cur), f = files[cur.id]; let v; try { v = await x4('cs.tests', { text: f.model.getValue() }); } catch (e) { toast(e.message); return; }
  if (v.tests.length) return csTests(R, path); if (v.main) return csRun(R, path); toast('이 파일에는 Main 도 시험도 없습니다');
}
const CS_SN = {                                                                  // 서버가 주지 않는 짧은 틀 — Visual Studio 와 같은 이름
  prop: ['속성', 'public ${1:int} ${2:Name} { get; set; }$0'], propg: ['읽기 전용 속성', 'public ${1:int} ${2:Name} { get; private set; }$0'], propi: ['init 속성', 'public ${1:int} ${2:Name} { get; init; }$0'],
  ctor: ['생성자', 'public ${1:%C}($2)\n{\n\t$0\n}'], cw: ['Console.WriteLine', 'Console.WriteLine($0);'], svm: ['Main 메서드', 'static void Main(string[] args)\n{\n\t$0\n}'],
  for: ['for 문', 'for (int ${1:i} = 0; ${1:i} < ${2:length}; ${1:i}++)\n{\n\t$0\n}'], foreach: ['foreach 문', 'foreach (var ${1:item} in ${2:items})\n{\n\t$0\n}'], try: ['try · catch', 'try\n{\n\t$0\n}\ncatch (${1:Exception} ${2:ex})\n{\n\tthrow;\n}'], tryf: ['try · finally', 'try\n{\n\t$0\n}\nfinally\n{\n}'],
  fact: ['xUnit 시험', '[Fact]\npublic void ${1:Name}()\n{\n\t$0\n}'], theory: ['xUnit 값 여러 개 시험', '[Theory]\n[InlineData(${1:1})]\npublic void ${2:Name}(${3:int x})\n{\n\t$0\n}'],
};
function csSnips(m, pos) {
  const w = m.getWordUntilPosition(pos), head = m.getLineContent(pos.lineNumber).slice(0, w.startColumn - 1); if (!w.word || head.trim()) return { suggestions: [] };   // 줄 처음에서만
  const c = [...m.getValueInRange(new monaco.Range(1, 1, pos.lineNumber, 1)).matchAll(/\b(?:class|struct|record)\s+(\w+)/g)].pop(), range = new monaco.Range(pos.lineNumber, w.startColumn, pos.lineNumber, w.endColumn);
  return { suggestions: Object.entries(CS_SN).map(([k, v]) => ({ label: { label: k, description: v[0] }, kind: monaco.languages.CompletionItemKind.Snippet, insertText: v[1].replace('%C', (c && c[1]) || 'Name'), insertTextRules: 4, range, sortText: '0000' + k })) };
}
function csSetup() {
  monaco.languages.registerCompletionItemProvider('csharp', { provideCompletionItems: csSnips });
  monaco.editor.registerCommand('dnc.cs.act', (_a, f, a, all) => csAct(f, a, all)); monaco.editor.registerCommand('dnc.cs.complex', (_a, f, it) => csComplex(f, it));
  ON_LOAD.push(f => { if (f.model && f.r.lang === 'csharp') f.model.onDidChangeContent(e => { if (e.changes.length === 1 && e.changes[0].text === '/' && editor && editor.getModel() === f.model) setTimeout(() => csDoc(editor, f.model), 0); }); });
  monaco.editor.registerCommand('dnc.cs.test', (_a, R, p, n) => csTests(R, p, n)); monaco.editor.registerCommand('dnc.cs.run', (_a, R, p) => csRun(R, p));
  monaco.languages.registerCodeLensProvider('csharp', { async provideCodeLenses(model) {   // 시험 · 시험 클래스 · Main 위의 「▶」
    const none = { lenses: [], dispose() {} }, f = fileOfModel(model), R = jsRoot(f), s = R && model.getValue(); if (!R) return none; let v; try { v = await x4('cs.tests', { text: s }); } catch (_) { return none; }
    if (model.isDisposed()) return none; const at = (l, id, title, a) => ({ range: new monaco.Range(l, 1, l, 1), command: { id, title, arguments: [R, f.path].concat(a) } });
    return { lenses: v.tests.map(t => at(t[0], 'dnc.cs.test', '▶ 돌리기', [t[1]])).concat(v.classes.map(c => at(c[0], 'dnc.cs.test', '▶ 이 클래스 모두', [c[1]])), v.main ? [at(v.main, 'dnc.cs.run', '▶ 실행', [])] : []), dispose() {} };
  } });
}
/* ===== Vue 단일 파일(12-16) — 이동·타입·오류·이름 바꾸기는 vtsls 의 Vue 플러그인이, 색칠·구조·태그와 속성 완성은 여기서 ===== */
function vueSetup() {
  const L = monaco.languages; if (L.getLanguages().some(x => x.id === 'vue')) return;
  L.register({ id: 'vue', extensions: ['.vue'], aliases: ['Vue'] });
  L.setLanguageConfiguration('vue', { comments: { blockComment: ['<!--', '-->'] }, brackets: [['<!--', '-->'], ['{', '}'], ['(', ')'], ['[', ']']],
    autoClosingPairs: [{ open: '{', close: '}' }, { open: '[', close: ']' }, { open: '(', close: ')' }, { open: '"', close: '"' }, { open: "'", close: "'" }, { open: '`', close: '`' }, { open: '<!--', close: '-->' }],
    surroundingPairs: [{ open: '"', close: '"' }, { open: "'", close: "'" }, { open: '{', close: '}' }, { open: '(', close: ')' }, { open: '[', close: ']' }, { open: '<', close: '>' }],
    onEnterRules: [{ beforeText: /<(?!(?:area|base|br|col|embed|hr|img|input|link|meta|source|track|wbr)\b)([\w:.-]+)(?:[^'"/>]|"[^"]*"|'[^']*')*>$/i, afterText: /^<\/([\w:.-]+)\s*>$/i, action: { indentAction: 2 } }] });
  const attrs = [[/[^\s"'<>\/=]+/, 'attribute.name'], [/=/, 'delimiter'], [/"[^"]*"|'[^']*'/, 'attribute.value'], [/\s+/, '']];
  L.setMonarchTokensProvider('vue', { defaultToken: '', tokenPostfix: '.html', ignoreCase: true, tokenizer: {
    root: [[/<!--/, 'comment', '@cmt'], [/(<)(script)(?=[\s>])/, ['delimiter', { token: 'tag', next: '@blk.script.javascript' }]], [/(<)(style)(?=[\s>])/, ['delimiter', { token: 'tag', next: '@blk.style.css' }]],
      [/(<\/?)([\w:.-]+)/, ['delimiter', { token: 'tag', next: '@tag' }]], [/\{\{/, { token: 'delimiter', next: '@mus', nextEmbedded: 'typescript' }], [/[^<{]+/, ''], [/[<{]/, '']],
    cmt: [[/-->/, 'comment', '@pop'], [/[^-]+/, 'comment'], [/./, 'comment']],
    mus: [[/\}\}/, { token: 'delimiter', next: '@pop', nextEmbedded: '@pop' }]],
    blk: [[/\/>/, 'delimiter', '@pop'], [/>/, { token: 'delimiter', switchTo: '@in.$S2', nextEmbedded: '$S3' }],
      [/lang\s*=\s*["']?(?:ts|tsx)\b["']?/, { token: 'attribute.value', switchTo: '@blk.$S2.typescript' }], [/lang\s*=\s*["']?scss\b["']?/, { token: 'attribute.value', switchTo: '@blk.$S2.scss' }], [/lang\s*=\s*["']?less\b["']?/, { token: 'attribute.value', switchTo: '@blk.$S2.less' }], ...attrs],
    'in.script': [[/<\/script\s*>/, { token: '@rematch', next: '@pop', nextEmbedded: '@pop' }]],
    'in.style': [[/<\/style\s*>/, { token: '@rematch', next: '@pop', nextEmbedded: '@pop' }]],
    tag: [[/\/?>/, 'delimiter', '@pop'], [/((?:v-[\w-]+|[:@#])[\w.:\-[\]]*)(\s*=\s*)(")/, ['keyword', 'delimiter', { token: 'attribute.value', next: '@dq', nextEmbedded: 'typescript' }]],
      [/((?:v-[\w-]+|[:@#])[\w.:\-[\]]*)(\s*=\s*)(')/, ['keyword', 'delimiter', { token: 'attribute.value', next: '@sq', nextEmbedded: 'typescript' }]], [/(?:v-[\w-]+|[:@#])[\w.:\-[\]]*/, 'keyword'], ...attrs],
    dq: [[/"/, { token: 'attribute.value', next: '@pop', nextEmbedded: '@pop' }]], sq: [[/'/, { token: 'attribute.value', next: '@pop', nextEmbedded: '@pop' }]] } });
  const E = self.MonacoEnvironment, gw = E && E.getWorker; if (gw) E.getWorker = (u, l) => gw.call(E, u, l === 'vue' ? 'html' : l);
  const H = L.html; if (H && H.registerHTMLLanguageService) H.registerHTMLLanguageService('vue', H.htmlDefaults && H.htmlDefaults.options, { completionItems: true, hovers: true, documentSymbols: false, links: false, documentHighlights: false, rename: false, colors: false, foldingRanges: true, selectionRanges: true, diagnostics: false, documentFormattingEdits: false, documentRangeFormattingEdits: false });   // 태그·속성 이름은 Monaco 의 HTML 이 안다
  L.registerDocumentSymbolProvider('vue', { displayName: 'Vue', provideDocumentSymbols(model) { return vueSyms(model).map(s => { const r = new monaco.Range(s.line, s.col, s.line, model.getLineMaxColumn(s.line)); return { name: s.name, detail: s.detail, kind: s.kind - 1, tags: [], range: r, selectionRange: r, children: [] }; }); } });
  L.registerCompletionItemProvider('vue', { triggerCharacters: ['<', ' ', ':', '@', '#', '-'], provideCompletionItems: vueItems, async resolveCompletionItem(it) { if (it._vue) { const e = await vueImport(it._vue); if (e) it.additionalTextEdits = [e]; } return it; } });
}
/* 구조 — 블록 · script setup 의 맨 바깥 이름 · 옵션 방식의 methods·computed … 안쪽 */
function vueSyms(model) {
  const out = [], push = (name, detail, kind, line, depth) => out.push({ name, detail, kind, line, col: 1, depth }); let blk = '', setup = false, grp = null, m;
  for (let i = 1, n = model.getLineCount(); i <= n; i++) {
    const s = model.getLineContent(i);
    if (!blk) { if ((m = /^<(script|template|style|[\w-]+)\b([^>]*)>?/.exec(s))) { blk = m[1]; setup = /\bsetup\b/.test(m[2]); push('<' + blk + '>', m[2].replace(/>$/, '').trim(), 2, i, 0); if (new RegExp('</' + blk + '>\\s*$').test(s)) blk = ''; } continue; }
    if (s.startsWith('</' + blk + '>')) { blk = ''; grp = null; continue; } if (blk !== 'script') continue;
    if ((m = /^(?:export\s+)?(?:default\s+)?(?:async\s+)?function\*?\s*([\w$]+)/.exec(s))) push(m[1], '', 12, i, 1);
    else if ((m = /^(?:export\s+)?(?:abstract\s+)?(class|interface|type|enum)\s+([\w$]+)/.exec(s))) push(m[2], '', { class: 5, interface: 11, type: 26, enum: 10 }[m[1]], i, 1);
    else if ((m = /^(?:export\s+)?(const|let|var)\s+(?:([\w$]+)|[{[]([^=]*)[}\]])\s*(?::[^=]+)?=\s*(.*)/.exec(s))) { const fn = /^(?:async\s*)?(?:\([^)]*\)|[\w$]+)\s*(?::[^=]+)?=>|^(?:async\s+)?function\b/.test(m[4]); push(m[2] || m[3].trim(), (/^([\w$]+)\s*[<(]/.exec(m[4]) || [])[1] || '', fn ? 12 : m[1] === 'const' ? 14 : 13, i, 1); }
    else if (!setup && (m = /^(\s+)(props|emits|data|computed|methods|watch|setup|created|mounted|beforeMount|updated|unmounted|beforeUnmount|beforeDestroy|destroyed|components|mixins)\b\s*[:(]/.exec(s)) && (!grp || m[1].length <= grp.ind)) { push(m[2], '', 7, i, 1); grp = { ind: m[1].length, in: /^(computed|methods|watch)$/.test(m[2]) && !/\}\s*,?\s*$/.test(s), kid: 0 }; }
    else if (grp && grp.in && (m = /^(\s+)(?:async\s+)?['"]?([\w$.]+)['"]?\s*[(:]/.exec(s)) && m[1].length > grp.ind && (!grp.kid || m[1].length === grp.kid)) { grp.kid = m[1].length; push(m[2], '', 6, i, 2); }
  }
  return out;
}
const VUE_DIR = [['v-if', '조건이 맞을 때만 그린다'], ['v-else-if', '앞 v-if 가 아닐 때의 다른 조건'], ['v-else', '앞 조건이 모두 아닐 때'], ['v-for', '목록만큼 되풀이 — :key 를 같이', 'v-for="${1:item} in ${2:items}" :key="${3:item.id}"'], ['v-model', '입력 칸과 값을 묶는다'], ['v-show', '감추기만 한다(display)'], ['v-bind', '여러 속성을 한꺼번에'], ['v-on', '여러 이벤트를 한꺼번에'], ['v-slot', '슬롯에 넣을 내용', 'v-slot:${1:default}="${2:props}"'], ['v-html', 'HTML 그대로 넣는다 — 사용자가 쓴 글이면 위험'], ['v-text', '글로 넣는다'], ['v-once', '한 번만 그린다'], ['v-memo', '값이 같으면 다시 안 그린다'], ['v-pre', '이 안은 풀지 않는다'], ['v-cloak', '준비될 때까지 감추기용']];
const VUE_EV = ['click', 'input', 'change', 'submit', 'submit.prevent', 'keydown', 'keydown.enter', 'keyup', 'focus', 'blur', 'mouseenter', 'mouseleave', 'scroll', 'load'];
const kebab = s => s.replace(/\B([A-Z])/g, '-$1').toLowerCase(), pascal = s => s.replace(/(^|-)(\w)/g, (_, _a, c) => c.toUpperCase());
const vuePath = f => rootAbs(f.rootPath, f.path).replace(/\\/g, '/');
async function vueAsk(model, cmd, ...args) {                                    // vtsls 안의 Vue 플러그인에게
  const f = await lspReady(model); if (!f) return null;
  try { const r = await lspReq(f.lsp, 'workspace/executeCommand', { command: 'typescript.tsserverRequest', arguments: ['_vue:' + cmd, [vuePath(f), ...args]] }, 6000); return r && r.body; } catch (_) { return null; }
}
function vueAt(model, pos) {                                                    // 커서가 템플릿의 태그 이름인가 속성 이름인가
  const t = model.getValueInRange(new monaco.Range(1, 1, pos.lineNumber, pos.column)), o = t.search(/^<template\b/m); if (o < 0) return null;
  const s = t.slice(o); if (/^<\/template>/m.test(s)) return null; let m = /<([A-Za-z][\w.-]*)?$/.exec(s); if (m) return { kind: 'tag', typed: m[1] || '' };
  let i = s.length; while ((i = s.lastIndexOf('<', i - 1)) > 0 && !/[A-Za-z]/.test(s[i + 1] || ''));
  m = i < 0 ? null : /^<([A-Za-z][\w.-]*)(?:\s+[^\s"'<>\/=]+(?:\s*=\s*(?:"[^"]*"|'[^']*'))?)*\s+([^\s"'<>\/=]*)$/.exec(s.slice(i)); if (!m) return null;
  const after = (/^(?:[^>"']|"[^"]*"|'[^']*')*/.exec(model.getValueInRange(new monaco.Range(pos.lineNumber, pos.column, Math.min(pos.lineNumber + 40, model.getLineCount()), 1e6))) || [''])[0], all = s.slice(i + 1 + m[1].length, s.length - m[2].length) + ' ' + after;   // 이미 쓴 속성은 또 권하지 않는다
  return { kind: 'attr', tag: m[1], typed: m[2], used: new Set([...all.replace(/=\s*("[^"]*"|'[^']*')/g, ' ').matchAll(/[^\s"'<>\/=]+/g)].map(x => x[0].replace(/^v-bind:|^:/, '').replace(/^v-on:/, '@'))) };
}
const vueLs = {};
async function vueItems(model, pos) {
  const c = vueAt(model, pos), f = c && fileOfModel(model), none = { suggestions: [] }; if (!f) return none;
  const K = monaco.languages.CompletionItemKind, snip = monaco.languages.CompletionItemInsertTextRule.InsertAsSnippet, range = new monaco.Range(pos.lineNumber, pos.column - c.typed.length, pos.lineNumber, pos.column), out = [];
  if (c.kind === 'tag') {
    const me = pascal(_vbase(f.path)), names = (await vueAsk(model, 'getComponentNames') || []).filter(n => /^[A-Z]/.test(n) && n !== me), has = new Set(names);
    for (const n of names) out.push({ label: n, kind: K.Class, detail: 'Vue 컴포넌트', insertText: n, range, sortText: '0' + n });
    const R = jsRoot(f), src = model.getValue(); if (R && (/<script\b[^>]*\bsetup\b/.test(src) || !/<script\b/.test(src))) {
      let v = vueLs[f.rootPath + f.path]; if (!v || Date.now() - v.t > 20000) try { v = vueLs[f.rootPath + f.path] = Object.assign({ t: Date.now() }, await x4('js.vues', { root: R.key, path: f.path })); } catch (_) { v = { list: [] }; }
      for (const p of v.list) { let n = pascal(_vbase(p)); if (n === 'Index') n = pascal(p.split('/').slice(-2)[0] || n); if (has.has(n)) continue; has.add(n); out.push({ label: { label: n, description: p }, kind: K.Class, detail: 'import 를 넣고 씁니다', insertText: n, range, sortText: '1' + n, _vue: { model, f, n, p, ts: v.ts } }); }
    }
    return { suggestions: out };
  }
  const pre = /^[:@#]/.test(c.typed) ? c.typed[0] : '', comp = /[A-Z-]/.test(c.tag), b = comp ? await vueAsk(model, 'getComponentMeta', pascal(c.tag)) : null;
  const put = (name, text, detail, doc, sort, kind) => !c.used.has(name.replace(/^:/, '')) && out.push({ label: name, kind: kind || K.Property, detail, documentation: doc || undefined, insertText: text, insertTextRules: snip, filterText: name, range, sortText: sort + name });
  if (pre !== '@' && pre !== '#') for (const p of b && b.props || []) if (!p.global) { const n = kebab(p.name), str = !pre && /^string\b/.test(p.type); if (put((str ? '' : ':') + n, (str ? '' : ':') + n + '="$1"', (p.required ? '꼭 있어야 함 · ' : '') + p.type, p.description, p.required ? '0' : '1') && !pre && !str) out[out.length - 1].filterText = n; }
  if (pre !== ':' && pre !== '#') { for (const e of b && b.events || []) { if (put('@' + e.name, '@' + e.name + '="$1"', e.type, e.description, '2', K.Event) && !pre) out[out.length - 1].filterText = e.name; } if (!comp || pre) for (const e of VUE_EV) put('@' + e, '@' + e + '="$1"', '이벤트', '', '4', K.Event); }
  if (!pre) for (const [n, d, t] of VUE_DIR) put(n, t || (/^v-(else|once|pre|cloak)$/.test(n) ? n : n + '="$1"'), d, '', '3', K.Keyword);
  return { suggestions: out };
}
const _vbase = p => p.split('/').pop().replace(/\.vue$/i, '');
async function vueImport({ model, f, n, p, ts }) {                              // 고르면 script setup 의 마지막 import 아래에 한 줄
  const b = await vueAsk(model, 'getImportPathForFile', rootAbs(f.rootPath, p).replace(/\\/g, '/')); let from = typeof b === 'string' ? b : b && b.path;
  if (!from) { const a = f.path.split('/').slice(0, -1), z = p.split('/'); while (a.length && a[0] === z[0]) { a.shift(); z.shift(); } from = (a.length ? '../'.repeat(a.length) : './') + z.join('/'); }
  const line = 'import ' + n + " from '" + from + "'", semi = /^import .*;\s*$/m.test(model.getValue()) ? ';' : ''; let at = 0, on = false;
  for (let i = 1; i <= model.getLineCount(); i++) { const s = model.getLineContent(i); if (!on) { if (/^<script\b[^>]*\bsetup\b/.test(s)) { on = true; at = i; } continue; } if (/^<\/script>/.test(s)) break; if (/^import\b.*['"];?\s*$|^\}\s*from\s*['"]/.test(s)) at = i; }
  return at ? { range: new monaco.Range(at + 1, 1, at + 1, 1), text: line + semi + '\n' } : { range: new monaco.Range(1, 1, 1, 1), text: '<script setup' + (ts ? ' lang="ts"' : '') + '>\n' + line + '\n</script>\n\n' };
}
/* 언어 서버가 아는 호출 계층(12-16) — JS·TS·파이썬. PHP 는 위의 색인이 한다 */
const lsGroup = ed => { const f = fileOfModel((ed || editor).getModel()); return f && f.lsp ? f : null; };
async function lspCalls(ed) {
  const f = await lspReady((ed || editor).getModel()); if (!f || !f.lsp.caps.callHierarchyProvider) { toast('이 파일의 언어 서버는 호출 계층을 모릅니다'); return; }
  let r; try { r = await lspReq(f.lsp, 'textDocument/prepareCallHierarchy', { textDocument: { uri: f.lspUri }, position: lspPos((ed || editor).getPosition()) }, 15000); } catch (e) { toast(e.message); return; }
  if (!r || !r.length) { toast('함수 이름 위에서 불러 주세요'); return; }
  await openPanel('lsc', '⇄ 호출 계층', '호출 계층', lsCallsDraw, { R: roots.find(x => x.path === f.rootPath), f, me: r[0], dir: 'incoming' });
}
function lsCallsDraw(t) {
  const a = pBtn('부르는 쪽', '누가 이것을 부르나', () => { t.dir = 'incoming'; panelShow(t); }), b = pBtn('불리는 쪽', '이것이 무엇을 부르나', () => { t.dir = 'outgoing'; panelShow(t); }); (t.dir === 'incoming' ? a : b).classList.add('on');
  t.bar.append(el('b', '', t.me.name), a, b, el('span', 'k', '▸ 를 누르면 한 단계 더'));
  const kids = async (it, box, d, path) => {
    let ls; try { ls = await lspReq(t.f.lsp, 'callHierarchy/' + t.dir + 'Calls', { item: it }, 20000) || []; } catch (e) { box.append(el('div', 'pn-t err', e.message)); return; }
    if (!ls.length) { const r = el('div', 'pn-r k', t.dir === 'incoming' ? '부르는 곳이 없습니다' : '부르는 것이 없습니다'); r.style.paddingLeft = 20 + d * 20 + 'px'; box.append(r); return; }
    for (const c of ls) {
      const n = c.from || c.to, tg = lspTarget(t.f, n.uri), key = n.uri + ':' + n.selectionRange.start.line, loop = path.includes(key), r = el('div', 'pn-r'), sub = el('div'), tw = el('button', 'ph-tw', tg && !loop ? '▸' : ''), at = (t.dir === 'incoming' && c.fromRanges[0] || n.selectionRange).start.line + 1;
      r.style.paddingLeft = 8 + d * 20 + 'px'; tw.disabled = !tg || loop; tw.setAttribute('aria-label', '펼치기');
      tw.onclick = async e => { e.stopPropagation(); if (sub.childNodes.length) { sub.replaceChildren(); tw.textContent = '▸'; return; } tw.textContent = '▾'; await kids(n, sub, d + 1, path.concat(key)); };
      r.append(tw, el('span', 'm', n.name + (loop ? ' ↻' : '')), el('span', 'k', t.dir === 'incoming' && c.fromRanges.length > 1 ? c.fromRanges.length + '곳' : ''), el('span', 'n', tg ? tg.rel + ':' + at : '작업 폴더 밖'));
      if (tg) r.onclick = () => openFile(tg.rel, false, at, t.R); box.append(r, sub);
    }
  };
  kids(t.me, t.body, 0, [t.me.uri + ':' + t.me.selectionRange.start.line]);
}
const LS_WHEN = "editorLangId == 'typescript' || editorLangId == 'javascript' || editorLangId == 'python' || editorLangId == 'vue' || editorLangId == 'go' || editorLangId == 'rust' || editorLangId == 'java' || editorLangId == 'csharp'", LS_TS = "editorLangId == 'typescript' || editorLangId == 'javascript' || editorLangId == 'vue' || editorLangId == 'go' || editorLangId == 'java'";
const lsActions = ed => { const M = monaco.KeyMod, C = monaco.KeyCode, A = (id, label, key, when, run, o) => ed.addAction({ id: 'dnc-ls-' + id, label, keybindings: [key], precondition: when, contextMenuGroupId: 'navigation', contextMenuOrder: o, run });
  A('impl', '구현으로 가기', M.CtrlCmd | M.Alt | M.Shift | C.KeyB, LS_WHEN, e => e.trigger('dnc', 'editor.action.goToImplementation', {}), 1.5);
  A('type', '타입의 정의로 가기', M.CtrlCmd | M.Shift | C.KeyB, LS_WHEN, e => e.trigger('dnc', 'editor.action.goToTypeDefinition', {}), 1.6);
  A('calls', '호출 계층 — 누가 부르나', M.CtrlCmd | M.Alt | C.KeyH, LS_WHEN, lspCalls, 1.7);
  A('imports', 'import 정리(안 쓰는 것 빼고 정렬)', M.CtrlCmd | M.Alt | C.KeyO, LS_TS, e => e.trigger('dnc', 'editor.action.organizeImports', {}), 1.8);
  A('test', '테스트로 가기 · 만들기', M.CtrlCmd | M.Shift | C.KeyT, LS_TS + " || editorLangId == 'rust' || editorLangId == 'csharp'", jsTest, 1.9); };
const phActions = ed => (lsActions(ed), sqType(ed), fwType(ed), PH_CMDS).forEach(([id, label, fn, keys], i) => ed.addAction({ id: 'dnc-ph-' + id, label, keybindings: keys(), precondition: "editorLangId == 'php'", contextMenuGroupId: i < 4 ? 'navigation' : '1_modification', contextMenuOrder: 1.5 + i / 10, run: e => fn(e) }));

/* ===== PHP 문자열 안의 SQL (12-15) — 색칠 · 표·칸 자동 완성 · 없는 이름 알림 (서버 phpsql.py). DB 는 폴더마다 고르고 구조만 읽는다(SQL 은 돌리지 않음) ===== */
const sqUse = {};                                                          // 폴더 → {id, name, sel} — MySQL 암호는 여기에도 남기지 않는다
let sqOn = store.get('sqOn', 1);
const sqName = s => s.kind === 'mysql' ? (s.conn.db || s.conn.host) : s.path.split('/').pop();
const sqPhp = () => Object.values(files).filter(f => f.model && f.r.lang === 'php');
async function sqConnect(rp, sel, quiet) {                                 // sel {kind:'sqlite', root, rootPath, path} · {kind:'mysql', conn}
  try {
    const R = roots.find(x => x.path === sel.rootPath), v = await x4('sq.use', sel.kind === 'mysql' ? { kind: 'mysql', conn: sel.conn } : { kind: 'sqlite', root: R ? R.key : sel.root, path: sel.path });
    const keep = sel.kind === 'mysql' ? { kind: 'mysql', conn: Object.assign({}, sel.conn, { password: undefined }) } : sel;
    sqUse[rp] = { id: v.id, name: sqName(sel), sel: keep }; store.set('sqDb:' + rp, keep);
    if (!quiet) toast('SQL 이 「' + sqName(sel) + '」 의 표 ' + v.tables + '개와 맞춰 봅니다');
    for (const f of sqPhp()) if (f.rootPath === rp) sqScan(f);
    return true;
  } catch (e) { if (!quiet) toast(e.message); return false; }
}
async function sqPick() {
  const h = cur && files[cur.id], rp = h ? h.rootPath : root && root.path; if (!rp) { toast('왼쪽에서 작업 폴더를 먼저 고르세요'); return; }
  const now = sqUse[rp], its = [];
  for (const t of tabs.filter(x => x.kind === 'db')) its.push({ label: t.tab, sub: (t.dbk === 'mysql' ? 'MySQL' : 'SQLite') + ' — 열려 있는 DB 탭', sel: t.dbk === 'mysql' ? { kind: 'mysql', conn: t.conn } : { kind: 'sqlite', root: t.root, rootPath: t.rootPath, path: t.path } });
  if (now) its.unshift({ label: '↻ 구조 다시 읽기 — ' + now.name, sub: '표를 바꿨을 때', again: true });
  for (const c of store.get('dbConns', [])) if (!its.some(i => i.sel && i.sel.conn && i.sel.conn.host === c.host && i.sel.conn.db === c.db && i.sel.conn.user === c.user)) its.push({ label: c.name || c.db || c.host, sub: 'MySQL ' + c.user + '@' + c.host + ' — 암호를 묻습니다', sel: { kind: 'mysql', conn: c }, pw: true });
  if (now) its.push({ label: '맞춰 보지 않기', sub: '색칠만', off: true });
  if (!its.length) { toast('열려 있는 DB 가 없습니다 — 트리에서 .sqlite 파일을 열거나 「MySQL 연결」 을 먼저 하세요'); return; }
  const p = await phPick('PHP 안의 SQL 이 볼 DB', its); if (!p) return;
  if (p.off) { delete sqUse[rp]; store.set('sqDb:' + rp, null); for (const f of sqPhp()) if (f.rootPath === rp) sqScan(f); return; }
  let sel = p.again ? now.sel : p.sel;
  if (sel.kind === 'mysql' && !sel.conn.password) {
    const t = tabs.find(x => x.kind === 'db' && x.conn && x.conn.host === sel.conn.host && x.conn.user === sel.conn.user && x.conn.db === sel.conn.db && (x.conn.port || 3306) === (sel.conn.port || 3306));
    const pw = t ? t.conn.password : await askText('「' + sel.conn.user + '@' + sel.conn.host + '」 암호 — 구조를 읽을 때만 쓰고 저장하지 않습니다', '', { pw: true }); if (pw == null) return;
    sel = { kind: 'mysql', conn: Object.assign({}, sel.conn, { password: pw }) };
  }
  sqConnect(rp, sel);
}
async function sqScan(f) {
  if (!f.model || f.model.isDisposed()) return;
  const clear = () => { f.sqDeco = f.model.deltaDecorations(f.sqDeco || [], []); monaco.editor.setModelMarkers(f.model, 'sql', []); f.sqN = 0; };
  if (!sqOn) { clear(); return; }
  const ver = f.model.getVersionId(), text = f.model.getValue(), u = sqUse[f.rootPath];
  if (!/\b(select|insert|update|delete|replace|with|create|alter|truncate|drop)\b/i.test(text)) { clear(); return; }
  let v; try { v = await x4('sq.scan', { text, db: u && u.id }); } catch (_) { return; }
  if (f.model.isDisposed() || f.model.getVersionId() !== ver) return;      // 그사이 더 쳤으면 다음 번에
  if (v.gone && sqUse[f.rootPath] === u) {                                  // 메신저가 다시 떠서 구조를 잃었다 — SQLite 는 다시 읽고, MySQL 은 암호가 없어 멈춘다
    delete sqUse[f.rootPath]; if (u.sel.kind === 'sqlite') sqConnect(f.rootPath, u.sel, true);
  }
  const rg = (a, b) => monaco.Range.fromPositions(f.model.getPositionAt(a), f.model.getPositionAt(b));
  f.sqDeco = f.model.deltaDecorations(f.sqDeco || [], v.segs.map(s => ({ range: rg(s[0], s[1]), options: { description: 'sq-seg', className: 'sq-seg', stickiness: 0 } }))
    .concat(v.toks.map(t => ({ range: rg(t[0], t[1]), options: { description: 'sq', inlineClassName: 'sq-' + t[2], stickiness: 1 } }))));
  monaco.editor.setModelMarkers(f.model, 'sql', v.probs.map(p => Object.assign({ severity: monaco.MarkerSeverity.Warning, message: p[2], source: 'SQL' }, p[3] ? { code: '→ ' + p[3] } : {}, rg(p[0], p[1]))));
  f.sqN = v.n;
}
const sqIn = (m, pos) => m.getDecorationsInRange(new monaco.Range(pos.lineNumber, pos.column, pos.lineNumber, pos.column)).some(d => d.options.className === 'sq-seg');
ON_LOAD.push(f => {
  if (f.r.lang !== 'php' || !f.model) return;
  const sel = store.get('sqDb:' + f.rootPath, null);
  if (sel && !sqUse[f.rootPath]) {
    if (sel.kind === 'sqlite') { sqUse[f.rootPath] = { id: '', name: sqName(sel), sel }; sqConnect(f.rootPath, sel, true).then(ok => { if (!ok) delete sqUse[f.rootPath]; }); }
  }
  f.model.onDidChangeContent(() => { clearTimeout(f.sqT); f.sqT = setTimeout(() => sqScan(f), 500); });
  sqScan(f);
});
function sqSetup() {
  const K = monaco.languages.CompletionItemKind, KM = { t: K.Struct, c: K.Field, a: K.Variable, k: K.Keyword, f: K.Function, j: K.Reference };
  monaco.languages.registerCompletionItemProvider('php', { triggerCharacters: ['.', '`'], async provideCompletionItems(model, pos) {
    const f = fileOfModel(model), none = { suggestions: [] }; if (!f || !sqOn) return none;
    const before = model.getLineContent(pos.lineNumber).slice(0, pos.column - 1);
    if (!sqIn(model, pos) && !/['"]/.test(before)) return none;            // 문자열이 없는 자리에서는 묻지 않는다
    const u = sqUse[f.rootPath]; let v; try { v = await x4('sq.complete', { text: model.getValue(), off: model.getOffsetAt(pos), db: u && u.id }); } catch (_) { return none; }
    if (!v.list.length) return none;
    const range = monaco.Range.fromPositions(model.getPositionAt(v.from), pos), tick = model.getValueInRange(range)[0] === '`';
    return { suggestions: v.list.map((o, i) => ({ label: { label: o.l, description: o.d }, kind: KM[o.k], range, filterText: tick ? '`' + o.l : o.l, insertText: tick && 'tc'.includes(o.k) ? '`' + o.l + '`' : o.i || o.l, sortText: String(i).padStart(5, '0'),
      insertTextRules: o.k === 'f' ? monaco.languages.CompletionItemInsertTextRule.InsertAsSnippet : 0 })) };
  } });
  monaco.languages.registerHoverProvider('php', { async provideHover(model, pos) {
    const f = fileOfModel(model), u = f && sqUse[f.rootPath]; if (!u || !sqOn || !sqIn(model, pos)) return null;
    let v; try { v = await x4('sq.hover', { text: model.getValue(), off: model.getOffsetAt(pos), db: u.id }); } catch (_) { return null; }
    return v.md ? { contents: [{ value: v.md }, { value: 'DB — ' + u.name }], range: monaco.Range.fromPositions(model.getPositionAt(v.from), model.getPositionAt(v.to)) } : null;
  } });
  monaco.editor.registerCommand('dnc.sq.pick', () => sqPick());
  monaco.editor.registerCommand('dnc.sq.open', (_a, id, off) => { const f = files[id]; if (f) sqOpen(f, off); });
  monaco.languages.registerCodeActionProvider('php', { provideCodeActions(model, range, ctx) {
    const f = fileOfModel(model), acts = []; if (!f || !sqOn) return { actions: [], dispose() {} };
    for (const m of ctx.markers) if (m.source === 'SQL' && m.code) { const to = String(m.code).slice(2), tick = model.getValueInRange(m)[0] === '`';
      acts.push({ title: '「' + to + '」 로 고치기', kind: 'quickfix', isPreferred: true, diagnostics: [m], edit: { edits: [{ resource: model.uri, textEdit: { range: new monaco.Range(m.startLineNumber, m.startColumn, m.endLineNumber, m.endColumn), text: tick ? '`' + to + '`' : to }, versionId: model.getVersionId() }] } }); }
    const pos = { lineNumber: range.startLineNumber, column: range.startColumn };
    if (ctx.trigger !== 2 && sqIn(model, pos)) acts.push({ title: '이 SQL 을 DB 탭에서 열기(돌리지는 않음)', kind: 'refactor', command: { id: 'dnc.sq.open', title: '', arguments: [fid(f.rootPath, f.path), model.getOffsetAt(pos)] } },
      { title: 'SQL 이 볼 DB 고르기' + (sqUse[f.rootPath] ? ' — 지금 ' + sqUse[f.rootPath].name : ''), kind: 'refactor', command: { id: 'dnc.sq.pick', title: '' } });
    return { actions: acts, dispose() {} };
  } }, { providedCodeActionKinds: ['quickfix', 'refactor'] });
}
async function sqOpen(f, off) {
  const u = sqUse[f.rootPath]; if (!u) { toast('SQL 이 볼 DB 를 먼저 고르세요'); return sqPick(); }
  const { sql } = await x4('sq.at', { text: f.model.getValue(), off }).catch(e => ({ sql: (toast(e.message), '') })); if (!sql) return;
  const s = u.sel, R = roots.find(x => x.path === (s.rootPath || f.rootPath));
  let t = s.kind === 'mysql' ? tabs.find(x => x.kind === 'db' && x.conn && x.conn.host === s.conn.host && x.conn.user === s.conn.user && x.conn.db === s.conn.db) : null;
  if (s.kind === 'mysql' && !t) { toast('MySQL 탭을 먼저 열어 주세요 — 암호는 저장하지 않습니다'); return mysqlOpen(s.conn); }
  if (t) await show(t); else { await openDb(R, s.path); t = cur; }
  if (!t || t.kind !== 'db') return;
  if ((t.sql || '').trim() && t.sql.trim() !== sql) t.sql = sql + '\n\n-- 앞에 있던 것\n' + t.sql.split('\n').map(l => '-- ' + l).join('\n'); else t.sql = sql;
  dbShow(t); $('#dbSql').focus(); $('#dbSql').setSelectionRange(0, sql.length); toast('변수 자리를 값으로 바꾸고 Ctrl+Enter — 고른 부분만 돌립니다');
}
function sqType(ed) {                                                      // 문자열 안에서는 자동 완성이 저절로 안 뜬다 — SQL 안에서만 띄운다
  ed.onDidType(ch => {
    const m = ed.getModel(), pos = ed.getPosition(); if (!sqOn || !m || m.getLanguageId() !== 'php' || !pos || !/[\w ]/.test(ch) || !sqIn(m, pos)) return;
    const b = m.getLineContent(pos.lineNumber).slice(0, pos.column - 1);
    if (ch === ' ' || /(^|[^\w$>])\w$/.test(b)) ed.trigger('sql', 'hideSuggestWidget', {});      // 앞 단어의 목록이 떠 있으면 새로 띄우기를 무시한다
    if (ch === ' ' ? /\b(from|join|into|update|on)\s$/i.test(b) : /(^|[^\w$>])\w$/.test(b)) ed.trigger('sql', 'editor.action.triggerSuggest', {});
  });
}
X4('PHP — SQL 이 볼 DB 고르기', '문자열 안의 SQL 을 이 DB 의 표·칸과 맞춰 봅니다(SQL 은 돌리지 않음)', () => sqPick());
X4('PHP — 문자열 안 SQL 색칠·맞춰 보기 켜기·끄기', '지금 보는 PHP 파일에', () => { sqOn = sqOn ? 0 : 1; store.set('sqOn', sqOn); sqPhp().forEach(sqScan); toast('문자열 안 SQL 보기를 ' + (sqOn ? '켰습니다' : '껐습니다')); });
STATUS_EXTRA.push(sp => { const f = cur && files[cur.id]; if (!f || !f.sqN) return; const u = sqUse[f.rootPath], s = sp(u ? 'SQL ↔ ' + u.name : 'SQL — DB 고르기', '', '이 파일의 SQL ' + f.sqN + '개 · 누르면 맞춰 볼 DB 를 고릅니다'); s.style.cursor = 'pointer'; s.onclick = sqPick; });

/* ===== Laravel · Symfony 의 문자열 이름 (12-15) — 라우트·설정·뷰·번역·환경 변수·파라미터: Ctrl+클릭으로 가기 · 자동 완성 · 없는 이름 (서버 phpfw.py, 글로만 읽음) ===== */
const FW_LANG = ['php', 'twig', 'html', 'plaintext'], FW_PATH = /\.(php|twig|inc|ctp|phtml)$/i, FW_NAME = { laravel: 'Laravel', symfony: 'Symfony', wp: 'WordPress', ci: 'CodeIgniter', cake: 'CakePHP', yii: 'Yii', php: 'PHP' }, FW_SRC = new Set(Object.values(FW_NAME));
const FW_CALL = /(?:\b(?:config|route|to_route|view|trans|trans_choice|env|__|path|url|include|get|has|set|make|exists|routeIs|generateUrl|redirectToRoute|generate|render\w*|getParameter|signedRoute|Template|(?:add|remove|has|do|did)_(?:action|filter)|apply_filters|add_shortcode|get_template_part|call_user_func\w*|model|library|helper|element|fetchTable)\s*\(\s*(?:\w+:\s*)?|\b(?:include|require)(?:_once)?\b[^;]*|\b(?:add_action|add_filter|remove_action|remove_filter|add_shortcode)\s*\([^;]*,\s*|@\w+\(\s*|\bwire:[\w.:-]+\s*=\s*|\{%-?\s*\w+\s+)['"][^'"]*$/;
const fwRoot = f => { const R = f && FW_PATH.test(f.path) && roots.find(x => x.path === f.rootPath); return R && R.kind !== 'remote' && f.fwKind !== '' ? R : null; };   // fwKind '' = 둘 다 아닌 폴더
async function fwScan(f) {
  const R = fwRoot(f); if (!R || !f.model || f.model.isDisposed()) return null;
  const ver = f.model.getVersionId(); let v; try { v = await x4('fw.scan', { root: R.key, path: f.path, text: f.model.getValue() }); } catch (_) { return null; }
  if (f.model.isDisposed() || f.model.getVersionId() !== ver) return null;
  f.fwKind = v.kind; const rg = (a, b) => monaco.Range.fromPositions(f.model.getPositionAt(a), f.model.getPositionAt(b));
  v.links = v.links.map(l => ({ range: rg(l[0], l[1]), path: l[2], line: l[3], tip: l[4] }));
  monaco.editor.setModelMarkers(f.model, 'fw', v.probs.map(p => Object.assign({ severity: monaco.MarkerSeverity.Warning, message: p[2], source: FW_NAME[v.kind] || 'PHP' }, p[3] ? { code: '→ ' + p[3] } : {}, rg(p[0], p[1]))));
  return v;
}
ON_LOAD.push(f => { if (!f.model || !fwRoot(f)) return; f.model.onDidChangeContent(() => { clearTimeout(f.fwT); f.fwT = setTimeout(() => fwScan(f), 700); }); fwScan(f); });
ON_EVENT.push(ev => { if (ev === 'save') for (const f of Object.values(files)) if (f.fwKind) fwScan(f); });   // 라우트·설정을 고쳐 저장하면 열어 둔 파일의 밑줄도 다시
function fwSetup() {
  const at = async (model, pos) => { const f = fileOfModel(model); if (!fwRoot(f) || !/['"]/.test(model.getLineContent(pos.lineNumber))) return null; const v = await fwScan(f), l = v && v.links.find(x => x.range.containsPosition(pos)); return l ? { f, l } : null; };
  monaco.languages.registerDefinitionProvider(FW_LANG, { async provideDefinition(model, pos) {
    const h = await at(model, pos); if (!h) return null;
    const t = await loadFile(roots.find(x => x.path === h.f.rootPath), h.l.path, true); if (!t || !t.model) return null;
    const range = new monaco.Range(h.l.line, 1, h.l.line, 1); return [{ originSelectionRange: h.l.range, uri: t.model.uri, range, targetSelectionRange: range }];
  } });
  monaco.languages.registerHoverProvider(FW_LANG, { async provideHover(model, pos) { const h = await at(model, pos); return h ? { contents: [{ value: h.l.tip.replace(/[\\`*_{}[\]<>]/g, '\\$&') }], range: h.l.range } : null; } });
  monaco.languages.registerCompletionItemProvider(FW_LANG, { triggerCharacters: ["'", '"', '.', '/'], async provideCompletionItems(model, pos) {
    const f = fileOfModel(model), R = fwRoot(f), none = { suggestions: [] }; if (!R || !FW_CALL.test(model.getLineContent(pos.lineNumber).slice(0, pos.column - 1))) return none;
    let v; try { v = await x4('fw.complete', { root: R.key, path: f.path, text: model.getValue(), off: model.getOffsetAt(pos) }); } catch (_) { return none; }
    if (!v.list.length) return none;
    const a = model.getPositionAt(v.from), e = model.getPositionAt(v.to), range = new monaco.Range(a.lineNumber, a.column, pos.lineNumber, e.lineNumber === pos.lineNumber ? Math.max(e.column, pos.column) : pos.column);
    return { suggestions: v.list.map(o => ({ label: { label: o.l, description: o.d }, kind: monaco.languages.CompletionItemKind.Reference, insertText: o.l, filterText: o.l, range, sortText: '0' + o.l })) };
  } });
  monaco.languages.registerCodeActionProvider(FW_LANG, { provideCodeActions(model, range, ctx) {
    return { dispose() {}, actions: ctx.markers.filter(m => FW_SRC.has(m.source) && /^→ /.test(m.code || '')).map(m => ({ title: '「' + String(m.code).slice(2) + '」 로 고치기', kind: 'quickfix', isPreferred: true, diagnostics: [m],
      edit: { edits: [{ resource: model.uri, textEdit: { range: new monaco.Range(m.startLineNumber, m.startColumn, m.endLineNumber, m.endColumn), text: String(m.code).slice(2) }, versionId: model.getVersionId() }] } })) };
  } }, { providedCodeActionKinds: ['quickfix'] });
}
function fwType(ed) {
  ed.onDidType(ch => { const m = ed.getModel(), f = m && fileOfModel(m), pos = ed.getPosition(); if (!pos || !/\w/.test(ch) || !fwRoot(f) || !f.fwKind) return;
    const b = m.getLineContent(pos.lineNumber).slice(0, pos.column - 1); if (FW_CALL.test(b) && /['"]\w$/.test(b)) { ed.trigger('fw', 'hideSuggestWidget', {}); ed.trigger('fw', 'editor.action.triggerSuggest', {}); } });
}

/* ===== PHP 버전 검사 (12-16, 서버 phpver.py · oldphp.py) — 낮은 버전에 없는 것 · 없어진 것 · 없어질 것 · PHP 5 때 코드 · 보안을 글로만 읽어 찾는다 ===== */
const PV_K = { gone: ['없어짐', 'bad', '목표 버전에서 멈춥니다'], new: ['아직 없음', 'bad', 'composer.json 이 허락하는 낮은 버전에서 멈춥니다'], chg: ['뜻이 바뀜', 'warn', '멈추지 않고 결과가 달라집니다'], sec: ['보안', 'bad', '버전과 상관없이 지금 위험한 곳입니다'], env: ['서버 설정', '', '서버 설정이나 확장에 달렸습니다'], dep: ['없어질 것', 'warn', '지금은 되지만 경고가 나고 다음 큰 버전에서 없어집니다'] };
const pvHi = () => store.get('pvHi') || '8.6';
async function pvScan(f) {
  const R = f && f.model && !f.model.isDisposed() && f.model.getLanguageId() === 'php' && roots.find(x => x.path === f.rootPath); if (!R || R.kind === 'remote') return;
  if (store.get('pvOff')) { monaco.editor.setModelMarkers(f.model, 'pv', []); return; }
  const ver = f.model.getVersionId(); let v; try { v = await x4('pv.one', { root: R.key, text: f.model.getValue(), hi: pvHi() }); } catch (_) { return; }
  if (f.model.isDisposed() || f.model.getVersionId() !== ver) return;
  const S = monaco.MarkerSeverity; f.pvFix = {};
  monaco.editor.setModelMarkers(f.model, 'pv', v.list.map(p => { const r = monaco.Range.fromPositions(f.model.getPositionAt(p[0]), f.model.getPositionAt(p[1])); if (p[3]) f.pvFix[r.startLineNumber + ':' + r.startColumn] = p[3];
    return Object.assign({ severity: p[4] === 'dep' || p[4] === 'env' ? S.Info : p[4] === 'sec' || p[4] === 'chg' ? S.Warning : S.Error, message: p[2], source: 'PHP ' + pvHi(), tags: p[4] === 'dep' ? [monaco.MarkerTag.Deprecated] : [] }, r); }));
}
ON_LOAD.push(f => { if (!f.model || f.model.getLanguageId() !== 'php') return; f.model.onDidChangeContent(() => { clearTimeout(f.pvT); f.pvT = setTimeout(() => pvScan(f), 800); }); pvScan(f); });
function pvSetup() {
  monaco.languages.registerCodeActionProvider('php', { provideCodeActions(model, _r, ctx) { const f = fileOfModel(model); return { dispose() {}, actions: ctx.markers.filter(m => /^PHP \d/.test(m.source || '') && f && f.pvFix && f.pvFix[m.startLineNumber + ':' + m.startColumn]).map(m => { const to = f.pvFix[m.startLineNumber + ':' + m.startColumn];
    return { title: to === '\0' ? '지우기' : '「' + to + '」 로 고치기', kind: 'quickfix', isPreferred: true, diagnostics: [m], edit: { edits: [{ resource: model.uri, textEdit: { range: new monaco.Range(m.startLineNumber, m.startColumn, m.endLineNumber, m.endColumn), text: to === '\0' ? '' : to }, versionId: model.getVersionId() }] } }; }) }; } }, { providedCodeActionKinds: ['quickfix'] });
}
async function openPhpVer() { const R = localRoot(); if (R) await openPanel('pv' + R.key, 'PHP 버전', 'PHP 버전 검사 — ' + R.name, pvDraw, { R }); }
async function pvDraw(t) {
  const stat = el('span', 'k', ''), sel = el('select'), go = pBtn('검사', '이 폴더의 PHP 를 모두 봅니다(vendor 빼고)', () => run()), lb = el('label'), ck = el('input');
  ck.type = 'checkbox'; ck.checked = !store.get('pvOff'); ck.onchange = () => { store.set('pvOff', ck.checked ? '' : '1'); Object.values(files).forEach(pvScan); }; lb.append(ck, ' 편집기에도 표시');
  // 12-19 옛 「옛 PHP 진단」 앱을 여기로 합침 — 보고서 한 장(HTML, 인쇄·건네기용)과 고친 사본(원본은 그대로)
  const rep = pBtn('보고서', '검사 결과를 HTML 한 장으로 저장하고 엽니다 — 인쇄하거나 건네기 좋게. 작업 폴더에는 아무것도 쓰지 않습니다', async () => {
    try { const x = await x4('pv.report', { root: t.R.key }); toast('보고서를 열었습니다 — ' + x.path); } catch (e) { toast(e.message); } });
  const cp = pBtn('고친 사본', '뜻이 같은 것을 모두 고친 파일만 다른 빈 폴더에 만듭니다 — 원본은 그대로', async () => {
    let p; try { const r = await post('/api/pick-folder', { title: '고친 사본을 담을 빈 폴더(원본 폴더 밖)', start: '' }); p = r.manual ? await askText('고친 사본을 담을 빈 폴더 경로(원본 폴더 밖)', '') : r.path; } catch (e) { toast(e.message); return; }
    if (!p || !p.trim()) return;
    cp.disabled = true; try { const x = await x4('pv.copy', { root: t.R.key, dest: p.trim(), open: true }); toast(x.files ? '파일 ' + x.files + '개 · ' + x.n + '곳을 고쳐 ' + x.dest + ' 에 담았습니다' + (x.left.length ? ' · 글자 방식이 섞여 손대지 않은 파일 ' + x.left.length + '개' : '') : '자동으로 고칠 곳이 없습니다'); } catch (e) { toast(e.message); } cp.disabled = false; });
  const more = pBtn('보고서 폴더', '저장한 보고서들이 있는 폴더를 엽니다', async () => { try { await x4('pv.reports', { root: t.R.key }); } catch (e) { toast(e.message); } });
  sel.setAttribute('aria-label', '목표 PHP 버전'); t.bar.append(el('b', '', '올릴 버전'), sel, go, rep, cp, more, lb, stat);
  const show_ = () => {
    const v = t.v, B = t.body; if (!v) return; B.replaceChildren(); rep.disabled = cp.disabled = v.state !== 'done';
    if (!sel.options.length) { for (const x of v.vers) { const o = el('option', '', 'PHP ' + x); o.value = x; sel.append(o); } sel.value = pvHi(); sel.onchange = () => { store.set('pvHi', sel.value); Object.values(files).forEach(pvScan); run(); }; }
    const p = v.project; B.append(el('div', 'pn-t k', p.con ? 'composer.json 의 PHP 는 「' + p.con + '」 — 가장 낮은 ' + (p.min || '?') + ' 에 없는 함수·문법을 봅니다' + (p.poly.length ? '(polyfill ' + p.poly.join(' · ') + ' 은 빼고)' : '') : 'composer.json 에 PHP 버전이 없어 「아직 없음」 은 보지 않습니다'));
    if (v.state === 'running') { stat.textContent = v.n + '/' + v.all + ' 파일…'; return; }
    if (v.state === 'error') { stat.textContent = v.err; return; }
    if (!v.state) { B.append(el('div', 'tl-more', '「검사」 를 누르면 올릴 버전에서 문제 되는 곳을 찾습니다 — PHP 를 그 버전으로 깔지 않아도 됩니다')); return; }
    const sum = k => v.list.filter(g => g.kind === k).reduce((a, g) => a + g.n, 0); stat.textContent = '파일 ' + v.all + ' · ' + v.sec + '초 · 없어짐 ' + sum('gone') + ' · 아직 없음 ' + sum('new') + (sum('chg') ? ' · 뜻이 바뀜 ' + sum('chg') : '') + ' · 보안 ' + sum('sec') + ' · 서버 설정 ' + sum('env') + ' · 없어질 것 ' + sum('dep') + (v.bad ? ' · 못 읽은 파일 ' + v.bad : '');
    if (!v.list.length) { B.append(el('div', 'tl-more', 'PHP ' + v.hi + ' 로 올려도 걸리는 것이 없습니다(글로만 본 결과 — 타입을 알아야 하는 것은 PHPStan 으로)')); return; }
    for (const g of v.list) {
      const r = el('div', 'pn-r'), m = el('div', 'm'), k = PV_K[g.kind], box = el('div'); box.hidden = !(t.open && t.open[g.rule]);
      m.append(el('b', '', g.rule), el('div', 'k', g.msg), box); r.append(Object.assign(el('span', 'tag ' + k[1], (k[0] + ' ' + g.ver).trim()), { title: k[2] }), m, el('span', 'n', g.n + '곳'));
      if (g.fix) r.append(pBtn('모두 고치기', '뜻이 같은 ' + g.fix + '곳을 바꿉니다 — 바꾸기 전 내용은 로컬 이력에', async e => {
        e.stopPropagation(); const dirty = Object.values(files).filter(f => f.rootPath === t.R.path && isDirty(f)); if (dirty.length) { toast('저장하지 않은 파일이 있습니다 — 먼저 저장하세요'); return; }
        if (!confirm(g.rule + ' ' + g.fix + '곳을 고칠까요? 바꾸기 전 내용은 로컬 이력에 남습니다.')) return;
        try { const x = await x4('pv.fix', { root: t.R.key, rule: g.rule }); toast('파일 ' + x.files + '개 · ' + x.n + '곳을 고쳤습니다'); } catch (er) { toast(er.message); } await run(); }));
      const fill = () => { box.replaceChildren(); for (const [p2, ln, src] of g.list) { const a = el('div', 'pv-l'); a.append(el('span', 'n', p2 + ':' + ln + ' '), el('code', '', src)); a.onclick = e => { e.stopPropagation(); openFile(p2, false, ln, t.R); }; box.append(a); } if (g.n > g.list.length) box.append(el('div', 'k', '… ' + (g.n - g.list.length) + '곳 더')); };
      if (!box.hidden) fill(); r.title = '누르면 자리'; r.onclick = () => { box.hidden = !box.hidden; (t.open = t.open || {})[g.rule] = !box.hidden; if (!box.hidden) fill(); }; B.append(r);
    }
  };
  const load = async () => { try { t.v = await x4('pv.view', { root: t.R.key }); } catch (e) { stat.textContent = e.message; } if (cur === t) show_(); };
  const run = async () => { try { t.v = await x4('pv.start', { root: t.R.key, hi: pvHi() }); } catch (e) { toast(e.message); } show_(); };
  panelTick(t, 700, () => { if (t.v && t.v.state === 'running') load(); });
  if (t.v) show_(); await load();
}
// 안 쓰는 코드 찾기(12-16, phpdead.py) — 이름이 만든 자리 말고는 어디에도 안 나오는 것. 지우기는 고른 함수·메서드만, 원본은 로컬 이력과 Ctrl+Z
const DD_G = { sure: ['확실 — 클래스 안에서만 쓸 수 있는데 안 씁니다', 1], maybe: ['안 쓰는 것 같음 — 이 폴더 밖에서 부르거나 이름을 이어 붙여 부르면 틀릴 수 있습니다', 0], test: ['시험 코드에서만 씁니다', 0], look: ['프레임워크가 이름 없이 찾아 쓸 수 있는 클래스 — 확인만', 0] };
async function openDead() { const R = localRoot(); if (R) await openPanel('dd' + R.key, '🍂 안 쓰는 코드', '안 쓰는 PHP 코드 — ' + R.name, ddDraw, { R, on: new Set() }); }
function ddDraw(t) {
  const load = async () => { t.busy = 1; t.v = null; t.err = ''; t.on.clear(); if (cur === t) panelShow(t); try { t.v = await x4('ph.dead', { root: t.R.key }); for (const i of t.v.items) if (DD_G[i.g][1] && i.to) t.on.add(i); } catch (e) { t.err = e.message; } t.busy = 0; if (cur === t) panelShow(t); };
  t.bar.append(el('b', '', '안 쓰는 PHP 코드'));
  if (t.busy) { t.body.append(el('div', 'tl-more', '찾는 중… 큰 폴더는 처음 한 번 오래 걸립니다')); return; }
  if (!t.v && !t.err) { load(); return; }
  t.bar.append(pBtn('다시 찾기', '', load)); if (t.err) { t.body.append(el('div', 'pn-t err', t.err)); return; }
  const v = t.v, go = pBtn('', '고른 함수·메서드를 위의 주석까지 지우고 저장합니다(로컬 이력·Ctrl+Z 로 되돌리기)', () => ddCut(t, load)), lab = () => { go.textContent = '고른 ' + t.on.size + '개 지우기'; go.disabled = !t.on.size; }; lab();
  t.bar.append(go, el('span', 'k', 'PHP 파일 ' + v.files + ' · ' + (v.items.length + v.more) + '개 · ' + v.lines.toLocaleString() + '줄'));
  if (!v.items.length) { t.body.append(el('div', 'tl-more', '안 쓰는 것을 찾지 못했습니다')); return; }
  t.body.append(el('div', 'tl-more', '이름이 만든 자리 말고는 PHP·화면 틀·설정·JS 어디에도 안 나오는 것입니다. 남이 가져다 쓰는 라이브러리라면 밖에서 부르는 것도 여기 나옵니다.' + (v.more ? ' 앞의 ' + v.items.length + '개만 보입니다.' : '')));
  for (const g in DD_G) {
    const xs = v.items.filter(i => i.g === g); if (!xs.length) continue;
    t.body.append(el('div', 'pn-h', DD_G[g][0] + ' · ' + xs.length));
    for (const i of xs) {
      const r = el('div', 'pn-r'), c = el('input'); c.type = 'checkbox'; c.checked = t.on.has(i); c.disabled = !i.to; c.title = i.to ? '지울 것으로 고르기' : '열어서 직접 지우세요'; c.onclick = e => e.stopPropagation(); c.onchange = () => { c.checked ? t.on.add(i) : t.on.delete(i); lab(); };
      r.append(c, el('b', '', i.name), el('span', 'k', i.kind + (i.n > 1 ? ' · ' + i.n + '줄' : '')), el('span', 'm', i.path + ':' + i.line)); r.title = '누르면 그 줄로'; r.onclick = () => openFile(i.path, false, i.line, t.R); t.body.append(r);
    }
  }
}
async function ddCut(t, again) {
  const by = new Map(); for (const i of t.on) { if (!by.has(i.path)) by.set(i.path, []); by.get(i.path).push(i); }
  if (!confirm(by.size + '개 파일에서 ' + t.on.size + '개를 지우고 저장할까요?\n\n' + [...t.on].slice(0, 12).map(i => '  ' + i.name).join('\n') + (t.on.size > 12 ? '\n  …' : '') + '\n\n지운 뒤 시험을 한 번 돌려 보세요.')) return;
  let n = 0; const bad = [];
  for (const [p, xs] of by) {
    const g = await loadFile(t.R, p, true); if (!g || !g.model) { bad.push(p); continue; }
    if (!isDirty(g)) await refreshQuiet(g);
    const m = g.model, L = m.getLineCount();
    if (isDirty(g) || xs.some(i => i.to > L || m.getLineContent(i.line).trim().slice(0, 200) !== i.src)) { bad.push(p); continue; }
    const es = []; let last = 0;
    for (const i of xs.sort((a, b) => a.from - b.from)) {
      if (i.from <= last) continue; last = i.to; n++;
      const blank = k => k < 1 || k > L || !m.getLineContent(k).trim(), prev = i.from > 1 && (blank(i.from - 1) || /\{\s*$/.test(m.getLineContent(i.from - 1))), e = prev && i.to < L && blank(i.to + 1) ? i.to + 1 : i.to;      // 빈 줄이 둘 남지 않게
      es.push({ range: e < L ? new monaco.Range(i.from, 1, e + 1, 1) : new monaco.Range(i.from, 1, e, m.getLineMaxColumn(e)), text: '' });
    }
    m.pushStackElement(); m.pushEditOperations([], es, () => null); m.pushStackElement(); await save(g, false, true);
  }
  toast(n + '개를 지웠습니다' + (bad.length ? ' · 저장 안 한 고침이 있거나 그사이 바뀐 파일 ' + bad.length + '개는 건너뜀: ' + bad[0] : '')); await again();
}
X4('안 쓰는 PHP 코드 찾기', '아무 데서도 안 부르는 함수 · 메서드 · 클래스 · private 속성 — 골라서 지우기', openDead);
X4('PHP 버전 검사 — PHP 5 때 코드부터 8.6 까지', '올리면 멈추는 곳 · 없어질 것 · 낮은 버전에 없는 문법 · 보안 · 한꺼번에 고치기', openPhpVer);

/* ===== 그림 diff (12-16) — 나란히 · 밀어 보기 · 겹쳐 보기 · 다른 점(다른 픽셀만 붉게, 몇 % 인지) ===== */
const IMG_RX = /\.(png|jpe?g|gif|webp|bmp|ico|svg)$/i;
async function openImgDiff(R, path, ref) { await openPanel('im' + R.key + path + (ref || ''), '◨ ' + path.split('/').pop(), '그림 차이 — ' + path, imDraw, { R, path, ref: ref || 'HEAD' }); }
async function imDraw(t) {
  const modes = [['side', '나란히'], ['slide', '밀기'], ['fade', '겹치기'], ['diff', '다른 점']], stat = el('span', 'k', '읽는 중…'), bs = {};
  t.mode = t.mode || 'side'; const rng = el('input'); rng.type = 'range'; rng.min = 0; rng.max = 100; rng.value = t.pos == null ? 50 : t.pos; rng.setAttribute('aria-label', '밀기·겹치기 정도');
  for (const [m, n] of modes) { bs[m] = pBtn(n, '', () => { t.mode = m; show_(); }); t.bar.append(bs[m]); }
  t.bar.append(rng, pBtn('↻', '다시 읽기', () => load()), stat);
  let A, B; const kb = n => n < 1024 ? n + 'B' : Math.round(n / 1024) + 'KB';
  const pic = o => new Promise((ok, no) => { if (!o) return ok(null); const i = new Image(); i.onload = () => ok(i); i.onerror = () => no(new Error('그림을 읽지 못했습니다')); i.src = o.url; });
  const dim = i => [i.naturalWidth || 300, i.naturalHeight || 150];
  const show_ = () => {
    for (const m in bs) { bs[m].setAttribute('aria-pressed', String(m === t.mode)); bs[m].disabled = m !== 'side' && !(A && B); }
    const mode = A && B ? t.mode : 'side', b = t.body; b.replaceChildren(); rng.hidden = mode !== 'slide' && mode !== 'fade';
    const W = Math.max(...[A, B].filter(Boolean).map(i => dim(i)[0])), H = Math.max(...[A, B].filter(Boolean).map(i => dim(i)[1])), z = Math.min(1, (b.clientWidth - 40) / (mode === 'side' ? W * 2 + 30 : W));
    const size = (n, i) => { n.style.width = Math.max(1, dim(i)[0] * z) + 'px'; n.style.height = Math.max(1, dim(i)[1] * z) + 'px'; return n; };
    const info = (i, o) => dim(i).join('×') + ' · ' + kb(o.size);
    if (mode === 'side') { const w = el('div', 'im-2'); for (const [i, o, n] of [[A, t.v.a, '앞 (' + t.ref + ')'], [B, t.v.b, '지금']]) { const c = el('div'); c.append(el('div', 'pn-t k', n + (i ? ' — ' + info(i, o) : ' — 없음'))); if (i) { const f = el('div', 'im-w'); f.append(size(i.cloneNode(), i)); c.append(f); } w.append(c); } b.append(w); stat.textContent = A && B ? (t.v.a.url === t.v.b.url ? '같은 그림입니다' : '') : A ? '지운 그림' : '새 그림'; return; }
    const f = el('div', 'im-w'); f.style.width = W * z + 'px'; f.style.height = H * z + 'px'; b.append(f);
    if (mode === 'diff') {
      const px = i => { const c = el('canvas'); c.width = W; c.height = H; const g = c.getContext('2d', { willReadFrequently: true }); g.drawImage(i, 0, 0, ...dim(i)); return g.getImageData(0, 0, W, H); };
      if (W * H > 40e6) { stat.textContent = '너무 커서 픽셀 비교는 안 합니다'; return; }
      const a = px(A).data, d = px(B), q = d.data; let n = 0, x0 = W, y0 = H, x1 = -1, y1 = -1;
      for (let i = 0; i < q.length; i += 4) { const e = Math.max(Math.abs(a[i] - q[i]), Math.abs(a[i + 1] - q[i + 1]), Math.abs(a[i + 2] - q[i + 2]), Math.abs(a[i + 3] - q[i + 3])) > 12;
        if (e) { n++; const p = i / 4, x = p % W, y = (p / W) | 0; if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; q[i] = 220; q[i + 1] = 40; q[i + 2] = 30; q[i + 3] = 255; } else { const g = (q[i] * .3 + q[i + 1] * .6 + q[i + 2] * .1) * .25 + 190; q[i] = q[i + 1] = q[i + 2] = g; q[i + 3] = q[i + 3] * .6; } }
      const c = el('canvas'); c.width = W; c.height = H; c.getContext('2d').putImageData(d, 0, 0); c.style.width = W * z + 'px'; f.append(c);
      stat.textContent = n ? '다른 픽셀 ' + (n / (W * H) * 100).toFixed(n / (W * H) < .001 ? 3 : 1) + '% · ' + (x1 - x0 + 1) + '×' + (y1 - y0 + 1) + ' 자리(' + x0 + ', ' + y0 + ')' + (String(dim(A)) !== String(dim(B)) ? ' · 크기 ' + dim(A).join('×') + ' → ' + dim(B).join('×') : '') : '눈에 띄는 차이가 없습니다'; return;
    }
    const i1 = size(A.cloneNode(), A), i2 = size(B.cloneNode(), B), line = el('i', 'im-bar'); i2.className = 'ov'; f.append(i1, i2); if (mode === 'slide') f.append(line);
    const mv = () => { const p = t.pos = +rng.value; if (mode === 'fade') i2.style.opacity = p / 100; else { const x = W * z * p / 100; i2.style.clipPath = 'inset(0 0 0 ' + x + 'px)'; i1.style.clipPath = 'inset(0 ' + Math.max(0, dim(A)[0] * z - x) + 'px 0 0)'; line.style.left = x + 'px'; } };
    rng.oninput = mv; if (mode === 'slide') f.onpointermove = e => { const r = f.getBoundingClientRect(); rng.value = (e.clientX - r.left) / r.width * 100; mv(); }; mv();
    stat.textContent = mode === 'slide' ? '왼쪽 앞 · 오른쪽 지금' : '0 앞 — 100 지금';
  };
  const load = async () => { try { t.v = await x4('im.pair', { root: t.R.key, path: t.path, ref: t.ref }); [A, B] = await Promise.all([pic(t.v.a), pic(t.v.b)]); if (cur === t) show_(); } catch (e) { stat.textContent = e.message; } };
  await load();
}

/* ===== .http 의 WebSocket (12-16, 서버 wsclient.py) — WEBSOCKET ws://… · 「===」 로 나눈 메시지 · === wait-for-server · GRAPHQL ws://… 는 구독 ===== */
async function openWs(rq) { const t = await openPanel('ws' + rq.url, '⇄ ' + rq.url.replace(/^wss?:\/\//, '').slice(0, 24), 'WebSocket — ' + rq.url, wsDraw, {}); t.rq = rq; await wsConnect(t); }
async function wsConnect(t) {
  if (t.ws && t.state === 'open') x4('ws.close', { id: t.ws }).catch(() => {});
  Object.assign(t, { ws: '', msgs: [], state: '잇는 중', why: '' }); wsPaint(t);
  try { const v = await x4('ws.open', t.rq); t.ws = v.id; t.state = 'open'; await wsPoll(t); } catch (e) { t.state = 'closed'; t.why = e.message; wsPaint(t); }
}
async function wsPoll(t) {
  if (!t.ws || t.busy) return; t.busy = true;
  try { const v = await x4('ws.view', { id: t.ws, since: t.msgs.length ? t.msgs[t.msgs.length - 1].n : 0 }); const ch = v.list.length || v.state !== t.state; t.msgs.push(...v.list); t.msgs = t.msgs.slice(-2000); t.state = v.state; t.why = v.why; if (ch) wsPaint(t); if (v.state !== 'open' && !v.list.length) t.ws = ''; }
  catch (e) { t.state = 'closed'; t.why = e.message; t.ws = ''; wsPaint(t); } t.busy = false;
}
function wsPaint(t) {
  if (cur !== t || !t.log) return; const at = t.body.scrollTop + t.body.clientHeight >= t.body.scrollHeight - 30, q = (t.q.value || '').toLowerCase();
  t.stat.textContent = (t.state === 'open' ? '● 이어짐' : t.state === 'closed' ? '○ 닫힘' : t.state) + (t.why ? ' — ' + t.why : '') + ' · 받음 ' + t.msgs.filter(m => m.d === 'in').length + ' · 보냄 ' + t.msgs.filter(m => m.d === 'out').length;
  t.log.replaceChildren(...t.msgs.filter(m => !q || m.text.toLowerCase().includes(q)).slice(-500).map(m => { const r = el('div', 'ws-l ' + m.d); let x = m.text; if (t.pretty && /^\s*[[{]/.test(x)) try { x = JSON.stringify(JSON.parse(x), null, 2); } catch (_) {}
    r.append(el('span', 'k', m.t.toFixed(2) + 's'), el('b', '', m.d === 'in' ? '⇣' : m.d === 'out' ? '⇡' : 'ⓘ'), el('pre', '', x.length > 20000 ? x.slice(0, 20000) + '… (' + m.size + 'B)' : x)); r.title = '두 번 누르면 복사'; r.ondblclick = () => navigator.clipboard.writeText(m.text).then(() => toast('복사했습니다'), () => {}); return r; }));
  t.sendB.disabled = t.state !== 'open'; if (at) t.body.scrollTop = t.body.scrollHeight;
}
function wsDraw(t) {
  const p = el('label'), ck = el('input'); ck.type = 'checkbox'; t.pretty = ck.checked = t.pretty !== false; ck.onchange = () => { t.pretty = ck.checked; wsPaint(t); }; p.append(ck, ' JSON 펴기');
  t.q = el('input'); t.q.type = 'search'; t.q.placeholder = '거르기'; t.q.oninput = () => wsPaint(t); t.stat = el('span', 'k', '');
  t.bar.append(pBtn('다시 잇기', '끊고 처음부터 — .http 에 적은 메시지도 다시', () => wsConnect(t)), pBtn('끊기', '', () => { if (t.ws) x4('ws.close', { id: t.ws }).then(() => wsPoll(t), e => toast(e.message)); }), pBtn('지우기', '목록만', () => { t.msgs = t.msgs.slice(-1); wsPaint(t); }), p, t.q, t.stat);
  t.log = el('div'); const w = el('div', 'ws-in'), ta = el('textarea'); ta.placeholder = '보낼 메시지 — Ctrl+Enter'; ta.value = t.draft || ''; ta.oninput = () => { t.draft = ta.value; };
  const send = async () => { if (!ta.value.trim() || !t.ws) return; try { await x4('ws.send', { id: t.ws, text: ta.value }); await wsPoll(t); } catch (e) { toast(e.message); } };
  ta.onkeydown = e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); send(); } }; t.sendB = pBtn('보내기', 'Ctrl+Enter', send); w.append(ta, t.sendB); t.body.append(t.log, w);
  t.msgs = t.msgs || []; wsPaint(t); panelTick(t, 400, () => wsPoll(t)); wsPoll(t);
}

/* ===== .http 의 GraphQL (12-16, gqlhttp.js) — 스키마를 읽어 두면 자동 완성 · 없는 필드·인자 밑줄 ===== */
const gqSch = {};                                                          // 요청 줄(치환 전) → 스키마. 이 창에만
const gqKey = (m, b) => { const f = fileOfModel(m); return (f ? f.rootPath : '') + '|' + m.getLineContent(b.start).trim(); };
const gqIs = (m, b) => /^\s*GRAPHQL\s/i.test(m.getLineContent(b.start));
function gqBody(m, b) { let l = b.start + 1; while (l <= b.end && m.getLineContent(l).trim()) l++; if (l >= b.end) return null; const at = m.getOffsetAt({ lineNumber: l + 1, column: 1 }), text = m.getValue().slice(at, m.getOffsetAt({ lineNumber: b.end, column: m.getLineMaxColumn(b.end) })), s = Gql.split(text); return { at, text: text.slice(0, s.end) }; }
function gqLens(m, b) { if (!gqIs(m, b)) return []; const S = gqSch[gqKey(m, b)]; return [{ range: new monaco.Range(b.start, 1, b.start, 1), command: { id: 'dnc.gqSchema', title: S ? '스키마 ' + Object.keys(S.types).length + '타입 ↻' : '스키마 읽기(자동 완성·검사)', arguments: [m.uri.toString(), b.start] } }]; }
async function gqLoad(m, line) {
  const { vars, blocks } = httpBlocks(m), b = blocks.find(x => x.start === line); if (!b) return;
  try {
    const rq = await httpPrepare(m, Object.assign({}, b, { hdr: true }), vars);
    const r = await post('/api/ide/http', { root: rq.root, method: 'POST', url: rq.url.replace(/^ws/i, 'http'), headers: Object.assign({ 'Content-Type': 'application/json' }, rq.headers), body: JSON.stringify({ query: Gql.INTRO, operationName: 'IntrospectionQuery' }), gql: '' });
    if (r.cut) throw new Error('스키마가 너무 큽니다(2MB 넘음)'); let j; try { j = JSON.parse(r.body); } catch (_) { throw new Error('스키마 답이 JSON 이 아닙니다 — ' + r.status + ' ' + r.reason); }
    const S = gqSch[gqKey(m, b)] = Gql.schema(j); toast('스키마 — 타입 ' + Object.keys(S.types).length + '개'); if (httpLensEv) httpLensEv.fire(); gqScan(m);
  } catch (e) { toast(e.message); }
}
function gqScan(m) {
  if (m.isDisposed() || !isHttp(m)) return; const out = []; m.gqFix = {};
  for (const b of httpBlocks(m).blocks) { if (!gqIs(m, b)) continue; const q = gqBody(m, b), S = gqSch[gqKey(m, b)]; if (!q || !S) continue;
    for (const p of Gql.walk(q.text, S).probs) { const r = monaco.Range.fromPositions(m.getPositionAt(q.at + p[0]), m.getPositionAt(q.at + p[1])); if (p[3]) m.gqFix[r.startLineNumber + ':' + r.startColumn] = p[3]; out.push(Object.assign({ severity: p[4] === 'dep' ? monaco.MarkerSeverity.Info : monaco.MarkerSeverity.Error, message: p[2], source: 'GraphQL', tags: p[4] === 'dep' ? [monaco.MarkerTag.Deprecated] : [] }, r)); } }
  monaco.editor.setModelMarkers(m, 'gql', out);
}
function gqSetup() {
  monaco.editor.registerCommand('dnc.gqSchema', (_a, uri, line) => { const m = monaco.editor.getModel(monaco.Uri.parse(uri)); if (m) gqLoad(m, line); });
  const K = monaco.languages.CompletionItemKind, R = monaco.languages.CompletionItemInsertTextRule.InsertAsSnippet;
  monaco.languages.registerCompletionItemProvider('plaintext', { triggerCharacters: ['{', '(', ':', ' '], provideCompletionItems(m, pos) {
    if (!isHttp(m)) return null; const b = httpBlocks(m).blocks.find(x => pos.lineNumber > x.start && pos.lineNumber <= x.end), S = b && gqIs(m, b) && gqSch[gqKey(m, b)], q = S && gqBody(m, b), off = m.getOffsetAt(pos); if (!q || off < q.at || off > q.at + q.text.length) return null;
    const c = Gql.complete(q.text, off - q.at, S), w = m.getWordUntilPosition(pos), rg = new monaco.Range(pos.lineNumber, w.startColumn, pos.lineNumber, w.endColumn);
    return { suggestions: c.list.map((x, i) => ({ label: x.l, detail: x.d, documentation: x.doc || '', kind: K.Field, insertText: x.s || x.l, insertTextRules: R, range: rg, sortText: String(i).padStart(4, '0') })) };
  } });
  monaco.languages.registerCodeActionProvider('plaintext', { provideCodeActions(m, _r, ctx) { return { dispose() {}, actions: ctx.markers.filter(x => x.source === 'GraphQL' && m.gqFix && m.gqFix[x.startLineNumber + ':' + x.startColumn]).map(x => { const to = m.gqFix[x.startLineNumber + ':' + x.startColumn];
    return { title: '「' + to + '」 로 고치기', kind: 'quickfix', isPreferred: true, diagnostics: [x], edit: { edits: [{ resource: m.uri, textEdit: { range: new monaco.Range(x.startLineNumber, x.startColumn, x.endLineNumber, x.endColumn), text: to }, versionId: m.getVersionId() }] } }; }) }; } }, { providedCodeActionKinds: ['quickfix'] });
}
ON_LOAD.push(f => { if (f.model && isHttp(f.model)) f.model.onDidChangeContent(() => { clearTimeout(f.gqT); f.gqT = setTimeout(() => gqScan(f.model), 400); }); });

/* ===== 여러 DB 를 한 SQL 로 (12-16, 서버 multidb.py) — DB 탭 그대로, 이름.표 로 함께 읽는다 ===== */
const mdbQ = n => /^[A-Za-z_\u0080-\uffff][\w\u0080-\uffff]*$/.test(n) ? n : '"' + n.replace(/"/g, '""') + '"';
const mdbOf = t => t.dbk === 'mysql' ? { kind: 'mysql', conn: t.conn } : { kind: 'sqlite', root: t.root, path: t.path };
const mdbKey = s => s.kind === 'mysql' ? s.conn.user + '@' + s.conn.host + ':' + (s.conn.port || 3306) + '/' + (s.conn.db || '') : s.root + '/' + s.path;
function mdbAdd(t, s, tab) {
  if (t.srcs.some(x => mdbKey(x) === mdbKey(s))) return; let n = String(tab || 'db').replace(/\.\w+$/, '').replace(/[^\w\u0080-\uffff]/g, '_').replace(/^(?=\d)/, '_') || 'db'; if (/^(main|temp)$/i.test(n)) n += '1';
  const b = n; for (let i = 2; t.srcs.some(x => x.name.toLowerCase() === n.toLowerCase()); i++) n = b + i; t.srcs.push(Object.assign({ name: n }, s));
}
const mdbSave = t => store.set('mdbSrcs', t.srcs.filter(s => s.kind !== 'mysql'));   // MySQL 은 암호가 있어 남기지 않는다
async function openMulti() {
  let t = tabs.find(x => x.id === 'db::multi'); const ds = tabs.filter(x => x.kind === 'db' && x.dbk !== 'multi');
  if (!t) { t = { kind: 'db', id: 'db::multi', dbk: 'multi', root: root && root.key, rootPath: root ? root.path : '', tab: '여러 DB', label: '여러 DB 를 한 SQL 로 — 이름.표 (보기만)', sql: store.get('dbSql:db::multi', ''), res: null, openT: new Set(), srcs: store.get('mdbSrcs', []).filter(s => roots.some(r => r.key === s.root)) }; tabs.push(t); }
  for (const d of ds) mdbAdd(t, mdbOf(d), d.tab); mdbSave(t);
  drawer(null); await show(t); if (t.srcs.length) dbLoadTables(t); else mdbPick(t);
}
async function mdbPick(t) {
  const ds = tabs.filter(x => x.kind === 'db' && x.dbk !== 'multi' && !t.srcs.some(s => mdbKey(s) === mdbKey(mdbOf(x))));
  const a = await askText('함께 읽을 DB — ' + (ds.length ? ds.map((d, i) => (i + 1) + ' ' + d.tab).join(' · ') + ' 의 번호나, ' : '') + '작업 폴더 안의 .sqlite·.db·.csv 경로를 적으세요\n(MySQL 은 명령 찾기 「DB — MySQL 연결」 로 먼저 여세요)', ds.length ? '1' : ''); if (!a || !a.trim()) return;
  const d = /^\d+$/.test(a.trim()) && ds[+a - 1]; if (d) mdbAdd(t, mdbOf(d), d.tab); else { if (!root) { toast('작업 폴더를 먼저 고르세요'); return; } const p = a.trim().replace(/\\/g, '/'); if (!/\.(csv|tsv|db|sqlite3?|db3)$/i.test(p)) { toast('.sqlite · .db · .csv 파일만 됩니다'); return; } mdbAdd(t, { kind: /\.[ct]sv$/i.test(p) ? 'csv' : 'sqlite', root: root.key, path: p }, p.split('/').pop()); }
  mdbSave(t); dbLoadTables(t);
}
function mdbSrcs(t, box) {
  for (const s of t.srcs) {
    const r = el('div', 'node'), x = pBtn('×', '빼기', e => { e.stopPropagation(); t.srcs = t.srcs.filter(y => y !== s); mdbSave(t); if (t.srcs.length) dbLoadTables(t); else { t.tables = []; dbShow(t); } });
    r.append(el('span', 'nm', s.name), el('span', 'g', s.kind === 'mysql' ? 'MySQL' : s.kind === 'csv' ? 'CSV' : 'SQLite'), x); r.title = mdbKey(s) + '\n누르면 이름 바꾸기';
    r.onclick = async () => { const n = await askText('SQL 에서 부를 이름', s.name); if (!n || n.trim() === s.name) return; if (!/^[A-Za-z_\u0080-\uffff][\w\u0080-\uffff]*$/.test(n.trim()) || t.srcs.some(y => y !== s && y.name.toLowerCase() === n.trim().toLowerCase())) { toast('겹치지 않게, 글자로 시작하게 적으세요'); return; } s.name = n.trim(); mdbSave(t); dbLoadTables(t); };
    box.append(r);
  }
  const a = pBtn('＋ DB · CSV 넣기', '', () => mdbPick(t)); a.style.margin = '4px 8px 8px'; box.append(a);
}
X4('여러 DB 를 한 SQL 로', 'SQLite · MySQL · CSV 를 이름.표 로 함께 조회', openMulti);

/* ===== 다른 AI 검수 (12-16, 서버 gatecheck.py) — 만든 쪽의 말은 안 보고, 맡긴 일 · 바뀐 줄 · 시험 결과로만 ===== */
function gateModel(v, on) { const s = el('select'); s.setAttribute('aria-label', '검수 모델'); for (const [a, b] of [['', '검수: 기본 모델'], ['haiku', '검수: haiku'], ['sonnet', '검수: sonnet'], ['opus', '검수: opus']]) { const o = el('option', '', b); o.value = a; s.append(o); } s.value = v || ''; s.onchange = () => on(s.value); return s; }
function gateView(g, byhand) {
  const d = el('div', 'gt'); d.append(el('div', g.pass ? 'good' : 'bad', (g.pass ? '✔ ' : '✘ ') + (g.err ? '' : '검수 ') + g.brief + (g.n > 1 ? ' · ' + g.n + '번째' : '') + (byhand ? ' · 내가 받음' : '')));
  if (g.test && !g.test.ok) d.append(el('pre', '', g.test.cmd + '\n' + g.test.out.slice(-3000)));
  for (const i of g.items) if (!i.ok || !byhand) { const r = el('div', 'k', (i.ok ? '✔ ' : '✘ ') + i.want + (i.why ? ' — ' + i.why : '')); if (!i.ok) r.className = 'bad'; d.append(r); }
  for (const p of g.problems) { const r = el('div', p.sev === 'low' ? 'k' : 'bad', '● ' + p.path + (p.line ? ':' + p.line : '') + ' ' + p.title + ' — ' + p.why); d.append(r); }
  return d;
}
async function openGate() { const R = localRoot(); if (R) await openPanel('gc' + R.key, '✔ 검수', '다른 AI 검수 — ' + R.name, gcDraw, { R }); }
function gcDraw(t) {
  const f = el('div', 'ag-f'), w = el('textarea'), c = el('input'), sc = el('select'), r = el('div'), out = el('div'), K = 'gate::' + t.R.path, sv = store.get(K, {}), gm = gateModel(sv.model, () => {});
  w.rows = 4; w.placeholder = '무엇을 맡겼나(하려던 일 · 완료 기준) — 이것과 바뀐 줄을 견줘 봅니다'; w.value = sv.want || ''; c.placeholder = '시험 명령(선택) — npm test · pytest -q · vendor/bin/phpunit'; c.value = store.get('gateCmd::' + t.R.path, '');
  for (const [a, b] of [['work', '커밋 안 한 것'], ['branch', '이 브랜치 전체']]) { const o = el('option', '', b); o.value = a; sc.append(o); } sc.value = sv.scope || 'work';
  const go = pBtn('검수 시작', '새 claude 가 읽기만 하며 봅니다', async () => { store.set(K, { want: w.value, scope: sc.value, model: gm.value }); store.set('gateCmd::' + t.R.path, c.value); try { await x4('gc.start', { root: t.R.key, want: w.value, scope: sc.value, cmd: c.value, model: gm.value }); } catch (e) { toast(e.message); } load(); });
  r.append(sc, c, gm, go); f.append(w, r); t.body.append(f, out);
  const load = async () => {
    let v; try { v = await x4('gc.view', { root: t.R.key }); } catch (e) { toast(e.message); return; } t.gc = v.state; if (cur !== t) return; go.disabled = v.state === 'running'; out.replaceChildren();
    if (!v.state) { out.append(el('div', 'tl-more', '고친 쪽(claude 터미널이든 나든)의 설명은 주지 않고, 적은 일과 바뀐 줄만 새 claude 에게 보입니다. 시험이 실패하면 거기서 멈춰 사용량을 아낍니다')); return; }
    if (v.state === 'running') { out.append(el('div', 'tl-more', '검수 중… ' + v.sec + '초')); return; }
    const b = el('div', 'pn-r'), m = el('div', 'm'); m.append(gateView(v.res)); b.append(el('span', 'tag ' + (v.res.pass ? 'good' : 'bad'), v.res.pass ? '통과' : '걸림'), m); if (v.res.back) b.append(pBtn('claude 에게 되돌리기', '터미널 claude 입력 칸에 걸린 것을 붙입니다', () => toClaude(v.res.back))); out.append(b);
  };
  panelTick(t, 1500, () => { if (t.gc === 'running') load(); }); load();
}
X4('다른 AI 검수 — 다 된 것인지 따로 확인', '시험 명령 + 새 claude(읽기만) · 빠진 것·문제를 되돌리기', openGate);

/* ===== GitLab MR (12-16, 서버 gitlab.py) — 목록 · 떨어진 폴더로 열기 · 실패 로그 ===== */
async function openGitlab() { const R = localRoot(); if (R) await openPanel('gl' + R.key, 'GitLab MR', 'GitLab MR — ' + R.name, glDraw, { R }); }
function glDraw(t) {
  const B = t.body, mine = el('label'), ck = el('input'), stat = el('span', 'k', '읽는 중…'); ck.type = 'checkbox'; ck.checked = store.get('glMine', false); ck.onchange = () => { store.set('glMine', ck.checked); load(); }; mine.append(ck, ' 내 것만');
  const baseK = 'glBase::' + t.R.path, key = pBtn('토큰…', '이 GitLab 서버의 개인 토큰(read_api)', async () => {
    const b = await askText('GitLab 서버 주소 — 원격과 같은 서버여야 합니다', t.v ? t.v.base : 'https://'); if (!b) return;
    const k = await askText('개인 액세스 토큰(read_api 권한이면 됩니다)\n이 PC 에만 감춰서 둡니다 — 비워 두고 확인하면 지웁니다', '', { pw: true }); if (k == null) return;
    try { const v = await x4('gl.key', { base: b, token: k }); store.set(baseK, b.trim()); toast(v.who ? v.who + ' 님으로 이었습니다' : '토큰을 지웠습니다'); load(); } catch (e) { toast(e.message); } });
  t.bar.append(pBtn('↻', '다시 읽기', () => load()), mine, key, stat);
  const load = async () => {
    let v; try { v = t.v = await x4('gl.list', { root: t.R.key, base: store.get(baseK, ''), mine: ck.checked }); } catch (e) { stat.textContent = ''; B.replaceChildren(el('div', 'tl-more', e.message)); return; } if (cur !== t) return;
    stat.textContent = v.base + ' · ' + v.proj; B.replaceChildren(); if (!v.key) { B.append(el('div', 'tl-more', '이 서버의 토큰이 없습니다 — 위 「토큰…」 에서 넣으세요. 읽기(read_api) 권한이면 되고, 합치거나 글을 쓰지 않습니다' + (/^http:/.test(v.base) ? '. 이 서버는 http 라 토큰이 암호화되지 않고 오갑니다' : ''))); return; }
    if (v.err) { B.append(el('div', 'tl-more', v.err)); return; } if (!v.list.length) B.append(el('div', 'tl-more', '열린 MR 이 없습니다'));
    for (const x of v.list) {
      const r = el('div', 'pn-r'), m = el('div', 'm'), box = el('div'), a = el('a', '', '!' + x.no + ' ' + x.title); a.href = x.url; a.target = '_blank'; a.rel = 'noopener'; m.append(a, el('div', 'k', x.who + ' · ' + x.branch + ' → ' + x.to + ' · ' + (x.at ? new Date(x.at).toLocaleString('ko-KR', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false }) : '')), box);
      r.append(el('span', 'tag ' + (x.conflict ? 'bad' : x.draft ? '' : 'good'), x.conflict ? '충돌' : x.draft ? '초안' : '열림'), m);
      r.append(pBtn('검사 보기', 'CI 결과와 실패한 작업의 로그 끝', async e => { const b = e.currentTarget; b.disabled = true; box.replaceChildren(el('div', 'k', '읽는 중…'));
        try { const d = await x4('gl.see', { root: t.R.key, url: x.url, logs: true }); box.replaceChildren(el('div', d.bad.length ? 'bad' : 'k', d.bad.length ? 'CI 실패 — ' + d.bad.map(z => z.name).join(', ') : d.pending ? 'CI 도는 중' : 'CI 실패 없음')); if (d.conflict) box.append(el('div', 'bad', d.base + ' 와 충돌')); for (const [n, l] of d.logs) box.append(el('div', 'k', n), el('pre', '', l)); for (const s of d.said.slice(-5)) box.append(el('div', 'k', s.who + (s.where ? ' · ' + s.where : '') + ' — ' + s.text.slice(0, 300))); if (d.bad.length || d.conflict) box.append(pBtn('claude 에게 맡기기', '터미널 claude 입력 칸에 로그와 함께 붙입니다', () => toClaude(d.text))); } catch (er) { box.replaceChildren(el('div', 'bad', er.message)); } b.disabled = false; }));
      r.append(pBtn('폴더로 열기', '떨어진 작업 폴더(git worktree)에 이 MR 을 받습니다 — 지금 폴더는 그대로, 거기서 「올리기」 하면 이 MR 로 올라갑니다', async e => { const b = e.currentTarget; b.disabled = true; try { toast('MR 을 받아 오는 중…'); const q = await task({ act: 'mr', root: t.R.key, base: v.base, no: x.no, title: '!' + x.no + ' ' + x.title }); dirCache = {}; await loadRoots(); const nr = roots.find(z => under(q.path, z.path) && z.kind === 'task'); if (nr) pickRoot(nr); toast('열었습니다 — ' + q.branch); } catch (er) { toast(er.message); } b.disabled = false; }));
      r.append(pBtn('주소 복사', '메신저 대화의 「PR 지켜보기」 에 붙이면 지켜봅니다', () => navigator.clipboard.writeText(x.url).then(() => toast('복사했습니다 — 메신저 대화 상세의 「PR 지켜보기」 에 붙이세요'), () => {}))); B.append(r);
    }
  };
  load();
}
X4('GitLab MR — 목록 · 폴더로 열기 · 실패 로그', '토큰은 이 PC 에만(읽기 권한)', openGitlab);

/* ===== 골라 커밋 (12-17, 서버 commitpick.py) — 파일마다 · 받은 덩어리만 · 고른 만큼의 크기 안내 ===== */
const cmKeep = {};                                         // 폴더 → {msg, set: {경로: {on, part, sig}}} — 덩어리를 고르러 창을 닫아도 남는다
/* 크기 — 「100줄쯤이 적당, 1000줄은 보통 너무 큼, 200줄도 파일 50개에 퍼지면 너무 큼」 · 파일째 지운 것은 한 줄로 친다(구글 코드 리뷰 안내). 안내만 하고 막지 않는다 */
function cmSize(fs) {                                      // fs: [{git, n, part, gen, usePart}]
  let add = 0, del = 0, read = 0, gen = 0, bin = 0;
  for (const f of fs) {
    const n = f.usePart ? f.part : f.n; if (!n) { bin++; continue; }
    add += n[0]; del += n[1];
    if (f.gen) gen++; else read += f.git === 'D' && !f.usePart ? 1 : n[0] + n[1];
  }
  const big = read > 1000 || (read >= 200 && fs.length - gen >= 50);
  return { add, del, read, gen, bin, level: big ? 2 : read > 100 ? 1 : 0,
    say: !fs.length ? '' : big ? '한 번에 보기엔 너무 큽니다 — 일마다 나눠 커밋하는 게 좋습니다' : read > 100 ? '100줄을 넘었습니다 — 정리와 기능처럼 다른 일이 섞였으면 나눠 담으세요' : '알맞은 크기' };
}
async function openCommit() {
  const R = localRoot(); if (!R) return; if (document.querySelector('.cmBox')) return;
  let v; try { v = await x4('cm.list', { root: R.key }); } catch (e) { toast(e.message); return; }
  if (!v.files.length && !v.busy) { toast('커밋할 바뀐 것이 없습니다'); loadInfo(); return; }
  if (document.querySelector('.cmBox')) return;
  const keep = cmKeep[R.path] = cmKeep[R.path] || { msg: '', set: {} }; if (!keep.msg && v.msg) keep.msg = v.msg;       // 합치는 중이면 git 이 적어 둔 메시지로
  const anyGot = v.files.some(f => f.staged), prev = document.activeElement;
  for (const f of v.files) {                                // 손댄 적 있으면 그대로, 아니면 받은 것이 있을 땐 그것만 · 없으면 모두
    const sig = f.git + f.staged + f.both, k = keep.set[f.path];
    if (k && k.sig === sig) { f.on = k.on; f.usePart = k.part; } else { f.on = !anyGot || f.staged; f.usePart = f.both; }
    if (v.busy) { f.on = true; f.usePart = false; }
  }
  const box = el('div', 'ccBox cmBox'), cb = el('div', 'cb'), hd = el('div', 'hd'), list = el('div', 'cm-l'), bar = el('div', 'cm-b'), ft = el('div', 'cm-b'), ta = el('textarea');
  const x = pBtn('닫기', 'Esc — 적던 메시지와 고른 것은 남습니다', () => close()), size = el('span', 'cm-s'), note = el('div', 'cm-n');
  hd.append(el('b', '', '커밋 — ' + R.name + ' · ⎇ ' + v.branch), x);
  ta.rows = 5; ta.placeholder = '커밋 메시지'; ta.value = keep.msg; ta.spellcheck = false; ta.oninput = () => { keep.msg = ta.value; foot(); };
  const remember = f => { keep.set[f.path] = { on: f.on, part: f.usePart, sig: f.git + f.staged + f.both }; };
  const picked = () => v.files.filter(f => f.on), send = () => picked().map(f => ({ path: f.path, part: !!f.usePart }));
  const close = () => { box.remove(); document.removeEventListener('keydown', esc, true); try { prev && prev.focus && prev.focus(); } catch (e) {} };
  const esc = e => { if (e.key === 'Escape' && !e.isComposing && !document.querySelector('#askBox:not([hidden])')) { e.stopPropagation(); e.preventDefault(); close(); } };
  let busy = false;
  const ok = pBtn('커밋', 'Ctrl+Enter', () => go()), ai = pBtn('AI 가 메시지 쓰기', '고른 것만 claude 에게 보여 주고 메시지를 받습니다', () => write());
  ok.classList.add('ok'); ai.hidden = !hasClaude;
  const foot = () => {
    const p = picked(), s = cmSize(p);
    size.className = 'cm-s' + (s.level === 2 ? ' big' : '');
    size.textContent = p.length + ' / ' + v.files.length + '개 · +' + s.add + ' −' + s.del + '줄' + (s.say ? ' · ' + s.say : '');
    size.title = '기준: 구글 코드 리뷰 안내 — 100줄쯤이 적당, 1000줄은 보통 너무 큼.\n파일째 지운 것은 한 줄로 칩니다.' + (s.gen ? '\n자동으로 만든 파일 ' + s.gen + '개(잠금 파일·vendor 등)는 크기에서 뺐습니다.' : '') + (s.bin ? '\n그림·이진·큰 파일 ' + s.bin + '개는 줄 수를 세지 않았습니다.' : '');
    const dirty = new Set(Object.values(files).filter(f => f.rootPath === R.path && isDirty(f)).map(f => f.path)), un = p.filter(f => dirty.has(f.path) && !f.usePart).length;
    note.textContent = [v.busy ? v.busy + ' 중이라 모두 담아 커밋합니다' : anyGot ? '받은 덩어리가 있어 그것만 골라 두었습니다' : '', un ? '저장 안 한 파일 ' + un + '개는 마지막으로 저장한 내용이 들어갑니다' : ''].filter(Boolean).join(' · ');
    note.hidden = !note.textContent;
    ok.disabled = busy || !ta.value.trim() || !(p.length || v.busy); ai.disabled = busy || !p.length; ok.textContent = p.length ? p.length + '개 커밋' : '커밋';
  };
  const draw = () => {
    list.replaceChildren();
    for (const f of v.files.slice(0, 500)) {
      const r = el('div', 'cm-f' + (f.on ? '' : ' off')), ck = el('input'), p = el('span', 'p'), nn = () => { const n = f.usePart ? f.part : f.n; return n ? '+' + n[0] + ' −' + n[1] : '이진·큼'; }, n = el('span', 'n', nn());
      ck.type = 'checkbox'; ck.checked = f.on; ck.disabled = !!v.busy; ck.setAttribute('aria-label', f.path);
      ck.onchange = () => { f.on = ck.checked; r.classList.toggle('off', !f.on); remember(f); foot(); };
      p.append(el('bdi', '', f.path)); p.title = f.path + '\n누르면 차이를 봅니다(창은 닫히고 고른 것은 남습니다)'; p.onclick = () => { close(); openDiff(f.path, f.git); };
      r.append(ck, el('span', 'g ' + (f.git === '?' ? 'q' : f.git), f.git === '?' ? 'U' : f.git), p);
      if (f.both && !v.busy) {
        const s = el('select'); s.append(new Option('받은 덩어리만', '1'), new Option('파일 전체', '')); s.value = f.usePart ? '1' : '';
        s.onchange = () => { f.usePart = !!s.value; f.on = ck.checked = true; r.classList.remove('off'); n.textContent = nn(); remember(f); foot(); }; r.append(s);
      } else if (f.git === 'M' && !f.staged && !v.busy) r.append(pBtn('덩어리 고르기', '차이를 열어 담을 덩어리만 「받기」(Alt+Y) 한 뒤 다시 커밋을 누르세요', () => { close(); openDiff(f.path, f.git); toast('담을 덩어리에서 「받기」(Alt+Y) → 다시 「커밋」'); }));
      r.append(n); list.append(r);
    }
    if (v.files.length > 500) list.append(el('div', 'cm-f', '… ' + (v.files.length - 500) + '개 더 — 고르기는 모두/없음으로만'));
    foot();
  };
  const all = fn => () => { for (const f of v.files) { f.on = fn(f); if (f.on && f.both) f.usePart = fn !== every; remember(f); } draw(); }, every = () => true;
  if (!v.busy) { bar.append(pBtn('모두', '파일 전체를 모두', all(every)), pBtn('없음', '', all(() => false))); if (anyGot) bar.append(pBtn('받은 것만', '', all(f => f.staged))); }
  bar.append(size);
  const write = async () => {
    busy = true; ai.textContent = 'claude 가 쓰는 중…'; foot(); const was = ta.value;
    try {
      const r = await x4('cm.ai', { root: R.key, files: send() }); let s;
      do { await new Promise(z => setTimeout(z, 700)); s = await get('/api/ide/ai', { id: r.id }); } while (s.state === 'running' && box.isConnected);
      if (box.isConnected) { if (s.state !== 'done' || !s.text) throw new Error('제안을 받지 못했습니다 — ' + (s.err || '빈 답')); if (ta.value === was || confirm('그 사이 적은 메시지를 AI 제안으로 바꿀까요?')) { ta.value = keep.msg = s.text.trim(); ta.focus(); } }
    } catch (e) { toast(e.message); }
    busy = false; ai.textContent = 'AI 가 메시지 쓰기'; foot();
  };
  const go = async () => {
    if (ok.disabled) return; busy = true; foot(); let r;
    try { r = await x4('cm.commit', { root: R.key, message: ta.value, files: send() }); } catch (e) { busy = false; foot(); alert(e.message); return; }
    delete cmKeep[R.path]; close(); if (r.warn) alert(r.warn);
    toast('커밋했습니다 — ' + r.commit + (r.left ? ' · 남은 파일 ' + r.left + '개' : '')); fireEvent('commit', R.key, '');
    for (const t of tabs.filter(t => t.kind === 'diff' && t.root === R.key && t.orig)) {   // 열린 차이의 왼쪽을 새 커밋으로 — 옛 글에 대고 「받기」 하면 방금 커밋한 것이 되돌아간다
      try { const b = await get('/api/ide/base', { root: t.root, path: t.path }); t.orig.setValue(b.text || ''); t.base.staged = !!b.staged; t.isNew = !!b.new; } catch (e) {}
    }
    if (cur && cur.kind === 'diff') { hkIdx = 0; info(); hunkDraw(); }
    dirCache = {}; drawTree(); if (sidePane === 'chg') loadChanges(); loadInfo();
  };
  ta.onkeydown = e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && !e.isComposing) { e.preventDefault(); go(); } };
  ft.append(el('span', 'grow'), ai, ok); cb.append(hd, bar, list, note, ta, ft); box.append(cb); document.body.append(box);
  box.onmousedown = e => { if (e.target === box) close(); }; document.addEventListener('keydown', esc, true);
  draw(); ta.focus();
}
X4('커밋 — 파일·덩어리 골라 담기', '고른 만큼의 줄 수와 크기 안내', openCommit);

/* ===== 3차(12-19) IDE 수준 — 3단 병합 · .http 데이터 반복 (서버 ideplus.py) ===== */
(function () {
  const st = document.createElement('style');
  st.textContent = '.mg-grid{display:grid;grid-template-columns:1fr 1.15fr 1fr;gap:4px;flex:1;min-height:0;padding:0 4px 4px}.mg-col{display:flex;flex-direction:column;min-width:0;min-height:0;border:1px solid var(--line)}' +
    '.mg-col>b{font:600 12px var(--sans);padding:3px 8px;background:var(--face);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.mg-ed{flex:1;min-height:0}.mg-body{display:flex;flex-direction:column;overflow:hidden!important;padding:0}' +
    '.hr-tb{border-collapse:collapse;font:12px var(--mono);margin:6px 12px}.hr-tb td,.hr-tb th{border:1px solid var(--line);padding:2px 6px;white-space:nowrap;max-width:240px;overflow:hidden;text-overflow:ellipsis}.hr-tb th{background:var(--face);font-family:var(--sans)}' +
    '.hr-tb td.ok{color:var(--gadd)}.hr-tb td.bad{color:#b3412f;font-weight:600}.hr-tb td[data-k]{cursor:pointer}.hr-tb td.on{outline:2px solid var(--accent,#a86f13)}.hr-det{margin:6px 12px;font:12px/1.5 var(--mono);white-space:pre-wrap;word-break:break-all}';
  document.head.append(st);
})();

/* 3단 병합 — PhpStorm 「Merge Revisions」·VS Code 병합 편집기처럼 왼쪽 내 것 · 가운데 결과(그 파일 그대로, 고치면 바로 그 파일) · 오른쪽 들어온 것.
   충돌마다 가운데 위 「내 것 받기 · 들어온 것 받기 · 둘 다 · 기준으로」, 위 막대의 ✨ 는 한쪽만 바뀐 충돌을 한 번에 푼다(기준이 있어야).
   충돌 표시가 하나라도 남으면 「저장하고 해결 표시」 가 막히고, 커밋도 서버가 막는다(ideplus.marked) */
async function mergeOpen(R, path) {
  if (!R || R.kind === 'remote') { toast('이 PC 의 작업 폴더에서만 됩니다'); return; }
  let v; try { v = await x4('mg.load', { root: R.key, path }); } catch (e) { toast(e.message); return; }
  if (v.pick) { await openPanel('merge:' + R.path + '::' + path, '⇶ ' + path.split('/').pop(), '충돌 — ' + path, mgPick, { R, path, v }); return; }
  const g = await loadFile(R, path, true); if (!g || !g.model) { toast('파일을 열지 못했습니다'); return; }
  await openPanel('merge:' + R.path + '::' + path, '⇶ ' + path.split('/').pop(), '3단 병합 — ' + path, mgDraw, { R, path, v, g });
}
function mergeFromModel(m) { const f = fileOfModel(m), R = f && rootOf(f); if (R) mergeOpen(R, f.path); else toast('작업 폴더의 파일에서 쓸 수 있습니다'); }
async function mergeList() {
  const R = localRoot(); if (!R) return;
  let v; try { v = await x4('mg.list', { root: R.key }); } catch (e) { toast(e.message); return; }
  if (!v.files.length) { toast('충돌이 남은 파일이 없습니다'); return; }
  if (v.files.length === 1) return mergeOpen(R, v.files[0]);
  const i = await phPick('충돌 파일 ' + v.files.length + '개 — 고르면 3단 병합', v.files.map(p => ({ label: p.split('/').pop(), sub: p, p }))); if (i) mergeOpen(R, i.p);
}
function mgPick(t) {                                                            // 12-23 한쪽이 지웠거나 이진 파일 — 줄로는 못 합치니 한쪽을 고른다
  const { v, R } = t, gone = v.gone, L = v.labels;
  const take = side => async () => {
    try { await post('/api/ide/git', { root: R.key, act: 'take', path: t.path, side }); } catch (e) { toast(e.message); return; }
    const f = files[fid(R.path, t.path)]; if (f) { if (gone === side) { for (const x of tabs.filter(x => x.id === fid(R.path, t.path))) { f.saved = f.model ? f.model.getAlternativeVersionId() : 0; close(x); } } else await refreshQuiet(f); }
    close(t); await mgNext(R);
  };
  const say = gone ? (gone === 'ours' ? L.ours + ' 쪽은 이 파일을 지웠고, ' + L.theirs + ' 쪽은 고쳤습니다.' : L.theirs + ' 쪽은 이 파일을 지웠고, ' + L.ours + ' 쪽은 고쳤습니다.') : '글이 아닌 파일이라 줄로 합칠 수 없습니다. 어느 쪽 파일을 쓸지 고르세요.';
  const box = el('div'); box.style.cssText = 'padding:16px;display:grid;gap:12px;justify-items:start'; box.append(el('b', '', t.path), el('div', '', say));
  const row = el('div', 'frow'); row.append(...(gone ? [pBtn('고친 파일 남기기', '', take(gone === 'ours' ? 'theirs' : 'ours')), pBtn('지우기로', '', take(gone))] : [pBtn('내 것 쓰기 — ' + L.ours, '', take('ours')), pBtn('들어온 것 쓰기 — ' + L.theirs, '', take('theirs'))])); box.append(row); t.body.append(box);
}
async function mgNext(R) {                                                      // 하나 풀고 난 뒤 — 남은 충돌을 열거나 다음 할 일을 알려 준다
  dirCache = {}; drawTree(); if (sidePane === 'chg') loadChanges(); await loadInfo();
  let left = []; try { left = (await x4('mg.list', { root: R.key })).files; } catch (e) {}
  if (left.length) { toast('풀었습니다 — 남은 충돌 파일 ' + left.length + '개'); await mergeOpen(R, left[0]); return true; }
  const b = (info4[R.key] || {}).busy; toast('충돌을 다 풀었습니다 — ' + (!b ? '바뀐 것을 확인하고 커밋하세요' : b.kind === 'merge' ? '위 「합치기 이어 하기」 로 커밋하면 끝납니다' : '위 「' + b.name + ' 이어 하기」 를 누르세요')); return false;
}
function mgFind(lines, part) {                                                // 그 판 안에서 이 덩어리 줄들이 처음 나오는 곳(1부터) — 못 찾으면 0
  if (!part.length) return 0;
  outer: for (let i = 0; i + part.length <= lines.length; i++) { for (let j = 0; j < part.length; j++) if (lines[i + j] !== part[j]) continue outer; return i + 1; }
  return 0;
}
function mgDraw(t) {
  (t.eds || []).forEach(e => e.dispose()); (t.mods || []).forEach(m => m.dispose()); (t.subs || []).forEach(s => s.dispose()); t.eds = []; t.mods = []; t.subs = [];
  const { v, g } = t, m = g.model, lang = m.getLanguageId(), idx = { n: 0 };
  t.body.className = 'pn-body mg-body';
  const stat = el('span', 'k', ''), save = pBtn('저장하고 해결 표시', '충돌 표시가 하나도 없어야 됩니다 — 저장한 뒤 git 에 해결로 표시(git add)', () => mgSave(t));
  const go = d => { const cs = conflicts(m); if (!cs.length) return; idx.n = (idx.n + d + cs.length) % cs.length; mgReveal(t, cs[idx.n]); };
  const all = how => { const cs = conflicts(m); if (!cs.length) return; if (!confirm('남은 충돌 ' + cs.length + '개를 모두 「' + (how === 'ours' ? v.labels.ours : v.labels.theirs) + '」 로 할까요? (Ctrl+Z 로 되돌릴 수 있음)')) return; for (const c of cs.reverse()) conflictPick(m, c.a, how); };
  const magic = () => {                                                       // 한쪽만 바뀐 충돌 — 기준과 같은 쪽을 버리고 바뀐 쪽을 받는다(양쪽이 같으면 그것)
    const cs = conflicts(m).filter(c => c.base); if (!cs.length) { toast(conflicts(m).length ? '기준이 안 보이는 모양입니다 — 「기준까지 보기」 를 먼저 누르세요' : '남은 충돌이 없습니다'); return; }
    const L = m.getLinesContent(); let n = 0;
    for (const c of cs.reverse()) {
      const o = L.slice(c.a, c.base - 1).join('\n'), b = L.slice(c.base, c.mid - 1).join('\n'), th = L.slice(c.mid, c.b - 1).join('\n');
      const how = o === th ? 'ours' : o === b ? 'theirs' : th === b ? 'ours' : ''; if (how) { conflictPick(m, c.a, how); n++; }
    }
    toast(n ? '한쪽만 바뀐 충돌 ' + n + '개를 풀었습니다 — 남은 것은 둘 다 바뀐 곳' : '둘 다 바뀐 충돌만 남아 있습니다 — 직접 골라 주세요');
  };
  const diff3 = () => {
    const cs = conflicts(m); if (!cs.length) { toast('남은 충돌이 없습니다'); return; }
    if (cs.some(c => c.base)) { toast('이미 기준이 보입니다'); return; }
    if (v.base == null) { toast('기준 판이 없습니다(양쪽에서 새로 만든 파일)'); return; }
    if (!confirm('충돌 부분을 「내 것 | 기준 | 들어온 것」 세 칸 모양으로 다시 만듭니다. 이 파일에서 이미 고친 것은 사라집니다(Ctrl+Z 로 되돌릴 수 있음). 할까요?')) return;
    rfApply(m, v.diff3.replace(/\r\n/g, '\n'));
  };
  t.bar.append(el('b', '', '3단 병합'), pBtn('◀ 이전', '이전 충돌', () => go(-1)), pBtn('다음 ▶', '다음 충돌', () => go(1)), pBtn('✨ 한쪽만 바뀐 것 풀기', 'PhpStorm 「Resolve simple conflicts」 처럼 — 기준과 견줘 한쪽만 바뀐 충돌을 바뀐 쪽으로', magic),
    pBtn('기준까지 보기', '충돌 칸에 공통 조상(기준) 줄을 넣어 보여 줍니다(git merge-file --diff3)', diff3), pBtn('남은 것 모두 내 것', '', () => all('ours')), pBtn('모두 들어온 것', '', () => all('theirs')), save, stat);
  const grid = el('div', 'mg-grid'), col = (title, tip) => { const c = el('div', 'mg-col'), h = el('b', '', title), d = el('div', 'mg-ed'); h.title = tip || title; c.append(h, d); grid.append(c); return d; };
  const dl = col('◀ ' + v.labels.ours, '내 쪽 판(git :2) — 읽기만'), dc = col('결과 — ' + t.path + ' (여기를 고칩니다)'), dr = col(v.labels.theirs + ' ▶', '들어온 판(git :3) — 읽기만');
  t.body.append(grid);
  const opt = { automaticLayout: true, minimap: { enabled: false }, scrollBeyondLastLine: false, fontSize: +edSet.fontSize || 13, fontFamily: edSet.fontFamily || ED_DEF.fontFamily, glyphMargin: false };
  const ml = monaco.editor.createModel(v.ours, lang), mr = monaco.editor.createModel(v.theirs, lang); t.mods.push(ml, mr);
  const el1 = monaco.editor.create(dl, Object.assign({ model: ml, readOnly: true }, opt)), ec = monaco.editor.create(dc, Object.assign({ model: m }, opt)), er = monaco.editor.create(dr, Object.assign({ model: mr, readOnly: true }, opt));
  t.eds.push(el1, ec, er); t.ec = ec; t.el = el1; t.er = er;
  let dsL = [], dsR = [], tm = 0;
  const paint = () => {
    const cs = conflicts(m), L = m.getLinesContent(), oL = ml.getLinesContent(), tL = mr.getLinesContent(), a = [], b = [];
    t.where = cs.map(c => { const o = L.slice(c.a, (c.base || c.mid) - 1), th = L.slice(c.mid, c.b - 1), lo = mgFind(oL, o), lt = mgFind(tL, th);
      if (lo) a.push({ range: new monaco.Range(lo, 1, lo + o.length - 1, 1), options: { isWholeLine: true, className: 'cf-ours', overviewRuler: { color: '#5a9', position: 4 } } });
      if (lt) b.push({ range: new monaco.Range(lt, 1, lt + th.length - 1, 1), options: { isWholeLine: true, className: 'cf-theirs', overviewRuler: { color: '#58c', position: 4 } } });
      return { a: c.a, lo: lo || 0, lt: lt || 0 }; });
    dsL = ml.deltaDecorations(dsL, a); dsR = mr.deltaDecorations(dsR, b);
    const n = cs.length; stat.textContent = n ? '남은 충돌 ' + n + '개' : '충돌을 다 풀었습니다 — 저장하고 해결 표시'; stat.className = n ? 'k pr-stale' : 'k';
    save.disabled = n > 0; save.title = n ? '충돌 표시가 ' + n + '개 남아 막혔습니다' : '저장한 뒤 git 에 해결로 표시(git add)';
  };
  t.subs.push(m.onDidChangeContent(() => { clearTimeout(tm); tm = setTimeout(paint, 250); }));
  t.subs.push(ec.onDidChangeCursorPosition(e => { const w = (t.where || []).filter(x => x.a <= e.position.lineNumber).pop(); if (w) { if (w.lo) el1.revealLineInCenterIfOutsideViewport(w.lo); if (w.lt) er.revealLineInCenterIfOutsideViewport(w.lt); } }));
  paint();
  const cs = conflicts(m); if (cs.length) setTimeout(() => mgReveal(t, cs[0]), 50);
}
function mgReveal(t, c) {
  t.ec.revealLineInCenter(c.a); t.ec.setPosition({ lineNumber: c.a, column: 1 }); t.ec.focus();
  const w = (t.where || []).find(x => x.a === c.a); if (w) { if (w.lo) t.el.revealLineInCenter(w.lo); if (w.lt) t.er.revealLineInCenter(w.lt); }
}
async function mgSave(t) {
  const { g, R } = t; if (conflicts(g.model).length) { toast('충돌 표시가 남아 있습니다'); return; }
  g.hadConflict = false;                                                      // 저장 뒤 묻는 창(conflictSaved) 대신 바로 표시
  await save(g, true, true); if (isDirty(g)) return;
  try { await post('/api/ide/git', { root: R.key, act: 'resolve', path: g.path }); } catch (e) { toast(e.message); return; }
  close(t); await mgNext(R);
}
X4('받기 — git pull', '올려진 새 커밋을 받아 합칩니다', () => root && gitPull()); X4('다른 브랜치 합치기(merge)', '', () => gitWith('merge')); X4('다른 브랜치 위로 옮기기(rebase)', '', () => gitWith('rebase'));
X4('합치기·리베이스 이어 하기', '충돌을 다 푼 뒤', () => root && mergeGo()); X4('합치기·리베이스 그만두기', '하기 전으로 되돌립니다', () => root && mergeAbort());
X4('디버그 — 인자', '프로그램에 줄 인자(파일마다)', () => dbgArgs()); X4('디버그 — 커서까지 실행', 'Alt+F9', () => dbgRunTo()); X4('디버그 — 다시 시작', 'Ctrl+Shift+F5', () => dbgRestart());
/* 12-23 시험 함수·클래스 위 「▶ 시험 · 디버그」 — 파이썬(unittest·pytest)·PHPUnit */
ON_LOAD.push((() => { let did = false; return () => {
  if (did || typeof monaco === 'undefined') return; did = true;
  const at = fn => (_a, uri, line) => { const m = monaco.editor.getModel(monaco.Uri.parse(uri)), f = m && fileOfModel(m), R = f && rootOf(f); if (R) fn(f, m, line, R); };
  monaco.editor.registerCommand('dnc.testAt', at((f, m, line, R) => testRunAt(f.path, m, line, R)));
  monaco.editor.registerCommand('dnc.testDbg', at(async (f, m, line, R) => { const t = await testOpt(R, f.path, m, line); if (t) dbgStart(f.path, R, { test: t }); }));
  for (const lang of ['python', 'php']) monaco.languages.registerCodeLensProvider(lang, { provideCodeLenses(m) {
    const f = fileOfModel(m), k = f && isTestFile(f.path), L = [];
    if (k && rootOf(f) && rootOf(f).kind !== 'remote') m.getLinesContent().forEach((s, i) => {
      const fn = k === 'py' ? /^\s*(?:async\s+)?def\s+test/.test(s) : /^\s*(?:(?:final|public|static)\s+)*function\s+\w+/.test(s), cl = /^\s*(?:final\s+)?class\s+\w/.test(s); if (!fn && !cl) return;
      const a = testAt(m, i + 1, k); if (!a || (fn && !a.name)) return;
      const r = new monaco.Range(i + 1, 1, i + 1, 1), arg = [m.uri.toString(), i + 1]; L.push({ range: r, command: { id: 'dnc.testAt', title: cl ? '▶ 이 클래스 모두' : '▶ 시험', arguments: arg } }, { range: r, command: { id: 'dnc.testDbg', title: '디버그', arguments: arg } });
    });
    return { lenses: L, dispose() {} };
  } });
}; })());
X4('3단 병합 — 충돌 파일 풀기', '내 것 · 결과 · 들어온 것 세 칸 · 덩어리마다 받기 · 한쪽만 바뀐 것 자동', mergeList);

/* .http 데이터로 반복 — Postman Collection Runner 의 data file 처럼. CSV 첫 줄(또는 JSON 객체 키)이 {{변수}} 이름, 한 줄마다 파일의 요청을 위에서부터 다 보낸다.
   데이터 값은 환경보다 먼저(Postman 과 같은 차례). 파일에 「# @data 경로」 를 적어 두면 그것을 기본으로. 결과는 표 — 줄(반복) × 요청 */
async function httpRunData(m0) {
  const m = m0 || (editor && editor.getModel()); if (!m || !isHttp(m)) { toast('.http 파일에서 쓸 수 있습니다'); return; }
  const f = fileOfModel(m), R = f && rootOf(f); if (!R || R.kind === 'remote') { toast('이 PC 작업 폴더의 저장된 .http 파일에서 됩니다'); return; }
  const { blocks } = httpBlocks(m); if (!blocks.length) { toast('보낼 요청이 없습니다'); return; }
  const dir = /^\s*(?:#|\/\/)\s*@data\s+(\S+)/m.exec(m.getValue()), here = f.path.split('/').slice(0, -1);
  const rel = p => { const ps = here.slice(); for (const x of p.replace(/\\/g, '/').split('/')) { if (x === '..') ps.pop(); else if (x && x !== '.') ps.push(x); } return ps.join('/'); };
  const key = 'httpData::' + f.rootPath + '::' + f.path, def = dir ? rel(dir[1]) : store.get(key, '');
  const p = await askText('데이터 파일 — CSV(첫 줄 = 변수 이름) 또는 JSON 배열 [{"이름": 값}, …]\n작업 폴더 기준 경로 · .http 에 「# @data 경로」 를 적어 두면 그것이 기본', def); if (!p || !p.trim()) return;
  let d; try { d = await x4('hr.data', { root: R.key, path: p.trim() }); } catch (e) { toast(e.message); return; }
  if (!d.rows.length) { toast('데이터 줄이 없습니다'); return; }
  store.set(key, p.trim());
  const ex = tabs.find(x => x.id === 'pn::hrun:' + f.rootPath + '::' + f.path); if (ex && ex.busy) { toast('이 파일의 반복이 아직 돌고 있습니다 — 멈추고 다시'); return show(ex); }
  const t = await openPanel('hrun:' + f.rootPath + '::' + f.path, '▶▶ 반복 ' + f.path.split('/').pop(), '데이터로 반복 — ' + f.path + ' × ' + p.trim(), hrDraw, { m, R, f, data: d, dpath: p.trim(), res: [], blocks, stop: false, delay: store.get('httpDelay', 0), sel: null });
  hrRun(t);
}
async function hrRun(t) {
  if (!t || t.busy) return;
  const { m, data } = t, { vars, blocks } = httpBlocks(m); t.blocks = blocks; t.res = []; t.busy = true; t.stop = false; t.t0 = Date.now(); hrPaint(t);
  for (let i = 0; i < data.rows.length && !t.stop; i++) {
    const row = data.rows[i], out = [];
    t.res.push(out);
    for (const b of blocks) {
      if (t.stop) break;
      const c = { name: b.name || '', line: b.start };
      try {
        const rq = await httpPrepare(m, b, vars, row); c.rq = rq; if (rq.bodyFile) await httpBodyFile(m, rq);
        if (rq.ws) throw new Error('WebSocket 요청은 반복에서 뺍니다');
        const r = await post('/api/ide/http', rq); c.r = r;
        const a = await httpAfter2(m, b, r, rq); c.a = a;
        c.ok = a.checks.length ? a.checks.every(x => x.ok) : r.status < 400 && !(rq.gql != null && a.json && a.json.errors);
      } catch (e) { c.err = e.message; c.ok = false; }
      out.push(c); if (cur === t) hrPaint(t);
      if (t.delay > 0) await new Promise(ok => setTimeout(ok, t.delay));
    }
  }
  t.busy = false; t.sec = ((Date.now() - t.t0) / 1000).toFixed(1); if (cur === t) hrPaint(t);
  const all = t.res.flat(), bad = all.filter(c => !c.ok).length;
  toast(t.stop ? '멈췄습니다' : bad ? '반복 ' + t.res.length + '번 · 요청 ' + all.length + '개 중 실패 ' + bad : '반복 ' + t.res.length + '번 · 요청 ' + all.length + '개 모두 통과');
}
function hrDraw(t) {
  const dl = el('input'); dl.type = 'number'; dl.min = 0; dl.max = 60000; dl.value = t.delay; dl.title = '요청 사이 쉼(ms) — 받는 쪽 한도(429)를 피할 때'; dl.style.width = '70px'; dl.onchange = () => { t.delay = Math.max(0, +dl.value || 0); store.set('httpDelay', t.delay); };
  const only = el('label'), ck = el('input'); ck.type = 'checkbox'; ck.checked = !!t.onlyBad; ck.onchange = () => { t.onlyBad = ck.checked; hrPaint(t); }; only.append(ck, ' 실패한 줄만');
  t.stat = el('span', 'k', '');
  t.bar.append(el('b', '', '데이터로 반복'), pBtn('▶ 다시', '처음부터 다시', () => hrRun(t)), pBtn('■ 멈추기', '', () => { t.stop = true; }), el('span', 'k', '쉼'), dl, el('span', 'k', 'ms'), only,
    pBtn('결과 CSV 복사', '줄마다 요청별 상태·ms·통과', () => hrCsv(t)), pBtn('데이터 파일 열기', t.dpath, () => openFile(t.dpath, false, 1, t.R)), t.stat);
  t.box = el('div'); t.det = el('div', 'hr-det'); t.body.append(t.box, t.det);
  hrPaint(t);
}
function hrPaint(t) {
  if (!t.box) return;
  const all = t.res.flat(), bad = all.filter(c => !c.ok).length, ms = all.filter(c => c.r).map(c => c.r.ms);
  t.stat.textContent = (t.busy ? '도는 중 ' + t.res.length + '/' + t.data.rows.length + ' · ' : '') + '반복 ' + t.res.length + '번 · 요청 ' + all.length + ' · 통과 ' + (all.length - bad) + ' · 실패 ' + bad +
    (ms.length ? ' · 평균 ' + Math.round(ms.reduce((a, b) => a + b, 0) / ms.length) + 'ms' : '') + (t.sec && !t.busy ? ' · ' + t.sec + '초' : '') + (t.data.cut ? ' · 데이터 ' + t.data.n + '줄 중 앞 1000줄만' : '');
  const tb = el('table', 'hr-tb'), hd = el('tr'), cols = t.data.cols.slice(0, 4);
  hd.append(el('th', '', '#'), ...cols.map(c => el('th', '', c)), ...t.blocks.map((b, j) => { const h = el('th', '', (j + 1) + '. ' + (b.name || '요청')); h.title = b.start + '줄'; return h; }));
  tb.append(hd);
  t.res.forEach((out, i) => {
    if (t.onlyBad && out.every(c => c.ok)) return;
    const tr = el('tr'), row = t.data.rows[i];
    tr.append(el('td', '', String(i + 1)), ...cols.map(c => { const d = el('td', '', row[c] == null ? '' : String(row[c])); d.title = d.textContent; return d; }));
    out.forEach((c, j) => {
      const d = el('td', c.ok ? 'ok' : 'bad', c.err ? '✘ 오류' : (c.ok ? '✔ ' : '✘ ') + c.r.status + ' · ' + c.r.ms + 'ms'); d.dataset.k = i + ':' + j;
      if (t.sel === d.dataset.k) d.classList.add('on');
      d.onclick = () => { t.sel = d.dataset.k; hrPaint(t); };
      tr.append(d);
    });
    tb.append(tr);
  });
  t.box.replaceChildren(tb);
  t.det.replaceChildren();
  if (t.sel) {
    const [i, j] = t.sel.split(':').map(Number), c = (t.res[i] || [])[j]; if (!c) return;
    const L = ['#' + (i + 1) + ' · ' + (j + 1) + '. ' + (c.name || '요청') + ' (' + c.line + '줄)', '데이터: ' + JSON.stringify(t.data.rows[i])];
    if (c.err) L.push('오류: ' + c.err);
    if (c.rq) L.push(c.rq.method + ' ' + c.rq.url);
    if (c.r) L.push('HTTP ' + c.r.status + ' ' + c.r.reason + ' · ' + c.r.ms + 'ms · ' + httpSize(c.r.size));
    if (c.a) { for (const x of c.a.checks) L.push((x.ok ? '✔ ' : '✘ ') + x.expr + (x.ok ? '' : '   ← 실제 ' + x.got)); if (c.a.set.length) L.push('받아 둠: ' + c.a.set.join(', ')); for (const x of c.a.logs || []) L.push('log: ' + x); }
    if (c.r) L.push('', c.r.binary ? '(글이 아닌 응답 — ' + c.r.type + ')' : c.r.body.length > 4000 ? c.r.body.slice(0, 4000) + '…' : c.r.body);
    t.det.textContent = L.join('\n');
  }
}
function hrCsv(t) {
  const q = v => /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v, head = ['#'].concat(t.data.cols, t.blocks.flatMap((b, j) => [(j + 1) + '.' + (b.name || '요청') + ' 상태', 'ms', '통과']));
  const rows = t.res.map((out, i) => [String(i + 1)].concat(t.data.cols.map(c => String(t.data.rows[i][c] == null ? '' : t.data.rows[i][c])), out.flatMap(c => [c.r ? String(c.r.status) : '오류', c.r ? String(c.r.ms) : '', c.ok ? 'Y' : 'N'])));
  navigator.clipboard.writeText([head].concat(rows).map(r => r.map(q).join(',')).join('\r\n')).then(() => toast('CSV 로 복사했습니다 — 엑셀에 붙여 넣기'), () => toast('복사하지 못했습니다'));
}
/* 12-23 보낸 요청 — Postman 의 History 처럼. 이 PC(localStorage)에 요청 글을 {{변수}} 그대로 두고(환경 값·받은 토큰은 안 남긴다 — .http 에 바로 적은 값은 그 글대로 남는다), 받은 응답은 이 창이 떠 있는 동안만 들고 있다 */
const HH_MAX = 100, HH_RAW = 8000, HH_KEEP = 30, hhBody = new Map();
function httpRec(m, b, vars, rq, x) {
  const f = fileOfModel(m); if (!f) return;
  const raw = m.getLinesContent().slice(b.head - 1, b.end).join('\n').replace(/^###.*\n/, '').trim(), used = {};
  const dig = s => { for (const q of s.matchAll(/\{\{\s*([\w.-]+)\s*\}\}/g)) if (q[1] in vars && !(q[1] in used)) { used[q[1]] = vars[q[1]]; dig(vars[q[1]]); } }; dig(raw);
  const h = { id: Date.now().toString(36) + Math.random().toString(36).slice(2, 6), t: Date.now(), root: f.rootPath, path: f.path, name: b.name || '', m: rq.method, line: m.getLineContent(b.start).trim().replace(/^[A-Z]+\s+(?=\S)/, '').replace(/\s+HTTP\/[\d.]+$/i, ''),
    raw: raw.length > HH_RAW ? null : raw, vars: used, st: x.r ? x.r.status : 0, ms: x.r ? x.r.ms : 0, size: x.r ? x.r.size : 0, err: x.err ? String(x.err).slice(0, 200) : '' };
  store.set('httpHist', [h].concat(store.get('httpHist', [])).slice(0, HH_MAX));
  hhBody.set(h.id, x.text || ''); while (hhBody.size > HH_KEEP) hhBody.delete(hhBody.keys().next().value);
}
const hhWhen = t => { const d = new Date(t), n = new Date(), p = v => String(v).padStart(2, '0'), hm = p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds()); return d.toDateString() === n.toDateString() ? hm : p(d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' + hm; };
const hhStat = h => h.err ? '못 보냄' : h.st + ' · ' + h.ms + 'ms';
const hhText = h => Object.entries(h.vars || {}).map(([k, v]) => '@' + k + ' = ' + v + '\n').join('') + h.raw + '\n';
const hhPut = f => store.set('httpHist', f(store.get('httpHist', [])).slice(0, HH_MAX));
function hhDrop(ids) {                                       // 지우기 — 되돌리면 제자리로(그 사이 보낸 것은 그대로)
  const was = store.get('httpHist', []), gone = was.filter(h => ids.includes(h.id)); if (!gone.length) return;
  hhPut(v => v.filter(h => !ids.includes(h.id)));
  const t = tabs.find(x => x.id === 'pn::hhist'); if (t && ids.includes(t.h.id)) close(t);
  toastUndo(gone.length > 1 ? '보낸 요청 ' + gone.length + '개를 지웠습니다' : '지웠습니다 — ' + gone[0].m + ' ' + gone[0].line, async () => { hhPut(v => v.concat(gone).sort((a, b) => b.t - a.t)); await qoRe(gone[0].id); });
}
async function hhSend(h) {
  const R = roots.find(r => r.path === h.root); if (!R) { toast('그 작업 폴더가 지금 목록에 없습니다'); return; }
  if (h.raw == null) { toast('요청이 길어 글을 남기지 않았습니다 — ' + h.path + ' 에서 보내세요'); return; }
  await loadMonaco(); const m = monaco.editor.createModel((h.name ? '### ' + h.name + '\n' : '') + hhText(h), 'plaintext'); httpCtx.set(m, { root: R.key, rootPath: R.path, path: h.path });
  try { await httpSend(m, httpBlocks(m).blocks[0].start); } finally { m.dispose(); }
}
function hhInsert(h) {
  const m = editor && cur && cur.kind === 'file' && editor.getModel(), txt = '### ' + (h.name || '보낸 요청 ' + hhWhen(h.t)) + '\n' + h.raw + '\n';
  if (!m || !isHttp(m)) { navigator.clipboard.writeText(txt).then(() => toast('.http 파일이 열려 있지 않아 복사해 두었습니다'), () => toast('복사하지 못했습니다')); return; }
  const n = m.getLineCount(), c = m.getLineMaxColumn(n); editor.executeEdits('hhist', [{ range: new monaco.Range(n, c, n, c), text: (m.getValue().trim() ? '\n\n' : '') + txt }]);
  editor.revealLine(m.getLineCount()); toast('파일 끝에 넣었습니다' + (Object.keys(h.vars || {}).length && m.getValue().search(/^@/m) < 0 ? ' — @변수 는 원래 파일에 있습니다' : ''));
}
const hhCopy = h => navigator.clipboard.writeText(hhText(h)).then(() => toast('요청 글을 복사했습니다'), () => toast('복사하지 못했습니다'));
const hhOpen = h => openPanel('hhist', '보낸 요청', '보낸 요청 — ' + h.m + ' ' + h.line, hhDraw, { h });
function hhDraw(t) {
  const h = t.h, R = roots.find(r => r.path === h.root), has = h.raw != null, pre = s => { const p = el('pre', 'hr-det', s); p.tabIndex = 0; return p; }, hd = s => { const x = el('h4', '', s); x.style.margin = '12px 12px 0'; return x; };
  t.bar.append(el('b', '', hhWhen(h.t) + ' · ' + hhStat(h)), ...(has ? [pBtn('▶ 다시 보내기', '지금 고른 환경 값으로 — 응답은 「⇠ 응답」 탭에', () => hhSend(h)), pBtn('글 복사', '', () => hhCopy(h))] : []), ...(R ? [pBtn('원래 파일', h.path, () => openFile(h.path, false, 1, R))] : []),
    pBtn('목록', '', () => quickOpen('hhist')), pBtn('지우기', '', () => hhDrop([h.id])));
  t.body.append(hd('요청'), pre(has ? hhText(h) : '(요청이 ' + HH_RAW + '자를 넘어 글을 남기지 않았습니다 — ' + h.path + ')'), hd('받은 응답'), pre(h.err ? '못 보냄: ' + h.err : hhBody.get(h.id) || '(응답은 남아 있지 않습니다 — 창을 새로 열면 비웁니다)'));
}
function httpHistItems(q) {
  const all = store.get('httpHist', []);
  const out = all.filter(h => qoHit(q, h.m, h.line, h.name, h.path, String(h.st))).map(h => ({ label: h.m + ' ' + h.line, sub: ' ' + hhStat(h) + (h.name ? ' · ' + h.name : ''), note: hhWhen(h.t) + ' · ' + h.path.split('/').pop(), tip: h.path + (h.err ? ' · ' + h.err : ''), run: () => hhOpen(h),
    acts: { id: h.id, runLabel: '보기', del: async () => hhDrop([h.id]), more: h.raw == null ? [] : [['다시 보내기', () => { qoClose(); hhSend(h); }], ['.http 파일 끝에 넣기', () => { qoClose(); hhInsert(h); }], ['글 복사', () => hhCopy(h)]] } }));
  if (all.length > 1 && !q) out.push({ label: '모두 지우기', sub: ' ' + all.length + '개', run: () => hhDrop(all.map(h => h.id)) });
  return out;
}
X4('.http — 보낸 요청', '최근 100개 · 다시 보내기 · .http 에 넣기 · 지우기', () => quickOpen('hhist'));
X4('.http — 쿠키 비우기', '이 작업 폴더의 .http 요청이 받아 둔 쿠키(로그인)를 지웁니다', async () => { const R = root; if (!R) return; try { const v = await post('/api/ide/http', { act: 'nocookies', root: R.key }); toast('쿠키 ' + v.n + '개를 비웠습니다'); } catch (e) { toast(e.message); } });
X4('.http — 데이터 파일로 반복 실행(CSV·JSON)', 'Postman Collection Runner 처럼 줄마다 모든 요청 · 결과 표', () => httpRunData());
