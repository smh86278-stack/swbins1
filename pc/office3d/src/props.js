/* 가구 — rooms.json 의 kind 마다 하나. (g, w 너비, d 깊이, i 몇 번째) 를 받아 바닥 가운데(0,0,0)·앞은 +z 로 세운다. 1 = 그림 100px */
import { T, box, rbox, cyl, ball, plane, group, mat, glass, paint, seed } from './kit.js';

const STEEL = () => mat('#aeb6bd', 0.35, 0.7), DARK = '#2b3038', CREAM = '#f3ead8';
const WOODS = ['#a9703f', '#94603a', '#b57d4c', '#8a5638', '#a4683c'];
const screenTex = i => paint(256, 160, (g, w, h) => {
  const r = seed(i + 3), kinds = [
    () => { g.fillStyle = '#1f2733'; g.fillRect(0, 0, w, h); g.fillStyle = '#2b3646'; g.fillRect(0, 0, 44, h); for (let y = 14; y < h - 8; y += 12) { let x = 56 + Math.floor(r() * 3) * 12; for (let k = 0; k < 3; k++) { const l = 14 + r() * 40; g.fillStyle = ['#7fc7d9', '#e5b567', '#b4d273', '#e87d8a', '#c9d3df'][Math.floor(r() * 5)]; g.fillRect(x, y, l, 5); x += l + 7; if (x > w - 40) break; } } },
    () => { g.fillStyle = '#f7f3ea'; g.fillRect(0, 0, w, h); g.fillStyle = '#d9734a'; g.fillRect(0, 0, w, 18); g.fillStyle = '#d8d0c0'; for (let y = 34; y < h; y += 16) g.fillRect(14, y, 90 + r() * 40, 6); g.fillStyle = '#5f8f8a'; [40, 64, 52, 88, 70].forEach((v, k) => g.fillRect(150 + k * 19, 146 - v, 13, v)); },
    () => { const s = g.createLinearGradient(0, 0, 0, h); s.addColorStop(0, '#7fbfe4'); s.addColorStop(1, '#e8f3ea'); g.fillStyle = s; g.fillRect(0, 0, w, h); g.fillStyle = '#6f9a8a'; g.beginPath(); g.moveTo(0, 130); g.lineTo(80, 60); g.lineTo(130, 110); g.lineTo(190, 40); g.lineTo(w, 120); g.lineTo(w, h); g.lineTo(0, h); g.fill(); },
    () => { g.fillStyle = '#eef4f6'; g.fillRect(0, 0, w, h); g.fillStyle = '#3f7ca8'; g.fillRect(0, 0, 60, h); for (let y = 0; y < 3; y++) for (let x = 0; x < 3; x++) { g.fillStyle = ['#ffd98f', '#b8dcd0', '#f3b9a4'][Math.floor(r() * 3)]; g.fillRect(74 + x * 60, 14 + y * 48, 50, 38); } },
  ];
  kinds[i % kinds.length]();
});
const lit = (map, k = 1) => new T.MeshBasicMaterial({ map, color: new T.Color(k, k, k), toneMapped: false });
const legs = (g, w, d, h, m, t = 0.05) => { for (const x of [-1, 1]) for (const z of [-1, 1]) box(g, t, h, t, m, x * (w / 2 - t), h / 2, z * (d / 2 - t)); };

