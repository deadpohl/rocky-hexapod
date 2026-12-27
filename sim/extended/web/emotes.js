// Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
//
// Emote studio: a motion made of key poses, set by hand on the 3D model. Python
// computes everything (sim/extended/emotes.py, with the robot's own code); this
// page draws it. The simulated robot moves only with "Try it".
// The first pose is always the standing pose, where the robot starts from.
// Frame: X = front, Y = left, Z = up. Meters in the scene, mm everywhere else.
import * as THREE from 'three';
import { $, startLanguage, t, toast } from '/sim/web/language.js';
import { bend, buildRobot } from '/sim/web/rocky.js';
import { BAD, getJson, JOINTS, M, OK, requests, row, send, stage, stairStep, supportArea, tidy, WARM } from '/sim/web/kit.js';
import { weightTest, withWeight } from '/sim/web/weight.js';

const TEXT = {
  en: { title: 'Emote studio', back: '← Back to the simulation', language: 'Language', 
    emote: 'Emote', fresh: 'New emote', mine: 'My emotes', originals: 'Original emotes 🔒', note_original: 'This one comes with Rocky and does not change. “Save as” makes your own copy.', note_changed: 'Changes not saved.', note_fresh: 'Add poses, then save.', saved_note: 'Saved. It is in the emote list of the simulation.',
    try: 'Try it', try_help: 'Rocky plays it in the simulation, even if it is not saved', save: 'Save', save_as: 'Save as…', revert: 'Drop the changes', rename: 'Rename', delete: 'Delete', delete_sure: 'Really delete?', ok: 'OK', cancel: 'Cancel', emote_name_is: 'Name of the emote', copy_of: 'my_emote', description: 'Description (optional)',
    loop: 'Loop', loop_help: 'After the last pose, he moves back to the first one. Rocky plays the loop once each time.', saved: name => `“${name}” saved.`, deleted: name => `“${name}” deleted.`,
    emote_name: 'A name with letters, digits, _ or - is needed.', emote_exists: 'This name is already taken.', emote_gone: 'This emote no longer exists.', emote_original: 'This name belongs to an original emote, which does not change.', emote_broken: 'This emote cannot be read: its file is damaged.', emote_refused: 'Not now: Rocky must stand still, in the neutral pose.', emote_rocky: 'Rocky is in control: take control back in the simulation first.',
    live: 'This is Rocky in the simulation, live.',
    aggressive_stance: 'Aggressive stance', curious_touch: 'Curious touch', defensive_aggressive: 'Raised pincers', foot_stomp: 'Impatient foot', pee: 'Like a dog', wave: 'Wave',
    balance: 'Balance', balance_help: 'How far his center of mass is from the edge of the area he stands on. Near 0 he rocks or tips over.', see_support: 'Support area', see_ghosts: 'Poses before and after', see_stair: 'Stair step (reference)', stair_h: 'Height', stair_d: 'Distance', ghosts_help: 'Blue: the pose before. Orange: the pose after.',
    pose_n: n => `Pose ${n}`, start: 'Start', start_help: 'Rocky always starts from his standing pose, so this one does not change. Add a pose to begin.', pose_help: 'Click a leg, then pull the arrows at its foot. Click the body to move or tilt it.', between: 'Between two poses', between_help: 'Click a pose below to change it, or “+ Pose” to make one from what you see.',
    L1: 'Front left', L2: 'Middle left', L3: 'Rear left', R1: 'Front right', R2: 'Middle right', R3: 'Rear right', coxa: 'Hip', femur: 'Thigh', tibia: 'Shin',
    foot: 'Position of the foot (mm)', front: 'Front', left: 'Left', up: 'Up', body: 'Body', tool_move: 'Move', tool_tilt: 'Tilt', body_front: 'Forward', body_left: 'Left', body_up: 'Height', pitch: 'Nose up (°)', roll: 'Lean left (°)', turn: 'Turn (°)', body_help: 'The feet on the ground stay in place.',
    mirror: 'Symmetry', mirror_leg: (a, b) => `${a} → ${b}`, l2r: 'Left → right', r2l: 'Right → left', swap: 'Swap', copy_leg: 'Take from another pose', copy_one: 'This leg', copy_all: 'All',
    undo: 'Undo (Ctrl or ⌘ + Z)', redo: 'Redo (Ctrl or ⌘ + Shift + Z)', unreachable: 'out of reach: ', beyond: 'beyond the servo limits: ', belly: 'his belly touches the ground',
    previous: 'Previous pose (←)', play: 'Play or pause (Space)', next: 'Next pose (→)', speed: 'Speed', add: '+ Pose', add_help: 'A new pose after this one, the same as what you see', add_standing: '+ Standing', add_standing_help: 'The standing pose, after this one', too_many: n => `At most ${n} poses.`,
    move_name: 'Gets there in', back_name: 'Back in', move_help: 'Time of the move from the previous pose', hold: 'holds', hold_help: 'Time he stays in this pose', easing: 'Move', ease_in_out: 'Smooth', linear: 'Steady', ease_in: 'Slow start', ease_out: 'Slow end', lift: 'Lift the feet', lift_help: 'Feet that change place rise during the move instead of scraping the ground', earlier: 'Earlier', later: 'Later', remove: 'Delete this pose',
    seconds: s => `${s}\u00a0s`, fine: 'Everything is within reach.', falls: n => `He tips over on the way to pose ${n}.`, loose: n => `On the way to pose ${n}, feet come off the ground by themselves: he leans over, or a leg pushes him up.`, out: n => `Beyond the servo limits on the way to pose ${n}.`, fast: n => `Too fast for the servos on the way to pose ${n}: he will lag behind.`, to_start: 'the start',
    lost: 'The simulator is not answering. Is it still running in the terminal?' },
  fr: { title: 'Studio émote', back: '← Retour à la simulation', language: 'Langue', 
    emote: 'Émote', fresh: 'Nouvelle émote', mine: 'Mes émotes', originals: 'Émotes d’origine 🔒', note_original: 'Elle est livrée avec Rocky et ne change pas. « Enregistrer sous » en fait une copie à toi.', note_changed: 'Modifications non enregistrées.', note_fresh: 'Ajoute des poses, puis enregistre.', saved_note: 'Enregistrée. Elle est dans la liste des émotes de la simulation.',
    try: 'Essayer', try_help: 'Rocky la joue dans la simulation, même si elle n’est pas enregistrée', save: 'Enregistrer', save_as: 'Enregistrer sous…', revert: 'Annuler les modifications', rename: 'Renommer', delete: 'Supprimer', delete_sure: 'Vraiment supprimer ?', ok: 'OK', cancel: 'Annuler', emote_name_is: 'Nom de l’émote', copy_of: 'mon_emote', description: 'Description (facultative)',
    loop: 'En boucle', loop_help: 'Après la dernière pose, il revient à la première. Rocky joue la boucle une seule fois à chaque fois.', saved: name => `« ${name} » enregistrée.`, deleted: name => `« ${name} » supprimée.`,
    emote_name: 'Il faut un nom avec des lettres, des chiffres, _ ou -.', emote_exists: 'Ce nom est déjà pris.', emote_gone: 'Cette émote n’existe plus.', emote_original: 'Ce nom est celui d’une émote d’origine, qui ne change pas.', emote_broken: 'Cette émote est illisible : son fichier est abîmé.', emote_refused: 'Pas maintenant : Rocky doit être immobile, en pose neutre.', emote_rocky: 'Rocky est aux commandes : reprends d’abord la main dans la simulation.',
    live: 'Tu vois Rocky dans la simulation, en direct.',
    aggressive_stance: 'Posture agressive', curious_touch: 'Toucher curieux', defensive_aggressive: 'Pinces levées', foot_stomp: 'Pied impatient', pee: 'Comme un chien', wave: 'Salut',
    balance: 'Équilibre', balance_help: 'Distance entre son centre de gravité et le bord de sa zone d’appui. Près de 0, il oscille ou bascule.', see_support: 'Zone d’appui', see_ghosts: 'Poses avant et après', see_stair: 'Marche d’escalier (repère)', stair_h: 'Hauteur', stair_d: 'Distance', ghosts_help: 'En bleu : la pose d’avant. En orange : la pose d’après.',
    pose_n: n => `Pose ${n}`, start: 'Départ', start_help: 'Rocky part toujours de sa pose debout, donc celle-ci ne change pas. Ajoute une pose pour commencer.', pose_help: 'Clique sur une patte, puis tire les flèches de son pied. Clique sur le corps pour le déplacer ou l’incliner.', between: 'Entre deux poses', between_help: 'Clique sur une pose en bas pour la modifier, ou sur « + Pose » pour en créer une avec ce que tu vois.',
    L1: 'Avant gauche', L2: 'Milieu gauche', L3: 'Arrière gauche', R1: 'Avant droite', R2: 'Milieu droite', R3: 'Arrière droite', coxa: 'Hanche', femur: 'Cuisse', tibia: 'Tibia',
    foot: 'Position du pied (mm)', front: 'Avant', left: 'Gauche', up: 'Haut', body: 'Corps', tool_move: 'Déplacer', tool_tilt: 'Incliner', body_front: 'Avant', body_left: 'Gauche', body_up: 'Hauteur', pitch: 'Cabrer (°)', roll: 'Pencher (°)', turn: 'Pivoter (°)', body_help: 'Les pieds posés au sol restent en place.',
    mirror: 'Symétrie', mirror_leg: (a, b) => `${a} → ${b}`, l2r: 'Gauche → droite', r2l: 'Droite → gauche', swap: 'Échanger', copy_leg: 'Reprendre d’une autre pose', copy_one: 'Cette patte', copy_all: 'Tout',
    undo: 'Annuler (Ctrl ou ⌘ + Z)', redo: 'Rétablir (Ctrl ou ⌘ + Maj + Z)', unreachable: 'hors de portée : ', beyond: 'au-delà des limites des servos : ', belly: 'son ventre touche le sol',
    previous: 'Pose précédente (←)', play: 'Lire ou mettre en pause (Espace)', next: 'Pose suivante (→)', speed: 'Vitesse', add: '+ Pose', add_help: 'Une nouvelle pose après celle-ci, identique à ce que tu vois', add_standing: '+ Debout', add_standing_help: 'La pose debout, après celle-ci', too_many: n => `${n} poses au plus.`,
    move_name: 'Arrive en', back_name: 'Revient en', move_help: 'Durée du mouvement depuis la pose précédente', hold: 'reste', hold_help: 'Temps pendant lequel il garde cette pose', easing: 'Mouvement', ease_in_out: 'Doux', linear: 'Régulier', ease_in: 'Départ lent', ease_out: 'Arrivée lente', lift: 'Lever les pieds', lift_help: 'Les pieds qui changent de place se lèvent pendant le mouvement, au lieu de racler le sol', earlier: 'Plus tôt', later: 'Plus tard', remove: 'Supprimer cette pose',
    seconds: s => `${s.replace('.', ',')}\u00a0s`, fine: 'Tout est à portée.', falls: n => `Il bascule en allant vers la pose ${n}.`, loose: n => `En allant vers la pose ${n}, des pieds décollent tout seuls : il penche, ou une patte le soulève.`, out: n => `Au-delà des limites des servos en allant vers la pose ${n}.`, fast: n => `Trop rapide pour les servos en allant vers la pose ${n} : il sera en retard.`, to_start: 'de départ',
    lost: 'Le simulateur ne répond plus. Tourne-t-il encore dans le terminal ?' },
};
let cur;                            // pose displayed, as emotes.py describes it
let doc, film = null, keys = [];    // doc: the emote on the screen; film: all of it, as computed by emotes.py; keys: its key poses, described
let weight;                         // test with his real weight
await startLanguage(withWeight(TEXT), () => { refresh(); weight?.write(); });

