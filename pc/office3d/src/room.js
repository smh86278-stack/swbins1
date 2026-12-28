/* 방 하나 — rooms.json(바닥 크기·가구 자리·문·구역)을 읽어 입체로 세운다. 돌려주는 것: {group, W, D, back, use, screens, open(0~1)} */
import { T, box, rbox, cyl, ball, plane, group, mat, glass, paint, bake, seed, shade } from './kit.js';
import { PROPS } from './props.js';
import { plan, GAP } from './plan.js';
import { real, look, PROPS_REAL, contact, outside, skyline } from './real.js';
import { lawn } from './real2.js';

// [벽 위, 벽 아래(허리판), 바닥 종류, 바닥색 a, 바닥색 b]
const LOOK = {
  work: ['#efe3cb', '#cdb48c', 'wood', '#c39466', '#b58758'], pantry: ['#e4f0e4', '#9cc7ae', 'tile', '#f3eee0', '#d8e8da'], lounge: ['#f3e4cc', '#cda878', 'wood', '#b5804e', '#a57142'],
  arcade: ['#3a3266', '#292350', 'carpet', '#37306a', '#30295e'], meeting: ['#e9eef2', '#b4c4d3', 'carpet', '#8fa8c2', '#869fba'], nap: ['#ece7f7', '#c4b8e0', 'wood', '#cbbfe2', '#bfb2d9'],
  karaoke: ['#4e2f63', '#372047', 'carpet', '#5b3576', '#522f6b'], gym: ['#eceae4', '#a3a9b2', 'rubber', '#565d69', '#4e5561'], library: ['#eedfc2', '#9a7048', 'wood', '#94603a', '#855431'], garden: ['', '', 'grass', '#86b85e', '#78ab53'],
};
const RUG = { lounge: [[163, 300, 610, 545, '#c25a4a']], karaoke: [[215, 195, 520, 320, '#2f74b8'], [140, 395, 585, 600, '#b23a72']], library: [[195, 325, 640, 590, '#6f8a4e']], nap: [[128, 490, 575, 600, '#8a7cc4']], arcade: [[250, 340, 560, 500, '#4a3f8c']] };

