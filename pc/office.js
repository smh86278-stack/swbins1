/* D&C 빌딩(12-02) — 맡긴 일을 이모티콘 캐릭터들이 하는 건물 키우기 화면, 쿼터뷰(아이소메트릭). ui.html 이 Office.mount(host, opts) 로 띄우고 .stop() 으로 멈춘다.
   opts = {threads: () => 대화 목록, open: key => 그 대화 열기, api: 경로 => JSON, emo: () => emotes.json, close}
   - 끝낸 일 = 경험치(서버 /api/office, 이 PC 에만) → Lv 이 곧 층수. 층마다 방이 하나씩 늘어난다(업무방 · 탕비실 · 휴게실 · 오락실 …).
   - 층 = 쿼터뷰 방 하나(바닥 마름모 + 벽 두 면). 1층이 맨 아래, 위층이 위로 쌓인다.
   - 일하는 중 대화 하나 = 1층 책상 하나 + 캐릭터 한 명. 답 기다림이면 손 들고 「?」. 끝나면 축하 → 쉬러 간다. 오류면 울상.
   - 오늘 일이 많을수록 기운이 떨어진다 → 느려지고 · 졸고 · 지친 얼굴. 기운이 떨어지면 쉬던 캐릭터가 옆 책상에서 돕는다.
   - 쉬는 캐릭터는 엘리베이터를 타고 열린 방으로 놀러 간다(오락실에선 게임, 노래방에선 노래).
   - 가구는 그림(emotes/props/*.png, props.json)이 있으면 그림, 없으면 쿼터뷰 상자. */