const LEGS = ['L1', 'L2', 'L3', 'R1', 'R2', 'R3'];
const [info, meta, first] = await Promise.all(['/sim/scene', '/sim/emote-studio/meta', '/sim/emotes'].map(getJson));
const ask = requests((what, data) => send(`/sim/emote-studio/${what}`, data));
const legName = i => t(LEGS[i]);

// ------------------------------------------------------------------ scene
const RAISE = 110;
const { scene, renderer, camera, orbit, sun, pull, handle, render } = stage($('view'), RAISE);
sun.position.set(0.8, -1.1, 2.6); camera.position.multiplyScalar(1.2);
const body = new THREE.Group();
scene.add(body);
const { joints, parts } = await buildRobot(info, body, new THREE.MeshBasicMaterial({ color: WARM }));
parts.forEach((leg, i) => leg.forEach(m => { m.userData.leg = i; }));
const ground = supportArea(scene), stair = stairStep(scene);

async function ghost(color) {
  const material = new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.22 }), group = new THREE.Group();
  const robot = await buildRobot(info, group, material);
  group.traverse(o => { if (o.isMesh) { o.material = material; o.castShadow = o.receiveShadow = false; } });
  group.visible = false; scene.add(group);
  return { group, ...robot };
}
const ghosts = [await ghost('#5cc8ff'), await ghost('#ff9a3d')];        // pose before, pose after

