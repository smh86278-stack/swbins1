/* 작업대 — 요청 ↔ 코드 (12-15, Hoppscotch·httpsnippet 에서 기능만)
   fromCurl(텍스트)  : bash·크롬 「Copy as cURL (bash/cmd)」 → {method, url, headers:[[k,v]], body, notes:[]}
   toHttp / toPhpCurl / toGuzzle / toCurl(요청) : .http 블록 · PHP cURL · Guzzle · curl 명령
   phpArr(값)        : JSON 값 → PHP 배열 글자(짧은 문법) */
(function (root) {
  'use strict';

  // ---------- 셸 낱말 나누기 — bash('…' "…" $'…' \ 줄 이음) · cmd(^ 줄 이음·^" 이스케이프)
  function words(src) {
    let s = String(src || '').replace(/\r\n?/g, '\n');
    const cmd = /\^\n/.test(s) || /\^"/.test(s);
    if (cmd) return winArgs(s.replace(/\^\n/g, ' ').replace(/\^([\s\S])/g, '$1'));   // cmd 가 ^ 를 벗긴 뒤 curl.exe 가 윈도 규칙으로 나눈다
    s = s.replace(/\\\n/g, ' ');
    const out = []; let cur = null, i = 0;
    const push = () => { if (cur !== null) out.push(cur); cur = null; };
    while (i < s.length) {
      const c = s[i];
      if (/\s/.test(c)) { push(); i++; continue; }
      if (cur === null) cur = '';
      if (cmd && c === '^' && i + 1 < s.length) { cur += s[i + 1]; i += 2; continue; }
      if (!cmd && c === '\\' && i + 1 < s.length) { cur += s[i + 1]; i += 2; continue; }
      if (!cmd && c === '$' && s[i + 1] === "'") {                     // $'…' — \n \t \\ \' \xHH \uHHHH
        i += 2;
        while (i < s.length && s[i] !== "'") {
          if (s[i] === '\\' && i + 1 < s.length) {
            const n = s[i + 1], esc = { n: '\n', t: '\t', r: '\r', '\\': '\\', "'": "'", '"': '"', '0': '\0', e: '\x1b' };
            if (n === 'x' && /^[0-9a-f]{2}/i.test(s.slice(i + 2, i + 4))) { cur += String.fromCharCode(parseInt(s.slice(i + 2, i + 4), 16)); i += 4; continue; }
            if (n === 'u' && /^[0-9a-f]{4}/i.test(s.slice(i + 2, i + 6))) { cur += String.fromCharCode(parseInt(s.slice(i + 2, i + 6), 16)); i += 6; continue; }
            cur += n in esc ? esc[n] : '\\' + n; i += 2; continue;
          }
          cur += s[i++];
        }
        i++; continue;
      }
      if (c === "'" && !cmd) { const j = s.indexOf("'", i + 1); cur += s.slice(i + 1, j < 0 ? s.length : j); i = j < 0 ? s.length : j + 1; continue; }
      if (c === '"') {
        i++;
        while (i < s.length && s[i] !== '"') {
          if (cmd && s[i] === '^' && i + 1 < s.length) { cur += s[i + 1]; i += 2; continue; }
          if (cmd && s[i] === '\\' && s[i + 1] === '"') { cur += '"'; i += 2; continue; }   // cmd 판 크롬은 "" 안의 " 를 \" 로
          if (!cmd && s[i] === '\\' && /["\\$`\n]/.test(s[i + 1] || '')) { cur += s[i + 1]; i += 2; continue; }
          cur += s[i++];
        }
        i++; continue;
      }
      cur += c; i++;
    }
    push();
    return out;
  }

  function winArgs(s) {                                   // MSVC 인자 규칙 — 따옴표 켜고 끄기, 역슬래시 2n+1 개 + " 는 글자 "
    const out = []; let cur = null, q = false, i = 0;
    while (i < s.length) {
      const c = s[i];
      if (!q && /\s/.test(c)) { if (cur !== null) out.push(cur); cur = null; i++; continue; }
      if (cur === null) cur = '';
      if (c === '\\') {
        let n = 0; while (s[i] === '\\') { n++; i++; }
        if (s[i] === '"') { cur += '\\'.repeat(n >> 1); if (n & 1) { cur += '"'; i++; } }
        else cur += '\\'.repeat(n);
        continue;
      }
      if (c === '"') { if (q && s[i + 1] === '"') { cur += '"'; i += 2; continue; } q = !q; i++; continue; }
      cur += c; i++;
    }
    if (cur !== null) out.push(cur);
    return out;
  }

  const enc = s => encodeURIComponent(s).replace(/%20/g, '+');
  const b64 = s => (typeof btoa === 'function' ? btoa(unescape(encodeURIComponent(s))) : Buffer.from(s, 'utf8').toString('base64'));

  function fromCurl(text) {
    const w = words(text), notes = [];
    if (!w.length || !/^curl(\.exe)?$/i.test(w[0].split(/[\\/]/).pop())) throw new Error('curl 로 시작하는 명령을 붙여 넣으세요');
    let method = '', url = '', get = false, json = false;
    const headers = [], data = [], form = [];
    const hdr = (k, v) => headers.push([k.trim(), v.trim()]);
    const SKIP1 = new Set(['-o', '--output', '-m', '--max-time', '--connect-timeout', '--retry', '-w', '--write-out', '-x', '--proxy', '--cacert', '--cert', '--key', '-c', '--cookie-jar', '-T', '--upload-file', '--limit-rate', '-r', '--range', '--resolve', '--interface']);
    for (let i = 1; i < w.length; i++) {
      let a = w[i], v = null;
      const eq = /^(--[\w-]+)=(.*)$/s.exec(a); if (eq) { a = eq[1]; v = eq[2]; }
      const next = () => (v !== null ? v : w[++i] !== undefined ? w[i] : '');
      if (/^-[A-Za-z]./.test(a) && !/^-[HdXuAebFG]$/.test(a) && 'HdXuAebF'.includes(a[1]) && !a.startsWith('--')) { v = a.slice(2); a = a.slice(0, 2); }   // -XPOST · -H'…'
      switch (a) {
        case '-X': case '--request': method = next().toUpperCase(); break;
        case '-H': case '--header': { const h = next(), k = h.indexOf(':'); if (k > 0) hdr(h.slice(0, k), h.slice(k + 1)); break; }
        case '-d': case '--data': case '--data-ascii': case '--data-binary': case '--data-raw': {
          const d = next(); if (d.startsWith('@') && a !== '--data-raw') notes.push('파일에서 읽는 본문(' + d + ')은 옮기지 못했습니다'); else data.push(d); break; }
        case '--data-urlencode': { const d = next(), k = d.indexOf('='); data.push(k < 0 ? enc(d) : d.slice(0, k + 1) + enc(d.slice(k + 1))); break; }
        case '--json': data.push(next()); json = true; break;
        case '-F': case '--form': form.push(next()); break;
        case '-u': case '--user': hdr('Authorization', 'Basic ' + b64(next())); break;
        case '-A': case '--user-agent': hdr('User-Agent', next()); break;
        case '-e': case '--referer': hdr('Referer', next()); break;
        case '-b': case '--cookie': { const c = next(); if (c.includes('=')) hdr('Cookie', c); else notes.push('쿠키 파일(' + c + ')은 옮기지 못했습니다'); break; }
        case '-G': case '--get': get = true; break;
        case '-I': case '--head': method = 'HEAD'; break;
        case '--url': url = next(); break;
        case '--oauth2-bearer': hdr('Authorization', 'Bearer ' + next()); break;
        default:
          if (SKIP1.has(a)) { next(); break; }
          if (a.startsWith('-')) break;                                    // -s -L -k --compressed -v -i …
          if (!url) url = a;
      }
    }
    if (!url) throw new Error('주소(URL)를 찾지 못했습니다');
    if (!/^[a-z]+:\/\//i.test(url)) url = 'http://' + url;
    let body = data.join('&');
    if (get && body) { url += (url.includes('?') ? '&' : '?') + body; body = ''; }
    if (form.length) {
      const bd = '----DnCFormBoundary';
      body = form.map(f => { const k = f.indexOf('='), n = f.slice(0, k), val = f.slice(k + 1);
        if (val.startsWith('@')) { notes.push('파일 올리기(' + n + '=' + val + ')는 .http 에서 < 경로 로 바꿔 두었습니다');
          return '--' + bd + '\nContent-Disposition: form-data; name="' + n + '"; filename="' + val.slice(1).split(/[\\/;]/).pop() + '"\n\n< ' + val.slice(1).split(';')[0]; }
        return '--' + bd + '\nContent-Disposition: form-data; name="' + n + '"\n\n' + val; }).join('\n') + '\n--' + bd + '--';
      if (!headers.some(h => /^content-type$/i.test(h[0]))) hdr('Content-Type', 'multipart/form-data; boundary=' + bd);
    }
    if (json) {
      if (!headers.some(h => /^content-type$/i.test(h[0]))) hdr('Content-Type', 'application/json');
      if (!headers.some(h => /^accept$/i.test(h[0]))) hdr('Accept', 'application/json');
    }
    if (body && !form.length && !headers.some(h => /^content-type$/i.test(h[0]))) hdr('Content-Type', 'application/x-www-form-urlencoded');
    if (!method) method = body ? 'POST' : 'GET';
    return { method, url, headers, body, notes };
  }

  // ---------- 만들기
  const hlist = h => Array.isArray(h) ? h : Object.entries(h || {});
  const ctype = r => (hlist(r.headers).find(h => /^content-type$/i.test(h[0])) || [])[1] || '';
  const pq = s => "'" + String(s).replace(/\\/g, '\\\\').replace(/'/g, "\\'") + "'";      // PHP 작은따옴표
  const sq = s => "'" + String(s).replace(/'/g, "'\\''") + "'";                           // bash 작은따옴표

  function toHttp(r, name) {
    const L = [];
    if (name) L.push('### ' + name);
    L.push(r.method + ' ' + r.url);
    for (const [k, v] of hlist(r.headers)) L.push(k + ': ' + v);
    if (r.body) L.push('', r.body);
    return L.join('\n') + '\n';
  }

  function phpArr(v, ind) {
    ind = ind || '';
    const n = ind + '    ';
    if (v === null || v === undefined) return 'null';
    if (typeof v === 'boolean') return v ? 'true' : 'false';
    if (typeof v === 'number') return String(v);
    if (typeof v === 'string') return pq(v);
    if (Array.isArray(v)) return v.length ? '[\n' + v.map(x => n + phpArr(x, n) + ',').join('\n') + '\n' + ind + ']' : '[]';
    const ks = Object.keys(v);
    return ks.length ? '[\n' + ks.map(k => n + pq(k) + ' => ' + phpArr(v[k], n) + ',').join('\n') + '\n' + ind + ']' : '[]';
  }

  function toPhpCurl(r) {
    const hs = hlist(r.headers), L = ['$ch = curl_init();', 'curl_setopt_array($ch, [', '    CURLOPT_URL => ' + pq(r.url) + ',', '    CURLOPT_RETURNTRANSFER => true,'];
    if (r.method === 'HEAD') L.push('    CURLOPT_NOBODY => true,');
    else if (r.method === 'POST' && r.body) L.push('    CURLOPT_POST => true,');
    else if (r.method !== 'GET') L.push('    CURLOPT_CUSTOMREQUEST => ' + pq(r.method) + ',');
    if (hs.length) { L.push('    CURLOPT_HTTPHEADER => ['); for (const [k, v] of hs) L.push('        ' + pq(k + ': ' + v) + ','); L.push('    ],'); }
    if (r.body) {
      let j = null; if (/json/i.test(ctype(r))) { try { j = JSON.parse(r.body); } catch (e) {} }
      L.push('    CURLOPT_POSTFIELDS => ' + (j !== null && typeof j === 'object' ? 'json_encode(' + phpArr(j, '    ') + ', JSON_UNESCAPED_UNICODE)' : pq(r.body)) + ',');
    }
    L.push('    CURLOPT_CONNECTTIMEOUT => 10,', '    CURLOPT_TIMEOUT => 30,', ']);', '$response = curl_exec($ch);', 'if ($response === false) {',
      '    $error = curl_error($ch);', '    curl_close($ch);', "    throw new RuntimeException('요청 실패: ' . $error);", '}',
      '$status = curl_getinfo($ch, CURLINFO_HTTP_CODE);', 'curl_close($ch);');
    if (/json/i.test((hlist(r.headers).find(h => /^accept$/i.test(h[0])) || [])[1] || '') || /json/i.test(ctype(r))) L.push('$data = json_decode($response, true);');
    return L.join('\n') + '\n';
  }

  function toGuzzle(r) {
    const hs = hlist(r.headers).filter(h => !(r.body && /json/i.test(h[1]) && /^content-type$/i.test(h[0]) && jsonOk(r.body)));
    const opt = [];
    if (hs.length) opt.push("    'headers' => [\n" + hs.map(([k, v]) => '        ' + pq(k) + ' => ' + pq(v) + ',').join('\n') + '\n    ],');
    if (r.body) {
      const t = ctype(r);
      if (/json/i.test(t) && jsonOk(r.body)) opt.push("    'json' => " + phpArr(JSON.parse(r.body), '    ') + ',');
      else if (/x-www-form-urlencoded/i.test(t) && !/[\n]/.test(r.body)) {
        const f = {}; for (const p of r.body.split('&')) { const k = p.indexOf('='); f[dec(k < 0 ? p : p.slice(0, k))] = k < 0 ? '' : dec(p.slice(k + 1)); }
        opt.push("    'form_params' => " + phpArr(f, '    ') + ',');
      } else opt.push("    'body' => " + pq(r.body) + ',');
    }
    opt.push("    'http_errors' => false,");
    return ["$client = new \\GuzzleHttp\\Client(['timeout' => 30, 'connect_timeout' => 10]);",
      '$response = $client->request(' + pq(r.method) + ', ' + pq(r.url) + ', [', ...opt, ']);',
      '$status = $response->getStatusCode();', '$body = (string) $response->getBody();'].join('\n') + '\n';
  }
  function jsonOk(s) { try { const j = JSON.parse(s); return j !== null && typeof j === 'object'; } catch (e) { return false; } }
  function dec(s) { try { return decodeURIComponent(s.replace(/\+/g, ' ')); } catch (e) { return s; } }

  function toCurl(r) {
    const p = ['curl'];
    if (r.method === 'HEAD') p.push('-I'); else if (r.method !== 'GET' && !(r.method === 'POST' && r.body)) p.push('-X ' + r.method);
    p.push(sq(r.url));
    for (const [k, v] of hlist(r.headers)) p.push('-H ' + sq(k + ': ' + v));
    if (r.body) p.push('--data-raw ' + sq(r.body));
    return p.join(' \\\n  ') + '\n';
  }

  root.HttpCode = { words, fromCurl, toHttp, toPhpCurl, toGuzzle, toCurl, phpArr };
})(typeof window !== 'undefined' ? window : globalThis);
