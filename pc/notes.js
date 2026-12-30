/* 📝 노트(12-03, 메신저 정리 묶음 ② — 옵시디언 결). ui.html 이 Notes.mount(host, opts) 로 띄우고 .stop() 으로 닫는다.
   opts = {api: (path, body) => JSON, toast: 글 => 알림, threads: () => 대화 목록, openThread: key => 그 대화, close: () => 닫기, start: 처음 열 노트 이름}
   - 노트 = 이 PC 의 DispatchChat\notes\<이름>.md (서버 notes.py, POST /api/notes — 토큰 있는 요청만).
   - 보기(마크다운) ↔ 고치기(Ctrl+E). 고치면 0.7초 뒤 저절로 저장. [[ 를 치면 노트 이름 추천.
   - [[링크]] 를 누르면 그 노트(없으면 새로 — 쓰면 만들어진다). 아래에 「이 노트를 가리키는 노트」(백링크).
   - 오늘 노트(Alt+D) = 2026-12-03 같은 이름, 처음엔 할 일·메모·오늘 끝낸 일(D&C 대화) 틀.
   - 보기에서 - [ ] 칸을 누르면 바로 체크하고 저장. HTML 은 그리지 않는다(글자만 — 붙여 넣은 글이 화면을 못 건드리게).
   - 12-14 Logseq 결(기능만): 「할 일 모음」(모든 노트의 안 끝난 - [ ]) · {{query #태그}} 줄 = 맞는 줄 모아 보기 ·
     백링크 아래 「링크 없는 언급」(이름이 [[ ]] 없이 나온 곳, 「링크로」 누르면 [[이름]] 으로).
   - 12-15 그림: ```mermaid 블록 = 다이어그램(vendor/mermaid, MIT — 그린 SVG 는 <img> 로 넣어 글이 화면을 못 건드리게) ·
     ```board 블록 = 화이트보드(board.js, JSON 한 줄) — 보기에서 「🖍 그리기」·두 번 누르기로 편집. 머리 「🖍 화이트보드」「◇ 다이어그램」 으로 넣기.
   - 12-30 표·콜아웃·속성·끼워 넣기(![[노트#제목]])·그림(![[그림.png]], 붙여 넣으면 notes/첨부/) · 폴더(업무/회의) · 개요 · 빠른 열기(Ctrl+O) ·
     앞뒤로(Alt+←→) · 태그 누르면 모아 보기 · 찾은 줄로 · 지난 판 · 밖에서 고치면 저절로 새로, 부딪치면 내 글은 「(내가 쓴 것)」 으로 따로 ·
     고치는 글은 모두 put() 으로 넣는다(Ctrl+Z 가 살아 있게 — ta.value 에 바로 쓰지 말 것). */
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
.nt-head{display:flex;flex-wrap:wrap;align-items:center;gap:6px;padding:8px 14px 6px;border-bottom:1px solid var(--line)}
.nt-name{flex:1 1 240px;min-width:0;border:1px solid transparent;background:none;color:var(--text);font-family:var(--display);font-size:20px;padding:2px 4px}
.nt-name:hover,.nt-name:focus{border-color:var(--line);background:var(--solid);outline:none}
.nt-st{font-size:11.5px;color:var(--muted);white-space:nowrap}
.nt-body{flex:1;min-height:0;overflow:auto}
.nt-ta{display:block;width:100%;height:100%;box-sizing:border-box;border:0;resize:none;background:var(--bg);color:var(--text);padding:14px 18px;font:14px/1.65 ui-monospace,"D2Coding",Consolas,"Malgun Gothic",monospace;outline:none;tab-size:2}
.nt-view [data-l]{scroll-margin-top:8px}
textarea.nt-ta{max-height:none;min-height:0;border-radius:0;box-shadow:none}
.nt-view{padding:14px 22px 30px;font-size:14.5px;line-height:1.7;max-width:820px;word-break:break-word}
.nt-view h1,.nt-view h2,.nt-view h3,.nt-view h4{font-family:var(--display);margin:.9em 0 .35em;line-height:1.3}
.nt-view h1{font-size:22px}.nt-view h2{font-size:18px;border-bottom:1px solid var(--line);padding-bottom:2px}.nt-view h3{font-size:16px}.nt-view h4{font-size:14.5px}
.nt-view p{margin:.45em 0}.nt-view ul,.nt-view ol{margin:.3em 0;padding-left:1.5em}
.nt-view li.task{list-style:none;margin-left:-1.3em}.nt-view li.task input{margin-right:6px;vertical-align:-1px;cursor:pointer}
.nt-view li.task>ul,.nt-view li.task>ol{margin-left:1.3em}
.nt-view li.task.done>span{color:var(--muted);text-decoration:line-through}
.nt-view blockquote{margin:.5em 0;padding:2px 12px;border-left:3px solid var(--line);color:var(--muted)}
.nt-view pre{background:var(--solid);border:1px solid var(--line);padding:8px 10px;overflow:auto;font-size:13px}
.nt-view code{font-family:ui-monospace,"D2Coding",Consolas,monospace;font-size:.92em;background:var(--solid);padding:0 3px}
.nt-view pre code{background:none;padding:0}
.nt-view hr{border:0;border-top:1px solid var(--line);margin:1em 0}
.nt-view a{color:var(--accent);text-decoration:underline;text-underline-offset:2px;cursor:pointer}
.nt-view a.wl{text-decoration:none;border-bottom:1px solid var(--accent)}
.nt-view a.wl.new{border-bottom-style:dashed;color:var(--muted)}
.nt-view .tag{color:var(--muted);font-size:.92em}.nt-view .tag[role=link]{cursor:pointer;border-bottom:1px dotted var(--line)}.nt-view .tag[role=link]:hover{color:var(--text)}
.nt-view h5,.nt-view h6{font-size:13.5px;margin:.8em 0 .3em}.nt-view li>p{margin:.2em 0}.nt-view mark{background:color-mix(in srgb,#e3b341 45%,transparent);color:inherit;padding:0 1px}
.nt-view .nt-pic{max-width:100%;height:auto;vertical-align:middle}
.nt-view .nt-tb{overflow-x:auto;margin:.6em 0}.nt-view table{border-collapse:collapse;font-size:13.5px}.nt-view th,.nt-view td{border:1px solid var(--line);padding:4px 10px;text-align:left;vertical-align:top}.nt-view th{background:var(--solid);font-weight:600}
.nt-view .nt-prop{border:1px solid var(--line);background:var(--solid);padding:6px 10px;margin-bottom:.8em;font-size:12.5px}.nt-prop>div{display:flex;gap:10px}.nt-prop b{font-weight:600;color:var(--muted);min-width:70px}.nt-prop span{min-width:0}
.nt-view .nt-call{--k:var(--spine);margin:.6em 0;border:1px solid var(--line);border-left:4px solid var(--k);background:var(--solid);padding:7px 12px}.nt-call>.ct{font-weight:600;color:var(--k)}.nt-call>summary.ct{cursor:pointer}
.nt-call.k-warning,.nt-call.k-caution,.nt-call.k-attention,.nt-call.k-question,.nt-call.k-help,.nt-call.k-faq{--k:#9a6a00}.nt-call.k-danger,.nt-call.k-error,.nt-call.k-bug,.nt-call.k-failure,.nt-call.k-fail,.nt-call.k-missing{--k:var(--bad)}.nt-call.k-tip,.nt-call.k-hint,.nt-call.k-success,.nt-call.k-check,.nt-call.k-done{--k:#4d7a3a}
.nt-view .nt-emb{border-left:3px solid var(--line);padding:2px 0 2px 14px;margin:.6em 0}.nt-emb>.eh{display:inline-block;font-size:12px;color:var(--muted)}
.nt-view pre{position:relative}.nt-cp{position:absolute;right:4px;top:4px;border:1px solid var(--line);background:var(--bg);color:var(--muted);font:inherit;font-size:11.5px;padding:1px 7px;opacity:0;cursor:pointer}.nt-view pre:hover .nt-cp,.nt-cp:focus-visible{opacity:1}
.nt-flash{animation:ntfl 1.6s ease-out}@keyframes ntfl{0%,40%{background:color-mix(in srgb,var(--spine) 22%,transparent)}}@media (prefers-reduced-motion:reduce){.nt-flash{animation:none;outline:1px solid var(--spine)}}
.nt-dir{display:flex;gap:6px;width:100%;border:0;background:none;color:var(--muted);font:inherit;font-size:12px;padding:7px 6px 3px;cursor:pointer;text-align:left}.nt-dir:hover{color:var(--text)}.nt-dir span{margin-left:auto}
.nt-more{width:100%;margin:6px 0}
.nt-ol{position:absolute;right:14px;top:46px;z-index:15;width:270px;max-height:62%;overflow:auto;background:var(--solid);border:1px solid var(--rule);box-shadow:0 4px 14px rgba(0,0,0,.12);padding:6px 0}
.nt-ol button{display:block;width:100%;text-align:left;border:0;background:none;color:var(--text);font:inherit;font-size:13px;padding:4px 12px;cursor:pointer;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.nt-ol button:hover,.nt-ol button:focus-visible{background:var(--soft)}
.nt-qk{border:1px solid var(--rule);background:var(--bg);color:var(--text);padding:10px;width:min(520px,92vw);margin-top:12vh}.nt-qk::backdrop{background:rgba(0,0,0,.25)}
.nt-qk input{width:100%;box-sizing:border-box;border:1px solid var(--line);background:var(--solid);color:var(--text);font:inherit;font-size:15px;padding:7px 9px}.nt-qk div div{padding:6px 9px;cursor:pointer;font-size:13.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.nt-qk div div.on{background:var(--spine);color:var(--onspine)}.nt-qk small{opacity:.7;margin-left:8px}
.nt-old{white-space:pre-wrap;word-break:break-word;max-height:180px;overflow:auto;font-size:12.5px;border-left:3px solid var(--line);padding-left:10px;margin:4px 0 10px;color:var(--muted)}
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
  const ESC = '\\\\[\\\\`*_{}\\[\\]()#+\\-.!~=|<>]';
  const RX = new RegExp([
    '(' + ESC + ')',                                                                          // 1 \* 그대로
    '(`+)(?!`)([^\\n]*?[^`\\n])\\2(?!`)',                                                      // 2·3 `코드`
    '(!?\\[\\[[^\\[\\]\\n]+\\]\\])',                                                           // 4 [[링크]] ![[끼움]]
    '(!?)\\[([^\\]\\n]*)\\]\\(<?([^\\s()<>]+(?:\\([^\\s()]*\\)[^\\s()<>]*)?|[^()<>\\n]+\\.\\w{3,4})>?(?:\\s+"[^"\\n]*")?\\)',   // 5·6·7 [글](주소) ![글](그림)
    '(https?:\\/\\/[^\\s<>()]+[^\\s<>().,!?\'"*_~=])',                                           // 8 주소
    '\\*\\*(?=\\S)((?:[^*\\n]|\\*(?!\\*)[^*\\n]+\\*(?!\\*))+?)\\*\\*',                          // 9 **굵게**(속에 *기울임* 가능)
    '(?<![\\w가-힣])__(?=\\S)([^_\\n]+)__(?![\\w가-힣])',                                        // 10 __굵게__
    '~~(?=\\S)([^~\\n]+)~~',                                                                   // 11
    '==(?=\\S)([^=\\n]+)==',                                                                   // 12
    '\\*(?=[^\\s*])([^*\\n]*[^\\s*])\\*(?!\\*)',                                                // 13
    '(?<![\\w가-힣])_(?=[^\\s_])([^_\\n]*[^\\s_])_(?![\\w가-힣])',                               // 14 _기울임_ (snake_case 는 그대로)
    '((?:^|(?<=\\s))#[0-9A-Za-z가-힣ㄱ-ㅎㅏ-ㅣ_\\-/]*[A-Za-z가-힣ㄱ-ㅎㅏ-ㅣ_\\-/][0-9A-Za-z가-힣ㄱ-ㅎㅏ-ㅣ_\\-/]*)',   // 15 #태그(숫자만은 아님)
  ].join('|'), 'g');
  const PIC = /\.(png|jpe?g|gif|webp|bmp|svg)$/i;
  function inline(text, ctx) {
    const frag = document.createDocumentFragment(), rx = new RegExp(RX.source, 'g');
    const wrap = (t, s) => { const b = E(t); b.append(inline(s, ctx)); frag.append(b); };
    let at = 0, m;
    while ((m = rx.exec(text))) {
      if (m.index > at) frag.append(text.slice(at, m.index));
      const s = m[0];
      if (m[1]) frag.append(s[1]);
      else if (m[2]) frag.append(E('code', '', m[3].length > 2 && /^ .* $/.test(m[3]) ? m[3].slice(1, -1) : m[3]));
      else if (m[4]) {
        const emb = s[0] === '!', w = WL.exec(s.replace(/\\\|/g, '|')), name = w ? w[1].trim() : '', sub = w && w[2] ? w[2].slice(1).trim() : '', label = w && w[3];
        if (!w) { const h = /^!?\[\[#([^|\]]+)(?:\|([^\]]*))?\]\]$/.exec(s); if (!h || !ctx.go) frag.append(s); else { const a = E('a', 'wl', h[2] || h[1]); a.onclick = e => { e.preventDefault(); ctx.go('', h[1].trim()); }; frag.append(a); } }
        else if (emb && PIC.test(name)) frag.append(picture(name, label, ctx));
        else {
          const a = E('a', 'wl' + (ctx.has(name) ? '' : ' new'), label || name.split('/').pop() + (sub ? ' › ' + sub : ''));
          a.title = ctx.has(name) ? name + (sub ? '#' + sub : '') : name + ' — 아직 없는 노트(누르면 새로)'; a.tabIndex = 0;
          a.onclick = e => { e.preventDefault(); e.stopPropagation(); ctx.go(name, sub); }; a.onkeydown = e => { if (e.key === 'Enter') a.onclick(e); }; frag.append(a);
        }
      } else if (m[7]) {
        const url = m[7];
        if (m[5] && !/^\w+:/.test(url) && PIC.test(url)) { let u = url; try { u = decodeURIComponent(url); } catch (e) {} frag.append(picture(u, '', ctx, m[6])); }
        else if (/^https?:\/\//i.test(url)) { const a = E('a', '', (m[5] ? '🖼 ' : '') + (m[6] || url)); a.href = url; a.target = '_blank'; a.rel = 'noopener noreferrer'; frag.append(a); }   // 바깥 그림은 저절로 받지 않는다 — 링크로만
        else if (/\.md(#.*)?$/i.test(url) && !/^\w+:/.test(url)) { let u = url; try { u = decodeURIComponent(url); } catch (e) {} const k = u.replace(/^\.\//, '').split('#'), n = k[0].replace(/\.md$/i, ''), a = E('a', 'wl' + (ctx.has(n) ? '' : ' new'), m[6] || n); a.onclick = e => { e.preventDefault(); ctx.go(n, k[1] || ''); }; frag.append(a); }
        else frag.append(s);
      } else if (m[8]) { const a = E('a', '', s); a.href = s; a.target = '_blank'; a.rel = 'noopener noreferrer'; frag.append(a); }
      else if (m[9] || m[10]) wrap('b', m[9] || m[10]);
      else if (m[11]) wrap('s', m[11]);
      else if (m[12]) wrap('mark', m[12]);
      else if (m[13] || m[14]) wrap('i', m[13] || m[14]);
      else if (m[15]) { const t = E('span', 'tag', s); if (ctx.tag) { t.tabIndex = 0; t.setAttribute('role', 'link'); t.title = s + ' 가 붙은 노트 모아 보기'; t.onclick = e => { e.stopPropagation(); ctx.tag(s); }; t.onkeydown = e => { if (e.key === 'Enter') t.onclick(e); }; } frag.append(t); }
      at = m.index + s.length;
    }
    if (at < text.length) frag.append(text.slice(at));
    return frag;
  }
  function picture(name, size, ctx, alt) {
    const img = E('img', 'nt-pic'); img.alt = alt || name; const z = /^(\d+)(?:x(\d+))?$/.exec(String(size || '').trim());
    if (z) { img.width = +z[1]; if (z[2]) img.height = +z[2]; }
    if (ctx.image) ctx.image(name).then(u => { img.src = u; }, e => img.replaceWith(E('span', 'nt-none', '그림을 못 불러옴 — ' + e.message)));
    return img;
  }
  /* 맨 앞 --- 속성 → {end: 본문 첫 줄, rows: [[이름, 값들]]} — 서버 notes.front 와 같은 규칙 */
  function frontOf(lines) {
    if (lines[0] !== '---') return null;
    let end = 0; for (let i = 1; i < Math.min(lines.length, 400); i++) if (/^(---|\.\.\.)\s*$/.test(lines[i])) { end = i; break; }
    if (!end) return null;
    const rows = [];
    for (const x of lines.slice(1, end)) {
      if (!x.trim() || x[0] === '#') continue;
      const m = /^([^\s:][^:]*):\s*(.*)$/.exec(x), li = /^\s*-\s+(.*)$/.exec(x), un = s => s.trim().replace(/^(["'])(.*)\1$/, '$2');
      if (li && rows.length) rows[rows.length - 1][1].push(un(li[1]));
      else if (m) { const v = m[2].trim(), arr = /^\[(.*)\]$/.exec(v); rows.push([m[1].trim(), (arr ? arr[1].split(',') : v ? (/^tags?$/i.test(m[1].trim()) ? v.split(/[,\s]+/) : [v]) : []).map(un).filter(Boolean)]); }
      else if (!/^\s/.test(x)) return null;
    }
    return { end: end + 1, rows };
  }
  const FENCE = /^(\s*)(`{3,}|~{3,})\s*([^\s`]*)/, ITEM = /^(\s*)([-*+]|\d{1,9}[.)])(?:\s+(.*)|\s*)$/, HR = /^\s*(-\s*-\s*-[-\s]*|\*\s*\*\s*\*[*\s]*|_\s*_\s*_[_\s]*)$/;
  const width = s => { let n = 0; for (const c of s) n += c === '\t' ? 4 - n % 4 : 1; return n; };
  const cells = ln => { const s = ln.trim().replace(/^\|/, '').replace(/(^|[^\\])\|$/, '$1'), out = []; let c = '', q = false; for (let i = 0; i < s.length; i++) { if (s[i] === '\\' && s[i + 1] === '|') { c += q || /\[\[[^\]]*$/.test(c) ? '|' : '\\|'; i++; } else if (s[i] === '|' && !q) { out.push(c.trim()); c = ''; } else { if (s[i] === '`') q = !q; c += s[i]; } } out.push(c.trim()); return out; };
  const TSEP = /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/;
  const CALL = { note: '메모', abstract: '요약', summary: '요약', tldr: '요약', info: '안내', todo: '할 일', tip: '도움말', hint: '도움말', important: '중요', success: '됨', check: '됨', done: '됨', question: '질문', help: '질문', faq: '질문', warning: '주의', caution: '주의', attention: '주의', failure: '안 됨', fail: '안 됨', missing: '없음', danger: '위험', error: '오류', bug: '버그', example: '보기', quote: '인용', cite: '인용' };
  /* src → 화면. base = 이 글이 노트의 몇째 줄부터인가(인용·목록 속을 다시 그릴 때) — 덩이마다 data-l 에 노트 줄 번호를 단다 */
  function render(src, ctx, base) {
    const out = E('div'), top = base === undefined, lines = Array.isArray(src) ? src : src.split(/\r?\n/);
    base = base || 0; let i = 0, para = null;
    const put = (e, ln) => { e.dataset.l = base + ln; out.append(e); return e; };
    const fr = top ? frontOf(lines) : null;
    if (fr) {
      i = fr.end; if (fr.rows.length) { const p = put(E('div', 'nt-prop'), 0); for (const [k, v] of fr.rows) { const r = E('div'); r.append(E('b', '', k)); const c = E('span'); for (const x of v) c.append(inline(/^tags?$/i.test(k) ? '#' + x.replace(/^#/, '') : x, ctx), ' '); r.append(c); p.append(r); } }
    }
    while (i < lines.length) {
      const ln = lines[i], t = ln.trim();
      let m;
      if ((m = FENCE.exec(ln))) {                                  // 코드 블록 · ```mermaid 다이어그램 · ```board 화이트보드
        para = null; const lang = m[3].toLowerCase(), from = i, buf = [], close = new RegExp('^\\s*' + m[2][0] + '{' + m[2].length + ',}\\s*$'), ind = m[1].length; i++;
        while (i < lines.length && !close.test(lines[i])) { let x = lines[i++], k = 0; while (k < ind && /[ \t]/.test(x[0] || '')) { x = x.slice(1); k++; } buf.push(x); }
        const to = i, code0 = buf.join('\n'); i++;
        if (lang === 'mermaid' && ctx.mermaid) { const box = put(E('div', 'nt-mm'), from); box.append(E('div', 'nt-none', '그리는 중…')); ctx.mermaid(code0, box); continue; }
        if (lang === 'board' && window.Board) {
          const bd = window.Board.parse(code0), box = put(E('div', 'nt-bd'), from);
          box.append(bd ? window.Board.render(bd) : E('div', 'nt-none', '화이트보드 내용을 읽지 못했습니다 — 「고치기」에서 이 블록을 보세요'));
          if (ctx.board && top) { const b = E('button', 'nt-bdb', '🖍 그리기'); b.title = '화이트보드 고치기 (그림을 두 번 눌러도)'; b.onclick = e => { e.stopPropagation(); ctx.board(from, to, bd); }; box.append(b); box.ondblclick = () => ctx.board(from, to, bd); }
          continue;
        }
        const pre = put(E('pre'), from), code = E('code'); code.textContent = code0; pre.append(code);
        if (code0) { const cp = E('button', 'nt-cp', '복사'); cp.onclick = () => { navigator.clipboard.writeText(code0).then(() => { cp.textContent = '복사함'; setTimeout(() => { cp.textContent = '복사'; }, 1200); }, () => {}); }; pre.append(cp); }
        continue;
      }
      if (!t) { para = null; i++; continue; }
      if ((m = /^%%/.exec(t))) { para = null; if (/^%%.*%%$/.test(t) && t.length > 3) { i++; continue; } let j = i + 1; while (j < lines.length && !/%%\s*$/.test(lines[j])) j++; if (j < lines.length) { i = j + 1; continue; } }   // %%적어 둔 말%% — 안 보임
      if ((m = /^\{\{\s*(?:query|쿼리)\s+(.+?)\s*\}\}$/i.exec(t))) {     // {{query #태그}} — 맞는 줄 모아 보기
        para = null; const box = put(E('div', 'nt-q'), i), h = E('div', 'nt-qh'), list = E('div', 'nt-hits');
        h.append(E('b', '', '쿼리'), E('span', '', m[1])); list.append(E('div', 'nt-none', '찾는 중…')); box.append(h, list);
        if (ctx.query) ctx.query(m[1], list); i++; continue;
      }
      if ((m = /^(#{1,6})\s+(.*?)(?:\s+#+)?$/.exec(t))) { para = null; const h = put(E('h' + m[1].length), i); h.append(inline(m[2], ctx)); i++; continue; }
      if (HR.test(ln)) { para = null; put(E('hr'), i); i++; continue; }
      if (/^>/.test(t)) {
        para = null; const from = i, buf = [];
        while (i < lines.length && /^\s*>/.test(lines[i])) buf.push(lines[i++].replace(/^\s*>\s?/, ''));
        const c = /^\[!([\w-]+)\]([+-]?)\s*(.*)$/.exec(buf[0].trim()), sub = { ...ctx, board: null };
        if (c) {
          const kind = CALL[c[1].toLowerCase()] ? c[1].toLowerCase() : 'note', fold = !!c[2], bx = put(E(fold ? 'details' : 'div', 'nt-call k-' + kind), from), hd = E(fold ? 'summary' : 'div', 'ct');
          if (fold) bx.open = c[2] === '+'; hd.append(inline(c[3] || CALL[kind], ctx)); bx.append(hd); if (buf.length > 1) bx.append(render(buf.slice(1), sub, base + from + 1));
        } else { const q = put(E('blockquote'), from); q.append(render(buf, sub, base + from)); }
        continue;
      }
      if (ITEM.test(ln)) { para = null; i = listOf(lines, i, out, ctx, base); continue; }
      if (t.includes('|') && i + 1 < lines.length && lines[i + 1].includes('-') && TSEP.test(lines[i + 1]) && cells(lines[i + 1]).length === cells(ln).length) {
        para = null; const al = cells(lines[i + 1]).map(c => (/^:-+:$/.test(c) ? 'center' : /-:$/.test(c) ? 'right' : '')), w = put(E('div', 'nt-tb'), i), tb = E('table'), n = al.length;
        const row = (ln2, tag, at) => { const tr = E('tr'); tr.dataset.l = base + at; cells(ln2).slice(0, n).forEach((c, k) => { const d = E(tag); if (al[k]) d.style.textAlign = al[k]; d.append(inline(c, ctx)); tr.append(d); }); while (tr.children.length < n) tr.append(E(tag)); return tr; };
        const th = E('thead'), bd = E('tbody'); th.append(row(ln, 'th', i)); i += 2;
        while (i < lines.length && lines[i].trim() && lines[i].includes('|')) bd.append(row(lines[i], 'td', i++)); tb.append(th, bd); w.append(tb); continue;
      }
      if ((m = /^!\[\[([^\[\]|#]+)(#[^\[\]|]*)?(?:\|[^\[\]]*)?\]\]$/.exec(t)) && !PIC.test(m[1].trim()) && ctx.embed) {      // ![[노트]] — 그 노트 글을 이 자리에
        para = null; const box = put(E('div', 'nt-emb'), i), nm = m[1].trim(), sec = (m[2] || '').slice(1).trim(), hd = E('a', 'eh', nm + (sec ? ' › ' + sec : '')), bd = E('div', '');
        hd.onclick = () => ctx.go(nm, sec); box.append(hd, bd); ctx.embed(nm, sec, bd, ctx); i++; continue;
      }
      if (!para) para = put(E('p'), i); else para.append(E('br'));
      const sp = E('span'); sp.dataset.l = base + i; sp.append(inline(t, ctx)); para.append(sp); i++;
    }
    if (top && !out.childNodes.length) out.append(E('p', 'empty', '빈 노트 — 「고치기」(Ctrl+E)로 쓰기 시작'));
    return out;
  }
  /* 목록 하나 — 들여쓴 줄은 그 항목 속으로(다시 render), 번호는 적힌 첫 번호부터 */
  function listOf(lines, i, out, ctx, base) {
    const m0 = ITEM.exec(lines[i]), ind0 = width(m0[1]), num = /\d/.test(m0[2]), list = E(num ? 'ol' : 'ul'); list.dataset.l = base + i;
    if (num && parseInt(m0[2], 10) !== 1) list.start = parseInt(m0[2], 10);
    out.append(list);
    while (i < lines.length) {
      const m = ITEM.exec(lines[i]); if (!m || width(m[1]) < ind0 || (/\d/.test(m[2])) !== num || HR.test(lines[i])) break;
      const li = E('li'), from = i, body = []; li.dataset.l = base + i; i++;
      let blank = 0;
      while (i < lines.length) {                                   // 이 항목에 딸린 줄 — 더 들여쓴 것(빈 줄은 뒤가 들여쓴 줄일 때만)
        const x = lines[i];
        if (!x.trim()) { blank++; i++; body.push(''); continue; }
        const w = width(/^\s*/.exec(x)[0]);
        if (w <= ind0) break;
        body.push(x); blank = 0; i++;
      }
      while (blank > 0) { body.pop(); i--; blank--; }
      const txt = m[3] || '', task = /^\[([^\[\]])\](?:\s+(.*)|)$/.exec(txt);
      if (task) {
        const box = E('input'), sp = E('span'), on = task[1] !== ' '; box.type = 'checkbox'; box.checked = on; box.setAttribute('aria-label', task[2] || '할 일');
        li.className = 'task' + (on ? ' done' : ''); if (ctx.toggle) box.onclick = e => { e.stopPropagation(); ctx.toggle(base + from, box.checked); }; else box.disabled = true;
        sp.append(inline(task[2] || '', ctx)); li.append(box, sp);
      } else li.append(inline(txt, ctx));
      if (body.length) { const cut = Math.min(...body.filter(x => x.trim()).map(x => width(/^\s*/.exec(x)[0]))); const d = render(body.map(x => { let n = 0, k = 0; while (k < x.length && n < cut && /[ \t]/.test(x[k])) { n += x[k] === '\t' ? 4 - n % 4 : 1; k++; } return x.slice(k); }), { ...ctx, board: null }, base + from + 1); li.append(...d.childNodes); }
      list.append(li);
      let j = i; while (j < lines.length && !lines[j].trim()) j++;   // 빈 줄을 사이에 둔 같은 목록 — 번호가 이어지면 한 목록으로
      if (j > i && j < lines.length) { const n = ITEM.exec(lines[j]); if (n && width(n[1]) === ind0 && /\d/.test(n[2]) === num && (!num || parseInt(n[2], 10) === (list.start || 1) + list.children.length)) i = j; else break; }
    }
    return i;
  }

  function mount(host, opts) {
    if (!document.getElementById('nt-css')) { const s = E('style'); s.id = 'nt-css'; s.textContent = CSS; document.head.append(s); }
    const api = b => opts.api('/api/notes', b), toast = opts.toast || (() => {});
    const root = E('div', 'nt'), top = E('div', 'nt-top'), main = E('div', 'nt-main'), listBox = E('div', 'nt-list'), ed = E('div', 'nt-ed');
    const q = E('input'); q.placeholder = '노트 찾기 — 이름·내용·#태그'; q.title = '띄어 쓰면 모두 든 노트 · "그대로" · -빼기 · #태그 · 이름:회의 · 폴더:업무 · /정규식/'; q.type = 'search';
    const bTasks = E('button', 'iconbtn', '할 일 모음'), bToday = E('button', 'iconbtn', '오늘'), bNew = E('button', 'iconbtn', '새 노트'), bQuick = E('button', 'iconbtn', '빠른 열기'), bAll = E('button', 'iconbtn', '모두 내보내기'), bTr = E('button', 'iconbtn', '휴지통'), bX = E('button', 'iconbtn', '닫기');
    bAll.title = '노트 전부를 zip 하나로 — 문서 › D&C 내보내기 폴더에';
    bToday.title = '오늘 노트 — 날짜 이름(Alt+D)'; bNew.title = '새 노트'; bX.title = '노트 닫기';
    bTr.title = '지운 노트 — 되살리거나 완전히 지우기'; bTr.hidden = true;
    bTasks.title = '모든 노트의 안 끝난 - [ ] 할 일을 한곳에';
    top.append(E('h2', '', '노트'), q, E('span', 'sp'), bTasks, bToday, bQuick, bNew, bAll, bTr, bX);
    main.append(listBox, ed); root.append(top, main); host.replaceChildren(root);

    let notes = [], names = new Set(), cur = null, mode = 'view', timer = null, dirty = false, saving = null, alive = true;
    let folded = (() => { try { return new Set(JSON.parse(localStorage.getItem('dnc-note-fold') || '[]')); } catch (e) { return new Set(); } })(), showN = 300, seen = '', tagList = [], trail = [], ahead = [];
    const dirOf = n => n.includes('/') ? n.slice(0, n.lastIndexOf('/')) : '', baseOf = n => n.slice(n.lastIndexOf('/') + 1);
    let picked = new Set(), anchor = '', focusTo = '';                // 여러 개 고르기(Ctrl·Shift) · 목록을 다시 그린 뒤 글쇠가 갈 노트
    const undo = opts.undo || (t => toast(t)), same = (a, b) => a.toLowerCase() === b.toLowerCase();
    const lower = () => { const o = new Set(); for (const n of notes) { o.add(n.name.toLowerCase()); o.add(baseOf(n.name).toLowerCase()); } return o; };   // [[회의]] 는 폴더 속 「업무/회의」 도
    const has = name => names.has(String(name).trim().toLowerCase());

    async function loadList() {
      const asked = q.value.trim();
      try { const j = await api({ list: asked }); if (asked !== q.value.trim()) return; notes = j.notes || []; seen = j.sig || ''; if (!q.value.trim()) names = lower(); bTr.hidden = !j.trash; bTr.textContent = '휴지통 ' + (j.trash || ''); drawList(); }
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
      const find = !!q.value.trim(), groups = new Map([['', []]]);           // 찾을 때는 한 줄로, 평소엔 폴더별(폴더 안은 최근 순)
      if (find) groups.set('', notes); else for (const n of notes) { const d = dirOf(n.name); if (!groups.has(d)) groups.set(d, []); groups.get(d).push(n); }
      const dirs = [...groups.keys()].sort((a, b) => (a === '') - (b === '') || a.localeCompare(b, 'ko')), show = []; let left = showN;
      for (const d of dirs) { const xs = groups.get(d), shut = d && folded.has(d); if (d) show.push({ dir: d, n: xs.length, shut }); if (shut) continue; show.push(...xs.slice(0, Math.max(0, left))); if (xs.length > left) show.push({ more: xs.length - Math.max(0, left), dir: d }); left -= Math.min(left, xs.length); }
      if (!find) notes = dirs.flatMap(d => groups.get(d));                     // Shift 로 고르는 차례 = 보이는 차례
      for (const n of show) {
        if (n.more) { const k = E('button', 'iconbtn nt-more', '더 보기 · ' + n.more + '개'); k.onclick = () => { showN += 500; drawList(); }; listBox.append(k); continue; }
        if (n.dir) { const k = E('button', 'nt-dir', (n.shut ? '▸ ' : '▾ ') + n.dir); k.append(E('span', '', String(n.n))); k.setAttribute('aria-expanded', String(!n.shut)); k.onclick = () => { folded.has(n.dir) ? folded.delete(n.dir) : folded.add(n.dir); try { localStorage.setItem('dnc-note-fold', JSON.stringify([...folded])); } catch (e) {} drawList(); }; listBox.append(k); continue; }
        const row = E('div', 'nt-row'), acts = E('div', 'nt-act'); row.dataset.name = n.name;
        const b = E('button', 'nt-item' + (picked.has(n.name) ? ' pick' : '') + (cur && cur.name.toLowerCase() === n.name.toLowerCase() ? ' on' : ''));
        b.append(E('b', '', find ? n.name : baseOf(n.name)), E('small', '', (n.hit != null && n.hit ? n.hit : n.summary || '') + ' · ' + when(n.mtime)));
        b.onclick = e => {
          if (e.ctrlKey || e.metaKey) { picked.has(n.name) ? picked.delete(n.name) : picked.add(n.name); anchor = n.name; return drawList(); }
          if (e.shiftKey) { const i = Math.max(0, notes.findIndex(x => x.name === (anchor || (cur && cur.name)))), k = notes.indexOf(n); for (const x of notes.slice(Math.min(i, k), Math.max(i, k) + 1)) picked.add(x.name); return drawList(); }
          picked.clear(); anchor = n.name; open(n.name, null, find && n.line >= 0 ? n.line : undefined);
        };
        b.title = n.name + '\nF2 이름 바꾸기 · Delete 지우기 · Ctrl·Shift 로 여러 개';
        b.oncontextmenu = e => { e.preventDefault(); menu(n, e.clientX, e.clientY); };
        b.onkeydown = e => {
          if (e.key === 'Delete') { e.preventDefault(); removeNotes(picked.has(n.name) ? [...picked] : [n.name]); }
          else if (e.key === 'F2') { e.preventDefault(); askName(n.name); }
          else if (e.key === 'Escape' && picked.size) { e.stopPropagation(); picked.clear(); drawList(); }
          else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); const rs = [...listBox.querySelectorAll('.nt-item')], x = rs[rs.indexOf(b) + (e.key === 'ArrowDown' ? 1 : -1)]; if (x) x.focus(); }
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
        ['고치기', async () => { await open(n.name); mode = 'edit'; drawEd(); }], ['이름 바꾸기 · 폴더 옮기기', () => askName(n.name), { key: 'F2' }],
        ['복사본 만들기', async () => { await flushSave(); try { const j = await api({ copy: n.name }); await loadList(); open(j.name); } catch (e) { toast(e.message); } }],
        ['내보내기', () => out({ note: n.name })], null, ['지우기', () => removeNotes([n.name]), { key: 'Delete', bad: true }]]);
    }
    /* 지우기 — 묻지 않고 휴지통으로, 「되돌리기」. 고치던 글은 먼저 저장해 휴지통에도 마지막 글이 남는다 */
    async function removeNotes(list) {
      if (!list.length) return;
      split.hit = 0; const kept = await flushSave();
      const open1 = cur && list.find(n => same(n, cur.name));
      if (open1 && (dirty || !kept || split.hit)) return;                                     // 저장을 못 했으면(밖에서 고침 등) 지우지 않는다 — 까닭은 save 가 알렸다
      const at = notes.findIndex(n => list.includes(n.name)), next = notes.slice(at + 1).concat(notes.slice(0, Math.max(0, at)).reverse()).find(n => !list.includes(n.name));
      let j; try { j = await api({ remove: list }); } catch (e) { toast(e.message); return loadList(); }
      if (open1) { cur = null; try { localStorage.removeItem('dnc-note'); } catch (e) {} drawEd(); }
      picked.clear(); for (const n of list) names.delete(n.toLowerCase());
      if (listBox.contains(document.activeElement) && next) focusTo = next.name;
      await loadList(); if (inTrash()) showTrash();
      undo(list.length > 1 ? '노트 ' + list.length + '개를 지웠습니다' : '「' + list[0] + '」 노트를 지웠습니다', async () => { const r = await api({ restore: j.gone }); if (!alive) return; for (const n of r.names) names.add(n.toLowerCase()); await loadList(); if (open1 && !cur) await open(r.names[list.indexOf(open1)]); else if (inTrash()) showTrash(); });
    }
    async function renameNote(from, to) {                            // 다른 노트의 [[링크]] 까지 바뀐다 — 되돌리기도 같은 길로
      if (!await flushSave()) return false;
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
    async function askName(name) { const t = opts.ask ? await opts.ask('노트 이름 — 다른 노트의 [[링크]] 도 같이 바뀝니다.\n「업무/회의」 처럼 쓰면 그 폴더로 옮깁니다', name) : null; if (t && t.trim() && t.trim() !== name) renameAct(name, t.trim()); }
    const inTrash = () => !cur && !!body.querySelector('.nt-trash');
    async function showTrash() {
      if (!await flushSave()) return; cur = null; mode = 'view'; ol.hidden = true; head.hidden = true; back.hidden = true; drawList();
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

    const here = () => cur && { name: cur.name, top: mode === 'view' ? body.scrollTop : ta.scrollTop, mode };
    async function open(name, tmpl, at, back) {                    // at = 줄 번호 또는 '#제목', back = 앞뒤로 옮기는 중(자취를 남기지 않음)
      if (!name && cur) return jump(at);                            // [[#제목]] — 같은 노트 안
      if (!await flushSave()) return;
      const was = here(); let got;
      try { got = await api({ read: name }); } catch (e) { toast(e.message); return; }
      if (was && !back && !same(was.name, got.name)) { trail.push(was); if (trail.length > 60) trail.shift(); ahead = []; }
      cur = got; ol.hidden = true;
      if (!cur.exists && tmpl) cur.text = tmpl;
      try { localStorage.setItem('dnc-note', cur.name); } catch (e) {}
      mode = cur.exists && cur.text.trim() ? 'view' : 'edit'; dirty = !cur.exists && !!tmpl; ta.dataset.of = '';
      if (cur.exists && !q.value.trim() && !notes.some(n => same(n.name, cur.name))) await loadList();   // 밖에서 막 만든 노트(대화 → 노트로 담기)
      drawEd(); body.scrollTop = 0; mark(); if (dirty) queueSave(); if (at !== undefined && at !== '') jump(at);
    }
    async function step(from, to) {                                  // Alt+←→ — 보던 자리까지
      const x = from.pop(); if (!x) return; const now = here(); await open(x.name, null, undefined, true); if (now) to.push(now);
      if (x.mode === 'edit' && cur && cur.exists && !cur.ro) { mode = 'edit'; drawEd(); ta.scrollTop = x.top; } else body.scrollTop = x.top; drawNav();
    }
    function drawNav() { bPrev.disabled = !trail.length; bNext.disabled = !ahead.length; }
    function mark() { for (const r of listBox.querySelectorAll('.nt-row')) r.querySelector('.nt-item').classList.toggle('on', !!cur && same(r.dataset.name, cur.name)); drawNav(); }
    function headings() { let code = ''; return cur.text.split('\n').map((x, i) => { const f = FENCE.exec(x); if (f) { if (!code) code = f[2][0]; else if (f[2][0] === code) code = ''; return null; } const m = !code && /^\s{0,3}(#{1,6})\s+(.*?)(?:\s+#+)?$/.exec(x); return m ? { i, n: m[1].length, t: m[2].replace(/[*_`~=]|\[\[|\]\]/g, '') } : null; }).filter(Boolean); }
    const plain = t => String(t).replace(/[*_`~=\[\]#]/g, '').replace(/\s+/g, ' ').trim().toLowerCase();
    function jump(at) {
      if (typeof at === 'string') { const k = plain(at.split('#').pop()), h = headings().find(x => plain(x.t) === k); if (!h) { toast('「' + at + '」 제목을 찾지 못했습니다'); return; } at = h.i; }
      if (mode === 'edit') { const p = posOf(at); ta.focus(); ta.setSelectionRange(p, p); ta.scrollTop = Math.max(0, yOf(p) - 60); return; }
      const e = blockAt(at); if (!e) return;
      for (let d = e.closest('details'); d; d = d.parentElement.closest('details')) d.open = true;
      e.scrollIntoView({ block: 'start' }); e.classList.remove('nt-flash'); void e.offsetWidth; e.classList.add('nt-flash');
    }
    const blocks = () => [...body.querySelectorAll('[data-l]')].filter(e => !e.closest('.nt-emb') || e.classList.contains('nt-emb'));
    function blockAt(ln) { let best = null, b = -1; for (const e of blocks()) { const l = +e.dataset.l; if (l <= ln && l >= b) { best = e; b = l; } } return best || body.querySelector('[data-l]'); }
    function topLine() { const y = body.getBoundingClientRect().top; for (const e of blocks()) { if (e.matches('ul,ol,.nt-call,blockquote,.nt-tb,p')) continue; const r = e.getBoundingClientRect(); if (r.height && r.bottom > y + 4) return +e.dataset.l; } return 0; }
    const posOf = ln => { let p = 0; const t = ta.value; while (ln-- > 0) { const k = t.indexOf('\n', p); if (k < 0) return t.length; p = k + 1; } return p; };
    /* 고치는 칸에서 글자 자리의 화면 높이·가로 — 같은 글꼴의 숨은 상자로 잰다 */
    let ghost = null;
    function spot(p) {
      if (!ghost) { ghost = E('div', 'nt-ta'); ghost.setAttribute('aria-hidden', 'true'); ghost.style.cssText = 'position:absolute;visibility:hidden;height:auto;white-space:pre-wrap;overflow-wrap:break-word;pointer-events:none;top:0;left:0'; ed.append(ghost); }
      ghost.style.width = ta.clientWidth + 'px'; const k = E('span', '', '\u200b'); ghost.replaceChildren(ta.value.slice(0, p), k); const r = { y: k.offsetTop, x: k.offsetLeft }; ghost.replaceChildren(); return r;
    }
    const yOf = p => spot(p).y;
    function taLine() {                                              // 고치는 칸 맨 위에 보이는 줄
      const n = ta.value.split('\n').length; let lo = 0, hi = n - 1, y = ta.scrollTop + 6;
      if (!y || ta.scrollHeight <= ta.clientHeight) return 0;
      while (lo < hi) { const m = (lo + hi + 1) >> 1; if (yOf(posOf(m)) <= y) lo = m; else hi = m - 1; }
      return lo;
    }

    const head = E('div', 'nt-head'), nameIn = E('input', 'nt-name'), st = E('span', 'nt-st'), bPrev = E('button', 'iconbtn', '←'), bNext = E('button', 'iconbtn', '→'), bOl = E('button', 'iconbtn', '개요'), bHist = E('button', 'iconbtn', '지난 판'), bPd = E('button', 'iconbtn', '◀'), bNd = E('button', 'iconbtn', '▶'), bMode = E('button', 'iconbtn'), bOut = E('button', 'iconbtn', '내보내기'), bDel = E('button', 'iconbtn', '지우기');
    const bBoard = E('button', 'iconbtn', '🖍 화이트보드'), bMm = E('button', 'iconbtn', '◇ 다이어그램');
    bBoard.title = '손그림 화이트보드를 넣고 바로 그리기 — 노트 안 ```board 블록으로 저장'; bMm.title = 'Mermaid 다이어그램 틀 넣기 — ```mermaid 블록(흐름도·순서도·간트 …)';
    bOut.title = '이 노트를 .md 파일로 — 문서 › D&C 내보내기 폴더에';
    nameIn.title = '노트 이름 — 바꾸면 다른 노트의 [[링크]] 도 같이 바뀝니다'; bDel.title = '이 노트 지우기 — 휴지통에 남고, 되돌릴 수 있어요';
    const body = E('div', 'nt-body'), back = E('div', 'nt-back'), sug = E('div', 'nt-sug'); sug.hidden = true;
    const ol = E('div', 'nt-ol'); ol.hidden = true;
    bPrev.title = '앞서 보던 노트 (Alt+←)'; bNext.title = '다시 앞으로 (Alt+→)'; bOl.title = '개요 — 제목에서 바로 가기'; bHist.title = '지난 판 — 고치기 전 글 보기·되살리기(30일)'; bPd.title = '앞날 노트'; bNd.title = '뒷날 노트';
    head.append(bPrev, bNext, nameIn, bPd, bNd, st, bOl, bBoard, bMm, bMode, bHist, bOut, bDel); ed.append(head, body, back, sug, ol);
    bPrev.onclick = () => step(trail, ahead); bNext.onclick = () => step(ahead, trail);
    const DAY = /^\d{4}-\d{2}-\d{2}$/;
    const near = dir => { const ds = [...new Set((dayNames.length ? dayNames : notes.map(n => n.name)).filter(n => DAY.test(n)))].sort(), me = cur ? cur.name : ''; return dir < 0 ? ds.filter(n => n < me).pop() : ds.find(n => n > me); };
    let dayNames = [];
    bPd.onclick = () => { const n = near(-1); if (n) open(n); }; bNd.onclick = () => { const n = near(1); if (n) open(n); };
    bOl.onclick = () => {
      if (!ol.hidden) { ol.hidden = true; return; }
      ol.replaceChildren(); const hs = headings(), min = Math.min(...hs.map(h => h.n));
      for (const h of hs) { const k = E('button', '', h.t); k.title = h.t; k.style.paddingLeft = 12 + (h.n - min) * 14 + 'px'; k.onclick = () => { ol.hidden = true; jump(h.i); }; ol.append(k); }
      ol.hidden = false; const f = ol.querySelector('button'); if (f) f.focus();
    };
    ol.onkeydown = e => { const bs = [...ol.children], i = bs.indexOf(document.activeElement); if (e.key === 'Escape') { e.stopPropagation(); ol.hidden = true; bOl.focus(); } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); const x = bs[i + (e.key === 'ArrowDown' ? 1 : -1)]; if (x) x.focus(); } };
    const offOl = e => { if (!ol.hidden && !ol.contains(e.target) && e.target !== bOl) ol.hidden = true; }; document.addEventListener('pointerdown', offOl);
    bHist.onclick = async () => {
      if (!cur || !await flushSave()) return; const name = cur.name; let j; try { j = await api({ history: name }); } catch (e) { toast(e.message); return; }
      const w = E('div', 'nt-tasks'), list = E('div'), bk = E('button', 'iconbtn', '노트로 돌아가기'); bk.onclick = () => open(name, null, undefined, true);
      const nowText = cur.text; mode = 'view'; back.hidden = true; w.append(E('h2', '', '지난 판 — ' + name), E('div', 'nt-none', j.items.length ? '고치기 전 글입니다(5분에 하나, 글이 확 줄면 바로 · 30일 동안). 되살려도 지금 글은 지난 판으로 남습니다' : '아직 없습니다 — 고치면 앞의 글이 여기 남습니다'), bk, list); body.replaceChildren(w); body.scrollTop = 0;
      for (const x of j.items) {
        const r = E('div', 'nt-tr'), t = E('div'), rs = E('button', 'iconbtn', '되살리기'), cp = E('button', 'iconbtn', '복사'), d = new Date(x.at * 1000);
        const has2 = new Set(nowText.split('\n')), gone = x.text.split('\n').filter(l => l.trim() && !has2.has(l)).length;
        t.append(E('b', '', dayName(d) + ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes())), E('small', '', x.size.toLocaleString() + '글자 · ' + (gone ? '지금은 없는 줄 ' + gone + '개' : '지금 글에 다 있음')));
        cp.onclick = () => navigator.clipboard.writeText(x.text).then(() => toast('복사했습니다'), () => toast('복사하지 못했습니다'));
        rs.onclick = async () => { rs.disabled = true; try { await api({ save: { name, text: x.text, base: cur.mtime, force: true } }); toast('되살렸습니다 — ' + dayName(d) + ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes()) + ' 의 글'); } catch (e) { toast(e.message); } await loadList(); open(name, null, undefined, true); };
        r.append(t, cp, rs); list.append(r, E('div', 'nt-old', x.text.slice(0, 3000)));
      }
    };
    const ta = E('textarea', 'nt-ta'); ta.spellcheck = false;
    ta.placeholder = '마크다운으로 — # 제목 · - 목록 · - [ ] 할 일 · **굵게** · [[다른 노트]] · #태그';

    function drawEd() {
      if (!cur) { head.hidden = true; back.hidden = true; body.replaceChildren(E('div', 'nt-hint', '왼쪽에서 노트를 고르거나 「오늘」 · 「새 노트」')); return; }
      head.hidden = false; nameIn.value = cur.name; bBoard.hidden = !window.Board; bMode.textContent = mode === 'view' ? '고치기' : '보기';
      bMode.disabled = !!cur.ro; bOl.hidden = headings().length < 2; bHist.hidden = !cur.history; bPd.hidden = bNd.hidden = !DAY.test(cur.name); if (!bPd.hidden) { bPd.disabled = !near(-1); bNd.disabled = !near(1); }
      bMode.title = (mode === 'view' ? '고치기' : '보기') + ' (Ctrl+E)'; bDel.hidden = bOut.hidden = !cur.exists;
      setSt();
      if (cur.ro && mode === 'edit') mode = 'view';
      if (mode === 'edit') { if (ta.dataset.of !== cur.name || ta.value !== cur.text) { ta.value = cur.text; ta.dataset.of = cur.name; ta.setSelectionRange(0, 0); } if (body.firstChild !== ta) body.replaceChildren(ta); if (!document.querySelector('dialog[open]')) ta.focus({ preventScroll: true }); }
      else { const v = E('div', 'nt-view'); const y = body.scrollTop; v.append(render(cur.text, ctx())); body.replaceChildren(v); body.scrollTop = y; }
      drawBack();
    }
    const pics = new Map();
    const image = n => { const k = (cur ? cur.name : '') + '|' + n; if (!pics.has(k)) { const p = api({ image: n, note: cur ? cur.name : '' }).then(j => 'data:' + j.type + ';base64,' + j.data); p.catch(() => pics.delete(k)); pics.set(k, p); if (pics.size > 60) pics.delete(pics.keys().next().value); } return pics.get(k); };
    const ctx = () => ({ has, go: (n, sec) => open(n, null, sec || undefined), toggle, query: runQuery, mermaid: drawMermaid, board: openBoard, tag: t => { q.value = t; loadList(); }, image, embed, chain: [cur.name.toLowerCase()] });
    async function embed(name, sec, box, c) {                        // ![[노트]]·![[노트#제목]] — 서로 물린 것은 세 겹에서 멈춘다
      let r; try { r = await api({ read: name }); } catch (e) { box.replaceChildren(E('div', 'nt-none', e.message)); return; }
      if (!r.exists) { box.replaceChildren(E('div', 'nt-none', '아직 없는 노트')); return; }
      const me = r.name.toLowerCase(); if (c.chain.includes(me) || c.chain.length > 3) { box.replaceChildren(E('div', 'nt-none', '서로 끼워 넣어 여기서 멈춤')); return; }
      let ls = r.text.split('\n'); const f = frontOf(ls); if (f) ls = ls.slice(f.end);
      if (sec) { const k = plain(sec), a = ls.findIndex(x => /^#{1,6}\s/.test(x) && plain(x) === k); if (a < 0) { box.replaceChildren(E('div', 'nt-none', '그 제목이 없습니다')); return; } const n = /^#+/.exec(ls[a])[0].length; let b = a + 1; while (b < ls.length && !(/^#{1,6}\s/.test(ls[b]) && /^#+/.exec(ls[b])[0].length <= n)) b++; ls = ls.slice(a, b); }
      box.replaceChildren(render(ls.join('\n'), { ...c, toggle: null, board: null, chain: c.chain.concat(me) }));
    }
    function setSt(t) { st.textContent = t || (!cur ? '' : cur.ro ? '글자를 읽을 수 없는 파일 — 보기만' : !cur.exists ? '새 노트 — 쓰면 저장됩니다' : dirty ? '고치는 중…' : '저장됨 ' + when(cur.mtime)); }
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
        sp.append(inline(it.text, { has, go: (n, sec) => open(n, null, sec || undefined) })); sp.style.cursor = 'pointer'; sp.title = '그 줄로'; sp.onclick = e => { if (!e.target.closest('a')) open(it.name, null, it.line); }; row.append(sp); grp.append(row);
      }
      if (more) box.append(E('div', 'nt-none', '더 있습니다 — 앞의 것만 보입니다'));
    }
    async function runQuery(qq, box) {
      try { const j = await api({ query: qq }); if (box.isConnected) drawHits(box, j.items || [], j.more, () => drawEd()); }
      catch (e) { box.replaceChildren(E('div', 'nt-none', e.message)); }
    }
    async function showTasks() {
      if (!await flushSave()) return; const was = here(); if (was) { trail.push(was); ahead = []; } cur = null; mode = 'view'; ol.hidden = true; try { localStorage.removeItem('dnc-note'); } catch (e) {}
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
    const clash = m => /다른 곳에서/.test(m);
    async function save() {
      clearTimeout(timer); timer = null;
      if (!cur || !dirty) return true;
      if (saving) { await saving; if (!dirty) return true; }
      const c = cur, text = c.text; let ok = true;
      saving = (async () => {
        try {
          const j = await api({ save: { name: c.name, text, base: c.exists ? c.mtime : 0, seen } });
          const fresh = !c.exists; c.exists = true; c.mtime = j.mtime; c.name = j.name; c.history = j.history; if (j.sig) seen = j.sig;
          if (ta.dataset.of) ta.dataset.of = c === cur ? c.name : ta.dataset.of;
          if (c === cur && c.text === text) dirty = false;
          if (c === cur) { bDel.hidden = bOut.hidden = false; bHist.hidden = !c.history; bOl.hidden = headings().length < 2; setSt(); }
          const i = notes.findIndex(n => same(n.name, c.name)), it = { name: c.name, mtime: j.mtime, summary: (text.split('\n').find(s => s.trim()) || '').replace(/^#+\s*/, '').slice(0, 80) };
          if (fresh) { names.add(c.name.toLowerCase()); names.add(baseOf(c.name).toLowerCase()); }
          const top = i >= 0 && !q.value.trim() && !notes.slice(0, i).some(n => dirOf(n.name) === dirOf(c.name)), row = i >= 0 && [...listBox.querySelectorAll('.nt-row')].find(r => r.dataset.name === notes[i].name);
          if (i >= 0 && row && (top || q.value.trim())) { Object.assign(notes[i], it); row.querySelector('small').textContent = it.summary + ' · ' + when(it.mtime); }   // 이미 맨 위 — 그 줄만
          else { if (!q.value.trim()) { if (i >= 0) notes.splice(i, 1); notes.unshift(it); } drawList(); }
        } catch (e) {
          ok = false;
          if (c.exists && clash(e.message)) ok = await split(c, text, e.message); else { toast(e.message); setSt('저장 못 함 — ' + e.message); }
        }
      })();
      await saving; saving = null;
      if (ok && dirty && cur === c && !timer) queueSave();
      return ok;
    }
    /* 밖에서 고친 것과 부딪침 — 밖의 글은 그대로 두고, 내가 쓰던 글은 「이름 (내가 쓴 것)」 으로 따로 남긴 뒤 밖의 글을 보여 준다 */
    async function split(c, text, why) {
      let r; try { r = await api({ read: c.name }); if (!(r.exists && r.text === text)) { const k = await api({ keep: { name: c.name, text: c.text } }); toast('다른 곳에서 이 노트를 고쳤습니다 — 여기서 쓰던 글은 「' + k.name + '」 로 따로 남겼습니다'); } }
      catch (e) { toast(e.message); setSt('저장 못 함 — ' + why); return false; }
      if (cur === c) { dirty = false; if (r.exists) cur = r; else { cur = null; } ta.dataset.of = ''; drawEd(); } split.hit = Date.now(); await loadList(); return true;
    }
    async function flushSave() { return timer || dirty || saving ? save() : true; }
    /* 밖(메모장·옵시디언·AI)에서 바뀌었나 — 4초마다, 보일 때만. 고치는 중이면 저장할 때 가린다 */
    async function watch() {
      if (!alive || busy || document.hidden || !root.isConnected || root.offsetParent === null) return; busy = true;
      try {
        const c = cur, j = await api({ sig: c && c.exists ? c.name : '' });
        if (seen && j.sig !== seen) { await loadList(); if (tagList.length) loadTags(); }
        seen = j.sig;
        if (c && c === cur && c.exists && !dirty && !saving && j.mtime && Math.abs(j.mtime - c.mtime) > .001 && head.hidden === false && body.querySelector('.nt-view,.nt-ta')) {
          const r = await api({ read: c.name }); if (c !== cur || dirty || !r.exists) return;
          const y = body.scrollTop, ty = ta.scrollTop, a = ta.selectionStart; cur = r; drawEd(); body.scrollTop = y; if (mode === 'edit') { ta.setSelectionRange(a, a); ta.scrollTop = ty; } setSt('밖에서 고친 글로 새로 고침');
        }
      } catch (e) { } finally { busy = false; }
    }
    let busy = false; const watcher = setInterval(watch, 4000);
    async function loadTags() { try { tagList = (await api({ tags: 1 })).tags; } catch (e) {} }
    function toggle(lineNo, on) {
      const ls = cur.text.split('\n'); ls[lineNo] = ls[lineNo].replace(/\[( |x|X)\]/, on ? '[x]' : '[ ]');
      cur.text = ls.join('\n'); queueSave(); drawEd();
    }

    ta.oninput = () => { cur.text = ta.value; queueSave(); suggest(); };
    /* a~b 를 글 t 로 — 브라우저의 글 넣기로 해야 되돌리기(Ctrl+Z)가 이어진다 */
    function putText(a, b, t, s0, s1) {
      ta.focus(); ta.setSelectionRange(a, b);
      if (!(t ? document.execCommand('insertText', false, t) : a === b || document.execCommand('delete')) || ta.value.slice(a, a + t.length) !== t) ta.setRangeText(t, a, b, 'end');
      if (s0 !== undefined) ta.setSelectionRange(s0, s1 === undefined ? s0 : s1);
      cur.text = ta.value; queueSave();
    }
    function wrap(k) {                                               // 굵게·기울임 — 이미 감싸 있으면 푼다
      const a = ta.selectionStart, b = ta.selectionEnd, v = ta.value, n = k.length, sel = v.slice(a, b), solo = k !== '*' || (v[a - 2] !== '*' && v[b + 1] !== '*') || (v.slice(a - 3, a) === '***' && v.slice(b, b + 3) === '***');
      if (v.slice(a - n, a) === k && v.slice(b, b + n) === k && solo) return putText(a - n, b + n, sel, a - n, b - n);
      if (sel.length > 2 * n && sel.startsWith(k) && sel.endsWith(k) && (k !== '*' || sel[1] !== '*')) return putText(a, b, sel.slice(n, -n), a, b - 2 * n);
      putText(a, b, k + sel + k, a + n, b + n);
    }
    const lineSpan = () => { const v = ta.value, a = ta.selectionStart, b = ta.selectionEnd, s0 = v.lastIndexOf('\n', a - 1) + 1; let e0 = v.indexOf('\n', b > a && v[b - 1] === '\n' ? b - 1 : b); if (e0 < 0) e0 = v.length; return [s0, e0, a, b]; };
    function eachLine(fn) { const [s0, e0, a, b] = lineSpan(), was = ta.value.slice(s0, e0).split('\n'), now = was.map(fn), t = now.join('\n'); if (t === was.join('\n')) return; const d0 = now[0].length - was[0].length, dt = t.length - (e0 - s0); putText(s0, e0, t, Math.max(s0, a + d0), Math.max(s0, b + dt)); }
    const checkLine = x => { const m = /^(\s*(?:>\s*)*)(?:([-*+]|\d+[.)])\s+)?(?:\[([^\[\]])\]\s)?(.*)$/.exec(x); return m[3] !== undefined ? m[1] + (m[2] || '-') + ' [' + (m[3] === ' ' ? 'x' : ' ') + '] ' + m[4] : m[1] + (m[2] || '-') + ' [ ] ' + m[4]; };
    async function putImages(files) {
      for (const f of files) {
        try {
          const data = await new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(String(r.result).split(',')[1]); r.onerror = () => rej(new Error('그림을 읽지 못했습니다')); r.readAsDataURL(f); });
          setSt('그림 넣는 중…'); const c = cur, j = await api({ attach: { name: f.name && /\.\w+$/.test(f.name) ? f.name : 'image.' + (f.type.split('/')[1] || 'png').replace('svg+xml', 'svg'), data } });
          if (c !== cur) { toast('그림은 첨부 폴더에 넣었습니다 — ![[' + j.name + ']]'); continue; }
          const a = ta.selectionStart, t = '![[' + j.name + ']]'; putText(a, ta.selectionEnd, t, a + t.length);
        } catch (e) { toast(e.message); setSt(); }
      }
    }
    const picsOf = dt => [...((dt && dt.files) || [])].filter(f => /^image\//.test(f.type));
    ta.addEventListener('paste', e => {
      const fs = picsOf(e.clipboardData), t = e.clipboardData ? e.clipboardData.getData('text/plain') : '';
      if (fs.length && !t) { e.preventDefault(); putImages(fs); return; }
      const a = ta.selectionStart, b = ta.selectionEnd, sel = ta.value.slice(a, b);
      if (/^https?:\/\/\S+$/.test(t.trim()) && sel && !/\n|^https?:/.test(sel)) { e.preventDefault(); const x = '[' + sel + '](' + t.trim() + ')'; putText(a, b, x, a + x.length); }
    });
    ta.addEventListener('dragover', e => { if ([...(e.dataTransfer.items || [])].some(x => x.kind === 'file')) e.preventDefault(); });
    ta.addEventListener('drop', e => { const fs = picsOf(e.dataTransfer); if (fs.length) { e.preventDefault(); putImages(fs); } });
    ta.onblur = () => setTimeout(() => { sug.hidden = true; }, 150);
    let sugItems = [], sugAt = 0;
    let sugKind = '[';
    function suggest() {
      const before = ta.value.slice(0, ta.selectionStart), m = /\[\[([^\[\]|\n]*)$/.exec(before), g = !m && /(?:^|\s)#([0-9A-Za-z가-힣ㄱ-ㅎㅏ-ㅣ_\-/]+)$/.exec(before);
      if (g) {
        const w = g[1].toLowerCase(); if (!tagList.length && !loadTags.at) { loadTags.at = 1; loadTags().then(() => { loadTags.at = 0; if (document.activeElement === ta && tagList.length) suggest(); }); }
        sugKind = '#'; sugItems = tagList.map(x => x.tag).filter(x => x.toLowerCase().includes(w) && x.toLowerCase() !== w).sort((a, b) => b.toLowerCase().startsWith(w) - a.toLowerCase().startsWith(w)).slice(0, 8);
        if (!sugItems.length) { sug.hidden = true; return; } sugAt = 0; drawSug(); return;
      }
      if (!m) { sug.hidden = true; return; }
      sugKind = '['; const hash = m[1].indexOf('#');
      if (hash >= 0) {                                              // [[노트#… — 그 노트의 제목들
        const n = m[1].slice(0, hash).trim(), w = m[1].slice(hash + 1).trim().toLowerCase(), key = n.toLowerCase();
        const show = t => { const now = cur; cur = { text: t }; const hs = headings(); cur = now; sugItems = hs.map(h => h.t).filter(t => t.toLowerCase().includes(w)).slice(0, 8).map(t => n + '#' + t); sugAt = 0; if (sugItems.length) drawSug(); else sug.hidden = true; };
        if (!n || same(n, cur.name)) return show(cur.text); if (suggest.key === key) return show(suggest.text);
        api({ read: n }).then(r => { suggest.key = key; suggest.text = r.text; if (document.activeElement === ta) suggest(); }, () => {}); sug.hidden = true; return;
      }
      const w = m[1].trim().toLowerCase(), cnt = new Map(); for (const n of notes) { const k = baseOf(n.name).toLowerCase(); cnt.set(k, (cnt.get(k) || 0) + 1); }
      sugItems = notes.filter(n => n.name !== cur.name && (!w || n.name.toLowerCase().includes(w))).sort((a, b) => b.mtime - a.mtime).map(n => cnt.get(baseOf(n.name).toLowerCase()) > 1 ? n.name : baseOf(n.name)).slice(0, 8);
      if (m[1].trim() && !sugItems.some(n => n.toLowerCase() === w)) sugItems.push(m[1].trim() + '\u0000');
      if (!sugItems.length) { sug.hidden = true; return; }
      sugAt = 0; drawSug();
    }
    function drawSug() {
      sug.replaceChildren();
      sugItems.forEach((n, k) => { const nw = n.endsWith('\u0000'), d = E('div', k === sugAt ? 'on' : '', nw ? n.slice(0, -1) : n); if (nw) d.append(E('small', '', '새 노트'));
        d.onmousedown = e => { e.preventDefault(); pickSug(k); }; sug.append(d); });
      const p = spot(ta.selectionStart), y0 = head.offsetHeight + p.y - ta.scrollTop; sug.hidden = false;   // 쓰는 줄 바로 아래(모자라면 위)
      const under = y0 + 24, h = sug.offsetHeight; sug.style.top = Math.max(0, under + h > ed.clientHeight - 4 && y0 - h > 0 ? y0 - h - 2 : under) + 'px'; sug.style.left = Math.max(8, Math.min(p.x, ed.clientWidth - sug.offsetWidth - 8)) + 'px';
    }
    function pickSug(k) {
      const name = sugItems[k].replace('\u0000', ''), pos = ta.selectionStart, before = ta.value.slice(0, pos), after = ta.value.slice(pos); sug.hidden = true;
      if (sugKind === '#') { const start = before.lastIndexOf('#'); putText(start, pos, '#' + name + (/^\s/.test(after) ? '' : ' '), start + name.length + 2); }
      else { const start = before.lastIndexOf('[['), t = '[[' + name + ']]'; putText(start, pos + (after.startsWith(']]') ? 2 : 0), t, start + t.length); }
      sug.hidden = true;
    }
    ta.onkeydown = e => {
      if (e.isComposing || e.keyCode === 229) return;                // 한글을 짜 맞추는 중의 글쇠는 글자 몫
      const cm = (e.ctrlKey || e.metaKey) && !e.altKey, k = e.key.toLowerCase();
      if (!sug.hidden) {
        if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); sugAt = (sugAt + (e.key === 'ArrowDown' ? 1 : sugItems.length - 1)) % sugItems.length; drawSug(); return; }
        if ((e.key === 'Enter' || e.key === 'Tab') && !cm) { e.preventDefault(); pickSug(sugAt); return; }
        if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); sug.hidden = true; return; }
      }
      if (cm && !e.shiftKey && (k === 'b' || k === 'i')) { e.preventDefault(); e.stopPropagation(); wrap(k === 'b' ? '**' : '*'); return; }
      if (cm && !e.shiftKey && k === 'k') { e.preventDefault(); e.stopPropagation(); const a = ta.selectionStart, b = ta.selectionEnd, t = ta.value.slice(a, b); putText(a, b, '[' + t + '](' + ')', t ? b + 3 : a + 1); return; }
      if (cm && !e.shiftKey && (k === 'l' || e.key === 'Enter')) { e.preventDefault(); e.stopPropagation(); eachLine(checkLine); return; }
      if (e.key === 'Tab') {                                       // 고른 줄 모두 들여쓰기·내어쓰기. 목록이 아닌 줄에 커서만 있으면 그 자리에 두 칸
        e.preventDefault(); const v = ta.value, a = ta.selectionStart, ls = v.lastIndexOf('\n', a - 1) + 1;
        if (e.shiftKey) eachLine(x => x.replace(/^(\t| {1,2})/, ''));
        else if (a === ta.selectionEnd && !ITEM.test(v.slice(ls).split('\n', 1)[0])) putText(a, a, '  ');
        else eachLine(x => x.trim() || a === ta.selectionEnd ? '  ' + x : x);
        return;
      }
      if (e.key === 'Enter' && !e.shiftKey && !cm) {    // 목록 줄에서 Enter → 다음 줄도 같은 머리표, 빈 머리표면 목록 끝
        const s = ta.selectionStart, ls = ta.value.lastIndexOf('\n', s - 1) + 1, line = ta.value.slice(ls, s), m = /^(\s*)([-*+]|\d+[.)])\s+(\[[^\[\]]\]\s+)?/.exec(line);
        if (m && ta.selectionEnd === s) {
          e.preventDefault();
          if (line.trim() === m[0].trim()) putText(ls, s, '', ls);
          else { let mk = m[2]; const n = /^(\d+)([.)])$/.exec(mk); if (n) mk = (+n[1] + 1) + n[2]; putText(s, s, '\n' + m[1] + mk + ' ' + (m[3] ? '[ ] ' : '')); }
          ta.blur(); ta.focus();                                    // 새 줄이 보이게 스크롤
        }
      }
    };

    bMode.onclick = () => {                                          // 읽던 자리·쓰던 자리를 지킨다
      if (!cur || cur.ro) return; sug.hidden = true; ol.hidden = true;
      if (mode === 'view') { const ln = body.querySelector('.nt-view') ? topLine() : 0; mode = 'edit'; drawEd(); if (ln) { const p = posOf(ln); ta.setSelectionRange(p, p); ta.scrollTop = Math.max(0, yOf(p) - 14); } }
      else { const ln = taLine(); mode = 'view'; drawEd(); body.scrollTop = 0; if (ln) { const e = blockAt(ln); if (e) { e.scrollIntoView({ block: 'start' }); } } }
    };
    nameIn.onkeydown = e => { if (e.isComposing) return; if (e.key === 'Enter') { e.preventDefault(); nameIn.blur(); } if (e.key === 'Escape') { nameIn.value = cur.name; nameIn.blur(); } };
    nameIn.onblur = async () => {
      const nv = nameIn.value.trim(); if (!cur || !nv || nv === cur.name) { if (cur) nameIn.value = cur.name; return; }
      if (!cur.exists) { if (has(nv)) { toast('같은 이름의 노트가 이미 있습니다'); nameIn.value = cur.name; return; } cur.name = nv; queueSave(); return; }
      if (!await renameAct(cur.name, nv) && cur) nameIn.value = cur.name;
    };
    bDel.onclick = () => cur && cur.exists && removeNotes([cur.name]);
    async function today() {
      const d = new Date(), name = dayName(d), ths = (opts.threads ? opts.threads() : []) || [];
      const done = ths.filter(t => t.status === 'done' && t.ts && new Date(t.ts * 1000).toDateString() === d.toDateString()).slice(0, 20);
      const tmpl = '# ' + name + ' (' + WEEK[d.getDay()] + ')\n\n## 할 일\n- [ ] \n\n## 메모\n\n' + (done.length ? '## 오늘 끝낸 일 (D&C)\n' + done.map(t => '- ' + (t.no ? 'T' + t.no + ' ' : '') + String(t.title || '').trim()).join('\n') + '\n' : '');
      let mine = null; try { for (const n of ['틀/오늘', '틀/오늘 노트']) { const r = await api({ read: n }); if (r.exists && same(r.name, n)) { mine = r.text; break; } } } catch (e) {}   // 「틀/오늘」 노트가 있으면 그 글로 시작
      const hm = pad(d.getHours()) + ':' + pad(d.getMinutes());
      open(name, mine ? mine.replace(/\{\{\s*(date|날짜|time|시각|title|제목|weekday|요일)\s*\}\}/gi, (x, k) => (/^(date|날짜|title|제목)$/i.test(k) ? name : /^(time|시각)$/i.test(k) ? hm : WEEK[d.getDay()])) : tmpl);
    }
    /* Ctrl+O 빠른 열기 — 이름을 띄엄띄엄 쳐도 찾는다. 없으면 그 이름으로 새로 */
    async function quick() {
      let all = notes.slice();                                    // 바로 뜨게 — 목록은 있는 것으로 먼저, 새로 읽은 것은 뒤에
      const d = E('dialog', 'nt-qk'), i = E('input'), box = E('div'); i.placeholder = '노트 열기 — 이름 몇 글자 · 없으면 새로'; i.setAttribute('aria-label', '노트 열기'); d.append(i, box); root.append(d);
      let xs = [], at = 0, pick = null;
      const score = (n, w) => { const s = n.toLowerCase(); let k = s.indexOf(w); if (k >= 0) return (baseOf(s).startsWith(w) ? 0 : 100) + k; let p = -1, sum = 200; for (const c of w.replace(/\s/g, '')) { const j = s.indexOf(c, p + 1); if (j < 0) return -1; sum += p < 0 ? 0 : j - p - 1; p = j; } return sum; };
      const draw = () => { box.replaceChildren(); xs.forEach((x, k) => { const r = E('div', k === at ? 'on' : '', x.make ? x.name : baseOf(x.name)); r.append(E('small', '', x.make ? '새 노트' : dirOf(x.name))); r.onclick = () => { pick = x; d.close(); }; box.append(r); }); };
      const go = () => { const w = i.value.trim().toLowerCase(); xs = w ? all.map(n => ({ name: n.name, s: score(n.name, w) })).filter(x => x.s >= 0).sort((a, b) => a.s - b.s).slice(0, 12) : all.filter(n => !cur || n.name !== cur.name).slice(0, 12); if (w && !xs.some(x => same(baseOf(x.name), w) || same(x.name, w))) xs.push({ name: i.value.trim(), make: true }); at = 0; draw(); };
      i.oninput = go; i.onkeydown = e => { if (e.isComposing) return; if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); if (xs.length) at = (at + (e.key === 'ArrowDown' ? 1 : xs.length - 1)) % xs.length; draw(); } else if (e.key === 'Enter') { e.preventDefault(); pick = e.shiftKey && i.value.trim() ? { name: i.value.trim() } : xs[at]; d.close(); } e.stopPropagation(); };
      d.onclick = e => { if (e.target === d) d.close(); }; d.onclose = () => { d.remove(); if (pick) open(pick.name); else if (mode === 'edit' && cur) ta.focus(); };
      go(); d.showModal(); i.focus();
      if (q.value.trim()) api({ list: '' }).then(j => { all = j.notes; if (d.open) go(); }, () => {});
    }
    const out = async body => { await flushSave(); try { const j = await opts.api('/api/export', body); toast('내보냈습니다 — ' + String(j.path || '').split(/[\\/]/).pop() + (j.count ? ' (노트 ' + j.count + '개)' : '')); } catch (e) { toast(e.message); } };
    bOut.onclick = () => cur && cur.exists && out({ note: cur.name });
    bAll.onclick = () => out({ notes_all: 1 });
    bToday.onclick = today;
    bTasks.onclick = showTasks; bQuick.onclick = quick; bQuick.title = '이름으로 바로 열기 (Ctrl+O)';
    bNew.onclick = () => { let n = '새 노트', k = 2; while (has(n)) n = '새 노트 ' + k++; open(n).then(() => { mode = 'edit'; drawEd(); nameIn.focus(); nameIn.select(); }); };
    bX.onclick = () => opts.close && opts.close();
    q.oninput = () => { clearTimeout(q.t); q.t = setTimeout(loadList, 200); };
    const onKey = e => {
      if (!alive || !root.isConnected || root.offsetParent === null) return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'e' && cur) { e.preventDefault(); bMode.click(); }
      else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's' && cur) { e.preventDefault(); save(); }
      else if (e.altKey && e.key.toLowerCase() === 'd') { e.preventDefault(); today(); }
      else if (e.altKey && !e.ctrlKey && (e.key === 'ArrowLeft' || e.key === 'ArrowRight') && !document.querySelector('dialog[open]')) { e.preventDefault(); e.key === 'ArrowLeft' ? step(trail, ahead) : step(ahead, trail); }
    };
    /* Ctrl+O 는 메신저의 「빠른 전환」 도 듣는다 — 노트를 보고 있을 때는 먼저 받아 노트만 연다 */
    const onQuick = e => { if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && (e.code === 'KeyO' || e.key.toLowerCase() === 'o') && alive && root.isConnected && root.offsetParent !== null) { const d = document.querySelector('dialog[open]'); if (d && !d.classList.contains('nt-qk')) return; e.preventDefault(); e.stopImmediatePropagation(); d ? d.close() : quick(); } };
    document.addEventListener('keydown', onQuick, true);
    document.addEventListener('keydown', onKey);
    /* 창을 닫을 때 — 아직 저장 안 한 글은 이 브라우저에 적어 두고(다음에 열 때 넣는다) 저장도 한 번 보내 본다 */
    const DRAFT = 'dnc-note-draft', onLeave = () => { if (!dirty || !cur) return; try { localStorage.setItem(DRAFT, JSON.stringify({ name: cur.name, text: cur.text, base: cur.exists ? cur.mtime : 0 })); } catch (e) {} if (opts.last && cur.text.length < 18000) opts.last('/api/notes', { save: { name: cur.name, text: cur.text, base: cur.exists ? cur.mtime : 0 } }); };
    async function takeDraft() {
      let d; try { d = JSON.parse(localStorage.getItem(DRAFT) || 'null'); } catch (e) {} if (!d || !d.name) return;
      try {
        const r = await api({ read: d.name });
        if (r.exists ? r.text !== d.text : d.text.trim()) { if (r.exists && Math.abs(r.mtime - d.base) > .001) { const k = await api({ keep: { name: d.name, text: d.text } }); toast('닫기 전에 저장 못 한 글을 「' + k.name + '」 로 남겼습니다'); } else await api({ save: { name: d.name, text: d.text, base: d.base } }); }
        localStorage.removeItem(DRAFT);
      } catch (e) { toast('닫기 전에 저장 못 한 글이 있습니다 — ' + e.message); }
    }
    window.addEventListener('beforeunload', onLeave);

    const ready = takeDraft().then(loadList).then(() => {                           // 처음 열 노트까지 다 연 뒤에 풀린다(오늘 노트가 그 뒤에 열리게)
      let last = opts.start; if (!last) try { last = localStorage.getItem('dnc-note'); } catch (e) {}
      if (last && (opts.start || has(last))) return open(last); drawEd();
    });
    return {
      stop() { alive = false; clearInterval(watcher); flushSave(); document.removeEventListener('pointerdown', offOl); document.removeEventListener('keydown', onQuick, true); document.removeEventListener('keydown', onKey); window.removeEventListener('beforeunload', onLeave); },
      open, today, ready, tasks: showTasks,
    };
  }
  window.Notes = { mount, render };
})();
