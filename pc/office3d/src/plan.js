/* 가구 자리 — rooms.json 한 방을 읽어 「무엇이 어디에 얼마만 하게 놓이는가」를 셈한다. 1 = 그림 100px.
   입체로 세우기(room.js)와 길찾기(nav.js)가 이 하나를 같이 쓴다 — 따로 셈하던 때는 인물이 가구 속을 지나다녔다(12-28 재 보니 길의 48%). */
import { PROPS } from './props.js';

export const BACK = 1.62, X0 = 0.22, GAP = [5.38, 6.78];              // 뒷벽 · 왼벽 · 구역 칸막이가 비는 곳(지나다니는 문)
const FREE = ['plant', 'lamp', 'tree', 'bench', 'sofa', 'bed', 'treadmill', 'bike', 'press', 'flowers', 'fountain', 'mic'];   // 뒷벽 가까이 있어도 벽에 붙이지 않는 것
const ROUND = { round: 0, fountain: 0.04, plant: 0.22, lamp: 0.2, stool: 0.17, ball: 0.26, mic: 0.14, tree: 0.3, beanbag: 0.36 };   // 둥근 것의 반지름(round·fountain 은 너비의 반 + 이만큼)
const WIDE = { chair: 0.4, cooler: 0.36, speaker: 0.46, bike: 0.46 };       // 그림 너비와 다르게 세우는 것
const OVER = new Set(['mat', 'tv']);                                  // 밟고 지나가거나 벽에 걸린 것

export function plan(ra, id) {
  const W = ra.aw / 100, X1 = W - 0.22, Z1 = ra.ah / 100 - 0.2, back = BACK, out = id === 'garden', dx = ra.door[0] / 100;
  const zones = ra.zones ? Object.entries(ra.zones).map(([z, r]) => [z, Math.max(X0, r[0] / 100), Math.min(X1, r[2] / 100)]) : [[id, X0, X1]];
  const tables = (ra.props || []).filter(p => p.kind === 'table').map(p => [p.x, p.x + p.w, p.y + p.h / 2]), n = {}, items = [], solids = [];
  for (const p of ra.props || []) {
    const P = PROPS[p.kind]; if (!P) continue; const i = n[p.kind] = (n[p.kind] || 0) + 1, w = p.w / 100, cx = (p.x + p.w / 2) / 100; let d = P[0];
    if (p.kind === 'table') d = Math.max(0.5, p.h / 100 * 0.78);
    const wall = p.y < 150 && !FREE.includes(p.kind), side = p.kind === 'shelf' && p.h > p.w * 1.6; if (side) d = p.h / 100 - 0.75;
    let z = p.kind === 'tv' ? back + 0.03 : wall ? back + 0.03 + d / 2 : (p.y + p.h) / 100 - d / 2; if (p.kind === 'weights') z = back + 0.35;
    z = Math.max(back + d / 2 + 0.02, Math.min(Z1 - d / 2, z));
    const flip = p.kind === 'chair' && tables.some(t => cx * 100 > t[0] - 20 && cx * 100 < t[1] + 20 && p.y + p.h / 2 < t[2]), zone = id === 'work' ? (zones.find(q => cx >= q[1] && cx < q[2]) || [id])[0] : id;
    const it = { p, kind: p.kind, i: i - 1, cx, z, w, d, flip, zone, seat: !!P[2] }; items.push(it);
    if (OVER.has(p.kind)) continue;
    if (p.kind in ROUND) it.solid = { it, cx, z, r: p.kind === 'round' || p.kind === 'fountain' ? w / 2 + ROUND[p.kind] : ROUND[p.kind] };
    else { const hw = side ? 0.16 : (WIDE[p.kind] || w) / 2, hd = side ? (d + 0.7) / 2 : d / 2; it.solid = { it, a: cx - hw, b: cx + hw, c: z - hd, d: z + hd }; }
    solids.push(it.solid);
  }
  for (const it of items) if (it.kind === 'stool') for (const r of items) if (r.kind === 'round') {       // 둥근 탁자 속에 박힌 의자는 밖으로
    const x = it.cx - r.cx, z = it.z - r.z, l = Math.hypot(x, z) || 1, want = r.w / 2 + 0.12; if (l < want) { it.cx = it.solid.cx = r.cx + x / l * want; it.z = it.solid.z = r.z + z / l * want; }
  }
  for (let k = 1; k < zones.length; k++) for (const [c, d] of [[back, GAP[0]], [GAP[1], Z1]]) solids.push({ wall: 1, a: zones[k][1] - 0.055, b: zones[k][1] + 0.055, c, d });   // 유리 칸막이
  return { id, W, X1, Z1, back, out, dx, zones, items, solids };
}
/* 점에서 가구까지 거리 — 안이면 0 */
export const far = (s, x, z) => s.r != null ? Math.max(0, Math.hypot(x - s.cx, z - s.z) - s.r) : Math.hypot(Math.max(s.a - x, 0, x - s.b), Math.max(s.c - z, 0, z - s.d));
