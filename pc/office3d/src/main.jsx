/* D&C 사무실 3D 화면(12-23) — React + three.js. 누가 무엇을 하는지는 office.js 가 정하고(걷기·일·쉬기 그대로), 여기는 그것을 입체 방에 그리기만 한다.
   window.Office3D.mount(host, sim) → {tick(), floor(), stop(), look(p)}
   sim = {floor(): {i, room, ra, fl}, people(): [p…], select(p), open(p), names(): bool, hour(): 0~23, fail(), mini, lite}
   mini = D&C 홈의 작은 업무방 — 누르기·끌기·휠을 받지 않고(홈 스크롤 그대로), 카메라가 일하는 사람 쪽을 비추고, 덜 자주 그린다
   lite = 폰 — 그림자·그림 기억을 줄이고, 두 손가락으로 가까이·멀리, 세로 화면에선 좁은 방도 밀어 본다
   PC 부담 — 움직인 것이 있을 때만 그린다(frameloop demand). 그림자는 방을 세울 때 한 번, 인물 그림자는 발밑 동그라미. */
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import { T, dispose } from './kit.js';
import { buildRoom } from './room.js';
import { real, loadReal } from './real.js';
import { shelf } from './shelf.js';
import { desk } from './desk.js';
import { makeNav } from './nav.js';
import { setScreens } from './screens.js';

const CALM = matchMedia('(prefers-reduced-motion: reduce)').matches;
const TALL = new Set(['bob', 'bun', 'glasses', 'hoodie', 'chief', 'sales', 'design', 'fixer']), SMALL = { penguin: 0.9, otter: 0.94, shiba: 0.94, koala: 0.96, cat: 0.94, tanuki: 0.96, rabbit: 0.94 };
const PITCH = 0.72, clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const stat = { drawn: 0, built: 0, gl: null, camera: null, cam() { return this.camera ? this.camera.position.toArray().map(v => +v.toFixed(2)) : []; }, info() { const i = this.gl && this.gl.info; return i ? { 그리기: i.render.calls, 삼각형: i.render.triangles, 그림: i.memory.textures, 모양: i.memory.geometries } : {}; } };
window.__of3 = stat;

/* 인물 그림 — 최근에 쓴 200장만 그래픽 기억에 둔다 */
const TEX = new Map(); let TEX_MAX = 200;
function spriteTex(im) {
  let t = TEX.get(im.src); if (t) { TEX.delete(im.src); TEX.set(im.src, t); return t; }
  t = new T.Texture(im); t.colorSpace = T.SRGBColorSpace; t.anisotropy = 4; t.needsUpdate = true; TEX.set(im.src, t);
  if (TEX.size > TEX_MAX) { const [k, o] = TEX.entries().next().value; TEX.delete(k); o.dispose(); }
  return t;
}
const blob = (() => { let t; return () => { if (t) return t; const c = document.createElement('canvas'); c.width = c.height = 64; const g = c.getContext('2d'), s = g.createRadialGradient(32, 32, 4, 32, 32, 31); s.addColorStop(0, 'rgba(0,0,0,.55)'); s.addColorStop(0.55, 'rgba(0,0,0,.3)'); s.addColorStop(1, 'rgba(0,0,0,0)'); g.fillStyle = s; g.fillRect(0, 0, 64, 64); return t = new T.CanvasTexture(c); }; })();
const QUAD = new T.PlaneGeometry(1, 1).translate(0, 0.5, 0), HIT = new T.PlaneGeometry(0.62, 0.95).translate(0, 0.5, 0.01), FLAT = new T.PlaneGeometry(1, 1).rotateX(-Math.PI / 2);

