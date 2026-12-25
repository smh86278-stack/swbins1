/* 작업 폴더 책장(12-25, 작업대) — 폴더 = 칸, 파일 = 책(클수록 두껍고 높게), 바뀐 파일은 앞으로 나와 책갈피가 꽂힌다.
   Office3D.shelf(host, {open(path), tip(file|null, x, y), fail(), dark}) → {set(dirs), dark(on), stop(), at(path)}
   dirs = [{dir, n, files: [{path, size, git}] 중요한 것부터}]. 올려놓은 책이 나올 때만 몇 장 그리고, 가만히 있으면 한 장도 그리지 않는다. */
import { T, box, rbox, plane, group, mat, paint, bake, shade, dispose } from './kit.js';
import { PROPS } from './props.js';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js';
import { CALM, area, person, stage } from './stage.js';

const BLUE = ['#476a86', '#56799a', '#3b5a74'], GOLD = ['#d9a441', '#c8923a', '#e3b560'], TEAL = ['#5f8f8a', '#6fa19a', '#517d78'], PLUM = ['#8a5d86', '#7b4f78', '#9a6c96'], RUST = ['#c0623f', '#b35735', '#cc7350'], SAGE = ['#6f8a4e', '#7f9a5c', '#5f7842'], CREAM = ['#e9e2d4', '#ddd4c2', '#d2c8b4'], GRAY = ['#b9b3a2', '#a59f8e', '#c6c1b2'];
const KIND = [[BLUE, 'php py rb'], [GOLD, 'js jsx mjs cjs ts tsx vue'], [TEAL, 'css scss sass less'], [PLUM, 'sql db sqlite'], [RUST, 'html htm twig tpl xml svg java kt'], [SAGE, 'go rs cs c h cpp ps1 sh bat cmd'], [CREAM, 'md txt rst adoc']];
const colorOf = p => { const n = p.split('/').pop(), e = n.includes('.') ? n.split('.').pop().toLowerCase() : '', c = (KIND.find(k => k[1].split(' ').includes(e)) || [GRAY])[0]; let h = 0; for (const x of n) h = (h * 31 + x.charCodeAt(0)) >>> 0; return c[h % 3]; };
const NEW = new Set(['?', 'A']), BW = 1.72, BH = 0.98, D = 0.46, BOOK = new T.MeshStandardMaterial({ vertexColors: true, roughness: 0.75 });
const tint = (g, c) => { g = g.index ? g.toNonIndexed() : g; const k = new T.Color(c), n = g.attributes.position.count, a = new Float32Array(n * 3); for (let i = 0; i < n; i++) k.toArray(a, i * 3); g.setAttribute('color', new T.BufferAttribute(a, 3)); g.deleteAttribute('uv'); return g; };
const bar = (w, h, d, x, y, z, c) => tint(new T.BoxGeometry(w, h, d).translate(x, y, z), c);
const sizeBook = f => { const s = Math.sqrt(Math.max(0, f.size || 0)); return [Math.min(0.17, 0.05 + s * 0.0007), Math.min(0.68, 0.36 + s * 0.0021)]; };
const short = d => d.length <= 20 ? d : '…' + d.slice(-19);

