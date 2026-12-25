/* 작은 3D 칸 하나 — 책장(shelf.js)·책상 한 자리(desk.js)가 같이 쓰는 무대. React 없이 three 만, 바뀔 때만 한 장 그린다 */
import { T, dispose } from './kit.js';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';

export const CALM = matchMedia('(prefers-reduced-motion: reduce)').matches;
export function stage(host, fov, shadow, fail) {
  const gl = new T.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'low-power' }), el = gl.domElement; el.style.cssText = 'display:block;width:100%;height:100%'; el.setAttribute('aria-hidden', 'true'); host.append(el);
  gl.setPixelRatio(Math.min(1.5, devicePixelRatio || 1)); gl.shadowMap.enabled = true; gl.shadowMap.type = T.PCFShadowMap; gl.shadowMap.autoUpdate = false; gl.toneMapping = T.NeutralToneMapping;
  const sc = new T.Scene(), pm = new T.PMREMGenerator(gl), env = pm.fromScene(new RoomEnvironment(), 0.04), cam = new T.PerspectiveCamera(fov, 1, 0.1, 80), sky = new T.HemisphereLight('#fff6e6', '#b08a64', 0.75), sun = new T.DirectionalLight('#fff0d8', 2.1); pm.dispose(); sc.environment = env.texture;
  sun.castShadow = true; sun.shadow.mapSize.set(shadow, shadow); sun.shadow.bias = -0.0004; sun.shadow.normalBias = 0.02; sun.shadow.radius = 5; sc.add(sky, sun, sun.target);
  let raf = 0, gone = false, w = 0, h = 0; const me = {
    gl, sc, cam, sun, drawn: 0,
    draw(sh) { if (sh) gl.shadowMap.needsUpdate = true; if (!raf && !gone) raf = requestAnimationFrame(() => { raf = 0; if (gone || !w || !h) return; if (me.frame) me.frame(); me.drawn++; gl.render(sc, cam); }); },
    dark(v) { sky.intensity = v ? 0.5 : 0.75; sky.color.set(v ? '#9fb0dc' : '#fff6e6'); sun.color.set(v ? '#ffd9a8' : '#fff0d8'); sun.intensity = v ? 1.05 : 2.1; sc.environmentIntensity = v ? 0.2 : 0.36; me.draw(); },
    size(f) { me.fit = f; const go = () => { const a = host.clientWidth, b = host.clientHeight; if (!a || !b || (a === w && b === h)) return; w = a; h = b; gl.setSize(w, h, false); cam.aspect = w / h; f(w, h); cam.updateProjectionMatrix(); me.draw(); }; ro = new ResizeObserver(go); ro.observe(host); go(); },
    stop() { if (gone) return; gone = true; if (ro) ro.disconnect(); cancelAnimationFrame(raf); el.removeEventListener('webglcontextlost', lost); dispose(sc); env.dispose(); sun.dispose(); gl.dispose(); gl.forceContextLoss(); el.remove(); },
  }; let ro = null;
  const lost = e => { e.preventDefault(); if (!gone && fail) fail(); }; el.addEventListener('webglcontextlost', lost);
  return me;
}
export const area = (st, r, x, y, z, to) => { const l = st.sun; l.position.set(x, y, z); l.target.position.set(...to); Object.assign(l.shadow.camera, { left: -r, right: r, top: r, bottom: -r, near: 0.5, far: 34 }); l.shadow.camera.updateProjectionMatrix(); l.target.updateMatrixWorld(); };

const TALL = new Set(['bob', 'bun', 'glasses', 'hoodie', 'chief', 'sales', 'design', 'fixer']);
export const sizeOf = c => TALL.has(c) ? 1.22 : 0.95;
export function person(st) {                                          // 세워 둔 인물 그림 — put(캐릭터, 자세들) 은 앞에서부터 받아지는 것을 쓴다
  const m = new T.MeshBasicMaterial({ transparent: true, alphaTest: 0.3, toneMapped: false, side: T.DoubleSide }), o = new T.Mesh(new T.PlaneGeometry(1, 1).translate(0, 0.5, 0), m); o.visible = false; o.rotation.x = -0.12; st.sc.add(o); let want = '';
  o.pose = (c, poses) => { const key = c + '|' + poses; if (key === want) return; want = key; const next = i => { if (i >= poses.length || want !== key) return; new T.TextureLoader().load('/emotes/' + c + '/' + poses[i] + '.png', t => { if (want !== key) { t.dispose(); return; } t.colorSpace = T.SRGBColorSpace; if (m.map) m.map.dispose(); m.map = t; m.needsUpdate = true; o.visible = true; st.draw(); }, undefined, () => next(i + 1)); }; next(0); };
  return o;
}
