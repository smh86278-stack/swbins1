/* 실사 업무방(12-28) — 실제 나무·천·벽 사진과 가벼운 화분·책 모델(Poly Haven, CC0)로 업무방 층만 바꿔 끼운다. 자리·크기·앉는 높이는 plan.js·props.js 그대로.
   그림자는 굽지 않는다 — 해·불빛은 시각 따라 바뀌므로 화면에서 셈하고, 바닥에 닿는 어두움만 가구 자리에서 바로 그린다. 파일을 못 받으면 원래 방이 그대로 나온다. */
import { T, box, rbox, cyl, ball, plane, group, mat, put, paint, seed, keep } from './kit.js';
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js';
import { screenMat } from './screens.js';
import { PROPS_MORE } from './real2.js';

const HERE = (document.currentScript && document.currentScript.src) || location.href, wait = {};      // 재질 그림·모델을 묶은 파일 둘(Poly Haven, CC0) — real.bin 업무방, real2.bin 나머지 방이 더 쓰는 것
let R = null, more = false;
export const real = id => R && (id === 'work' || more) ? R : null;
export const loadReal = id => id === 'work' ? get('real.bin') : Promise.all([get('real.bin'), get('real2.bin')]).then(q => (more = !!(q[0] && q[1])) ? R : null);
function get(name) {
  return wait[name] ||= (async () => {
    const r = await fetch(new URL(name, HERE).href, { priority: 'high', cache: 'no-cache' }); if (!r.ok) throw new Error(name + ' ' + r.status);      // 인물 그림 수백 장보다 먼저
    const buf = await r.arrayBuffer(), n = new DataView(buf).getUint32(0, true), H = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, n))), at = 4 + n, tex = {}; let view = null;
    await Promise.all(Object.entries(H.pics).map(async ([k, [o, l]]) => {
      const u = URL.createObjectURL(new Blob([new Uint8Array(buf, at + o, l)], { type: 'image/webp' })), im = new Image(); im.src = u; await im.decode(); URL.revokeObjectURL(u); if (k === 'view') { view = im; return; }
      const t = tex[k] = new T.Texture(im); t.colorSpace = T.SRGBColorSpace; t.wrapS = t.wrapT = T.RepeatWrapping; t.anisotropy = 8; t.needsUpdate = true;
    }));
    if (name === 'real.bin') R = { tex, view, models: unpack(buf, at, H.models) }; else PLUS = tex; return true;
  })().catch(e => { console.info('실사 그림을 받지 못해 원래 방으로 보여 줍니다 —', e.message); return null; });
}
function unpack(buf, at, H) {                                         // 모델마다 꼭짓점·그림 자리·순서·방향
  const out = {}, pad = v => v + (4 - v % 4) % 4;
  for (const [k, parts] of Object.entries(H)) out[k] = parts.map(p => {
    let o = at + p.o; const q = new Uint16Array(buf, o, p.v * 3); o += pad(p.v * 6); const u = new Uint16Array(buf, o, p.v * 2); o += pad(p.v * 4); const ix = new Uint16Array(buf, o, p.i); o += pad(p.i * 2); const d = new Int8Array(buf, o, p.v * 3), g = new T.BufferGeometry();
    g.setAttribute('position', new T.BufferAttribute(Float32Array.from(q, (v, i) => p.lo[i % 3] + v / 65535 * p.s[i % 3]), 3)); g.setAttribute('normal', new T.BufferAttribute(Float32Array.from(d, v => v / 127), 3)); g.setAttribute('uv', new T.BufferAttribute(Float32Array.from(u, v => v / 65535), 2)); g.setIndex(new T.BufferAttribute(ix, 1)); return { m: p.m, g };
  });
  return out;
}

