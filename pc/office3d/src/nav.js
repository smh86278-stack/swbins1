/* 3D 방의 길 — plan.js 의 가구 자리 그대로. 좌표는 office.js 와 같은 그림 px(1m = 100px).
   기준(12-28 원문 확인): 칸 = 몸 반지름의 1/3(Recast·Unity AI Navigation), 가구에서 반지름보다 가까우면 못 걷는 곳(rcErodeWalkableArea),
   모서리 자르기 금지, 막힌 목적지는 「닿을 수 있는」 가장 가까운 곳, 길이 없으면 곧장 가지 않는다. 자리마다 다가갈 점을 두고(Unreal Smart Objects) 거기서 앉는다. */
import { plan, far, X0 } from './plan.js';

export const R = 0.18, C = 0.06;
const REAR = new Set(['arcade', 'fridge', 'vending', 'cooler', 'counter', 'shelf', 'printer', 'cabinet', 'weights', 'tv']);     // 앞에 서면 등을 보이는 것
const SEAT_H = { chair: 0.355, stool: 0.36, sofa: 0.39, armchair: 0.39, beanbag: 0.3, bench: 0.36, bed: 0.4, treadmill: 0.166 };

export function makeNav(ra, id) {
  const P = plan(ra, id), W = Math.ceil(P.W / C), H = Math.ceil(P.Z1 / C) + 1, grid = new Uint8Array(W * H);
  const near = P.solids.map(s => s.r != null ? [s.cx - s.r - R, s.cx + s.r + R, s.z - s.r - R, s.z + s.r + R, s] : [s.a - R, s.b + R, s.c - R, s.d + R, s]);
  const open = (x, z, r = R) => x >= X0 + r && x <= P.X1 - r && z >= P.back + r && z <= P.Z1 - r + 0.06 && !near.some(q => x > q[0] && x < q[1] && z > q[2] && z < q[3] && far(q[4], x, z) < r);
  const cx = n => (n % W + 0.5) * C, cz = n => (Math.floor(n / W) + 0.5) * C, cell = (x, z) => { const i = Math.floor(x / C), j = Math.floor(z / C); return i < 0 || j < 0 || i >= W || j >= H ? -1 : j * W + i; };
  for (let n = 0; n < W * H; n++) { const x = cx(n), z = cz(n); if (x >= X0 + R && x <= P.X1 - R && z >= P.back + R && z <= P.Z1 - R + 0.06) grid[n] = 1; }
  for (const [x0, x1, z0, z1, s] of near) for (let j = Math.max(0, Math.floor(z0 / C)); j <= Math.min(H - 1, z1 / C); j++) for (let i = Math.max(0, Math.floor(x0 / C)); i <= Math.min(W - 1, x1 / C); i++) if (far(s, (i + 0.5) * C, (j + 0.5) * C) < R) grid[j * W + i] = 0;
  // 문 앞에서 걸어서 닿는 곳만 2
  let door = -1, bd = 9e9; for (let n = 0; n < W * H; n++) if (grid[n]) { const d = (cx(n) - P.dx) ** 2 + (cz(n) - ra.door[1] / 100) ** 2; if (d < bd) { bd = d; door = n; } }
  const step = (n, f) => { const x = n % W, y = Math.floor(n / W); for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) { if (!dx && !dy) continue; const a = x + dx, b = y + dy; if (a < 0 || b < 0 || a >= W || b >= H) continue; const m = b * W + a; if (!grid[m] || (dx && dy && (!grid[y * W + a] || !grid[b * W + x]))) continue; f(m, dx && dy ? 1.414 : 1); } };
  if (door >= 0) { const q = [door]; grid[door] = 2; while (q.length) step(q.pop(), m => { if (grid[m] === 1) { grid[m] = 2; q.push(m); } }); }
  const free = (x, z) => { const n = cell(x, z); return n >= 0 && grid[n] === 2; };
  const line = (a, b, ok, s = 0.02) => { const n = Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / s); for (let k = 0; k <= n; k++) { const t = n ? k / n : 0; if (!ok(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)) return false; } return true; };
  const clear = (a, b) => line(a, b, free);
  function nearest(x, z, own, cost, reach = 1.4) {                       // 닿을 수 있는 곳 가운데 가장 가까운(다른 가구를 넘지 않는) 칸
    const list = [], j0 = Math.max(0, Math.floor((z - reach) / C)), j1 = Math.min(H - 1, Math.ceil((z + reach) / C)), i0 = Math.max(0, Math.floor((x - reach) / C)), i1 = Math.min(W - 1, Math.ceil((x + reach) / C));
    for (let j = j0; j <= j1; j++) for (let i = i0; i <= i1; i++) { const n = j * W + i; if (grid[n] !== 2) continue; const a = cx(n), b = cz(n), d = Math.hypot(a - x, b - z); if (d <= reach) list.push([d + (cost ? cost((a - x) / (d || 1), (b - z) / (d || 1)) : 0), a, b]); }
    const mine = P.solids.filter(s => s === own || far(s, x, z) <= 0), near = P.solids.filter(s => !mine.includes(s) && far(s, x, z) < reach); list.sort((a, b) => a[0] - b[0]);       // 이미 그 안에 있는 가구는 나가는 길이라 세지 않는다
    const hit = list.find(q => line([x, z], [q[1], q[2]], (a, b) => !near.some(s => far(s, a, b) <= 0))), best = hit && [hit[1], hit[2]];
    return best || (reach < 4 ? nearest(x, z, own, cost, reach * 2) : null);
  }
  const seats = [];
  function seat(it, x, raw) {                                            // 앉을(누울·뛸) 자리 하나 — 다가갈 점까지
    const k = it.kind, wide = k === 'sofa' || k === 'bench', s = { kind: k, own: it.solid, x: wide ? Math.max(it.cx - it.w / 2 + 0.32, Math.min(it.cx + it.w / 2 - 0.32, x)) : it.cx, z: it.z + (k === 'treadmill' ? 0.12 : 0), h: SEAT_H[k] || 0.36, front: it.d / 2, back: k === 'chair' && !it.flip, lie: k === 'bed', run: k === 'treadmill', raw };
    const b = k === 'chair' ? (it.flip ? -1 : 1) : -1, hard = k === 'chair' ? 0.8 : k === 'stool' || k === 'beanbag' ? 0 : 2;      // 등받이를 넘어서 앉지 않는다
    s.via = nearest(s.x, s.z, it.solid, (ux, uz) => (uz * b > 0.45 ? hard : 0) + (k === 'treadmill' && uz < 0.8 ? 2 : 0) + ((k === 'sofa' || k === 'armchair') && Math.abs(ux) > 0.75 ? 0.5 : 0));
    if (s.via) seats.push(s); return s.via ? s : null;
  }
  const px = v => Math.round(v * 1000) / 10, lost = [];
  const pickSeat = (x, z, kinds) => P.items.filter(q => q.seat && (!kinds || kinds.includes(q.kind)) && x > q.cx - q.w / 2 - 0.1 && x < q.cx + q.w / 2 + 0.1 && Math.abs(q.z - z) < 0.8).sort((a, b) => Math.abs(a.z - z) - Math.abs(b.z - z))[0];
  const spots = []; for (const q of ra.spots || []) {
    const x = q[0] / 100, z = q[1] / 100, r = q.slice(); let to = null;
    if (q[2] === 'sit') { const it = pickSeat(x, z); to = it && seat(it, x, q); }
    if (q[2] === 'lie') { const it = P.items.filter(b => b.kind === 'bed').sort((a, b) => Math.abs(a.cx - x) - Math.abs(b.cx - x))[0]; to = it && seat(it, x, q); }
    const inn = !to && P.items.find(b => b.solid && far(b.solid, x, z) <= 0); if (inn && inn.kind === 'treadmill') to = seat(inn, x, q);
    if (to) { r[0] = px(to.x); r[1] = px(to.z); } else { if (q[2] === 'sit' || q[2] === 'lie') { r[2] = ''; lost.push(q); } const f = free(x, z) ? [x, z] : inn ? nearest(x, z, inn.solid, (ux, uz) => uz < 0.5 ? 1 : 0) : nearest(x, z); if (!f) { lost.push(q); continue; } r[0] = px(f[0]); r[1] = px(f[1]); }
    r[3] = null; spots.push(r);
  }
  const desks = (ra.desks || []).map(q => { const it = pickSeat(q[0] / 100, q[1] / 100, ['chair']), s = it && seat(it, it.cx, q); if (!s) { lost.push(q); return q; } return [px(s.x), px(s.z)]; });
  const uses = new Map(); for (const it of P.items) {                    // 사물 쓰는 자리 — 늘 그 앞
    if (!it.solid || !['fridge', 'vending', 'cooler', 'counter', 'arcade', 'printer', 'treadmill', 'shelf'].includes(it.kind)) continue;
    if (it.kind === 'treadmill') { const s = seat(it, it.cx, null); if (s) uses.set(it.p, [px(s.x), px(s.z)]); continue; }
    const s = it.solid, x = it.kind === 'counter' ? it.cx + 0.1 : it.cx, f = nearest(x, s.d + R + 0.03, null, (ux, uz) => uz < -0.3 ? 1 : 0, 0.6); if (f && Math.hypot(f[0] - x, f[1] - s.d) < 0.7) uses.set(it.p, [px(f[0]), px(f[1])]);
  }
  const seatAt = (x, y) => seats.find(s => Math.abs(s.x * 100 - x) < 0.6 && Math.abs(s.z * 100 - y) < 0.6) || null;
  const rear = (x, y) => { const a = x / 100, b = y / 100; return P.items.some(q => REAR.has(q.kind) && q.solid && q.solid.a != null && a > q.solid.a - 0.05 && a < q.solid.b + 0.05 && b > q.solid.d && b - q.solid.d < 0.45); };

  function astar(s, g, crowd) {
    const gs = new Float32Array(W * H).fill(Infinity), from = new Int32Array(W * H).fill(-1), heap = [], hx = n => { const a = Math.abs(n % W - g % W), b = Math.abs(Math.floor(n / W) - Math.floor(g / W)); return Math.max(a, b) + 0.414 * Math.min(a, b); };
    const push = (f, n) => { heap.push([f, n]); let i = heap.length - 1; while (i > 0) { const q = (i - 1) >> 1; if (heap[q][0] <= heap[i][0]) break; [heap[q], heap[i]] = [heap[i], heap[q]]; i = q; } };
    const pop = () => { const top = heap[0], end = heap.pop(); if (heap.length) { heap[0] = end; let i = 0; for (;;) { const l = 2 * i + 1, r = l + 1; let m = i; if (l < heap.length && heap[l][0] < heap[m][0]) m = l; if (r < heap.length && heap[r][0] < heap[m][0]) m = r; if (m === i) break; [heap[m], heap[i]] = [heap[i], heap[m]]; i = m; } } return top; };
    const slow = new Map(); for (const [x, z] of crowd) for (let j = Math.floor((z - 0.36) / C); j <= (z + 0.36) / C; j++) for (let i = Math.floor((x - 0.36) / C); i <= (x + 0.36) / C; i++) if (i >= 0 && j >= 0 && i < W && j < H) slow.set(j * W + i, 5);      // 서 있는 사람은 돌아간다(막지는 않는다 — 좁은 길에서 갇히지 않게)
    const done = new Uint8Array(W * H); gs[s] = 0; push(hx(s), s);
    while (heap.length) { const [, n] = pop(); if (n === g) break; if (done[n]) continue; done[n] = 1; step(n, (m, c) => { if (grid[m] !== 2) return; const v = gs[n] + c * (1 + (slow.get(m) || 0)); if (v < gs[m]) { gs[m] = v; from[m] = n; push(v + hx(m), m); } }); }
    if (from[g] < 0 && s !== g) return null; const out = []; for (let n = g; n !== s; n = from[n]) out.unshift([cx(n), cz(n)]); return out;
  }
  function route(a0, b0, crowd = []) {                                   // [{gx,gy} 걷기 · {slide:[x,y], seat, out} 앉기·일어나기]. 길이 없으면 빈 목록
    const out = [], A = seatAt(...a0), B = seatAt(...b0) || seats.find(s => s.raw && Math.abs(s.raw[0] - b0[0]) < 0.6 && Math.abs(s.raw[1] - b0[1]) < 0.6); if (A && A === B) return out;
    let a = [a0[0] / 100, a0[1] / 100], b = [b0[0] / 100, b0[1] / 100]; const pt = q => ({ gx: q[0] * 100, gy: q[1] * 100 }), men = crowd.map(q => [q[0] / 100, q[1] / 100]);
    if (A) { a = A.via; out.push({ slide: [a[0] * 100, a[1] * 100], seat: A, out: 1 }); } else if (!free(...a)) { a = nearest(...a); if (!a) return []; out.push(pt(a)); }
    if (B) b = B.via; else if (!free(...b)) { b = nearest(...b); if (!b) return []; }
    const hush = men.filter(q => Math.hypot(q[0] - a[0], q[1] - a[1]) > 0.4 && Math.hypot(q[0] - b[0], q[1] - b[1]) > 0.4), see = (p, q) => clear(p, q) && !hush.some(m => { const dx = q[0] - p[0], dz = q[1] - p[1], l = dx * dx + dz * dz || 1, t = Math.max(0, Math.min(1, ((m[0] - p[0]) * dx + (m[1] - p[1]) * dz) / l)); return Math.hypot(p[0] + dx * t - m[0], p[1] + dz * t - m[1]) < 0.34; });
    if (!see(a, b)) {
      const mid = astar(cell(...a), cell(...b), hush); if (!mid) return []; const pts = [a, ...mid.slice(0, -1), b];
      for (let i = 0; i < pts.length - 1;) { let j = pts.length - 1; while (j > i + 1 && !see(pts[i], pts[j])) j--; if (j === i + 1 && j < pts.length - 1) { while (j < pts.length - 1 && j < i + 4 && clear(pts[i], pts[j + 1])) j++; } out.push(pt(pts[j])); i = j; }
    } else out.push(pt(b));
    if (B) out.push({ slide: [B.x * 100, B.z * 100], seat: B });
    return out;
  }
  /* 서로 비키기 — 가까운 사람 반대쪽 옆으로 조금. 밀린 자리도 걸을 수 있는 곳이어야 한다. men = [[x, y, 걷는 중, 앞선 차례]…] */
  function steer(p, to, v, men) {
    const x = p[0] / 100, z = p[1] / 100, dx = to[0] / 100 - x, dz = to[1] / 100 - z, d = Math.hypot(dx, dz) || 1, ux = dx / d, uz = dz / d; let side = 0, k = 1;
    if (d > 0.25) for (const m of men) { const mx = m[0] / 100 - x, mz = m[1] / 100 - z, l = Math.hypot(mx, mz); if (l > 0.5 || l < 0.001) continue; const ahead = (mx * ux + mz * uz) / l; if (ahead < -0.2) continue; const off = mx * -uz + mz * ux; side += (Math.abs(off) < 0.04 ? -1 : -Math.sign(off)) * (0.5 - l) * 2.4; if (ahead > 0.7 && l < 0.34 && m[2] && m[3]) k = 0.35; }      // 바로 앞에 먼저 가는 사람이 있으면 늦춘다
    const w = v / 100 * k, s = Math.max(-0.9, Math.min(0.9, side)), nx = x + (ux - uz * s) * w, nz = z + (uz + ux * s) * w;
    if (s && free(nx, nz)) return [nx * 100, nz * 100, 1];
    return [x * 100 + ux * w * 100, z * 100 + uz * w * 100, 0];
  }
  const snap = (x, y) => { const f = free(x / 100, y / 100) ? null : nearest(x / 100, y / 100); return f ? [f[0] * 100, f[1] * 100] : [x, y]; };
  return { v3: true, snap, plan: P, spots, desks, uses, seats, lost, seatAt, rear, route, steer, clear: (a, b) => clear([a[0] / 100, a[1] / 100], [b[0] / 100, b[1] / 100]), free: (x, y) => free(x / 100, y / 100), open: (x, y, r) => open(x / 100, y / 100, r) };
}