/* 몸짓 — office.js 가 정한 이름(data-s)을 작은 움직임으로. [위아래, 기울기, 세로 늘임] · 제자리 몸짓은 1초에 8칸만 그린다 */
function motion(s, t, walk, dash, foot) {
  if (CALM) return [0, 0, 1];
  if (walk) { const f = Math.abs(Math.sin(foot * Math.PI * 2)); return [f * (dash ? 0.05 : 0.022), 0, 1]; }
  const w = Math.sin(t * 6), u = Math.sin(t * 2);
  switch (s) {
    case 'type': return [0, 0, 1 - 0.012 * (Math.sin(t * 9) > 0)]; case 'ask': case 'jump': return [Math.abs(Math.sin(t * 4)) * 0.1, 0, 1]; case 'nod': return [0, u * 0.05, 1];
    case 'play': case 'wiggle': case 'wave': return [0, w * 0.07, 1]; case 'sway': case 'lean': case 'read': case 'sip': return [0, u * 0.05, 1]; case 'stretch': return [0, 0, 1 + 0.07 * Math.max(0, u)];
    case 'squat': return [0, 0, 0.93 + 0.07 * Math.abs(w)]; case 'mash': return [0, Math.sin(t * 25) * 0.02, 1]; case 'chat': return [0, 0, 1 + 0.02 * w]; case 'trip': return [0, -0.5, 1]; case 'spin': return [0, w * 0.12, 1]; default: return [0, 0, 1];
  }
}
/* 인물이 선 자리 [x, 높이, z, 가림 기준을 앞으로 얼마] — 앉는 중이면 옆에 선 자리에서 의자까지 이어서 */
function place(p, sim, tall) {
  const x = p.gx / 100, z = p.gy / 100, s = sim.seat(p); if (!s) return [x, 0, z, 0.1, 0];
  const k = p.sitK != null ? p.sitK : 1, t = s.lie ? [0.4, 0.25, 0.6] : s.run ? [s.h, 0, 0] : s.back ? [s.h - (tall ? 0.09 : 0.13), -0.02, 0] : tall ? [Math.max(0, s.h - 0.42), s.front - 0.05, 0.1] : [s.h - 0.02, 0.05, 0];      // 사람 그림은 다리까지, 동물은 앉은 몸만 있어 놓는 높이가 다르다
  return [x, t[0] * k, z + t[1] * k, 0.1 + (t[2] - 0.1) * k, k];
}
/* 납작한 그림을 뒤로 기울여 세우면 윗부분이 뒤 가구에 박힌다 — 보이는 자리는 그대로 두고, 앞뒤 가림만 「발밑에 곧게 선 판」으로 셈한다 */
function upright(m) {
  m.userData = { o: { value: new T.Vector3() }, n: { value: new T.Vector3(0, 0, 1) } };
  m.onBeforeCompile = s => { s.uniforms.uO = m.userData.o; s.uniforms.uN = m.userData.n; s.vertexShader = 'uniform vec3 uO; uniform vec3 uN;\n' + s.vertexShader.replace('#include <project_vertex>', '#include <project_vertex>\n vec3 wd = (modelMatrix * vec4(transformed, 1.0)).xyz - cameraPosition; vec4 wq = projectionMatrix * viewMatrix * vec4(cameraPosition + wd * (dot(uO - cameraPosition, uN) / dot(wd, uN)), 1.0); gl_Position.z = wq.z / wq.w * gl_Position.w;'); };
  return m;
}

