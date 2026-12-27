// Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
//
// What the two studios share (legs and gaits, emotes): the stage, the handle
// pulled by hand, the support area, the sliders and the requests to Python.
// Frame: X = front, Y = left, Z = up. Meters in the scene, mm everywhere else.
import * as THREE from 'three';
import { OrbitControls } from '/sim/web/vendor/OrbitControls.js';
import { TransformControls } from '/sim/web/vendor/TransformControls.js';
import { $, t, toast } from '/sim/web/language.js';
import { light, mat, mesh } from '/sim/web/rocky.js';

export const M = 0.001, JOINTS = ['coxa', 'femur', 'tibia'];
export const OK = '#6cc58d', WARM = '#e8a33d', BAD = '#ef6b5b';
const GREEN = '#3f8f60', RED = '#7d3a33';
export const tidy = v => (Math.round(v * 10) / 10 || 0);       // no -0

// ------------------------------------------------------------------ Python
export const getJson = async path => (await fetch(path)).json();

/** POST. An error carries the text to show. */
export async function send(path, data) {
  let r;
  try { r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }); } catch (e) { throw new Error(t('lost')); }
  const answer = await r.json();
  if (!r.ok) throw new Error(answer.refused ? t(answer.refused) : answer.error);
  return answer;
}

/** ask(what, data, use): one request at a time for each `what`; while it is on
 *  its way, only the latest change is kept. data() is called when it leaves. */
export function requests(compute) {
  const queue = {};
  return async (what, data, use) => {
    const q = queue[what] ||= { busy: false };
    q.next = [data, use];
    if (q.busy) return;
    q.busy = true;
    while (q.next) {
      const [make, then] = q.next; q.next = null;
      try { then(await compute(what, make())); } catch (e) { toast(e.message); }
    }
    q.busy = false;
  };
}

// ------------------------------------------------------------------ stage
export const flat = (color, opacity) => new THREE.MeshBasicMaterial({ color, transparent: true, opacity, depthWrite: false, side: THREE.DoubleSide });

/** Floor, light and camera, and the handle that a hand can pull (pull is attached
 *  to it). raise: pixels by which the picture is moved up, above a bottom panel. */
export function stage(canvas, raise = 0) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color('#2b313b');
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.shadowMap.enabled = true;
  const camera = new THREE.PerspectiveCamera(40, 1, 0.02, 30);
  camera.position.set(0.85, -0.85, 0.62);
  const orbit = new OrbitControls(camera, canvas);
  orbit.target.set(0, 0, 0.08);
  orbit.maxPolarAngle = Math.PI / 2 - 0.02; orbit.minDistance = 0.2; orbit.maxDistance = 4; orbit.enableDamping = true; orbit.keys = {};
  const sun = light(scene);
  mesh(new THREE.CircleGeometry(3, 64), mat('#59616e'), 0, 0, -0.001, scene).castShadow = false;
  const grid = new THREE.GridHelper(3, 60, '#8d97a6', '#6a7381');       // 5 cm
  grid.rotation.x = Math.PI / 2; scene.add(grid);
  const handle = new THREE.Object3D(); scene.add(handle);
  const pull = new TransformControls(camera, canvas);
  pull.setSize(0.75); pull.attach(handle); scene.add(pull.getHelper());
  const size = new THREE.Vector2();
  function render() {
    const w = innerWidth, h = innerHeight;
    renderer.getSize(size);
    if (size.x !== w || size.y !== h) {
      renderer.setSize(w, h, false); camera.aspect = w / h;
      if (raise) camera.setViewOffset(w, h, 0, raise, w, h);
      camera.updateProjectionMatrix();
    }
    orbit.update();
    renderer.render(scene, camera);
  }
  return { scene, renderer, camera, orbit, sun, pull, handle, render };
}

