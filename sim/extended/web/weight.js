// Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
// SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
//
// "With his real weight", in the two studios: what the pose, the gait or the
// emote on the screen becomes with gravity, contacts and servo torque
// (sim/extended/physics.py), played on the same 3D model.
import * as THREE from 'three';
import { $, t, toast } from '/sim/web/language.js';
import { bend } from '/sim/web/rocky.js';
import { BAD, M, OK, send, WARM } from '/sim/web/kit.js';

const TEXT = {
  en: { weigh: 'Test with his real weight', weigh_help: 'Gravity, contacts and the force of the servos: does he hold?', weighing: 'Computing…', weigh_close: 'Close the test (Esc)', weigh_play: 'Play or pause (Space)', weigh_speed: 'Speed',
    w_holds: 'He holds.', w_strain: (leg, joint) => `He holds, but one servo works hard: ${leg}, ${joint}.`, w_slides: leg => `He holds, but a foot slides: ${leg}.`, w_skids: 'He holds, but his feet slide: he moves less than asked.', w_sagged: s => `He sags after ${s}\u00a0s.`, w_tipped: s => `He tips over after ${s}\u00a0s.`, w_fell: s => `He falls after ${s}\u00a0s.`,
    w_tilt: 'Away from the planned tilt', w_drop: 'Below the planned height', w_slip: 'Longest slide of a foot', w_load: 'Hardest working servo', w_way: 'Distance walked', w_turn: 'Turn made', w_asked: p => `${p}\u00a0% of what is asked`, w_limit: p => `${p}\u00a0% of its limit`,
    weigh_note: 'Orange to red: servos that work hard. His weight and the limits of the servos are estimates, not measured on a robot.', weight_failed: 'The test stopped before its end. The terminal says why.', weigh_missing: 'This test needs PyBullet, which is not installed. In a terminal, from the folder of the project, then click the button again:', weigh_copy: 'Copy', weigh_copied: 'Command copied.' },
  fr: { weigh: 'Tester avec son vrai poids', weigh_help: 'Gravité, contacts et force des servos : est-ce qu’il tient ?', weighing: 'Calcul…', weigh_close: 'Fermer le test (Échap)', weigh_play: 'Lire ou mettre en pause (Espace)', weigh_speed: 'Vitesse',
    w_holds: 'Il tient.', w_strain: (leg, joint) => `Il tient, mais un servo force : ${leg}, ${joint}.`, w_slides: leg => `Il tient, mais un pied glisse : ${leg}.`, w_skids: 'Il tient, mais ses pieds glissent : il avance moins que demandé.', w_sagged: s => `Il s’affaisse au bout de ${s}\u00a0s.`, w_tipped: s => `Il bascule au bout de ${s}\u00a0s.`, w_fell: s => `Il tombe au bout de ${s}\u00a0s.`,
    w_tilt: 'Écart d’inclinaison', w_drop: 'Affaissement', w_slip: 'Plus longue glissade d’un pied', w_load: 'Servo le plus sollicité', w_way: 'Distance parcourue', w_turn: 'Rotation faite', w_asked: p => `${p}\u00a0% de ce qui est demandé`, w_limit: p => `${p}\u00a0% de sa limite`,
    weigh_note: 'De l’orange au rouge : les servos qui forcent. Son poids et les limites des servos sont des estimations, pas des mesures sur un robot.', weight_failed: 'Le test s’est arrêté avant la fin. Le terminal dit pourquoi.', weigh_missing: 'Ce test a besoin de PyBullet, qui n’est pas installé. Dans un terminal, depuis le dossier du projet, puis clique de nouveau sur le bouton :', weigh_copy: 'Copier', weigh_copied: 'Commande copiée.' },
};
/** The texts of a page, with the ones of this test. */
export const withWeight = texts => Object.fromEntries(Object.entries(texts).map(([lang, own]) => [lang, { ...TEXT[lang], ...own }]));

