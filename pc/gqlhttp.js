/* 작업대 .http — GraphQL · WebSocket 글 다루기 (12-16). 화면 없이 글만 보는 함수들(window.Gql).
   split(본문)     : 쿼리 + 맨 뒤 변수 JSON → {query, variables, err}          (PhpStorm HTTP Client 와 같은 모양)
   wsSteps(본문)   : === 로 나눈 메시지 · === wait-for-server → [{send}|{wait}]
   schema(응답)    : __schema 답 → 쓰기 쉬운 타입 표
   walk(글, 스키마): {probs:[[시작,끝,말,고칠 이름,갈래]], regs:[자동 완성 자리]} · complete(글, 자리, 스키마) */
(function (root) {
  'use strict';
  const T = 'kind name ofType { kind name ofType { kind name ofType { kind name ofType { kind name ofType { kind name } } } } }';
  const INTRO = 'query IntrospectionQuery { __schema { queryType { name } mutationType { name } subscriptionType { name } types { kind name description fields(includeDeprecated: true) { name description args { name description type { ' + T + ' } defaultValue } type { ' + T + ' } isDeprecated deprecationReason } inputFields { name description type { ' + T + ' } defaultValue } enumValues(includeDeprecated: true) { name isDeprecated } possibleTypes { name } } } }';

  function split(body) {
    const L = String(body || '').replace(/\s+$/, '').split('\n');
    for (let i = L.length - 1; i > 0; i--) {                                 // 뒤에서부터 — 빈 줄 다음 { 로 시작해 끝까지가 JSON 이면 변수
      if (!/^\s*\{/.test(L[i]) || L[i - 1].trim()) continue;
      const t = L.slice(i).join('\n');
      const end = L.slice(0, i).join('\n').length;
      try { return { query: L.slice(0, i).join('\n').trim(), variables: JSON.parse(t), err: '', end }; } catch (e) { if (/^\s*\{\s*("|$)/.test(L[i]) && /^\s*\{\s*"/.test(t)) return { query: L.slice(0, i).join('\n').trim(), variables: {}, err: '변수 JSON 을 읽지 못했습니다: ' + e.message, end }; }
    }
    return { query: L.join('\n').trim(), variables: null, err: '', end: L.join('\n').length };
  }
  function toPost(body) {                                                    // → 보낼 JSON 본문
    const s = split(body); if (s.err) throw new Error(s.err); if (!s.query) throw new Error('쿼리가 비었습니다');
    const ops = [...toks(s.query)].filter((t, i, a) => /^(query|mutation|subscription)$/.test(t.x) && depthAt(a, i) === 0), nm = ops.length === 1 ? (/^\w+$/.test((next(s.query, ops[0]) || {}).x || '') ? next(s.query, ops[0]).x : '') : '';
    return Object.assign({ query: s.query }, s.variables ? { variables: s.variables } : {}, nm ? { operationName: nm } : {});
  }
  const depthAt = (a, i) => { let d = 0; for (let j = 0; j < i; j++) d += /^[{([]$/.test(a[j].x) ? 1 : /^[})\]]$/.test(a[j].x) ? -1 : 0; return d; };
  const next = (s, t) => toks(s).find(x => x.a >= t.b);
  function wsSteps(body) {
    const out = []; let buf = [];
    const flush = () => { const t = buf.join('\n').trim(); if (t) out.push({ send: t }); buf = []; };
    for (const ln of String(body || '').split('\n')) { const m = /^===(?:\s+(wait-for-server))?\s*$/.exec(ln); if (!m) { buf.push(ln); continue; } flush(); if (m[1]) out.push({ wait: 1 }); }
    flush(); return out;
  }
  function toks(s) {
    const out = [], rx = /"""[\s\S]*?(?:"""|$)|"(?:[^"\\\n]|\\.)*"?|#[^\n]*|\.\.\.|\$?[A-Za-z_]\w*|-?\d[\w.+-]*|[^\s,\ufeff]/g; let m;
    while ((m = rx.exec(s))) if (m[0][0] !== '#') out.push({ x: m[0], a: m.index, b: m.index + m[0].length });
    return out;
  }
  const base = t => { while (t && t.ofType) t = t.ofType; return t ? t.name : ''; };
  const show = t => !t ? '' : t.kind === 'NON_NULL' ? show(t.ofType) + '!' : t.kind === 'LIST' ? '[' + show(t.ofType) + ']' : t.name;
  function schema(res) {
    const s = res && (res.data || res).__schema; if (!s) throw new Error((res && res.errors && res.errors[0] && res.errors[0].message) || '스키마 답이 아닙니다 — 서버가 introspection 을 막아 두었을 수 있습니다');
    const S = { types: {}, roots: { query: (s.queryType || {}).name, mutation: (s.mutationType || {}).name, subscription: (s.subscriptionType || {}).name } };
    const io = xs => { const o = {}; for (const a of xs || []) o[a.name] = { t: base(a.type), s: show(a.type), need: a.type.kind === 'NON_NULL' && a.defaultValue == null, d: a.description || '' }; return o; };
    for (const t of s.types || []) {
      const f = {}; for (const x of t.fields || []) f[x.name] = { t: base(x.type), s: show(x.type), args: io(x.args), d: x.description || '', dep: x.isDeprecated ? x.deprecationReason || '곧 없어짐' : '' };
      S.types[t.name] = { kind: t.kind, f, i: io(t.inputFields), e: (t.enumValues || []).map(e => e.name), p: (t.possibleTypes || []).map(p => p.name), d: t.description || '' };
    }
    return S;
  }
  const near = (n, xs) => { let b = '', bd = 3; for (const x of xs) { const d = dist(n.toLowerCase(), x.toLowerCase()); if (d < bd) { bd = d; b = x; } } return b; };
  function dist(a, b) { let p = Array.from({ length: b.length + 1 }, (_, i) => i); for (let i = 1; i <= a.length; i++) { const c = [i]; for (let j = 1; j <= b.length; j++) c[j] = Math.min(p[j] + 1, c[j - 1] + 1, p[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1)); p = c; } return p[b.length]; }
  const COMP = /^(OBJECT|INTERFACE|UNION)$/;

  function walk(src, S) {
    const s = src.replace(/\{\{[^{}\n]*\}\}/g, m => '0'.repeat(m.length)), k = toks(s), probs = [], regs = []; let i = 0, decl = null;
    const x = o => (k[i + (o || 0)] || {}).x, end = () => s.length, name = t => /^[A-Za-z_]\w*$/.test(t || '');
    const bad = (t, m, f, c) => probs.push([t.a, t.b, m, f || '', c || 'bad']);
    const ty = n => S && S.types[n];
    function value(tn) {                                                     // 값 하나 — 열거형·입력 객체 안까지
      const t = k[i]; if (!t) return; const T1 = ty(tn);
      if (t.x === '[') { i++; while (i < k.length && x() !== ']') { const at = i; value(tn); if (i === at) i++; } i++; return; }
      if (t.x === '{') { const r = { a: t.b, b: end(), k: 'args', m: T1 ? T1.i : {}, u: new Set() }; regs.push(r); i++; args('}', T1 && T1.kind === 'INPUT_OBJECT' ? T1.i : null, t, r, tn); return; }
      if (t.x[0] === '$') { if (decl && !decl.has(t.x)) bad(t, '선언하지 않은 변수입니다: ' + t.x); i++; return; }
      if (T1 && T1.kind === 'ENUM' && name(t.x) && t.x !== 'null' && !T1.e.includes(t.x)) bad(t, tn + ' 에 없는 값입니다: ' + t.x, near(t.x, T1.e));
      i++;
    }
    function args(close, A, at, r, what) {
      while (i < k.length && x() !== close) {
        const n = k[i]; if (!name(n.x)) { i++; continue; }
        r.u.add(n.x); const a = A && A[n.x]; if (A && !a) bad(n, what + ' 에 없는 인자입니다: ' + n.x, near(n.x, Object.keys(A)));
        i++; if (x() !== ':') continue;
        const c = k[i]; i++; regs.push({ a: c.b, b: k[i] && k[i].x !== close ? k[i].b : c.b + 1, k: 'value', t: a ? a.t : '' });
        if (x() !== close) value(a ? a.t : '');
      }
      if (k[i]) { r.b = k[i].a; i++; }
      if (A) { const miss = Object.keys(A).filter(n => A[n].need && !r.u.has(n)); if (miss.length) bad(at, '꼭 있어야 하는 인자가 빠졌습니다: ' + miss.map(n => n + ': ' + A[n].s).join(', ')); }
    }
    function dirs() { while (x() === '@') { i += 2; if (x() === '(') { const p = k[i], r = { a: p.b, b: end(), k: 'args', m: { if: { s: 'Boolean!' } }, u: new Set() }; i++; regs.push(r); args(')', null, p, r, ''); } } }
    function sel(tn) {
      const o = k[i], T1 = ty(tn), r = { a: o.b, b: end(), k: 'fields', t: tn }; regs.push(r); i++;
      while (i < k.length && x() !== '}') {
        if (x() === '...') { i++; if (x() === 'on') { const c = k[i + 1]; regs.push({ a: k[i].b, b: c ? c.b : k[i].b + 1, k: 'types', t: tn }); i += c && name(c.x) ? 2 : 1; if (S && c && name(c.x) && !ty(c.x)) bad(c, '없는 타입입니다: ' + c.x, near(c.x, Object.keys(S.types))); dirs(); if (x() === '{') sel(c ? c.x : ''); } else if (x() === '{' || x() === '@') { dirs(); if (x() === '{') sel(tn); } else { i++; dirs(); } continue; }
        let n = k[i]; if (!name(n.x)) { i++; continue; }
        i++; if (x() === ':') { i++; n = k[i]; if (!n || !name(n.x)) continue; i++; }
        const f = T1 && T1.f[n.x], meta = /^__/.test(n.x);
        if (T1 && COMP.test(T1.kind) && !f && !meta) bad(n, tn + ' 에 없는 필드입니다: ' + n.x, near(n.x, Object.keys(T1.f)));
        if (f && f.dep) bad(n, n.x + ' 은(는) 곧 없어집니다 — ' + f.dep, '', 'dep');
        if (x() === '(') { const p = k[i], q = { a: p.b, b: end(), k: 'args', m: f ? f.args : {}, u: new Set() }; regs.push(q); i++; args(')', f ? f.args : null, n, q, n.x); }
        else if (f) { const miss = Object.keys(f.args).filter(a => f.args[a].need); if (miss.length) bad(n, '꼭 있어야 하는 인자가 빠졌습니다: ' + miss.map(a => a + ': ' + f.args[a].s).join(', ')); }
        dirs();
        const F = f && ty(f.t), comp = F && COMP.test(F.kind);
        if (x() === '{') { if (F && !comp) bad(n, n.x + ' 은(는) ' + f.s + ' 이라 { } 를 붙일 수 없습니다'); sel(f ? f.t : ''); } else if (comp) bad(n, n.x + ' 은(는) ' + f.s + ' — 받을 필드를 { } 에 적으세요');
      }
      if (k[i]) { r.b = k[i].a; i++; } else bad(o, '닫는 } 가 없습니다');
    }
    while (i < k.length) {
      const t = k[i];
      if (t.x === '{') { if (S && i && k[i - 1] && k[i - 1].x === '}' && probs.length === 0 && /^\{\s*"/.test(s.slice(t.a))) break; decl = new Set(); sel(S ? S.roots.query : ''); continue; }
      if (/^(query|mutation|subscription)$/.test(t.x)) {
        i++; if (name(x())) i++; decl = new Set();
        if (x() === '(') { i++; while (i < k.length && x() !== ')') { if (x()[0] === '$' && x(1) === ':') { decl.add(x()); i += 2; regs.push({ a: k[i - 1].b, b: k[i] ? k[i].b : k[i - 1].b + 1, k: 'inputs' }); while (x() === '[') i++; const c = k[i]; if (S && c && name(c.x) && !ty(c.x)) bad(c, '없는 타입입니다: ' + c.x, near(c.x, Object.keys(S.types))); } i++; } i++; }
        dirs(); if (x() === '{') { if (S && !S.roots[t.x]) bad(t, '이 서버에는 ' + t.x + ' 이(가) 없습니다'); sel(S ? S.roots[t.x] || '' : ''); } continue;
      }
      if (t.x === 'fragment') { const c = k[i + 3]; i += 4; decl = null; if (S && c && !ty(c.x)) bad(c, '없는 타입입니다: ' + c.x, near(c.x, Object.keys(S.types))); dirs(); if (x() === '{') sel(c ? c.x : ''); continue; }
      i++;
    }
    return { probs, regs };
  }
  function complete(src, off, S) {
    const a = src.slice(0, off).search(/[$\w]*$/), r = walk(src, S).regs.filter(g => g.a <= a && a <= g.b).sort((p, q) => q.a - p.a)[0], L = [];
    if (!r) return src.slice(0, a).trim() ? { from: a, list: [] } : { from: a, list: ['query', 'mutation', 'subscription'].filter(n => S.roots[n]).map(n => ({ l: n, d: S.roots[n] })) };
    const T1 = S.types[r.t];
    if (r.k === 'fields') { for (const n in (T1 || { f: {} }).f) { const f = T1.f[n], F = S.types[f.t], need = Object.keys(f.args).filter(q => f.args[q].need); L.push({ l: n, d: f.s + (f.dep ? ' · 곧 없어짐' : ''), doc: f.d, s: n + (need.length ? '(' + need.map((q, i) => q + ': ${' + (i + 1) + '}').join(', ') + ')' : '') + (F && COMP.test(F.kind) ? ' {\n\t$0\n}' : '') }); } L.push({ l: '__typename', d: 'String!' }); }
    else if (r.k === 'args') for (const n in r.m) { if (!r.u.has(n) || n === src.slice(a).match(/^\w*/)[0]) L.push({ l: n, d: r.m[n].s, doc: r.m[n].d, s: n + ': ' }); }
    else if (r.k === 'value') for (const e of T1 && T1.kind === 'ENUM' ? T1.e : r.t === 'Boolean' ? ['true', 'false'] : []) L.push({ l: e, d: r.t });
    else if (r.k === 'types') for (const n of T1 && T1.p.length ? T1.p : Object.keys(S.types).filter(n => COMP.test(S.types[n].kind) && !/^__/.test(n))) L.push({ l: n, d: S.types[n].kind.toLowerCase() });
    else for (const n in S.types) if (/^(SCALAR|ENUM|INPUT_OBJECT)$/.test(S.types[n].kind)) L.push({ l: n, d: S.types[n].kind.toLowerCase() });
    return { from: a, list: L };
  }
  const api = { INTRO, split, toPost, wsSteps, schema, walk, complete };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.Gql = api;
})(typeof window !== 'undefined' ? window : globalThis);
