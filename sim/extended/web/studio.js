// Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
//
// Leg and gait studio: a pose or a gait, set by hand on the 3D model. It does not
// touch the simulated robot. Python computes everything (sim/extended/studio.py,
// with the robot's own code); this page draws it.
// Frame: X = front, Y = left, Z = up. Meters in the scene, mm everywhere else.
import * as THREE from 'three';
import { OrbitControls } from '/sim/web/vendor/OrbitControls.js';
import { TransformControls } from '/sim/web/vendor/TransformControls.js';
import { $, startLanguage, t, toast } from '/sim/web/language.js';
import { bend, buildRobot, light, mat, mesh } from '/sim/web/rocky.js';

const TEXT = {
  en: { title: 'Leg and gait studio', back: '← Back to the simulation', language: 'Language',
    balance: 'Balance', balance_help: 'How far his center of mass is from the edge of the area between his feet on the ground. At 0 he tips over.', tips: 'tips over', see_support: 'Support area', see_paths: 'Path of the feet', see_stair: 'Stair step (reference)', stair_h: 'Height', stair_d: 'Distance',
    config: 'Configuration', default: 'Default', locked: '🔒 Default', used: name => `${name} · used by Rocky`, note_used: 'This is what Rocky uses in the simulation.', note_locked: 'The original settings: they cannot be changed. “Save as” makes your own.', note_changed: 'Changes not saved.',
    use: 'Use it', use_help: 'In the simulation, Rocky will stand and walk like this', save: 'Save', save_as: 'Save as…', revert: 'Drop the changes', revert_default: 'Back to the default settings', rename: 'Rename', delete: 'Delete', delete_sure: 'Really delete?', ok: 'OK', cancel: 'Cancel', config_name_is: 'Name of the configuration', copy_of: 'My configuration',
    saved: name => `“${name}” saved.`, saved_later: name => `“${name}” saved. Rocky is moving: click “Use it” once he stands still.`, using: name => `In the simulation, Rocky now uses “${name}”.`, deleted: name => `“${name}” deleted.`, save_first: 'Save your changes first: Rocky uses what is saved.', lifted: 'Put the six feet on the ground before saving: this is the pose he stands in.',
    config_name: 'A name of 1 to 40 characters is needed.', config_exists: 'This name is already taken.', config_gone: 'This configuration no longer exists.', config_locked: 'The default configuration cannot be changed.', config_reach: 'Not saved: in this pose, a foot does not reach the ground.', config_balance: 'Not saved: he would tip over in this pose.', config_busy: 'Rocky is moving in the simulation: try again once he stands still.', config_many: 'There are already 100 configurations.',
    first: 'Rocky starts with this gait', shown: 'Shown here', m_walk: 'Walk', m_left: 'Turn left', m_right: 'Turn right', m_both: 'Walk while turning', shown_help: 'Only for the display, not part of the configuration.',
    tab_pose: 'Legs', tab_gait: 'Gait', pose_help: 'Click a leg, then pull the arrows at its foot. Click the body to raise or lower it.',
    L1: 'Front left', L2: 'Middle left', L3: 'Rear left', R1: 'Front right', R2: 'Middle right', R3: 'Rear right', coxa: 'Hip', femur: 'Thigh', tibia: 'Shin', limits_help: 'Degrees sent to the servos. Green: what they can do.',
    foot: 'Position of the foot (mm)', front: 'Front', left: 'Left', up: 'Up', height: 'Height', ground: 'Put on the ground', ground_help: 'Lowers or raises him until his lowest foot touches the ground', rest: 'Walking pose', rest_help: 'The pose he stands and walks in', neutral: 'Right angles', neutral_help: 'Thighs flat, shins vertical', undo: 'Undo',
    unreachable: 'out of reach: ', beyond: 'beyond the servo limits: ', below: 'below the ground: ',
    gait: 'Gait', tripod: 'Tripod', wave: 'Wave', ripple: 'Ripple', metachronal: 'Metachronal', tetrapod: 'Tetrapod', step: 'Step', direction: 'Direction', turn: 'Turn (°)', lift: 'Lift', frames: 'Frames', gait_help: 'His longest step and turn with the stick pushed all the way, and how high his feet rise. The arrow on the ground can be pulled. Green: up to the original setting.',
    bad_frames: (n, all, legs) => `${n} of ${all} frames out of reach: ${legs}`, weakest: mm => `All within reach. Weakest balance: ${mm}\u00a0mm.`, falls: 'All within reach, but he tips over at some point.',
    angles: 'Copy or paste angles', angles_help: '18 values per line, one line per pose: L1, L2, L3, R1, R2, R3, each with hip, thigh, shin.', copy: 'Copy', apply: 'Apply', copied: 'Angles copied.', not_copied: 'The browser refused to copy: select the text and copy it.', wrong_line: (line, n) => `Line ${line}: 18 numbers are expected, there are ${n}.`, nothing: 'Paste at least one line of 18 angles.', too_many: n => `At most ${n} poses.`,
    previous: 'Previous frame (←)', play: 'Play or pause (Space)', next: 'Next frame (→)', speed: 'Speed', lost: 'The simulator is not answering. Is it still running in the terminal?' },
  fr: { title: 'Studio pattes et allures', back: '← Retour à la simulation', language: 'Langue',
    balance: 'Équilibre', balance_help: 'Distance entre son centre de gravité et le bord de la zone formée par les pieds au sol. À 0, il bascule.', tips: 'il bascule', see_support: 'Zone d’appui', see_paths: 'Trajectoire des pieds', see_stair: 'Marche d’escalier (repère)', stair_h: 'Hauteur', stair_d: 'Distance',
    config: 'Configuration', default: 'Par défaut', locked: '🔒 Par défaut', used: name => `${name} · utilisée par Rocky`, note_used: 'C’est celle que Rocky utilise dans la simulation.', note_locked: 'Les réglages d’origine : ils ne changent pas. « Enregistrer sous » crée la tienne.', note_changed: 'Modifications non enregistrées.',
    use: 'Utiliser', use_help: 'Dans la simulation, Rocky se tiendra et marchera comme ça', save: 'Enregistrer', save_as: 'Enregistrer sous…', revert: 'Annuler les modifications', revert_default: 'Revenir aux réglages par défaut', rename: 'Renommer', delete: 'Supprimer', delete_sure: 'Vraiment supprimer ?', ok: 'OK', cancel: 'Annuler', config_name_is: 'Nom de la configuration', copy_of: 'Ma configuration',
    saved: name => `« ${name} » enregistrée.`, saved_later: name => `« ${name} » enregistrée. Rocky bouge : clique sur « Utiliser » quand il sera immobile.`, using: name => `Dans la simulation, Rocky utilise maintenant « ${name} ».`, deleted: name => `« ${name} » supprimée.`, save_first: 'Enregistre d’abord tes modifications : Rocky utilise ce qui est enregistré.', lifted: 'Pose les six pieds au sol avant d’enregistrer : c’est la pose dans laquelle il se tient.',
    config_name: 'Il faut un nom de 1 à 40 caractères.', config_exists: 'Ce nom est déjà pris.', config_gone: 'Cette configuration n’existe plus.', config_locked: 'La configuration par défaut ne se modifie pas.', config_reach: 'Pas enregistré : dans cette pose, un pied n’atteint pas le sol.', config_balance: 'Pas enregistré : il basculerait dans cette pose.', config_busy: 'Rocky bouge dans la simulation : réessaie quand il sera immobile.', config_many: 'Il y a déjà 100 configurations.',
    first: 'Rocky démarre avec cette allure', shown: 'Mouvement montré', m_walk: 'Marcher', m_left: 'Tourner à gauche', m_right: 'Tourner à droite', m_both: 'Marcher en tournant', shown_help: 'Pour l’affichage seulement, hors de la configuration.',
    tab_pose: 'Pattes', tab_gait: 'Allure', pose_help: 'Clique sur une patte, puis tire les flèches de son pied. Clique sur le corps pour le monter ou le descendre.',
    L1: 'Avant gauche', L2: 'Milieu gauche', L3: 'Arrière gauche', R1: 'Avant droite', R2: 'Milieu droite', R3: 'Arrière droite', coxa: 'Hanche', femur: 'Cuisse', tibia: 'Tibia', limits_help: 'Degrés envoyés aux servos. En vert : ce qu’ils peuvent faire.',
    foot: 'Position du pied (mm)', front: 'Avant', left: 'Gauche', up: 'Haut', height: 'Hauteur', ground: 'Poser au sol', ground_help: 'Le descend ou le monte jusqu’à ce que son pied le plus bas touche le sol', rest: 'Pose de marche', rest_help: 'La pose dans laquelle il se tient et marche', neutral: 'Angles droits', neutral_help: 'Cuisses à plat, tibias verticaux', undo: 'Annuler',
    unreachable: 'hors de portée : ', beyond: 'au-delà des limites des servos : ', below: 'sous le sol : ',
    gait: 'Allure', tripod: 'Tripode', wave: 'Vague', ripple: 'Ondulation', metachronal: 'Métachronale', tetrapod: 'Tétrapode', step: 'Pas', direction: 'Direction', turn: 'Rotation (°)', lift: 'Levée', frames: 'Images', gait_help: 'Son plus grand pas et sa plus grande rotation, manette à fond, et la hauteur de ses pieds. La flèche au sol se tire aussi. En vert : jusqu’au réglage d’origine.',
    bad_frames: (n, all, legs) => `${n} images sur ${all} hors de portée : ${legs}`, weakest: mm => `Tout est à portée. Équilibre le plus faible : ${mm}\u00a0mm.`, falls: 'Tout est à portée, mais il bascule à un moment.',
    angles: 'Copier ou coller des angles', angles_help: '18 valeurs par ligne, une ligne par pose : L1, L2, L3, R1, R2, R3, avec hanche, cuisse, tibia.', copy: 'Copier', apply: 'Appliquer', copied: 'Angles copiés.', not_copied: 'Le navigateur a refusé la copie : sélectionne le texte et copie-le.', wrong_line: (line, n) => `Ligne ${line} : il faut 18 nombres, il y en a ${n}.`, nothing: 'Colle au moins une ligne de 18 angles.', too_many: n => `${n} poses au plus.`,
    previous: 'Image précédente (←)', play: 'Lire ou mettre en pause (Espace)', next: 'Image suivante (→)', speed: 'Vitesse', lost: 'Le simulateur ne répond plus. Tourne-t-il encore dans le terminal ?' },
};
let cur;                            // pose displayed, as studio.py describes it
startLanguage(TEXT, () => refresh());