function Person({ p, sim, room, layer }) {
  const last = useRef(null), g = useRef(), body = useRef(), halo = useRef(), tag = useMemo(() => {
    const d = document.createElement('div'), n = document.createElement('b'), f = document.createElement('i'), b = document.createElement('img'); d.className = 'of3-tag'; n.textContent = p.c.name; b.alt = ''; d.append(b, f, n); return { d, n, f, b, k: '' };
  }, [p]);
  useEffect(() => { layer.append(tag.d); return () => tag.d.remove(); }, [tag, layer]);
  const m = useMemo(() => upright(new T.MeshBasicMaterial({ transparent: true, alphaTest: 0.32, toneMapped: false, side: T.DoubleSide })), []), sh = useMemo(() => new T.MeshBasicMaterial({ map: blob(), transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2 }), []);
  useEffect(() => () => { m.dispose(); sh.dispose(); }, [m, sh]);
  const base = p.c.base || p.c.id, size = TALL.has(base) ? 1.22 : 0.95 * (SMALL[base] || 1), v = useMemo(() => new T.Vector3(), []);
  useFrame(({ camera, size: vp }) => {
    const o = g.current; if (!o || !p.el) return; if (p.tex && p.tex.naturalWidth) last.current = p.tex; const im = last.current;      // 못 받은 그림이면 앞 그림 그대로(깜빡 사라지지 않게)
    const ride = p.el.classList.contains('ride');
    const ok = !!(im && im.naturalWidth) && !ride; o.visible = ok; if (!ok) { if (tag.k !== 'x') { tag.d.style.display = 'none'; tag.k = 'x'; } return; }
    const t = spriteTex(im); if (m.map !== t) { const first = !m.map; m.map = t; if (first) m.needsUpdate = true; }
    m.color.setScalar(room.dark ? 0.86 : sim.hour() >= 19 || sim.hour() < 6 ? 0.88 : 1);
    const tall = TALL.has(base), [x, y, z, fwd, sit] = place(p, sim, tall), cl = p.el.classList, now = performance.now() / 1000 + p.i * 0.7, st = sit ? sim.seat(p) : null, run = !!(st && st.run), lie = !!(st && st.lie), seat = sit > 0.5;
    const [up, roll, sy] = motion(p.el.dataset.s, now, cl.contains('walk') || run, cl.contains('dash') || run, run ? now * 1.7 : (p.dist || 0) / (tall ? 105 : 70) + p.i * 0.13);
    o.position.set(x, 0, z); const { o: uo, n: un } = m.userData; un.value.set(camera.position.x - x, 0, camera.position.z - z).normalize(); uo.value.set(x, 0, z).addScaledVector(un.value, fwd);
    const yaw = Math.atan2(camera.position.x - x, camera.position.z - z) * 0.85; body.current.rotation.set(-0.3, yaw, roll, 'YXZ'); body.current.position.y = y + up; body.current.scale.set(size * (cl.contains('flip') ? -1 : 1), size * sy, 1);
    halo.current.visible = !seat || run; halo.current.position.y = run ? y + 0.012 : 0.02; halo.current.scale.set(size * 0.62, 1, size * 0.34); const sel = cl.contains('sel'); sh.color.set(sel ? '#ffb020' : '#ffffff'); sh.opacity = up > 0.05 ? 0.6 : 1;
    // 이름·말풍선 — 글자는 화면 위에 따로(또렷하게)
    v.set(x, y + size * (lie ? 0.6 : p.bp === 'type' && tall ? 0.72 : seat ? 0.92 : 1), z).project(camera); const show = sim.names() || sel, bub = p.bub && !p.crowd && p.bub.classList.contains('on') ? p.bub.src : '', fx = p.fx ? p.fx.textContent : '', px = Math.round((v.x + 1) / 2 * vp.width), py = Math.round((1 - v.y) / 2 * vp.height);
    v.set(x, y, z).project(camera); const face = bub ? Math.max(14, Math.min(30, Math.round(((1 - v.y) / 2 * vp.height - py) * (seat ? 0.5 : 0.42)))) : 0;      // 12-31 얼굴 말풍선은 몸 크기에 맞춰(좁은 화면에서 몸보다 크던 것)
    const k = [px, py, face, show, bub.length, bub.slice(-24), fx, sel].join('|'); if (k === tag.k) return; tag.k = k; tag.d.style.display = show || bub || fx ? '' : 'none'; tag.d.style.transform = 'translate(' + px + 'px,' + py + 'px)'; tag.n.style.display = show ? '' : 'none'; tag.n.classList.toggle('sel', sel); tag.f.textContent = bub ? '' : fx; tag.b.style.display = bub ? '' : 'none'; if (bub) tag.b.style.width = tag.b.style.height = face + 'px'; if (bub && tag.b.src !== bub) tag.b.src = bub;
  });
  const over = on => () => { document.body.style.cursor = on ? 'pointer' : ''; layer.parentNode.title = on ? p.el.title || p.c.name : ''; };
  return <group ref={g} visible={false}>
    <group ref={body}><mesh geometry={QUAD} material={m} />{!sim.mini && <mesh geometry={HIT} visible={false} onClick={e => { if (e.delta > 5) return; e.stopPropagation(); sim.select(p); }} onDoubleClick={e => { e.stopPropagation(); sim.open(p); }} onPointerOver={over(1)} onPointerOut={over(0)} />}</group>
    <mesh ref={halo} geometry={FLAT} material={sh} position={[0, 0.02, 0]} renderOrder={-1} />
  </group>;
}

