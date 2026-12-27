// Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
//
// 3D page of the virtual robot. Python computes everything (robot code, body,
// room); this page draws it, films it for the robot's camera, and is his
// gamepad. Frame: X = front, Y = left, Z = up, meters.
import * as THREE from 'three';
import { OrbitControls } from '/sim/web/vendor/OrbitControls.js';
import { $, lang, startLanguage, t, toast } from '/sim/web/language.js';
import { bend, buildRobot, light, mat, mesh as solid } from '/sim/web/rocky.js';

const TEXT = {
  en: { title: 'Rocky, extended simulator', language: 'Language', name: 'Name', name_help: 'Two or three distinct syllables are recognized best.', renamed: 'He will answer to “Rocky” the next time the Brain starts.', bad_name: 'One word of 2 to 20 letters, please. A hyphen or an apostrophe is fine inside.', name_unsaved: 'Name not saved: ', config: 'Configuration', config_help: 'His pose and his gaits, made in the studio', config_default: 'Default', config_busy: 'Not now: Rocky must stand still.', config_failed: 'Configuration not changed: ', body: 'Body', brain: 'Brain', gait: 'Gait', height: 'Height', tilt: 'Tilt', slip: 'Foot slip', travel: 'Travelled',
    tof: 'Distance sensor', pad: 'Gamepad', camera: 'Camera', cam_room: '3D room', cam_webcam: 'Webcam', person: 'In the room', p_none: 'nobody',
    p_figure: 'Figure', p_webcam: 'You (webcam)', follow: 'Follow', reset: 'Back to center', walk: 'walk', turn: 'turn',
    lost: 'The simulator is not answering. Is it still running in the terminal?', lying: 'lying', standing: 'standing', walking: 'walking', moving: 'moving',
    stopped: 'emergency stop', absent: 'absent', ready: 'ready', driving: 'in control', none: 'none', clear: 'clear',
    stand: 'Stand up / lie down', rocky: 'Hand over to Rocky', halt: 'STOP Rocky', back: 'Take control back', describe: 'Describe',
    estop: 'Emergency stop', arm: 'Re-arm', tripod: 'Tripod', tetrapod: 'Tetrapod', metachronal: 'Metachronal', crossing: 'Obstacle', turbo: 'Turbo',
    curious: 'Curious', stomp: 'Stomp', defensive: 'Defensive', p_height: 'Height', p_tilt: 'Tilt', p_yaw: 'Rotation', p_shift: 'Shift', skin: 'Eye',
    high: 'High steps', studio: 'Leg and gait studio', emote_studio: 'Emote studio', pose0: 'Reset pose', hold: 'hold', not_standing: 'Rocky has to stand up first.', no_brain: 'The brain is not connected: start it with --robot.',
    webcam_refused: 'Webcam not available: ', shutdown: 'Pi shutdown received. Ignored here: this computer stays on.', move_person: 'Double-click the floor to move the person.',
    emote: 'Emote', play: 'Play', playing: 'Playing…', emote_refused: 'Not now: Rocky must stand still, in the neutral pose (key 0).',
    emote_broken: 'This emote cannot be played: its file is damaged. Details in the terminal.', emote_rocky: 'Rocky is in control: take control back first.',
    aggressive_stance: 'Aggressive stance', curious_touch: 'Curious touch', defensive_aggressive: 'Raised pincers', foot_stomp: 'Impatient foot', pee: 'Like a dog', wave: 'Wave' },
  fr: { title: 'Rocky, simulateur étendu', language: 'Langue', name: 'Nom', name_help: 'Deux ou trois syllabes bien distinctes sont mieux reconnues.', renamed: 'Il répondra au nom « Rocky » au prochain démarrage du Brain.', bad_name: 'Il faut un seul mot de 2 à 20 lettres. Un trait d’union ou une apostrophe est permis à l’intérieur.', name_unsaved: 'Nom non enregistré : ', config: 'Configuration', config_help: 'Sa pose et ses allures, réglées dans le studio', config_default: 'Par défaut', config_busy: 'Pas maintenant : Rocky doit être immobile.', config_failed: 'Configuration non changée : ', body: 'Corps', brain: 'Brain', gait: 'Allure', height: 'Hauteur', tilt: 'Inclinaison', slip: 'Glisse des pieds', travel: 'Parcouru',
    tof: 'Capteur de distance', pad: 'Manette', camera: 'Caméra', cam_room: 'Pièce 3D', cam_webcam: 'Webcam', person: 'Dans la pièce', p_none: 'personne',
    p_figure: 'Silhouette', p_webcam: 'Toi (webcam)', follow: 'Suivre', reset: 'Retour au centre', walk: 'marcher', turn: 'tourner',
    lost: 'Le simulateur ne répond plus. Tourne-t-il encore dans le terminal ?', lying: 'couché', standing: 'debout', walking: 'marche', moving: 'en mouvement',
    stopped: 'arrêt d’urgence', absent: 'absent', ready: 'prêt', driving: 'aux commandes', none: 'aucune', clear: 'libre',
    stand: 'Se lever / se coucher', rocky: 'Donner la main à Rocky', halt: 'STOP Rocky', back: 'Reprendre la main', describe: 'Décrire',
    estop: 'Arrêt d’urgence', arm: 'Réarmer', tripod: 'Tripode', tetrapod: 'Tétrapode', metachronal: 'Métachronale', crossing: 'Obstacle', turbo: 'Turbo',
    curious: 'Curieux', stomp: 'Tape du pied', defensive: 'Défensif', p_height: 'Hauteur', p_tilt: 'Inclinaison', p_yaw: 'Rotation', p_shift: 'Translation', skin: 'Œil',
    high: 'Pas hauts', studio: 'Studio pattes et allures', emote_studio: 'Studio émote', pose0: 'Pose neutre', hold: 'maintenir', not_standing: 'Rocky doit d’abord se lever.', no_brain: 'Le Brain n’est pas connecté : lance-le avec --robot.',
    webcam_refused: 'Webcam indisponible : ', shutdown: 'Extinction du Pi reçue. Ignorée ici : cet ordinateur reste allumé.', move_person: 'Double-clique sur le sol pour déplacer la personne.',
    emote: 'Émote', play: 'Jouer', playing: 'En cours…', emote_refused: 'Pas maintenant : Rocky doit être immobile, en pose neutre (touche 0).',
    emote_broken: 'Cette émote ne peut pas être jouée : son fichier est abîmé. Détails dans le terminal.', emote_rocky: 'Rocky est aux commandes : reprends d’abord la main.',
    aggressive_stance: 'Posture agressive', curious_touch: 'Toucher curieux', defensive_aggressive: 'Pinces levées', foot_stomp: 'Pied impatient', pee: 'Comme un chien', wave: 'Salut' },
};
await startLanguage(TEXT, () => {
  for (const o of $('emote').options) o.textContent = t(o.value) || o.value;
  $('eye').alt = t('skin');
  if ($('config').options.length) $('config').options[0].textContent = t('config_default');
});