// ------------------------------------------------------------------ state
let list = first, name = '';        // emote on the screen, '' = new one
const docs = {};                    // what is on the screen for each emote looked at: { emote, saved, past, future, sel }
let picked = 0, leg = 0, tilting = false;     // picked: leg 0 to 5, or 'body'. leg: the one of the sliders
let clock = null, playing = false, last = 0;  // clock: ms, null = on the selected pose
let moving = false, held;           // a hand is on a handle or a slider. held: pose at the start of the move
let live = null;                    // Rocky in the simulation: his last state
let version = 0, epoch = 0;

const text = d => JSON.stringify([d.emote.keyframes, d.emote.description, d.emote.loop]);
const changed = n => !!docs[n] && text(docs[n]) !== docs[n].saved;
const original = n => list.originals.includes(n);
const label = n => (original(n) && t(n)) || n || t('fresh');
const kf = () => doc.emote.keyframes[doc.sel];
const editable = () => !live && clock === null && doc && doc.sel > 0;
const standing = () => ({ angles: [...meta.rest], duration_ms: 0, hold_ms: 200, easing: 'ease_in_out', lift: false, lift_height: meta.lift_height });

const snapshot = () => JSON.stringify({ keyframes: doc.emote.keyframes, loop: doc.emote.loop, sel: doc.sel });
function remember() {
  doc.past.push(snapshot()); if (doc.past.length > 200) doc.past.shift();
  doc.future.length = 0; held = cur;
}
function travel(from, to) {
  if (!from.length || live) return;
  to.push(snapshot());
  const { sel, ...was } = JSON.parse(from.pop());
  Object.assign(doc.emote, was); doc.sel = sel; clock = null; playing = false; epoch++;
  refilm();
}

/** The pose being edited, changed from what it was at the start of the move. */
function edit(op) {
  const mine = epoch, k = kf();
  ask('pose', () => ({ angles: held.angles, at: held.at, ...op }), r => {
    if (mine !== epoch) return;
    k.angles = r.angles; keys[doc.sel] = cur = r;
    place(r); refresh(); refilm();
  });
}
const once = op => { if (editable()) { remember(); edit(op); } };

/** The whole motion again, after any change. */
function refilm() {
  const mine = ++version;
  let sent;
  ask('film', () => { sent = version; return { emote: doc.emote }; }, r => {
    if (sent !== version) return;                         // a newer one is on its way
    film = r; keys = r.keys;
    if (clock !== null) setClock(Math.min(clock, film.total));
    else if (!moving) { const short = cur && cur.angles.join() === keys[doc.sel].angles.join() ? cur.short : []; cur = { ...keys[doc.sel], short }; place(cur); }
    refresh();
  });
  if (mine === version) refresh();
}

function select(i) {
  if (!film || live) return;
  doc.sel = Math.max(0, Math.min(doc.emote.keyframes.length - 1, i));
  clock = null; playing = false; epoch++;
  if (keys[doc.sel]) { cur = keys[doc.sel]; place(cur); }
  refresh();
  $('cards').children[doc.sel]?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
}

// ------------------------------------------------------------------ drawing a pose
const q = d => d.q ||= new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().set(...d.rot.slice(0, 3), 0, ...d.rot.slice(3, 6), 0, ...d.rot.slice(6), 0, 0, 0, 0, 1));
function put(group, robotJoints, a, b = a, k = 0) {      // k: from a to b
  group.position.fromArray(a.pos).lerp(new THREE.Vector3().fromArray(b.pos), k).multiplyScalar(M);
  group.quaternion.copy(q(a)).slerp(q(b), k);
  bend(robotJoints, j => a.joints[j] + (b.joints[j] - a.joints[j]) * k);
}
const shade = d => !d.margin || d.belly ? BAD : d.margin < 20 ? WARM : OK;
function place(a, b = a, k = 0) {
  put(body, joints, a, b, k);
  const handy = editable();
  if (!pull.dragging) {
    handle.position.set(...(picked === 'body' ? a.pos : a.feet[picked])).multiplyScalar(M);
    if (picked === 'body') handle.quaternion.copy(q(a)); else handle.quaternion.identity();
  }
  pull.enabled = pull.getHelper().visible = handy;
  parts.forEach((l, i) => l.forEach((m, j) => {
    const over = a.over.includes(i * 3 + j) || a.short.includes(i);
    m.material.emissive.set(over ? '#b3261a' : handy && picked === i ? '#8a5500' : '#000');
  }));
  ground.group.visible = $('see-support').checked && !live;
  ground.show(a, shade(a));
  ghosts.forEach((g, n) => {
    const other = handy && $('see-ghosts').checked && keys[doc.sel + (n ? 1 : -1)];
    g.group.visible = false;
    if (!other) return;
    // Only what differs, otherwise both would flicker in the same place
    const near = (x, y, gap) => x.every((v, i) => Math.abs(v - y[i]) < gap);
    const same = near(other.pos, a.pos, 1) && near(other.rot, a.rot, 0.004);
    put(g.group, g.joints, other);
    g.group.visible = true;
    g.group.children.forEach((c, i) => { if (i < 2) c.visible = !same; });
    g.joints.forEach(([coxa], i) => { coxa.visible = !same || !near(other.angles.slice(i * 3, i * 3 + 3), a.angles.slice(i * 3, i * 3 + 3), 0.5); });
  });
}