const more = (sim, ctl, inv) => { if (sim.mini) ctl.current.more = true; else inv(); };      // 작은 업무방은 바로 다시 그리지 않고 다음 tick(1초 16장)에

/* 카메라 — 끌면 넓은 층은 옆으로·좁은 방은 돌려 보기, 오른쪽 끌기는 늘 돌려 보기, 휠은 가까이·멀리 */
function Rig({ room, sim, ctl }) {
  const { camera, gl, size, invalidate } = useThree(), s = useRef({ yaw: 0, zoom: 1, x: room.W / 2, tx: room.W / 2, ty: 0, tz: 1, look: null }).current;
  const wide = room.W > 14 || (sim.lite && size.width < size.height * 1.5);
  useEffect(() => { s.x = s.tx = room.W > 14 ? room.W * 0.72 : room.W / 2; s.yaw = s.ty = 0; s.zoom = s.tz = 1; invalidate(); }, [room, wide]);
  useEffect(() => {
    if (sim.mini) return; const el = gl.domElement, fingers = new Map(); let d = null, pinch = null; el.style.touchAction = 'none';
    const gap = () => { const [a, b] = [...fingers.values()]; return Math.hypot(a[0] - b[0], a[1] - b[1]) || 1; };
    const down = e => { if (e.pointerType === 'touch') { fingers.set(e.pointerId, [e.clientX, e.clientY]); if (fingers.size === 2) { pinch = { g: gap(), z: s.tz }; d = null; return; } if (fingers.size > 2) return; } d = { x: e.clientX, y: e.clientY, tx: s.tx, ty: s.ty, rot: e.button === 2 || !wide, id: e.pointerId }; };
    const move = e => { if (fingers.has(e.pointerId)) fingers.set(e.pointerId, [e.clientX, e.clientY]); if (pinch) { if (fingers.size === 2) { s.tz = clamp(pinch.z * gap() / pinch.g, 0.8, 2.6); invalidate(); } return; } if (!d) return; const dx = e.clientX - d.x; if (Math.abs(dx) > 4 && !d.on) { d.on = true; s.look = null; el.setPointerCapture(d.id); el.style.cursor = 'grabbing'; } if (!d.on) return; if (d.rot) s.ty = clamp(d.ty - dx * 0.004, -0.62, 0.62); else s.tx = d.tx - dx * s.dist * 0.00078; invalidate(); };
    const up = e => { fingers.delete(e.pointerId); if (!fingers.size) pinch = null; d = null; el.style.cursor = ''; }, wheel = e => { e.preventDefault(); e.stopPropagation(); s.tz = clamp(s.tz * Math.exp(-e.deltaY * 0.0011), 0.8, 2.6); if (wide && Math.abs(e.deltaX) > Math.abs(e.deltaY)) s.tx += e.deltaX * 0.01; invalidate(); }, menu = e => e.preventDefault();
    el.addEventListener('pointerdown', down); window.addEventListener('pointermove', move); window.addEventListener('pointerup', up); window.addEventListener('pointercancel', up); el.addEventListener('wheel', wheel, { passive: false }); el.addEventListener('contextmenu', menu);
    return () => { el.removeEventListener('pointerdown', down); window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up); el.removeEventListener('wheel', wheel); el.removeEventListener('contextmenu', menu); };
  }, [gl, room, wide]);
  useEffect(() => { ctl.current.look = p => { s.look = p; if (p && s.tz < 1.25) s.tz = 1.35; if (!p) s.tz = 1; invalidate(); }; ctl.current.reset = () => { s.look = null; s.ty = 0; s.tz = 1; s.tx = wide ? s.tx : room.W / 2; invalidate(); }; }, [room, wide]);
  useFrame((_, dt) => {
    const k = 1 - Math.exp(-Math.min(dt, 0.05) * 9), f = camera.fov * Math.PI / 360, asp = size.width / size.height, mid = (room.back + room.D) / 2;
    if (s.look && s.look.el && s.look.floor === sim.floor().i) s.tx = s.look.gx / 100;
    if (sim.mini) { const ws = sim.people().filter(p => p.role === 'work' && p.floor === sim.floor().i && p.el && !p.path.length), x = ws.length ? ws.reduce((a, p) => a + p.gx, 0) / ws.length / 100 : room.W * 0.72; if (Math.abs(x - s.tx) > 0.4) s.tx = x; }
    s.yaw += (s.ty - s.yaw) * k; s.zoom += (s.tz - s.zoom) * k;
    const need = (room.D - room.back) * 0.5 * Math.sin(PITCH) + 1.0, fitH = need / Math.tan(f) + 1.1, fitW = (room.W / 2 + 0.2) / (Math.tan(f) * asp) + 2.1, dist = (wide ? fitH * 0.98 : Math.max(fitH, fitW)) * (1 + 0.42 * Math.abs(Math.sin(s.yaw))) / s.zoom; s.dist = dist;
    const half = Math.tan(f) * asp * dist * 0.92, lim = Math.max(0, room.W / 2 + 0.3 - half); s.tx = clamp(s.tx, room.W / 2 - Math.max(lim, s.zoom > 1.05 ? 2.5 : 0), room.W / 2 + Math.max(lim, s.zoom > 1.05 ? 2.5 : 0)); s.x += (s.tx - s.x) * k;
    const lz = s.look ? clamp(s.look.gy / 100, room.back + 1, room.D - 0.6) : mid, tz = mid + (lz - mid) * clamp((s.zoom - 1) * 2, 0, 1), y = wide ? 0.42 : 0.12 + 0.6 / Math.max(1, s.zoom);
    camera.position.set(s.x + Math.sin(s.yaw) * Math.cos(PITCH) * dist, y + Math.sin(PITCH) * dist, tz + Math.cos(s.yaw) * Math.cos(PITCH) * dist); camera.lookAt(s.x, y, tz);
    if (Math.abs(s.tx - s.x) + Math.abs(s.ty - s.yaw) + Math.abs(s.tz - s.zoom) > 0.002) more(sim, ctl, invalidate);      // 아직 따라가는 중이면 한 장 더
  }, -1);
  return null;
}

