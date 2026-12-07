"""12-07 묶음 B 폰 페이지 — 말풍선 주소 누르기 · 🗂 서랍(이 방에 오간 링크·내가 붙인 파일).

PC 메신저의 링크 미리 보기·예약 보내기는 메신저 서버가 하는 일이라 폰(서버 없는 페이지)엔 넣지 않는다.
    python phone_bundle_b_patch.py      (swbins1 폴더에서, 이미 들어갔으면 건너뜀)"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

CSS = """/* 12-07 묶음 B — 주소 누르기 · 서랍 */
.mdbody a.ulink{color:var(--spine);text-decoration:underline;word-break:break-all}
dialog.fwd .fl .drw{display:flex;flex-direction:column;gap:2px;padding:10px 16px;border-bottom:1px solid var(--line)}
dialog.fwd .fl .drw b{font-size:14px;font-weight:600;word-break:break-all}
dialog.fwd .fl .drw small{font-size:12px;color:var(--muted)}
dialog.fwd .fl .drw .acts{display:flex;gap:8px;margin-top:4px}
dialog.fwd .fl .drw .acts button{width:auto;display:inline;padding:4px 10px;border:1px solid var(--line);border-radius:999px;font-size:13px}
dialog.fwd .ftabs{display:flex;gap:6px;margin:0 16px 8px}
dialog.fwd .ftabs button{padding:4px 12px;border:1px solid var(--line);border-radius:999px;background:transparent;color:var(--text);font:inherit;font-size:13px}
dialog.fwd .ftabs button.on{border-color:var(--spine);color:var(--spine);font-weight:700}
dialog.fwd .fe{padding:24px 16px;color:var(--muted);font-size:14px;text-align:center}
"""

BTN = ('<button class="icon-btn" id="drawerBtn" aria-label="서랍 — 이 대화의 링크·파일" title="서랍 — 이 대화의 링크·파일" style="display:none">'
       '<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" style="display:block">'
       '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 12h18M10 16h4"/></svg></button>\n  ')

JS = r"""
/* ---- 12-07 묶음 B(PC 메신저와 같은 규칙) — 주소 누르기 · 🗂 서랍. 링크 미리 보기·예약은 PC 메신저 서버가 하는 일이라 폰엔 없음 ---- */
function linkHtml(h) {                                  // esc 한 글 → 주소를 누를 수 있게(따옴표·< 는 이미 바뀌어 있다)
  return h.replace(/https?:\/\/(?:[^\s<&]|&amp;)+/g, u0 => {
    const u = u0.replace(/[.,;:!?。、」』\]}>)]+$/, ''), rest = u0.slice(u.length);
    return '<a class="ulink" href="' + u + '" target="_blank" rel="noopener noreferrer">' + u + '</a>' + rest;
  });
}
function pUrls(text) { return [...new Set((String(text || '').match(/https?:\/\/[^\s<>"'`]+/g) || []).map(u => u.replace(/[.,;:!?。、」』'"\]}>)]+$/, '')))]; }
function drawerOpen(r) {
  if (!r) return;
  const links = [], files = [], seen = new Set();
  for (const m of r.msgs || []) {
    const text = String(m.text || m.rest || ''), by = m.bot ? 'Claude' : '나', mid = msgKey(m);
    for (const u of pUrls(text)) if (!seen.has(u)) { seen.add(u); links.push({ u, by, mid, ts: m.ts }); }
    if (!m.bot) for (const line of text.split('\n')) if (line.startsWith('📎 ')) for (const n of line.slice(2).split(', ')) if (n.trim()) files.push({ name: n.trim(), by, mid, ts: m.ts });
  }
  const d = el('dialog', 'fwd'), tabs = el('div', 'ftabs'), list = el('div', 'fl'), acts = el('div', 'fa'), no = el('button', '', '닫기');
  d.append(el('div', 'fh', '🗂 서랍 — ' + (r.no ? 'T' + r.no + ' ' : '') + (r.title || '')), tabs, list, acts); acts.append(no);
  let on = links.length || !files.length ? 'links' : 'files';
  const tm = ts => { const x = new Date((ts || 0) * 1000); return ts ? (x.getMonth() + 1) + '/' + x.getDate() + ' ' + String(x.getHours()).padStart(2, '0') + ':' + String(x.getMinutes()).padStart(2, '0') : ''; };
  const go = mid => { d.close(); gotoMsg({ mid }); };
  const draw1 = () => {
    tabs.replaceChildren(...[['links', '링크 ' + links.length], ['files', '파일 ' + files.length]].map(([k, l]) => { const b = el('button', k === on ? 'on' : '', l); b.type = 'button'; b.onclick = () => { on = k; draw1(); }; return b; }));
    list.replaceChildren();
    const arr = (on === 'links' ? links : files).slice().reverse();
    if (!arr.length) return list.append(el('div', 'fe', on === 'links' ? '이 대화에 나온 주소가 없어요' : '이 대화에 붙인 파일이 없어요'));
    for (const x of arr) {
      const row = el('div', 'drw'), a = el('div', 'acts');
      row.append(el('b', '', on === 'links' ? x.u : x.name), el('small', '', x.by + ' · ' + tm(x.ts) + (on === 'files' ? ' · 파일은 메일에 있어요' : '')));
      if (on === 'links') {
        const o = el('button', '', '열기'); o.type = 'button'; o.onclick = () => window.open(x.u, '_blank', 'noopener');
        const c = el('button', '', '복사'); c.type = 'button'; c.onclick = () => { try { navigator.clipboard.writeText(x.u).then(() => toast('주소를 복사했어요'), () => toast('복사하지 못했어요')); } catch (e) { toast('복사하지 못했어요'); } };
        a.append(o, c);
      }
      const g = el('button', '', '말로 가기'); g.type = 'button'; g.onclick = () => go(x.mid); a.append(g);
      row.append(a); list.append(row);
    }
  };
  draw1(); no.onclick = () => d.close(); d.addEventListener('close', () => d.remove());
  document.body.append(d); d.showModal();
}
$('#drawerBtn').onclick = () => drawerOpen(curRoom);
"""

APP_EDITS = [
    ("  const body = el('div', 'mdbody'); if (plain) body.textContent = text; else body.innerHTML = md(text); b.append(body);",
     "  const body = el('div', 'mdbody'); if (plain) body.innerHTML = linkHtml(esc(text)); else body.innerHTML = linkHtml(md(text)); b.append(body);   // 12-07 주소 누르기"),
    ("  $('#findBtn').style.display = inRoom ? '' : 'none';",
     "  $('#findBtn').style.display = inRoom ? '' : 'none';\n  $('#drawerBtn').style.display = inRoom ? '' : 'none';"),
]


def edit(path, pairs, tail=None, tail_before=None):
    s = open(path, encoding="utf-8", newline="").read()
    if "12-07 묶음 B" in s:
        print("이미 들어가 있음:", path)
        return
    crlf = "\r\n" in s
    s = s.replace("\r\n", "\n")
    for old, new in pairs:
        if s.count(old) != 1:
            sys.exit("자리를 못 찾음(%d) %s: %s" % (s.count(old), path, old[:80]))
        s = s.replace(old, new)
    if tail:
        if tail_before:
            i = s.rindex(tail_before)
            s = s[:i] + tail + s[i:]
        else:
            s = s.rstrip("\n") + "\n" + tail
    if crlf:
        s = s.replace("\n", "\r\n")
    open(path, "w", encoding="utf-8", newline="").write(s)
    print("넣음:", path)


edit(os.path.join(HERE, "app.js"), APP_EDITS, JS)
edit(os.path.join(HERE, "index.html"), [
    ('<button class="icon-btn" id="findBtn"', BTN + '<button class="icon-btn" id="findBtn"'),
    ("dialog.fwd{width:min(440px,92vw)", CSS + "dialog.fwd{width:min(440px,92vw)"),
])
