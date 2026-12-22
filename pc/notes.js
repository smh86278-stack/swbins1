/* 📝 노트(12-03, 메신저 정리 묶음 ② — 옵시디언 결). ui.html 이 Notes.mount(host, opts) 로 띄우고 .stop() 으로 닫는다.
   opts = {api: (path, body) => JSON, toast: 글 => 알림, threads: () => 대화 목록, openThread: key => 그 대화, close: () => 닫기, start: 처음 열 노트 이름}
   - 노트 = 이 PC 의 DispatchChat\notes\<이름>.md (서버 notes.py, POST /api/notes — 토큰 있는 요청만).
   - 보기(마크다운) ↔ 고치기(Ctrl+E). 고치면 0.7초 뒤 저절로 저장. [[ 를 치면 노트 이름 추천.
   - [[링크]] 를 누르면 그 노트(없으면 새로 — 쓰면 만들어진다). 아래에 「이 노트를 가리키는 노트」(백링크).
   - 오늘 노트(Alt+D) = 2026-12-03 같은 이름, 처음엔 할 일·메모·오늘 끝낸 일(D&C 대화) 틀.
   - 보기에서 - [ ] 칸을 누르면 바로 체크하고 저장. 그림·HTML 은 그리지 않는다(글자만 — 붙여 넣은 글이 화면을 못 건드리게).
   - 12-14 Logseq 결(기능만): 「할 일 모음」(모든 노트의 안 끝난 - [ ]) · {{query #태그}} 줄 = 맞는 줄 모아 보기 ·
     백링크 아래 「링크 없는 언급」(이름이 [[ ]] 없이 나온 곳, 「링크로」 누르면 [[이름]] 으로).
   - 12-15 그림: ```mermaid 블록 = 다이어그램(vendor/mermaid, MIT — 그린 SVG 는 <img> 로 넣어 글이 화면을 못 건드리게) ·
     ```board 블록 = 화이트보드(board.js, JSON 한 줄) — 보기에서 「🖍 그리기」·두 번 누르기로 편집. 머리 「🖍 화이트보드」「◇ 다이어그램」 으로 넣기. */
