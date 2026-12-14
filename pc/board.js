/* 🖍 화이트보드(12-15, Excalidraw 에서 기능만 — 코드는 직접). 노트 안 ```board 블록(JSON 한 줄)으로 저장한다.
   Board.render(data) → SVG 요소(보기용, 글은 textContent 로만 — 노트 글이 화면을 못 건드리게)
   Board.edit(data, {onSave(data), onCancel()}) → 화면 가득 편집 창
   도구: 고르기 V · 펜 P · 네모 R · 동그라미 O · 화살표 A · 글자 T · 지우개 E · 색 1~5 · 굵기 [ ] · Ctrl+Z/Ctrl+Y · Delete · Ctrl+S 저장 · Esc 그만두기
   data = {v:1, w, h, items:[{t:'pen',c,s,p:[x,y,…]} | {t:'rect'|'ellipse',x,y,w,h,c,s} | {t:'arrow',x1,y1,x2,y2,c,s} | {t:'text',x,y,txt,c,z}]}
   색 'ink' 는 글자색(밝은·어두운 화면 둘 다 보이게). */
(function () {
  'use strict';
  const NS = 'http://www.w3.org/2000/svg';
  const W = 1200, H = 700;
  const COLORS = ['ink', '#c0623b', '#3f7cac', '#5a7d3a', '#b8860b'];
  const CNAME = ['먹', '주홍', '파랑', '초록', '황토'];
  const TOOLS = [['select', '고르기', 'V'], ['pen', '펜', 'P'], ['rect', '네모', 'R'], ['ellipse', '동그라미', 'O'], ['arrow', '화살표', 'A'], ['text', '글자', 'T'], ['erase', '지우개', 'E']];
  const S = (t, a) => { const e = document.createElementNS(NS, t); if (a) for (const k in a) e.setAttribute(k, a[k]); return e; };
  const E = (t, c, x) => { const e = document.createElement(t); if (c) e.className = c; if (x != null) e.textContent = x; return e; };
  const col = c => (!c || c === 'ink') ? 'currentColor' : (/^#[0-9a-f]{3,8}$/i.test(c) ? c : 'currentColor');
  const num = (v, d) => (typeof v === 'number' && isFinite(v) ? v : d);

  function clean(d) {
    const out = { v: 1, w: W, h: H, items: [] };
    if (!d || typeof d !== 'object') return out;
    out.w = Math.max(200, Math.min(4000, num(d.w, W))); out.h = Math.max(150, Math.min(3000, num(d.h, H)));
    for (const it of Array.isArray(d.items) ? d.items.slice(0, 5000) : []) {
      if (!it || typeof it !== 'object') continue;
      const c = typeof it.c === 'string' ? it.c.slice(0, 9) : 'ink', s = Math.max(1, Math.min(20, num(it.s, 2)));
      if (it.t === 'pen' && Array.isArray(it.p) && it.p.length >= 2) out.items.push({ t: 'pen', c, s, p: it.p.slice(0, 20000).map(v => Math.round(num(v, 0))) });
      else if (it.t === 'rect' || it.t === 'ellipse') out.items.push({ t: it.t, c, s, x: num(it.x, 0), y: num(it.y, 0), w: num(it.w, 0), h: num(it.h, 0) });
      else if (it.t === 'arrow') out.items.push({ t: 'arrow', c, s, x1: num(it.x1, 0), y1: num(it.y1, 0), x2: num(it.x2, 0), y2: num(it.y2, 0) });
      else if (it.t === 'text' && typeof it.txt === 'string' && it.txt) out.items.push({ t: 'text', c, x: num(it.x, 0), y: num(it.y, 0), txt: it.txt.slice(0, 2000), z: Math.max(10, Math.min(96, num(it.z, 22))) });
    }
    return out;
  }
  function parse(src) { try { return clean(JSON.parse(src)); } catch (e) { return null; } }
  function dump(d) { return JSON.stringify(clean(d)); }

  function draw(it) {
    const st = { stroke: col(it.c), 'stroke-width': it.s, fill: 'none', 'stroke-linecap': 'round', 'stroke-linejoin': 'round' };
    if (it.t === 'pen') {
      const p = it.p; let d = 'M' + p[0] + ' ' + p[1];
      if (p.length === 2) d += 'l0.1 0';
      for (let i = 2; i + 1 < p.length; i += 2) d += 'L' + p[i] + ' ' + p[i + 1];
      return S('path', { ...st, d });
    }
    if (it.t === 'rect') return S('rect', { ...st, x: Math.min(it.x, it.x + it.w), y: Math.min(it.y, it.y + it.h), width: Math.abs(it.w), height: Math.abs(it.h), rx: 6 });
    if (it.t === 'ellipse') return S('ellipse', { ...st, cx: it.x + it.w / 2, cy: it.y + it.h / 2, rx: Math.abs(it.w / 2), ry: Math.abs(it.h / 2) });
    if (it.t === 'arrow') {
      const g = S('g'), a = Math.atan2(it.y2 - it.y1, it.x2 - it.x1), L = 10 + it.s * 3;
      g.append(S('line', { ...st, x1: it.x1, y1: it.y1, x2: it.x2, y2: it.y2 }));
      g.append(S('path', { ...st, d: 'M' + (it.x2 - L * Math.cos(a - 0.45)) + ' ' + (it.y2 - L * Math.sin(a - 0.45)) + 'L' + it.x2 + ' ' + it.y2 + 'L' + (it.x2 - L * Math.cos(a + 0.45)) + ' ' + (it.y2 - L * Math.sin(a + 0.45)) }));
      return g;
    }
    if (it.t === 'text') {
      const t = S('text', { x: it.x, y: it.y, fill: col(it.c), 'font-size': it.z, 'font-family': 'var(--display, inherit), "Malgun Gothic", sans-serif', 'dominant-baseline': 'hanging' });
      it.txt.split('\n').forEach((ln, i) => { const sp = S('tspan', { x: it.x, dy: i ? it.z * 1.25 : 0 }); sp.textContent = ln || ' '; t.append(sp); });
      return t;
    }
    return S('g');
  }
  function bbox(it) {
    if (it.t === 'pen') { let x1 = 1e9, y1 = 1e9, x2 = -1e9, y2 = -1e9; for (let i = 0; i + 1 < it.p.length; i += 2) { x1 = Math.min(x1, it.p[i]); x2 = Math.max(x2, it.p[i]); y1 = Math.min(y1, it.p[i + 1]); y2 = Math.max(y2, it.p[i + 1]); } return [x1, y1, x2, y2]; }
    if (it.t === 'rect' || it.t === 'ellipse') return [Math.min(it.x, it.x + it.w), Math.min(it.y, it.y + it.h), Math.max(it.x, it.x + it.w), Math.max(it.y, it.y + it.h)];
    if (it.t === 'arrow') return [Math.min(it.x1, it.x2), Math.min(it.y1, it.y2), Math.max(it.x1, it.x2), Math.max(it.y1, it.y2)];
    if (it.t === 'text') { const ls = it.txt.split('\n'); return [it.x, it.y, it.x + Math.max(...ls.map(l => l.length)) * it.z * 0.95, it.y + ls.length * it.z * 1.25]; }
    return [0, 0, 0, 0];
  }
  function segDist(px, py, x1, y1, x2, y2) {
    const dx = x2 - x1, dy = y2 - y1, l = dx * dx + dy * dy, t = l ? Math.max(0, Math.min(1, ((px - x1) * dx + (py - y1) * dy) / l)) : 0;
    return Math.hypot(px - (x1 + t * dx), py - (y1 + t * dy));
  }
  function hit(it, x, y, tol) {
    tol = tol + (it.s || 0) / 2;
    if (it.t === 'pen') { const p = it.p; if (p.length === 2) return Math.hypot(x - p[0], y - p[1]) <= tol; for (let i = 0; i + 3 < p.length; i += 2) if (segDist(x, y, p[i], p[i + 1], p[i + 2], p[i + 3]) <= tol) return true; return false; }
    if (it.t === 'arrow') return segDist(x, y, it.x1, it.y1, it.x2, it.y2) <= tol;
    if (it.t === 'rect') { const [a, b, c, d] = bbox(it); const inX = x >= a - tol && x <= c + tol, inY = y >= b - tol && y <= d + tol; return inX && inY && (Math.abs(x - a) <= tol || Math.abs(x - c) <= tol || Math.abs(y - b) <= tol || Math.abs(y - d) <= tol); }
    if (it.t === 'ellipse') { const rx = Math.abs(it.w / 2) || 1, ry = Math.abs(it.h / 2) || 1, cx = it.x + it.w / 2, cy = it.y + it.h / 2; const r = Math.hypot((x - cx) / rx, (y - cy) / ry); return Math.abs(r - 1) * Math.min(rx, ry) <= tol; }
    const [a, b, c, d] = bbox(it); return x >= a - tol && x <= c + tol && y >= b - tol && y <= d + tol;
  }
  function move(it, dx, dy) {
    if (it.t === 'pen') it.p = it.p.map((v, i) => Math.round(v + (i % 2 ? dy : dx)));
    else if (it.t === 'arrow') { it.x1 += dx; it.x2 += dx; it.y1 += dy; it.y2 += dy; }
    else { it.x += dx; it.y += dy; }
  }

  function render(data) {
    const d = clean(data), svg = S('svg', { viewBox: '0 0 ' + d.w + ' ' + d.h, class: 'bd-svg', role: 'img' });
    svg.append(S('rect', { x: 0, y: 0, width: d.w, height: d.h, fill: 'none' }));
    for (const it of d.items) svg.append(draw(it));
    return svg;
  }

  const CSS = `
.bd-ov{position:fixed;inset:0;z-index:1000;background:var(--bg,#f7f3ea);color:var(--text,#2b2722);display:flex;flex-direction:column}
.bd-bar{display:flex;flex-wrap:wrap;align-items:center;gap:4px;padding:8px 12px;border-bottom:1px solid var(--line,#ddd)}
.bd-bar button{font:inherit;font-size:13px;padding:3px 9px;border:1px solid var(--line,#ccc);background:var(--solid,#fff);color:inherit;cursor:pointer}
.bd-bar button.on{background:var(--spine,#2b2722);color:var(--onspine,#fff);border-color:var(--spine,#2b2722)}
.bd-bar .sw{width:20px;height:20px;padding:0;border-radius:50%}
.bd-bar .sw.on{outline:2px solid var(--accent,#c0623b);outline-offset:2px}
.bd-bar .sep{width:1px;height:20px;background:var(--line,#ddd);margin:0 4px}
.bd-bar .sp{flex:1}
.bd-bar .go{background:var(--accent,#c0623b);border-color:var(--accent,#c0623b);color:#fff}
.bd-bar small{color:var(--muted,#888);font-size:11.5px}
.bd-area{flex:1;min-height:0;display:flex;align-items:center;justify-content:center;padding:14px;position:relative}
.bd-area svg{background:var(--solid,#fff);border:1px solid var(--line,#ddd);max-width:100%;max-height:100%;touch-action:none;user-select:none}
.bd-area svg.tool-select{cursor:default}.bd-area svg.tool-erase{cursor:cell}.bd-area svg.tool-text{cursor:text}.bd-area svg{cursor:crosshair}
.bd-txt{position:absolute;z-index:2;border:1px dashed var(--accent,#c0623b);background:transparent;color:inherit;font-family:"Malgun Gothic",sans-serif;padding:0;margin:0;resize:none;outline:none;overflow:hidden;line-height:1.25}
.bd-svg{display:block;width:100%;height:auto;max-height:520px;color:var(--text,inherit)}
`;

  function edit(data, cb) {
    if (!document.getElementById('bd-css')) { const s = E('style'); s.id = 'bd-css'; s.textContent = CSS; document.head.append(s); }
    let d = clean(data), tool = 'pen', color = 'ink', width = 3, sel = null, undo = [], redo = [];
    const ov = E('div', 'bd-ov'), bar = E('div', 'bd-bar'), area = E('div', 'bd-area');
    const svg = S('svg', { viewBox: '0 0 ' + d.w + ' ' + d.h }), layer = S('g'), over = S('g');
    svg.style.width = d.w + 'px'; svg.style.aspectRatio = d.w + ' / ' + d.h;
    svg.append(layer, over); area.append(svg); ov.append(bar, area); document.body.append(ov);
    const snap = () => { undo.push(JSON.stringify(d.items)); if (undo.length > 200) undo.shift(); redo = []; };
    const paint = () => {
      layer.replaceChildren(...d.items.map(draw)); over.replaceChildren();
      if (sel != null && d.items[sel]) { const [a, b, c, e] = bbox(d.items[sel]); over.append(S('rect', { x: a - 6, y: b - 6, width: c - a + 12, height: e - b + 12, fill: 'none', stroke: '#c0623b', 'stroke-dasharray': '6 4', 'stroke-width': 1.5 })); }
    };
    const btns = {};
    const drawBar = () => {
      bar.replaceChildren();
      for (const [id, name, k] of TOOLS) { const b = E('button', tool === id ? 'on' : '', name); b.title = name + ' (' + k + ')'; b.onclick = () => setTool(id); bar.append(b); btns[id] = b; }
      bar.append(E('span', 'sep'));
      COLORS.forEach((c, i) => { const b = E('button', 'sw' + (color === c ? ' on' : '')); b.style.background = c === 'ink' ? 'var(--text,#2b2722)' : c; b.title = CNAME[i] + ' (' + (i + 1) + ')'; b.onclick = () => { color = c; if (sel != null) { snap(); d.items[sel].c = c; paint(); } drawBar(); }; bar.append(b); });
      bar.append(E('span', 'sep'));
      [[2, '가늘게'], [3, '보통'], [6, '굵게']].forEach(([w, n]) => { const b = E('button', width === w ? 'on' : '', n); b.title = '굵기 — [ ] 로도'; b.onclick = () => { width = w; drawBar(); }; bar.append(b); });
      bar.append(E('span', 'sep'));
      const u = E('button', '', '↶'), r = E('button', '', '↷'), clr = E('button', '', '모두 지우기');
      u.title = '되돌리기 (Ctrl+Z)'; r.title = '다시 (Ctrl+Y)'; u.onclick = doUndo; r.onclick = doRedo;
      clr.onclick = () => { if (!clr.dataset.sure) { clr.dataset.sure = 1; clr.textContent = '한 번 더'; return; } snap(); d.items = []; sel = null; paint(); drawBar(); };
      bar.append(u, r, clr, E('span', 'sp'), E('small', '', sel != null ? 'Delete 지우기 · 끌어 옮기기 · 색을 누르면 바뀜' : 'Ctrl+S 저장 · Esc 그만두기'));
      const no = E('button', '', '그만두기'), ok = E('button', 'go', '저장');
      no.onclick = cancel; ok.onclick = done; bar.append(no, ok);
    };
    const setTool = t => { tool = t; sel = null; svg.setAttribute('class', 'tool-' + t); paint(); drawBar(); };
    function doUndo() { if (!undo.length) return; redo.push(JSON.stringify(d.items)); d.items = JSON.parse(undo.pop()); sel = null; paint(); drawBar(); }
    function doRedo() { if (!redo.length) return; undo.push(JSON.stringify(d.items)); d.items = JSON.parse(redo.pop()); sel = null; paint(); drawBar(); }
    const pt = e => { const r = svg.getBoundingClientRect(); return [Math.round((e.clientX - r.left) / r.width * d.w), Math.round((e.clientY - r.top) / r.height * d.h)]; };
    const tol = () => { const r = svg.getBoundingClientRect(); return 8 * d.w / (r.width || d.w); };
    const pick = (x, y) => { for (let i = d.items.length - 1; i >= 0; i--) if (hit(d.items[i], x, y, tol())) return i; return null; };

    let drag = null, txtBox = null;
    function textAt(x, y, idx) {
      commitText();
      const r = svg.getBoundingClientRect(), k = r.width / d.w, it = idx != null ? d.items[idx] : null, z = it ? it.z : 14 + width * 4;
      const ta = E('textarea', 'bd-txt'); ta.value = it ? it.txt : '';
      const ar = area.getBoundingClientRect();
      ta.style.left = (r.left - ar.left + x * k) + 'px'; ta.style.top = (r.top - ar.top + y * k) + 'px';
      ta.style.fontSize = (z * k) + 'px'; ta.style.minWidth = '120px'; ta.style.width = Math.max(120, (it ? bbox(it)[2] - bbox(it)[0] : 200) * k + 20) + 'px';
      ta.rows = Math.max(1, ta.value.split('\n').length); ta.style.color = it ? col(it.c) : col(color);
      ta.oninput = () => { ta.rows = Math.max(1, ta.value.split('\n').length); };
      ta.onkeydown = e => { e.stopPropagation(); if (e.key === 'Escape') { ta.value = it ? it.txt : ''; commitText(); } else if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); commitText(); } };
      ta.onblur = () => setTimeout(commitText, 0);
      area.append(ta); txtBox = { ta, x, y, idx, z, c: it ? it.c : color };
      if (it) { it._hide = true; layer.children[idx] && (layer.children[idx].style.opacity = 0); }
      setTimeout(() => ta.focus(), 0);
    }
    function commitText() {
      if (!txtBox) return; const { ta, x, y, idx, z, c } = txtBox; txtBox = null; ta.remove();
      const v = ta.value.replace(/\s+$/, '');
      if (idx != null) { const it = d.items[idx]; delete it._hide; if (v !== it.txt) { snap(); if (v) it.txt = v; else d.items.splice(idx, 1); } }
      else if (v) { snap(); d.items.push({ t: 'text', c, x, y, txt: v, z }); }
      paint(); drawBar();
    }

    svg.addEventListener('pointerdown', e => {
      if (e.button !== 0) return; e.preventDefault(); const [x, y] = pt(e);
      if (txtBox) { commitText(); if (tool === 'text') return; }
      if (tool === 'text') { const i = pick(x, y); textAt(i != null && d.items[i].t === 'text' ? d.items[i].x : x, i != null && d.items[i].t === 'text' ? d.items[i].y : y, i != null && d.items[i].t === 'text' ? i : null); return; }
      try { svg.setPointerCapture(e.pointerId); } catch (_) {}
      if (tool === 'select') { sel = pick(x, y); paint(); drawBar(); if (sel != null) { snap(); drag = { kind: 'move', x, y, moved: false }; } return; }
      if (tool === 'erase') { snap(); drag = { kind: 'erase', any: false }; eraseAt(x, y); return; }
      snap();
      let it;
      if (tool === 'pen') it = { t: 'pen', c: color, s: width, p: [x, y] };
      else if (tool === 'arrow') it = { t: 'arrow', c: color, s: width, x1: x, y1: y, x2: x, y2: y };
      else it = { t: tool, c: color, s: width, x, y, w: 0, h: 0 };
      d.items.push(it); drag = { kind: 'draw', it, x, y }; paint();
    });
    function eraseAt(x, y) { const i = pick(x, y); if (i != null) { d.items.splice(i, 1); drag.any = true; paint(); } }
    svg.addEventListener('pointermove', e => {
      if (!drag) return; const [x, y] = pt(e);
      if (drag.kind === 'move') { move(d.items[sel], x - drag.x, y - drag.y); drag.x = x; drag.y = y; drag.moved = true; paint(); return; }
      if (drag.kind === 'erase') { eraseAt(x, y); return; }
      const it = drag.it;
      if (it.t === 'pen') { const p = it.p, lx = p[p.length - 2], ly = p[p.length - 1]; if (Math.hypot(x - lx, y - ly) >= 2) p.push(x, y); }
      else if (it.t === 'arrow') { it.x2 = x; it.y2 = y; }
      else { let w = x - drag.x, h = y - drag.y; if (e.shiftKey) { const m = Math.max(Math.abs(w), Math.abs(h)); w = Math.sign(w || 1) * m; h = Math.sign(h || 1) * m; } it.w = w; it.h = h; }
      layer.lastChild && layer.lastChild.replaceWith(draw(it));
    });
    const up = () => {
      if (!drag) return;
      if (drag.kind === 'move' && !drag.moved) undo.pop();
      if (drag.kind === 'erase' && !drag.any) undo.pop();
      if (drag.kind === 'draw') { const it = drag.it, [a, b, c, e] = bbox(it); if (it.t !== 'pen' && Math.max(c - a, e - b) < 4) { d.items.pop(); undo.pop(); } }
      drag = null; paint(); drawBar();
    };
    svg.addEventListener('pointerup', up); svg.addEventListener('pointercancel', up);
    svg.addEventListener('dblclick', e => { const [x, y] = pt(e), i = pick(x, y); if (i != null && d.items[i].t === 'text') { sel = null; textAt(d.items[i].x, d.items[i].y, i); } });

    const onKey = e => {
      if (txtBox) return;
      const k = e.key.toLowerCase();
      if ((e.ctrlKey || e.metaKey) && k === 's') { e.preventDefault(); done(); }
      else if ((e.ctrlKey || e.metaKey) && k === 'z') { e.preventDefault(); e.shiftKey ? doRedo() : doUndo(); }
      else if ((e.ctrlKey || e.metaKey) && k === 'y') { e.preventDefault(); doRedo(); }
      else if (e.key === 'Escape') { e.preventDefault(); if (sel != null) { sel = null; paint(); drawBar(); } else cancel(); }
      else if ((e.key === 'Delete' || e.key === 'Backspace') && sel != null) { e.preventDefault(); snap(); d.items.splice(sel, 1); sel = null; paint(); drawBar(); }
      else if (e.ctrlKey || e.metaKey || e.altKey) return;
      else if (k === '[') { width = width === 6 ? 3 : 2; drawBar(); }
      else if (k === ']') { width = width === 2 ? 3 : 6; drawBar(); }
      else if (/^[1-5]$/.test(k)) { color = COLORS[+k - 1]; if (sel != null) { snap(); d.items[sel].c = color; paint(); } drawBar(); }
      else { const t = TOOLS.find(x => x[2].toLowerCase() === k); if (t) setTool(t[0]); else return; }
      e.stopPropagation();
    };
    document.addEventListener('keydown', onKey, true);
    const close = () => { commitText(); document.removeEventListener('keydown', onKey, true); ov.remove(); };
    function done() { commitText(); const out = clean(d); close(); cb && cb.onSave && cb.onSave(out); }
    function cancel() { const changed = JSON.stringify(clean(d).items) !== JSON.stringify(clean(data).items); if (changed && !cancel.sure) { cancel.sure = 1; toastIn('고친 것이 있습니다 — 한 번 더 Esc·그만두기 하면 버립니다'); setTimeout(() => { cancel.sure = 0; }, 3000); return; } close(); cb && cb.onCancel && cb.onCancel(); }
    function toastIn(t) { const s = bar.querySelector('small'); if (s) s.textContent = t; }
    setTool('pen');
    return { close, data: () => clean(d) };
  }

  window.Board = { render, edit, parse, dump, clean, _: { hit, bbox, move } };
})();