let PLUS = {};
/* 재질 — tile: 그림 한 장이 덮는 길이(방 좌표에서 저절로 펴 바른다, kit.js bake), turn: 결을 돌려서 */
const M = new Map(), once = {};
export function rm(key, { map, tile, turn, c = '#ffffff', r = 0.6, metal = 0 }) {      // 요철 그림·양면은 쓰지 않는다 — 재질 갈래가 늘면 처음 뜰 때 그만큼 더 멈춘다
  let m = M.get(key); if (m) return m; const t = { ...R.tex, ...PLUS };
  m = new T.MeshStandardMaterial({ map: typeof map === 'string' ? t[map] || null : map || null, color: Array.isArray(c) ? new T.Color(...c) : c, roughness: r, metalness: metal });
  if (tile) { m.userData.tile = tile; m.userData.turn = turn; } M.set(key, m); keep(m); return m;
}
const TOPS = [[1.6, 1.32, 1.14], [1.38, 1.08, 0.9], [1.75, 1.5, 1.32], [1.25, 0.98, 0.82], [1.5, 1.2, 1.02]], FRM = () => mat('#f1ece0', 0.5);
export const BLK = () => mat('#1d1f22', 0.42, 0.3), PLA = () => mat('#26282c', 0.55), WHT = () => mat('#ebe6da', 0.45), MET = () => mat('#b9bcc0', 0.32, 0.75);
const brushed = () => once.brush ||= paint(64, 256, (c, w, h) => { const s = c.createLinearGradient(0, 0, 0, h); [[0, '#8f8174'], [0.25, '#c9bba9'], [0.45, '#a08f7f'], [0.7, '#d6c9b8'], [1, '#8f8174']].forEach(q => s.addColorStop(...q)); c.fillStyle = s; c.fillRect(0, 0, w, h); const r = seed(5); for (let k = 0; k < 64; k++) { c.fillStyle = r() < 0.5 ? 'rgba(255,255,255,.07)' : 'rgba(0,0,0,.07)'; c.fillRect(k, 0, 1, h); } });
const WALL = { work: [1.12, 1.03, 0.9], pantry: '#eef2e6', lounge: [1.12, 1.02, 0.88], arcade: '#2f2d55', meeting: '#f0f4f6', nap: '#ebe6ee', karaoke: '#4c2f4c', gym: '#eeece6', library: [1.1, 0.98, 0.8] }, WAIN = { pantry: '#a9bfae', arcade: '#1d1c38', meeting: '#bcc7cd', nap: '#b9aec6', gym: '#8d949a' };
export const look = {
  wall: z => rm('wall' + z, { map: 'plaster', tile: 1.6, c: WALL[z] || '#f0f4f6', r: 0.92 }),
  wain: z => z === 'work' || z === 'lounge' ? rm('wain', { map: 'oak', tile: 0.8, turn: 1, c: [1.12, 0.8, 0.58], r: 0.5 }) : z === 'library' ? look.dark() : z === 'karaoke' ? rm('spk', { map: 'walnut', tile: 0.7, turn: 1, c: [0.42, 0.34, 0.3], r: 0.5 }) : mat(WAIN[z] || '#bcc7cd', 0.6),
  dark: () => rm('walnut', { map: 'walnut', tile: 0.7, c: [0.82, 0.62, 0.5], r: 0.45 }), darkV: () => rm('walnutv', { map: 'walnut', tile: 0.7, turn: 1, c: [0.82, 0.62, 0.5], r: 0.45 }), frame: FRM, steel: () => rm('steel', { map: brushed(), tile: 1.66, c: '#ffffff', r: 0.38, metal: 0.35 }),
  floor: z => z === 'work' ? rm('floor', { map: 'floor', tile: 1.75, c: [1.08, 0.98, 0.88], r: 0.5 }) : FLOOR[z] ? rm('floor' + z, FLOOR[z]) : null, rug: c => rm('rug' + c, { map: 'wool', tile: 0.5, c, r: 1 }),
};
const FLOOR = { meeting: { map: 'carpet', tile: 1.1, c: '#7c8c99', r: 0.98 }, pantry: { map: 'tile', tile: 1.9, c: [0.8, 0.76, 0.69], r: 0.4 }, lounge: { map: 'floor', tile: 1.75, c: [1.0, 0.82, 0.66], r: 0.46 }, nap: { map: 'floor', tile: 1.75, c: [1.12, 1.12, 1.26], r: 0.62 }, library: { map: 'herr', tile: 1.7, c: [0.72, 0.58, 0.5], r: 0.42 },
  arcade: { map: 'carpet', tile: 1.1, c: '#34325f', r: 0.98 }, karaoke: { map: 'carpet', tile: 1.1, c: '#54345c', r: 0.98 }, gym: { map: 'stone', tile: 1.0, c: '#4a4e54', r: 0.9 }, garden: { map: 'grass', tile: 1.5, c: '#ffffff', r: 1 } };