// ------------------------------------------------------------------ thumbnails
const THUMB = [192, 120], snap = new THREE.PerspectiveCamera(24, THUMB[0] / THUMB[1], 0.02, 10);
snap.position.set(1.05, 0.95, 0.75); snap.lookAt(0, 0, 0.1);
/** One late thumbnail at a time, in a corner of the canvas before the picture is drawn over it. */
function thumbnail() {
  const i = keys.findIndex((k, n) => $('cards').children[n] && $('cards').children[n].seen !== k.joints.join());      // fewer cards than keys: a pose was just deleted
  if (i < 0 || !cur || live || weight.open) return;
  const card = $('cards').children[i], ratio = renderer.getPixelRatio(), [w, h] = THUMB, d = keys[i];
  const hidden = [ground.group, stair, pull.getHelper(), ...ghosts.map(g => g.group)].map(o => [o, o.visible]);
  hidden.forEach(([o]) => { o.visible = false; });
  parts.flat().forEach(m => m.material.emissive.set('#000'));
  put(body, joints, d); body.position.x = body.position.y = 0;
  renderer.setViewport(0, 0, w / ratio, h / ratio); renderer.setScissor(0, 0, w / ratio, h / ratio); renderer.setScissorTest(true);
  renderer.render(scene, snap);
  const canvas = renderer.domElement;
  card.querySelector('canvas').getContext('2d').drawImage(canvas, 0, canvas.height - h, w, h, 0, 0, w, h);
  renderer.setScissorTest(false); renderer.setViewport(0, 0, innerWidth, innerHeight);
  hidden.forEach(([o, v]) => { o.visible = v; });
  card.seen = d.joints.join();
  if (clock === null) place(cur); else setClock(clock);
}

// ------------------------------------------------------------------ texts and values
const secs = ms => t('seconds')((ms / 1000).toFixed(2).replace(/0$/, ''));
const poseName = i => i ? String(i + 1) : t('to_start');
function refresh() {
  if (!doc || !film || !cur) return;
  const n = doc.emote.keyframes.length, on = editable(), i = doc.sel, away = clock !== null;
  $('which').textContent = live ? label(name) : away ? t('between') : i ? t('pose_n')(i + 1) : t('start');
  $('which-help').textContent = t(live ? 'live' : away ? 'between_help' : i ? 'pose_help' : 'start_help');
  $('edit').disabled = !on;
  // The pose
  $('balance').textContent = live ? '' : `${Math.round(cur.margin)} mm`;
  $('balance').className = { [BAD]: 'bad', [WARM]: 'warm', [OK]: 'ok' }[shade(cur)];
  document.querySelectorAll('#legs button').forEach((b, k) => {
    b.classList.toggle('on', on && k === picked); b.setAttribute('aria-pressed', k === picked);
    b.classList.toggle('over', cur.short.includes(k) || cur.over.some(x => Math.floor(x / 3) === k));
  });
  JOINTS.forEach((j, k) => jointRows[k].set(cur.angles[leg * 3 + k], cur.over.includes(leg * 3 + k)));
  $('foot').querySelectorAll('input').forEach((e, k) => { if (document.activeElement !== e) e.value = tidy(cur.feet[leg][k]); });
  const at = bodyOf(cur);
  for (const [key, r] of Object.entries(bodyRows)) r.set(at[key]);
  const names = which => [...new Set(which)].map(legName).join(', '), notes = [];
  if (cur.short.length) notes.push(t('unreachable') + names(cur.short));
  if (cur.over.length) notes.push(t('beyond') + names(cur.over.map(k => Math.floor(k / 3))));
  if (cur.belly) notes.push(t('belly'));
  const note = notes.join('. ');
  $('pose-note').textContent = note && note[0].toUpperCase() + note.slice(1) + '.'; $('pose-note').className = 'note bad';
  $('tool-move').classList.toggle('on', picked === 'body' && !tilting); $('tool-tilt').classList.toggle('on', picked === 'body' && tilting);
  $('mirror-leg').textContent = t('mirror_leg')(legName(leg), legName((leg + 3) % 6));
  const from = $('copy-from').value, options = doc.emote.keyframes.map((_, k) => k).filter(k => k !== i);
  $('copy-from').replaceChildren(...options.map(k => new Option(k ? t('pose_n')(k + 1) : t('start'), k)));
  $('copy-from').value = options.includes(+from) && from !== '' ? from : Math.max(0, i - 1);
  $('undo').disabled = !doc.past.length || !!live; $('redo').disabled = !doc.future.length || !!live;
  // Its time
  const k = kf(), loop = doc.emote.loop;
  $('timing').style.visibility = away || live ? 'hidden' : '';
  $('move').parentElement.hidden = !i && !loop; $('easing-row').hidden = $('lift-row').hidden = !i && !loop;
  $('move-name').textContent = t(i ? 'move_name' : 'back_name');
  for (const [id, v] of [['move', k.duration_ms / 1000], ['hold', k.hold_ms / 1000], ['lift-height', k.lift_height]]) if (document.activeElement !== $(id)) $(id).value = +v.toFixed(3);
  $('easing').value = k.easing; $('lift').checked = k.lift; $('lift-height').disabled = !k.lift;
  $('remove').hidden = $('earlier').hidden = $('later').hidden = !i;
  $('earlier').disabled = i < 2; $('later').disabled = i > n - 2;
  cards(); player(); emoteState();
}