function Lights({ room, hour, mini, lite }) {
  const { gl, scene } = useThree(), sun = useRef(), night = hour >= 19 || hour < 6, eve = hour >= 17 && hour < 19, dawn = hour >= 6 && hour < 9, sunny = room.real && !night && !room.dark && !room.out;
  // 첫 장을 그리기 전에 — 나중에 넣으면 재질을 모두 다시 셈하느라 0.5초 더 멈춘다
  useLayoutEffect(() => { const pm = new T.PMREMGenerator(gl), e = pm.fromScene(new RoomEnvironment(), 0.04); scene.environment = e.texture; pm.dispose(); return () => { scene.environment = null; e.dispose(); }; }, [gl, scene]);
  useLayoutEffect(() => { scene.environmentIntensity = room.dark ? 0.22 : night ? 0.24 : room.real ? 0.5 : 0.34; const l = sun.current; l.target.position.set(room.W / 2, 0, (room.back + room.D) / 2); l.target.updateMatrixWorld(); gl.shadowMap.autoUpdate = false; gl.shadowMap.needsUpdate = true; }, [room, hour]);
  const w = room.W / 2 + 1.2;
  return <>
    <hemisphereLight args={[night ? '#8ea2d8' : '#fff6e6', room.dark ? '#4a3a7a' : '#b08a64', room.dark ? 0.75 : night ? 0.65 : sunny ? 1.1 : 0.72]} />
    <directionalLight ref={sun} castShadow color={night ? '#a9b9ee' : eve ? '#ffb27a' : dawn ? '#ffd2a4' : '#fff0d8'} intensity={room.dark ? 0.8 : night ? 0.75 : sunny ? 2.7 : 2.1} position={sunny ? [room.W / 2 - 6.5, 9, room.back - 2.2] : [room.W / 2 - 4.5, 8.5, room.D + 2.5]}
      shadow-mapSize={[room.W > 14 && !mini && !lite ? 4096 : 2048, mini || lite ? 1024 : 2048]} shadow-bias={-0.0004} shadow-normalBias={0.025} shadow-radius={5} shadow-camera-left={-w} shadow-camera-right={w} shadow-camera-top={6} shadow-camera-bottom={-6} shadow-camera-near={1} shadow-camera-far={26} />
    {(night || room.dark ? room.lamps : []).map((l, i) => <pointLight key={i} position={l} color="#ffb765" intensity={2.2} distance={4.5} decay={1.6} />)}
    {night && !room.dark && !room.out && [0.25, 0.75].map(k => <pointLight key={k} position={[room.W * k, 2.6, room.back + 2.2]} color="#ffd9a0" intensity={room.W > 14 ? 16 : 7} distance={room.W > 14 ? 13 : 8} decay={1.4} />)}
    {room.dark && [['#ff5fa8', 0.25], ['#5fb8ff', 0.7]].map(([c, k]) => <pointLight key={c} position={[room.W * k, 1.9, room.back + 1.5]} color={c} intensity={9} distance={7} decay={1.5} />)}
  </>;
}