const oak = i => rm('top' + i % 5, { map: 'oak', tile: 0.8, c: TOPS[i % 5], r: 0.44 }), cloth = i => rm('cloth' + i % 3, { map: 'fabric', tile: 0.3, c: ['#6f8a9e', '#7a94a7', '#647f94'][i % 3], r: 0.95 });
const SKIN = { potted_plant_01_leaves: 'plant-l', potted_plant_02_leaves: 'fern-l', potted_plant_04: 'mini' };
function model(g, name, x, y, z, s, ry) { const q = group(g, x, y, z); q.scale.setScalar(s); q.rotation.y = ry; for (const p of R.models[name]) { const t = SKIN[p.m]; put(q, p.g.clone(), rm('m-' + t, { map: t, r: 0.75 })); } return q; }

export function pot(g, R, H, c) {                                          // 토분 — 테가 있는 통과 흙
  put(g, new T.LatheGeometry([[0, 0], [R * 0.68, 0], [R * 0.7, 0.006], [R * 0.9, H * 0.76], [R, H * 0.77], [R, H * 0.985], [R * 0.985, H], [R * 0.9, H], [R * 0.88, H * 0.88], [0, H * 0.88]].map(q => new T.Vector2(...q)), 36), mat(c, 0.88)); cyl(g, R * 0.885, R * 0.885, 0.006, mat('#3d2a1e', 1), 0, H * 0.89, 0, 28);
}
export function pad(p, w, h, d, m, puff) {                                  // 방석·등받이 — 가운데가 도톰한 천
  const g = new RoundedBoxGeometry(w, h, d, 4, Math.min(h, w, d) / 2.02), a = g.attributes.position; for (let i = 0; i < a.count; i++) { const u = a.getX(i) / w * 2, v = a.getZ(i) / d * 2; if (a.getY(i) > 0) a.setY(i, a.getY(i) + puff * Math.max(0, 1 - u * u) * Math.max(0, 1 - v * v)); }
  g.computeVertexNormals(); return put(p, g, m);
}
export const pipe = (g, pts, r, m) => put(g, new T.TubeGeometry(new T.CatmullRomCurve3(pts.map(q => new T.Vector3(...q))), 10, r, 7), m);
const keyMat = dark => once['k' + dark] ||= keep(new T.MeshStandardMaterial({ roughness: 0.6, map: paint(208, 64, (c, w, h) => { c.fillStyle = dark ? '#17181a' : '#b9b5aa'; c.fillRect(0, 0, w, h); for (let y = 0; y < 4; y++) for (let x = 0; x < 13; x++) { if (y === 3 && x > 3 && x < 9) continue; c.fillStyle = dark ? '#34373b' : '#f0ede4'; c.beginPath(); c.roundRect(x * 16 + 1.5, y * 16 + 1.5, 13, 13, 2.5); c.fill(); } c.fillStyle = dark ? '#34373b' : '#f0ede4'; c.beginPath(); c.roundRect(65.5, 49.5, 77, 13, 2.5); c.fill(); }) }));
const softMat = () => once.soft ||= keep(new T.MeshBasicMaterial({ transparent: true, depthWrite: false, toneMapped: false, map: paint(64, 64, (c, w) => { const s = c.createRadialGradient(32, 32, 3, 32, 32, 31); s.addColorStop(0, 'rgba(30,14,4,.5)'); s.addColorStop(0.5, 'rgba(30,14,4,.26)'); s.addColorStop(1, 'rgba(30,14,4,0)'); c.fillStyle = s; c.fillRect(0, 0, w, w); }) }));
export const soft = (g, w, d, x, y, z) => { const o = plane(g, w, d, softMat(), x, y, z); o.rotation.x = -Math.PI / 2; o.receiveShadow = false; return o; };