function player() {
  $('run').classList.toggle('on', playing);
  $('run').disabled = !!live || !film.total;
  $('scrub').disabled = !!live;
  $('scrub').max = Math.round(film.total);
  const now = clock ?? film.times[doc.sel]?.[1] ?? 0;
  $('scrub').value = now; $('count').textContent = t('seconds')((now / 1000).toFixed(1));
}
/** Pose he is going to, or in, at frame k of the film. 0 at the end of a loop. */
function toward(k) {
  const at = k * film.total / (film.frames.length - 1), i = film.times.findIndex(([, end], n) => at <= end + doc.emote.keyframes[n].hold_ms);
  return i < 0 ? 0 : i;
}
function cards() {
  const kfs = doc.emote.keyframes, box = $('cards');
  while (box.children.length > kfs.length) box.lastChild.remove();
  while (box.children.length < kfs.length) box.append(newCard());
  const loose = new Set(film.loose), wrong = new Set(film.falls.concat(film.frames.flatMap((f, k) => f.over.length ? [k] : [])).map(toward));
  [...box.children].forEach((c, i) => {
    c.classList.toggle('on', i === doc.sel && clock === null && !live); c.classList.toggle('wrong', wrong.has(i) || loose.has(i));
    c.querySelector('b').textContent = i ? i + 1 : t('start');
    c.querySelector('small').textContent = i ? secs(kfs[i].duration_ms) : '';
    c.setAttribute('aria-label', i ? t('pose_n')(i + 1) : t('start'));
  });
  for (const b of $('adds').children) b.disabled = !!live;
  // The bar under the slider
  const total = film.total || 1, bars = [];
  const bar = (from, to, i, cls) => { if (to > from) { const m = document.createElement('i'); m.style.left = `${from / total * 100}%`; m.style.width = `calc(${(to - from) / total * 100}% - 1px)`; m.className = `${cls} ${i === doc.sel && clock === null ? 'on' : ''}`; bars.push(m); } };
  film.times.forEach(([from, to], i) => { bar(from, to, i, ''); bar(to, to + (kfs[i]?.hold_ms || 0), i, 'hold'); });
  if (doc.emote.loop && film.times.length) { const end = film.times.at(-1)[1] + (kfs.at(-1)?.hold_ms || 0); bar(end, film.total, 0, ''); }
  $('marks').replaceChildren(...bars);
  // What goes wrong, the worst first
  const over = film.frames.findIndex(f => f.over.length), at = (key, k) => t(key)(poseName(toward(k)));
  const [note, cls] = film.falls.length ? [at('falls', film.falls[0]), 'bad'] : over >= 0 ? [at('out', over), 'bad'] : film.loose.length ? [t('loose')(poseName(film.loose[0])), 'warm'] : film.fast.length ? [at('fast', film.fast[0]), 'warm'] : [kfs.length > 1 ? t('fine') : '', 'hint'];
  $('film-note').textContent = note; $('film-note').className = `note ${cls}`;
}

// ------------------------------------------------------------------ the pose, by hand
const start = () => { moving = true; remember(); };
const end = () => { moving = false; refilm(); };
const jointRows = JOINTS.map((j, n) => {
  const all = LEGS.map((_, i) => meta.limits[i * 3 + n]);
  return row($('joints'), j, [Math.min(...all.map(l => l[0])) - 15, Math.max(...all.map(l => l[1])) + 15], 0.5, {
    start, end, input: v => edit({ set: held.angles.map((a, i) => i === leg * 3 + n ? v : a) }) });
});
const bodyOf = d => ({ body_front: d.at[0], body_left: d.at[1], body_up: d.pos[2], pitch: d.pitch, roll: d.roll, turn: d.at[2] });
const bodyTo = v => edit({ body: { to: [v.body_front, v.body_left, v.body_up], pitch: v.pitch, roll: v.roll, turn: v.turn } });
const bodyRows = Object.fromEntries([['body_front', [-100, 100], 1], ['body_left', [-100, 100], 1], ['body_up', [20, 260], 1], ['pitch', [-30, 30], 0.5], ['roll', [-30, 30], 0.5], ['turn', [-40, 40], 0.5]]
  .map(([key, range, step]) => [key, row($('body'), key, range, step, { start, end, input: v => bodyTo({ ...bodyOf(held), [key]: v }) })]));

for (const i of [0, 3, 1, 4, 2, 5]) {                   // like Rocky seen from above
  const b = document.createElement('button');
  b.type = 'button'; b.dataset.t = LEGS[i]; b.textContent = legName(i); b.onclick = () => pick(i);
  $('legs').append(b); b.style.order = i % 3 * 2 + (i > 2);
}
{ const all = [...$('legs').children]; [0, 2, 4, 1, 3, 5].forEach(k => $('legs').append(all[k])); }      // DOM order = leg order; `order` keeps the layout

function pick(what) {
  picked = what;
  if (what !== 'body') { leg = what; jointRows.forEach((r, n) => r.allow(meta.limits[what * 3 + n])); }
  const rotate = what === 'body' && tilting;
  pull.setMode(rotate ? 'rotate' : 'translate'); pull.setSpace(rotate ? 'local' : 'world');
  if (cur) { place(cur); refresh(); }
}
const tool = tilt => { tilting = tilt; pick('body'); };
$('tool-move').onclick = () => tool(false);
$('tool-tilt').onclick = () => tool(true);
$('foot').querySelectorAll('input').forEach(e => {
  e.onchange = () => {
    const to = [...$('foot').querySelectorAll('input')].map(i => i.valueAsNumber);
    e.blur();
    if (to.some(v => !Number.isFinite(v))) return refresh();
    once({ foot: { leg, to } });
  };
});
$('mirror-leg').onclick = () => once({ mirror: { mode: leg < 3 ? 'l2r' : 'r2l', pairs: [leg % 3] } });
for (const mode of ['l2r', 'r2l', 'swap']) $(mode).onclick = () => once({ mirror: { mode } });
const from = () => doc.emote.keyframes[+$('copy-from').value].angles;
$('copy-one').onclick = () => once({ set: cur.angles.map((a, i) => Math.floor(i / 3) === leg ? from()[i] : a) });
$('copy-all').onclick = () => once({ set: from() });
$('undo').onclick = () => travel(doc.past, doc.future);
$('redo').onclick = () => travel(doc.future, doc.past);

