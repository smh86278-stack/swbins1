/* 모양·재질 도구 — 방 하나를 다 세운 뒤 bake() 가 같은 재질끼리 한 덩어리로 합친다(그리기 횟수를 줄여 PC 부담을 낮춘다) */
import * as T from 'three';
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
export { T };

const MATS = new Map();
export function mat(c, r = 0.8, m = 0, glow = 0) {
  const k = c + '|' + r + '|' + m + '|' + glow; let x = MATS.get(k);
  if (!x) { x = new T.MeshStandardMaterial({ color: c, roughness: r, metalness: m }); if (glow) { x.emissive = new T.Color(c); x.emissiveIntensity = glow; } MATS.set(k, x); }
  return x;
}
export const glass = (c = '#cfe6ee', o = 0.28) => { const k = 'g' + c + o; let x = MATS.get(k); if (!x) { x = new T.MeshStandardMaterial({ color: c, roughness: 0.1, transparent: true, opacity: o, depthWrite: false }); MATS.set(k, x); } return x; };

export function put(p, geo, m, x = 0, y = 0, z = 0) {
  const o = new T.Mesh(geo, typeof m === 'string' ? mat(m) : m); o.position.set(x, y, z);
  const see = !o.material.transparent; o.castShadow = see; o.receiveShadow = true; p.add(o); return o;
}
export const box = (p, w, h, d, m, x, y, z) => put(p, new T.BoxGeometry(w, h, d), m, x, y, z);
export const rbox = (p, w, h, d, r, m, x, y, z) => put(p, new RoundedBoxGeometry(w, h, d, 3, Math.min(r, w / 2.01, h / 2.01, d / 2.01)), m, x, y, z);
export const cyl = (p, a, b, h, m, x, y, z, s = 28) => put(p, new T.CylinderGeometry(a, b, h, s), m, x, y, z);
export const ball = (p, r, m, x, y, z, sx = 1, sy = 1, sz = 1) => { const o = put(p, new T.SphereGeometry(r, 24, 18), m, x, y, z); o.scale.set(sx, sy, sz); return o; };
export const plane = (p, w, h, m, x, y, z) => { const o = put(p, new T.PlaneGeometry(w, h), m, x, y, z); o.castShadow = false; return o; };
export const group = (p, x = 0, y = 0, z = 0) => { const g = new T.Group(); g.position.set(x, y, z); p.add(g); return g; };
export const paint = (w, h, f) => {
  const c = document.createElement('canvas'); c.width = w; c.height = h; f(c.getContext('2d'), w, h);
  const t = new T.CanvasTexture(c); t.colorSpace = T.SRGBColorSpace; t.anisotropy = 8; return t;
};
export const seed = n => { let s = n * 9301 + 49297; return () => ((s = (s * 16807) % 2147483647) & 0xffff) / 0xffff; };   // 방을 다시 세워도 같은 모습
export const shade = (hex, f) => '#' + new T.Color(hex).multiplyScalar(f).getHexString();

export function bake(root) {
  root.updateMatrixWorld(true);
  const by = new Map(), drop = [];
  root.traverse(o => {
    if (!o.isMesh) return; for (let q = o; q && q !== root; q = q.parent) if (q.userData.live) return;      // 움직이는 것(문·화면)은 그대로
    const k = o.material.uuid + o.castShadow + o.receiveShadow; if (!by.has(k)) by.set(k, []); by.get(k).push(o); drop.push(o);
  });
  const out = [];
  for (const list of by.values()) {
    const gs = list.map(o => { let g = o.geometry.index ? o.geometry.toNonIndexed() : o.geometry.clone(); if (!o.material.map) g.deleteAttribute('uv'); g.applyMatrix4(o.matrixWorld); return g; });
    const m = new T.Mesh(mergeGeometries(gs), list[0].material); m.castShadow = list[0].castShadow; m.receiveShadow = list[0].receiveShadow; out.push(m); gs.forEach(g => g.dispose());
  }
  for (const o of drop) { o.geometry.dispose(); o.removeFromParent(); }
  root.add(...out); return root;
}
export function dispose(root) {                                     // 안 보는 방의 기억 자리를 돌려준다(MATS 의 재질은 같이 쓰므로 남긴다)
  const keep = new Set(MATS.values());
  root.traverse(o => { if (o.geometry) o.geometry.dispose(); const m = o.material; if (m && !keep.has(m)) { if (m.map) m.map.dispose(); m.dispose(); } });
}