(function () {
  'use strict';
  const CSS = `
#notesPane{flex:1;min-height:0;flex-direction:column}
.nt{flex:1;min-height:0;display:flex;flex-direction:column}
.nt-top{display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding:8px 12px;border-bottom:1px solid var(--line)}
.nt-top h2{font-family:var(--display);font-size:18px;margin:0 6px 0 0}
.nt-top input{flex:1;min-width:120px;max-width:260px;border:1px solid var(--line);background:var(--solid);color:var(--text);padding:4px 8px;font:inherit;font-size:13px}
.nt-top .sp{flex:1}
.nt-main{flex:1;min-height:0;display:flex}
.nt-list{width:230px;flex:none;overflow:auto;border-right:1px solid var(--line);padding:6px}
.nt-item{display:block;width:100%;text-align:left;border:1px solid transparent;background:none;color:var(--text);padding:6px 8px;margin-bottom:2px;font:inherit;cursor:pointer}
.nt-item:hover{border-color:var(--line)}.nt-item.on{border-color:var(--rule);background:var(--solid)}
.nt-item b{display:block;font-size:13.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.nt-item small{display:block;font-size:11.5px;color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.nt-row{position:relative}.nt-row .nt-item:focus-visible{outline:2px solid var(--spine);outline-offset:-2px}
.nt-act{position:absolute;right:4px;top:4px;display:flex;opacity:0;pointer-events:none;background:var(--solid);border:1px solid var(--line)}
.nt-row:hover .nt-act,.nt-row:focus-within .nt-act{opacity:1;pointer-events:auto}
.nt-act button{border:0;background:none;color:var(--muted);font:inherit;font-size:12px;line-height:1;min-width:26px;height:24px;padding:0;margin:0;cursor:pointer}
.nt-act button:hover,.nt-act button:focus-visible{color:var(--text);background:var(--soft)}.nt-act .nt-del:hover{color:var(--bad)}
@media (hover:none){.nt-row .nt-item{padding-right:44px}.nt-act{top:6px;opacity:1;pointer-events:auto;border:0;background:none}.nt-act button{min-width:34px;height:34px}.nt-act .nt-del{display:none}}
.nt-item.pick{border-color:var(--spine);background:color-mix(in srgb,var(--spine) 12%,transparent)}
.nt-pick{position:sticky;top:-6px;z-index:3;display:flex;gap:6px;align-items:center;padding:6px 4px;margin:-6px -2px 4px;background:var(--bg);border-bottom:1px solid var(--line);font-size:12px}.nt-pick b{margin-right:auto}
.nt-tr{display:flex;gap:6px;align-items:center;padding:7px 2px;border-bottom:1px solid var(--line)}.nt-tr>div{flex:1;min-width:0}
.nt-tr b{display:block;font-size:13.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.nt-tr small{display:block;font-size:12px;color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.nt-ed{flex:1;min-width:0;display:flex;flex-direction:column;position:relative}
.nt-head{display:flex;align-items:center;gap:6px;padding:8px 14px 6px;border-bottom:1px solid var(--line)}
.nt-name{flex:1;min-width:0;border:1px solid transparent;background:none;color:var(--text);font-family:var(--display);font-size:20px;padding:2px 4px}
.nt-name:hover,.nt-name:focus{border-color:var(--line);background:var(--solid);outline:none}
.nt-st{font-size:11.5px;color:var(--muted);white-space:nowrap}
.nt-body{flex:1;min-height:0;overflow:auto}
.nt-ta{display:block;width:100%;height:100%;box-sizing:border-box;border:0;resize:none;background:var(--bg);color:var(--text);padding:14px 18px;font:14px/1.65 ui-monospace,"D2Coding",Consolas,"Malgun Gothic",monospace;outline:none;tab-size:2}
.nt-view{padding:14px 22px 30px;font-size:14.5px;line-height:1.7;max-width:820px;word-break:break-word}
.nt-view h1,.nt-view h2,.nt-view h3,.nt-view h4{font-family:var(--display);margin:.9em 0 .35em;line-height:1.3}
.nt-view h1{font-size:22px}.nt-view h2{font-size:18px;border-bottom:1px solid var(--line);padding-bottom:2px}.nt-view h3{font-size:16px}.nt-view h4{font-size:14.5px}
.nt-view p{margin:.45em 0}.nt-view ul,.nt-view ol{margin:.3em 0;padding-left:1.5em}
.nt-view li.task{list-style:none;margin-left:-1.3em}.nt-view li.task input{margin-right:6px;vertical-align:-1px;cursor:pointer}
.nt-view li.task.done>span{color:var(--muted);text-decoration:line-through}
.nt-view blockquote{margin:.5em 0;padding:2px 12px;border-left:3px solid var(--line);color:var(--muted)}
.nt-view pre{background:var(--solid);border:1px solid var(--line);padding:8px 10px;overflow:auto;font-size:13px}
.nt-view code{font-family:ui-monospace,"D2Coding",Consolas,monospace;font-size:.92em;background:var(--solid);padding:0 3px}
.nt-view pre code{background:none;padding:0}
.nt-view hr{border:0;border-top:1px solid var(--line);margin:1em 0}
.nt-view a{color:var(--accent);text-decoration:underline;text-underline-offset:2px;cursor:pointer}
.nt-view a.wl{text-decoration:none;border-bottom:1px solid var(--accent)}
.nt-view a.wl.new{border-bottom-style:dashed;color:var(--muted)}
.nt-view .tag{color:var(--muted);font-size:.92em}
.nt-view .empty{color:var(--muted)}
.nt-back{border-top:1px solid var(--line);padding:8px 16px 10px;max-height:32%;overflow:auto;font-size:13px}
.nt-back .t{font-size:12px;color:var(--muted);margin-bottom:4px}
.nt-back button{display:block;text-align:left;width:100%;border:0;background:none;color:var(--text);padding:3px 0;font:inherit;cursor:pointer}
.nt-back button b{font-weight:600}.nt-back button small{display:block;color:var(--muted);font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.nt-back button:hover b{text-decoration:underline}
.nt-sug{position:absolute;z-index:20;left:18px;min-width:220px;max-width:360px;background:var(--solid);border:1px solid var(--rule);box-shadow:0 4px 14px rgba(0,0,0,.12)}
.nt-sug div{padding:4px 10px;font-size:13px;cursor:pointer;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.nt-sug div.on{background:var(--spine);color:var(--onspine)}
.nt-sug div small{color:inherit;opacity:.7;margin-left:6px}
.nt-hint{color:var(--muted);font-size:13px;padding:30px 20px}
.nt-head[hidden],.nt-back[hidden]{display:none}
.nt-hits .tag{color:var(--muted);font-size:.92em}
.nt-q{margin:.6em 0;border:1px solid var(--line);background:var(--solid)}
.nt-q>.nt-qh{display:flex;gap:8px;align-items:center;padding:4px 10px;border-bottom:1px solid var(--line);font-size:12px;color:var(--muted)}
.nt-q>.nt-qh b{color:var(--text);font-weight:600}
.nt-hits{padding:4px 10px 6px;font-size:13.5px}
.nt-hits .nt-grp{margin-top:6px}
.nt-hits .nt-grp>button{border:0;background:none;padding:0;font:inherit;font-size:12px;color:var(--muted);cursor:pointer;text-decoration:underline;text-underline-offset:2px}
.nt-hits .nt-hit{display:flex;gap:6px;align-items:baseline;padding:2px 0 2px 4px}
.nt-hits .nt-hit input{margin:0;cursor:pointer;flex:none}
.nt-hits .nt-hit.done>span{color:var(--muted);text-decoration:line-through}
.nt-hits .nt-none,.nt-tasks>.nt-none{color:var(--muted);font-size:12.5px;padding:4px 0}
.nt-tasks{padding:14px 22px 30px;max-width:820px}
.nt-tasks h2{font-family:var(--display);font-size:18px;margin:0 0 4px}
.nt-back .nt-ul{margin-top:8px}
.nt-back .nt-ulr{display:flex;gap:6px;align-items:flex-start}
.nt-back .nt-ulr>button:first-child{flex:1;min-width:0}
.nt-mm,.nt-bd{margin:.6em 0;border:1px solid var(--line);background:var(--solid);padding:8px;position:relative}
.nt-mm img{display:block;max-width:100%;height:auto;margin:0 auto}
.nt-mm pre{margin:6px 0 0}
.nt-bd{cursor:zoom-in;padding:0}
.nt-bd .nt-bdb{position:absolute;right:6px;top:6px;border:1px solid var(--line);background:var(--bg);color:var(--text);font:inherit;font-size:12px;padding:2px 8px;cursor:pointer;opacity:.85}
.nt-bd:hover .nt-bdb{opacity:1}
.nt-back .nt-ulr .nt-lk{width:auto;flex:none;border:1px solid var(--line);padding:0 6px;font-size:11.5px;color:var(--muted)}
@media (max-width:720px){.nt-head{flex-wrap:wrap}.nt-name{flex-basis:100%}.nt-head .nt-st{margin-right:auto}.nt-main{flex-direction:column}.nt-list{width:auto;max-height:28%;border-right:0;border-bottom:1px solid var(--line)}}
`;
  const E = (t, c, x) => { const e = document.createElement(t); if (c) e.className = c; if (x != null) e.textContent = x; return e; };
  const pad = n => String(n).padStart(2, '0');
  const dayName = d => d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
  const WEEK = ['일', '월', '화', '수', '목', '금', '토'];
  const when = t => { const d = new Date(t * 1000), n = new Date(); return d.toDateString() === n.toDateString() ? pad(d.getHours()) + ':' + pad(d.getMinutes()) : (d.getMonth() + 1) + '/' + d.getDate(); };
  const WL = /\[\[([^\[\]|#\n]+)(#[^\[\]|\n]*)?(?:\|([^\[\]\n]*))?\]\]/;

  /* ---------- 마크다운(글자만) ---------- */
  function inline(text, ctx) {
    const frag = document.createDocumentFragment();
    // 차례: `코드` · [[링크]] · [글](주소) · 주소 · **굵게** · ~~지움~~ · *기울임* · #태그
    const RX = /(`[^`\n]+`)|(\[\[[^\[\]\n]+\]\])|(\[[^\]\n]+\]\(https?:\/\/[^)\s]+\))|(https?:\/\/[^\s<>()]+[^\s<>().,!?'"])|(\*\*[^*\n]+\*\*)|(~~[^~\n]+~~)|(\*[^*\s][^*\n]*\*)|((?:^|(?<=\s))#[0-9A-Za-z가-힣_\-/]+)/g;
    let at = 0, m;
    while ((m = RX.exec(text))) {
      if (m.index > at) frag.append(text.slice(at, m.index));
      const s = m[0];
      if (m[1]) frag.append(E('code', '', s.slice(1, -1)));
      else if (m[2]) {
        const w = WL.exec(s), name = w ? w[1].trim() : s.slice(2, -2), a = E('a', 'wl' + (ctx.has(name) ? '' : ' new'), (w && w[3]) || name);
        a.title = ctx.has(name) ? name : name + ' — 아직 없는 노트(누르면 새로)'; a.onclick = e => { e.preventDefault(); ctx.go(name); }; frag.append(a);
      } else if (m[3]) {
        const k = s.indexOf(']('), a = E('a', '', s.slice(1, k)); a.href = s.slice(k + 2, -1); a.target = '_blank'; a.rel = 'noopener noreferrer'; frag.append(a);
      } else if (m[4]) { const a = E('a', '', s); a.href = s; a.target = '_blank'; a.rel = 'noopener noreferrer'; frag.append(a); }
      else if (m[5]) { const b = E('b'); b.append(inline(s.slice(2, -2), ctx)); frag.append(b); }
      else if (m[6]) { const b = E('s'); b.append(inline(s.slice(2, -2), ctx)); frag.append(b); }
      else if (m[7]) { const b = E('i'); b.append(inline(s.slice(1, -1), ctx)); frag.append(b); }
      else if (m[8]) frag.append(E('span', 'tag', s));
      at = m.index + s.length;
    }
    if (at < text.length) frag.append(text.slice(at));
    return frag;
  }
  function render(src, ctx) {
    const out = E('div'), lines = src.split(/\r?\n/);
    let i = 0, para = null, list = null, listKind = '';
    const flush = () => { para = null; list = null; listKind = ''; };
    while (i < lines.length) {
      const ln = lines[i], t = ln.trim();
      let m;
      if ((m = /^```\s*([\w-]*)/.exec(t))) {                       // 코드 블록 · ```mermaid 다이어그램 · ```board 화이트보드
        flush(); const lang = m[1].toLowerCase(), from = i, buf = []; i++;
        while (i < lines.length && !/^```/.test(lines[i].trim())) buf.push(lines[i++]);
        const to = i, src = buf.join('\n'); i++;
        if (lang === 'mermaid' && ctx.mermaid) { const box = E('div', 'nt-mm'); box.append(E('div', 'nt-none', '그리는 중…')); out.append(box); ctx.mermaid(src, box); continue; }
        if (lang === 'board' && window.Board) {
          const bd = window.Board.parse(src), box = E('div', 'nt-bd');
          box.append(bd ? window.Board.render(bd) : E('div', 'nt-none', '화이트보드 내용을 읽지 못했습니다 — 「고치기」에서 이 블록을 보세요'));
          if (ctx.board) { const b = E('button', 'nt-bdb', '🖍 그리기'); b.title = '화이트보드 고치기 (그림을 두 번 눌러도)'; b.onclick = e => { e.stopPropagation(); ctx.board(from, to, bd); }; box.append(b); box.ondblclick = () => ctx.board(from, to, bd); }
          out.append(box); continue;
        }
        const pre = E('pre'), code = E('code'); code.textContent = src; pre.append(code); out.append(pre); continue;
      }
      if (!t) { flush(); i++; continue; }
      if ((m = /^\{\{\s*(?:query|쿼리)\s+(.+?)\s*\}\}$/i.exec(t))) {     // {{query #태그}} — 맞는 줄 모아 보기
        flush(); const box = E('div', 'nt-q'), h = E('div', 'nt-qh'), list = E('div', 'nt-hits');
        h.append(E('b', '', '쿼리'), E('span', '', m[1])); list.append(E('div', 'nt-none', '찾는 중…')); box.append(h, list); out.append(box);
        if (ctx.query) ctx.query(m[1], list); i++; continue;
      }
      if ((m = /^(#{1,4})\s+(.*)$/.exec(t))) { flush(); const h = E('h' + m[1].length); h.append(inline(m[2], ctx)); out.append(h); i++; continue; }
      if (/^(-{3,}|\*{3,}|_{3,})$/.test(t)) { flush(); out.append(E('hr')); i++; continue; }
      if (/^>\s?/.test(t)) {
        flush(); const q = E('blockquote'), buf = [];
        while (i < lines.length && /^>\s?/.test(lines[i].trim())) buf.push(lines[i++].trim().replace(/^>\s?/, ''));
        q.append(render(buf.join('\n'), { ...ctx, board: null })); out.append(q); continue;
      }
      if ((m = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/.exec(ln))) {
        const kind = /\d/.test(m[2]) ? 'ol' : 'ul';
        if (!list || listKind !== kind) { para = null; list = E(kind); listKind = kind; out.append(list); }
        const li = E('li'), task = /^\[( |x|X)\]\s?(.*)$/.exec(m[3]);
        if (m[1].length >= 2) li.style.marginLeft = Math.min(6, Math.floor(m[1].length / 2)) * 1.2 + 'em';
        if (task) {
          const box = E('input'), sp = E('span'); box.type = 'checkbox'; box.checked = task[1] !== ' ';
          li.className = 'task' + (box.checked ? ' done' : ''); const at = i;
          box.onclick = e => { e.stopPropagation(); ctx.toggle(at, box.checked); };
          sp.append(inline(task[2], ctx)); li.append(box, sp);
        } else li.append(inline(m[3], ctx));
        list.append(li); i++; continue;
      }
      list = null; listKind = '';
      if (!para) { para = E('p'); out.append(para); } else para.append(E('br'));
      para.append(inline(t, ctx)); i++;
    }
    if (!out.childNodes.length) out.append(E('p', 'empty', '빈 노트 — 「고치기」(Ctrl+E)로 쓰기 시작'));
    return out;
  }

  function mount(host, opts) {
    if (!document.getElementById('nt-css')) { const s = E('style'); s.id = 'nt-css'; s.textContent = CSS; document.head.append(s); }
    const api = b => opts.api('/api/notes', b), toast = opts.toast || (() => {});
    const root = E('div', 'nt'), top = E('div', 'nt-top'), main = E('div', 'nt-main'), listBox = E('div', 'nt-list'), ed = E('div', 'nt-ed');
    const q = E('input'); q.placeholder = '노트 찾기 — 이름·내용'; q.type = 'search';
    const bTasks = E('button', 'iconbtn', '할 일 모음'), bToday = E('button', 'iconbtn', '오늘'), bNew = E('button', 'iconbtn', '새 노트'), bAll = E('button', 'iconbtn', '모두 내보내기'), bTr = E('button', 'iconbtn', '휴지통'), bX = E('button', 'iconbtn', '닫기');
    bAll.title = '노트 전부를 zip 하나로 — 문서 › D&C 내보내기 폴더에';
    bToday.title = '오늘 노트 — 날짜 이름(Alt+D)'; bNew.title = '새 노트'; bX.title = '노트 닫기';
    bTr.title = '지운 노트 — 되살리거나 완전히 지우기'; bTr.hidden = true;
    bTasks.title = '모든 노트의 안 끝난 - [ ] 할 일을 한곳에';
    top.append(E('h2', '', '노트'), q, E('span', 'sp'), bTasks, bToday, bNew, bAll, bTr, bX);
    main.append(listBox, ed); root.append(top, main); host.replaceChildren(root);

    let notes = [], names = new Set(), cur = null, mode = 'view', timer = null, dirty = false, saving = null, alive = true;
    let picked = new Set(), anchor = '', focusTo = '';                // 여러 개 고르기(Ctrl·Shift) · 목록을 다시 그린 뒤 글쇠가 갈 노트
    const undo = opts.undo || (t => toast(t)), same = (a, b) => a.toLowerCase() === b.toLowerCase();
    const lower = () => new Set(notes.map(n => n.name.toLowerCase()));
    const has = name => names.has(String(name).trim().toLowerCase());

    async function loadList() {
      try { const j = await api({ list: q.value.trim() }); notes = j.notes || []; if (!q.value.trim()) names = lower(); bTr.hidden = !j.trash; bTr.textContent = '휴지통 ' + (j.trash || ''); drawList(); }
      catch (e) { listBox.replaceChildren(E('div', 'nt-hint', e.message)); }
    }
    function drawList() {
      const fr = listBox.contains(document.activeElement) && document.activeElement.closest('.nt-row'), foc = focusTo || (fr && fr.dataset.name) || ''; focusTo = '';
      picked = new Set([...picked].filter(n => notes.some(x => x.name === n)));
      listBox.replaceChildren();
      if (picked.size) {
        const bar = E('div', 'nt-pick'), del = E('button', 'iconbtn', '지우기'), no = E('button', 'iconbtn', '취소');
        del.onclick = () => removeNotes([...picked]); no.onclick = () => { picked.clear(); drawList(); }; bar.append(E('b', '', picked.size + '개 고름'), del, no); listBox.append(bar);
      }
      if (!notes.length) { listBox.append(E('div', 'nt-hint', q.value.trim() ? '맞는 노트 없음' : '아직 노트가 없습니다 — 「오늘」이나 「새 노트」')); return; }
      for (const n of notes) {
        const row = E('div', 'nt-row'), acts = E('div', 'nt-act'); row.dataset.name = n.name;
        const b = E('button', 'nt-item' + (picked.has(n.name) ? ' pick' : '') + (cur && cur.name.toLowerCase() === n.name.toLowerCase() ? ' on' : ''));
        b.append(E('b', '', n.name), E('small', '', (n.hit != null && n.hit ? n.hit : n.summary || '') + ' · ' + when(n.mtime)));
        b.onclick = e => {
          if (e.ctrlKey || e.metaKey) { picked.has(n.name) ? picked.delete(n.name) : picked.add(n.name); anchor = n.name; return drawList(); }
          if (e.shiftKey) { const i = Math.max(0, notes.findIndex(x => x.name === (anchor || (cur && cur.name)))), k = notes.indexOf(n); for (const x of notes.slice(Math.min(i, k), Math.max(i, k) + 1)) picked.add(x.name); return drawList(); }
          picked.clear(); anchor = n.name; open(n.name);
        };
        b.title = n.name + '\nF2 이름 바꾸기 · Delete 지우기 · Ctrl·Shift 로 여러 개';
        b.oncontextmenu = e => { e.preventDefault(); menu(n, e.clientX, e.clientY); };
        b.onkeydown = e => {
          if (e.key === 'Delete') { e.preventDefault(); removeNotes(picked.has(n.name) ? [...picked] : [n.name]); }
          else if (e.key === 'F2') { e.preventDefault(); askName(n.name); }
          else if (e.key === 'Escape' && picked.size) { e.stopPropagation(); picked.clear(); drawList(); }
          else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); const r = e.key === 'ArrowDown' ? row.nextElementSibling : row.previousElementSibling, x = r && r.querySelector('.nt-item'); if (x) x.focus(); }
        };
        for (const [t, cls, label, fn] of [['⋯', '', '더 보기', e => { const r = e.currentTarget.getBoundingClientRect(); menu(n, r.left, r.bottom); }], ['✕', 'nt-del', '지우기 — 되돌릴 수 있어요', () => removeNotes([n.name])]]) { const k = E('button', cls, t); k.title = label; k.setAttribute('aria-label', n.name + ' ' + label.split(' —')[0]); k.onclick = fn; acts.append(k); }
        row.append(acts, b); listBox.append(row);
      }
      if (foc) { const r = [...listBox.querySelectorAll('.nt-row')].find(x => x.dataset.name === foc); if (r) r.querySelector('.nt-item').focus({ preventScroll: true }); }
    }
    function menu(n, x, y) {
      if (!opts.menu) return;
      const many = picked.has(n.name) && picked.size > 1;
      opts.menu(x, y, many ? [[picked.size + '개 지우기', () => removeNotes([...picked]), { key: 'Delete', bad: true }]] : [
        ['고치기', async () => { await open(n.name); mode = 'edit'; drawEd(); }], ['이름 바꾸기', () => askName(n.name), { key: 'F2' }],
        ['복사본 만들기', async () => { await flushSave(); try { const j = await api({ copy: n.name }); await loadList(); open(j.name); } catch (e) { toast(e.message); } }],
        ['내보내기', () => out({ note: n.name })], null, ['지우기', () => removeNotes([n.name]), { key: 'Delete', bad: true }]]);
    }
    /* 지우기 — 묻지 않고 휴지통으로, 「되돌리기」. 고치던 글은 먼저 저장해 휴지통에도 마지막 글이 남는다 */
    async function removeNotes(list) {
      if (!list.length) return;
      await flushSave();
      const open1 = cur && list.find(n => same(n, cur.name));
      if (open1 && dirty) return;                                     // 저장을 못 했으면(밖에서 고침 등) 지우지 않는다 — 까닭은 save 가 알렸다
      const at = notes.findIndex(n => list.includes(n.name)), next = notes.slice(at + 1).concat(notes.slice(0, Math.max(0, at)).reverse()).find(n => !list.includes(n.name));
      let j; try { j = await api({ remove: list }); } catch (e) { toast(e.message); return loadList(); }
      if (open1) { cur = null; try { localStorage.removeItem('dnc-note'); } catch (e) {} drawEd(); }
      picked.clear(); for (const n of list) names.delete(n.toLowerCase());
      if (listBox.contains(document.activeElement) && next) focusTo = next.name;
      await loadList(); if (inTrash()) showTrash();
      undo(list.length > 1 ? '노트 ' + list.length + '개를 지웠습니다' : '「' + list[0] + '」 노트를 지웠습니다', async () => { const r = await api({ restore: j.gone }); if (!alive) return; for (const n of r.names) names.add(n.toLowerCase()); await loadList(); if (open1 && !cur) await open(r.names[list.indexOf(open1)]); else if (inTrash()) showTrash(); });
    }
    async function renameNote(from, to) {                            // 다른 노트의 [[링크]] 까지 바뀐다 — 되돌리기도 같은 길로
      await flushSave();
      if (dirty) return false;
      try {
        const j = await api({ rename: { from, to } }), here = cur && same(cur.name, from); names.delete(from.toLowerCase()); names.add(j.name.toLowerCase());
        if (here) { cur = null; dirty = false; } focusTo = listBox.contains(document.activeElement) ? j.name : ''; await loadList(); if (here) await open(j.name);
        return j;
      } catch (e) { toast(e.message); return false; }
    }
    async function renameAct(from, to) {
      const j = await renameNote(from, to);
      if (j) undo(j.changed ? '이름을 바꾸고 다른 노트 ' + j.changed + '개의 링크도 고쳤습니다' : '이름을 바꿨습니다', () => renameNote(j.name, from));
      return j;
    }
    async function askName(name) { const t = opts.ask ? await opts.ask('노트 이름 — 다른 노트의 [[링크]] 도 같이 바뀝니다', name) : null; if (t && t.trim() && t.trim() !== name) renameAct(name, t.trim()); }
    const inTrash = () => !cur && !!body.querySelector('.nt-trash');
    async function showTrash() {
      await flushSave(); cur = null; mode = 'view'; head.hidden = true; back.hidden = true; drawList();
      const w = E('div', 'nt-tasks nt-trash'), list = E('div'), note = E('div', 'nt-none', '지운 노트 — 직접 완전히 지우기 전까지 그대로 둡니다'); w.append(E('h2', '', '휴지통'), note, list); body.replaceChildren(w);
      let items; try { items = (await api({ trash: 1 })).items; } catch (e) { list.append(E('div', 'nt-none', e.message)); return; }
      if (!items.length) { note.textContent = '비어 있습니다'; return; }
      const purge = async (ids, ask) => { if (!confirm(ask + '\n\n이건 되돌릴 수 없습니다.')) return; try { await api({ purge: ids }); } catch (e) { toast(e.message); } await loadList(); showTrash(); };
      const all = E('button', 'iconbtn', '휴지통 비우기'); all.onclick = () => purge(items.map(x => x.id), '휴지통의 노트 ' + items.length + '개를 완전히 지울까요?'); note.append(' ', all);
      for (const x of items) {
        const r = E('div', 'nt-tr'), t = E('div'), bk = E('button', 'iconbtn', '되살리기'), rm = E('button', 'iconbtn', '완전히 지우기');
        t.append(E('b', '', x.name), E('small', '', when(x.at) + ' 지움' + (x.summary ? ' · ' + x.summary : '')));
        bk.onclick = async () => { bk.disabled = true; try { const j = await api({ restore: [x.id] }); toast(j.names[0] === x.name ? '되살렸습니다 — ' + x.name : '같은 이름이 있어 「' + j.names[0] + '」 로 되살렸습니다'); } catch (e) { toast(e.message); } await loadList(); showTrash(); };
        rm.onclick = () => purge([x.id], '「' + x.name + '」 노트를 완전히 지울까요?'); r.append(t, bk, rm); list.append(r);
      }
    }
    bTr.onclick = showTrash;

    async function open(name, tmpl) {
      await flushSave();
      try { cur = await api({ read: name }); } catch (e) { toast(e.message); return; }
      if (!cur.exists && tmpl) cur.text = tmpl;
      try { localStorage.setItem('dnc-note', cur.name); } catch (e) {}
      mode = cur.exists && cur.text.trim() ? 'view' : 'edit'; dirty = !cur.exists && !!tmpl;
      if (cur.exists && !q.value.trim() && !notes.some(n => n.name.toLowerCase() === cur.name.toLowerCase())) await loadList();   // 밖에서 막 만든 노트(대화 → 노트로 담기)
      drawEd(); drawList(); if (dirty) queueSave();
    }

    const head = E('div', 'nt-head'), nameIn = E('input', 'nt-name'), st = E('span', 'nt-st'), bMode = E('button', 'iconbtn'), bOut = E('button', 'iconbtn', '내보내기'), bDel = E('button', 'iconbtn', '지우기');
    const bBoard = E('button', 'iconbtn', '🖍 화이트보드'), bMm = E('button', 'iconbtn', '◇ 다이어그램');
    bBoard.title = '손그림 화이트보드를 넣고 바로 그리기 — 노트 안 ```board 블록으로 저장'; bMm.title = 'Mermaid 다이어그램 틀 넣기 — ```mermaid 블록(흐름도·순서도·간트 …)';
    bOut.title = '이 노트를 .md 파일로 — 문서 › D&C 내보내기 폴더에';
    nameIn.title = '노트 이름 — 바꾸면 다른 노트의 [[링크]] 도 같이 바뀝니다'; bDel.title = '이 노트 지우기 — 휴지통에 남고, 되돌릴 수 있어요';
    const body = E('div', 'nt-body'), back = E('div', 'nt-back'), sug = E('div', 'nt-sug'); sug.hidden = true;
    head.append(nameIn, st, bBoard, bMm, bMode, bOut, bDel); ed.append(head, body, back, sug);
    const ta = E('textarea', 'nt-ta'); ta.spellcheck = false;
    ta.placeholder = '마크다운으로 — # 제목 · - 목록 · - [ ] 할 일 · **굵게** · [[다른 노트]] · #태그';

    function drawEd() {
      if (!cur) { head.hidden = true; back.hidden = true; body.replaceChildren(E('div', 'nt-hint', '왼쪽에서 노트를 고르거나 「오늘」 · 「새 노트」')); return; }
      head.hidden = false; nameIn.value = cur.name; bBoard.hidden = !window.Board; bMode.textContent = mode === 'view' ? '고치기' : '보기';
      bMode.title = (mode === 'view' ? '고치기' : '보기') + ' (Ctrl+E)'; bDel.hidden = bOut.hidden = !cur.exists;
      setSt();
      if (mode === 'edit') { if (ta.value !== cur.text) ta.value = cur.text; body.replaceChildren(ta); setTimeout(() => ta.focus(), 0); }
      else { const v = E('div', 'nt-view'); v.append(render(cur.text, { has, go: n => open(n), toggle, query: runQuery, mermaid: drawMermaid, board: openBoard })); body.replaceChildren(v); }
      drawBack();
    }
    function setSt(t) { st.textContent = t || (!cur ? '' : !cur.exists ? '새 노트 — 쓰면 저장됩니다' : dirty ? '고치는 중…' : '저장됨 ' + when(cur.mtime)); }
    function drawBack() {
      back.replaceChildren(); const bl = cur.backlinks || [];
      back.hidden = false; back.append(E('div', 't', bl.length ? '이 노트를 가리키는 노트 ' + bl.length : '이 노트를 가리키는 노트 없음 — 다른 노트에 [[' + cur.name + ']] 로 이어 보세요'));
      for (const b of bl) { const x = E('button'); x.append(E('b', '', b.name), E('small', '', (b.lines || []).join(' · '))); x.onclick = () => open(b.name); back.append(x); }
      const ul = cur.unlinked || [];
      if (!ul.length) return;
      back.append(E('div', 't nt-ul', '링크 없는 언급 ' + ul.length + ' — 이름이 [[ ]] 없이 나온 노트'));
      for (const b of ul) {
        const row = E('div', 'nt-ulr'), x = E('button'), lk = E('button', 'nt-lk', '링크로');
        x.append(E('b', '', b.name + (b.count > 1 ? ' ×' + b.count : '')), E('small', '', (b.lines || []).join(' · '))); x.onclick = () => open(b.name);
        lk.title = '「' + b.name + '」 안의 「' + cur.name + '」 을 [[' + cur.name + ']] 로 바꿉니다';
        lk.onclick = async () => {
          await flushSave();
          try { const j = await api({ link: { target: b.name, name: cur.name } }); toast(j.changed + '곳을 링크로 바꿨습니다'); cur = Object.assign(cur, await api({ read: cur.name })); drawEd(); }
          catch (e) { toast(e.message); }
        };
        row.append(x, lk); back.append(row);
      }
    }
    /* 할 일 모음 · 쿼리 — 줄 목록(노트별로), 할 일은 여기서 바로 체크(그 줄 글이 같을 때만) */
    function drawHits(box, items, more, again) {
      box.replaceChildren();
      if (!items.length) { box.append(E('div', 'nt-none', '맞는 줄이 없습니다')); return; }
      let grp = null, gname = null;
      for (const it of items) {
        if (it.name !== gname) { gname = it.name; grp = E('div', 'nt-grp'); const nb = E('button', '', it.name); nb.onclick = () => open(it.name, null, it.line); grp.append(nb); box.append(grp); }
        const row = E('div', 'nt-hit' + (it.task && it.task !== ' ' ? ' done' : '')), sp = E('span');
        if (it.task) {
          const c = E('input'); c.type = 'checkbox'; c.checked = it.task !== ' ';
          c.onclick = async e => {
            e.stopPropagation(); await flushSave();
            try { await api({ toggle: { name: it.name, line: it.line, text: it.text, on: c.checked } });
              if (cur && cur.name.toLowerCase() === it.name.toLowerCase()) Object.assign(cur, await api({ read: cur.name }));
              again(); } catch (er) { toast(er.message); c.checked = !c.checked; }
          };
          row.append(c);
        }
        sp.append(inline(it.text, { has, go: n => open(n) })); row.append(sp); grp.append(row);
      }
      if (more) box.append(E('div', 'nt-none', '더 있습니다 — 앞의 것만 보입니다'));
    }
    async function runQuery(qq, box) {
      try { const j = await api({ query: qq }); if (box.isConnected) drawHits(box, j.items || [], j.more, () => drawEd()); }
      catch (e) { box.replaceChildren(E('div', 'nt-none', e.message)); }
    }
    async function showTasks() {
      await flushSave(); cur = null; mode = 'view'; try { localStorage.removeItem('dnc-note'); } catch (e) {}
      head.hidden = true; back.hidden = true; drawList();
      const w = E('div', 'nt-tasks'), list = E('div', 'nt-hits'); list.append(E('div', 'nt-none', '모으는 중…'));
      w.append(E('h2', '', '할 일 모음'), E('div', 'nt-none', '모든 노트의 안 끝난 - [ ] — 최근 고친 노트 먼저, 체크하면 그 노트에 저장'), list);
      body.replaceChildren(w);
      try { const j = await api({ tasks: 1 }); if (list.isConnected && !cur) drawHits(list, j.tasks || [], j.more, showTasks); }
      catch (e) { list.replaceChildren(E('div', 'nt-none', e.message)); }
    }

    /* ◇ Mermaid — 처음 쓸 때만 vendor/mermaid 를 읽는다. 그린 SVG 는 크기를 박아 <img> 로(스크립트·링크가 화면에 안 닿게) */
    let mmLoad = null, mmN = 0, mmTheme = '';
    const PAPER = { primaryColor: '#fbf7ee', primaryTextColor: '#2b2722', primaryBorderColor: '#6b6258', lineColor: '#7a7166', secondaryColor: '#efe5cf', tertiaryColor: '#f7f3ea', edgeLabelBackground: '#f7f3ea', fontSize: '15px' };   // 「종이 노트」 결
    function mermaidLib() {
      if (window.mermaid) return Promise.resolve(window.mermaid);
      if (!mmLoad) mmLoad = new Promise((res, rej) => { const sc = E('script'); sc.src = '/vendor/mermaid/mermaid.min.js'; sc.onload = () => window.mermaid ? res(window.mermaid) : rej(new Error('mermaid 를 읽지 못했습니다')); sc.onerror = () => { mmLoad = null; rej(new Error('mermaid 를 받지 못했습니다')); }; document.head.append(sc); });
      return mmLoad;
    }
    function darkBg() {                                            // 투명(rgba …, 0)은 건너뛰고 위로 올라가며 실제 바탕색을 찾는다
      for (let el = root; el; el = el.parentElement) {
        const m = /rgba?\((\d+)\D+(\d+)\D+(\d+)(?:\D+([\d.]+))?/.exec(getComputedStyle(el).backgroundColor || '');
        if (m && (m[4] === undefined || +m[4] > 0)) return (+m[1] * 0.3 + +m[2] * 0.59 + +m[3] * 0.11) < 110;
      }
      return false;
    }
    async function drawMermaid(src, box) {
      const id = 'ntmm' + (++mmN);
      try {
        const mm = await mermaidLib(), theme = darkBg() ? 'dark' : 'neutral';
        if (mmTheme !== theme) { mm.initialize({ startOnLoad: false, securityLevel: 'strict', theme: theme === 'dark' ? 'dark' : 'base', themeVariables: theme === 'dark' ? {} : PAPER, htmlLabels: false, flowchart: { htmlLabels: false }, fontFamily: '"Malgun Gothic", "Apple SD Gothic Neo", sans-serif' }); mmTheme = theme; }
        const r = await mm.render(id, src);
        const doc = new DOMParser().parseFromString(r.svg, 'image/svg+xml'), sv = doc.documentElement;
        const vb = (sv.getAttribute('viewBox') || '').split(/[\s,]+/).map(Number);
        if (vb.length === 4 && vb[2] > 0) { sv.setAttribute('width', Math.ceil(vb[2])); sv.setAttribute('height', Math.ceil(vb[3])); }
        sv.removeAttribute('style');
        const img = new Image(); img.alt = '다이어그램'; img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(new XMLSerializer().serializeToString(sv));
        if (vb.length === 4 && vb[2] > 0) img.style.width = Math.ceil(vb[2]) + 'px';
        box.replaceChildren(img);
      } catch (e) {
        for (const x of [id, 'd' + id, 'i' + id]) { const el = document.getElementById(x); if (el) el.remove(); }
        const pre = E('pre'), code = E('code'); code.textContent = src; pre.append(code);
        box.replaceChildren(E('div', 'nt-none', '다이어그램을 그리지 못했습니다 — ' + String(e && (e.message || e.str) || e).split('\n')[0].slice(0, 200)), pre);
      }
    }
    /* 🖍 화이트보드 — 블록 줄(from~to)을 새 JSON 으로 바꿔 저장 */
    function openBoard(from, to, bd) {
      if (!window.Board || !cur) return;
      const c = cur;
      window.Board.edit(bd || {}, { onSave: data => {
        if (c !== cur) { toast('다른 노트를 열어서 저장하지 못했습니다'); return; }
        const ls = cur.text.split('\n');
        if (!/^```\s*board/i.test((ls[from] || '').trim())) { toast('노트가 바뀌어 넣을 곳을 찾지 못했습니다'); return; }
        ls.splice(from, Math.max(1, to - from + 1), '```board', window.Board.dump(data), '```');
        cur.text = ls.join('\n'); queueSave(); drawEd();
      } });
    }
    function insertBlock(block) {                                  // 고치는 중이면 커서 줄 다음에, 보기면 끝에 — 블록 첫 줄 번호를 돌려준다
      if (!cur) return -1;
      let text = cur.text, at = text.length;
      if (mode === 'edit') { const e = text.indexOf('\n', ta.selectionEnd); at = e < 0 ? text.length : e; }
      const before = text.slice(0, at), lead = !before ? '' : before.endsWith('\n\n') ? '' : before.endsWith('\n') ? '\n' : '\n\n';
      const ins = lead + block + '\n', from = (before + lead).split('\n').length - 1;
      cur.text = before + ins + text.slice(at); if (mode === 'edit') { ta.value = cur.text; const p = (before + ins).length; ta.setSelectionRange(p, p); }
      queueSave(); return from;
    }
    bBoard.onclick = () => { const from = insertBlock('```board\n' + window.Board.dump({}) + '\n```'); if (from < 0) return; mode = 'view'; drawEd(); openBoard(from, from + 2, null); };
    bMm.onclick = () => {
      const tmpl = 'flowchart LR\n  A[주문 받음] --> B{재고 있음?}\n  B -- 예 --> C[출고]\n  B -- 아니오 --> D[취소 알림]';
      const from = insertBlock('```mermaid\n' + tmpl + '\n```'); if (from < 0) return;
      mode = 'edit'; drawEd();
      setTimeout(() => { const ls = cur.text.split('\n'); let p = 0; for (let k = 0; k <= from; k++) p += ls[k].length + 1; ta.focus(); ta.setSelectionRange(p, p + tmpl.length); }, 0);
      toast('흐름도 틀을 넣었습니다 — 고친 뒤 「보기」(Ctrl+E)에서 그림으로');
    };

    function queueSave() { dirty = true; setSt(); clearTimeout(timer); timer = setTimeout(save, 700); }
    async function save() {
      clearTimeout(timer); timer = null;
      if (!cur || !dirty) return;
      if (saving) { await saving; if (!dirty) return; }
      const c = cur, text = c.text;
      saving = (async () => {
        try {
          const j = await api({ save: { name: c.name, text, base: c.exists ? c.mtime : 0 } });
          const fresh = !c.exists; c.exists = true; c.mtime = j.mtime; c.name = j.name;
          if (c === cur && c.text === text) dirty = false;
          if (c === cur) { bDel.hidden = bOut.hidden = false; setSt(); }
          const i = notes.findIndex(n => n.name.toLowerCase() === c.name.toLowerCase()), it = { name: c.name, mtime: j.mtime, summary: (text.split('\n').find(s => s.trim()) || '').replace(/^#+\s*/, '').slice(0, 80) };
          if (!q.value.trim()) { if (i >= 0) notes.splice(i, 1); notes.unshift(it); } else if (i >= 0) Object.assign(notes[i], it); if (fresh) names.add(c.name.toLowerCase());
          drawList();
        } catch (e) { toast(e.message); setSt('저장 못 함 — ' + e.message); }
      })();
      await saving; saving = null;
      if (dirty && cur === c && !timer) queueSave();
    }
    async function flushSave() { if (timer || dirty) await save(); }
    function toggle(lineNo, on) {
      const ls = cur.text.split('\n'); ls[lineNo] = ls[lineNo].replace(/\[( |x|X)\]/, on ? '[x]' : '[ ]');
      cur.text = ls.join('\n'); queueSave(); drawEd();
    }

    ta.oninput = () => { cur.text = ta.value; queueSave(); suggest(); };
    ta.onblur = () => setTimeout(() => { sug.hidden = true; }, 150);
    let sugItems = [], sugAt = 0;
    function suggest() {
      const before = ta.value.slice(0, ta.selectionStart), m = /\[\[([^\[\]|\n]*)$/.exec(before);
      if (!m) { sug.hidden = true; return; }
      const w = m[1].trim().toLowerCase();
      sugItems = notes.map(n => n.name).filter(n => n !== cur.name && (!w || n.toLowerCase().includes(w))).slice(0, 8);
      if (m[1].trim() && !sugItems.some(n => n.toLowerCase() === w)) sugItems.push(m[1].trim() + '\u0000');
      if (!sugItems.length) { sug.hidden = true; return; }
      sugAt = 0; drawSug();
    }
    function drawSug() {
      sug.replaceChildren();
      sugItems.forEach((n, k) => { const nw = n.endsWith('\u0000'), d = E('div', k === sugAt ? 'on' : '', nw ? n.slice(0, -1) : n); if (nw) d.append(E('small', '', '새 노트'));
        d.onmousedown = e => { e.preventDefault(); pickSug(k); }; sug.append(d); });
      sug.style.top = (head.offsetHeight + 40) + 'px'; sug.hidden = false;
    }
    function pickSug(k) {
      const name = sugItems[k].replace('\u0000', ''), pos = ta.selectionStart, before = ta.value.slice(0, pos), after = ta.value.slice(pos);
      const start = before.lastIndexOf('[['), tail = after.startsWith(']]') ? after.slice(2) : after;
      ta.value = before.slice(0, start) + '[[' + name + ']]' + tail; const c = start + name.length + 4; ta.setSelectionRange(c, c);
      sug.hidden = true; cur.text = ta.value; queueSave();
    }
    ta.onkeydown = e => {
      if (!sug.hidden) {
        if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); sugAt = (sugAt + (e.key === 'ArrowDown' ? 1 : sugItems.length - 1)) % sugItems.length; drawSug(); return; }
        if (e.key === 'Enter' || e.key === 'Tab') { e.preventDefault(); pickSug(sugAt); return; }
        if (e.key === 'Escape') { e.preventDefault(); sug.hidden = true; return; }
      }
      if (e.key === 'Tab') {                                       // 목록 들여쓰기
        e.preventDefault(); const s = ta.selectionStart, ls = ta.value.lastIndexOf('\n', s - 1) + 1;
        if (e.shiftKey) { if (ta.value.startsWith('  ', ls)) { ta.value = ta.value.slice(0, ls) + ta.value.slice(ls + 2); ta.setSelectionRange(Math.max(ls, s - 2), Math.max(ls, s - 2)); } }
        else { ta.value = ta.value.slice(0, ls) + '  ' + ta.value.slice(ls); ta.setSelectionRange(s + 2, s + 2); }
        cur.text = ta.value; queueSave(); return;
      }
      if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {    // 목록 줄에서 Enter → 다음 줄도 같은 머리표, 빈 머리표면 목록 끝
        const s = ta.selectionStart, ls = ta.value.lastIndexOf('\n', s - 1) + 1, line = ta.value.slice(ls, s), m = /^(\s*)([-*+]|\d+[.)])\s+(\[[ xX]\]\s+)?/.exec(line);
        if (m && ta.selectionEnd === s) {
          e.preventDefault();
          if (line.trim() === m[0].trim()) { ta.value = ta.value.slice(0, ls) + ta.value.slice(s); ta.setSelectionRange(ls, ls); }
          else { let mk = m[2]; const n = /^(\d+)([.)])$/.exec(mk); if (n) mk = (+n[1] + 1) + n[2];
            const ins = '\n' + m[1] + mk + ' ' + (m[3] ? '[ ] ' : ''); ta.value = ta.value.slice(0, s) + ins + ta.value.slice(s); ta.setSelectionRange(s + ins.length, s + ins.length); }
          cur.text = ta.value; queueSave();
        }
      }
    };

    bMode.onclick = () => { mode = mode === 'view' ? 'edit' : 'view'; sug.hidden = true; drawEd(); };
    nameIn.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); nameIn.blur(); } if (e.key === 'Escape') { nameIn.value = cur.name; nameIn.blur(); } };
    nameIn.onblur = async () => {
      const nv = nameIn.value.trim(); if (!cur || !nv || nv === cur.name) { if (cur) nameIn.value = cur.name; return; }
      if (!cur.exists) { cur.name = nv; queueSave(); return; }
      if (!await renameAct(cur.name, nv) && cur) nameIn.value = cur.name;
    };
    bDel.onclick = () => cur && cur.exists && removeNotes([cur.name]);
    function today() {
      const d = new Date(), name = dayName(d), ths = (opts.threads ? opts.threads() : []) || [];
      const done = ths.filter(t => t.status === 'done' && t.ts && new Date(t.ts * 1000).toDateString() === d.toDateString()).slice(0, 20);
      const tmpl = '# ' + name + ' (' + WEEK[d.getDay()] + ')\n\n## 할 일\n- [ ] \n\n## 메모\n\n' + (done.length ? '## 오늘 끝낸 일 (D&C)\n' + done.map(t => '- ' + (t.no ? 'T' + t.no + ' ' : '') + String(t.title || '').trim()).join('\n') + '\n' : '');
      open(name, tmpl);
    }
    const out = async body => { await flushSave(); try { const j = await opts.api('/api/export', body); toast('내보냈습니다 — ' + String(j.path || '').split(/[\\/]/).pop() + (j.count ? ' (노트 ' + j.count + '개)' : '')); } catch (e) { toast(e.message); } };
    bOut.onclick = () => cur && cur.exists && out({ note: cur.name });
    bAll.onclick = () => out({ notes_all: 1 });
    bToday.onclick = today;
    bTasks.onclick = showTasks;
    bNew.onclick = () => { let n = '새 노트', k = 2; while (has(n)) n = '새 노트 ' + k++; open(n).then(() => { mode = 'edit'; drawEd(); nameIn.focus(); nameIn.select(); }); };
    bX.onclick = () => opts.close && opts.close();
    q.oninput = () => { clearTimeout(q.t); q.t = setTimeout(loadList, 200); };
    const onKey = e => {
      if (!alive || !root.isConnected || root.offsetParent === null) return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'e' && cur) { e.preventDefault(); bMode.click(); }
      else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's' && cur) { e.preventDefault(); save(); }
      else if (e.altKey && e.key.toLowerCase() === 'd') { e.preventDefault(); today(); }
    };
    document.addEventListener('keydown', onKey);
    const onLeave = () => { if (dirty) save(); };
    window.addEventListener('beforeunload', onLeave);

    const ready = loadList().then(() => {                           // 처음 열 노트까지 다 연 뒤에 풀린다(오늘 노트가 그 뒤에 열리게)
      let last = opts.start; if (!last) try { last = localStorage.getItem('dnc-note'); } catch (e) {}
      if (last && (opts.start || has(last))) return open(last); drawEd();
    });
    return {
      stop() { alive = false; flushSave(); document.removeEventListener('keydown', onKey); window.removeEventListener('beforeunload', onLeave); },
      open, today, ready, tasks: showTasks,
    };
  }
  window.Notes = { mount, render };
})();