pull.addEventListener('dragging-changed', e => {
  orbit.enabled = !e.value;
  if (e.value) start(); else { end(); if (cur) place(cur); }      // back on the foot, if it could not follow
});
pull.addEventListener('objectChange', () => {
  if (!moving) return;
  const to = handle.position.toArray().map(v => v / M);
  if (picked !== 'body') return edit({ foot: { leg: picked, to } });
  const v = bodyOf(held);
  if (tilting) { const r = new THREE.Euler().setFromQuaternion(handle.quaternion, 'ZYX'), deg = a => -a * 180 / Math.PI; bodyTo({ ...v, roll: deg(r.x), pitch: deg(r.y), turn: deg(r.z) }); }
  else bodyTo({ ...v, body_front: to[0], body_left: to[1], body_up: to[2] });
});
const view = $('view'), ray = new THREE.Raycaster();
let pressed = null;
document.addEventListener('pointerdown', e => {         // before the camera controls, which listen to the canvas itself
  if (e.target !== view) return;
  if (document.activeElement) document.activeElement.blur();
  pressed = [e.clientX, e.clientY, pull.enabled && pull.axis];
}, true);
view.addEventListener('pointerup', e => {
  const p = pressed; pressed = null;
  // A click, not a turn of the camera nor a pull on the handle
  if (!editable() || !p || p[2] || Math.hypot(e.clientX - p[0], e.clientY - p[1]) > 4) return;
  ray.setFromCamera(new THREE.Vector2(e.clientX / innerWidth * 2 - 1, 1 - e.clientY / innerHeight * 2), camera);
  const hit = ray.intersectObject(body, true)[0];
  if (hit) pick(hit.object.userData.leg ?? 'body');
});

// ------------------------------------------------------------------ the key poses
for (const [key, angles] of [['add', () => cur.angles], ['add_standing', () => meta.rest]]) {
  const b = document.createElement('button'); b.dataset.t = key; b.dataset.title = `${key}_help`;
  b.textContent = t(key); b.title = t(b.dataset.title);
  b.onclick = () => add([...angles()]); $('adds').append(b);
}
function add(angles) {
  const kfs = doc.emote.keyframes;
  if (!cur || live) return;
  if (kfs.length >= meta.max_keyframes) return toast(t('too_many')(meta.max_keyframes));
  playing = false; remember();
  const fresh = { ...standing(), angles, duration_ms: 500, hold_ms: 0 };
  let i = doc.sel + 1;
  if (clock !== null) {
    // Between two poses: the move is cut in two, the rest keeps its time
    const next = film.times.findIndex(([, to]) => clock < to), after = film.times.findLastIndex(([, to]) => to <= clock);
    i = next < 0 ? kfs.length : after + 1;
    if (next > 0 && clock > film.times[next][0]) {
      const cut = Math.round(clock - film.times[next][0]);
      Object.assign(fresh, { duration_ms: cut, lift: kfs[next].lift, lift_height: kfs[next].lift_height });
      kfs[next].duration_ms = Math.max(0, Math.round(kfs[next].duration_ms - cut));
    }
  }
  kfs.splice(i, 0, fresh);
  arranged(i);
}
function arranged(sel) {                                // the poses are no longer the same ones: wait for the film
  doc.sel = sel; clock = null; playing = false; epoch++;
  refilm();
}
function move(i, to) {
  const kfs = doc.emote.keyframes;
  to = Math.max(1, Math.min(kfs.length - 1, to));
  if (i < 1 || to === i || live) return;
  remember(); kfs.splice(to, 0, ...kfs.splice(i, 1)); arranged(to);
}
function remove() {
  if (!editable()) return;
  remember(); doc.emote.keyframes.splice(doc.sel, 1); arranged(Math.min(doc.sel, doc.emote.keyframes.length - 1));
}
$('remove').onclick = remove;
$('earlier').onclick = () => move(doc.sel, doc.sel - 1);
$('later').onclick = () => move(doc.sel, doc.sel + 1);

function newCard() {
  const c = document.createElement('button'); c.className = 'card';
  c.innerHTML = `<canvas width="${THUMB[0]}" height="${THUMB[1]}"></canvas><span><b></b><small></small></span>`;
  const index = e => [...$('cards').children].indexOf(e);
  let from = null, drop = null, dragged = false;
  const clear = () => [...$('cards').children].forEach(e => e.classList.remove('before', 'after', 'dragged'));
  c.onpointerdown = e => { if (e.button === 0 && e.pointerType === 'mouse') { from = e.clientX; drop = null; dragged = false; } };
  c.onpointermove = e => {
    if (from === null || index(c) < 1 || live || (!dragged && Math.abs(e.clientX - from) < 6)) return;
    if (!dragged) { dragged = true; c.setPointerCapture(e.pointerId); }
    clear(); c.classList.add('dragged'); drop = null;
    const over = document.elementsFromPoint(e.clientX, e.clientY).find(x => x.classList.contains('card'));
    if (!over || over === c) return;
    const box = over.getBoundingClientRect(), after = index(over) < 1 || e.clientX > box.left + box.width / 2;
    over.classList.add(after ? 'after' : 'before');
    const to = index(over) + after; drop = to > index(c) ? to - 1 : to;
  };
  c.onpointerup = c.onpointercancel = e => { from = null; clear(); if (dragged && drop !== null && e.type === 'pointerup') move(index(c), drop); };
  c.onclick = () => { if (!dragged) select(index(c)); dragged = false; };
  return c;
}