(function () {
  'use strict';
  const RW = 8, RD = 5, TW = 60, TH = 30, WH = 84;                 // 방 크기(칸) · 칸 크기 · 벽 높이
  const OX = RD * TW / 2 + 6, OY = WH + 16, BW = (RW + RD) * TW / 2 + 12, BH = OY + (RW + RD) * TH / 2 + 14;
  const iso = (gx, gy) => [OX + (gx - gy) * TW / 2, OY + (gx + gy) * TH / 2];
  const ELEV = [0.35, 4.2];                                          // 왼쪽 벽 엘리베이터 앞
  const SPEED = [1, 0.8, 0.6, 0.45], LEVEL_TEXT = ['쌩쌩', '조금 지침', '많이 지침', '녹초'];
  const DESKS = [[0.8, 1.7], [3.2, 1.7], [5.6, 1.7], [0.8, 3.5], [3.2, 3.5], [5.6, 3.5]];
  let ROOM_ART = {};                                               // 12-03 방 그림(emotes/rooms/rooms.json — {방: {file, x, y, w, desks?, spots?}})
  const deskList = () => (ROOM_ART.work && ROOM_ART.work.desks) || DESKS;
  const SEAT = d => { const k = deskList()[d]; return ROOM_ART.work && ROOM_ART.work.desks ? [k[0], k[1]] : [k[0] + 0.9, k[1] - 0.35]; };
  // 가구 [모양, gx, gy, sx, sy, 높이 px, 색, 그림 너비 px, 올림 px]
  const PROPS = {
    work: [...DESKS.map(([x, y]) => ['desk', x, y, 1.6, 0.8, 18, '#A8744C', 96]), ...DESKS.map(([x, y]) => ['monitor', x + 0.15, y + 0.2, 0.5, 0.2, 16, '#2F3340', 0, 18]),
      ['plant', 7.3, 0.3, 0.5, 0.5, 30, '#5E9A4A', 40]],
    pantry: [['counter', 1.2, 0.15, 3, 0.8, 24, '#C9CFC8', 150], ['fridge', 4.6, 0.15, 0.9, 0.8, 56, '#F4F6F8', 56], ['table', 3, 3, 1, 1, 14, '#C9A27A', 64], ['plant', 7.3, 0.3, 0.5, 0.5, 30, '#5E9A4A', 40]],
    lounge: [['sofa', 1.2, 0.3, 2.2, 0.9, 18, '#B85A4E', 120], ['sofa', 4.6, 0.3, 2.2, 0.9, 18, '#B85A4E', 120], ['rug', 2.2, 2, 3.4, 2, 0, '#E3C9A8'], ['table', 3.3, 2.5, 1.2, 0.8, 10, '#C9A27A', 64]],
    arcade: [['arcade', 1.2, 0.2, 0.9, 0.7, 48, '#5A3AA0', 50], ['arcade', 2.4, 0.2, 0.9, 0.7, 48, '#3A6AC0', 50], ['arcade', 3.6, 0.2, 0.9, 0.7, 48, '#C03A5A', 50],
      ['pingpong', 4.4, 2.4, 2.4, 1.3, 12, '#2E7A4A', 130]],
    garden: [['tree', 1.2, 0.6, 0.8, 0.8, 54, '#4E8A3E', 70], ['tree', 6.4, 0.6, 0.8, 0.8, 54, '#4E8A3E', 70], ['bench', 3, 0.4, 2, 0.6, 12, '#9A6A44', 100], ['flowers', 1.2, 3.8, 3, 0.6, 8, '#E86A8A', 140]],
    meeting: [['bigtable', 2, 1.8, 4, 1.4, 14, '#B4BAC8', 190], ['board', 6.8, 0.3, 0.8, 0.3, 44, '#FAFAFA', 60]],
    nap: [['bed', 1.2, 0.4, 1.4, 2, 10, '#F4F0FA', 90], ['bed', 3.2, 0.4, 1.4, 2, 10, '#F4F0FA', 90], ['bed', 5.2, 0.4, 1.4, 2, 10, '#F4F0FA', 90]],
    karaoke: [['screen', 2.5, 0.2, 3, 0.4, 44, '#140C1C', 150], ['sofa', 2.5, 3.4, 3, 0.8, 16, '#7A3A80', 150]],
    gym: [['treadmill', 1.2, 0.5, 1, 2, 14, '#3A3A3A', 80], ['treadmill', 3, 0.5, 1, 2, 14, '#3A3A3A', 80], ['weights', 5, 1, 1.6, 1, 10, '#555555', 90]],
    library: [['shelf', 1.2, 0.15, 1.4, 0.5, 58, '#7A5236', 70], ['shelf', 2.8, 0.15, 1.4, 0.5, 58, '#7A5236', 70], ['shelf', 4.4, 0.15, 1.4, 0.5, 58, '#7A5236', 70],
      ['armchair', 5.2, 2.6, 1, 1, 18, '#6A8A5A', 60]],
  };
  const SPOTS = { pantry: [[2, 1.3], [3.4, 2.6], [4.2, 3.4], [6, 2]], lounge: [[1.8, 0.9], [2.8, 0.9], [5.2, 0.9], [6.2, 0.9], [3, 3.2]], arcade: [[1.6, 1.3], [2.8, 1.3], [4, 1.3], [4.2, 3], [6.9, 3]],
    garden: [[3.4, 1.2], [4.4, 1.2], [2.4, 2.6], [5.2, 2.8]], meeting: [[2.5, 1.5], [4, 1.5], [5.5, 1.5], [3.5, 3.6]], nap: [[1.9, 1.4], [3.9, 1.4], [5.9, 1.4]],
    karaoke: [[3.2, 1.6], [4.3, 1.8], [3.3, 3.2], [4.6, 3.2]], gym: [[1.7, 1.5], [3.5, 1.5], [5.8, 2.6]], library: [[1.9, 1.1], [3.5, 1.1], [5.7, 2.5], [4.2, 3.2]], work: [[7, 3.6], [6.6, 4.3]] };
  const LOOK = { work: ['#F3EBDD', '#E6DAC6', '#D9C2A0', '#CDB592'], pantry: ['#E6F0E4', '#D6E3D3', '#D7DDD8', '#C6CEC8'], lounge: ['#F4E3D3', '#E8D2BE', '#C99A72', '#BB8C64'],
    arcade: ['#3A3456', '#2E2A44', '#2A2340', '#3F3A5C'], garden: ['#CFE8F3', '#BFDCEA', '#9CC77A', '#8DBA6A'], meeting: ['#E9ECF2', '#DADFE8', '#B5BCCB', '#A7AEBF'],
    nap: ['#DCD6EE', '#CEC6E6', '#B8ADD6', '#ACA0CC'], karaoke: ['#3A2440', '#2E1C34', '#5A3A60', '#4E3054'], gym: ['#EDEDED', '#DEDEDE', '#9A9A9A', '#8A8A8A'],
    library: ['#EFE2CC', '#E2D2B6', '#9A7450', '#8A6440'] };                   // [왼벽, 오른벽, 바닥1, 바닥2]
  const PLAY = { pantry: ['like', 'thanks'], lounge: ['heart', 'laugh', 'sleepy'], arcade: ['wow', 'laugh', 'surprised'], garden: ['hi', 'heart'],
    meeting: ['thinking', 'ok'], nap: ['sleepy'], karaoke: ['laugh', 'congrats', 'wow'], gym: ['cheer', 'done'], library: ['thinking', 'seen'], work: ['like', 'hi'] };
  const DOING = { pantry: '커피 타임', lounge: '수다 떠는 중', arcade: '게임 중', garden: '바람 쐬는 중', meeting: '회의 중', nap: '낮잠', karaoke: '노래 중',
    gym: '운동 중', library: '책 읽는 중', work: '서성이는 중' };
  const FX = { arcade: '🎮', karaoke: '♪', pantry: '☕' };
  // 12-03 쉬는 동안 하는 짓 — [얼굴들(차례로), 움직임(data-s), 머리 위 글자, 초]
  const ACTS = { stretch: [['cheer', 'ok'], 'stretch', '~', 1.8], spin: [['laugh', 'wow'], 'spin', '✦', 1.3], hop: [['hi', 'laugh'], 'jump', '', 1.6],
    look: [['seen', 'question'], '', '?', 2.4], yawn: [['sleepy'], 'nod', '💤', 2.6], trip: [['surprised', 'sad', 'sorry'], 'trip', '!', 2.6],
    wiggle: [['laugh', 'heart'], 'wiggle', '♪', 2.4], wave: [['hi', 'like'], 'wave', '👋', 2.2], sway: [['heart', 'laugh'], 'sway', '♪', 2.6] };
  const SIT_ACTS = ['look', 'yawn', 'wiggle', 'wave', 'sway'];                      // 앉아서도 하는 것
  const ROOM_ACT = { gym: [['cheer', 'done'], 'squat', '💪', 3], karaoke: [['laugh', 'congrats', 'wow'], 'wiggle', '♪', 3], arcade: [['wow', 'surprised', 'laugh'], 'mash', '🎮', 3],
    library: [['thinking', 'seen'], 'read', '📖', 3.5], pantry: [['like', 'heart'], 'sip', '☕', 3], garden: [['heart', 'hi'], 'lean', '🌸', 2.6],
    meeting: [['thinking', 'ok'], 'nod', '💬', 3], lounge: [['laugh', 'heart'], 'chat', '♪', 2.6], nap: [['sleepy'], 'nap', 'z', 4], work: [['like', 'hi'], 'stretch', '', 2] };
  const CHAT = [[['hi', 'laugh', 'thinking', 'laugh'], 'chat', '💬', 4], [['laugh', 'ok', 'surprised', 'heart'], 'chat', '', 4]];
  const HIGH5 = [['hi', 'congrats'], 'jump', '✋', 1.6];
  const ACT_TEXT = { stretch: '기지개', spin: '빙글빙글', hop: '깡충', look: '두리번두리번', yawn: '하품', trip: '꽈당!', wiggle: '들썩들썩', wave: '손 흔들기', sway: '흥얼흥얼', chat: '수다 떠는 중', high5: '하이파이브!' };
  // 12-08 사용자 「냉장고도 열리고 · 물도 나오고 싱크대 · 음료도 뽑아 먹고」 — 사물 앞에 가서 쓰기: [쓰는 동안 표정, 동작, 효과, 초, 다 쓰고 나서 동작(없으면 끝), 글]
  const USE = {
    fridge: [['thinking', 'wow'], 'peek', '🧃', 2.6, 'sip', '냉장고 여는 중'], vending: [['thinking', 'ok', 'wow'], 'press', '🥤', 2.8, 'sip', '음료 뽑는 중'],
    cooler: [['ok'], 'press', '💧', 2.2, 'sip', '물 받는 중'], counter: [['thinking', 'ok'], 'wash', '💧', 3.2, 'sip', '커피 내리는 중'],
    arcade: [['wow', 'surprised', 'laugh'], 'mash', '🎮', 4, '', '오락하는 중'], printer: [['thinking', 'ok'], 'press', '📄', 2.4, '', '출력하는 중'],
    treadmill: [['cheer', 'done'], 'squat', '🏃', 4, '', '달리기'], shelf: [['thinking', 'ok'], 'peek', '📖', 2.4, 'read', '책 고르는 중'],
  };
  const USE_NAME = { fridge: '냉장고', vending: '자판기', cooler: '정수기', counter: '싱크대', arcade: '오락기', printer: '프린터', treadmill: '러닝머신', shelf: '책장' };
  const TALL = new Set(['bob', 'bun', 'glasses', 'hoodie', 'chief', 'sales', 'design', 'fixer']);   // 12-16 새로 그린 6등신 사람 — 머리가 작아 더 크게(.tall) 보이고, 뛸 때도 새 걷기 그림. 동물은 통통한 새 그림(아래 크기로)
  const SEATED_ART = new Set([...TALL, 'koala', 'otter', 'shiba', 'penguin', 'cat', 'tanuki', 'bear', 'rabbit']);   // 12-16 새로 그린 그림 — 마시기·읽기가 앉은 모습
  const CH_SIZE = { penguin: 0.9, otter: 0.94, shiba: 0.94, koala: 0.96, cat: 0.94, tanuki: 0.96, rabbit: 0.94 };   // 12-08 그림은 모두 칸에 꽉 차 동물이 사람보다 컸다 — RPG 지도에선 사람 키에 맞춰 줄인다
  const rnd = (a, b) => a + Math.random() * (b - a), pick = a => a[Math.floor(Math.random() * a.length)];
  const today = ts => ts && new Date(ts * 1000).toDateString() === new Date().toDateString();
  const E = (t, c, x) => { const e = document.createElement(t); if (c) e.className = c; if (x != null) e.textContent = x; return e; };
  const SVG = (t, a) => { const e = document.createElementNS('http://www.w3.org/2000/svg', t); for (const k in a || {}) e.setAttribute(k, a[k]); return e; };
  const pts = a => a.map(p => p[0].toFixed(1) + ',' + p[1].toFixed(1)).join(' ');
  const up = (p, h) => [p[0], p[1] - h];
  const shade = (hex, f) => { const n = parseInt(hex.slice(1), 16), c = [n >> 16, (n >> 8) & 255, n & 255].map(v => Math.max(0, Math.min(255, Math.round(v * f)))); return '#' + c.map(v => v.toString(16).padStart(2, '0')).join(''); };
  const night = () => { const h = new Date().getHours(); return h >= 20 || h < 7; };
  const isSess = k => String(k || '').startsWith('cc:');                     // 12-10 Claude Code 세션(메신저 대화 아님)
  // 12-10 시간대 — 낮잠은 점심(12~13시)·밤에만, 노래방·오락실은 근무 시간(평일 9~18시, 점심 빼고)엔 네 번에 한 번만
  const workHour = () => { const d = new Date(), h = d.getHours(), w = d.getDay(); return w > 0 && w < 6 && h >= 9 && h < 18 && h !== 12; };
  const roomOk = r => r === 'nap' ? (new Date().getHours() === 12 || night()) : (r === 'karaoke' || r === 'arcade') && workHour() ? Math.random() < 0.25 : true;
  const GROUP = { meeting: 1 };                                             // 혼자 가지 않는 방 — 같이 갈 사람을 데려간다
  const skyCol = () => { const h = new Date().getHours(); return h >= 6 && h < 9 ? '#F6D3A0' : h >= 9 && h < 17 ? '#9FD3F0' : h >= 17 && h < 19 ? '#E99A72' : '#24305A'; };

  // 층마다 「길」 — 좌표를 화면으로 · 엘리베이터 자리 · 길찾기. 상자 방은 바닥 칸(gx, gy), 그림 방(12-03)은 그림 원본 px(720 폭)
  const ART_W = 720, CELL0 = 10;
  function gridNav() {
    return { art: false, scale: 1, speed: 1.7, jitter: 0.15, door: ELEV, spots: null, sx: (dx, dy) => dx - dy,
      screen: (x, y) => { const [a, b] = iso(x, y); return [a, b, Math.round((x + y) * 10 + 5)]; },
      route: (a, b) => Math.abs(b[0] - a[0]) > 0.3 && Math.abs(b[1] - a[1]) > 0.3 ? [[b[0], a[1]], b] : [b] };   // 바닥 칸 줄 따라 한 번 꺾어서
  }
  function artNav(ra) {
    const AWd = ra.aw || ART_W, k = ra.w / AWd, walk = ra.walk, holes = ra.holes || [], CELL = ra.top ? 16 : CELL0;   // 12-05 넓은 층(top)은 그림이 3648px — 칸을 크게
    const inP = (pg, x, y) => { let c = false; for (let i = 0, j = pg.length - 1; i < pg.length; j = i++) { const [xi, yi] = pg[i], [xj, yj] = pg[j]; if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) c = !c; } return c; };
    const W = Math.ceil(AWd / CELL), H = Math.ceil((ra.ah || ART_W * 1.2) / CELL);
    let grid = null;
    const cells = () => { if (grid) return; grid = new Uint8Array(W * H); for (let j = 0; j < H; j++) for (let i = 0; i < W; i++) { const x = i * CELL + CELL / 2, y = j * CELL + CELL / 2; grid[j * W + i] = inP(walk, x, y) && !holes.some(h => inP(h, x, y)) ? 1 : 0; } };
    const free = (x, y) => { const i = Math.floor(x / CELL), j = Math.floor(y / CELL); return i >= 0 && j >= 0 && i < W && j < H && grid[j * W + i] === 1; };
    const clear = (a, b) => { const n = Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / 4); for (let s = 1; s < n; s++) { const t = s / n; if (!free(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)) return false; } return true; };
    const snap = (x, y) => { let best = -1, bd = Infinity; for (let n = 0; n < W * H; n++) if (grid[n]) { const d = ((n % W) * CELL + CELL / 2 - x) ** 2 + (Math.floor(n / W) * CELL + CELL / 2 - y) ** 2; if (d < bd) { bd = d; best = n; } } return best; };
    const ctr = n => [(n % W) * CELL + CELL / 2, Math.floor(n / W) * CELL + CELL / 2];
    // 12-03 줄눈 따라 걷기 — 곧은 길 한 토막을 바닥 줄 두 방향(u: 왼쪽 위→앞, v: 앞→오른쪽 위)으로 나눠 한 번 꺾는다.
    // 방마다 그림 각도가 달라 rooms.json axes 로 맞추고, 없으면 쿼터뷰 2:1. 꺾는 자리가 가구에 막히면 반대로, 둘 다 막히면 그 토막만 곧게
    const nrm = v => { const l = Math.hypot(v[0], v[1]) || 1; return [v[0] / l, v[1] / l]; };
    const U = nrm((ra.axes || [])[0] || [2, 1]), V = nrm((ra.axes || [])[1] || [2, -1]), DET = U[0] * V[1] - U[1] * V[0];
    function bend(p, q) {
      const dx = q[0] - p[0], dy = q[1] - p[1], su = (dx * V[1] - dy * V[0]) / DET, tv = (U[0] * dy - U[1] * dx) / DET;
      if (Math.abs(su) < 8 || Math.abs(tv) < 8) return [q];                     // 거의 줄 방향이면 그대로
      const cu = [p[0] + U[0] * su, p[1] + U[1] * su], cv = [p[0] + V[0] * tv, p[1] + V[1] * tv];
      const ok = c => free(...c) && clear(p, c) && clear(c, q);
      const order = Math.abs(su) >= Math.abs(tv) ? [cu, cv] : [cv, cu];
      for (const c of order) if (ok(c)) return [c, q];
      return [q];
    }
    const along = (a, pts) => { const out = []; let p = a; for (const q of pts) { out.push(...bend(p, q)); p = q; } return out; };
    function astar(s, g) {                                 // 8방향 A* — 작은 이진 힙
      const gs = new Float32Array(W * H).fill(Infinity), from = new Int32Array(W * H).fill(-1), heap = [];
      const hx = n => { const dx = Math.abs(n % W - g % W), dy = Math.abs(Math.floor(n / W) - Math.floor(g / W)); return Math.max(dx, dy) + 0.414 * Math.min(dx, dy); };
      const push = (f, n) => { heap.push([f, n]); let i = heap.length - 1; while (i > 0) { const q = (i - 1) >> 1; if (heap[q][0] <= heap[i][0]) break; [heap[q], heap[i]] = [heap[i], heap[q]]; i = q; } };
      const pop = () => { const top = heap[0], end = heap.pop(); if (heap.length) { heap[0] = end; let i = 0; for (;;) { const l = 2 * i + 1, r = l + 1; let m = i; if (l < heap.length && heap[l][0] < heap[m][0]) m = l; if (r < heap.length && heap[r][0] < heap[m][0]) m = r; if (m === i) break; [heap[m], heap[i]] = [heap[i], heap[m]]; i = m; } } return top; };
      gs[s] = 0; push(hx(s), s);
      while (heap.length) {
        const [, n] = pop(); if (n === g) break;
        const x = n % W, y = Math.floor(n / W);
        for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
          if (!dx && !dy) continue; const nx = x + dx, ny = y + dy; if (nx < 0 || ny < 0 || nx >= W || ny >= H) continue;
          const m = ny * W + nx; if (!grid[m] || (dx && dy && (!grid[y * W + nx] || !grid[ny * W + x]))) continue;   // 모서리 자르기 금지
          const c = gs[n] + (dx && dy ? 1.414 : 1); if (c < gs[m]) { gs[m] = c; from[m] = n; push(c + hx(m), m); }
        }
      }
      if (from[g] < 0 && s !== g) return null;
      const out = []; for (let n = g; n !== s; n = from[n]) out.unshift(ctr(n)); return out;
    }
    return { art: true, top: !!ra.top, rpg: !!ra.rpg, scale: ra.scale || 1, speed: ra.spd || (ra.rpg ? 95 : (ra.top ? 80 : 57) / k), /* 12-08 2D RPG 지도(rpg)는 칸 걸음 속도 */ jitter: ra.top ? 14 : 8, door: ra.door || [ART_W / 2, ART_W * 0.8], spots: ra.spots || null, sx: dx => dx,
      screen: (x, y) => [ra.x + x * k, ra.y + y * k, Math.round(y) + 10],
      route(a, b) {                                       // 바닥 안에서 가구를 돌아가는 길 — 끝점(소파·침대 위)은 가구 안이어도 된다
        if (!walk) return [b];
        cells();
        if (free(...a) && free(...b) && clear(a, b)) return along(a, [b]);
        const s = snap(...a), g = snap(...b); if (s < 0 || g < 0) return [b];
        const mid = astar(s, g); if (!mid) return [b];
        const P = [a, ...mid], out = [];                   // 줄 당기기 — 보이는 가장 먼 점으로 바로
        for (let i = 0; i < P.length - 1;) { let j = P.length - 1; while (j > i + 1 && !clear(P[i], P[j])) j--; out.push(P[j]); i = j; }
        const last = out[out.length - 1]; if (!last || last[0] !== b[0] || last[1] !== b[1]) out.push(b);
        return along(a, out);
      } };
  }

  function shell(room) {                              // 바닥 · 벽 · 창 · 엘리베이터 — 방마다 SVG 하나
    const [lw, rw, f1, f2] = LOOK[room] || LOOK.work, s = SVG('svg', { class: 'of-shell', width: BW, height: BH, viewBox: '0 0 ' + BW + ' ' + BH });
    const P = (a, fill, extra) => s.append(SVG('polygon', Object.assign({ points: pts(a), fill }, extra || {})));
    const A = iso(0, 0), B = iso(RW, 0), C = iso(RW, RD), D = iso(0, RD);
    P([up(A, WH), up(D, WH), D, A], lw); P([up(A, WH), up(B, WH), B, A], rw);
    P([up(A, WH), up(D, WH), up(D, WH + 6), up(A, WH + 6)], shade(lw, 0.8)); P([up(A, WH), up(B, WH), up(B, WH + 6), up(A, WH + 6)], shade(rw, 0.8));
    for (let x = 0; x < RW; x++) for (let y = 0; y < RD; y++) P([iso(x, y), iso(x + 1, y), iso(x + 1, y + 1), iso(x, y + 1)], (x + y) % 2 ? f1 : f2);
    s.append(SVG('polyline', { points: pts([D, C, B]), fill: 'none', stroke: shade(f2, 0.7), 'stroke-width': 4 }));   // 바닥 앞 가장자리(잘라 낸 단면)
    P([up(A, 4), up(D, 4), D, A], shade(lw, 0.85)); P([up(A, 4), up(B, 4), B, A], shade(rw, 0.85));                // 걸레받이
    if (room !== 'garden') for (const gx of [2.4, 4.8]) {                    // 오른쪽 벽 창 두 개 — 이 PC 시각 하늘
      const w = [up(iso(gx, 0), 66), up(iso(gx + 1.4, 0), 66), up(iso(gx + 1.4, 0), 28), up(iso(gx, 0), 28)];
      P(w, skyCol(), { stroke: shade(rw, 0.6), 'stroke-width': 3 });
      s.append(SVG('line', { x1: (w[0][0] + w[1][0]) / 2, y1: (w[0][1] + w[1][1]) / 2, x2: (w[3][0] + w[2][0]) / 2, y2: (w[3][1] + w[2][1]) / 2, stroke: shade(rw, 0.6), 'stroke-width': 2 }));
    }
    const e0 = iso(0, 3.6), e1 = iso(0, 4.8);                                // 왼쪽 벽 엘리베이터
    P([up(e0, 60), up(e1, 60), e1, e0], '#9AA0A8', { stroke: '#5A5F66', 'stroke-width': 2 });
    s.append(SVG('line', { x1: (e0[0] + e1[0]) / 2, y1: (e0[1] + e1[1]) / 2 - 60, x2: (e0[0] + e1[0]) / 2, y2: (e0[1] + e1[1]) / 2, stroke: '#5A5F66', 'stroke-width': 2 }));
    return s;
  }
  function boxEl(p) {                                 // 그림이 없을 때 — 쿼터뷰 상자
    const [kind, gx, gy, sx, sy, h, col, , lift] = p, L = lift || 0;
    const s = SVG('svg', { class: 'of-box', width: BW, height: BH, viewBox: '0 0 ' + BW + ' ' + BH });
    const a = up(iso(gx, gy), L), b = up(iso(gx + sx, gy), L), c = up(iso(gx + sx, gy + sy), L), d = up(iso(gx, gy + sy), L);
    const P = (q, fill) => s.append(SVG('polygon', { points: pts(q), fill, stroke: shade(col, 0.55), 'stroke-width': 1, 'stroke-linejoin': 'round' }));
    if (h > 0) { P([d, c, up(c, h), up(d, h)], shade(col, 0.82)); P([b, c, up(c, h), up(b, h)], shade(col, 0.68)); }
    P([up(a, h), up(b, h), up(c, h), up(d, h)], col);
    if (kind === 'arcade') P([up(d, h - 8), up(c, h - 8), up(c, h - 26), up(d, h - 26)], '#7FE0F0');
    if (kind === 'monitor') P([up(d, 3), up(c, 3), up(c, h - 2), up(d, h - 2)], '#6FA0C8');
    return s;
  }

  function mount(host, opts) {
    const root = E('div', 'of');
    const top = E('div', 'of-top'), main = E('div', 'of-main'), wrap = E('div', 'of-wrap'), bldg = E('div', 'of-bldg'), side = E('aside', 'of-side');
    const stage = E('div', 'of-stage'), tabs = E('div', 'of-tabs');
    wrap.append(bldg); stage.append(tabs, wrap); main.append(stage, side); root.append(top, main); host.replaceChildren(root);
    let curFloor = 0; try { curFloor = +localStorage.getItem('dnc-office-floor') || 0; } catch (e) {}
    let wantFloor = curFloor;                            // 12-05 기억한 층 — 사무실 자료(Lv)가 오기 전 1층만 있을 때 덮어쓰지 않게
    if (opts.mini) { root.classList.add('mini'); curFloor = 0; root.title = '누르면 메신저 사무실'; root.onclick = opts.go || (() => window.open('/?office=1', '_blank')); }   // D&C 홈의 작은 업무방·메신저 새 대화 화면(opts.go) — 1층만
    const fit = () => {
      const r = floors[curFloor]; if (!r) return;
      bldg.classList.toggle('wide', !!r.nav.top); bldg.classList.toggle('one', !!r.nav.top && r.w <= 700);   // 방 하나짜리 층(2층~)
      if (r.nav.top) {                                   // 12-05 넓은 한 층(위에서 보기) — 높이에 맞추고 옆으로는 끌기·휠로 넘겨 본다
        const pad = opts.mini ? 4 : 48, wide = r.w > 700;   // 넓은 층(1층)은 높이에 맞춰 옆으로 넘기고, 방 하나짜리(2층~)는 화면에 다 들어오게
        const k = wide ? Math.max(opts.mini ? 0.3 : 0.8, Math.min((wrap.clientHeight - pad) / r.h, 2))   // 12-06 화면 높이에 꽉 차게(최대 2배) — 1.25배는 위아래가 비고 캐릭터가 콩알만 했다(사용자 「허접함」)
          : Math.max(opts.mini ? 0.2 : 0.6, Math.min((wrap.clientWidth - 24) / r.w, (wrap.clientHeight - pad) / r.h, 2.4));
        r.el.style.transform = ''; r.el.style.zoom = k.toFixed(3); r.k = k;
        if (!r.seen) { r.seen = true; requestAnimationFrame(() => lookAt(r, 0.62)); }   // 처음엔 일하는 자리(업무 구역) 쪽
        return;
      }
      const k = Math.max(opts.mini ? 0.2 : 0.6, Math.min((wrap.clientWidth - 24) / BW, (wrap.clientHeight - 16) / r.h, 2.4)); r.el.style.zoom = ''; r.el.style.transform = 'scale(' + k.toFixed(3) + ')';
    };
    function lookAt(r, fx, smooth) {                     // 넓은 층에서 그림 가로 fx(0~1) 를 화면 가운데로
      if (!r || !r.nav.top) return;
      const left = fx * r.w * (r.k || 1) - wrap.clientWidth / 2 + bldg.offsetLeft;
      wrap.scrollTo({ left: Math.max(0, left), behavior: smooth ? 'smooth' : 'auto' });
    }
    const ro = new ResizeObserver(fit); ro.observe(wrap);
    const NAV3 = new Map();                              // 12-28 3D 방의 길 — 2D 그림의 바닥 자료로 걸으면 입체 가구 속을 지나갔다(길의 48%). 세워 둔 가구 자리 그대로 다시 셈한다
    const navOf = (ra, room) => { const a = artNav(ra); if (!view3 || !ra.rpg || !window.Office3D.nav) return a; if (!NAV3.has(room)) NAV3.set(room, window.Office3D.nav(ra, room)); return Object.assign(a, NAV3.get(room)); };
    const seatOf = d => { const n = floors[0] && floors[0].nav; return n && n.v3 ? n.desks[d] : SEAT(d); };
    const useAt = (nav, p) => nav.v3 ? nav.uses.get(p) : [p.x + p.w / 2, p.y + p.h + 12];
    const seatNow = p => { const n = floors[p.floor] && floors[p.floor].nav; return !n || !n.v3 ? null : p.sitK != null ? p.seat : !p.path.length || p.path[0].route ? n.seatAt(p.gx, p.gy) : null; };   // 앉아 있는(앉는 중인) 자리
    function renav() {                                   // 2D ↔ 3D — 길을 바꾸고 모두 새 자리로
      floors.forEach((fl, f) => {
        if (fl.stub) return; const ra = ROOM_ART[fl.room]; if (!ra || !ra.walk) return; const was = fl.nav.spots || []; fl.nav = navOf(ra, fl.room);
        for (const p of team) if (p.use && p.floor === f) { dropUse(p); p.act = null; }
        fl.props = (fl.all || []).filter(q => (q.at = useAt(fl.nav, q.p)));
        for (const p of team) {
          if (p.floor !== f || !p.el || p.el.classList.contains('ride')) continue;
          if (p.path.some(s => s.floor != null)) {       // 다른 층으로 가던 사람 — 문까지 가는 길만 새로(옛 길로 끝까지 가면 자판기 속을 지난다)
            const k = p.path.findIndex(s => s.open || s.lift || s.floor != null); p.sitK = null;
            if (k > 0) { if (fl.nav.v3) [p.gx, p.gy] = fl.nav.snap(p.gx, p.gy); p.path.splice(0, k, { route: fl.nav.door }); put(p); } continue;
          }
          const i = p.spot ? was.indexOf(p.spot) : -1, sp = i >= 0 && (fl.nav.spots || [])[i], rest = !p.path.length; p.path = []; p.sitK = null; p.meet = null;
          if (p.key && p.desk >= 0) { if (rest) { [p.gx, p.gy] = seatOf(p.desk); p.pose = ''; } else { if (fl.nav.v3) [p.gx, p.gy] = fl.nav.snap(p.gx, p.gy); go(p, 0, ...seatOf(p.desk)); } }
          else if (sp && rest) { [p.gx, p.gy] = sp; p.spot = sp; p.pose = sp[2] || ''; p.zy = sp[3] != null ? sp[3] : null; }
          else { p.spot = null; p.pose = ''; p.until = 0; if (fl.nav.v3) [p.gx, p.gy] = fl.nav.snap(p.gx, p.gy); }
          put(p);
        }
      });
    }
    let view3 = null, want3 = false, load3 = false;      // 12-23 3D 화면(React + three.js, vendor/office3d) — 그리기만 맡는다. 걷기·일·쉬기는 아래 그대로
    function showFloor(f) { if (opts.mini) f = 0; curFloor = f; if (!opts.mini) try { localStorage.setItem('dnc-office-floor', String(f)); } catch (e) {} ensureFloor(f); ensureFloor(f - 1); ensureFloor(f + 1); showCrowd(f); floors.forEach((x, i) => { if (x.el) x.el.hidden = i !== f; }); fit(); drawTabs(); }
    function drawTabs() {                                // 층 탭 — 그 층에 있는 캐릭터 얼굴을 작게. 아직 못 연 층은 🔒
      const rooms = off ? off.rooms : [{ id: 'work', name: '업무방' }];
      tabs.replaceChildren();
      const many = floors.length > 12;                    // 12-21 최종층 100층 — 층이 많으면 지금 층 둘레만 탭으로, 나머지는 점프 목록(처음·끝 층은 늘 보인다)
      if (many) {
        const sel = E('select', 'of-tab of-jump'); sel.title = '층 바로 가기';
        floors.forEach((x, i) => { const o = E('option', '', (i + 1) + 'F ' + rooms[i].name); o.value = String(i); if (i === curFloor) o.selected = true; sel.append(o); });
        sel.onchange = () => showFloor(+sel.value); tabs.append(sel);
      }
      floors.forEach((x, i) => {
        if (many && Math.abs(i - curFloor) > 4 && i !== 0 && i !== floors.length - 1) { if (Math.abs(i - curFloor) === 5) tabs.append(E('span', 'of-tab gap', '…')); return; }
        const b = E('button', 'of-tab' + (i === curFloor ? ' on' : '')), who = E('span', 'who');
        b.append(E('b', '', (i + 1) + 'F'), E('span', '', ' ' + rooms[i].name));
        for (const p of team) if (p.floor === i && p.el && !p.el.classList.contains('ride')) { const im = E('img'); setSrc(im, src(p.c, p.face)); im.alt = p.c.name; im.title = p.c.name; who.append(im); }
        const live = opts.mini ? 0 : crowdHere(i).length, names = team.filter(p => p.floor === i).map(p => p.c.name);
        if (live) { who.append(E('small', '', '+' + live)); names.push('주민 ' + live + '명'); }   // 12-22 위쪽 「인원」과 맞게 — 주민만 있는 층이 「비어 있음」이던 것
        b.title = (i + 1) + '층 ' + rooms[i].name + (names.length ? ' — ' + names.join(', ') : ' — 비어 있음') + (i < 10 ? ' (숫자 ' + ((i + 1) % 10) + ')' : '');
        b.append(who); b.onclick = () => showFloor(i); tabs.append(b);
      });
      if (off && floors.length < rooms.length) {
        const l = E('span', 'of-tab lock', '🔒 ' + (floors.length + 1) + 'F ' + rooms[floors.length].name + ' — 경험치 ' + (off.next - off.exp) + ' 더');
        l.title = '일 1건 = 경험치 10 · 퀘스트 보상도 쌓인다'; tabs.append(l);
      }
    }
    let ensureFloor = () => {}, off = null, level = 0, floors = [], timer = 0, slow = 0, nowT = 0, last = performance.now(), raf = 0, lastLv = 0, art = {};
    const emo = (opts.emo && opts.emo()) || { chars: [] }, ONLY = new Set((emo.room_chars || []).map(c => c.id));
    const ORD = emo.office_order || [], at = c => { const i = ORD.indexOf(c.id); return i < 0 ? 99 : i; };   // 출근 순서 — 회사 단계마다 앞에서부터
    const chars = [...emo.chars, ...(emo.room_chars || [])].sort((a, b) => at(a) - at(b));   // 12-17 room_chars = 사무실에만 나오는 직원(이모티콘 고르는 창에는 없음)
    // 12-21 사무실 주민(인물 1000명) — emotes.json 의 crowd 규칙 한 줄로 색만 다른 직원을 만들어 층마다 산다. 그 층을 보고 있을 때만 DOM·걷기를 돌린다(안 보는 층은 비용 0)
    // 12-25 주민은 뺐다(사용자 「직원이 아닌 사람들 제거」) — emotes.json 에 crowd 줄이 없으면 아무도 안 나온다
    const crowdDef = [], CR = emo.crowd;
    if (CR && CR.bases && CR.bases.length) {
      const B = CR.bases, H = CR.hues || [30, 60, 90, 120, 150, 180, 210, 240, 270, 300, 330], T = CR.tones || [0], f1 = CR.first_floor || 2, nf = (CR.last_floor || 100) - f1 + 1;
      const HN = { 30: '주황', 60: '노란', 90: '연두', 120: '초록', 150: '청록', 180: '하늘', 210: '파란', 240: '남색', 270: '보라', 300: '자주', 330: '분홍' }, nm = id => (chars.find(c => c.id === id) || {}).name || id;
      for (let k = 0; k < (CR.count || 0); k++) {
        const base = B[k % B.length], hue = H[Math.floor(k / B.length) % H.length], tone = T[Math.floor(k / (B.length * H.length)) % T.length];
        crowdDef.push({ id: 'cr' + k, name: (tone < 0 ? '짙은 ' : tone > 0 ? '옅은 ' : '') + (HN[hue] || hue + '°') + ' ' + nm(base) + ' ' + (k + 1), base, hue, tone, gray: (CR.humans || []).includes(base) ? 1 : 0, home: f1 - 1 + k % nf, k });
      }
    }
    let crowdLive = [], crowdFloor = -1;
    // 12-22 주민도 회사 단계만큼만 — emotes.json crowd.per_floor(소기업·중소·중견·대기업 순서의 층마다 인원). 소기업인데 층마다 10명씩 나오던 것(사용자 「인원 조절이 문제」)
    const perFloor = () => { const a = CR && CR.per_floor; return a && a.length ? a[Math.max(0, Math.min(a.length, off && off.stage ? off.stage.no : 1) - 1)] : 10; };
    const crowdHere = f => { const per = perFloor(); let i = 0; return crowdDef.filter(d => d.home === f && i++ < per); };
    const crowdTotal = () => { let n = 0; for (let f = 0; f < floors.length; f++) n += crowdHere(f).length; return n; };
    function crowdSpot(p, list) {                          // 빈 자리 먼저 — 다 찼으면 아무 자리 옆에 서 있기(앉은 사람 위에 겹쳐 앉지 않게)
      const taken = new Set([...team, ...crowdLive].filter(q => q !== p && q.spot).map(q => q.spot)), open = list.filter(q => !taken.has(q));
      if (open.length) return pick(open);
      const s = pick(list); return [s[0] + rnd(-45, 45), s[1] + rnd(8, 30)];
    }
    const allTeam = chars.map((c, i) => ({ c, i, floor: 0, gx: 6 + (i % 2) * 0.6, gy: 2.4 + i * 0.35, key: null, role: null, desk: -1, event: null, eventUntil: 0,
      room: 'work', until: 0, path: [], face: 'hi', faceAt: 0, el: null, wait: 0, art: false, pose: '', zy: null, spot: null }));
    const team = allTeam.slice(0, 4);                     // 12-09 레벨업 = 기업 성장 — 회사 단계(off.stage.staff)만큼만 출근한다. 소기업 4명에서 시작
    let lastStage = '';
    function hire() {                                     // 단계가 바뀌면 직원 수를 맞춘다 — 바뀌었으면 true
      const n = Math.min(allTeam.length, off && off.stage ? off.stage.staff : 4);
      if (team.length === n) return false;
      for (const p of allTeam.slice(n)) if (p.el) p.el.remove();
      team.splice(0, team.length, ...allTeam.slice(0, n));
      return true;
    }
    // 사무실 전용 직원은 표정이 7가지 — 나머지 이모티콘 이름은 가까운 표정으로
    const FACE7 = { hi: 'hi', laugh: 'laugh', sleepy: 'sleepy', surprised: 'surprised', thinking: 'thinking', sad: 'sad', cheer: 'cheer',
      congrats: 'laugh', heart: 'laugh', wow: 'surprised', question: 'thinking', seen: 'thinking', sorry: 'sad', please: 'sad', no: 'sad', important: 'cheer', angry: 'cheer', best: 'cheer' };
    const AID = c => c.base || c.id;                      // 12-21 색만 다른 직원(변형)은 원본 그림 폴더를 쓴다 — emotes.json 에 {id, name, base, hue, tone}
    const vk = c => c.hue != null || c.tone ? '#h' + Math.round(c.hue || 0) + '_' + (c.tone || 0) + (c.gray ? '_1' : '') : '';   // 그림 주소 꼬리표 — ready·clean 이 알아보고 한 번만 칠해 둔다
    const src = (c, f) => '/emotes/' + AID(c) + '/' + (ONLY.has(AID(c)) ? FACE7[f] || 'hi' : f) + '.png' + vk(c);
    let BODY = {};                                        // 12-03 그림 방 전신 그림 — 캐릭터마다 있는 자세(room-<자세>.png)
    // 12-22 미리 받기는 천천히 — 850장을 한꺼번에 불러 연결(6개)을 다 차지하는 바람에 「인원」·방 배경이 15초쯤 늦게 떴다.
    // 사무실 자료와 보는 층 그림이 다 뜬 뒤에 두 장씩: 다른 층 배경 → 출근한 직원 → 나머지. 급한 그림은 ready() 가 바로 받는다
    let gone = false;
    const WARM_N = 2;
    function warm(t0 = performance.now()) {
      if (gone) return;
      const fl = floors[curFloor], shown = off && fl && fl.box && [...fl.box.querySelectorAll('img')].every(im => im.complete);
      if (!shown && performance.now() - t0 < 8000) { setTimeout(() => warm(t0), 200); return; }
      const mine = team.map(p => AID(p.c)), ids = [...mine, ...Object.keys(BODY).filter(id => !mine.includes(id))], jobs = [];
      const first = new Set(['type', 'sit', 'stand', 'walkback7']); for (const id of mine) for (const k of BODY[id] || []) if (first.has(k)) jobs.push('/emotes/' + id + '/room-' + k + '.png');   // 12-28 앉는 그림부터 — 받는 동안 의자 위에 선 그림이 보이던 것
      if (!opts.mini && off && !view3) off.rooms.slice(0, floors.length).map((r, i) => [Math.abs(i - curFloor), ROOM_ART[r.id]]).sort((a, b) => a[0] - b[0])
        .forEach(([d, ra]) => { if (d && ra && ra.file) jobs.push('/emotes/rooms/' + ra.file); });
      for (const id of ids) for (const walk of LITE ? [false] : [false, true]) for (const k of BODY[id] || []) if (/^walk/.test(k) === walk) jobs.push('/emotes/' + id + '/room-' + k + '.png');
      let i = 0;
      const next = () => { if (!gone && i < jobs.length) ready(jobs[i++]).then(next, next); };
      for (let n = 0; n < WARM_N; n++) next();
    }
    fetch('/emotes/room-sprites.json').then(r => r.ok ? r.json() : {}).then(j => { BODY = j || {}; warm(); }).catch(() => {});
    fetch('/emotes/props/props.json').then(r => r.ok ? r.json() : {}).then(j => { art = j || {}; if (floors.length) build(); }).catch(() => {});
    fetch('/emotes/rooms/rooms.json').then(r => r.ok ? r.json() : {}).then(j => { ROOM_ART = j || {}; roomsIn = true; build(); scatter(); }).catch(() => { roomsIn = true; build(); scatter(); });

    function petEl(p) {
      const d = E('button', 'of-pet'), im = E('img'), fx = E('span', 'of-fx'), bub = E('img', 'of-bub');
      im.alt = p.c.name; im.draggable = false; bub.alt = ''; bub.draggable = false;
      d.append(E('i', 'of-dust'), fx, im, bub); p.el = d; p.im = im; p.fx = fx; p.bub = bub; d.dataset.name = p.c.name;
      // of-dust = 12-09 뛸 때 발밑 먼지
      d.style.setProperty('--ph', ((p.i * 1.37) % 3.2).toFixed(2));   // 12-07 숨쉬기·발걸음 박자를 캐릭터마다 다르게
      d.onclick = e => { e.stopPropagation(); select(p); };                            // 누르면 따라가기 · 두 번 누르면 그 대화
      d.ondblclick = e => { e.stopPropagation(); if (p.key && !isSess(p.key) && opts.open) opts.open(p.key); };
      return d;
    }
    const CLEAN = new Map();                              // 사무실에선 스티커 흰 테두리를 깎는다(채팅 이모티콘은 그대로) — 그림마다 한 번
    function clean(url) {
      if (CLEAN.has(url)) return CLEAN.get(url);
      const tm = TINT_RE.exec(url), from = tm ? url.slice(0, tm.index) : url;
      const pr = new Promise(res => {
        const im = new Image();
        im.onload = () => {
          try {
            const w = im.naturalWidth, h = im.naturalHeight, cv = document.createElement('canvas'); cv.width = w; cv.height = h;
            const cx = cv.getContext('2d'); cx.drawImage(im, 0, 0); const d = cx.getImageData(0, 0, w, h), a = d.data;
            if (tm) tintPx(a, +tm[1], +tm[2], +tm[3] || 0);
            const white = i => a[i + 3] > 0 && a[i] > 215 && a[i + 1] > 215 && a[i + 2] > 215 && Math.max(a[i], a[i + 1], a[i + 2]) - Math.min(a[i], a[i + 1], a[i + 2]) < 28;
            const clear = i => a[i + 3] < 60;
            for (let pass = 0; pass < 7; pass++) {               // 바깥(투명)에 닿은 흰 칸만 한 겹씩
              const kill = [];
              for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
                const i = (y * w + x) * 4; if (!white(i)) continue;
                if (x === 0 || y === 0 || x === w - 1 || y === h - 1 || clear(i - 4) || clear(i + 4) || clear(i - w * 4) || clear(i + w * 4)) kill.push(i);
              }
              if (!kill.length) break;
              for (const i of kill) a[i + 3] = 0;
            }
            cx.putImageData(d, 0, 0); res(cv.toDataURL());
          } catch (e) { res(url); }
        };
        im.onerror = () => res(from); im.src = from;
      });
      CLEAN.set(url, pr); return pr;
    }
    function setFace(p, f) { p.face = f; const u = src(p.c, f); if (p.want === u) return; p.want = u; clean(u).then(d => { if (p.want === u) { p.im.src = d; p.tex = p.im; } }); }
    // 그림 방에선 전신 그림을 자세·동작에 맞춰 끼우고, 표정은 머리 위 작은 말풍선으로(바뀔 때 잠깐, 물을 땐 계속)
    const BODY_TEXT = { eat: '밥 먹는 중', drink: '물 마시는 중', talk: '회의 중', run: '달리는 중', workout: '운동 중', read: '책 읽는 중', sing: '노래 중', dance: '춤추는 중', sleep: '낮잠' };
    const BODY_ACT = { squat: 'workout', read: 'read', sip: 'drink', mash: 'dance', jump: 'wave', stretch: 'wave', wave: 'wave', sway: 'dance' };
    function bodyPose(p, mv, cls) {
      const fl = floors[p.floor], have = BODY[AID(p.c)], ok = k => have.includes(k) ? k : '';
      if (!have || !fl || !fl.nav.art) return '';
      const cyc = (w, at) => { let n = 1; while (n < 12 && ok(w + (n + 1))) n++; return ok(w + (1 + Math.floor(at * n) % n)); }, rear = () => ok('walkback7') || ok('walkback1') || ok('walkback') || ok('stand');
      if (fl.nav.v3) {                                                   // 12-28 3D — 앉은 자리의 방향대로, 사물을 쓸 땐 그쪽을 보고(등이 보임)
        const st = seatNow(p);
        if (st) {
          if (st.run) return cyc('walkback', nowT * 1.7 + p.i * 0.3) || rear();
          if (p.sitK != null && p.sitK < 0.35) return st.back ? rear() : ok('stand');
          if (st.lie) return ok('sleep');
          if (st.back) return ok('type') || ok('sit');
          if (p.sitK != null || p.pose !== 'sit') return ok('sit') || ok('stand');
        } else if (!mv && ((p.use && p.use.on) || cls === 'play' || cls === 'mash') && fl.nav.rear(p.gx, p.gy)) return rear();
      }
      if (mv) {                                                          // 12-10 방향마다 두 장(왼발·오른발) 번갈아 — 그림 있을 때만(사용자 「앞뒷 옆모습 걷는 모션」)
        const side = p.hurry && ok('run') && !TALL.has(AID(p.c)) ? '' : 'walkside', diag = { dd: 'walkfdiag', ud: 'walkbdiag' }[p.dir];   // 12-11 대각선(비스듬한 앞·뒤) — 그림 없으면 옆모습
        let w = p.dir === 'down' ? 'walkfront' : p.dir === 'up' ? 'walkback' : diag && ok(diag + '1') && ok(diag + '2') ? diag : side;
        if (w && ok(w + '1') && ok(w + '2')) {                          // 12-18 걸음 주기 여러 장(디딤·내려앉음·엇갈림·올라섬 …) — 있는 만큼 돌리고, 한 걸음 시간은 그대로
          let n = 2; while (n < 12 && ok(w + (n + 1))) n++;
          if (fl.nav.v3) return cyc(w, (p.dist || 0) / (TALL.has(AID(p.c)) ? 105 : 70) + p.i * 0.13);   // 12-28 걸음 그림을 시간이 아니라 간 거리에 맞춘다(발이 미끄러지지 않게) — 한 주기 = 두 걸음
          return w + (1 + Math.floor((nowT * (p.hurry ? 6 : 3.5) + p.i * 0.5) * n / 2) % n);
        }
      }
      if (mv && p.dir === 'down' && ok('walkfront')) return 'walkfront';     // 12-09 화면 아래로 = 다가오는 앞모습, 위로 = 멀어지는 뒷모습
      if (mv && p.dir === 'up' && ok('walkback')) return 'walkback';
      if (mv && p.dir === 'down' && !p.hurry && ok('stand')) return 'stand';   // 12-09 앞모습 걷기 그림이 없을 땐 다가올 때 앞모습(서기)에 발걸음만
      if (mv) return ok('run') || ok('stand');                          // 걸을 땐 옆모습(오른쪽 보기 그림, 왼쪽으로 가면 뒤집기) — 정면 그림이면 뒷걸음질처럼 보였다(12-03)
      if (p.key && p.floor === 0) return ok('type') || ok('sit') || ok('stand');   // 책상에서 일하는 중 — 의자에 앉아 오른쪽 위 모니터를 보는 뒷모습
      if (p.pose === 'lie') return ok('sleep');                          // 없으면 옛 방식(얼굴 그림을 눕힘)
      const v = p.vari || 0;
      if (p.pose === 'sit') {
        if (p.room === 'pantry') return (v < 0.5 ? ok('eat') : ok('drink')) || ok('drink') || ok('sit');     // 밥 먹기 · 물/커피 마시기
        if (p.room === 'meeting') return (Math.floor(nowT / 3 + p.i) % 3 === 0 && ok('talk')) || ok('sit');   // 회의 — 번갈아 말하기
        if (p.room === 'library') return ok('read') || ok('sit');
        return (cls === 'read' && ok('read')) || (cls === 'sip' && ok('drink')) || ok('sit') || ok('stand');
      }
      if (cls === 'play' && p.room === 'gym') return (v < 0.5 ? ok('run') : ok('workout')) || ok('workout') || ok('stand');
      const a = cls === 'play' ? { gym: 'workout', karaoke: 'sing' }[p.room] || 'dance' : cls === 'wiggle' && p.room === 'karaoke' ? 'sing' : BODY_ACT[cls];
      if (SEATED_ART.has(AID(p.c)) && (a === 'drink' || a === 'read')) return ok('stand');   // 12-16 새 마시기·읽기는 앉은 그림 — 서 있을 땐 서기
      return (a && ok(a)) || ok('stand');
    }
    const LITE = !!(window.matchMedia && matchMedia('(pointer:coarse)').matches);   // 폰: 걷기 그림 800여 장(디코드 220MB)을 한꺼번에 받지 않고 보일 때만
    const READY = new Map();                              // 전신 그림 미리 받기 — 받고 풀어 둔 것만 화면에 넣는다
    const setSrc = (im, u) => { if (TINT_RE.test(u)) clean(u).then(d => { im.src = d; }); else im.src = u; };   // 색 변형 직원은 칠한 그림으로
    const TINT_RE = /#h(-?\d+)_(-?\d+)(?:_(\d))?$/;
    function tintPx(a, hue, tone, gray) {                 // 살색(주황~살구) 범위는 두고 나머지 색상만 돌린다 · tone 은 밝기(-1 어둡게 · 1 밝게) · gray(사람) 는 회색·남색처럼 채도 낮은 옷·머리도 그 색으로 물들인다(동물은 안 함)
      for (let i = 0; i < a.length; i += 4) {
        if (a[i + 3] === 0) continue;
        const r = a[i] / 255, g = a[i + 1] / 255, b = a[i + 2] / 255, mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn;
        if (mx <= 0.12) continue;
        const s = d / mx;
        let h = d === 0 ? 0 : mx === r ? ((g - b) / d + 6) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4; h *= 60;
        if (h >= 8 && h <= 42 && s > 0.18 && s < 0.62 && mx > 0.55) continue;
        let s2 = s;
        if (gray && s < 0.34 && mx > 0.14 && mx < 0.9) { h = hue; s2 = Math.max(s, 0.5 * Math.min(1, (0.34 - s) / 0.16)); }
        else if (s <= 0.18) continue;
        else h = (h + hue + 360) % 360;
        const v = Math.min(1, mx * (1 + 0.18 * tone)), c = v * s2, x = c * (1 - Math.abs((h / 60) % 2 - 1)), m = v - c, k = Math.floor(h / 60) % 6;
        const R = [c, x, 0, 0, x, c][k], G = [x, c, c, x, 0, 0][k], B = [0, 0, x, c, c, x][k];
        a[i] = (R + m) * 255; a[i + 1] = (G + m) * 255; a[i + 2] = (B + m) * 255;
      }
    }
    function tinted(url, hue, tone, gray) {                     // 원본 그림을 받아 칠한 그림(Image)을 돌려준다 — 칠하기가 안 되면 원본 그대로
      return new Promise(res => {
        const im = new Image();
        im.onload = () => {
          try {
            const w = im.naturalWidth, h = im.naturalHeight, cv = document.createElement('canvas'); cv.width = w; cv.height = h;
            const cx = cv.getContext('2d'); cx.drawImage(im, 0, 0); const d = cx.getImageData(0, 0, w, h); tintPx(d.data, hue, tone, gray); cx.putImageData(d, 0, 0);
            const o = new Image(); o.onload = () => res(o); o.onerror = () => res(im); o.src = cv.toDataURL();
          } catch (e) { res(im); }
        };
        im.onerror = () => res(im); im.src = url;
      });
    }
    function ready(u) {
      const tm = TINT_RE.exec(u);
      if (tm && !READY.has(u)) READY.set(u, tinted(u.slice(0, tm.index), +tm[1], +tm[2], +tm[3] || 0));
      if (!READY.has(u)) { const im = new Image(); im.src = u; READY.set(u, (im.decode ? im.decode() : Promise.resolve()).catch(() => {}).then(() => im)); }
      const job = READY.get(u); job.then(im => { if (im && !im.naturalWidth && READY.get(u) === job) READY.delete(u); });   // 12-23 못 받은 그림은 기억하지 않는다 — 다음에 쓸 때 다시 받는다
      return job;
    }
    function setBody(p, b, f, keep) {
      const u = '/emotes/' + AID(p.c) + '/room-' + b + '.png' + vk(p.c);
      if (p.want !== u) { p.want = u; const same = v => String(v).replace(/\d+\.png.*/, ''); ready(u).then(im => { if (p.want === u || (same(p.want) === same(u) && im && im.naturalWidth)) { p.im.src = im && im.src || u; p.tex = im; } }); }   // 같은 걸음 묶음이면 조금 늦게 온 장도 쓴다(처음 걸을 때 앞 자세로 굳던 것) · 12-09 다 받은 뒤에 바꾼다 — 바로 넣으면 받는 동안 빈 칸(투명)으로 보였다(사용자)
      if (p.face !== f || !p.bubOn) { p.face = f; p.bubOn = true; p.bubUntil = nowT + 2.6; const v = src(p.c, f); p.bubWant = v; clean(v).then(d => { if (p.bubWant === v) p.bub.src = d; }); }
      p.bub.classList.toggle('on', keep || nowT < p.bubUntil);
    }
    function put(p) {                                    // 그 층의 길로 화면 자리 · 겹침(발 y) · 크기
      const nav = floors[p.floor] ? floors[p.floor].nav : gridNav(), [x, y, z] = nav.screen(p.gx, p.gy), el = p.el;
      el.style.left = x.toFixed(1) + 'px'; el.style.top = y.toFixed(1) + 'px';
      el.style.zIndex = p.zy != null && !moving(p) ? nav.screen(p.gx, p.zy)[2] : z;
      const sz = Math.round(58 * nav.scale * (nav.rpg ? CH_SIZE[AID(p.c)] || 1 : 1)) + 'px'; if (el.style.width !== sz) { el.style.width = sz; el.style.height = sz; }
    }

    function build() {                                    // 층 다시 그리기 — Lv 이나 가구 그림이 바뀔 때만
      if (!roomsIn) {                                     // 12-05 방 그림 자료가 오기 전엔 그리지 않는다 — 먼저 그리면 몇 초 빈 화면이었다(사용자 「방이 없던데」)
        const l = E('div', 'of-loading', '사무실 불러오는 중…'); l.style.cssText = 'margin:auto;color:#fff;opacity:.75;font-size:14px';
        bldg.replaceChildren(l); return;
      }
      const lv = off ? off.lv : 1, rooms = off ? off.rooms : [{ id: 'work', name: '업무방' }], n = Math.min(rooms.length, off ? off.floors || rooms.length : 1);   // 12-09 다시 Lv 마다 한 층(기업 성장, 사용자) — 12-06 엔 모든 층을 열어 뒀었다
      bldg.replaceChildren(); floors = []; crowdLive = []; crowdFloor = -1;
      const mk = f => {                                   // 12-21 층은 보거나 누가 들어갈 때 만든다(100층 건물 — 자리표시만 먼저 두고 그림·가구는 나중에)
        if (floors[f] && !floors[f].stub) return;
        const r = rooms[f], fl = E('div', 'of-room r-' + r.id), box = E('div', 'of-box-in'), ra = ROOM_ART[r.id];
        const dy = ra && !ra.top ? Math.max(0, Math.ceil(-ra.y)) : 0;       // 방 그림은 벽이 높아 위로 넘친다 — 그만큼 층을 키운다
        const fw = ra && ra.top ? ra.w : BW, fh = ra && ra.top ? ra.h : BH;   // 12-05 넓은 층은 그림 크기 그대로
        fl.style.width = fw + 'px'; fl.style.height = (fh + dy) + 'px';
        box.style.cssText = 'position:absolute;left:0;top:' + dy + 'px;width:' + fw + 'px;height:' + fh + 'px';
        fl.append(box, E('div', 'of-plate', (f + 1) + 'F ' + r.name));
        if (ra && ra.tint) fl.style.setProperty('--tint', ra.tint);           // 방 조명색을 캐릭터에도
        fl.hidden = f !== curFloor;                        // 12-22 누가 다른 층에 들어가 새로 만들어진 층이 보던 층 아래에 같이 보이던 것
        bldg.append(fl); floors[f] = { el: fl, box, room: r.id, w: fw, h: fh + dy, nav: ra && ra.walk ? navOf(ra, r.id) : gridNav() };
        if (ra) {                                                           // 그림 한 장이 벽·바닥·가구 — 상자는 안 그린다
          const im = E('img', 'of-art'); im.src = '/emotes/rooms/' + ra.file; im.alt = ''; im.draggable = false;
          im.style.cssText = 'position:absolute;left:' + ra.x + 'px;top:' + ra.y + 'px;width:' + ra.w + 'px;z-index:0;pointer-events:none';
          box.append(im);
          const k = ra.w / (ra.aw || ART_W);
          for (const fr of ra.front || []) {                              // 앞 가구 조각 — 같은 그림을 그 모양으로 잘라 발 y 기준으로 캐릭터 위에 덮는다
            const c = E('img', 'of-art of-front'); c.src = im.src; c.alt = ''; c.draggable = false;
            c.style.cssText = 'position:absolute;left:' + ra.x + 'px;top:' + ra.y + 'px;width:' + ra.w + 'px;pointer-events:none;z-index:' + (Math.round(fr.y) + 10);
            c.style.clipPath = 'polygon(' + fr.poly.map(q => (q[0] * k).toFixed(1) + 'px ' + (q[1] * k).toFixed(1) + 'px').join(',') + ')';
            box.append(c);
          }
          if (ra.rpg && ra.door) {                                        // 12-09 엘리베이터 문 — 바탕에 그린 문(build.py elevator: 문 지점 좌우 48, 위 38~144) 위에 여닫는 문짝을 얹는다
            const [dx, dy] = ra.door, px = v => v.toFixed(1) + 'px', ev = E('div', 'of-elev'), num = E('b', 'of-elev-n', String(f + 1));
            ev.style.left = px(ra.x + (dx - 48) * k); ev.style.top = px(ra.y + (dy - 144) * k); ev.style.width = px(96 * k); ev.style.height = px(105.6 * k);
            ev.append(E('i', 'in'), E('i', 'l'), E('i', 'r'));
            num.style.left = px(ra.x + (dx - 16) * k); num.style.top = px(ra.y + (dy - 158.7) * k); num.style.width = px(32 * k); num.style.height = px(11.5 * k); num.style.fontSize = px(10 * k);
            box.append(ev, num); floors[f].elev = ev; floors[f].elevNum = num;
          }
          floors[f].all = [];
          for (const p of ra.props || []) {                               // 12-08 바탕 위에 따로 그린 가구·소품 — 발 y 로 인물과 앞뒤
            const c = E('img', 'of-art of-front'); c.src = '/emotes/rooms/' + p.f; c.alt = ''; c.draggable = false;
            c.style.cssText = 'position:absolute;left:' + (ra.x + p.x * k).toFixed(1) + 'px;top:' + (ra.y + p.y * k).toFixed(1) + 'px;width:' + (p.w * k).toFixed(1) + 'px;pointer-events:none;z-index:' + p.z;
            box.append(c);
            if (USE[p.kind] && p.h) {                                     // 12-08 쓸 수 있는 사물 — 앞에 가서 쓰면 「쓰는 중」 그림·효과
              if (p.f2) new Image().src = '/emotes/rooms/' + p.f2;          // 미리 받아 둔다(바꿀 때 깜빡임 없게)
              floors[f].all.push({ p, el: c, kind: p.kind, f: '/emotes/rooms/' + p.f, f2: p.f2 ? '/emotes/rooms/' + p.f2 : '', at: useAt(floors[f].nav, p), busy: null });
            }
          }
          floors[f].props = floors[f].all.filter(q => q.at);
          return;
        }
        box.append(shell(r.id));
        for (const p of PROPS[r.id] || []) {
          const [kind, gx, gy, sx, sy, , , w, lift] = p, z = (gx + sx / 2 + gy + sy / 2) * 10;
          let el;
          if (art[kind] && w) {
            el = E('img', 'of-prop'); el.src = '/emotes/props/' + kind + '.png'; el.alt = ''; el.style.width = w + 'px';
            el.style.left = iso(gx + sx / 2, gy + sy / 2)[0] + 'px'; el.style.top = (iso(gx + sx, gy + sy)[1] - (lift || 0)) + 'px'; el.style.zIndex = Math.round(z);
          } else if (kind === 'monitor' && art.desk) continue;
          else { el = boxEl(p); el.style.zIndex = Math.round(kind === 'rug' ? 1 : z); }
          box.append(el);
        }
      };
      for (let f = 0; f < n; f++) floors[f] = { stub: true, room: rooms[f].id };
      ensureFloor = f => { if (f >= 0 && f < n) mk(f); };
      for (const p of team) {
        if (p.floor >= n) { p.floor = 0; p.path = []; }
        ensureFloor(p.floor);
        const nav = floors[p.floor].nav;
        if (p.art !== nav.art) { [p.gx, p.gy] = nav.door; p.path = []; p.pose = ''; p.zy = null; p.spot = null; p.until = 0; }   // 좌표 종류가 바뀐 층(그림이 나중에 왔을 때) — 엘리베이터 앞에서 다시
        const moved = p.art !== nav.art; p.art = nav.art;
        if (!p.el) petEl(p); floors[p.floor].box.append(p.el); put(p);
        if (moved && p.key && p.desk >= 0) go(p, 0, ...seatOf(p.desk));     // 일하던 캐릭터는 엘리베이터 앞에서 다시 자기 책상으로
      }
      if (off && wantFloor != null) { if (wantFloor < n) curFloor = wantFloor; wantFloor = null; }
      if (curFloor >= n) curFloor = 0;
      showFloor(curFloor);
    }
    function go(p, floor, gx, gy, spot) {                 // 다른 층이면 엘리베이터를 거쳐서 · 길은 그 층에 가서 찾는다(route)
      for (const k of ['type', 'sit']) if ((BODY[AID(p.c)] || []).includes(k)) ready('/emotes/' + AID(p.c) + '/room-' + k + '.png' + vk(p.c));   // 앉을 그림 미리
      dropUse(p);                                         // 쓰던 사물은 놓고 간다
      p.path = []; p.pose = ''; p.zy = null; p.spot = spot || null; p.sitK = null;
      p.hurry = !!p.key || floor !== p.floor;             // 12-09 일 받으러·다른 층으로 갈 땐 뛰고, 방 안에서 쉬러 갈 땐 천천히 걷는다
      if (floor !== p.floor) {                            // 12-09 문 앞 → 문 열림 → 안으로 → (다른 층) 문 열리고 걸어 나옴
        ensureFloor(floor);
        const a = floors[p.floor], b = floors[floor];
        p.path.push({ route: a.nav.door });
        if (a.elev) p.path.push({ open: 1 }, { gx: a.nav.door[0], gy: a.nav.door[1] - 40, lift: 1 });
        p.path.push({ floor });
        if (b && b.elev) p.path.push({ gx: b.nav.door[0], gy: b.nav.door[1], lift: 1 });
      }
      p.path.push({ route: [gx, gy] });
    }
    const moving = p => p.path.length > 0 || nowT < p.wait;
    function openElev(fl, ms) {                           // 문 열고 ms 뒤 닫기 — 여럿이 타면 늦은 쪽에 맞춰 늘어난다(멈춘 채 열려 있지 않게 늘 시간으로 닫는다)
      if (!fl || !fl.elev) return;
      fl.elev.classList.add('open'); fl.elevNum.classList.remove('ding'); void fl.elevNum.offsetWidth; fl.elevNum.classList.add('ding');
      clearTimeout(fl.elevT); fl.elevT = setTimeout(() => fl.elev.classList.remove('open'), ms);
    }
    function arrive(p) {                                 // 도착 — 앉기·눕기·놀기
      if (p.spot) { p.pose = p.spot[2] || ''; p.zy = p.spot[3] != null ? p.spot[3] : null; }
      const s = seatNow(p); if (s && !p.pose) p.pose = s.lie ? 'lie' : s.run ? 'play' : 'sit';
    }
    const CALM = !!(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches);
    function slide(p, s) {                               // 12-28 앉기 — 자리 옆에 서서 돌아선 뒤 앉는 자리로 옮긴다. 일어날 땐 거꾸로
      if (s.t0 == null) { s.t0 = nowT; s.from = [p.gx, p.gy]; p.seat = s.seat; }
      const k = CALM ? 1 : Math.min(1, (nowT - s.t0) / (s.out ? 0.4 : 0.6)), u = s.out ? k : Math.max(0, (k - 0.3) / 0.7), e = u * u * (3 - 2 * u);
      p.gx = s.from[0] + (s.slide[0] - s.from[0]) * e; p.gy = s.from[1] + (s.slide[1] - s.from[1]) * e; p.sitK = s.out ? 1 - e : e;
      if (k >= 1) { [p.gx, p.gy] = s.slide; p.sitK = null; p.path.shift(); if (!p.path.length) arrive(p); }
      put(p);
    }
    const others = p => team.concat(crowdLive).filter(q => q !== p && q.floor === p.floor && q.el && !q.el.classList.contains('ride') && !seatNow(q));
    function stepPath(p, dt) {
      if (nowT < p.wait || !p.path.length) return;
      const s = p.path[0];
      if (s.open) { p.path.shift(); openElev(floors[p.floor], 1900); p.wait = nowT + 0.45; return; }   // 문이 다 열릴 때까지 문 앞에서 잠깐
      if (s.floor != null) {                              // 엘리베이터 — 안에서 사라지고(문 닫힘) 그 층에서 문이 열리며 나온다
        const el0 = floors[p.floor] && floors[p.floor].elev, t = el0 ? 800 : 550;
        p.path.shift(); p.el.classList.add('ride'); p.wait = nowT + (el0 ? 1.55 : 1.1);
        if (el0) { const f0 = floors[p.floor]; clearTimeout(f0.elevT); f0.elevT = setTimeout(() => el0.classList.remove('open'), 450); }   // 안으로 사라지면 문 닫힘
        setTimeout(() => {
          p.floor = s.floor; ensureFloor(s.floor); const fl = floors[p.floor], el = p.el;
          if (fl) { const d = fl.nav.door; [p.gx, p.gy] = fl.elev ? [d[0], d[1] - 40] : d; p.art = fl.nav.art; fl.box.append(el); put(p); if (fl.elev) openElev(fl, 1700); }
          setTimeout(() => el.classList.remove('ride'), fl && fl.elev ? 250 : 0);
        }, t);
        return;
      }
      const nav = floors[p.floor].nav;
      if (s.route && nav.v3) {                            // 서 있는 사람은 돌아서 간다 · 길이 없으면 곧장 가지 않고 그 자리에 있는다
        p.path.splice(0, 1, ...nav.route([p.gx, p.gy], s.route, others(p).filter(q => !q.path.length).map(q => [q.gx, q.gy])));
        if (p.path.length) stepPath(p, dt); else if (Math.hypot(p.gx - s.route[0], p.gy - s.route[1]) < 30) arrive(p); else { p.spot = null; p.until = nowT + 2; } return;
      }
      if (s.route) { p.path.splice(0, 1, ...nav.route([p.gx, p.gy], s.route).map(q => ({ gx: q[0], gy: q[1] }))); return; }
      if (s.slide) { slide(p, s); return; }
      const dx = s.gx - p.gx, dy = s.gy - p.gy, d = Math.hypot(dx, dy), v = nav.speed * dt * (p.hurry ? 2.1 * Math.max(SPEED[level], 0.85) : SPEED[level]);   // 12-10 일 받으러 갈 땐 지쳐도 빨리(사용자 「위층→1층 책상 1분 넘게」 — 녹초 0.45배까지 느려지던 것)
      if (d <= v) { p.gx = s.gx; p.gy = s.gy; p.path.shift(); p.dist = (p.dist || 0) + d; }
      else if (nav.v3 && !s.lift) {                       // 서로 비켜 가기 — 밀려서 모퉁이가 걸리면 거기서 길을 다시 찾는다
        const [nx, ny, off] = nav.steer([p.gx, p.gy], [s.gx, s.gy], v, others(p).map(q => [q.gx, q.gy, q.path.length > 0, q.i < p.i]));
        p.dist = (p.dist || 0) + Math.hypot(nx - p.gx, ny - p.gy); p.gx = nx; p.gy = ny;
        if (off && !nav.clear([nx, ny], [s.gx, s.gy])) p.path.splice(0, 1, { route: [s.gx, s.gy] });
      } else { p.gx += dx / d * v; p.gy += dy / d * v; p.dist = (p.dist || 0) + v; }
      const sx = nav.sx(dx, dy); if (Math.abs(sx) > 0.01) p.el.classList.toggle('flip', sx < 0);   // 왼쪽으로 걸으면 좌우 뒤집기
      if (d > 0.001) p.dir = !nav.rpg ? 'side' : Math.abs(dy) > Math.abs(dx) * 1.3 ? (dy > 0 ? 'down' : 'up') : Math.abs(dy) > Math.abs(dx) * 0.45 ? (dy > 0 ? 'dd' : 'ud') : 'side';   // 12-11 그 사이 각도는 대각선(dd 오른쪽·왼쪽 아래, ud 위 — 좌우는 flip)   // 12-09 위아래로 걸으면 앞·뒷모습(2D RPG 지도만)
      if (!p.path.length) arrive(p);
      put(p);
    }

    function free(p) { p.key = null; p.role = null; p.desk = -1; p.title = ''; p.until = 0; }
    function sync() {
      const ts = (opts.threads() || []).filter(t => t && t.key).concat((off && off.work) || []);   // 12-10 이 PC 에서 일하는 Claude Code 세션도 일(사용자 「dc 작업중인데 아무도 일을 안 함」)
      const jobs = ts.filter(t => ['running', 'queued', 'sent', 'ask', 'confirm'].includes(t.status)).sort((a, b) => (a.ts || 0) - (b.ts || 0)).slice(0, deskList().length);
      const live = new Set(jobs.map(t => t.key)), byKey = new Map(ts.map(t => [t.key, t]));
      const n = ts.filter(t => today(t.ts)).length;
      level = Math.min(3, (n < 5 ? 0 : n < 10 ? 1 : n < 15 ? 2 : 3) + (night() ? 1 : 0));
      root.style.setProperty('--spd', SPEED[level]);
      const hr = new Date().getHours();
      root.dataset.sky = hr >= 6 && hr < 9 ? 'morning' : hr >= 9 && hr < 17 ? 'day' : hr >= 17 && hr < 19 ? 'evening' : 'night';
      for (const p of team) {
        if (!p.key || live.has(p.key)) continue;
        const t = byKey.get(p.key);
        if (p.role === 'work' && t && t.status === 'done') { p.event = 'congrats'; p.eventUntil = nowT + 2.5; }
        else if (p.role === 'work' && t && t.status === 'error') { p.event = 'sad'; p.eventUntil = nowT + 4; }
        free(p);
      }
      const used = () => new Set(team.filter(p => p.desk >= 0).map(p => p.desk));
      const idle = () => team.filter(p => !p.key && !p.event);
      for (const t of jobs) {
        let p = team.find(q => q.key === t.key && q.role === 'work');
        if (!p) {
          const want = chars.length ? [...t.key].reduce((a, ch) => a + ch.charCodeAt(0), 0) % chars.length : 0;   // 서버 경험치와 같은 캐릭터 먼저
          p = idle().sort((a, b) => (a.i === want ? -1 : 0) - (b.i === want ? -1 : 0))[0];
          if (!p) { p = team.find(q => q.role === 'help'); if (p) free(p); }
          if (!p) continue;
          const u = used(); let d = deskList().findIndex((_, i) => !u.has(i));
          if (d < 0) { const hp = team.find(q => q.role === 'help'); if (hp) { d = hp.desk; free(hp); } }
          if (d < 0) continue;
          p.key = t.key; p.role = 'work'; p.desk = d; go(p, 0, ...seatOf(d));
        }
        p.title = t.title || ''; p.no = t.no; p.status = t.status;
      }
      for (const p of team) if (p.role === 'help' && (!live.has(p.key) || level < 1)) free(p);
      if (level >= 1) for (const t of jobs.filter(t => t.status === 'running')) {
        if (team.some(q => q.role === 'help' && q.key === t.key)) continue;
        const p = idle()[0], u = used(), d = deskList().findIndex((_, i) => !u.has(i));
        if (!p || d < 0) break;
        p.key = t.key; p.role = 'help'; p.desk = d; p.title = t.title || ''; p.no = t.no; p.status = 'running'; go(p, 0, ...seatOf(d));
      }
      drawTop(jobs);
      drawTabs();
      if (follow && follow.floor === curFloor && floors[curFloor] && floors[curFloor].nav.top && !drag) {    // 12-05 넓은 층 — 따라가는 캐릭터가 화면 밖이면 따라 넘기기
        const r = floors[curFloor], x = r.nav.screen(follow.gx, follow.gy)[0] * (r.k || 1) + bldg.offsetLeft - wrap.scrollLeft;
        if (x < 60 || x > wrap.clientWidth - 60) lookAt(r, r.nav.screen(follow.gx, follow.gy)[0] / r.w, true);
      }
      for (const p of team) if (p.md) { const t = doing(p); if (p.md.textContent !== t) p.md.textContent = t; }   // 팀원 「하는 일」 1초마다
      if (Date.now() - liveAt > 10000) {                     // 12-09 D&C 창 「내 오피스」 사이드바가 「모두 쉬는 중」만 보이던 것 — 사무실의 하는 일을 서버에 10초마다 알린다
        liveAt = Date.now(); const pets = {};
        for (const p of team) if (p.c) pets[p.c.id] = { text: doing(p), floor: p.floor + 1 };
        opts.api('/api/office/live', { pets }).catch(() => {});
      }
      drawCard();
    }
    let follow = null, liveAt = 0;
    const card = E('div', 'of-card'); card.hidden = true; wrap.append(card);
    function select(p) {
      if (follow) follow.el.classList.remove('sel');
      follow = follow === p ? null : p;
      if (follow) { follow.el.classList.add('sel'); if (follow.floor !== curFloor) showFloor(follow.floor); const r = floors[follow.floor]; if (r && r.nav.top) lookAt(r, r.nav.screen(follow.gx, follow.gy)[0] / r.w, true); }
      if (view3) view3.look(follow);
      drawCard(); if (off) drawSide();
    }
    function drawCard() {                                // 따라가는 캐릭터 카드 — 얼굴 · 이름 · 하는 일 · 단추
      card.hidden = !follow; if (!follow) return;
      const p = follow, st = (off && off.pets[p.c.id]) || { lv: 1, today: 0 }, key = [p.face, doing(p), p.key, st.lv, st.today, p.floor].join('|');
      if (card.dataset.k === key) return; card.dataset.k = key;
      const im = E('img'); setSrc(im, src(p.c, p.face)); im.alt = '';
      const tx = E('div', 'ct'); tx.append(E('b', '', p.c.name), E('small', '', p.crowd ? ' 주민 · ' + (p.floor + 1) + '층 ' + ((off && off.rooms[p.floor]) || {}).name : ' Lv ' + st.lv + ' · 오늘 ' + st.today + '건 · ' + (p.floor + 1) + '층'), E('div', 'cd', doing(p)));
      const bt = E('div', 'cb');
      if (p.key && !isSess(p.key) && opts.open) { const o = E('button', 'iconbtn', '대화 열기'); o.onclick = () => opts.open(p.key); bt.append(o); }
      const x = E('button', 'iconbtn', '그만 따라가기'); x.onclick = () => select(p); bt.append(x);
      card.replaceChildren(im, tx, bt);
    }
    wrap.addEventListener('click', e => { if (follow && e.target.closest('.of-room')) select(follow); });   // 빈 곳 누르면 따라가기 끝
    let wheelAt = 0;
    wrap.addEventListener('wheel', e => {                // 휠로 층 오르내리기(위로 = 위층)
      if (opts.mini) return;                             // 홈의 작은 업무방 — 홈 화면이 그대로 스크롤되게(12-23, 업무방 위에서 휠이 먹히던 것)
      const r = floors[curFloor];
      if (r && r.nav.top && !e.ctrlKey) { e.preventDefault(); wrap.scrollLeft += (Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY); return; }   // 12-05 넓은 층은 옆으로 넘기기(층은 탭·키보드)
      if (e.ctrlKey || Math.abs(e.deltaY) < 4 || floors.length < 2) return;
      e.preventDefault(); if (performance.now() - wheelAt < 280) return; wheelAt = performance.now();
      const f = Math.max(0, Math.min(floors.length - 1, curFloor + (e.deltaY < 0 ? 1 : -1))); if (f !== curFloor) { if (follow) select(follow); showFloor(f); }
    }, { passive: false });
    let drag = null, dragged = false;                    // 12-05 넓은 층 — 빈 곳을 끌어 옆으로 넘기기
    wrap.addEventListener('pointerdown', e => { const r = floors[curFloor]; if (!r || !r.nav.top || opts.mini || e.button || e.target.closest('.of-pet,.of-card,button')) return; drag = { x: e.clientX, l: wrap.scrollLeft }; dragged = false; });
    window.addEventListener('pointermove', e => { if (!drag) return; const dx = e.clientX - drag.x; if (Math.abs(dx) > 4) { dragged = true; wrap.classList.add('dragging'); } if (dragged) wrap.scrollLeft = drag.l - dx; });
    window.addEventListener('pointerup', () => { drag = null; wrap.classList.remove('dragging'); });
    wrap.addEventListener('click', e => { if (dragged) { dragged = false; e.stopPropagation(); } }, true);   // 끌기 끝의 클릭은 「빈 곳 누르기」가 아니다
    function onKey(e) {                                  // ←/→·PageUp/Down 층 · 1~0 층 바로 · N 이름표 · Esc 따라가기 끝 → 닫기
      if (opts.mini || !root.isConnected || !root.offsetParent || e.ctrlKey || e.metaKey || e.altKey) return;
      const t = e.target; if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
      const to = f => { if (f >= 0 && f < floors.length && f !== curFloor) { if (follow) select(follow); showFloor(f); } e.preventDefault(); };
      if (e.key === 'ArrowRight' || e.key === 'ArrowUp' || e.key === 'PageUp') to(curFloor + 1);
      else if (e.key === 'ArrowLeft' || e.key === 'ArrowDown' || e.key === 'PageDown') to(curFloor - 1);
      else if (/^[0-9]$/.test(e.key)) to(e.key === '0' ? 9 : +e.key - 1);
      else if (e.key === 'n' || e.key === 'N' || e.key === 'ㅜ') { names(!root.classList.contains('names')); e.preventDefault(); }
      else if (e.key === 'Escape') { e.preventDefault(); e.stopImmediatePropagation(); if (follow) select(follow); else if (opts.close) opts.close(); }
    }
    document.addEventListener('keydown', onKey, true);
    function names(on) { root.classList.toggle('names', on); try { localStorage.setItem('dnc-office-names', on ? '1' : ''); } catch (e) {} if (off) sync(); }
    try { root.classList.toggle('names', !!localStorage.getItem('dnc-office-names')); } catch (e) {}
    function busyAt(p, f, at, but) {                          // 12-31 그 자리에 있거나 그리로 가는 사람 — 쉬는 자리와 사물 쓰는 자리가 서로를 몰라 한 러닝머신에 둘이 서던 것
      return [...team, ...crowdLive].some(q => {
        if (q === p || q === but || !q.el) return false;
        const e = q.path[q.path.length - 1], up = q.path.find(s => s.floor != null), to = e && (e.route || e.slide || [e.gx, e.gy]) || [q.gx, q.gy];
        return (up ? up.floor : q.floor) === f && Math.hypot(to[0] - at[0], to[1] - at[1]) < 50;
      });
    }
    function restSpot(p, alone) {                        // 쉬러 갈 층·자리 — 한 자리에 둘이 겹치지 않게 · alone: 같이 갈 사람 없이(회의실 빼고)
      const n = floors.length, fs = floors.map((f, i) => i).filter(i => floors[i].room !== 'work' || n === 1);
      const taken = new Set([...team, ...crowdLive].filter(q => q !== p && q.spot).map(q => q.spot));
      for (let tries = 0; ; tries++) {
        // 12-03 반쯤은 같은 방 안에서 다른 자리로(왔다 갔다), 나머지는 다른 층으로 놀러 간다
        const here = floors[p.floor] && (fs.includes(p.floor) || floors[p.floor].nav.top) && floors[p.floor].nav.spots && Math.random() < 0.5;   // 12-05 넓은 1층도 그 안에선 쉬지만, 다른 층으로 갈 땐 위층으로
        const fi = here ? p.floor : pick(fs.length ? fs : [0]); ensureFloor(fi); const room = floors[fi].room, nav = floors[fi].nav;
        const list = nav.spots || (nav.art ? [nav.door] : SPOTS[room]) || [[4, 3]];
        const last = tries >= 8;                                 // 여러 번 안 맞으면 규칙 없이(멈춰 서 있지 않게)
        const ok = q => last || (roomOk(q[4] || room) && !(alone && GROUP[q[4] || room]));
        const open = list.filter(q => !(nav.art ? busyAt(p, fi, q) : taken.has(q)) && ok(q)), any = list.filter(ok);
        if (!open.length && (!last || !any.length)) continue;     // 12-31 다 찼으면 먼저 다른 방을 찾아본다
        const sp = pick(open.length ? open : any);
        return { fi, room: sp[4] || room, nav, sp, list, taken };  // 12-05 넓은 층 자리는 [x, y, 자세, zy, 구역] — 구역(탕비실·회의실…)이 방 노릇
      }
    }
    function chooseRest(p) {
      let r = restSpot(p);
      let mate = null, msp = null;
      if (GROUP[r.room]) {                                    // 12-10 혼자 회의하던 것(사용자) — 쉬는 사람 하나를 같은 방 옆자리로 데려간다
        msp = r.list.find(q => q !== r.sp && !(r.nav.art ? busyAt(p, r.fi, q) : r.taken.has(q)) && (q[4] || floors[r.fi].room) === r.room);
        mate = msp && team.filter(q => q !== p && q.el && !q.key && !q.event && !q.use && q.pose !== 'lie' && !(GROUP[q.room] && !moving(q) && q.spot))[0];
        const there = team.some(q => q !== p && q.floor === r.fi && q.room === r.room && q.spot);
        if (!mate && !there) r = restSpot(p, true);            // 같이 갈 사람도, 거기 있는 사람도 없으면 다른 데로
        else if (there) mate = null;
      }
      const go1 = (q, rr, sp) => { const j = sp[2] === 'sit' || sp[2] === 'lie' ? 0 : rr.nav.jitter; q.act = null; dropUse(q); q.meet = null;
        q.room = rr.room; q.vari = Math.random(); go(q, rr.fi, sp[0] + rnd(-j, j), sp[1] + rnd(-j, j), sp); };
      go1(p, r, r.sp);
      p.until = nowT + rnd(10, 22) / SPEED[level];
      if (mate && msp) { go1(mate, r, msp); mate.until = p.until; }   // 같이 끝나게
    }
    let scattered = false, roomsIn = false;
    function scatter() {                                 // 처음 열 때 — 쉬는 캐릭터를 여러 방 쉴 자리에 바로(1층에 몰려 있다 흩어지지 않게)
      if (scattered || !off || !roomsIn || !floors.length) return;
      scattered = true;
      for (const p of team) {
        if (p.key || p.role || !p.el) continue;
        const { fi, room, nav, sp } = restSpot(p, true);
        p.floor = fi; p.room = room; p.art = nav.art; p.gx = sp[0]; p.gy = sp[1]; p.path = []; p.spot = sp; p.vari = Math.random();
        p.pose = sp[2] || ''; p.zy = sp[3] != null ? sp[3] : null; p.until = nowT + rnd(4, 20); p.nextAct = nowT + rnd(1, 5);
        floors[fi].box.append(p.el); put(p);
      }
      drawTabs();
    }

    function showCrowd(f) {                              // 이 층에 사는 주민을 세운다 — 층을 옮기면 앞 층 주민은 치운다
      if (crowdFloor === f) return;
      for (const p of crowdLive) if (p.el) p.el.remove();
      crowdLive = []; crowdFloor = f;
      if (follow && follow.crowd) { follow = null; drawCard(); }   // 따라가던 주민은 그 층을 떠나면 놓는다
      const fl = floors[f]; if (!crowdDef.length || opts.mini || !fl || fl.stub || !fl.nav) return;
      const nav = fl.nav, spots = nav.spots || [];
      for (const d of crowdHere(f)) {
        const p = { c: d, i: d.k, floor: f, gx: 0, gy: 0, path: [], wait: 0, zy: null, spot: null, pose: '', art: nav.art, el: null, key: null, role: null, face: 'hi', until: nowT + rnd(0.5, 9), crowd: true };
        petEl(p); p.bub.hidden = true; p.el.onclick = e => { e.stopPropagation(); select(p); }; p.el.ondblclick = null; p.el.title = d.name; p.el.classList.add('crowd');   // 누르면 따라가기·카드(이름·층)
        const sp = spots.length ? crowdSpot(p, spots) : [nav.door[0], nav.door[1]]; [p.gx, p.gy] = [sp[0], sp[1]]; if (spots.length) { p.spot = sp; p.pose = sp[2] || ''; p.zy = sp[3] != null ? sp[3] : null; }
        fl.box.append(p.el); put(p); crowdLive.push(p);
      }
    }
    function crowdTick(dt) {
      const nav = floors[crowdFloor] && floors[crowdFloor].nav, list = nav && nav.spots;
      for (const p of crowdLive) {
        if (!moving(p) && nowT > p.until && list && list.length) { const sp = crowdSpot(p, list); p.path = [{ route: [sp[0], sp[1]] }]; p.spot = sp; p.pose = ''; p.zy = null; p.hurry = false; p.until = nowT + rnd(6, 22); }
        stepPath(p, dt);
        const mv = moving(p), wk = mv && nowT >= p.wait;
        p.el.classList.toggle('walk', wk); p.el.dataset.d = wk ? p.dir || 'side' : '';
        const bp = bodyPose(p, mv, ''); p.bp = bp; p.el.classList.toggle('body', !!bp); p.el.classList.toggle('tall', !!bp && TALL.has(AID(p.c)));
        if (bp) { const u = '/emotes/' + AID(p.c) + '/room-' + bp + '.png' + vk(p.c); if (p.want !== u) { p.want = u; ready(u).then(im => { if (p.want === u) { p.im.src = im && im.src || u; p.tex = im; } }); } }
      }
    }
    function tick(t) {
      raf = requestAnimationFrame(tick);
      if (opts.mini && !wrap.clientWidth) { last = t; return; }   // 가려진 업무방(메신저에서 대화를 연 동안)은 셈도 그리기도 쉰다
      if (view3 && t - last < 30) return;                  // 3D 는 1초에 30번이면 넉넉하다 — PC 부담을 반으로
      const dt = Math.min(0.1, (t - last) / 1000); last = t; nowT += dt;
      if ((timer -= dt) <= 0) { timer = 1; sync(); }
      if ((slow -= dt) <= 0) { slow = 10; refresh(); }
      if (follow && follow.floor !== curFloor && floors[follow.floor] && !follow.el.classList.contains('ride')) showFloor(follow.floor);   // 따라가는 캐릭터가 층을 옮기면 화면도
      if (crowdLive.length) crowdTick(dt);
      for (const p of team) {
        if (!p.el) continue;
        if (p.event && nowT > p.eventUntil) p.event = null;
        if (!p.key && !p.event && !moving(p) && nowT > p.until) chooseRest(p);
        stepPath(p, dt);
        const mv = moving(p), seated = p.key && !mv && p.floor === 0;
        const wk = mv && nowT >= p.wait && p.sitK == null;
        if (p.wk && !mv) { p.landAt = nowT; p.hurry = false; }                 // 12-09 멈출 때 한 번 꾹 눌렸다 펴지기
        p.wk = mv;
        p.el.classList.toggle('walk', wk); p.el.classList.toggle('dash', wk && !!p.hurry);
        p.el.classList.toggle('land', !mv && nowT - (p.landAt || -9) < 0.3);
        p.el.dataset.d = wk ? p.dir || 'side' : '';
        let face = p.face, fx = '', cls = '';
        if (p.event === 'congrats') { face = nowT > p.eventUntil - 1 ? 'done' : 'congrats'; cls = 'jump'; fx = '✓'; }
        else if (p.event === 'sad') { face = 'sad'; fx = '…'; }
        else if (seated && (p.status === 'ask' || p.status === 'confirm')) { face = Math.floor(nowT / 2) % 2 ? 'question' : 'please'; cls = 'ask'; fx = '?'; }
        else if (seated) {
          const pool = p.role === 'help' ? ['ok', 'cheer'] : [['cheer', 'thinking', 'ok'], ['thinking', 'cheer', 'surprised'], ['thinking', 'sleepy', 'sad'], ['sleepy', 'sleepy', 'thinking']][level];
          if (nowT > p.faceAt) { p.faceAt = nowT + rnd(3, 6) / SPEED[level]; face = pick(pool); }
          cls = level >= 3 && face === 'sleepy' ? 'nod' : 'type'; fx = level >= 1 && p.role !== 'help' && Math.floor(nowT + p.i) % 3 === 0 ? '💦' : p.role === 'help' ? '+' : '';
        } else if (!mv && !p.key) {
          if (p.meet) { const q = p.meet; p.meet = null; if (free4(q) && q.floor === p.floor) together(p, q); }   // 말 걸러 왔다
          if (p.use) useStep(p);
          if (p.act && nowT >= p.act.until) p.act = null;
          if (!p.act && p.pose !== 'lie' && nowT > (p.nextAct || 0)) { p.nextAct = nowT + rnd(2.5, 6) / SPEED[level]; pickAct(p); }
          if (p.act) {
            const a = p.act; face = a.faces[Math.min(a.faces.length - 1, Math.floor((nowT - a.at) / a.step))]; cls = a.cls; fx = a.fx;
            if (a.name === 'look') p.el.classList.toggle('flip', Math.floor((nowT - a.at) / 0.6) % 2 === 1);
          } else {
            const pool = p.pose === 'lie' || (night() && p.room === 'lounge') ? ['sleepy'] : PLAY[p.room] || ['hi'];
            if (nowT > p.faceAt) { p.faceAt = nowT + rnd(4, 8); face = pick(pool); }
            cls = p.pose === 'play' || (!p.pose && (p.room === 'arcade' || p.room === 'karaoke')) ? 'play' : p.pose === 'lie' || p.room === 'nap' || face === 'sleepy' ? 'nap' : '';
            fx = face === 'sleepy' ? 'z' : FX[p.room] || '';
          }
        } else if (mv) p.act = null;
        const bp = bodyPose(p, mv, cls); p.bp = bp;
        p.el.classList.toggle('body', !!bp); p.el.classList.toggle('tall', !!bp && TALL.has(AID(p.c)));
        if (bp === 'type') p.el.classList.remove('flip');                 // 모니터는 늘 오른쪽 위(밑그림 방은 책상 방향이 같다)
        if (bp) setBody(p, bp, face, fx === '?' || p.event); else { p.bubOn = false; setFace(p, face); }
        p.el.dataset.s = cls; p.el.dataset.p = mv ? '' : p.pose || ''; p.fx.textContent = fx;
        p.el.title = p.c.name + (off && off.pets[p.c.id] ? ' Lv ' + off.pets[p.c.id].lv : '') + ' — ' + doing(p);
      }
      if (view3) view3.tick();
    }
    /* 12-23 3D 켜기·끄기 — 그래픽이 없거나 메모리가 적은 기기(2GB 이하)는 그림판(2D). 폰은 12-25 부터 3D. 고른 것은 기억한다(홈의 작은 업무방은 따로 — 안 골랐으면 사무실에서 고른 대로) */
    const KEY3 = opts.mini ? 'dnc-office-3d-mini' : 'dnc-office-3d', m3 = opts.mini ? E('button', 'of-m3') : null;
    if (m3) { m3.onclick = e => { e.stopPropagation(); set3(!view3, true); }; m3.hidden = true; root.append(m3); }
    const label3 = () => { if (m3) { m3.hidden = !can3(); m3.textContent = view3 ? '2D로' : '3D로'; m3.title = view3 ? '그림판 화면으로 바꾸기' : '입체 화면으로 바꾸기'; } };
    const can3 = (() => { let v = null; return () => { if (v !== null) return v; v = false; if (navigator.deviceMemory && navigator.deviceMemory <= 2) return v;
      try { const g = document.createElement('canvas').getContext('webgl2'); if (g) { const x = g.getExtension('WEBGL_debug_renderer_info'), n = x ? String(g.getParameter(x.UNMASKED_RENDERER_WEBGL)) : ''; v = !/swiftshader|basic render|llvmpipe/i.test(n); const l = g.getExtension('WEBGL_lose_context'); if (l) l.loseContext(); } } catch (e) {}
      return v; }; })();
    function set3(on, keep) {
      want3 = on; if (keep) try { localStorage.setItem(KEY3, on ? '1' : '0'); } catch (e) {}
      if (!on) { if (view3) view3.stop(); view3 = null; root.classList.remove('three'); renav(); fit(); drawTop(lastJobs); label3(); return; }
      if (view3 || load3) return;
      const start = () => {
        load3 = false; if (gone || !want3 || view3) return;
        root.classList.add('three');
        view3 = window.Office3D.mount(wrap, { mini: !!opts.mini, lite: LITE, floor: () => { const fl = floors[curFloor] || {}; return { i: curFloor, room: fl.room, ra: fl.stub ? null : ROOM_ART[fl.room], fl }; }, seat: seatNow, people: () => [...team, ...crowdLive],
          select: p => { if (p) select(p); else if (follow) select(follow); }, open: p => { if (p.key && !isSess(p.key) && opts.open) opts.open(p.key); }, names: () => root.classList.contains('names'), hour: () => new Date().getHours(), fail: () => set3(false) });
        renav(); if (follow) view3.look(follow); drawTop(lastJobs); label3();
      };
      if (window.Office3D) return start();
      load3 = true; const s = document.createElement('script'); s.src = '/vendor/office3d/office3d.js'; s.onload = start; s.onerror = () => { load3 = false; s.remove(); }; document.head.append(s);
    }
    function startAct(p, name, def, until) {
      const t = until || nowT + def[3];
      p.act = { name, faces: def[0], cls: def[1], fx: def[2], at: nowT, until: t, step: (t - nowT) / def[0].length };
    }
    const free4 = q => q && q.el && !q.key && !q.event && !q.act && !moving(q) && q.pose !== 'lie';
    function together(p, q) {                              // 수다(마주 보고) 또는 하이파이브 — 둘이 같이
      const nav = floors[p.floor].nav, xp = nav.screen(p.gx, p.gy)[0], xq = nav.screen(q.gx, q.gy)[0];
      p.el.classList.toggle('flip', xq < xp); q.el.classList.toggle('flip', xp < xq);
      if (Math.random() < 0.3 && !p.pose && !q.pose) { startAct(p, 'high5', HIGH5); startAct(q, 'high5', HIGH5, p.act.until); }
      else { startAct(p, 'chat', CHAT[0]); startAct(q, 'chat', CHAT[1], p.act.until); }
      p.until = Math.max(p.until, p.act.until + 1); q.until = Math.max(q.until, p.act.until + 1);
    }
    function useProp(p) {                                  // 12-08 이 층에서 쓸 수 있는 사물(비어 있는 것) 하나로 걸어가 쓴다
      const fl = floors[p.floor]; if (!fl || !fl.props || p.pose === 'lie') return false;
      const free = fl.props.filter(q => !q.busy && !(fl.nav.art && busyAt(p, p.floor, q.at))); if (!free.length) return false;
      const q = pick(free);
      go(p, p.floor, q.at[0] + (fl.nav.v3 ? 0 : rnd(-4, 4)), q.at[1]); q.busy = p; p.use = { q, on: false }; p.until = nowT + 30;
      return true;
    }
    function useStep(p) {                                  // 사물 앞에 도착 → 「쓰는 중」 그림·효과 → 다 쓰면 원래 그림, 마시기·읽기로 이어감
      const u = p.use, d = USE[u.q.kind];
      if (!u.on && Math.hypot(p.gx - u.q.at[0], p.gy - u.q.at[1]) > 30) { dropUse(p); return; }   // 못 갔으면 멀리서 쓰지 않는다
      if (!u.on) {
        u.on = true; u.q.el.classList.add('using', 'use-' + u.q.kind); if (u.q.f2) u.q.el.src = u.q.f2;
        p.el.classList.remove('flip'); startAct(p, 'use', d); p.act.text = d[5];
        p.until = Math.max(p.until, p.act.until + 4); return;
      }
      if (nowT < p.act.until) return;
      u.q.el.classList.remove('using', 'use-' + u.q.kind); if (u.q.f2) u.q.el.src = u.q.f; u.q.busy = null; p.use = null;
      if (d[4]) { const after = d[4] === 'sip' ? [['laugh', 'ok'], 'sip', '', 3] : [['thinking', 'ok'], 'read', '', 3.5]; startAct(p, 'after', after); }
      else p.act = null;
    }
    function dropUse(p) { if (!p.use) return; const q = p.use.q; q.el.classList.remove('using', 'use-' + q.kind); if (q.f2) q.el.src = q.f; q.busy = null; p.use = null; }
    function pickAct(p) {
      const r = Math.random();
      if (r < 0.25 && social(p)) return;
      if (r < 0.55 && useProp(p)) return;                     // 앉아 있던 캐릭터도 일어나서 간다(눕기는 useProp 이 거름)
      if (r < 0.65 && ROOM_ACT[p.room] && (p.pose !== 'sit' || ['read', 'sip', 'nod', 'chat', 'wiggle'].includes(ROOM_ACT[p.room][1]))) { startAct(p, 'room', ROOM_ACT[p.room]); return; }
      const name = pick(p.pose === 'sit' ? SIT_ACTS : Object.keys(ACTS)); startAct(p, name, ACTS[name]);
    }
    function social(p) {
      const nav = floors[p.floor].nav, near = nav.art ? 150 : 2.2;
      const qs = team.filter(q => q !== p && q.floor === p.floor && free4(q));
      if (!qs.length) return false;
      const q = pick(qs), d = Math.hypot(q.gx - p.gx, q.gy - p.gy);
      if (d < near) { together(p, q); return true; }
      if (p.pose) return false;
      const off = nav.art ? 45 : 0.7, side = Math.random() < 0.5 ? -1 : 1;   // 멀면 한 명이 걸어가서 말을 건다
      const by = s => { const x = q.gx + s * off, y = q.gy + (nav.art ? 6 : s * off); return nav.snap ? nav.snap(x, y) : [x, y]; };
      const to = [by(side), by(-side)].find(a => !nav.art || (Math.hypot(a[0] - q.gx, a[1] - q.gy) >= 35 && !busyAt(p, p.floor, a, q))); if (!to) return false;   // 12-31 옆이 비어 있을 때만
      go(p, p.floor, to[0], to[1]); p.meet = q; p.until = nowT + 30; q.until = Math.max(q.until, nowT + 12);
      return true;
    }
    function doing(p) {
      if (!p.key && p.act && p.act.text) return p.act.text;                            // 12-08 사물 쓰는 중(냉장고·자판기…)
      if (!p.key && p.use && moving(p)) return (USE_NAME[p.use.q.kind] || '') + ' 쪽으로 가는 중';
      if (!p.key && !moving(p) && BODY_TEXT[p.bp]) return BODY_TEXT[p.bp];           // 전신 그림이 하는 일 그대로
      if (p.act && !p.key) return p.act.name === 'room' ? DOING[p.room] || '쉬는 중' : ACT_TEXT[p.act.name] || '쉬는 중';
      if (p.event === 'congrats') return '일 끝! 축하 중';
      if (p.event === 'sad') return '오류가 나서 울상';
      if (p.role === 'work') return (p.status === 'ask' || p.status === 'confirm' ? '답을 기다려요' : '일하는 중') + ' · ' + (p.no ? 'T' + p.no + ' ' : '') + p.title;
      if (p.role === 'help') return '돕는 중 · ' + (p.no ? 'T' + p.no + ' ' : '') + p.title;
      return moving(p) ? '이동 중' : DOING[p.room] || '쉬는 중';
    }

    let lastJobs = [];
    function drawTop(jobs) {
      lastJobs = jobs;
      const run = jobs.filter(t => t.status === 'running').length, wait = jobs.filter(t => t.status === 'ask' || t.status === 'confirm').length;
      if (opts.status) opts.status(jobs.length - wait, wait, off ? off.today.done : 0);
      const lv = off ? off.lv : 1, pct = off ? Math.round((off.exp - off.cur) / Math.max(1, off.next - off.cur) * 100) : 0;
      top.replaceChildren();
      const name = E('div', 'of-title'); name.append(E('b', '', 'D&C 빌딩'), E('span', 'of-lv', (off && off.stage ? off.stage.name + ' · ' : '') + 'Lv ' + lv));
      if (off && off.stage) name.title = off.stage.name + ' · 직원 ' + team.length + '명 · ' + (crowdTotal() ? '주민 ' + crowdTotal() + '명 · ' : '') + (off.floors || 1) + '층' + (off.stage.next ? ' — Lv ' + off.stage.next.lv + ' 이면 ' + off.stage.next.name : '');
      const bar = E('div', 'of-exp'), fill = E('i'); fill.style.width = pct + '%'; bar.append(fill); bar.title = off ? '경험치 ' + off.exp + ' / 다음 층 ' + off.next : '';
      const chips = E('div', 'of-chips');
      const chip = (k, v, c, go, tip) => { const s = E(go ? 'button' : 'span', 'of-chip' + (c ? ' ' + c : '')); s.append(E('small', '', k), E('b', '', String(v))); if (go) { s.onclick = go; s.title = tip; } chips.append(s); };
      const workers = team.filter(p => p.role === 'work'), waiting = jobs.filter(t => t.status === 'ask' || t.status === 'confirm');
      chip('일하는 중', run, run ? 'on' : '', run ? () => { const p = workers.find(q => q.status === 'running') || workers[0]; if (p && follow !== p) select(p); else showFloor(0); } : null, '일하는 캐릭터 따라가기');
      chip('답 기다림', wait, wait ? 'warn' : '', wait && opts.open ? () => opts.open(waiting[0].key) : null, '답을 기다리는 대화 열기');
      chip('오늘 끝냄', off ? off.today.done : 0, '', () => { const r = side.querySelector('.of-recent'); if (r) r.scrollIntoView({ block: 'start', behavior: 'smooth' }); }, '최근 끝낸 일 보기');
      if (off && !opts.mini) { chip('인원', team.length + crowdTotal()); chips.lastChild.title = '직원 ' + team.length + '명' + (crowdTotal() ? ' + 층마다 사는 주민 ' + crowdTotal() + '명' : ''); }   // 직원 + 주민(회사 단계만큼)
      chip('연속', (off ? off.streak : 0) + '일');
      const en = E('span', 'of-chip energy'); en.append(E('small', '', '기운'), E('b', '', '●'.repeat(4 - level) + '○'.repeat(level) + ' ' + LEVEL_TEXT[level])); chips.append(en);
      const nm = E('button', 'iconbtn' + (root.classList.contains('names') ? ' on' : ''), '이름표'); nm.title = '캐릭터 이름 늘 보이기 (N)'; nm.onclick = () => names(!root.classList.contains('names'));
      const v3 = E('button', 'iconbtn', view3 ? '2D 로' : '3D 로'); v3.title = view3 ? '그림판 화면으로 바꾸기' : '입체 화면으로 바꾸기'; v3.hidden = !can3(); v3.onclick = () => set3(!view3, true);
      const help = E('span', 'of-keys', '⌨'); help.title = '캐릭터 누르기: 따라가기 · 두 번: 그 대화 열기\n← →·휠: 층 오르내리기 · 1~0: 그 층으로\nN: 이름표 · Esc: 따라가기 끝 → 닫기' + (view3 ? '\n끌기: 옆으로·돌려 보기 · 오른쪽 끌기: 돌려 보기 · 휠: 가까이·멀리' : '');
      const x = E('button', 'iconbtn', '닫기'); x.title = 'Esc'; x.onclick = () => opts.close && opts.close();
      top.append(name, bar, chips, v3, nm, help); if (opts.close) top.append(x);   // 12-07 따로 뗀 사무실 탭엔 닫기 없음
    }

    async function refresh() {
      try { off = await opts.api('/api/office'); } catch (e) { return; }
      const stg = off.stage ? off.stage.name : '', grew = lastStage && stg !== lastStage;
      if (hire() | (off.lv !== lastLv)) { const was = lastLv; lastLv = off.lv; build(); if (was && off.lv > was) toastUp(off.lv, grew ? off.stage : null); }
      lastStage = stg;
      scatter();
      drawSide();
      drawTop(lastJobs);   // 12-07 위쪽 Lv·경험치 막대가 사무실 자료가 오기 전 값(Lv 1)으로 남던 것
    }
    function toastUp(lv, stage) {
      const room = lv <= (off.rooms || []).length ? ' · ' + lv + 'F ' + off.rooms[lv - 1].name + ' 열림' : '';
      const t = E('div', 'of-up', stage ? stage.name + '으로 성장! 직원 ' + team.length + '명' + room : 'Lv ' + lv + ' — 레벨 업!' + room);
      root.append(t); setTimeout(() => t.remove(), 4000);
    }
    function drawSide() {
      side.replaceChildren();
      const sec = (title, body) => { const s = E('section', 'of-sec'); s.append(E('h3', '', title), body); side.append(s); };
      const q = E('div', 'of-quests');
      for (const x of off.quests) {
        const n = E('div', 'of-note' + (x.done ? ' done' : '')), b = E('div', 'of-qbar'), i = E('i');
        i.style.width = Math.round(x.have / x.goal * 100) + '%'; b.append(i);
        n.append(E('span', 'qn', x.name), E('span', 'qr', x.done ? '받음 +' + x.reward : '+' + x.reward), b, E('small', '', x.have + ' / ' + x.goal));
        q.append(n);
      }
      sec('오늘 할 일 퀘스트', q);
      const tm = E('div', 'of-team');
      for (const p of team) {
        const r = E('button', 'of-mem'), im = E('img'), st = off.pets[p.c.id] || { lv: 1, today: 0 };
        setSrc(im, src(p.c, p.face || 'hi')); im.alt = ''; im.onerror = () => { im.onerror = null; setSrc(im, src(p.c, 'hi')); };   // 12-06 물 마시는 중 등에서 얼굴이 비던 것
        const tx = E('div', 'mt'); p.md = E('div', 'md', doing(p)); tx.append(E('b', '', p.c.name + ' '), E('small', '', 'Lv ' + st.lv + ' · 오늘 ' + st.today + '건'), p.md);
        if (p === follow) r.classList.add('sel');
        r.title = '누르면 ' + p.c.name + ' 따라가기' + (p.key ? ' · 두 번 누르면 그 대화' : '');
        r.append(im, tx); r.onclick = () => select(p); r.ondblclick = () => { if (p.key && !isSess(p.key) && opts.open) opts.open(p.key); };
        tm.append(r);
      }
      sec('팀원', tm);
      const ac = E('div', 'of-ach');
      for (const a of off.ach) { const s = E('span', a.got ? 'got' : '', a.name); s.title = a.desc + (a.got ? ' — 달성' : ' — 아직'); ac.append(s); }
      sec('업적 ' + off.ach.filter(a => a.got).length + '/' + off.ach.length, ac);
      const rc = E('div', 'of-recent');
      for (const x of off.recent) {
        const r = E('button', x.ok ? '' : 'err'), ch = chars.find(c => c.id === x.pet);
        if (ch) { const im = E('img'); setSrc(im, src(ch, x.ok ? 'done' : 'sad')); r.append(im); }
        r.append(E('span', '', x.title || '(제목 없음)')); r.onclick = () => opts.open && opts.open(x.key);
        rc.append(r);
      }
      if (!off.recent.length) rc.append(E('div', 'hint', '아직 끝낸 일이 없습니다 — 일을 맡기면 여기 쌓여요'));
      sec('최근 끝낸 일 (총 ' + off.total + '건)', rc);
    }

    if (!chars.length) { root.replaceChildren(E('div', 'hint', '캐릭터 그림(emotes)이 아직 없습니다 — 이모티콘 그림을 넣은 뒤 다시 열어 주세요')); return { stop() {} }; }
    build();
    refresh();
    raf = requestAnimationFrame(tick);
    { let k = null; try { k = localStorage.getItem(KEY3); if (k === null) k = localStorage.getItem('dnc-office-3d'); } catch (e) {} label3(); if (k !== '0' && can3()) set3(true); }
    return { stop() { gone = true; if (view3) view3.stop(); view3 = null; cancelAnimationFrame(raf); ro.disconnect(); document.removeEventListener('keydown', onKey, true); host.replaceChildren(); } };
  }
  window.Office = { mount };
})();