export function shelf(host, opt) {
  const st = stage(host, 24, 2048, opt.fail), reader = person(st); let dirs = [], room = null, books = [], cols = 0, W = 1, H = 1, hot = null, dark = !!opt.dark, lamp = null;
  const glow = new T.PointLight('#ffb765', 0, 6, 1.4); st.sc.add(glow);
  function bestCols(w, h) { const n = Math.max(1, dirs.length); let best = 1, k0 = 0; for (let c = 1; c <= Math.min(4, n); c++) { const r = Math.ceil(n / c), k = Math.min(w / (c * BW + 2.4), h / (r * BH + 1.1)); if (k > k0 + 1e-6) { k0 = k; best = c; } } return best; }
  function fit(w, h) {
    const c = bestCols(w, h); if (c !== cols) { cols = c; build(); }
    const t = Math.tan(12 * Math.PI / 180), dist = Math.max((W + 2.3) / 2 / t / (w / h), (H + 0.9) / 2 / t) + 0.4; st.cam.position.set(0, H / 2 + dist * 0.2, dist); st.cam.lookAt(0, H / 2 - 0.02, 0);
  }
  function build() {
    if (room) { st.sc.remove(room); dispose(room); } for (const b of books) { st.sc.remove(b); b.geometry.dispose(); } books = []; hot = null; opt.tip(null);
    const g = room = new T.Group(), C = cols, R = Math.max(1, Math.ceil(dirs.length / C)), step = BW; W = C * BW + 0.1; H = R * BH + 0.12; const wood = mat('#a9744a', 0.6), back = mat('#8a5b38', 0.7);
    box(g, W, H, 0.04, back, 0, H / 2 + 0.12, -D / 2); rbox(g, W + 0.12, 0.07, D + 0.1, 0.02, wood, 0, H + 0.13, 0); rbox(g, W + 0.06, 0.12, D + 0.04, 0.02, back, 0, 0.06, 0);
    for (let r = 0; r < R; r++) box(g, W, 0.045, D, wood, 0, 0.14 + r * BH, 0); for (let c = 0; c <= C; c++) box(g, 0.05, H, D, wood, -W / 2 + 0.05 + c * step, H / 2 + 0.12, 0);
    dirs.forEach((d, i) => {
      const x0 = -W / 2 + 0.09 + (i % C) * step, y = 0.165 + (R - 1 - Math.floor(i / C)) * BH, take = []; let used = 0;
      for (const f of d.files) { const s = sizeBook(f); if (used + s[0] > BW - 0.12) break; used += s[0] + 0.006; take.push([f, s]); }                    // 중요한 것부터 담고, 꽂을 땐 이름 순
      take.sort((a, b) => a[0].path < b[0].path ? -1 : 1); let x = x0;
      for (const [f, [w, h]] of take) {
        const c = colorOf(f.path), l = shade(c, 1.6), gs = [tint(new RoundedBoxGeometry(w, h, 0.32, 2, 0.012).translate(0, h / 2, 0), c), bar(w * 0.7, 0.012, 0.004, 0, h * 0.8, 0.161, l), bar(w * 0.7, 0.012, 0.004, 0, h * 0.18, 0.161, l)];
        if (f.git) { const q = NEW.has(f.git) ? '#3f9a60' : '#d8402f'; gs.push(bar(0.035, 0.2, 0.006, 0, h - 0.1, 0.166, q), bar(0.035, 0.05, 0.12, 0, h + 0.02, 0.1, q)); }
        const m = new T.Mesh(mergeGeometries(gs), BOOK); gs.forEach(q => q.dispose()); m.castShadow = m.receiveShadow = true; m.userData = { f, z: f.git ? 0.17 : 0.02 }; m.position.set(x + w / 2, y, m.userData.z); m.geometry.computeBoundingBox(); st.sc.add(m); books.push(m); x += w + 0.006;
      }
      const t = paint(460, 72, (q, w, h) => { q.fillStyle = '#f6efdf'; q.fillRect(0, 0, w, h); q.fillStyle = '#3a2a1c'; q.textAlign = 'center'; const s = short(d.dir) + '  ' + d.n; let px = 44; do { q.font = '700 ' + px + 'px "Malgun Gothic",sans-serif'; px -= 2; } while (q.measureText(s).width > w - 24 && px > 20); q.fillText(s, w / 2, 51); });
      plane(g, 1.02, 0.16, new T.MeshStandardMaterial({ map: t, roughness: 0.9 }), x0 + BW / 2 - 0.09, y - 0.045, D / 2 + 0.215);
    });
    const fl = plane(g, W + 1.6, 2.1, mat('#d9c4a0', 0.9), 0, 0, 0.75); fl.rotation.x = -Math.PI / 2;
    lamp = group(g, -W / 2 - 0.42, 0, 0.35); lamp.scale.setScalar(1.4); PROPS.lamp[1](lamp); const pl = group(g, W / 2 + 0.5, 0, 0); pl.scale.setScalar(1.35); PROPS.plant[1](pl, 0.5, 0.42, 1); bake(g); st.sc.add(g);
    glow.position.set(-W / 2 - 0.42, 1.4, 0.9); reader.position.set(W / 2 + 0.1, 0, 1); reader.scale.set(1.1, 1.1, 1); area(st, Math.max(W, H) * 0.62 + 0.9, -3.5, 5.5, 6, [0, H / 2 - 0.3, 0]); st.draw(true);
  }
  reader.pose('shiba', ['room-read', 'room-sit']);
  // 올려놓은 책이 앞으로 — 움직이는 동안만 이어서 그린다
  st.frame = () => { let go = false; for (const b of books) { const z = b.userData.z + (b === hot ? 0.12 : 0), d = z - b.position.z; if (Math.abs(d) < 0.003 || CALM) b.position.z = z; else { b.position.z += d * 0.35; go = true; } } if (go) requestAnimationFrame(() => st.draw(true)); };
  const ray = new T.Raycaster(), at = new T.Vector2(), el = st.gl.domElement;
  const pick = e => { const r = el.getBoundingClientRect(); at.set((e.clientX - r.left) / r.width * 2 - 1, 1 - (e.clientY - r.top) / r.height * 2); ray.setFromCamera(at, st.cam); const h = ray.intersectObjects(books, false)[0]; return h ? h.object : null; };
  const over = e => { const b = pick(e); el.style.cursor = b ? 'pointer' : ''; opt.tip(b && b.userData.f, e.clientX, e.clientY); if (b !== hot) { hot = b; st.draw(true); } }, out = () => { opt.tip(null); if (hot) { hot = null; st.draw(true); } }, hit = e => { const b = pick(e); if (b) { opt.tip(null); opt.open(b.userData.f.path); } };
  el.addEventListener('pointermove', over); el.addEventListener('pointerleave', out); el.addEventListener('click', hit);
  const night = v => { dark = v; glow.intensity = v ? 5 : 0; st.dark(v); }; night(dark);
  return {
    st, set(list) { dirs = list.filter(d => d.files.length); cols = 0; if (host.clientWidth && host.clientHeight) { fit(host.clientWidth, host.clientHeight); st.cam.updateProjectionMatrix(); st.draw(true); } if (!st.fit) st.size(fit); }, dark: night,
    at(path) { const b = books.find(q => q.userData.f.path === path); if (!b) return null; st.sc.updateMatrixWorld(); st.cam.updateMatrixWorld(); const v = b.geometry.boundingBox.getCenter(new T.Vector3()).applyMatrix4(b.matrixWorld).project(st.cam), r = el.getBoundingClientRect(); return [r.left + (v.x + 1) / 2 * r.width, r.top + (1 - v.y) / 2 * r.height]; },
    stop() { opt.tip(null); st.stop(); },
  };
}