function monitor(g, i, x, y, z, s = 1) {
  rbox(g, 0.54 * s, 0.34 * s, 0.035, 0.015, DARK, x, y + 0.3 * s, z); plane(g, 0.5 * s, 0.295 * s, lit(screenTex(i), 0.92), x, y + 0.3 * s, z + 0.0185);
  box(g, 0.05, 0.14 * s, 0.03, DARK, x, y + 0.08, z - 0.02); cyl(g, 0.1, 0.11, 0.015, DARK, x, y + 0.01, z);
}
function books(g, w, x0, y, z, h, r) {
  const C = ['#a4463a', '#d08a3e', '#e8dcc2', '#4f7f78', '#476a86', '#7a5a86', '#c9a25a', '#6b8f5d'];
  for (let x = 0.02; x < w - 0.05;) { const b = 0.03 + r() * 0.03, k = h * (0.72 + r() * 0.26); if (r() < 0.07) { x += 0.06; continue; } box(g, b, k, 0.14, C[Math.floor(r() * C.length)], x0 + x + b / 2, y + k / 2, z); x += b + 0.004; }
}
function leaves(g, y, R, i, big) {                                  // 잎 — 납작한 공을 비스듬히
  const r = seed(i + 11), n = big ? 13 : 10;
  for (let k = 0; k < n; k++) {
    const a = k * 2.4, u = 0.35 + r() * 0.65, l = ball(g, R * 0.5, mat(['#5f9552', '#73a85f', '#4c8248'][k % 3], 0.7), Math.sin(a) * R * u, y + (1 - u) * R * 1.5 + r() * 0.08, Math.cos(a) * R * u, 0.62, 0.12, 1);
    l.rotation.set(-0.5 + u * 0.7, a, 0, 'YXZ'); cyl(g, 0.007, 0.01, 0.34, '#4c7a40', Math.sin(a) * R * u * 0.4, y - 0.02, Math.cos(a) * R * u * 0.4, 6).rotation.set(Math.cos(a) * 0.45, 0, -Math.sin(a) * 0.45);
  }
}
const CLOTH = { lounge: '#4f7fa8', pantry: '#d99a52', arcade: '#b0523c', karaoke: '#b83c4a', work: '#d99a52' };
function couch(g, w, d, c) {
  const n = Math.max(2, Math.round(w / 0.75)), m = mat(c, 0.95), m2 = mat(new T.Color(c).offsetHSL(0, 0.02, 0.05).getHexString().replace(/^/, '#'), 0.95), iw = w - 0.28;
  rbox(g, w, 0.2, d, 0.06, m, 0, 0.17, 0); rbox(g, w, 0.52, 0.2, 0.09, m, 0, 0.34, -d / 2 + 0.1);
  for (const x of [-1, 1]) rbox(g, 0.16, 0.4, d, 0.07, m, x * (w / 2 - 0.08), 0.26, 0);
  for (let k = 0; k < n; k++) { const x = -iw / 2 + iw / n * (k + 0.5); rbox(g, iw / n - 0.015, 0.14, d - 0.24, 0.05, m2, x, 0.32, 0.08); rbox(g, iw / n - 0.02, 0.32, 0.14, 0.06, m2, x, 0.5, -d / 2 + 0.24).rotation.x = -0.14; }
  for (const x of [-1, 1]) for (const z of [-1, 1]) cyl(g, 0.025, 0.018, 0.08, '#5a3a26', x * (w / 2 - 0.1), 0.04, z * (d / 2 - 0.1), 10);
}