const HARD = 0.6, FAR = 0.85, SLIDE_MM = 10;     // share of the limit, share of the way asked
const RAISE = 100;                  // pixels: the picture goes up, above the panel
const PANEL = `
  <div class="verdict"><b id="w-verdict" role="status"></b><button id="w-close" data-title="weigh_close">✕</button></div>
  <div id="w-player">
    <button id="w-run" class="main" data-title="weigh_play"><svg viewBox="0 0 12 12" aria-hidden="true"><path class="go" d="M2.5 1v10l8-5z"/><path class="pause" d="M2 1h3v10H2zM7 1h3v10H7z"/></svg></button>
    <input type="range" id="w-scrub" min="0" step="1" aria-label="time"><span id="w-count"></span>
    <select id="w-speed" data-title="weigh_speed"><option value="1">×1</option><option value="0.5">×½</option><option value="0.25">×¼</option><option value="0.1">×0,1</option></select>
  </div>
  <dl id="w-values"></dl>
  <p class="hint" id="w-note"></p>
  <div id="w-missing" hidden><code id="w-command"></code><button id="w-copy" data-t="weigh_copy"></button></div>`;

/** Fills the panel #weight. on: the 3D scene and model of the page. asked(): what
 *  to test, for physics.py. back(): draws the page again once the test is closed. */