// Its time
function timed(id, get, event = 'onchange') {
  $(id)[event] = e => {
    const v = get(e.target);
    if (e.target.type !== 'number') e.target.blur();
    if (v === null || clock !== null || live) return refresh();
    remember(); Object.assign(kf(), v); refilm();
  };
}
const seconds = (e, most) => Number.isFinite(e.valueAsNumber) ? Math.round(Math.max(0, Math.min(most, e.valueAsNumber * 1000))) : null;
timed('move', e => { const v = seconds(e, meta.max_move); return v === null ? null : { duration_ms: v }; });
timed('hold', e => { const v = seconds(e, meta.max_hold); return v === null ? null : { hold_ms: v }; });
timed('easing', e => ({ easing: e.value }));
timed('lift', e => ({ lift: e.checked }));
timed('lift-height', e => Number.isFinite(e.valueAsNumber) ? { lift_height: Math.max(0, Math.min(meta.max_lift, e.valueAsNumber)) } : null);
$('loop').onchange = e => {
  e.target.blur(); remember(); doc.emote.loop = e.target.checked;
  if (doc.emote.loop && !doc.emote.keyframes[0].duration_ms) doc.emote.keyframes[0].duration_ms = 500;
  refilm();
};
$('description').oninput = () => { doc.emote.description = $('description').value; emoteState(); };

// ------------------------------------------------------------------ player
function setClock(ms) {
  clock = ms;
  const n = film.frames.length - 1, f = film.total ? ms / film.total * n : 0, k = Math.min(n, Math.floor(f));
  cur = film.frames[k];
  place(cur, film.frames[Math.min(n, k + 1)], f - k);
}
function run(on) {
  if (!film || !film.total || live) return;
  if (on && clock === null) setClock(0);
  playing = on; refresh();
}
$('run').onclick = e => { e.currentTarget.blur(); run(!playing); };
$('previous').onclick = () => select(clock === null ? doc.sel - 1 : film.times.findLastIndex(([, to]) => to < clock - 1));
$('next').onclick = () => { const i = film.times.findIndex(([, to]) => to > clock + 1); select(clock === null ? doc.sel + 1 : i < 0 ? doc.emote.keyframes.length - 1 : i); };
$('scrub').oninput = () => { if (!film || live) return; playing = false; setClock(+$('scrub').value); refresh(); };
$('speed').onchange = e => e.target.blur();
$('see-support').onchange = $('see-ghosts').onchange = e => { e.target.blur(); if (cur && clock === null) place(cur); else ground.group.visible = $('see-support').checked; };
addEventListener('keydown', e => {
  if (/TEXTAREA|SELECT/.test(e.target.tagName) || ['number', 'text'].includes(e.target.type)) return;
  if ((e.metaKey || e.ctrlKey) && e.code === 'KeyZ') { e.preventDefault(); return e.shiftKey ? travel(doc.future, doc.past) : travel(doc.past, doc.future); }
  if (e.metaKey || e.ctrlKey || e.altKey || e.target.type === 'range') return;
  if (e.code === 'Space') { if (e.target.tagName === 'BUTTON') e.target.blur(); run(!playing); }
  else if (e.code === 'ArrowLeft') $('previous').click();
  else if (e.code === 'ArrowRight') $('next').click();
  else return;
  e.preventDefault();
});

function draw(now) {
  requestAnimationFrame(draw);
  const dt = Math.min(0.1, (now - last) / 1000); last = now;
  if (weight.open) weight.draw(dt);
  else if (playing && film) {
    const to = clock + dt * 1000 * $('speed').value;
    if (to < film.total) { setClock(to); player(); }
    else if (doc.emote.loop) { setClock(to % film.total); player(); }
    else select(doc.sel);                               // played: back to the pose being edited
  }
  if (live) follow();
  if (weight.busy) return;
  thumbnail();
  render();
}

// ------------------------------------------------------------------ with his real weight
weight = weightTest({ camera, orbit, sun, body, joints, parts, ground }, () => {
  playing = false; pull.enabled = pull.getHelper().visible = stair.visible = false; ground.group.visible = true;
  ghosts.forEach(g => { g.group.visible = false; });
  return { kind: 'emote', emote: doc.emote };
}, () => { stair.visible = $('see-stair').checked; if (clock === null) select(doc.sel); else { setClock(clock); refresh(); } });