export const PROPS = {                                              // [깊이, 만들기, 앉는 자리인가]
  desk: [0.62, (g, w, d, i) => {
    const m = mat(WOODS[i % 5], 0.65); rbox(g, w, 0.05, d, 0.02, m, 0, 0.5, 0); box(g, w - 0.1, 0.24, 0.02, m, 0, 0.36, -d / 2 + 0.06);
    legs(g, w, d, 0.48, mat('#4a3a30', 0.6)); rbox(g, 0.3, 0.4, d - 0.1, 0.02, mat(CREAM), w / 2 - 0.2, 0.27, 0); for (const y of [0.18, 0.3, 0.41]) box(g, 0.1, 0.012, 0.015, STEEL(), w / 2 - 0.2, y, d / 2 - 0.045);
    monitor(g, i, -0.02, 0.525, -0.14, 1.08); rbox(g, 0.4, 0.018, 0.13, 0.008, '#e9e2d4', -0.03, 0.535, 0.15); ball(g, 0.028, '#e9e2d4', 0.26, 0.535, 0.15, 0.8, 0.5, 1.2);
    if (i % 3 === 0) { cyl(g, 0.035, 0.03, 0.08, ['#d9734a', '#5f8f8a', '#e0b25a'][i % 9 / 3 | 0], -0.5, 0.565, 0.08, 16); }
    if (i % 3 === 1) for (let k = 0; k < 3; k++) box(g, 0.2, 0.025, 0.15, ['#a4463a', '#476a86', '#e0b25a'][k], -0.5, 0.54 + k * 0.026, -0.08).rotation.y = k * 0.2;
    if (i % 3 === 2) { cyl(g, 0.045, 0.035, 0.07, '#d9734a', -0.52, 0.56, -0.1, 16); for (let k = 0; k < 6; k++) ball(g, 0.045, '#73a85f', -0.52 + Math.sin(k) * 0.035, 0.63 + k % 2 * 0.03, -0.1 + Math.cos(k) * 0.035, 0.5, 1.2, 0.5); }
  }],
  chair: [0.42, (g, w, d, i, room, flip) => {
    const m = mat(room === 'library' ? '#8a4b36' : ['#3f6a96', '#47739c', '#3b6089'][i % 3], 0.9), z = flip ? -1 : 1;
    rbox(g, 0.4, 0.07, 0.38, 0.03, m, 0, 0.32, 0); rbox(g, 0.38, 0.36, 0.05, 0.03, m, 0, 0.55, z * 0.19).rotation.x = z * 0.1; cyl(g, 0.022, 0.022, 0.24, DARK, 0, 0.18, 0, 10);
    for (let k = 0; k < 5; k++) { const a = k * 1.2566; box(g, 0.03, 0.025, 0.2, DARK, Math.sin(a) * 0.09, 0.06, Math.cos(a) * 0.09).rotation.y = a; ball(g, 0.025, '#1c2026', Math.sin(a) * 0.19, 0.025, Math.cos(a) * 0.19); }
  }, 1],
  stool: [0.34, g => { cyl(g, 0.17, 0.17, 0.06, mat('#e0a94a', 0.9), 0, 0.33, 0); for (let k = 0; k < 4; k++) { const a = k * 1.571 + 0.78; cyl(g, 0.014, 0.018, 0.32, '#6d452c', Math.sin(a) * 0.12, 0.16, Math.cos(a) * 0.12, 8); } }, 1],
  round: [0.92, (g, w) => {
    cyl(g, w / 2, w / 2, 0.05, mat('#b67a48', 0.6), 0, 0.46, 0, 48); cyl(g, 0.045, 0.06, 0.44, '#6d452c', 0, 0.23, 0, 14); cyl(g, 0.26, 0.29, 0.04, '#6d452c', 0, 0.02, 0);
    cyl(g, 0.12, 0.09, 0.03, mat('#fbf6ea', 0.3), 0.06, 0.5, -0.08); for (let k = 0; k < 5; k++) ball(g, 0.035, '#d08a3e', 0.06 + Math.sin(k * 1.3) * 0.05, 0.53, -0.08 + Math.cos(k * 1.3) * 0.05);
    for (const [x, z, c] of [[-0.22, 0.1, '#5f8f8a'], [0.24, 0.16, '#d9734a']]) { cyl(g, 0.038, 0.032, 0.07, c, x, 0.52, z, 16); cyl(g, 0.03, 0.03, 0.004, '#4a2f20', x, 0.556, z, 16); }
  }],
  table: [0.55, (g, w, d, i, room) => {
    const h = room === 'library' || room === 'meeting' || room === 'work' ? 0.46 : 0.28, m = mat(room === 'karaoke' ? '#3a3340' : WOODS[1], 0.55); rbox(g, w, 0.06, d, 0.025, m, 0, h, 0); legs(g, w, d, h, mat('#4a3a30', 0.6), 0.07);
    const n = Math.max(1, Math.round(w / 0.8)); for (let k = 0; k < n; k++) { const x = -w / 2 + w / n * (k + 0.5); const p = box(g, 0.15, 0.006, 0.2, '#fdfaf2', x - 0.1, h + 0.034, d * 0.18); p.rotation.y = k * 0.7; cyl(g, 0.035, 0.03, 0.07, ['#e0b25a', '#5f8f8a', '#d9734a'][k % 3], x + 0.16, h + 0.065, -d * 0.12, 16); }
    if (h > 0.4 && w > 1.5) { cyl(g, 0.05, 0.04, 0.1, '#fbf6ea', 0, h + 0.08, 0, 16); for (let k = 0; k < 7; k++) ball(g, 0.035, k % 2 ? '#e86a8a' : '#f6c453', Math.sin(k * 2.4) * 0.05, h + 0.17 + k % 3 * 0.02, Math.cos(k * 2.4) * 0.05); }
  }],
  sofa: [0.8, (g, w, d, i, room) => couch(g, w, d, CLOTH[room] || '#4f7fa8'), 1],
  armchair: [0.72, (g, w, d, i, room) => couch(g, w, d, room === 'library' ? (i % 2 ? '#a8643c' : '#6f8f45') : '#c46a62'), 1],
  beanbag: [0.6, (g, w, d, i) => { const c = ['#eeb23c', '#58ab9c', '#e0705e', '#6f8fd0'][i % 4]; ball(g, 0.36, mat(c, 1), 0, 0.17, 0, 1.08, 0.56, 0.96); ball(g, 0.24, mat(c, 1), 0, 0.33, -0.08, 1.1, 0.7, 0.8); ball(g, 0.03, mat(c, 1), 0, 0.5, -0.08); }, 1],
  counter: [0.55, (g, w, d) => {
    rbox(g, w, 0.5, d, 0.02, '#5f9a90', 0, 0.27, 0); rbox(g, w + 0.05, 0.05, d + 0.04, 0.015, mat('#f4f1e8', 0.3), 0, 0.545, 0); const n = Math.round(w / 0.55);
    for (let k = 0; k < n; k++) { const x = -w / 2 + w / n * (k + 0.5); rbox(g, w / n - 0.05, 0.38, 0.02, 0.008, '#78b0a4', x, 0.28, d / 2 + 0.005); box(g, 0.14, 0.015, 0.02, STEEL(), x, 0.42, d / 2 + 0.025); }
    box(g, 0.62, 0.012, 0.34, STEEL(), 0.1, 0.572, 0.02); box(g, 0.54, 0.02, 0.27, mat('#6d767d', 0.4, 0.6), 0.1, 0.574, 0.02); cyl(g, 0.014, 0.014, 0.2, STEEL(), 0.1, 0.66, -0.18, 10); box(g, 0.022, 0.022, 0.16, STEEL(), 0.1, 0.76, -0.11);
    rbox(g, 0.26, 0.32, 0.26, 0.03, DARK, -w / 2 + 0.42, 0.73, -0.06); cyl(g, 0.075, 0.07, 0.12, glass('#5a3a28', 0.75), -w / 2 + 0.42, 0.64, 0.1); box(g, 0.05, 0.02, 0.01, mat('#ff8a4a', 0.5, 0, 1.4), -w / 2 + 0.42, 0.84, 0.075);
    for (let k = 0; k < 3; k++) cyl(g, 0.038, 0.032, 0.075, ['#d9734a', '#f0e2c4', '#476a86'][k], w / 2 - 0.55 + k * 0.12, 0.61, -0.1, 16); rbox(g, 0.3, 0.2, 0.2, 0.02, CREAM, w / 2 - 0.22, 0.67, 0.02); box(g, 0.19, 0.12, 0.01, DARK, w / 2 - 0.25, 0.67, 0.125);
  }],
  fridge: [0.6, (g, w, d) => { const m = mat('#eef1ee', 0.35); rbox(g, w, 1.32, d, 0.05, m, 0, 0.68, 0); box(g, w - 0.02, 0.012, 0.01, '#9aa3a6', 0, 0.98, d / 2); for (const [y, h] of [[0.7, 0.34], [1.12, 0.18]]) rbox(g, 0.025, h, 0.035, 0.01, STEEL(), -w / 2 + 0.09, y, d / 2 + 0.02); box(g, 0.11, 0.14, 0.006, '#ffe08a', 0.1, 0.8, d / 2 + 0.002); box(g, 0.1, 0.1, 0.006, '#f3a48e', 0.02, 0.62, d / 2 + 0.002).rotation.z = 0.12; }],
  vending: [0.58, (g, w, d, i, room) => {
    const c = room === 'arcade' ? '#3d78c4' : '#d1503f'; rbox(g, w, 1.38, d, 0.04, mat(c, 0.45), 0, 0.71, 0); rbox(g, w * 0.7, 0.82, 0.02, 0.01, mat('#fdf6e2', 0.5, 0, 0.55), -w * 0.09, 0.9, d / 2);
    const C = ['#d9734a', '#5f8f8a', '#e0b25a', '#476a86', '#7ab06a', '#e86a8a']; for (let r = 0; r < 4; r++) { box(g, w * 0.66, 0.012, 0.03, STEEL(), -w * 0.09, 0.56 + r * 0.19, d / 2 + 0.02); for (let k = 0; k < 5; k++) cyl(g, 0.027, 0.027, 0.1, C[(k * 2 + r) % 6], -w * 0.09 + (k - 2) * w * 0.128, 0.618 + r * 0.19, d / 2 + 0.03, 10); }
    box(g, w * 0.13, 0.2, 0.012, DARK, w * 0.37, 0.9, d / 2 + 0.005); box(g, w * 0.09, 0.05, 0.014, mat('#8df0b0', 0.5, 0, 1.2), w * 0.37, 0.95, d / 2 + 0.008); rbox(g, w * 0.7, 0.18, 0.02, 0.01, DARK, -w * 0.09, 0.24, d / 2 + 0.002);
  }],
  cooler: [0.38, (g, w, d) => { rbox(g, 0.36, 0.72, d, 0.04, mat('#f4f3ee', 0.4), 0, 0.37, 0); cyl(g, 0.15, 0.15, 0.3, glass('#6fb7de', 0.62), 0, 0.92, 0); cyl(g, 0.07, 0.13, 0.07, glass('#6fb7de', 0.62), 0, 0.75, 0); rbox(g, 0.24, 0.18, 0.02, 0.01, '#3a434c', 0, 0.54, d / 2); for (const [x, c] of [[-0.05, '#d1503f'], [0.05, '#3d78c4']]) box(g, 0.03, 0.04, 0.05, c, x, 0.59, d / 2 + 0.02); }],
  shelf: [0.32, (g, w, d, i, room, flip, img) => {
    const tall = img && img[1] > img[0] * 1.6, m = mat('#7d5033', 0.7), r = seed(i + 5), H = 1.3, W = tall ? d + 0.7 : w; const s = tall ? group(g) : g; if (tall) s.rotation.y = Math.PI / 2;
    for (const x of [-1, 1]) box(s, 0.05, H, 0.3, m, x * (W / 2 - 0.025), H / 2, 0); box(s, W, H, 0.02, mat('#5e3b25', 0.8), 0, H / 2, -0.14); const n = 4;
    for (let k = 0; k <= n; k++) { const y = 0.05 + k * (H - 0.08) / n; box(s, W - 0.06, 0.035, 0.29, m, 0, y, 0); if (k < n) books(s, W - 0.12, -W / 2 + 0.06, y + 0.018, 0.03, (H - 0.08) / n - 0.05, r); }
  }],
  cabinet: [0.42, (g, w, d) => { rbox(g, w, 1, d, 0.02, mat('#8fa9a8', 0.5, 0.2), 0, 0.51, 0); for (let k = 0; k < 4; k++) { rbox(g, w - 0.06, 0.21, 0.015, 0.006, mat('#a2bab8', 0.5, 0.2), 0, 0.14 + k * 0.24, d / 2 + 0.004); box(g, 0.15, 0.018, 0.02, STEEL(), 0, 0.19 + k * 0.24, d / 2 + 0.02); } cyl(g, 0.07, 0.055, 0.1, '#d9734a', -0.12, 1.06, 0, 16); leaves(group(g, -0.12, 1.05, 0), 0.06, 0.13, 2); }],
  printer: [0.5, (g, w, d) => { rbox(g, w - 0.04, 0.42, d, 0.02, '#e6e1d4', 0, 0.22, 0); rbox(g, w, 0.26, d + 0.02, 0.04, mat('#f7f4ec', 0.5), 0, 0.57, 0); box(g, w - 0.18, 0.04, 0.02, DARK, 0, 0.53, d / 2 + 0.01); box(g, 0.34, 0.008, 0.2, '#ffffff', 0, 0.5, d / 2 + 0.08); box(g, 0.16, 0.012, 0.09, mat('#3b6f8f', 0.4, 0, 0.4), w / 2 - 0.18, 0.705, 0.1); box(g, w - 0.1, 0.012, d - 0.12, '#d8d2c4', 0, 0.7, -0.05); }],
  plant: [0.42, (g, w, d, i) => { cyl(g, 0.17, 0.12, 0.26, mat(['#cf7145', '#b98a5c', '#e9ddc6'][i % 3], 0.85), 0, 0.13, 0); cyl(g, 0.15, 0.15, 0.02, '#4a3426', 0, 0.255, 0); leaves(g, 0.46, 0.34, i, 1); }],
  lamp: [0.32, g => { cyl(g, 0.13, 0.15, 0.03, '#4a3a30', 0, 0.015, 0); cyl(g, 0.014, 0.014, 1, mat('#b08a4a', 0.35, 0.7), 0, 0.5, 0, 10); const s = cyl(g, 0.1, 0.19, 0.24, mat('#ffe2ad', 0.8, 0, 0.75), 0, 1.06, 0); s.castShadow = false; }],
  tv: [0.12, (g, w, d, i, room) => {
    const big = room === 'karaoke', W = big ? 3 : w, H = W * 0.36, y = big ? 1.32 : 1.45; rbox(g, W, H, 0.07, 0.02, '#17191f', 0, y, 0.03);
    plane(g, W - 0.08, H - 0.08, lit(paint(512, 184, (c, a, b) => { const s = c.createLinearGradient(0, 0, 0, b); (big ? ['#3a2d6e', '#b2547e', '#ffb273'] : ['#0e4a52', '#1f8f86', '#7fe0b8']).forEach((q, k) => s.addColorStop(k / 2, q)); c.fillStyle = s; c.fillRect(0, 0, a, b); c.fillStyle = 'rgba(255,255,255,.92)'; c.textAlign = 'center'; if (big) { c.font = '700 40px sans-serif'; c.fillText('♪ 오늘도 수고했어요 ♪', a / 2, 104); c.fillStyle = '#ffe08a'; c.fillRect(110, 122, 170, 7); c.fillStyle = 'rgba(255,255,255,.5)'; c.fillRect(280, 122, 122, 7); } else { c.font = '700 52px monospace'; c.fillText('HI  99900', a / 2, 108); } })), 0, y, 0.067);
  }],
  arcade: [0.62, (g, w, d, i) => {
    const c = ['#4a63c8', '#c04a4a', '#3a86c0', '#3f9a86'][i % 4], m = mat(c, 0.5); rbox(g, w, 0.62, d, 0.03, m, 0, 0.32, 0); rbox(g, w, 0.78, d * 0.62, 0.03, m, 0, 0.98, -d * 0.19); rbox(g, w, 0.09, 0.34, 0.03, DARK, 0, 0.67, 0.14).rotation.x = 0.16;
    plane(g, w - 0.14, 0.42, lit(paint(160, 128, (q, a, b) => { q.fillStyle = '#0c1026'; q.fillRect(0, 0, a, b); const r = seed(i + 1); for (let k = 0; k < 34; k++) { q.fillStyle = ['#ffd84a', '#ff6a7a', '#6af0ff', '#8dff8a'][Math.floor(r() * 4)]; q.fillRect(Math.floor(r() * 19) * 8, Math.floor(r() * 9) * 8, 8, 8); } q.fillStyle = '#fff'; q.fillRect(68, 108, 24, 8); q.fillRect(76, 100, 8, 8); })), 0, 0.98, d * 0.12 + 0.004).rotation.x = -0.12;
    rbox(g, w - 0.04, 0.15, 0.05, 0.02, mat('#ffd98f', 0.5, 0, 0.9), 0, 1.29, d * 0.12); cyl(g, 0.01, 0.01, 0.09, STEEL(), -0.12, 0.76, 0.18, 8); ball(g, 0.03, '#e0403a', -0.12, 0.81, 0.18); for (let k = 0; k < 3; k++) cyl(g, 0.02, 0.02, 0.02, mat(['#ffd84a', '#6af0ff', '#ff6a7a'][k], 0.5, 0, 0.8), 0.04 + k * 0.07, 0.725, 0.17, 12);
  }],
  pingpong: [1.15, (g, w, d) => { rbox(g, w, 0.05, d, 0.015, mat('#2f8060', 0.6), 0, 0.5, 0); const l = '#f4f1e8'; box(g, w, 0.004, 0.03, l, 0, 0.528, 0); for (const z of [-1, 1]) box(g, w, 0.004, 0.03, l, 0, 0.528, z * (d / 2 - 0.02)); for (const x of [-1, 1]) box(g, 0.03, 0.004, d, l, x * (w / 2 - 0.02), 0.528, 0); box(g, 0.015, 0.13, d + 0.12, glass('#ffffff', 0.6), 0, 0.59, 0); legs(g, w - 0.2, d - 0.1, 0.48, DARK); cyl(g, 0.09, 0.09, 0.018, '#c8453a', -0.6, 0.54, 0.2); box(g, 0.09, 0.02, 0.035, '#a9703f', -0.48, 0.54, 0.2); ball(g, 0.022, '#ffffff', 0.35, 0.55, -0.2); }],
  bed: [1.75, (g, w, d, i) => {
    const c = ['#5f8fc9', '#eeb6b0', '#8fb891', '#ead892'][i % 4]; rbox(g, w, 0.16, d, 0.04, '#8a5638', 0, 0.12, 0); rbox(g, w, 0.72, 0.09, 0.04, '#7a4a30', 0, 0.36, -d / 2 + 0.03); rbox(g, w - 0.08, 0.17, d - 0.12, 0.07, '#fbf7ee', 0, 0.27, 0.02);
    rbox(g, w - 0.04, 0.17, d * 0.62, 0.07, mat(c, 0.95), 0, 0.31, d * 0.16); rbox(g, w - 0.03, 0.06, 0.2, 0.03, '#fffaf0', 0, 0.39, -d * 0.13); for (const x of [-1, 1]) rbox(g, w * 0.4, 0.12, 0.3, 0.055, '#ffffff', x * w * 0.22, 0.41, -d / 2 + 0.3).rotation.x = 0.2;
  }],
  speaker: [0.42, (g, w, d) => { rbox(g, 0.46, 1.16, d, 0.03, '#22222a', 0, 0.6, 0); for (const [y, r] of [[0.34, 0.17], [0.76, 0.13], [1.03, 0.06]]) { cyl(g, r, r, 0.02, '#3a3a45', 0, y, d / 2 + 0.005).rotation.x = Math.PI / 2; ball(g, r * 0.55, '#15151a', 0, y, d / 2 + 0.01, 1, 1, 0.3); } }],
  mic: [0.3, g => { cyl(g, 0.12, 0.14, 0.025, DARK, 0, 0.012, 0); cyl(g, 0.011, 0.011, 0.82, STEEL(), 0, 0.42, 0, 8); const m = cyl(g, 0.026, 0.018, 0.13, DARK, 0, 0.87, 0.04, 12); m.rotation.x = 1; ball(g, 0.042, mat('#b9bec6', 0.4, 0.6), 0, 0.91, 0.1); }],
  weights: [0.36, (g, w) => { for (const y of [0.24, 0.5]) box(g, w, 0.035, 0.24, DARK, 0, y, 0).rotation.x = 0.2; for (const x of [-1, 1]) box(g, 0.05, 0.6, 0.28, DARK, x * (w / 2 - 0.02), 0.3, 0); const C = ['#c8453a', '#3d78c4', '#e0b25a', '#d9734a', '#5f8f8a']; for (const y of [0.31, 0.57]) for (let k = 0; k < 5; k++) { const x = -w / 2 + 0.2 + k * (w - 0.4) / 4; for (const z of [-0.07, 0.07]) cyl(g, 0.06, 0.06, 0.05, C[k], x, y, z, 14).rotation.x = Math.PI / 2; cyl(g, 0.018, 0.018, 0.14, STEEL(), x, y, 0, 8).rotation.x = Math.PI / 2; } }],
  treadmill: [1.4, (g, w, d) => { rbox(g, w - 0.08, 0.13, d, 0.04, '#3a404a', 0, 0.09, 0); box(g, w - 0.26, 0.012, d - 0.16, '#15181c', 0, 0.16, 0.05); for (const x of [-1, 1]) { box(g, 0.05, 0.84, 0.06, '#59626e', x * (w / 2 - 0.08), 0.5, -d / 2 + 0.16).rotation.x = -0.08; box(g, 0.04, 0.04, 0.5, '#59626e', x * (w / 2 - 0.08), 0.74, -d / 2 + 0.4); } rbox(g, w - 0.08, 0.26, 0.08, 0.03, '#2b3038', 0, 0.96, -d / 2 + 0.14).rotation.x = -0.35; box(g, w - 0.34, 0.14, 0.01, mat('#7fe8d0', 0.5, 0, 0.7), 0, 0.965, -d / 2 + 0.19).rotation.x = -0.35; }],
  bike: [0.95, (g, w, d) => { const r = mat('#d9734a', 0.5); box(g, 0.44, 0.05, 0.07, DARK, 0, 0.03, -d / 2 + 0.1); box(g, 0.44, 0.05, 0.07, DARK, 0, 0.03, d / 2 - 0.1); box(g, 0.09, 0.08, d - 0.15, r, 0, 0.12, 0); cyl(g, 0.22, 0.22, 0.05, '#4a525e', 0, 0.3, -0.22, 32).rotation.z = Math.PI / 2; box(g, 0.05, 0.6, 0.06, r, 0, 0.42, 0.24).rotation.x = -0.1; ball(g, 0.12, DARK, 0, 0.74, 0.28, 0.9, 0.35, 1.2); box(g, 0.05, 0.75, 0.06, r, 0, 0.5, -0.26).rotation.x = 0.1; cyl(g, 0.018, 0.018, 0.42, DARK, 0, 0.88, -0.28, 8).rotation.z = Math.PI / 2; box(g, 0.16, 0.11, 0.02, mat('#7fe8d0', 0.5, 0, 0.6), 0, 0.97, -0.3); }],
  press: [1.35, (g, w, d) => { rbox(g, 0.32, 0.1, 1, 0.04, '#2b3038', 0, 0.36, 0.14); legs(group(g, 0, 0, 0.14), 0.3, 0.9, 0.32, '#59626e'); for (const x of [-1, 1]) { box(g, 0.05, 0.95, 0.05, '#59626e', x * 0.34, 0.47, -0.42); for (const k of [0, 1]) cyl(g, 0.2 - k * 0.05, 0.2 - k * 0.05, 0.05, k ? '#c8453a' : '#22262c', x * (0.58 + k * 0.06), 0.9, -0.38).rotation.z = Math.PI / 2; } cyl(g, 0.017, 0.017, w, STEEL(), 0, 0.9, -0.38, 10).rotation.z = Math.PI / 2; }],
  ball: [0.5, (g, w, d, i) => { ball(g, 0.26, mat(i % 2 ? '#e88aa0' : '#4a9ccf', 0.45), 0, 0.26, 0); }],
  bench: [0.48, (g, w, d, i, room) => { const m = mat('#b07a48', 0.75); if (room === 'garden') { for (let k = 0; k < 3; k++) { box(g, w, 0.04, 0.12, m, 0, 0.32, -0.12 + k * 0.14); box(g, w, 0.1, 0.03, m, 0, 0.46 + k * 0.13, -0.24 - k * 0.03); } for (const x of [-1, 1]) { box(g, 0.06, 0.32, 0.4, '#4a5258', x * (w / 2 - 0.15), 0.16, 0); box(g, 0.05, 0.5, 0.04, '#4a5258', x * (w / 2 - 0.15), 0.54, -0.28); } } else { rbox(g, w, 0.09, d, 0.03, mat('#c98f55', 0.8), 0, 0.34, 0); legs(g, w - 0.1, d - 0.06, 0.3, '#4a3a30', 0.07); } }, 1],
  mat: [1.3, (g, w, d, i) => { rbox(g, w - 0.06, 0.03, d, 0.012, mat(['#58ab9c', '#d98a80', '#6fa6cf'][i % 3], 0.95), 0, 0.016, 0); cyl(g, 0.05, 0.05, w - 0.06, mat(['#4c998b', '#c87a70', '#6095bd'][i % 3], 0.95), 0, 0.05, -d / 2 + 0.05, 16).rotation.z = Math.PI / 2; }],
  flowers: [0.5, (g, w, d, i) => { rbox(g, w, 0.14, d, 0.03, '#a5714a', 0, 0.07, 0); box(g, w - 0.08, 0.03, d - 0.08, '#4a3426', 0, 0.135, 0); const r = seed(i + 9); for (let k = 0; k < 26; k++) { const x = (r() - 0.5) * (w - 0.18), z = (r() - 0.5) * (d - 0.16), h = 0.12 + r() * 0.1; cyl(g, 0.007, 0.007, h, '#5f9552', x, 0.15 + h / 2, z, 5); ball(g, 0.042, ['#e86a8a', '#f6c453', '#ffffff', '#b58ad8', '#ef8a5a'][k % 5], x, 0.16 + h, z, 1, 0.7, 1); ball(g, 0.05, '#73a85f', x + 0.04, 0.17, z, 1, 0.5, 1); } }],
  tree: [0.6, (g, w, d, i) => { cyl(g, 0.07, 0.12, 0.8, '#7a5236', 0, 0.4, 0, 12); const r = seed(i + 21); for (let k = 0; k < 11; k++) { const a = k * 2.4, u = k ? 0.34 : 0; ball(g, 0.3 + r() * 0.1, mat(['#5d9a4c', '#6fae58', '#4f8a44'][k % 3], 0.95), Math.sin(a) * u, 1.02 + (k % 4) * 0.17, Math.cos(a) * u); } }],
  fountain: [1.2, (g, w) => { const s = mat('#d8d2c2', 0.8), R = w / 2; cyl(g, R, R + 0.04, 0.2, s, 0, 0.1, 0, 40); cyl(g, R - 0.08, R - 0.08, 0.02, mat('#6cc0dc', 0.12), 0, 0.2, 0, 40); cyl(g, 0.07, 0.1, 0.7, s, 0, 0.45, 0, 16); cyl(g, 0.3, 0.14, 0.12, s, 0, 0.82, 0, 32); cyl(g, 0.26, 0.26, 0.012, mat('#6cc0dc', 0.12), 0, 0.885, 0, 32); cyl(g, 0.03, 0.05, 0.12, s, 0, 0.94, 0, 12); for (let k = 0; k < 8; k++) { const a = k * 0.785; cyl(g, 0.008, 0.012, 0.62, glass('#bfe8f6', 0.7), Math.sin(a) * 0.31, 0.53, Math.cos(a) * 0.31, 6); } }],
};