const RUGS = { '#c25a4a': '#94503f', '#2f74b8': '#2c4a70', '#b23a72': '#6e2c4c', '#6f8a4e': '#56633f', '#8a7cc4': '#8a82a4', '#4a3f8c': '#3a3568' };      // 실사 방의 깔개 색 — 물 빠진 양털
function floorTex(kind, a, b, w, d, n) {
  const S = Math.min(110, 2600 / w); return paint(Math.round(w * S), Math.round(d * S), (g, W, H) => {
    const r = seed(n + 2); g.fillStyle = a; g.fillRect(0, 0, W, H);
    const tone = (x, y, ww, hh, c, o) => { g.globalAlpha = o; g.fillStyle = c; g.fillRect(x, y, ww, hh); g.globalAlpha = 1; };
    if (kind === 'wood') for (let y = 0, k = 0; y < H; y += S * 0.32, k++) for (let x = -r() * S * 2; x < W; x += S * 2.1) { tone(x, y, S * 2.1, S * 0.32, r() < 0.5 ? b : a, 1); tone(x, y, S * 2.1, S * 0.32, r() < 0.5 ? '#000' : '#fff', r() * 0.07); for (let q = 0; q < 3; q++) tone(x + r() * S, y + r() * S * 0.28, S * (0.4 + r()), 1, '#3a2010', 0.1); tone(x, y, 1.5, S * 0.32, '#2a1608', 0.4); tone(x, y, S * 2.1, 1.5, '#2a1608', 0.35); }
    if (kind === 'tile') for (let y = 0, j = 0; y < H; y += S * 0.64, j++) for (let x = 0, i = 0; x < W; x += S * 0.64, i++) { tone(x, y, S * 0.64, S * 0.64, (i + j) % 2 ? a : b, 1); tone(x, y, S * 0.64, S * 0.64, '#000', r() * 0.025); tone(x, y, 2, S * 0.64, '#b9b3a2', 0.8); tone(x, y, S * 0.64, 2, '#b9b3a2', 0.8); }
    if (kind === 'carpet') { for (let k = 0; k < W * H / 26; k++) tone(r() * W, r() * H, 2, 2, r() < 0.5 ? b : shade(a, 1.18), 0.4); }
    if (kind === 'rubber') { for (let k = 0; k < W * H / 60; k++) tone(r() * W, r() * H, 2, 2, ['#9aa4b2', '#7fc7b8', '#2c323b'][k % 3], 0.32); for (let x = 0; x < W; x += S) tone(x, 0, 2, H, '#23282f', 0.55); for (let y = 0; y < H; y += S) tone(0, y, W, 2, '#23282f', 0.55); }
    if (kind === 'grass') { for (let k = 0; k < W * H / 30; k++) tone(r() * W, r() * H, 2, 4 + r() * 4, r() < 0.5 ? b : '#a5cf76', 0.45); }
  });
}
const skyOf = h => h >= 6 && h < 9 ? ['#f4b98a', '#fbe6c4'] : h >= 9 && h < 17 ? ['#74b8e2', '#dff1f6'] : h >= 17 && h < 19 ? ['#d9705c', '#fbd0a0'] : ['#0f1a3c', '#33477a'];
function view(hour, w = 256, h = 160, n = 0) {                     // 창밖 — 이 PC 시각의 하늘과 건너편 건물
  const [a, b] = skyOf(hour), dark = hour >= 19 || hour < 6;
  return paint(w, h, (g, W, H) => {
    const s = g.createLinearGradient(0, 0, 0, H); s.addColorStop(0, a); s.addColorStop(1, b); g.fillStyle = s; g.fillRect(0, 0, W, H); const r = seed(n + 1);
    if (dark) { g.fillStyle = '#fff'; for (let k = 0; k < W / 9; k++) g.fillRect(r() * W, r() * H * 0.5, 1.5, 1.5); } else { g.fillStyle = 'rgba(255,255,255,.75)'; for (let k = 0; k < W / 120 + 1; k++) { const x = r() * W, y = H * (0.12 + r() * 0.25); for (let q = 0; q < 4; q++) { g.beginPath(); g.arc(x + q * H * 0.07, y - (q % 2) * H * 0.03, H * 0.06, 0, 7); g.fill(); } } }
    for (let x = 0; x < W;) { const bw = H * (0.12 + r() * 0.16), bh = H * (0.22 + r() * 0.34); g.fillStyle = dark ? '#1a2446' : ['#a9bccb', '#bccad3', '#9db2c4'][Math.floor(r() * 3)]; g.fillRect(x, H - bh, bw, bh); g.fillStyle = dark ? '#ffd98f' : 'rgba(255,255,255,.4)'; for (let y = H - bh + 6; y < H - 4; y += 9) for (let q = x + 4; q < x + bw - 5; q += 8) if (r() < (dark ? 0.4 : 0.7)) g.fillRect(q, y, 3.5, 4.5); x += bw + 1; }
  });
}
const basic = map => new T.MeshBasicMaterial({ map, toneMapped: false });

