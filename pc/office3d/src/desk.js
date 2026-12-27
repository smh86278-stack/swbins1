/* 책상 한 자리(12-25) — 맡긴 일 하나를 하는 캐릭터를 가까이. 작업대 왼쪽 아래·메신저 「상세」 맨 위가 같이 쓴다.
   Office3D.desk(host, {fail(), dark}) → {set({char, state: 'work'|'wait'|'done'}), dark(on), stop()}
   일하는 동안만 1초 6장(타자), 기다림·끝냄은 한 장 그리고 멈춘다. 안 보이면 안 그린다. */
import { box, group, mat, rbox, bake, T } from './kit.js';
import { PROPS } from './props.js';
import { setScreen } from './screens.js';
import { CALM, area, person, sizeOf, stage } from './stage.js';

export function desk(host, opt) {
  const st = stage(host, 26, 1024, opt.fail), g = new T.Group(), who = person(st); let now = { char: '', state: '' }, timer = 0, n = 0, base = 1;
  rbox(g, 2.5, 0.12, 1.7, 0.05, mat('#c39466', 0.7), 0, -0.06, 0.1); box(g, 2.5, 1.35, 0.08, mat('#efe3cb', 0.95), 0, 0.67, -0.75); box(g, 2.5, 0.4, 0.02, mat('#cdb48c', 0.85), 0, 0.2, -0.7);
  const dk = group(g, -0.1, 0, -0.1), show = () => setScreen(dk.userData.screen, now.state === 'work' ? 'work' : now.state === 'wait' ? 'wait' : now.state === 'done' ? 'done' : 'off', performance.now() / 1000, 2); PROPS.desk[1](dk, 1.45, 0.62, 2); PROPS.plant[1](group(g, 0.98, 0, -0.35), 0.4, 0.42, 0); rbox(g, 0.42, 0.34, 0.03, 0.01, mat('#8a5638'), -0.85, 0.98, -0.7); box(g, 0.34, 0.26, 0.03, '#f0d9a8', -0.85, 0.98, -0.692); bake(g); st.sc.add(g);
  area(st, 2.1, -2.5, 4, 4, [0, 0.4, 0]); st.gl.shadowMap.needsUpdate = true;
  const glow = new T.PointLight('#ffd9a0', 0, 4, 1.4); glow.position.set(0.2, 1.5, 1); st.sc.add(glow);
  st.size((w, h) => { const t = Math.tan(13 * Math.PI / 180), d = Math.max(2.75 / 2 / t / (w / h), 1.75 / 2 / t) + 0.3; st.cam.position.set(d * 0.1, 0.5 + d * 0.29, d * 0.95); st.cam.lookAt(0, 0.5, 0); });
  const beat = () => { if (document.hidden || !host.offsetParent) return; n++; show(); who.scale.y = base * (n % 3 ? 1 : 0.985); st.draw(); };
  const night = v => { glow.intensity = v ? 3 : 0; st.dark(v); }; night(!!opt.dark);
  return {
    st, dark: night,
    set(v) {
      if (v.char === now.char && v.state === now.state) return; now = { char: v.char, state: v.state }; const work = v.state === 'work'; base = sizeOf(v.char) * 0.9;
      who.scale.set(base, base, 1); if (work) who.position.set(-0.12, 0.02, 0.5); else who.position.set(-0.55, 0.02, 0.62);
      who.pose(v.char, work ? ['room-type', 'room-sit'] : v.state === 'wait' ? ['room-wave', 'room-stand'] : ['room-stand']);
      show(); clearInterval(timer); timer = work && !CALM ? setInterval(beat, 166) : 0; st.draw();
    },
    stop() { clearInterval(timer); st.stop(); },
  };
}
