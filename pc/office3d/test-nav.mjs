/* 길찾기 시험 — 모든 방에서 자리·사물·엘리베이터 사이를 오가며 3D 가구 속을 지나는 길이 하나도 없는지 잰다. npm test */
import fs from 'node:fs'; import path from 'node:path'; import { fileURLToPath, pathToFileURL } from 'node:url'; import { build } from 'esbuild'; import os from 'node:os';
const here = path.dirname(fileURLToPath(import.meta.url)), out = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'dnc-nav-')), 'nav.mjs');
await build({ stdin: { contents: "export { makeNav, R } from './nav.js'; export { far } from './plan.js';", resolveDir: path.join(here, 'src') }, bundle: true, format: 'esm', outfile: out, logLevel: 'error' });
const { makeNav, R, far } = await import(pathToFileURL(out)), rooms = JSON.parse(fs.readFileSync(path.join(here, '../emotes/rooms/rooms.json'), 'utf8'));
let seed = 7, bad = 0; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647, tot = { trips: 0, hit: 0, none: 0 };
for (const [id, ra] of Object.entries(rooms)) {
  if (!ra.rpg) continue; const t0 = performance.now(), nav = makeNav(ra, id), ms = performance.now() - t0, S = nav.plan.solids; let hit = 0, none = 0, trips = 0, min = 9, worst = 0; const by = {}, notes = [];
  const all = [...nav.spots, ...nav.desks, ...nav.uses.values(), ra.door], wantUse = (ra.props || []).filter(p => ['fridge', 'vending', 'cooler', 'counter', 'arcade', 'printer', 'treadmill', 'shelf'].includes(p.kind) && p.h).length;
  if (nav.lost.length) notes.push('못 쓰는 자리 ' + JSON.stringify(nav.lost)); if (nav.uses.size < wantUse) notes.push(`못 쓰는 사물 ${wantUse - nav.uses.size}`);
  for (const s of nav.seats) { const n = 20; for (let k = 0; k <= n; k++) { const x = s.x + (s.via[0] - s.x) * k / n, z = s.z + (s.via[1] - s.z) * k / n; if (S.some(q => q !== s.own && far(q, x, z) <= 0)) { notes.push('앉다가 다른 가구를 지남 ' + s.kind + s.x); break; } } }
  for (const q of [...nav.spots.filter(q => !nav.seatAt(q[0], q[1])), ...[...nav.uses.values()].filter(q => !nav.seatAt(...q))]) if (!nav.free(q[0], q[1])) notes.push('막힌 자리 ' + q);
  const N = all.length, pairs = []; for (let i = 0; i < N; i++) for (let j = 0; j < N; j++) if (i !== j) pairs.push([i, j]); while (pairs.length > 500) pairs.splice(Math.floor(rnd() * pairs.length), 1);
  for (const [i, j] of pairs) {
    const men = rnd() < 0.5 ? [] : Array.from({ length: 4 }, () => all[Math.floor(rnd() * N)]).filter(q => !nav.seatAt(q[0], q[1])), t1 = performance.now(), L = nav.route([all[i][0], all[i][1]], [all[j][0], all[j][1]], men); worst = Math.max(worst, performance.now() - t1); trips++; if (!L.length && Math.hypot(all[i][0] - all[j][0], all[i][1] - all[j][1]) > 8) { none++; continue; }
    let p = [all[i][0], all[i][1]], h = 0; for (const s of L) { const q = s.slide || [s.gx, s.gy]; if (!s.slide) { const d = Math.hypot(q[0] - p[0], q[1] - p[1]), n = Math.ceil(d / 2); for (let k = 0; k <= n; k++) { const x = (p[0] + (q[0] - p[0]) * (n ? k / n : 0)) / 100, z = (p[1] + (q[1] - p[1]) * (n ? k / n : 0)) / 100; for (const s2 of S) { const f = far(s2, x, z); min = Math.min(min, f); if (f <= 0.05) { h = 1; by[s2.wall ? 'wall' : s2.it.kind] = 1; } } } } p = q; } hit += h;
  }
  tot.trips += trips; tot.hit += hit; tot.none += none; if (hit || none || notes.length) bad = 1;
  console.log(id.padEnd(8), `뚫은 길 ${hit}/${trips} · 길 없음 ${none} · 가구와 가장 가까울 때 ${min.toFixed(2)}m(몸 ${R}) · 준비 ${ms.toFixed(0)}ms · 길 하나 최대 ${worst.toFixed(1)}ms`, Object.keys(by).join(), notes.join(' / '));
}
console.log('합계 뚫은 길', tot.hit, '/', tot.trips, '· 길 없음', tot.none); process.exit(bad);