export function weightTest({ camera, orbit, sun, body, joints, parts, ground }, asked, back) {
  const panel = $('weight');
  panel.innerHTML = PANEL;
  let open = false, film = null, at = 0, playing = false, turn = 0, raised = false;
  const moved = new THREE.Vector3(), tint = new THREE.Color(), amber = new THREE.Color('#a85f00'), red = new THREE.Color('#d0281a');
  const quaternion = f => f.q ||= new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().set(...f.rot.slice(0, 3), 0, ...f.rot.slice(3, 6), 0, ...f.rot.slice(6), 0, 0, 0, 0, 1));
  const place = new THREE.Vector3(), next = new THREE.Vector3();

  function follow(x, y) {                                // the camera and the sun go with him
    const d = next.set(x, y, 0).sub(moved);
    for (const o of [camera.position, orbit.target, sun.position, sun.target.position]) o.add(d);
    moved.add(d);
  }
  function show() {
    const n = film.frames.length - 1, k = Math.min(n, Math.floor(at)), a = film.frames[k], b = film.frames[Math.min(n, k + 1)], mix = at - k;
    place.fromArray(a.pos).lerp(next.fromArray(b.pos), mix).multiplyScalar(M);
    body.position.copy(place); body.quaternion.copy(quaternion(a)).slerp(quaternion(b), mix);
    bend(joints, j => a.joints[j] + (b.joints[j] - a.joints[j]) * mix);
    follow(place.x, place.y);
    parts.forEach((leg, i) => leg.forEach((m, j) => {
      const load = a.load[i * 3 + j];
      m.material.emissive.copy(load < HARD / 2 ? tint.set('#000') : load < HARD ? tint.set('#000').lerp(amber, load / HARD * 2 - 1) : tint.copy(amber).lerp(red, Math.min(1, (load - HARD) / (1 - HARD))));
    }));
    ground.show(a, a.margin < 5 ? BAD : a.margin < 20 ? WARM : OK);
    $('w-scrub').value = Math.round(at); $('w-count').textContent = seconds(at / film.fps);
    $('w-run').classList.toggle('on', playing);
  }
  const number = (v, digits = 0) => v.toLocaleString(document.documentElement.lang, { minimumFractionDigits: digits, maximumFractionDigits: digits });
  const seconds = s => `${number(s, 1)}\u00a0s`;

  function write() {                                     // also when the language changes
    if (!open) return;
    const missing = film && film.missing, tested = film && !missing;
    $('w-missing').hidden = !missing; $('w-player').hidden = $('w-values').hidden = !tested;
    $('w-note').textContent = missing ? t('weigh_missing') : tested ? t('weigh_note') : '';
    if (missing) $('w-command').textContent = missing;
    $('w-verdict').className = '';
    $('w-verdict').textContent = tested || missing ? t('weigh') : t('weighing');
    if (!tested) return;
    const { verdict, when, walked, load, loaded: [leg, joint], slip, slipping } = film, done = walked ? Math.min(...Object.values(walked)) : 1;
    const [text, cls] = verdict !== 'holds' ? [t(`w_${verdict}`)(number(when, 1)), 'bad']
      : done < FAR ? [t('w_skids'), 'warm']
      : film.kind !== 'gait' && slip >= SLIDE_MM ? [t('w_slides')(t(slipping)), 'warm']
      : film.kind === 'pose' && load >= HARD ? [t('w_strain')(t(leg), t(joint)), 'warm'] : [t('w_holds'), 'ok'];
    $('w-verdict').textContent = text; $('w-verdict').className = cls;
    const values = [['w_tilt', `${number(film.tilt, 1)}°`], ['w_drop', `${number(film.drop)}\u00a0mm`]];
    if (walked) for (const [key, share] of Object.entries(walked)) values.push([`w_${key}`, t('w_asked')(number(share * 100))]);
    else values.push(['w_slip', `${number(slip)}\u00a0mm` + (slip >= SLIDE_MM ? ` (${t(slipping)})` : '')]);
    values.push(['w_load', `${t('w_limit')(number(Math.min(1, load) * 100))} (${t(leg)}, ${t(joint)})`]);
    $('w-values').replaceChildren(...values.flatMap(([name, value]) => {
      const dt = document.createElement('dt'), dd = document.createElement('dd');
      dt.textContent = t(name); dd.textContent = value; return [dt, dd];
    }));
  }
  function close() {
    if (!open) return;
    open = false; film = null; turn++;
    follow(0, 0);
    if (raised) camera.clearViewOffset();
    raised = false;
    document.body.classList.remove('weighing'); panel.hidden = true; $('left').inert = false;
    back();
  }
  async function start() {
    const mine = ++turn, data = asked();
    open = true; film = null; playing = false;
    document.body.classList.add('weighing'); panel.hidden = false; $('left').inert = true;
    if (!camera.view?.enabled) { raised = true; camera.setViewOffset(innerWidth, innerHeight, 0, RAISE, innerWidth, innerHeight); }
    write();
    let r;
    try { r = await send('/sim/physics', data); } catch (e) { if (mine === turn) { toast(e.message); close(); } return; }
    if (mine !== turn) return;                           // closed meanwhile
    film = { ...r, kind: data.kind }; at = 0;
    if (r.frames) { playing = true; $('w-scrub').max = r.frames.length - 1; show(); }
    write();
  }
  const run = on => { if (!film?.frames) return; if (on && at >= film.frames.length - 1) at = 0; playing = on; show(); };
  const jump = k => { if (!film?.frames) return; playing = false; at = Math.max(0, Math.min(film.frames.length - 1, k)); show(); };
  $('weigh').onclick = e => { e.currentTarget.blur(); start(); };
  $('w-close').onclick = close;
  $('w-run').onclick = e => { e.currentTarget.blur(); run(!playing); };
  $('w-scrub').oninput = () => jump(+$('w-scrub').value);
  $('w-speed').onchange = e => e.target.blur();
  $('w-copy').onclick = async () => { try { await navigator.clipboard.writeText(film.missing); toast(t('weigh_copied')); } catch (e) { getSelection().selectAllChildren($('w-command')); } };
  addEventListener('keydown', e => {                     // before the page, whose keys are for what is hidden
    if (!open) return;
    e.stopImmediatePropagation();
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.code === 'Escape') close();
    else if (e.target.closest?.('input, select') && e.code !== 'Space') return;
    else if (e.code === 'Space' && e.target.tagName !== 'BUTTON') run(!playing);
    else if (e.code === 'ArrowLeft') jump(Math.ceil(at) - 1);
    else if (e.code === 'ArrowRight') jump(Math.floor(at) + 1);
    else return;
    e.preventDefault();
  }, true);

  return {
    get open() { return open; },
    get busy() { return open && !film; },                // computing: leave it the processor, 3D without a graphics card takes all of it
    write,
    draw(dt) {
      if (!playing) return;
      at = Math.min(film.frames.length - 1, at + dt * $('w-speed').value * film.fps);
      if (at >= film.frames.length - 1) playing = false;
      show();
    },
  };
}