// ------------------------------------------------------------------ links
// simWs: state, eye image, gamepad, camera images. robotWs: the robot's own
// protocol, for the commands that are not on the gamepad.
let simWs, robotWs, S = null, before = null, tState = 0;
const socket = path => new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}${path}`);
const sendJson = (ws, o) => { if (ws && ws.readyState === 1) ws.send(JSON.stringify(o)); };
const sim = o => sendJson(simWs, o);

function connect() {
  simWs = socket('/sim/ws');
  simWs.binaryType = 'blob';
  simWs.onopen = () => { $('lost').style.display = 'none'; sendPerson(); };
  simWs.onclose = () => { $('lost').style.display = 'grid'; setTimeout(connect, 1000); };
  simWs.onmessage = e => {
    if (typeof e.data === 'string') return onState(JSON.parse(e.data));
    const url = URL.createObjectURL(e.data.slice(1, e.data.size, 'image/jpeg'));   // byte 0 = message kind
    $('eye').onload = () => { URL.revokeObjectURL(url); drawEye(); };
    $('eye').src = url;
  };
}
function connectRobot() {
  robotWs = socket('/ws');
  robotWs.onclose = () => setTimeout(connectRobot, 1500);
}

// ------------------------------------------------------------------ scene
const scene = new THREE.Scene();
scene.background = new THREE.Color('#c9d3da');
const renderer = new THREE.WebGLRenderer({ canvas: $('view'), antialias: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5));
renderer.shadowMap.enabled = true; renderer.shadowMap.autoUpdate = false;      // redrawn when something moves
const camera = new THREE.PerspectiveCamera(45, 1, 0.02, 30);
camera.position.set(1.05, -0.8, 0.62);
const orbit = new OrbitControls(camera, renderer.domElement);
orbit.target.set(0, 0, 0.1);
orbit.maxPolarAngle = Math.PI / 2 - 0.02;
orbit.minDistance = 0.25; orbit.maxDistance = 6;
orbit.enableDamping = true;
orbit.keys = {};

const sun = light(scene);
sun.shadow.mapSize.set(1024, 1024);
const mesh = (geometry, material, x = 0, y = 0, z = 0, parent = scene) => solid(geometry, material, x, y, z, parent);
const upright = g => g.rotateX(Math.PI / 2);     // three.js cylinders stand along Y

function buildRoom(info) {
  const half = info.room, tiles = document.createElement('canvas');
  tiles.width = tiles.height = 256;
  const c = tiles.getContext('2d');
  for (let i = 0; i < 4; i++) { c.fillStyle = (i % 3) ? '#a98f6d' : '#b39a78'; c.fillRect((i % 2) * 128, (i >> 1) * 128, 128, 128); }
  const tex = new THREE.CanvasTexture(tiles);
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping; tex.repeat.set(half * 2, half * 2);    // tiles of 50 cm
  tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 8;
  floor = mesh(new THREE.PlaneGeometry(half * 2, half * 2), mat('#fff', { map: tex }));
  floor.castShadow = false;
  // Walls drawn from inside only: they do not hide the room from the outside view
  const walls = ['#8fa7b5', '#b5a58f', '#9db08f', '#b0929b'];
  walls.forEach((color, k) => {
    const g = new THREE.PlaneGeometry(half * 2, 2.2).rotateX(Math.PI / 2);             // faces -Y
    const w = mesh(g, mat(color), 0, 0, 1.1);
    const a = k * Math.PI / 2;
    w.rotation.z = a; w.position.set(-Math.sin(a) * half, Math.cos(a) * half, 1.1);
    w.castShadow = false;
  });
  // Things worth recognizing on the walls: a door and a window
  mesh(new THREE.BoxGeometry(0.03, 0.8, 2.0), mat('#6d4a30'), half - 0.01, -1.3, 1.0);
  mesh(new THREE.SphereGeometry(0.03), mat('#d8c070'), half - 0.05, -1.62, 1.0);
  mesh(new THREE.BoxGeometry(1.2, 0.03, 0.9), new THREE.MeshBasicMaterial({ color: '#dff1ff' }), 0.4, half - 0.01, 1.3);
  for (const o of info.obstacles) {
    if (o.name === 'ball') mesh(new THREE.SphereGeometry(o.r, 32, 24), mat(o.color), o.x, o.y, o.r);
    else if (o.kind === 'cyl') mesh(upright(new THREE.CylinderGeometry(o.r, o.r * 0.7, o.h, 32)), mat(o.color), o.x, o.y, o.h / 2);
    else mesh(new THREE.BoxGeometry(o.hx * 2, o.hy * 2, o.h), mat(o.color), o.x, o.y, o.h / 2);
  }
}

// ------------------------------------------------------------------ robot
let floor;
const body = new THREE.Group();
let joints = [];
scene.add(body);
const eyeCanvas = document.createElement('canvas');
eyeCanvas.width = eyeCanvas.height = 240;
const eyeTex = new THREE.CanvasTexture(eyeCanvas);
eyeTex.colorSpace = THREE.SRGBColorSpace;
function drawEye() { eyeCanvas.getContext('2d').drawImage($('eye'), 0, 0, 240, 240); eyeTex.needsUpdate = true; eyeSeq++; }

const quat = s => { const r = s.rot; return new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().set(r[0], r[1], r[2], 0, r[3], r[4], r[5], 0, r[6], r[7], r[8], 0, 0, 0, 0, 1)); };

// The brain runs on the same GPU: a picture is drawn only when it differs from the last one.
const FRAME_MS = 1000 / 30, EYE_MS = 200;     // the eye alone: at most 5 pictures per second
let eyeSeq = 0;
/** Says whether numbers changed since the last time it said yes: 0.2 mm, or 0.01 degree. */
function changes() {
  let last = [];
  return now => {
    if (now.length === last.length && now.every((v, i) => Math.abs(v - last[i]) < 2e-4)) return false;
    last = now; return true;
  };
}
const things = () => [...body.position, ...body.quaternion, ...joints.flatMap(([coxa, femur, tibia]) => [coxa.rotation.z, femur.rotation.y, tibia.rotation.y]),
  ...person.position, person.rotation.z, +person.visible, +figure.visible, +board.visible];
const playing = () => person.visible && board.visible;      // the webcam, on its panel

function pose() {
  if (!S || !joints.length) return;
  // One state behind, to move smoothly between two of them (30 per second)
  const k = before ? Math.min(1, (performance.now() - tState) / 33) : 1, from = before || S;
  const mix = (a, b) => a + (b - a) * k;
  body.position.set(...S.pos.map((v, i) => mix(from.pos[i], v)));
  body.quaternion.slerpQuaternions(from.q, S.q, k);
  bend(joints, j => mix(from.joints[j], S.joints[j]));
}

// ------------------------------------------------------------------ person and webcam
const person = new THREE.Group(), figure = new THREE.Group(), board = new THREE.Group();
person.add(figure, board); person.visible = false; scene.add(person);
{
  const cloth = mat('#46637f'), skin = mat('#d9a582'), hair = mat('#3c2a20');
  for (const y of [-0.09, 0.09]) mesh(upright(new THREE.CapsuleGeometry(0.07, 0.68, 6, 16)), mat('#33373f'), 0, y, 0.42, figure);
  mesh(upright(new THREE.CapsuleGeometry(0.16, 0.36, 8, 24)), cloth, 0, 0, 1.08, figure);
  for (const y of [-0.22, 0.22]) mesh(upright(new THREE.CapsuleGeometry(0.045, 0.5, 6, 12)), cloth, 0, y, 1.05, figure);
  mesh(new THREE.SphereGeometry(0.115, 32, 24), skin, 0, 0, 1.52, figure);
  mesh(new THREE.SphereGeometry(0.12, 32, 24, 0, Math.PI * 2, 0, 1.3).rotateX(Math.PI / 2), hair, 0.012, 0, 1.535, figure);
  for (const y of [-0.04, 0.04]) mesh(new THREE.SphereGeometry(0.014), mat('#1b1b1b'), -0.108, y, 1.535, figure);
}
const video = document.createElement('video');
video.muted = video.playsInline = true;
let webcam = null;
async function startWebcam() {
  if (webcam) return true;
  try {
    // Only on localhost or https: a browser rule
    if (!navigator.mediaDevices) throw new Error('http://localhost');
    webcam = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480 }, audio: false });
    video.srcObject = webcam; await video.play();
    const h = 0.9 * video.videoHeight / video.videoWidth;
    board.clear();
    const tex = new THREE.VideoTexture(video); tex.colorSpace = THREE.SRGBColorSpace;
    const g = new THREE.PlaneGeometry(0.9, h).applyMatrix4(new THREE.Matrix4().makeBasis(new THREE.Vector3(0, -1, 0), new THREE.Vector3(0, 0, 1), new THREE.Vector3(-1, 0, 0)));
    mesh(g, new THREE.MeshBasicMaterial({ map: tex, side: THREE.DoubleSide, toneMapped: false }), -0.02, 0, 0.62, board);
    mesh(upright(new THREE.CylinderGeometry(0.012, 0.012, 0.4)), mat('#444'), 0.02, 0, 0.2, board);
    return true;
  } catch (e) { webcam = null; toast(t('webcam_refused') + e.message); return false; }
}
function stopWebcamIfUnused() {
  if (webcam && $('source').value !== 'webcam' && $('person').value !== 'webcam') { webcam.getTracks().forEach(x => x.stop()); webcam = null; }
}
let personAt = [1.4, 0];
function sendPerson() { sim({ type: 'person', x: personAt[0], y: personAt[1], on: $('person').value !== 'none' }); }
$('person').onchange = async e => {
  if (e.target.value === 'webcam' && !await startWebcam()) e.target.value = 'figure';
  figure.visible = e.target.value === 'figure'; board.visible = e.target.value === 'webcam';
  person.visible = e.target.value !== 'none';
  if (person.visible) toast(t('move_person'));
  stopWebcamIfUnused(); sendPerson(); e.target.blur();
};
$('source').onchange = async e => {
  if (e.target.value === 'webcam' && !await startWebcam()) e.target.value = 'room';
  stopWebcamIfUnused(); e.target.blur();
};
$('view').ondblclick = e => {
  const ray = new THREE.Raycaster();
  ray.setFromCamera(new THREE.Vector2(e.clientX / innerWidth * 2 - 1, 1 - e.clientY / innerHeight * 2), camera);
  const hit = floor && ray.intersectObject(floor)[0];
  if (!hit) return;
  personAt = [hit.point.x, hit.point.y];
  if ($('person').value === 'none') { $('person').value = 'figure'; $('person').onchange({ target: $('person') }); } else sendPerson();
};

// ------------------------------------------------------------------ robot camera
// Field of view the brain expects: 113 degrees wide (gaze.HFOV_DEG)
const eyeCam = new THREE.PerspectiveCamera(2 * Math.atan(Math.tan(113 / 2 * Math.PI / 180) * 0.75) * 180 / Math.PI, 4 / 3, 0.004, 20);
eyeCam.position.set(0.1, 0, 0.026);
eyeCam.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(new THREE.Vector3(0, -1, 0), new THREE.Vector3(0, 0, 1), new THREE.Vector3(-1, 0, 0)));
body.add(eyeCam);
const filmRenderer = new THREE.WebGLRenderer({ canvas: document.createElement('canvas'), antialias: true });
filmRenderer.setSize(640, 480, false);
const camCanvas = $('cam'), camCtx = camCanvas.getContext('2d');
const FILM_MS = 100;                         // the brain takes 10 images per second
let encoding = false, ticks = 0, shot = null;
const filmed = changes();
const sendShot = () => { if (shot && S.films && simWs.readyState === 1 && simWs.bufferedAmount < 300000) simWs.send(shot); };
function film() {
  if (!S || !joints.length || encoding) return;
  // Nobody watches, or another page films for the robot: just a preview here
  if (!(S.films && S.viewers) && ticks++ % 5) return;
  const live = $('source').value === 'webcam' && webcam;
  if (!live && document.hidden) pose();
  if (!live && !playing() && !filmed(things()) && shot) return sendShot();      // same picture: the last one again
  if (live) {
    // Cropped to 4:3, not mirrored: what a camera in front of you sees
    const w = video.videoWidth, h = video.videoHeight, cw = Math.min(w, h * 4 / 3), ch = cw * 0.75;
    if (w) camCtx.drawImage(video, (w - cw) / 2, (h - ch) / 2, cw, ch, 0, 0, 640, 480);
  } else {
    scene.updateMatrixWorld();
    filmRenderer.render(scene, eyeCam);
    camCtx.drawImage(filmRenderer.domElement, 0, 0);
  }
  encoding = true;
  camCanvas.toBlob(b => { encoding = false; shot = b; sendShot(); }, 'image/jpeg', 0.82);
}
// Timer in a worker: a page timer drops to 1 per second when the tab is hidden,
// and the brain must still see while you look at another window.
new Worker(URL.createObjectURL(new Blob([`setInterval(() => postMessage(0), ${FILM_MS})`], { type: 'text/javascript' }))).onmessage = film;

// ------------------------------------------------------------------ gamepad
const held = new Map();      // button -> set of the things that hold it (mouse, key, gamepad)
function press(name, who, down) {
  const s = held.get(name) || held.set(name, new Set()).get(name), was = s.size > 0;
  if (down) s.add(who); else s.delete(who);
  if (was !== s.size > 0) sim({ type: 'button', name, down: s.size > 0 });
}
function tap(...names) { names.forEach(n => press(n, 'tap', true)); setTimeout(() => [...names].reverse().forEach(n => press(n, 'tap', false)), 60); }

const robot = o => sendJson(robotWs, o);
const needStand = f => () => { if (S && !S.standing) toast(t('not_standing')); else f(); };
const handOver = needStand(() => { if (!S.brain) toast(t('no_brain')); else tap('L1', 'B'); });
// [text, key shown, what it does, option]. { pad } = held gamepad button.
const GROUPS = [
  [['stand', 'Enter', () => tap('L3'), { css: 'main' }], ['rocky', 'K', () => S && S.autonomous ? tap('-') : handOver(), { id: 'b-rocky' }],
    ['halt', 'Space', () => tap('A'), { id: 'b-halt', css: 'stop' }], ['describe', 'X', () => tap('X'), { id: 'b-describe' }],
    ['estop', 'Esc', () => robot({ cmd: S && !S.armed ? 'arm' : 'emergency_stop' }), { id: 'b-estop', css: 'stop' }]],
  [['tripod', '1', () => tap('left'), { gait: 'tripod' }], ['tetrapod', '2', () => tap('up'), { gait: 'tetrapod' }],
    ['metachronal', '3', () => tap('right'), { gait: 'metachronal' }], ['high', '4', () => tap('L1', 'down'), { id: 'b-high' }],
    ['stomp', '5', needStand(() => tap('B'))], ['defensive', '6', needStand(() => tap('A')), { id: 'b-defensive' }], ['skin', '7', () => robot({ cmd: 'next_skin' })],
    ['pose0', '0', () => tap('+')]],
  [['crossing', 'C', null, { pad: 'X', id: 'b-crossing' }], ['turbo', 'Shift', null, { pad: 'R3' }], ['curious', 'V', null, { pad: 'Y' }],
    ['p_height', 'U', null, { pad: 'L1' }], ['p_tilt', 'I', null, { pad: 'L2' }], ['p_yaw', 'O', null, { pad: 'R1' }], ['p_shift', 'P', null, { pad: 'R2' }]],
];
const KEY = { Enter: 'Enter', Space: 'Space', Esc: 'Escape', Shift: 'ShiftLeft' };
const keys = {};
for (const group of GROUPS) {
  const row = document.createElement('div'); row.className = 'group';
  for (const [text, key, run, o = {}] of group) {
    const b = document.createElement('button');
    b.innerHTML = `<span></span><kbd></kbd>`;
    b.firstChild.dataset.t = text; b.firstChild.textContent = t(text); b.lastChild.textContent = key;
    if (o.id) b.id = o.id; if (o.css) b.classList.add(o.css); if (o.gait) b.dataset.gait = o.gait;
    const code = KEY[key] || (/\d/.test(key) ? 'Digit' + key : 'Key' + key);
    if (o.pad) {
      b.dataset.title = 'hold'; b.title = t('hold');
      const hold = (who, down) => { press(o.pad, who, down); b.classList.toggle('on', held.get(o.pad).size > 0); };
      b.onpointerdown = e => { b.setPointerCapture(e.pointerId); hold('mouse', true); };
      b.onpointerup = b.onpointercancel = b.onlostpointercapture = () => hold('mouse', false);
      keys[code] = down => hold('key', down);
    } else {
      b.onclick = () => { run(); b.blur(); };
      keys[code] = down => { if (down) run(); };
    }
    row.append(b);
  }
  $('buttons').append(row);
}

// Sticks: like the real gamepad, up = -1
const sticks = { mouse: [0, 0, 0, 0], key: [0, 0, 0, 0], pad: [0, 0, 0, 0] };
for (const [id, at] of [['left', 0], ['right', 2]]) {
  const el = $(id);
  const set = (x, y) => { sticks.mouse[at] = x; sticks.mouse[at + 1] = y; };
  const move = e => {
    if (!el.hasPointerCapture(e.pointerId)) return;
    const r = el.getBoundingClientRect(), x = (e.clientX - r.left - r.width / 2) / 40, y = (e.clientY - r.top - r.height / 2) / 40, n = Math.max(1, Math.hypot(x, y));
    set(x / n, y / n);
  };
  el.onpointerdown = e => { el.setPointerCapture(e.pointerId); move(e); };
  el.onpointermove = move;
  el.onpointerup = el.onpointercancel = () => set(0, 0);
}
const STICK_KEYS = { KeyW: [1, -1], KeyS: [1, 1], KeyA: [0, -1], KeyD: [0, 1], ArrowLeft: [2, -1], ArrowRight: [2, 1], ArrowUp: [3, -1], ArrowDown: [3, 1] };
const down = new Set();
function onKey(e, isDown) {
  if (e.metaKey || e.ctrlKey || e.altKey || /SELECT|INPUT/.test(e.target.tagName)) return;
  if (STICK_KEYS[e.code]) {
    if (isDown) down.add(e.code); else down.delete(e.code);
    sticks.key = [0, 0, 0, 0];
    for (const c of down) { const [i, v] = STICK_KEYS[c]; sticks.key[i] = Math.max(-1, Math.min(1, sticks.key[i] + v)); }
  } else if (keys[e.code]) { if (!e.repeat) keys[e.code](isDown); } else return;
  e.preventDefault();
}
addEventListener('keydown', e => onKey(e, true));
addEventListener('keyup', e => onKey(e, false));
function releaseKeys() {
  down.clear(); sticks.key = [0, 0, 0, 0]; sticks.mouse = [0, 0, 0, 0];
  for (const [name, s] of held) for (const who of [...s]) if (who !== 'pad' && who !== 'tap') press(name, who, false);
  document.querySelectorAll('#buttons button[title]').forEach(b => b.classList.remove('on'));
}
addEventListener('blur', releaseKeys);

// A Bluetooth or USB gamepad on this computer. Buttons by position, with the
// Nintendo names of pad_mapping.py: bottom = B, right = A, left = Y, top = X.
const PAD = ['B', 'A', 'Y', 'X', 'L1', 'R1', 'L2', 'R2', '-', '+', 'L3', 'R3', 'up', 'down', 'left', 'right', null, 'square'];
let padName = null;
function readPad() {
  const g = [...navigator.getGamepads()].find(p => p && p.connected);
  padName = g ? g.id.replace(/\s*\(.*/, '') : null;
  sticks.pad = g ? [0, 1, 2, 3].map(i => { const v = g.axes[i] || 0; return Math.abs(v) < 0.08 ? 0 : v; }) : [0, 0, 0, 0];
  PAD.forEach((name, i) => { if (name) press(name, 'pad', !!(g && g.buttons[i] && g.buttons[i].pressed)); });
}
let sentAt = 0, sentZero = true;
setInterval(() => {
  readPad();
  const v = [0, 1, 2, 3].map(i => Math.max(-1, Math.min(1, sticks.mouse[i] + sticks.key[i] + sticks.pad[i])));
  for (const [id, at] of [['left', 0], ['right', 2]]) $(id).firstElementChild.style.transform = `translate(${v[at] * 34}px, ${v[at + 1] * 34}px)`;
  const zero = !v.some(Boolean), now = performance.now();
  if (now - sentAt < 50 || (zero && sentZero)) return;
  sim({ type: 'sticks', lx: v[0], ly: v[1], rx: v[2], ry: v[3] });
  sentAt = now; sentZero = zero;
}, 16);

// ------------------------------------------------------------------ leg and gait configurations, made in the studio
let configs = null, changingConfig = false;
async function loadConfigs() {
  try { configs = await (await fetch('/sim/configurations')).json(); } catch (e) { return; }
  showConfigs();
}
function showConfigs() {
  if (!configs) return;
  $('config').replaceChildren(new Option(t('config_default'), ''), ...configs.list.map(c => new Option(c.name, c.name)));
  $('config').value = configs.active || '';
}
$('config').onchange = async e => {
  e.target.blur(); changingConfig = true; e.target.disabled = true;
  try {
    const r = await fetch('/sim/configurations', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ op: 'use', name: e.target.value || null }) }), answer = await r.json();
    if (!r.ok) toast(answer.refused === 'config_busy' ? t('config_busy') : t('config_failed') + (answer.refused || answer.error));
  } catch (err) { toast(t('config_failed') + err.message); }
  changingConfig = false; e.target.disabled = false;
  loadConfigs();
};
addEventListener('focus', loadConfigs);

// ------------------------------------------------------------------ emotes
// robot/emotes/, where the emote studios save: read again when this page comes back in front
async function loadEmotes() {
  let names;
  try { names = (await (await fetch('/sim/emotes')).json()).names; } catch (e) { return; }
  const select = $('emote'), was = select.value;
  if (names.join() === [...select.options].map(o => o.value).join()) return;
  select.replaceChildren(...names.map(n => new Option(t(n) || n, n)));
  if (names.includes(was)) select.value = was;
}
addEventListener('focus', loadEmotes);
$('emote').onpointerdown = loadEmotes;
$('emote').onchange = e => e.target.blur();
$('play').onclick = e => {
  e.currentTarget.blur();
  if (!S || !$('emote').value) return;
  if (S.autonomous) toast(t('emote_rocky')); else if (!S.standing) toast(t('not_standing')); else sim({ type: 'emote', name: $('emote').value });
};

// ------------------------------------------------------------------ status
let seen = null, following = true;
$('follow').onclick = e => { following = !following; e.currentTarget.classList.toggle('on', following); };
$('reset').onclick = () => sim({ type: 'reset' });
function show(id, text, css = '') { const e = $(id); if (e.textContent !== text) e.textContent = text; e.className = css; }
function onState(s) {
  s.q = quat(s);
  // Moved by "back to center": no travel through the room
  before = S && Math.hypot(s.pos[0] - S.pos[0], s.pos[1] - S.pos[1]) < 0.2 ? S : null;
  S = s; tState = performance.now();
  person.position.set(s.person.x, s.person.y, 0);
  person.rotation.z = Math.atan2(s.person.y - s.pos[1], s.person.x - s.pos[0]);     // always faces Rocky
  show('s-body', t(!s.armed ? 'stopped' : s.walking ? 'walking' : s.busy ? 'moving' : s.standing ? 'standing' : 'lying'), s.armed ? (s.standing ? 'ok' : '') : 'bad');
  show('s-brain', t(s.autonomous ? 'driving' : s.brain ? 'ready' : 'absent'), s.autonomous ? 'warm' : s.brain ? 'ok' : '');
  show('s-gait', TEXT[lang][s.gait] || s.gait);
  show('s-height', `${Math.round(s.pos[2] * 1000)} mm`);
  show('s-tilt', `${(Math.acos(Math.min(1, s.rot[8])) * 180 / Math.PI).toFixed(1)}°`);
  show('s-slip', `${Math.round(s.slip)} mm/s`, s.slip > 60 ? 'bad' : '');
  show('s-travel', `${s.travel.toFixed(2)} m`);
  show('s-pad', padName || t('none'), padName ? 'ok' : '');
  document.querySelectorAll('.tof').forEach(e => { e.hidden = !s.tof_fitted; });
  if (s.tof_fitted) $('s-tof').textContent = s.tof === null ? t('clear') : `${s.tof} mm`;
  $('b-rocky').firstChild.textContent = t(s.autonomous ? 'back' : 'rocky');
  $('b-rocky').classList.toggle('on', s.autonomous);
  for (const id of ['b-halt', 'b-describe']) $(id).hidden = !s.autonomous;
  for (const id of ['b-defensive', 'b-crossing']) $(id).hidden = s.autonomous;        // same buttons as the two above
  $('b-estop').firstChild.textContent = t(s.armed ? 'estop' : 'arm');
  if (configs && !changingConfig && (configs.active || null) !== s.configuration) { configs.active = s.configuration; loadConfigs(); }      // chosen in the studio
  $('b-high').classList.toggle('on', s.high_step);
  document.querySelectorAll('[data-gait]').forEach(b => b.classList.toggle('on', b.dataset.gait === s.gait));
  $('play').disabled = !!s.emote; $('play').title = t(s.emote ? 'playing' : 'play'); $('play').setAttribute('aria-label', $('play').title);
  if (seen) for (const n of ['shutdown', 'emote_refused', 'emote_broken']) if ((s.notices[n] || 0) > (seen[n] || 0)) toast(t(n));
  seen = { ...s.notices };
}

let drawnAt = 0, eyeAt = 0, eyeDrawn = 0;
const moved = changes(), looked = changes();
function draw(now = 0) {
  requestAnimationFrame(draw);
  if (now - drawnAt < FRAME_MS - 4) return;      // -4: screens do not refresh exactly on time
  const w = innerWidth, h = innerHeight, size = renderer.getSize(new THREE.Vector2());
  if (size.x !== w || size.y !== h) { renderer.setSize(w, h, false); camera.aspect = w / h;
    camera.setViewOffset(w, h, 0, Math.min(h * 0.12, 100), w, h); }      // Rocky above the controls
  pose();
  if (following) {
    const move = new THREE.Vector3(body.position.x, body.position.y, 0.1).sub(orbit.target).multiplyScalar(0.12);
    orbit.target.add(move); camera.position.add(move);
  }
  sun.target.position.set(body.position.x, body.position.y, 0);
  sun.position.set(body.position.x + 0.8, body.position.y - 1.1, 2.6);
  orbit.update();
  const shadows = moved(things()), view = looked([...camera.position, ...camera.quaternion, w, h]);
  const eye = eyeSeq !== eyeDrawn && now - eyeAt > EYE_MS;
  if (!shadows && !view && !eye && !playing()) return;
  if (shadows) renderer.shadowMap.needsUpdate = true;
  drawnAt = now;
  if (eyeSeq !== eyeDrawn) { eyeDrawn = eyeSeq; eyeAt = now; }
  renderer.render(scene, camera);
}

const info = await (await fetch('/sim/scene')).json();
buildRoom(info);
connect(); connectRobot(); loadEmotes(); loadConfigs();
({ joints } = await buildRobot(info, body, new THREE.MeshBasicMaterial({ map: eyeTex, toneMapped: false })));
draw();