function App({ sim, ctl, layer }) {
  const [n, set] = useState(0), f = sim.floor(), hour = sim.hour(), key = f.room + '|' + f.i + '|' + hour;
  ctl.current.redraw = () => set(k => k + 1);
  const late = useRef({}).current, got = real(f.room) ? 2 : late[f.room] ? 1 : 0;
  useEffect(() => { if (real(f.room)) return; let on = true; const again = () => { if (on) { late[f.room] = 1; set(k => k + 1); } }, t = setTimeout(again, 1500); loadReal(f.room).then(again); return () => { on = false; clearTimeout(t); }; }, [f.room]);      // 실사 재질은 그 방을 볼 때만 받는다. 받을 때까지 잠깐 기다려 방을 한 번만 짓고(두 번 지으면 0.5초 더 멈춘다), 1.5초가 넘으면 원래 방부터 보여 준다
  useEffect(() => { if (sim.mini || sim.lite) return; const t = setTimeout(() => loadReal('all'), 6000); return () => clearTimeout(t); }, []);      // 다른 층으로 갈 때 바로 보이게 한가할 때 미리
  const kept = useRef({}), want = f.ra && f.ra.rpg && got ? key + '|' + got : '';      // useMemo 는 React 가 그리다 말면 버려져 방을 또 짓는다 — ref 에 둔다
  if (kept.current.want !== want) { kept.current = { want, room: want ? buildRoom(f.ra, f.room, f.i + 1, hour) : null }; if (want) stat.built++; }
  const room = kept.current.room;
  useEffect(() => () => { if (room) dispose(room.group); }, [room]);
  const inv = useThree(s => s.invalidate), gl = useThree(s => s.gl), cam = useThree(s => s.camera); useEffect(() => { ctl.current.invalidate = inv; stat.gl = gl; stat.camera = cam; const lost = e => { e.preventDefault(); sim.fail('그래픽 연결이 끊김'); }; gl.domElement.addEventListener('webglcontextlost', lost); return () => gl.domElement.removeEventListener('webglcontextlost', lost); }, [inv, gl]);
  useEffect(() => { inv(); });
  const door = useRef(0); useFrame((_, dt) => { stat.drawn++; if (!room) return; setScreens(room, sim.people().filter(p => p.floor === f.i), performance.now() / 1000); const el = sim.floor().fl.elev, want = el && el.classList.contains('open') ? 1 : 0; if (Math.abs(want - door.current) > 0.003) { door.current += (want - door.current) * Math.min(1, dt * 9); room.open(door.current); more(sim, ctl, inv); } });
  if (!room) return null;
  return <><Lights room={room} hour={hour} mini={sim.mini} lite={sim.lite} /><Rig room={room} sim={sim} ctl={ctl} /><primitive object={room.group} />{sim.people().filter(p => p.floor === f.i && p.el).map(p => <Person key={f.i + p.c.id} p={p} sim={sim} room={room} layer={layer} />)}</>;
}