/** What he stands on: the area between his points on the ground, and his center of mass above it. */
export function supportArea(scene) {
  const MOST = 12, group = new THREE.Group();
  const area = new THREE.Mesh(new THREE.BufferGeometry(), flat(GREEN, 0.35)), edge = new THREE.LineLoop(new THREE.BufferGeometry(), new THREE.LineBasicMaterial());
  const center = new THREE.Mesh(new THREE.RingGeometry(0.006, 0.011, 32), flat('#fff', 1));
  for (const g of [area, edge]) { g.geometry.setAttribute('position', new THREE.BufferAttribute(new Float32Array(MOST * 3), 3)); g.frustumCulled = false; }
  area.geometry.setIndex(Array.from({ length: MOST - 2 }, (_, i) => [0, i + 1, i + 2]).flat());
  center.position.z = 0.004;
  group.add(area, edge, center); scene.add(group);
  return {
    group,
    show({ support, com }, color) {
      for (const g of [area, edge]) {
        support.forEach(([x, y], i) => g.geometry.attributes.position.setXYZ(i, x * M, y * M, 0.003));
        g.geometry.attributes.position.needsUpdate = true; g.material.color.set(color);
      }
      area.geometry.setDrawRange(0, Math.max(0, support.length - 2) * 3); edge.geometry.setDrawRange(0, support.length);
      center.position.x = com[0] * M; center.position.y = com[1] * M;
    },
  };
}

// ------------------------------------------------------------------ sliders
/** A name, a slider and a number for the same value. set(value, over) shows it.
 *  start: before the first change of a move; end: after the last one. */
export function row(parent, name, [min, max], step, { start = () => {}, end = () => {}, input }) {
  const e = document.createElement('div'); e.className = 'value';
  e.innerHTML = '<span></span><input type="range"><input type="number">';
  const [label, range, number] = e.children;
  label.dataset.t = name; label.textContent = t(name);
  for (const i of [range, number]) { i.min = min; i.max = max; i.step = step; i.setAttribute('aria-label', name); }
  let moving = false;
  const go = v => { if (!Number.isFinite(v)) return; if (!moving) { moving = true; start(); } input(Math.max(min, Math.min(max, v))); };
  const stop = () => { if (moving) { moving = false; end(); } };
  range.oninput = () => { number.value = range.value; go(+range.value); };
  range.onchange = stop;
  number.onchange = () => { number.blur(); go(number.valueAsNumber); stop(); };
  parent.append(e);
  let zone;
  return {
    allow([lo, hi]) {
      zone = [lo, hi];
      const at = v => `${((Math.max(min, Math.min(max, v)) - min) / (max - min) * 100).toFixed(1)}%`;
      range.style.background = `linear-gradient(to right, ${RED} ${at(lo)}, ${GREEN} ${at(lo)} ${at(hi)}, ${RED} ${at(hi)})`;
    },
    set(v, over = zone && (v < zone[0] || v > zone[1])) {
      range.value = v; if (document.activeElement !== number) number.value = tidy(v);
      e.classList.toggle('over', !!over);
    },
  };
}

// ------------------------------------------------------------------ stair step
/** A visual reference, 32 cm deep and 52 cm wide like in the original simulator, with its
 *  check box (#see-stair) and its two sliders (#stair). */
export function stairStep(scene) {
  const at = { stair_h: 175, stair_d: 250 };
  const stair = mesh(new THREE.BoxGeometry(0.32, 0.52, 1), new THREE.MeshStandardMaterial({ color: '#c88c46', transparent: true, opacity: 0.45 }), 0, 0, 0, scene);
  stair.add(new THREE.LineSegments(new THREE.EdgesGeometry(stair.geometry), new THREE.LineBasicMaterial({ color: '#e8b273' })));
  stair.castShadow = false; stair.visible = false;
  const rows = [['stair_h', [10, 300]], ['stair_d', [0, 600]]].map(([name, range]) => [name, row($('stair'), name, range, 5, { input: v => { at[name] = v; move(); } })]);
  function move() {
    for (const [name, r] of rows) r.set(at[name]);
    stair.scale.z = at.stair_h * M; stair.position.set(at.stair_d * M + 0.16, 0, at.stair_h * M / 2);
  }
  $('see-stair').onchange = e => { e.target.blur(); stair.visible = e.target.checked; $('stair').hidden = !e.target.checked; };
  move();
  return stair;
}