function wains(g, RL, z, s, t, back) {                                // 허리판 — 나무 판과 얇은 세로 띠
  const m = RL.wain(z), c = (s + t) / 2, l = t - s; box(g, l, 0.6, 0.014, m, c, 0.3, back + 0.007); box(g, l, 0.032, 0.04, m, c, 0.616, back + 0.02); box(g, l, 0.08, 0.026, m, c, 0.04, back + 0.013); for (let x = s + 0.3; x < t - 0.08; x += 0.42) box(g, 0.014, 0.52, 0.02, m, x, 0.34, back + 0.012);
}
export function buildRoom(ra, id, floorNo, hour) {
  const g = new T.Group(), L = LOOK[id] || LOOK.work, pl = plan(ra, id), { W, X1, Z1, back, out, zones, dx } = pl, X0 = 0.22, H = 2.05;      // 자리 셈은 plan.js — 길찾기와 같은 것
  const RL = real(id) ? look : null;                               // 실사(real.js·real2.js) — 자리는 같고 재질·가구 모양만 다르다
  const eL = dx - 0.5, eR = dx + 0.5, eH = 1.42;
  // 받침 — 방이 미니어처 상자 위에 놓인 것처럼
  rbox(g, W + 0.1, 0.34, Z1 - back + 0.75, 0.08, RL ? RL.dark() : mat(out ? '#8a6a4a' : '#6d452c', 0.7), W / 2, -0.185, (back + Z1) / 2 - 0.12);
  for (const [z, a, b] of zones) {
    const q = LOOK[z] || L; const f = plane(g, b - a, Z1 - back, (RL && RL.floor(z)) || new T.MeshStandardMaterial({ map: floorTex(q[2], q[3], q[4], b - a, Z1 - back, a), roughness: q[2] === 'tile' ? 0.45 : q[2] === 'wood' ? 0.6 : 0.95 }), (a + b) / 2, 0.001, (back + Z1) / 2); f.rotation.x = -Math.PI / 2;
    if (out) continue;
    for (const [s, t] of [[a, Math.min(b, eL)], [Math.max(a, eR), b]]) {                         // 뒷벽 — 엘리베이터 자리는 비운다
      if (t - s < 0.02) continue; box(g, t - s, H, 0.12, RL ? RL.wall(z) : mat(q[0], 0.95), (s + t) / 2, H / 2, back - 0.06); if (RL) { wains(g, RL, z, s, t, back); continue; } box(g, t - s, 0.62, 0.02, mat(q[1], 0.85), (s + t) / 2, 0.31, back + 0.008); box(g, t - s, 0.035, 0.045, mat(shade(q[1], 0.82), 0.7), (s + t) / 2, 0.635, back + 0.02); box(g, t - s, 0.09, 0.035, mat(shade(q[1], 0.7), 0.7), (s + t) / 2, 0.045, back + 0.018);
      for (let x = s + 0.32; x < t - 0.1; x += 0.32) box(g, 0.012, 0.52, 0.006, mat(shade(q[1], 0.86)), x, 0.34, back + 0.02);
    }
    if (eL >= a && eR <= b) box(g, 1, H - eH, 0.12, RL ? RL.wall(z) : mat(q[0], 0.95), dx, (H + eH) / 2, back - 0.06);
  }
  const cap = RL ? RL.dark() : mat('#5a3a26', 0.6);
  if (!out) {
    box(g, X1 - X0 + 0.16, 0.05, 0.18, cap, W / 2, H + 0.02, back - 0.06);
    for (const [x, q] of [[X0, zones[0][0]], [X1, zones[zones.length - 1][0]]]) {                   // 옆벽 — 앞으로 갈수록 낮게 잘라 안이 보이게
      const s = new T.Shape(), l = Z1 - back; s.moveTo(0, 0); s.lineTo(l, 0); s.lineTo(l, 0.34); s.lineTo(l * 0.62, 0.34); s.lineTo(0.5, H); s.lineTo(0, H); const w = new T.Mesh(new T.ExtrudeGeometry(s, { depth: 0.12, bevelEnabled: false }), RL ? RL.wall(q) : mat((LOOK[q] || L)[0], 0.95));
      w.rotation.y = -Math.PI / 2; w.position.set(x === X0 ? X0 : X1 + 0.12, 0, back); w.castShadow = x !== X1; w.receiveShadow = true; g.add(w);
    }
    for (let k = 1; k < zones.length; k++) {                                                        // 구역 사이 유리 칸막이(가운데는 지나다니는 문)
      const x = zones[k][1]; for (const [a, b] of [[back, GAP[0]], [GAP[1], Z1]]) { box(g, 0.1, 0.42, b - a, RL ? RL.darkV() : mat('#8a5f3e', 0.7), x, 0.21, (a + b) / 2); box(g, 0.04, 0.62, b - a, glass('#d7ecee', 0.24), x, 0.73, (a + b) / 2); box(g, 0.1, 0.05, b - a, cap, x, 1.06, (a + b) / 2); for (const z of [a + 0.05, b - 0.05]) box(g, 0.11, 1.08, 0.1, cap, x, 0.54, z); }
    }
  } else {                                                                                          // 옥상 — 난간과 멀리 보이는 도시
    const sky = plane(g, W + 9, 4.4, basic(RL ? skyline(hour) : view(hour, 1024, 300, 7)), W / 2, 1.0, back - 2.6); sky.receiveShadow = false; plane(g, W + 30, 14, new T.MeshBasicMaterial({ color: RL ? (hour >= 19 || hour < 6 ? '#131b36' : hour >= 17 ? '#c79a86' : hour < 9 ? '#c9b9a8' : '#b4c1ca') : hour >= 19 || hour < 6 ? '#1a2446' : '#a9bccb', toneMapped: false }), W / 2, -8.18, back - 2.61);
    const rail = RL ? mat('#3b4043', 0.45, 0.4) : '#f4efe2'; for (const [s, t] of [[X0, eL - 0.14], [eR + 0.14, X1]]) { box(g, t - s, 0.045, 0.06, rail, (s + t) / 2, 0.72, back); box(g, t - s, 0.035, 0.04, rail, (s + t) / 2, 0.12, back); for (let x = s; x <= t + 0.01; x += 0.2) box(g, RL ? 0.014 : 0.026, 0.7, RL ? 0.014 : 0.026, rail, x, 0.36, back); }
    for (const x of [X0, X1]) { box(g, 0.05, 0.045, Z1 - back, rail, x, 0.5, (back + Z1) / 2); for (let z = back; z <= Z1; z += 0.24) box(g, RL ? 0.014 : 0.026, 0.5, RL ? 0.014 : 0.026, rail, x, 0.25, z); }
    rbox(g, 1.3, 1.95, 0.85, 0.04, RL ? RL.wall('work') : mat('#dcd3c0', 0.9), dx, 0.97, back - 0.5).scale.set(1, 1, 0.98);
    const P = [[4.6, 1.75], [4.85, 2.1], [5.1, 2.5], [5.05, 2.9], [4.75, 3.25], [4.4, 3.6], [4.2, 4], [4.25, 4.4], [4.5, 4.75], [4.85, 5.1], [5.15, 5.5], [5.15, 5.95]]; if (RL) lawn(g, pl, P); else P.forEach(([x, z], k) => cyl(g, 0.21, 0.22, 0.03, mat('#cfc6b2', 0.95), x, 0.014, z, 9).scale.set(1.15, 1, 0.8 + k % 3 * 0.1));
    const r = seed(4); if (!RL) for (let k = 0; k < 60; k++) { const x = X0 + 0.2 + r() * (X1 - X0 - 0.4), z = back + 0.3 + r() * (Z1 - back - 0.5); ball(g, 0.03, ['#ffffff', '#f6c453', '#f3a8bb'][k % 3], x, 0.05, z, 1, 0.6, 1); }
  }
  // 엘리베이터 — 벽 뒤로 들어간 칸 + 양쪽으로 열리는 문
  const st = RL ? RL.steel() : mat('#8d98a3', 0.4, 0.6), inn = mat('#f2e3bd', 0.8, 0, 0.35);
  box(g, 1, 0.02, 0.7, '#8a7a66', dx, 0.0, back - 0.42); box(g, 0.92, eH, 0.03, inn, dx, eH / 2, back - 0.76); for (const x of [eL + 0.04, eR - 0.04]) box(g, 0.03, eH, 0.7, inn, x, eH / 2, back - 0.42);
  for (const x of [eL, eR]) box(g, 0.09, eH + 0.08, 0.2, st, x, eH / 2 + 0.02, back - 0.03); box(g, 1.09, 0.24, 0.2, st, dx, eH + 0.1, back - 0.03);
  const doors = group(g); doors.userData.live = 1; const leaf = [-1, 1].map(s => { const d = rbox(doors, 0.455, eH - 0.03, 0.03, 0.008, RL ? RL.steel() : mat('#c3ccd3', 0.35, 0.55), dx + s * 0.228, (eH - 0.03) / 2, back - 0.07); d.userData.s = s; return d; });
  plane(g, 0.3, 0.15, basic(paint(96, 48, (c, w, h) => { c.fillStyle = '#20242a'; c.fillRect(0, 0, w, h); c.fillStyle = '#ffb45a'; c.font = '700 36px sans-serif'; c.textAlign = 'center'; c.fillText(String(floorNo), w / 2, 37); })), dx, eH + 0.11, back + 0.075);
  box(g, 0.07, 0.15, 0.02, '#e9e4d6', eR + 0.17, 0.78, back + 0.02); ball(g, 0.014, mat('#ffb45a', 0.5, 0, 1), eR + 0.17, 0.8, back + 0.033);
  // 바닥 깔개
  const rugs = (RUG[id] || []).map(q => q.map((v, k) => k < 4 ? v / 100 : v)); if (id === 'lounge') rugs[0] = [1.6, 2.95, 6.1, 5.45, '#c25a4a'];
  for (const [a, z0, b, z1, c0] of rugs) { const c = RL ? RUGS[c0] || c0 : c0; if (RL) { rbox(g, b - a, 0.02, z1 - z0, 0.008, RL.rug(c), (a + b) / 2, 0.011, (z0 + z1) / 2); const e = RL.rug(shade(c, 1.7)); for (const z of [z0 + 0.12, z1 - 0.12]) box(g, b - a - 0.2, 0.002, 0.035, e, (a + b) / 2, 0.0215, z); for (const x of [a + 0.12, b - 0.12]) box(g, 0.035, 0.002, z1 - z0 - 0.24, e, x, 0.0215, (z0 + z1) / 2); continue; } rbox(g, b - a, 0.022, z1 - z0, 0.01, mat(c, 1), (a + b) / 2, 0.012, (z0 + z1) / 2); const e = mat(shade(c, 1.5), 1), y = 0.0245; for (const z of [z0 + 0.1, z1 - 0.1]) box(g, b - a - 0.2, 0.003, 0.025, e, (a + b) / 2, y, z); for (const x of [a + 0.1, b - 0.1]) box(g, 0.025, 0.003, z1 - z0 - 0.2, e, x, y, (z0 + z1) / 2); }
  // 가구
  const use = [], screens = [];
  for (const { p, kind, i, cx, z, w, d, flip, zone } of pl.items) {
    const it = group(g, cx, 0, z); ((RL && PROPS_REAL.get(kind)) || PROPS[kind][1])(it, w, d, i, zone, flip, [p.w, p.h]);
    if (it.userData.screen) screens.push({ mesh: it.userData.screen, x: cx, z, i });
    use.push({ kind, x: cx, z: z + d / 2, w });
  }
  // 벽 장식 — 가구 없는 자리에 창, 회의실 칠판, 시계, 액자
  if (!out) {
    const taken = (ra.props || []).filter(p => p.y < 150 && p.y + p.h < 230).map(p => [p.x / 100 - 0.12, (p.x + p.w) / 100 + 0.12]).concat([[eL - 0.2, eR + 0.35]]); if (id === 'karaoke') taken.push([2, 5.5]); const wood = RL ? RL.frame() : mat('#f7f1e2', 0.7), tex = {}; let nth = 0;
    const win = (x, w) => { const q = group(g, x, 1.32, back + 0.01); plane(q, w, 0.82, tex[RL ? nth++ : w] ||= basic(RL ? outside(hour, nth) : view(hour, Math.round(w * 170), 140, Math.round(w * 10))), 0, 0, 0.004); for (const s of [-1, 1]) { box(q, 0.07, 0.96, 0.07, wood, s * (w / 2 + 0.02), 0, 0.02); box(q, w + 0.1, 0.07, 0.07, wood, 0, s * 0.44, 0.02); } box(q, 0.035, 0.84, 0.04, wood, 0, 0, 0.015); rbox(q, w + 0.26, 0.05, 0.18, 0.015, wood, 0, -0.5, 0.07); };
    for (const [z, a, b] of zones) {
      const cut = taken.filter(t => t[1] > a && t[0] < b).sort((s, t) => s[0] - t[0]); let x = a + 0.18; const gaps = []; for (const t of cut.concat([[b - 0.12, b]])) { if (t[0] - x > 0.5) gaps.push([x, t[0]]); x = Math.max(x, t[1]); }
      let k = 0, clock = 0; for (let [s, t] of gaps) {
        if (z === 'meeting' && !k++ && t - s > 2.6) { const c = s + 1.25; rbox(g, 2.2, 0.86, 0.04, 0.02, '#c9ced4', c, 1.32, back + 0.02); plane(g, 2.1, 0.77, new T.MeshStandardMaterial({ roughness: 0.4, map: paint(512, 188, (q, w, h) => { q.fillStyle = '#fdfdfb'; q.fillRect(0, 0, w, h); q.lineCap = 'round'; q.lineWidth = 5; const l = (c1, ...p) => { q.strokeStyle = c1; q.beginPath(); p.forEach((v, i) => i ? q.lineTo(...v) : q.moveTo(...v)); q.stroke(); }; for (const [y, e] of [[34, 210], [64, 170], [94, 230], [124, 140]]) l('#476a86', [30, y], [e, y]); l('#c8453a', [290, 150], [340, 110], [390, 122], [470, 44]); l('#3a434c', [280, 30], [280, 160], [485, 160]); }) }), c, 1.32, back + 0.042); s += 2.6; }
        while (t - s > 0.5) { const l = t - s; if (l > 1.9) { win(s + 0.95, 1.5); s += 2.05; } else if (l > 1.25) { win((s + t) / 2, Math.min(1.5, Math.floor((l - 0.3) * 10) / 10)); break; } else { const c = (s + t) / 2; if (k++ % 2 && !clock++) { cyl(g, 0.17, 0.17, 0.04, '#3a3f46', c, 1.42, back + 0.02).rotation.x = Math.PI / 2; cyl(g, 0.145, 0.145, 0.045, '#fdfaf2', c, 1.42, back + 0.021).rotation.x = Math.PI / 2; box(g, 0.014, 0.1, 0.01, DARK, c, 1.46, back + 0.047); box(g, 0.075, 0.014, 0.01, DARK, c + 0.03, 1.42, back + 0.047); } else { if (RL) { rbox(g, 0.44, 0.36, 0.03, 0.006, RL.dark(), c, 1.36, back + 0.015); box(g, 0.38, 0.3, 0.006, mat('#ece6d8', 0.9), c, 1.36, back + 0.03); plane(g, 0.28, 0.2, new T.MeshStandardMaterial({ roughness: 0.6, map: outside(12, nth++ + 2) }), c, 1.36, back + 0.0345); break; } rbox(g, 0.44, 0.36, 0.04, 0.012, '#8a5638', c, 1.36, back + 0.02); box(g, 0.36, 0.28, 0.012, '#f0d9a8', c, 1.36, back + 0.037); ball(g, 0.055, '#d9734a', c + 0.08, 1.42, back + 0.04, 1, 1, 0.1); box(g, 0.36, 0.09, 0.004, '#5f8f8a', c, 1.265, back + 0.045); } break; } }
      }
    }
  }
  if (RL) { contact(g, pl); if (!out && id !== 'arcade' && id !== 'karaoke') { g.updateMatrixWorld(true); const v = new T.Vector3(); g.traverse(o => { if (o.isMesh && v.setFromMatrixPosition(o.matrixWorld).z < back + 0.13) o.castShadow = false; }); } }      // 해가 창 쪽에서 비스듬히 들어온다 — 뒷벽이 그 빛을 막지 않게
  bake(g);
  return { group: g, W, D: Z1, back, dark: id === 'arcade' || id === 'karaoke', out, use, open(v) { leaf.forEach(l => { l.position.x = dx + l.userData.s * (0.228 + 0.4 * v); l.scale.x = 1 - 0.72 * v; }); },
    real: !!RL, lamps: use.filter(u => u.kind === 'lamp').slice(0, 3).map(u => [u.x, 1.15, u.z]), screens };
}
const DARK = '#2b3038';
