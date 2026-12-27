/* 모니터 화면(12-28) — 일하는 자리만 켜지고 하는 일에 따라 바뀐다. 빈 자리는 꺼짐.
   긴 그림 한 장을 조금씩 밀어 올리기만 하므로(그림을 다시 그리거나 올리지 않음) 여러 대가 켜져도 부담이 없다. */
import { T, paint, seed } from './kit.js';

const W = 256, H = 160, LONG = 640, LINE = 16;
const LONGS = [
  (g, r) => {                                                          // 코드
    g.fillStyle = '#1f2733'; g.fillRect(0, 0, W, LONG); g.fillStyle = '#283242'; g.fillRect(0, 0, 40, LONG);
    let ind = 0; for (let y = 6; y < LONG - 4; y += LINE) { g.fillStyle = '#4d5a6d'; g.fillRect(22, y, 10, 5); if (r() < 0.14) continue; ind = Math.max(0, Math.min(3, ind + (r() < 0.3 ? 1 : r() < 0.4 ? -1 : 0))); let x = 50 + ind * 14; for (let k = 0; k < 2 + r() * 3; k++) { const l = 14 + r() * 42; if (x + l > W - 8) break; g.fillStyle = ['#7fc7d9', '#e5b567', '#b4d273', '#e87d8a', '#c9d3df'][Math.floor(r() * 5)]; g.fillRect(x, y, l, 6); x += l + 7; } }
  },
  (g, r) => {                                                          // 돌아가는 기록
    g.fillStyle = '#10151b'; g.fillRect(0, 0, W, LONG);
    for (let y = 6; y < LONG - 4; y += LINE) { const c = r(); g.fillStyle = '#5b6773'; g.fillRect(10, y, 34, 5); g.fillStyle = c < 0.68 ? '#7ed08a' : c < 0.9 ? '#cfd8df' : '#e5b567'; g.fillRect(52, y, 12, 5); g.fillStyle = '#aeb9c4'; g.fillRect(72, y, 40 + r() * 130, 5); }
  },
  (g, r) => {                                                          // 문서
    g.fillStyle = '#d9d4c8'; g.fillRect(0, 0, W, LONG); g.fillStyle = '#fdfbf5'; g.fillRect(34, 0, W - 68, LONG);
    for (let y = 6, k = 0; y < LONG - 4; y += LINE, k++) { if (k % 9 === 0) { g.fillStyle = '#c96a45'; g.fillRect(50, y, 80, 9); } else if (k % 9 !== 8) { g.fillStyle = '#a59d8d'; g.fillRect(50, y, k % 9 === 7 ? 60 : 130 + r() * 24, 5); } }
  },
  (g, r) => {                                                          // 표
    g.fillStyle = '#fbfcfb'; g.fillRect(0, 0, W, LONG);
    for (let y = 0, k = 0; y < LONG; y += LINE, k++) { if (k % 2) { g.fillStyle = '#eef4f0'; g.fillRect(0, y, W, LINE); } for (let x = 0; x < 5; x++) { const v = r(); g.fillStyle = x === 4 ? (v < 0.75 ? '#5fa777' : '#e0a24a') : '#8d9a94'; g.fillRect(8 + x * 50, y + 5, x === 4 ? 30 : 14 + v * 24, 6); } } g.fillStyle = '#d5ded8'; for (let x = 1; x < 5; x++) g.fillRect(x * 50, 0, 1, LONG);
  },
];
const word = (bg, fg, sign, line) => () => paint(W, H, g => { g.fillStyle = bg; g.fillRect(0, 0, W, H); g.fillStyle = '#ffffff'; g.beginPath(); g.roundRect(38, 26, W - 76, H - 52, 12); g.fill(); g.fillStyle = fg; g.textAlign = 'center'; g.font = '700 58px sans-serif'; g.fillText(sign, W / 2, 92); g.font = '700 17px sans-serif'; g.fillText(line, W / 2, 118); });
const STILL = {
  off: () => paint(W, H, g => { const s = g.createLinearGradient(0, 0, W, H); s.addColorStop(0, '#2a3037'); s.addColorStop(0.45, '#15191e'); s.addColorStop(1, '#0f1216'); g.fillStyle = s; g.fillRect(0, 0, W, H); }),
  wait: word('#e9b44c', '#b06a12', '?', '답을 기다려요'), done: word('#6fae84', '#3f8458', '✓', '끝났어요'), bad: word('#cf6a5c', '#b0402f', '!', '오류가 났어요'),
};
const made = {}, base = k => made[k] ||= typeof k === 'number' ? (() => { const t = paint(W, LONG, g => LONGS[k](g, seed(k + 3))); t.wrapT = T.RepeatWrapping; t.repeat.set(1, H / LONG); t.anisotropy = 4; return t; })() : STILL[k]();

export const screenMat = () => new T.MeshBasicMaterial({ map: base('off'), toneMapped: false });
/* 화면 하나를 상태에 맞게 — state: off·work·wait·done·bad, t: 초, i: 몇 번째 책상 */
export function setScreen(mesh, state, t, i = 0) {
  const u = mesh.userData, m = mesh.material, k = state === 'work' ? Math.floor(t / 24 + i * 1.7) % LONGS.length : state;
  if (u.k !== k) { u.k = k; if (typeof k === 'number') { u.long ||= {}; m.map = u.long[k] ||= base(k).clone(); } else m.map = base(k); m.color.setScalar(state === 'off' ? 1 : 0.94); }
  if (typeof k === 'number') { const row = Math.floor(t * [1.6, 3.2, 0.9, 1.2][k] + i * 7); m.map.offset.y = 1 - H / LONG - (row * LINE % LONG) / LONG; }
}
/* 방의 화면 모두 — 그 책상 의자에 앉은 사람을 보고 고른다 */
export function setScreens(room, people, t) {
  for (const s of room.screens) {
    const p = people.find(q => q.el && !q.path.length && Math.abs(q.gx / 100 - s.x) < 0.3 && q.gy / 100 > s.z && q.gy / 100 - s.z < 1);
    setScreen(s.mesh, !p ? 'off' : p.event === 'congrats' ? 'done' : p.event === 'sad' ? 'bad' : !p.key ? 'off' : p.status === 'ask' || p.status === 'confirm' ? 'wait' : 'work', t, s.i);
  }
}