function mount(host, sim) {
  const box = document.createElement('div'), layer = document.createElement('div'), stage = document.createElement('div'); box.className = 'of3'; layer.className = 'of3-layer'; stage.className = 'of3-stage'; box.append(stage, layer); host.append(box);
  const root = createRoot(stage), ctl = { current: {} }; let sig = '', who = '', at = 0; TEX_MAX = sim.lite ? 80 : 200; stat.sim = sim; loadReal(sim.floor().room);
  root.render(<Canvas frameloop="demand" dpr={[1, sim.mini ? 1.25 : sim.lite ? 2 : 1.5]} shadows={{ type: T.PCFShadowMap }} camera={{ fov: 26, near: 0.5, far: 90 }} gl={{ antialias: true, alpha: true, powerPreference: 'low-power' }} onPointerMissed={e => { if (!sim.mini && e.type === 'click' && !(e.delta > 5)) sim.select(null); }}
    onCreated={({ gl }) => { gl.toneMapping = T.NeutralToneMapping; gl.toneMappingExposure = 1; }}><App sim={sim} ctl={ctl} layer={layer} /></Canvas>);
  return {
    look: p => ctl.current.look && ctl.current.look(p), reset: () => ctl.current.reset && ctl.current.reset(),
    tick() {                                                        // office.js 가 한 걸음 셈할 때마다 — 보이는 것이 바뀌었을 때만 그린다
      const f = sim.floor(), ps = sim.people().filter(p => p.floor === f.i && p.el), w = [f.i, f.room, !!f.ra, sim.hour(), ps.map(p => p.c.id).join()].join('|'); if (w !== who) { who = w; if (ctl.current.redraw) ctl.current.redraw(); else who = ''; return; }
      if (sim.mini || sim.lite) { const n = performance.now(), go = ctl.current.more || ps.some(p => p.path.length); if (n - at < (go ? 28 : 120)) return; at = n; }      // 홈·폰은 늘 켜져 있다 — 누가 걸을 때만 1초 30장, 제자리 몸짓뿐이면 8장
      const slow = Math.floor(performance.now() / 125); let s = (sim.names() ? 1 : 0) + '|' + (f.fl.elev && f.fl.elev.className);
      for (const p of ps) s += '|' + Math.round(p.gx * 2) + ',' + Math.round(p.gy * 2) + (p.tex ? p.tex.src.length + p.tex.src.slice(-30) : '') + p.el.className + (p.fx ? p.fx.textContent : '') + (p.bub && !p.crowd ? p.bub.className + p.bub.src.length : '') + (p.el.dataset.s && !p.crowd ? p.el.dataset.s + slow : '');
      if (s !== sig || ctl.current.more) { sig = s; ctl.current.more = false; if (ctl.current.invalidate) ctl.current.invalidate(); }
    },
    stop() { root.unmount(); box.remove(); for (const t of TEX.values()) t.dispose(); TEX.clear(); document.body.style.cursor = ''; },
  };
}
window.Office3D = { mount, shelf, desk, nav: makeNav };
stat.people = () => stat.sim ? stat.sim.people() : [];