export function mug(g, c, x, y, z) {
  const m = mat(c, 0.3), q = group(g, x, y, z); put(q, new T.LatheGeometry([[0, 0.002], [0.03, 0.002], [0.034, 0.008], [0.036, 0.076], [0.032, 0.076], [0.03, 0.05], [0, 0.05]].map(p => new T.Vector2(...p)), 20), m); cyl(q, 0.031, 0.031, 0.002, mat('#4a2c1a', 0.3), 0, 0.058, 0, 16);
  const h = put(q, new T.TorusGeometry(0.022, 0.005, 6, 12, Math.PI), m, 0.034, 0.042, 0); h.rotation.z = -Math.PI / 2; soft(g, 0.13, 0.12, x + 0.01, y + 0.0012, z);
}
const PX = -0.05, PY = -0.26, PZ = -0.05, FY = 0.012;                 // 잎 모델의 가운데와 놓는 높이
export const PROPS_REAL = {
  get(kind) { return (kind !== 'get' && PROPS_REAL[kind]) || PROPS_MORE[kind]; },
  desk(g, w, d, i) {
    const t = oak(i), b = BLK(), y = 0.525; rbox(g, w, 0.032, d, 0.006, t, 0, 0.509, 0); box(g, w - 0.14, 0.26, 0.014, t, 0, 0.36, -d / 2 + 0.05);
    for (const s of [-1, 1]) { const x = s * (w / 2 - 0.05); for (const z of [-d / 2 + 0.055, d / 2 - 0.055]) box(g, 0.028, 0.493, 0.028, b, x, 0.247, z); for (const h of [0.478, 0.05]) box(g, 0.026, 0.026, d - 0.11, b, x, h, 0); }
    const x = w / 2 - 0.22; rbox(g, 0.27, 0.42, d - 0.16, 0.008, WHT(), x, 0.25, -0.01); for (const k of [0.11, 0.245, 0.38]) { rbox(g, 0.252, 0.124, 0.014, 0.004, WHT(), x, k, d / 2 - 0.085); box(g, 0.1, 0.01, 0.014, MET(), x, k + 0.035, d / 2 - 0.072); }
    // 모니터 — 화면은 screens.js 가 바꾼다
    const mw = 0.56, mh = 0.33, my = y + 0.325; rbox(g, mw, mh, 0.026, 0.008, PLA(), -0.02, my, -0.14); const v = plane(g, mw - 0.022, mh - 0.03, screenMat(), -0.02, my + 0.004, -0.1262); v.receiveShadow = false; v.userData.live = 1; g.userData.screen = v; box(g, 0.05, 0.2, 0.018, PLA(), -0.02, y + 0.1, -0.165); rbox(g, 0.23, 0.012, 0.16, 0.005, PLA(), -0.02, y + 0.006, -0.15); soft(g, 0.36, 0.26, -0.02, y + 0.001, -0.14);
    const dk = i % 2; rbox(g, 0.39, 0.014, 0.125, 0.005, dk ? PLA() : WHT(), -0.03, y + 0.008, 0.15); const k = plane(g, 0.38, 0.116, keyMat(dk), -0.03, y + 0.0156, 0.15); k.rotation.x = -Math.PI / 2; soft(g, 0.5, 0.21, -0.03, y + 0.0014, 0.155); ball(g, 0.03, dk ? PLA() : WHT(), 0.25, y + 0.008, 0.15, 0.75, 0.5, 1.2); soft(g, 0.1, 0.12, 0.252, y + 0.0014, 0.152);
    if (i % 3 !== 1) mug(g, ['#d0704a', '#5c8a84', '#ece2ce'][i % 9 / 3 | 0], -0.48, y, 0.1);
    if (i % 3 === 0) { model(g, 'mini', -0.5, y, -0.13, 0.6, i * 1.3); soft(g, 0.16, 0.16, -0.5, y + 0.001, -0.13); }
    if (i % 3 === 1) { let h = y; ['#7d3f36', '#3f5f73', '#c2a067'].forEach((c, k) => { const q = group(g, -0.48, h, -0.09), W = 0.17 - k * 0.012, D = 0.23 - k * 0.018, t = [0.03, 0.022, 0.026][k]; q.rotation.y = [0.1, -0.12, 0.3][k]; for (const e of [0.002, t - 0.002]) rbox(q, W, 0.004, D, 0.0015, mat(c, 0.7), 0, e, 0); rbox(q, 0.005, t, D, 0.002, mat(c, 0.7), -W / 2 + 0.002, t / 2, 0); box(q, W - 0.008, t - 0.006, D - 0.012, mat('#ece4d0', 0.95), 0, t / 2, 0); h += t; }); soft(g, 0.3, 0.36, -0.48, y + 0.001, -0.09); }
    if (i % 3 === 2) for (let q = 0; q < 3; q++) box(g, 0.15, 0.002, 0.2, mat('#f7f4ec', 0.9), -0.47 + q * 0.012, y + 0.002 + q * 0.0024, -0.1).rotation.y = 0.12 - q * 0.17;
  },
  chair(g, w, d, i, room, flip) {
    const q = group(g); if (flip) q.rotation.y = Math.PI; if (room === 'work') q.rotation.y += [0, 0.12, -0.09, 0.05, -0.14][i % 5]; const m = room === 'library' ? rm('clib', { map: 'fabric', tile: 0.3, c: '#8a5a42', r: 0.95 }) : cloth(i), b = BLK();
    pad(q, 0.43, 0.085, 0.41, m, 0.014).position.set(0, 0.32, 0); const k = pad(q, 0.4, 0.062, 0.34, m, 0.012); k.position.set(0, 0.57, 0.2); k.rotation.x = -Math.PI / 2 + 0.12;      // 등받이 도톰한 쪽이 앉는 쪽
    pipe(q, [[0, 0.278, 0.05], [0, 0.285, 0.19], [0, 0.34, 0.245], [0, 0.52, 0.245]], 0.014, b); box(q, 0.2, 0.018, 0.16, b, 0, 0.275, 0); cyl(q, 0.013, 0.013, 0.1, MET(), 0, 0.235, 0, 10); cyl(q, 0.022, 0.024, 0.12, b, 0, 0.13, 0, 12);
    for (const s of [-1, 1]) { pipe(q, [[s * 0.14, 0.28, 0.02], [s * 0.225, 0.292, 0.02], [s * 0.238, 0.36, 0.02], [s * 0.238, 0.45, 0.02]], 0.0095, b); rbox(q, 0.045, 0.02, 0.2, 0.009, PLA(), s * 0.238, 0.458, 0.01); }
    for (let n = 0; n < 5; n++) { const a = n * 1.2566 + 0.3, sx = Math.sin(a), cz = Math.cos(a); pipe(q, [[sx * 0.02, 0.085, cz * 0.02], [sx * 0.11, 0.075, cz * 0.11], [sx * 0.2, 0.052, cz * 0.2]], 0.0115, b); const c = cyl(q, 0.023, 0.023, 0.032, PLA(), sx * 0.2, 0.023, cz * 0.2, 12); c.rotation.set(0, a, Math.PI / 2, 'YXZ'); }
  },
  plant(g, w, d, i) { const c = Math.cos(i * 1.9), n = Math.sin(i * 1.9), k = 0.86; pot(g, 0.17, 0.27, ['#b9643f', '#d8cdb8', '#7e8f8a'][i % 3]); for (let q = 0; q < 8; q++) { const a = q * 2.4, e = 0.05 + q % 3 * 0.05; pipe(g, [[Math.sin(a) * 0.03, 0.23, Math.cos(a) * 0.03], [Math.sin(a) * e * 0.8, 0.38, Math.cos(a) * e * 0.8], [Math.sin(a) * e * 1.7, 0.56 + q % 2 * 0.1, Math.cos(a) * e * 1.7]], 0.006, mat('#6d7a45', 0.8)); } model(g, 'plant', -k * (PX * c + PZ * n), PY, k * (PX * n - PZ * c), k, i * 1.9); },
  cabinet(g, w, d) {
    const m = mat('#8ba39e', 0.42, 0.15); rbox(g, w, 0.98, d, 0.008, m, 0, 0.51, 0); for (let k = 0; k < 4; k++) { rbox(g, w - 0.03, 0.225, 0.016, 0.005, m, 0, 0.15 + k * 0.24, d / 2 + 0.006); box(g, 0.15, 0.012, 0.012, MET(), 0, 0.205 + k * 0.24, d / 2 + 0.03); for (const s of [-1, 1]) box(g, 0.008, 0.01, 0.02, MET(), s * 0.065, 0.205 + k * 0.24, d / 2 + 0.02); box(g, 0.09, 0.034, 0.004, mat('#f7f4ec', 0.9), 0, 0.155 + k * 0.24, d / 2 + 0.015); }
    const q = group(g, -0.06, 1.0, 0); pot(q, 0.085, 0.13, '#b9643f'); model(q, 'fern', 0.01, FY, 0.02, 0.5, 1);
  },
  table(g, w, d, i, room) {
    if (room === 'lounge' || room === 'karaoke') return PROPS_MORE.lowtable(g, w, d, i, room);
    const t = oak(1), b = BLK(); rbox(g, w, 0.036, d, 0.008, t, 0, 0.472, 0); for (const x of [-1, 1]) { for (const z of [-1, 1]) box(g, 0.05, 0.455, 0.05, b, x * (w / 2 - 0.12), 0.228, z * (d / 2 - 0.1)); box(g, 0.04, 0.04, d - 0.2, b, x * (w / 2 - 0.12), 0.435, 0); }
    const n = Math.max(1, Math.round(w / 0.8)); for (let k = 0; k < n; k++) { const x = -w / 2 + w / n * (k + 0.5); for (let q = 0; q < 2; q++) box(g, 0.15, 0.002, 0.2, mat('#f7f4ec', 0.9), x - 0.1 + q * 0.015, 0.4915 + q * 0.0024, d * 0.18).rotation.y = k * 0.5 - 0.5 + q * 0.2; mug(g, ['#ece2ce', '#5c8a84', '#d0704a'][k % 3], x + 0.16, 0.49, -d * 0.12); } if (w > 1.5) { model(g, 'mini', 0, 0.49, 0, 0.75, 1); soft(g, 0.2, 0.2, 0, 0.4912, 0); }
  },
  round(g, w) { rbox(g, 0.01, 0.01, 0.01, 0.004, BLK(), 0, 0.3, 0); cyl(g, w / 2, w / 2 - 0.008, 0.03, oak(2), 0, 0.47, 0, 48); cyl(g, 0.028, 0.028, 0.44, BLK(), 0, 0.235, 0, 14); cyl(g, 0.24, 0.25, 0.016, BLK(), 0, 0.01, 0, 40); mug(g, '#5c8a84', -0.22, 0.485, 0.1); mug(g, '#d0704a', 0.24, 0.485, 0.16); model(g, 'mini', 0.02, 0.485, -0.1, 0.65, 2); soft(g, 0.17, 0.17, 0.02, 0.4862, -0.1); },
  stool(g) { cyl(g, 0.168, 0.16, 0.03, oak(3), 0, 0.345, 0, 32); for (let k = 0; k < 4; k++) { const a = k * 1.571 + 0.78, s = Math.sin(a), c = Math.cos(a); pipe(g, [[s * 0.1, 0.33, c * 0.1], [s * 0.125, 0.16, c * 0.125], [s * 0.15, 0.005, c * 0.15]], 0.0095, BLK()); } const r = put(g, new T.TorusGeometry(0.128, 0.007, 6, 28), BLK(), 0, 0.14, 0); r.rotation.x = Math.PI / 2; },
  lamp(g) { cyl(g, 0.135, 0.14, 0.018, BLK(), 0, 0.01, 0, 36); cyl(g, 0.009, 0.009, 1, MET(), 0, 0.5, 0, 10); const s = put(g, new T.LatheGeometry([[0.19, -0.125], [0.11, 0.125], [0.106, 0.125], [0.186, -0.125], [0.19, -0.125]].map(q => new T.Vector2(...q)), 40), rm('shade', { map: 'fabric', tile: 0.16, c: '#ffe9c4', r: 0.95 }), 0, 1.07, 0); s.material.emissive.set('#ffbf78'); s.material.emissiveIntensity = 0.42; s.castShadow = false; ball(g, 0.045, mat('#fff0d0', 0.5, 0, 1.2), 0, 1.04, 0).castShadow = false; },
};