// ------------------------------------------------------------------ Rocky in the simulation
let origin = null;
$('try').onclick = async () => {
  $('try').disabled = true;
  try { await send('/sim/emote-studio/play', { emote: doc.emote, name: name || t('copy_of') }); } catch (e) { toast(e.message); $('try').disabled = false; return; }
  playing = false; clock = null; epoch++; origin = null;
  const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/sim/watch`);
  let notices = null, seen = false, idle = 0;
  ws.onmessage = m => {
    const s = JSON.parse(m.data);
    if (notices) for (const n of ['emote_refused', 'emote_broken']) if ((s.notices[n] || 0) > (notices[n] || 0)) toast(t(n));
    notices = s.notices;
    origin ||= { pos: s.pos, turn: Math.atan2(s.rot[3], s.rot[0]) };
    const was = live; live = s; if (!was) refresh();
    if (s.emote) seen = true; else if (seen || ++idle > 60) ws.close();
  };
  ws.onclose = () => {
    const lost = !live || live.emote;
    live = null; $('try').disabled = false;
    if (lost) toast(t('lost'));
    select(doc.sel);
  };
};
function follow() {                                     // he may be anywhere in the room: seen from where he started
  const flatTurn = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 0, 1), -origin.turn);
  body.position.set(live.pos[0] - origin.pos[0], live.pos[1] - origin.pos[1], live.pos[2]).applyQuaternion(flatTurn);
  body.quaternion.copy(flatTurn).multiply(q(live));
  bend(joints, j => live.joints[j]);
  parts.flat().forEach(m => m.material.emissive.set('#000'));
  ground.group.visible = pull.getHelper().visible = pull.enabled = false;
  ghosts.forEach(g => { g.group.visible = false; });
}

// ------------------------------------------------------------------ the files
function emoteState() {
  const mine = list.names.filter(n => !original(n)), show = n => label(n) + (changed(n) ? ' *' : '');
  const groups = [['', ['']], ['mine', mine], ['originals', list.names.filter(original)]];
  const wanted = JSON.stringify([groups.map(([g, names]) => [g && t(g), names.map(n => [n, show(n)])])]);
  if ($('emote').wanted !== wanted) {
    $('emote').wanted = wanted;
    $('emote').replaceChildren(...groups.filter(([, names]) => names.length).map(([g, names]) => {
      const options = names.map(n => new Option(show(n), n));
      if (!g) return options[0];
      const box = document.createElement('optgroup'); box.label = t(g); box.append(...options); return box;
    }));
  }
  $('emote').value = name; $('emote').disabled = !!live;
  const dirty = changed(name), locked = original(name);
  $('emote-note').textContent = t(dirty ? 'note_changed' : locked ? 'note_original' : name ? 'saved_note' : 'note_fresh');
  $('emote-note').className = `note ${dirty ? 'warm' : 'hint'}`;
  $('save').hidden = !name || locked || !dirty; $('revert').hidden = !dirty;
  $('save-as').hidden = !name && doc.emote.keyframes.length < 2;
  $('rename').hidden = $('delete').hidden = !name || locked;
  $('try').hidden = $('weigh').hidden = doc.emote.keyframes.length < 2; $('weigh').disabled = !!live;
  if (!deleting) $('delete').textContent = t('delete');
  if (document.activeElement !== $('description')) $('description').value = doc.emote.description;
  $('description').placeholder = t('description'); $('loop').checked = doc.emote.loop; $('loop').disabled = !!live;
}
let deleting = null, naming = null, opening = 0;
async function open(n) {                                // on the screen
  const mine = ++opening;
  if (!docs[n]) {
    let emote = { description: '', loop: false, body_height: meta.height, keyframes: [standing()] };
    if (n) {
      try {
        const r = await fetch(`/sim/emotes/${n}`), answer = await r.json();
        if (!r.ok) throw new Error(answer.refused ? t(answer.refused) : answer.error);
        emote = answer;
      } catch (e) { toast(e instanceof TypeError ? t('lost') : e.message); $('emote').value = name; return; }
    }
    docs[n] = { emote, past: [], future: [], sel: Math.min(1, emote.keyframes.length - 1) };
    docs[n].saved = text(docs[n]);
  }
  if (mine !== opening) return;
  name = n; doc = docs[n]; film = null; keys = []; cur = null; clock = null; playing = false; epoch++;
  naming = null; $('naming').hidden = true; $('emote-buttons').hidden = false; clearTimeout(deleting); deleting = null;
  try { sessionStorage.setItem('emote', n); } catch (e) { /* private window */ }
  refilm();
}
$('emote').onchange = e => { e.target.blur(); open(e.target.value); };
$('revert').onclick = () => { delete docs[name]; open(name); };

async function order(data) {                            // false: refused, and said why
  try { list = await send('/sim/emotes', data); return true; } catch (e) { toast(e.message); return false; }
}
async function save(to, fresh) {
  if (!await order({ op: 'save', name: to, new: fresh, emote: doc.emote })) return;
  const was = doc, from = name;
  if (from !== to) delete docs[from];
  docs[to] = was; was.emote.name = to; was.saved = text(was);
  name = to; try { sessionStorage.setItem('emote', to); } catch (e) { /* private window */ }
  stopNaming(); refresh(); toast(t('saved')(to));
}
$('save').onclick = () => save(name, false);
function askName(what, value) {
  naming = what; $('naming').hidden = false; $('emote-buttons').hidden = true;
  $('emote-name').value = value; $('emote-name').focus(); $('emote-name').select();
}
$('save-as').onclick = () => askName('save', name ? `${name}_2` : t('copy_of'));
$('rename').onclick = () => askName('rename', name);
function stopNaming() { $('naming').hidden = true; $('emote-buttons').hidden = false; }
$('naming-stop').onclick = stopNaming;
$('emote-name').onkeydown = e => { if (e.key === 'Escape') stopNaming(); };
$('naming').onsubmit = async e => {
  e.preventDefault();
  // Buttons, the brain and the file system know it under this name
  const to = $('emote-name').value.normalize('NFD').replace(/[\u0300-\u036f]/g, '').trim().replace(/[^A-Za-z0-9_-]+/g, '_').replace(/^_+|_+$/g, '');
  if (naming === 'save') return void await save(to, true);
  if (to === name) return stopNaming();
  const was = name;
  if (!await order({ op: 'rename', name: was, to })) return;
  docs[to] = docs[was]; delete docs[was]; name = to; docs[to].emote.name = to;
  try { sessionStorage.setItem('emote', to); } catch (err) { /* private window */ }
  stopNaming(); refresh();
};
$('delete').onclick = async () => {
  if (!deleting) { $('delete').textContent = t('delete_sure'); deleting = setTimeout(() => { deleting = null; $('delete').textContent = t('delete'); }, 4000); return; }
  clearTimeout(deleting); deleting = null;
  const was = name;
  if (await order({ op: 'delete', name: was })) { delete docs[was]; open(''); toast(t('deleted')(was)); } else refresh();
};
addEventListener('focus', async () => {                 // written by the original Emote Studio, or in another tab
  try { list = await getJson('/sim/emotes'); } catch (e) { return; }
  refresh();
});
addEventListener('beforeunload', e => { if (Object.keys(docs).some(changed)) e.preventDefault(); });

pick(0);
let start0 = '';
try { start0 = sessionStorage.getItem('emote') || ''; } catch (e) { /* private window */ }
await open(list.names.includes(start0) ? start0 : '');
if (!doc) await open('');
requestAnimationFrame(draw);