const M = 0.001, JOINTS = ['coxa', 'femur', 'tibia'], GREEN = '#3f8f60', RED = '#7d3a33';
const getJson = async path => (await fetch(path)).json();
async function compute(what, data) {
  let r;
  try { r = await fetch(`/sim/studio/${what}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }); } catch (e) { throw new Error(t('lost')); }
  const answer = await r.json();
  if (!r.ok) throw new Error(answer.error);
  return answer;
}
const [info, meta, first] = await Promise.all(['/sim/scene', '/sim/studio/meta', '/sim/configurations'].map(getJson));

// ------------------------------------------------------------------ scene
const scene = new THREE.Scene();
scene.background = new THREE.Color('#2b313b');
const renderer = new THREE.WebGLRenderer({ canvas: $('view'), antialias: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.shadowMap.enabled = true;
const camera = new THREE.PerspectiveCamera(40, 1, 0.02, 30);
camera.position.set(0.85, -0.85, 0.62);
const orbit = new OrbitControls(camera, renderer.domElement);
orbit.target.set(0, 0, 0.08);
orbit.maxPolarAngle = Math.PI / 2 - 0.02; orbit.minDistance = 0.2; orbit.maxDistance = 4; orbit.enableDamping = true; orbit.keys = {};
const sun = light(scene);
sun.position.set(0.8, -1.1, 2.6);
mesh(new THREE.CircleGeometry(3, 64), mat('#59616e'), 0, 0, -0.001, scene).castShadow = false;
const grid = new THREE.GridHelper(3, 60, '#8d97a6', '#6a7381');       // 5 cm
grid.rotation.x = Math.PI / 2; scene.add(grid);

const body = new THREE.Group();
scene.add(body);
const { joints, parts } = await buildRobot(info, body, new THREE.MeshBasicMaterial({ color: '#e8a33d' }));
parts.forEach((leg, i) => leg.forEach(m => { m.userData.leg = i; }));

// What he stands on: area between the feet on the ground, and his center of mass above it
const flat = (color, opacity) => new THREE.MeshBasicMaterial({ color, transparent: true, opacity, depthWrite: false, side: THREE.DoubleSide });
const support = new THREE.Mesh(new THREE.BufferGeometry(), flat(GREEN, 0.35)), edge = new THREE.LineLoop(new THREE.BufferGeometry(), new THREE.LineBasicMaterial());
const center = new THREE.Mesh(new THREE.RingGeometry(0.006, 0.011, 32), flat('#fff', 1));
for (const [g, n] of [[support, 6], [edge, 6]]) { g.geometry.setAttribute('position', new THREE.BufferAttribute(new Float32Array(n * 3), 3)); g.frustumCulled = false; }
support.geometry.setIndex([0, 1, 2, 0, 2, 3, 0, 3, 4, 0, 4, 5]);
center.position.z = 0.004;
const ground = new THREE.Group(); ground.add(support, edge, center); scene.add(ground);

const paths = new THREE.Group(); scene.add(paths);

// Stair step, 32 cm deep and 52 cm wide like in the original simulator
const stair = mesh(new THREE.BoxGeometry(0.32, 0.52, 1), new THREE.MeshStandardMaterial({ color: '#c88c46', transparent: true, opacity: 0.45 }), 0, 0, 0, scene);
stair.add(new THREE.LineSegments(new THREE.EdgesGeometry(stair.geometry), new THREE.LineBasicMaterial({ color: '#e8b273' })));
stair.castShadow = false; stair.visible = false;

// Step of the gait: an arrow on the ground, its tip can be pulled
const ARROW_FROM = 0.33, ARROW_SCALE = 1.5;
const arrow = new THREE.Group(), shaft = mesh(new THREE.PlaneGeometry(1, 0.012), flat('#e8a33d', 0.95), 0, 0, 0, arrow);
const tip = mesh(new THREE.ConeGeometry(0.022, 0.05, 24).rotateZ(-Math.PI / 2), mat('#e8a33d'), 0, 0, 0.012, arrow);
arrow.position.z = 0.004; arrow.visible = false; shaft.castShadow = false; scene.add(arrow);

// The handle: at the foot of the picked leg, or on the body (up and down only)
const handle = new THREE.Object3D(); scene.add(handle);
const pull = new TransformControls(camera, renderer.domElement);
pull.setSize(0.75); pull.attach(handle); scene.add(pull.getHelper());

// ------------------------------------------------------------------ state
let mode = 'pose', picked = 0;      // picked: leg 0 to 5, or 'body'
let film = null, at = 0, playing = false, last = 0;     // film: { frames, cycle_s }
const history = [];
const shown = { direction: 0, frames: 60 };             // of the gait displayed, not part of the configuration
const only = ({ angles, height }) => ({ angles, height });

// Configurations. drafts: what is on the screen for each one looked at, saved or not.
// A draft: { pose: as studio.py describes it, gait, gaits }. '' = default.
let configs = first, config = first.active || '', stand;       // stand: pose of the "Legs" tab
const drafts = {};
const known = name => name ? configs.list.find(c => c.name === name) : configs.default;
const draft = () => drafts[config] ||= { pose: null, gait: known(config).gait, gaits: structuredClone(known(config).gaits) };
const footprint = pose => pose.feet.map(f => [f[0], f[1]]);
function changed(name) {
  const d = drafts[name], c = known(name);
  if (!d || !c) return false;
  if (d.gait !== c.gait || Object.entries(d.gaits).some(([g, v]) => ['step', 'lift', 'turn'].some(k => Math.abs(v[k] - c.gaits[g][k]) > 0.01))) return true;
  const p = d.pose;
  return !!p && (Math.abs(p.height - c.height) > 0.3 || p.feet.some((f, i) => f[2] > 1 || Math.hypot(f[0] - c.feet[i][0], f[1] - c.feet[i][1]) > 0.3));
}

function remember() {
  if (film) { film = null; playing = false; refreshPlayer(); }
  history.push(only(cur)); if (history.length > 200) history.shift();
  $('undo').disabled = false;
}
// One request at a time; while it is on its way, only the latest change is kept
const queue = {};
async function ask(what, data, use) {
  const q = queue[what] ||= { busy: false };
  q.next = [data, use];
  if (q.busy) return;
  q.busy = true;
  while (q.next) {
    const [make, then] = q.next; q.next = null;
    try { then(await compute(what, make())); } catch (e) { toast(e.message); }
  }
  q.busy = false;
}
const change = make => ask('pose', make, show);
function show(frame) { if (mode !== 'pose') { stand = draft().pose = frame; return makeGait(); } cur = stand = draft().pose = frame; place(frame); refresh(); }

// ------------------------------------------------------------------ drawing a pose
function place(a, b = a, k = 0) {                       // k: from a to b
  const mix = (x, y) => x + (y - x) * k;
  body.position.z = mix(a.height, b.height) * M;
  bend(joints, j => mix(a.joints[j], b.joints[j]));
  if (!pull.dragging) handle.position.set(...(picked === 'body' ? [0, 0, a.height] : a.feet[picked]).map(v => v * M));
  parts.forEach((leg, i) => leg.forEach((m, j) => {
    const over = a.over.includes(i * 3 + j) || a.short.includes(i);
    m.material.emissive.set(over ? '#b3261a' : mode === 'pose' && picked === i ? '#8a5500' : '#000');
  }));
  const p = a.support, color = a.margin === null || a.margin < 0 ? '#ef6b5b' : a.margin < 20 ? '#e8a33d' : '#6cc58d';
  for (const g of [support, edge]) {
    p.forEach(([x, y], i) => g.geometry.attributes.position.setXYZ(i, x * M, y * M, 0.003));
    g.geometry.attributes.position.needsUpdate = true; g.material.color.set(color);
  }
  support.geometry.setDrawRange(0, Math.max(0, p.length - 2) * 3); edge.geometry.setDrawRange(0, p.length);
  center.position.x = a.com[0] * M; center.position.y = a.com[1] * M;
}
const legName = i => t(meta.labels[i]);
const tidy = v => (Math.round(v * 10) / 10 || 0);       // no -0

function refresh() {
  if (!cur) return;
  $('balance').textContent = cur.margin === null || cur.margin < 0 ? t('tips') : `${Math.round(cur.margin)} mm`;
  $('balance').className = cur.margin === null || cur.margin < 0 ? 'bad' : cur.margin < 20 ? 'warm' : 'ok';
  document.querySelectorAll('#legs button').forEach((b, i) => {
    b.classList.toggle('on', i === picked); b.setAttribute('aria-pressed', i === picked);
    b.classList.toggle('over', cur.short.includes(i) || cur.over.some(k => Math.floor(k / 3) === i));
  });
  const leg = picked === 'body' ? shownLeg : picked;
  shownLeg = leg;
  JOINTS.forEach((j, n) => jointRows[n].set(cur.angles[leg * 3 + n], cur.over.includes(leg * 3 + n)));
  $('foot').querySelectorAll('input').forEach((e, n) => { if (document.activeElement !== e) e.value = tidy(cur.feet[leg][n]); });
  bodyRow.set(cur.height);
  const names = list => [...new Set(list)].map(legName).join(', ');
  const notes = [];
  if (cur.short.length) notes.push(t('unreachable') + names(cur.short));
  if (cur.over.length) notes.push(t('beyond') + names(cur.over.map(k => Math.floor(k / 3))));
  const under = cur.feet.flatMap((f, i) => f[2] < -1 ? [i] : []);
  if (under.length) notes.push(t('below') + names(under));
  const note = notes.join('. ');
  $('pose-note').textContent = note && note[0].toUpperCase() + note.slice(1) + '.'; $('pose-note').className = 'note bad';
  if (document.activeElement !== $('angles')) $('angles').value = 'S ' + cur.angles.map(a => a.toFixed(1)).join(' ');
  refreshPlayer();
  if (!film) refreshConfig();
}

// ------------------------------------------------------------------ sliders
/** A name, a slider and a number for the same value. set(value, over) shows it. */
function row(parent, name, [min, max], step, { start = () => {}, input, allowed }) {
  const e = document.createElement('div'); e.className = 'value';
  e.innerHTML = '<span></span><input type="range"><input type="number">';
  const [label, range, number] = e.children;
  label.dataset.t = name; label.textContent = t(name);
  for (const i of [range, number]) { i.min = min; i.max = max; i.step = step; i.setAttribute('aria-label', name); }
  let moving = false;
  const go = v => { if (!Number.isFinite(v)) return; if (!moving) { moving = true; start(); } input(Math.max(min, Math.min(max, v))); };
  range.oninput = () => { number.value = range.value; go(+range.value); };
  range.onchange = () => { moving = false; };
  number.onchange = () => { go(number.valueAsNumber); moving = false; };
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

let shownLeg = 0, held;             // held: pose at the start of a move of the body, so that the feet come back exactly
// Hips, thighs and shins have the same kind of range on every leg; a bit more, to show the ends
const jointRows = JOINTS.map((j, n) => {
  const all = [0, 1, 2, 3, 4, 5].map(i => meta.limits[i * 3 + n]);
  return row($('joints'), j, [Math.min(...all.map(l => l[0])) - 15, Math.max(...all.map(l => l[1])) + 15], 0.5, {
    start: remember,
    input: v => { const k = shownLeg * 3 + n; change(() => ({ angles: cur.angles.map((a, i) => i === k ? v : a), height: cur.height })); },
  });
});
const bodyRow = row($('body'), 'height', meta.height_range, 1, { start: () => { remember(); held = only(cur); }, input: v => change(() => ({ ...held, lift_to: v })) });

for (const i of [0, 3, 1, 4, 2, 5]) {                   // like Rocky seen from above
  const b = document.createElement('button');
  b.dataset.t = meta.labels[i]; b.textContent = legName(i); b.onclick = () => pick(i);
  $('legs').append(b); b.style.order = i % 3 * 2 + (i > 2);
}
{ const all = [...$('legs').children]; [0, 2, 4, 1, 3, 5].forEach(k => $('legs').append(all[k])); }      // DOM order = leg order; `order` keeps the layout

function pick(what) {
  picked = what;
  pull.showX = pull.showY = what !== 'body';
  if (what !== 'body') jointRows.forEach((r, n) => r.allow(meta.limits[what * 3 + n]));
  if (cur) { place(cur); refresh(); }
}
$('foot').querySelectorAll('input').forEach(e => {
  e.onchange = () => {
    const to = [...$('foot').querySelectorAll('input')].map(i => i.valueAsNumber);
    if (to.some(v => !Number.isFinite(v))) return refresh();
    const leg = shownLeg; remember(); e.blur(); change(() => ({ ...only(cur), foot: { leg, to } }));
  };
});
const start = pose => { remember(); change(() => pose); };
$('rest').onclick = () => start(meta.rest);
$('neutral').onclick = () => start(meta.neutral);
$('ground').onclick = () => { remember(); change(() => ({ ...only(cur), ground: true })); };
function undo() {
  const pose = history.pop();
  $('undo').disabled = !history.length;
  if (pose) { film = null; playing = false; change(() => pose); }
}
$('undo').onclick = undo;

// ------------------------------------------------------------------ hands on the 3D model
pull.addEventListener('dragging-changed', e => {
  orbit.enabled = !e.value;
  if (e.value) { remember(); held = only(cur); } else if (cur) place(cur);      // back on the foot, if it could not follow
});
pull.addEventListener('objectChange', () => {
  const to = handle.position.toArray().map(v => v / M), leg = picked;
  if (leg === 'body') change(() => ({ ...held, lift_to: to[2] }));
  else change(() => ({ ...only(cur), foot: { leg, to } }));
});
const ray = new THREE.Raycaster(), floor = new THREE.Plane(new THREE.Vector3(0, 0, 1), 0);
function aim(e) { ray.setFromCamera(new THREE.Vector2(e.clientX / innerWidth * 2 - 1, 1 - e.clientY / innerHeight * 2), camera); return ray; }
const view = $('view');
let pressed = null, steering = false;
const overTip = e => arrow.visible && aim(e).intersectObject(tip).length > 0;
// Before the camera controls, which listen to the canvas itself
document.addEventListener('pointerdown', e => {
  if (e.target !== view) return;
  if (document.activeElement) document.activeElement.blur();
  if (e.button === 0 && overTip(e)) { steering = true; view.setPointerCapture(e.pointerId); e.stopPropagation(); return; }
  pressed = [e.clientX, e.clientY, pull.axis];
}, true);
view.addEventListener('pointermove', e => {
  if (steering) {
    const p = aim(e).ray.intersectPlane(floor, new THREE.Vector3());
    if (!p) return;
    const step = Math.round((Math.hypot(p.x, p.y) - ARROW_FROM) / ARROW_SCALE / M / 5) * 5;
    settings().step = Math.max(10, Math.min(200, step));
    shown.direction = Math.round(-Math.atan2(p.y, p.x) * 180 / Math.PI / 5) * 5 || 0;
    makeGait();
  } else if (mode === 'gait' && !e.buttons) view.style.cursor = overTip(e) ? 'grab' : '';
});
for (const type of ['pointerup', 'pointercancel']) view.addEventListener(type, e => {
  if (steering) { steering = false; return; }
  const p = pressed; pressed = null;
  // A click, not a turn of the camera nor a pull on the handle
  if (type !== 'pointerup' || mode !== 'pose' || !p || p[2] || Math.hypot(e.clientX - p[0], e.clientY - p[1]) > 4) return;
  const hit = aim(e).intersectObject(body, true)[0];
  if (hit) pick(hit.object.userData.leg ?? 'body');
});

// ------------------------------------------------------------------ gaits
const WALK = [['step', [10, 200], 5], ['lift', [5, 120], 1], ['turn', [2, 45], 1]], SHOWN = [['direction', [-180, 180], 5], ['frames', [10, 240], 10]];
const settings = () => draft().gaits[$('name').value];
const walkRows = Object.fromEntries(WALK.map(([name, range, step]) => [name, row($('walk'), name, range, step, { input: v => { settings()[name] = v; makeGait(); } })]));
const shownRows = Object.fromEntries(SHOWN.map(([name, range, step]) => [name, row($('shown'), name, range, step, { input: v => { shown[name] = v; makeGait(); } })]));
for (const name of meta.gait_names) { const o = document.createElement('option'); o.value = name; o.dataset.t = name; o.textContent = t(name); $('name').append(o); }
$('name').onchange = $('motion').onchange = e => { makeGait(); e.target.blur(); };
$('first').onchange = () => { draft().gait = $('name').value; makeGait(); };

function makeGait() {
  const name = $('name').value, original = configs.default.gaits[name], v = settings(), motion = $('motion').value;
  for (const [key, r] of Object.entries(walkRows)) { r.allow([0, original[key]]); r.set(v[key]); }
  for (const [key, r] of Object.entries(shownRows)) r.set(shown[key]);
  $('first').checked = $('first').disabled = draft().gait === name;
  const walks = motion === 'walk' || motion === 'both', length = v.step * M * ARROW_SCALE;
  arrow.visible = mode === 'gait' && walks;
  arrow.rotation.z = -shown.direction * Math.PI / 180;
  shaft.scale.x = Math.max(0.001, length - 0.02); shaft.position.x = ARROW_FROM + shaft.scale.x / 2; tip.position.x = ARROW_FROM + length;
  refreshConfig();
  ask('gait', () => ({ name, ...shown, lift: v.lift, step: walks ? v.step : 0, turn: motion === 'walk' ? 0 : motion === 'left' ? -v.turn : v.turn, feet: footprint(stand), height: stand.height }),
    r => { if (mode === 'gait') load(r); });
}
const trouble = f => f.short.length > 0 || f.over.length > 0;
function load(r) {
  const was = film ? at / film.frames.length : 0;
  if (!film) playing = true;
  film = r; at = was * r.frames.length;
  const n = r.frames.length, bad = r.frames.filter(trouble);
  $('scrub').max = n - 1;
  $('scrub').style.background = bad.length ? `linear-gradient(to right, ${r.frames.map((f, i) => `${trouble(f) ? '#ef6b5b' : '#4a5261'} ${(i / n * 100).toFixed(1)}% ${((i + 1) / n * 100).toFixed(1)}%`).join(', ')})` : '';
  drawPaths();
  setFrame(Math.floor(at), true);
}
function gaitNote() {
  if (!film || mode !== 'gait') return;
  const bad = film.frames.filter(trouble), weakest = Math.min(...film.frames.map(f => f.margin === null ? -1 : f.margin));
  const legs = [...new Set(bad.flatMap(f => [...f.short, ...f.over.map(k => Math.floor(k / 3))]))].sort().map(legName).join(', ');
  $('gait-note').textContent = bad.length ? t('bad_frames')(bad.length, film.frames.length, legs) : weakest < 0 ? t('falls') : t('weakest')(Math.round(weakest));
  $('gait-note').className = `note ${bad.length || weakest < 0 ? 'bad' : weakest < 20 ? 'warm' : 'ok'}`;
}
function drawPaths() {                                   // one dot per frame: far apart = fast
  for (const dots of paths.children) { dots.geometry.dispose(); dots.dispose(); }
  paths.clear();
  if (!film || mode !== 'gait') return;
  const n = film.frames.length, dots = new THREE.InstancedMesh(new THREE.SphereGeometry(0.0022, 10, 8), new THREE.MeshBasicMaterial(), n * 6);
  const ok = new THREE.Color('#7fd6ff'), no = new THREE.Color('#ff5a48'), where = new THREE.Matrix4();
  film.frames.forEach((f, k) => f.feet.forEach((foot, i) => {
    dots.setMatrixAt(k * 6 + i, where.makeTranslation(...foot.map(v => v * M)));
    dots.setColorAt(k * 6 + i, f.short.includes(i) || f.over.some(o => Math.floor(o / 3) === i) ? no : ok);
  }));
  paths.add(dots);
}

// ------------------------------------------------------------------ player
function setFrame(k, fresh = false) {
  const n = film.frames.length; k = (k % n + n) % n;
  if (!fresh && film.frames[k] === cur) return;
  cur = film.frames[k]; refresh();
  if (!playing) place(cur);
}
function refreshPlayer() {
  $('player').hidden = !film;
  if (!film) return;
  const k = film.frames.indexOf(cur);
  $('run').classList.toggle('on', playing);
  if (k >= 0) { $('scrub').value = k; $('count').textContent = `${k + 1} / ${film.frames.length}`; }
  gaitNote();
}
function run(on) { playing = on; at = Math.floor(at); if (!on) place(cur); refreshPlayer(); }
function jump(k) { const n = film.frames.length; playing = false; at = (k % n + n) % n; setFrame(at, true); }
$('run').onclick = () => run(!playing);
$('previous').onclick = () => jump(Math.floor(at) - 1);
$('next').onclick = () => jump(Math.floor(at) + 1);
$('scrub').oninput = () => jump(+$('scrub').value);
$('speed').onchange = e => e.target.blur();
addEventListener('keydown', e => {
  if (/TEXTAREA|SELECT/.test(e.target.tagName) || e.target.type === 'number') return;
  if ((e.metaKey || e.ctrlKey) && e.code === 'KeyZ' && !e.shiftKey && mode === 'pose') { e.preventDefault(); return undo(); }
  if (!film || e.metaKey || e.ctrlKey || e.altKey || e.target.type === 'range') return;
  if (e.code === 'Space') { if (e.target.tagName === 'BUTTON') e.target.blur(); run(!playing); }
  else if (e.code === 'ArrowLeft') jump(Math.floor(at) - 1);
  else if (e.code === 'ArrowRight') jump(Math.floor(at) + 1);
  else return;
  e.preventDefault();
});

// ------------------------------------------------------------------ angles as text
$('copy').onclick = async () => {
  $('angles').blur(); refresh();
  try { await navigator.clipboard.writeText($('angles').value); toast(t('copied')); } catch (e) { $('angles').select(); toast(t('not_copied')); }
};
$('apply').onclick = () => {
  const lines = $('angles').value.split('\n').map(l => l.trim()).filter(l => l && !l.startsWith('#')), frames = [];
  for (const [i, l] of lines.entries()) {
    const v = l.replace(/^S\s+/i, '').split(/[,;\s]+/).filter(Boolean).map(Number);
    if (v.length !== 18 || !v.every(Number.isFinite)) return toast(t('wrong_line')(i + 1, v.filter(Number.isFinite).length));
    frames.push(v);
  }
  if (!frames.length) return toast(t('nothing'));
  if (frames.length > meta.max_frames) return toast(t('too_many')(meta.max_frames));
  setMode('pose'); remember();
  if (frames.length === 1) change(() => ({ angles: frames[0], height: cur.height, ground: true }));
  else ask('poses', () => ({ frames }), r => load({ ...r, cycle_s: 2 }));      // 2 s for all of them, like the original simulator
};

// ------------------------------------------------------------------ what is shown
function setMode(m) {
  if (m === mode && cur) return;
  mode = m;
  $('pose').hidden = m !== 'pose'; $('gait').hidden = $('paths-row').hidden = m !== 'gait';
  for (const x of ['pose', 'gait']) $(`tab-${x}`).classList.toggle('on', x === m);
  arrow.visible = false;
  pull.enabled = pull.getHelper().visible = m === 'pose';
  view.style.cursor = '';
  if (m === 'pose') { film = null; playing = false; drawPaths(); if (stand) { cur = stand; place(cur); refresh(); } }
  else { film = null; at = 0; makeGait(); }
}
$('tab-pose').onclick = () => setMode('pose');
$('tab-gait').onclick = () => setMode('gait');
const stairAt = { stair_h: 175, stair_d: 250 };
const stairRows = [['stair_h', [10, 300]], ['stair_d', [0, 600]]].map(([name, range]) => [name, row($('stair'), name, range, 5, { input: v => { stairAt[name] = v; moveStair(); } })]);
function moveStair() {
  for (const [name, r] of stairRows) r.set(stairAt[name]);
  stair.scale.z = stairAt.stair_h * M; stair.position.set(stairAt.stair_d * M + 0.16, 0, stairAt.stair_h * M / 2);
}
$('see-support').onchange = e => { ground.visible = e.target.checked; };
$('see-paths').onchange = e => { paths.visible = e.target.checked; };
$('see-stair').onchange = e => { stair.visible = e.target.checked; $('stair').hidden = !e.target.checked; };

function draw(now) {
  requestAnimationFrame(draw);
  const w = innerWidth, h = innerHeight, size = renderer.getSize(new THREE.Vector2());
  if (size.x !== w || size.y !== h) { renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix(); }
  const dt = Math.min(0.1, (now - last) / 1000); last = now;
  if (playing && film) {
    const n = film.frames.length;
    at = (at + dt * $('speed').value * n / film.cycle_s) % n;
    setFrame(Math.floor(at));
    place(cur, film.frames[(Math.floor(at) + 1) % n], at % 1);
  }
  orbit.update();
  renderer.render(scene, camera);
}

// ------------------------------------------------------------------ configurations
const label = name => name || t('default');
function refreshConfig() {
  const names = ['', ...configs.list.map(c => c.name)], active = configs.active || '';
  const texts = names.map(n => { const text = (n || t('locked')) + (changed(n) ? ' *' : ''); return n === active ? t('used')(text) : text; });
  if (texts.join('\n') !== [...$('config').options].map(o => o.textContent).join('\n')) $('config').replaceChildren(...names.map((n, i) => new Option(texts[i], n)));
  $('config').value = config;
  const dirty = changed(config);
  $('config-note').textContent = dirty ? t('note_changed') : config === active ? t('note_used') : config ? '' : t('note_locked');
  $('config-note').className = `note ${dirty ? 'warm' : 'hint'}`;
  $('use').hidden = config === active && !dirty;
  $('save').hidden = !config || !dirty; $('revert').hidden = !dirty;
  $('revert').textContent = t(config ? 'revert' : 'revert_default');
  $('rename').hidden = $('delete').hidden = !config;
  if (!deleting) $('delete').textContent = t('delete');
}
let deleting = null, naming = null;
function open(name) {                                   // on the screen
  config = name; naming = null; $('naming').hidden = true; $('config-buttons').hidden = false; clearTimeout(deleting); deleting = null;
  const d = draft(), c = known(name);
  history.length = 0; $('undo').disabled = true; film = null; playing = false;
  if (mode === 'gait') $('name').value = d.gait;
  change(() => only(d.pose || c));
  refreshConfig();
}
$('config').onchange = e => { e.target.blur(); open(e.target.value); };
$('revert').onclick = () => { delete drafts[config]; open(config); };

async function order(data) {                            // null: refused, and said why
  try {
    const r = await fetch('/sim/configurations', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }), answer = await r.json();
    if (!r.ok) { toast(answer.refused ? t(answer.refused) : answer.error); return null; }
    configs = answer;
    return answer;
  } catch (e) { toast(t('lost')); return null; }
}
const grounded = () => stand && stand.feet.every(f => Math.abs(f[2]) < 4);
async function save(name, fresh) {
  if (!grounded()) { toast(t('lifted')); return false; }
  const d = draft(), answer = await order({ op: 'save', name, new: fresh, configuration: { feet: footprint(stand), height: stand.height, gait: d.gait, gaits: d.gaits } });
  if (!answer) return false;
  delete drafts[config]; delete drafts[name]; open(name);
  toast(t(answer.applied ? 'saved' : 'saved_later')(name));
  return true;
}
$('save').onclick = () => save(config, false);
function askName(what, value) {
  naming = what; $('naming').hidden = false; $('config-buttons').hidden = true;
  $('config-name').value = value; $('config-name').focus(); $('config-name').select();
}
$('save-as').onclick = () => { if (!grounded()) return toast(t('lifted')); askName('save', config || t('copy_of')); };
$('rename').onclick = () => askName('rename', config);
const stopNaming = () => { $('naming').hidden = true; $('config-buttons').hidden = false; };
$('naming-stop').onclick = stopNaming;
$('config-name').onkeydown = e => { if (e.key === 'Escape') stopNaming(); };
$('naming').onsubmit = async e => {
  e.preventDefault();
  const name = $('config-name').value.trim().replace(/\s+/g, ' ').normalize('NFC');
  if (naming === 'save') return void await save(name, true);
  if (name === config) return stopNaming();
  if (await order({ op: 'rename', name: config, to: name })) { drafts[name] = drafts[config]; delete drafts[config]; config = name; stopNaming(); refreshConfig(); }
};
$('delete').onclick = async () => {
  if (!deleting) { $('delete').textContent = t('delete_sure'); deleting = setTimeout(() => { deleting = null; refreshConfig(); }, 4000); return; }
  clearTimeout(deleting); deleting = null;
  const name = config;
  if (await order({ op: 'delete', name })) { delete drafts[name]; open(''); toast(t('deleted')(name)); } else refreshConfig();
};
$('use').onclick = async () => {
  if (changed(config)) return toast(t('save_first'));
  $('use').disabled = true;
  if (await order({ op: 'use', name: config || null })) toast(t('using')(label(config)));
  $('use').disabled = false; refreshConfig();
};
addEventListener('focus', async () => {                 // chosen on the simulation page, or changed in another tab
  try { configs = await getJson('/sim/configurations'); } catch (e) { return; }
  if (!known(config)) open(''); else refreshConfig();
});
addEventListener('beforeunload', e => { if (Object.keys(drafts).some(changed)) e.preventDefault(); });

moveStair();
$('name').value = draft().gait;
$('undo').disabled = true;
pick(0);
$('tab-pose').classList.add('on'); $('paths-row').hidden = true;
open(config);
requestAnimationFrame(draw);