/* 바닥에 닿는 어두움 — 가구 자리(plan.js)에서 바로 그린다 */
export function contact(g, pl) {
  const { W, back, Z1 } = pl, S = Math.min(80, 2048 / W), D = Z1 - back, w = Math.round(W * S), h = Math.round(D * S);
  const t = paint(w, h, c => {
    const blot = (x0, z0, x1, z1, blur, a, round) => { c.save(); c.shadowColor = `rgba(34,16,4,${a})`; c.shadowBlur = blur * S * 1.6; c.shadowOffsetX = w * 2; c.fillStyle = '#000'; c.beginPath(); const X = x0 * S - w * 2, Y = (z0 - back) * S, ww = (x1 - x0) * S, hh = (z1 - z0) * S; if (round) c.ellipse(X + ww / 2, Y + hh / 2, ww / 2, hh / 2, 0, 0, 7); else c.rect(X, Y, ww, hh); c.fill(); c.restore(); };
    for (const { kind, cx, z, w: iw, d, solid: s } of pl.items) {
      if (kind === 'tv') continue; if (kind === 'mat') { blot(cx - iw / 2 + 0.05, z - d / 2, cx + iw / 2 - 0.05, z + d / 2, 0.03, 0.35); continue; } if (['bench', 'pingpong', 'press', 'bike', 'weights'].includes(kind)) { blot(s.a, s.c, s.b, s.d, 0.2, kind === 'press' || kind === 'bike' ? 0.14 : 0.3); continue; } if (['beanbag', 'ball', 'fountain', 'tree', 'mic'].includes(kind)) { const q = kind === 'ball' ? 0.13 : kind === 'tree' ? 0.12 : kind === 'mic' ? 0.12 : s.r; blot(cx - q, z - q, cx + q, z + q, 0.1, 0.5, 1); continue; } if (kind === 'shelf') { blot(s.a, s.c, s.b, s.d, 0.12, 0.55); continue; }
      if (kind === 'desk' || kind === 'table') { blot(cx - iw / 2, z - d / 2, cx + iw / 2, z + d / 2, 0.22, 0.34); if (kind === 'desk') blot(cx + iw / 2 - 0.35, z - d / 2 + 0.08, cx + iw / 2 - 0.09, z + d / 2 - 0.08, 0.06, 0.5); }
      else if (kind === 'chair' || kind === 'stool') { blot(cx - 0.19, z - 0.17, cx + 0.19, z + 0.17, 0.12, 0.36, 1); blot(cx - 0.07, z - 0.07, cx + 0.07, z + 0.07, 0.06, 0.4, 1); }
      else if (kind === 'round') blot(cx - iw / 2, z - iw / 2, cx + iw / 2, z + iw / 2, 0.18, 0.32, 1); else if (kind === 'plant' || kind === 'lamp') blot(cx - 0.17, z - 0.17, cx + 0.17, z + 0.17, 0.1, 0.55, 1); else blot(cx - iw / 2, z - d / 2, cx + iw / 2, z + d / 2, 0.1, 0.55);
    }
    for (const s of pl.solids) if (s.wall) blot(s.a, s.c, s.b, s.d, 0.12, 0.5); if (!pl.out) blot(0, back - 0.3, W, back + 0.02, 0.22, 0.5);
  });
  const f = plane(g, W, D, new T.MeshBasicMaterial({ map: t, transparent: true, depthWrite: false, toneMapped: false, polygonOffset: true, polygonOffsetFactor: -1 }), W / 2, 0.004, (back + Z1) / 2); f.rotation.x = -Math.PI / 2; f.receiveShadow = false; f.renderOrder = -2; f.userData.live = 1;
}
/* 창밖 — 사진 한 장을 창마다 다른 자리로. 저녁은 붉게, 밤은 어둡게 물들이고 불을 켠다 */
export function skyline(hour) {                                        // 옥상 정원 뒤 — 먼 하늘과 지평선
  const night = hour >= 19 || hour < 6; return paint(1024, 340, (c, w, h) => {
    const im = R.view, cut = (x, dx, flip) => { c.save(); if (flip) { c.translate(dx * 2 + w / 2, 0); c.scale(-1, 1); } c.drawImage(im, x, 0, 210, 150, dx, 0, w / 2 + 1, h); c.restore(); }; cut(882, 0); cut(882, w / 2, 1); c.fillStyle = 'rgba(214,228,236,1)'; c.fillRect(0, h * 0.86, w, h); const s = c.createLinearGradient(0, 0, 0, h); s.addColorStop(0, 'rgba(120,176,224,.62)'); s.addColorStop(0.8, 'rgba(226,236,240,.45)'); s.addColorStop(1, 'rgba(200,214,216,.55)'); c.fillStyle = s; c.fillRect(0, 0, w, h);
    const q = seed(12); [['#c3d0d8', 0.46, 26], ['#aebdc7', 0.34, 34], ['#98a9b4', 0.22, 44]].forEach(([col, top, bw], k) => { c.filter = 'blur(' + (1.6 - k * 0.5) + 'px)'; for (let x = -10; x < w;) { const b = bw * (0.6 + q() * 0.9), t = h * (top * (0.45 + q() * 0.75)); c.fillStyle = col; c.fillRect(x, h - t, b, t); if (q() < 0.3) c.fillRect(x + b * 0.3, h - t - 7, b * 0.25, 8); c.fillStyle = 'rgba(70,92,108,.2)'; for (let y = h - t + 6; y < h; y += 6) c.fillRect(x + 3, y, b - 6, 2); c.fillStyle = 'rgba(255,255,255,.16)'; c.fillRect(x, h - t, b * 0.3, t); x += b + q() * 7; } c.filter = 'none'; const z = c.createLinearGradient(0, h * 0.5, 0, h); z.addColorStop(0, 'rgba(222,232,238,0)'); z.addColorStop(1, 'rgba(222,232,238,.42)'); c.fillStyle = z; c.fillRect(0, 0, w, h); });
    c.globalCompositeOperation = 'multiply'; c.fillStyle = night ? '#1c2850' : hour >= 17 ? '#ffb184' : hour < 9 ? '#ffd9b8' : '#ffffff'; c.fillRect(0, 0, w, h); c.globalCompositeOperation = 'source-over'; if (night) { const r = seed(7); for (let k = 0; k < 130; k++) { c.fillStyle = k < 60 ? '#fff' : ['#ffd58c', '#ffe9c2', '#ffb35c'][k % 3]; c.globalAlpha = 0.25 + r() * 0.6; c.fillRect(r() * w, k < 60 ? r() * h * 0.6 : h * (0.9 + r() * 0.09), 1.6, 1.6); } c.globalAlpha = 1; }
  });
}
const SPOTS = [0.62, 0.78, 0.7, 0.86, 0.94];
export function outside(hour, n) {
  const night = hour >= 19 || hour < 6, tint = night ? '#22305c' : hour >= 17 ? '#ffb184' : hour < 9 ? '#ffd9b8' : '#ffffff';
  return paint(420, 230, (c, w, h) => {
    const im = R.view, sw = im.height * w / h, sx = SPOTS[n % SPOTS.length] * (im.width - sw); c.drawImage(im, sx, im.height * 0.04, sw * 0.74, im.height * 0.74, 0, 0, w, h); if (!night) { const s = c.createLinearGradient(0, 0, 0, h); s.addColorStop(0, 'rgba(176,212,236,.72)'); s.addColorStop(0.62, 'rgba(238,244,246,.62)'); s.addColorStop(1, 'rgba(240,240,232,.3)'); c.fillStyle = s; c.fillRect(0, 0, w, h); } c.globalCompositeOperation = 'multiply'; c.fillStyle = tint; c.fillRect(0, 0, w, h); c.globalCompositeOperation = 'source-over';
    if (night) { const r = seed(n + 3); for (let k = 0; k < 46; k++) { const y = h * (0.7 + r() * 0.24); c.fillStyle = ['#ffd58c', '#ffe9c2', '#ffb35c'][k % 3]; c.globalAlpha = 0.35 + r() * 0.6; c.fillRect(r() * w, y, 1.6 + r() * 1.6, 1.6 + r()); } c.globalAlpha = 1; const s = c.createLinearGradient(0, 0, 0, h); s.addColorStop(0, 'rgba(8,12,34,.75)'); s.addColorStop(0.7, 'rgba(8,12,34,.1)'); c.fillStyle = s; c.fillRect(0, 0, w, h); }
    else if (hour >= 17 || hour < 9) { const s = c.createLinearGradient(0, 0, 0, h); s.addColorStop(0.2, 'rgba(120,90,150,.28)'); s.addColorStop(0.75, 'rgba(255,170,90,.3)'); c.fillStyle = s; c.fillRect(0, 0, w, h); }
  });
}
