# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Local Rocky body interface (English / French): adjust the settings, click "Generate", download the parts.
Run: python cad/ui.py  ->  http://127.0.0.1:7860"""
import os, json, threading, queue, locale
import gradio as gr
import generate as G

D = G.defaults()
C = G.current()
LANG_FILE = os.path.join(G.BUILD, 'ui_lang.txt')
INSTAGRAM = ('@_deadpohl_', 'https://www.instagram.com/_deadpohl_/')
GITHUB = ('github.com/deadpohl', 'https://github.com/deadpohl')
DARK_JS = """() => { const u = new URL(window.location); if (u.searchParams.get('__theme') !== 'dark') { u.searchParams.set('__theme', 'dark'); window.location.replace(u); } }"""
CSS = """
.credits { text-align: right; font-size: 0.85em; opacity: 0.75; white-space: nowrap; }
.credits a { text-decoration: none; }
.credits a:hover { text-decoration: underline; opacity: 1; }
"""
def credits(lang):
    by = 'par' if lang == 'fr' else 'by'
    return (f'<div class="credits">Rocky, {by} <a href="{INSTAGRAM[1]}" target="_blank">{INSTAGRAM[0]}</a>'
            f' · <a href="{GITHUB[1]}" target="_blank">{GITHUB[0]}</a></div>')

def initial_lang():
    try: return open(LANG_FILE, encoding='utf-8').read().strip() or 'en'
    except Exception:
        loc = (locale.getlocale()[0] or '').lower()
        return 'fr' if loc.startswith(('fr', 'french')) else 'en'

# groups: (French title, English title, [(key, sub-key/index, French label, English label, min, max, step, French help, English help)])
GROUPS = [
 ('Pattes', 'Legs', [
  ('FEMUR_LENGTH', None, 'Fémur : entraxe genou → cheville (mm)', 'Femur: knee → ankle axis distance (mm)', 90, 126, 0.5, 'plage testée 90 → 126', 'tested range 90 → 126'),
  ('TIBIA_LENGTH', None, 'Tibia : entraxe cheville → bout du pied (mm)', 'Tibia: ankle axis → foot tip (mm)', 145, 195, 0.5, 'plage testée 145 → 195', 'tested range 145 → 195')]),
 ("Jeux d'impression", 'Print clearances', [
  ('SERVO_CLR', None, 'Jeu par côté dans les poches de servo (coxa, fémur)', 'Clearance per side in servo pockets (coxa, femur)', 0, 0.8, 0.05, '', ''),
  ('SHELL_CLR', None, 'Jeu coque / base', 'Shell / base clearance', 0, 0.8, 0.05, '', ''),
  ('BEARING_SEAT_CLR', None, 'Jeu sur le Ø des logements de roulement', 'Bearing seat Ø clearance', 0, 0.5, 0.05, '', '')]),
 ('Visserie', 'Screws', [
  ('PIVOT_TAP_D', None, 'Avant-trou des vis M5 de pivot (Ø mm)', 'M5 pivot screw pilot hole (Ø mm)', 3.8, 4.6, 0.05, '4,2 standard ; 4,0 plus serré', '4.2 standard; 4.0 tighter'),
  ('SERVO_PILOT_D', None, 'Avant-trou des vis M3 (Ø mm)', 'M3 screw pilot hole (Ø mm)', 2.2, 3.0, 0.05, '', '')]),
 ('Câbles', 'Cables', [
  ('CABLE_SLOT', 0, 'Fente câble : longueur (mm)', 'Cable slot: length (mm)', 10, 30, 0.5, '3 nappes de servo + capteur', '3 servo leads + sensor'),
  ('CABLE_SLOT', 1, 'Fente câble : largeur (mm)', 'Cable slot: width (mm)', 4, 12, 0.5, '', '')]),
 ('Coque et clips', 'Shell and clips', [
  ('SHELL_T', None, 'Épaisseur de la coque (mm)', 'Shell wall thickness (mm)', 1.6, 3.0, 0.1, 'non testé hors de 2,2', 'untested except 2.2'),
  ('LATCH', 'width', 'Largeur des clips (mm)', 'Clip width (mm)', 8, 16, 0.5, '', ''),
  ('LATCH', 'z_hook', 'Hauteur du crochet (mm)', 'Hook height (mm)', 26, 36, 0.5, '', '')]),
 ('Écran, caméra, interrupteur', 'Screen, camera, switch', [
  ('SCREEN', 'd_pocket', 'Écran : Ø du logement (mm)', 'Screen: pocket Ø (mm)', 30, 45, 0.1, 'GC9A01 1,28" : 38,4', 'GC9A01 1.28": 38.4'),
  ('SCREEN', 'd_view', 'Écran : Ø visible (mm)', 'Screen: visible Ø (mm)', 25, 40, 0.1, '', ''),
  ('SCREEN', 'module_t', 'Écran : épaisseur vitre + PCB (mm)', 'Screen: glass + PCB thickness (mm)', 3, 8, 0.1, '', ''),
  ('Z_CAM', None, 'Hauteur de la fenêtre caméra (mm)', 'Camera window height (mm)', 15, 32, 0.5, '', ''),
  ('SWITCH_D', None, "Ø de l'interrupteur (mm)", 'Switch Ø (mm)', 12, 24, 0.5, '', '')]),
 ('Capuchon de pied (TPU)', 'Foot cap (TPU)', [
  ('CAP', 'sensor_clr', 'Jeu = épaisseur du capteur de pression (mm)', 'Clearance = pressure sensor thickness (mm)', 0, 2, 0.1, '', ''),
  ('CAP', 'wall', 'Épaisseur de paroi (mm)', 'Wall thickness (mm)', 1.2, 4, 0.1, '', ''),
  ('CAP', 'height', 'Hauteur couverte (mm)', 'Covered height (mm)', 15, 40, 1, '', ''),
  ('CAP', 'screw_from_top', 'Vis : distance depuis le haut (mm)', 'Screw: distance from top (mm)', 4, 15, 0.5, '', '')]),
 ('Base en 3 morceaux (imprimante 254 × 254)', '3-part base (254 × 254 printer)', [
  ('SPLIT', 'dx', 'Coupe avant / arrière, depuis le centre (mm)', 'Front / rear cut, from center (mm)', 25, 55, 0.5, '', ''),
  ('SPLIT', 'dy', 'Coupe gauche / droite, depuis le centre (mm)', 'Left / right cut, from center (mm)', 18, 34, 0.5, "évite l'interrupteur", 'clears the switch'),
  ('SPLIT', 'gap', 'Jeu de collage par face (mm)', 'Glue gap per face (mm)', 0, 0.3, 0.05, '', '')]),
 ('Servos (avancé : format standard 40 × 20)', 'Servos (advanced: standard 40 × 20 size)', [
  ('DS3218', 'bottom_to_tab', 'Servo hanche / cheville : fond → dessous des pattes (mm)', 'Hip / ankle servo: bottom → underside of tabs (mm)', 20, 35, 0.1, 'DS3218 : 27,5 mesuré', 'DS3218: 27.5 measured'),
  ('DS3218', 'bottom_to_horn_top', 'Servo hanche / cheville : fond → dessus du palonnier (mm)', 'Hip / ankle servo: bottom → top of horn (mm)', 40, 55, 0.1, 'DS3218 : 47,5', 'DS3218: 47.5'),
  ('SER0066', 'bottom_to_tab', 'Servo genou : fond → dessous des pattes (mm)', 'Knee servo: bottom → underside of tabs (mm)', 25, 38, 0.1, 'SER0066 : 32 (pièces coxa simples)', 'SER0066: 32 (plain coxa parts)')]),
 ('Porte-stylo (option traceur)', 'Pen holder (plotter option)', [
  ('PEN', 'd_max', 'Ø maximal du stylo (mm)', 'Largest pen Ø (mm)', 6, 16, 0.5, 'tout stylo plus fin tient dans le V', 'any thinner pen sits in the V'),
  ('PEN', 'y', "Stylo : décalage depuis l'axe (mm, - = à droite)", 'Pen: offset from the axis (mm, - = right)', -34, 34, 0.5, 'hors du champ de la caméra', 'out of the camera view'),
  ('PEN', 'travel', 'Course de pression (mm)', 'Pressure travel (mm)', 3, 10, 0.5, '', ''),
  ('PEN', 'guide', 'Hauteur du guide (mm)', 'Guide height (mm)', 22, 40, 1, 'plus haut = moins de jeu, corps plus haut', 'taller = less wobble, body higher'),
  ('PEN', 'clr', 'Jeu par côté chariot / guide (mm)', 'Clearance per side, carriage / guide (mm)', 0.05, 0.5, 0.05, '', '')]),
 ("Pose de l'assemblage", 'Assembly pose', [
  ('POSE', 'femur', 'Lever du fémur (°)', 'Femur lift (°)', 0, 90, 1, '', ''),
  ('POSE', 'knee', 'Pli du genou (°)', 'Knee bend (°)', 0, 120, 1, '', '')]),
]
FLAT = [f for g in GROUPS for f in g[2]]

T = {  # interface texts
 'fr': dict(title='# Rocky : générateur de pièces', intro='Règle les paramètres, clique **Générer** : seules les pièces concernées sont recalculées, '
            'leur numéro de version augmente automatiquement, et un zip de release est prêt à télécharger.',
            go='Générer', reset='Valeurs par défaut', view='Assemblage', dl='Release (zip : pièces + assemblage + CONTENTS.txt + settings.json)',
            test='Pièces de test', test_dl='Pièces de test (zip : à imprimer pour vérifier les jeux)',
            log='Journal (sorties des scripts, en anglais)', default='défaut', cannot='### ❌ Impossible de générer', running='### ⏳ Génération en cours…',
            failed='### ❌ Échec', done='### ✅ Terminé', rerun='Scripts relancés : ', changed='**Pièces modifiées :**',
            unchanged="Aucune pièce n'a changé de géométrie (seul l'assemblage a pu changer)."),
 'en': dict(title='# Rocky: part generator', intro='Adjust the settings and click **Generate**: only the affected parts are rebuilt, '
            'their version number goes up automatically, and a release zip is ready to download.',
            go='Generate', reset='Default values', view='Assembly', dl='Release (zip: parts + assembly + CONTENTS.txt + settings.json)',
            test='Test pieces', test_dl='Test pieces (zip: print them to check the fits)',
            log='Log (script output)', default='default', cannot='### ❌ Cannot generate', running='### ⏳ Generating…',
            failed='### ❌ Failed', done='### ✅ Done', rerun='Scripts rerun: ', changed='**Changed parts:**',
            unchanged='No part geometry changed (only the assembly may have).'),
}
def get(r, k, s): return r[k] if s is None else r[k][s]
def slider_text(f, lang):
    k, s, lfr, len_, lo, hi, st, ifr, ien = f
    label, info = (lfr, ifr) if lang == 'fr' else (len_, ien)
    return label, (info + ', ' if info else '') + f"{T[lang]['default']} {get(D, k, s)}"
def build(values):
    r = json.loads(json.dumps(C))
    for (k, s, *_), v in zip(FLAT, values):
        if s is None: r[k] = float(v)
        else: r[k][s] = float(v)
    return r

def run(lang, *values):
    t = T[lang]; N = G.PART_NAMES[lang]; r = build(values)
    err, warn = G.check(r, lang)
    if err:
        yield t['cannot'] + '\n' + '\n'.join(f'- {e}' for e in err), '', gr.update(), gr.update(); return
    q, lines, box = queue.Queue(), [], {}
    th = threading.Thread(target=lambda: box.update(res=G.generate(r, log=q.put, lang=lang))); th.start()
    while th.is_alive() or not q.empty():
        try: lines.append(q.get(timeout=0.5))
        except queue.Empty: pass
        yield t['running'], '\n'.join(lines[-400:]), gr.update(), gr.update()
    res = box['res']
    if not res['ok']:
        yield t['failed'] + '\n' + '\n'.join(f'- {e}' for e in res['errors']), '\n'.join(lines), gr.update(), gr.update(); return
    md = [t['done']]
    if res['steps']: md.append(t['rerun'] + ', '.join(res['steps']))
    if res['bumped']:
        md.append(t['changed'])
        md += [f'- {N[p]} : v{a} → **v{b}**' if a else f'- {N[p]} : v{b}' for p, (a, b) in res['bumped'].items()]
    elif res['steps']: md.append(t['unchanged'])
    md += [f'- ⚠️ {w}' for w in res['warnings']]
    yield '\n'.join(md), '\n'.join(lines), res.get('glb') or gr.update(), res.get('release') or gr.update()

L0 = initial_lang()
with gr.Blocks(title='Rocky') as app:
    with gr.Row():
        head = gr.Markdown(T[L0]['title'] + '\n' + T[L0]['intro'])
        with gr.Column(scale=0, min_width=320):
            lang = gr.Radio([('English', 'en'), ('Français', 'fr')], value=L0, show_label=False)
            cred = gr.HTML(credits(L0))
    with gr.Row():
        with gr.Column(scale=1):
            inputs, accs = [], []
            for i, (gfr, gen, fields) in enumerate(GROUPS):
                with gr.Accordion(gfr if L0 == 'fr' else gen, open=i < 2) as acc:
                    accs.append(acc)
                    for f in fields:
                        label, info = slider_text(f, L0)
                        inputs.append(gr.Slider(f[4], f[5], value=get(C, f[0], f[1]), step=f[6], label=label, info=info))
            with gr.Row():
                go = gr.Button(T[L0]['go'], variant='primary'); reset = gr.Button(T[L0]['reset'])
        with gr.Column(scale=2):
            status = gr.Markdown('')
            view = gr.Model3D(label=T[L0]['view'], height=520, camera_position=(90, 70, None), clear_color=(0.12, 0.12, 0.14, 1.0),
                              value=os.path.join(G.STL, G.ASSEMBLY + '.glb'))
            dl = gr.File(label=T[L0]['dl'], value=G._latest_release())
            tests = gr.Button(T[L0]['test'])
            tdl = gr.File(label=T[L0]['test_dl'])
            log = gr.Textbox(label=T[L0]['log'], lines=12, max_lines=12, autoscroll=True)

    def switch(l):
        try:
            os.makedirs(G.BUILD, exist_ok=True)
            with open(LANG_FILE, 'w', encoding='utf-8') as fh: fh.write(l)
        except Exception as e: print('language not saved:', e)
        t = T[l]; out = [gr.update(value=t['title'] + '\n' + t['intro']), gr.update(value=credits(l))]
        out += [gr.update(label=g[0] if l == 'fr' else g[1]) for g in GROUPS]
        for f in FLAT:
            label, info = slider_text(f, l); out.append(gr.update(label=label, info=info))
        out += [gr.update(value=t['go']), gr.update(value=t['reset']), gr.update(label=t['view']), gr.update(label=t['dl']), gr.update(label=t['log']),
                gr.update(value=t['test']), gr.update(label=t['test_dl'])]
        return out
    def make_tests():
        import zipfile, test_pieces as TP
        lines = []
        try: files = TP.build(log=lines.append)
        except SystemExit as e: return str(e), gr.update()
        zp = os.path.join(TP.OUT_DIR, 'Rocky_test_pieces.zip')
        with zipfile.ZipFile(zp, 'w', zipfile.ZIP_DEFLATED) as z:
            for f in files + [os.path.join(TP.OUT_DIR, 'CONTENTS.md')]: z.write(f, os.path.basename(f))
        return '\n'.join(lines), zp
    lang.change(switch, lang, [head, cred] + accs + inputs + [go, reset, view, dl, log, tests, tdl])
    go.click(run, [lang] + inputs, [status, log, view, dl])
    tests.click(make_tests, None, [log, tdl])
    reset.click(lambda: [get(D, k, s) for k, s, *_ in FLAT], None, inputs)

if __name__ == '__main__':
    app.queue().launch(inbrowser=True, js=DARK_JS, css=CSS, theme=gr.themes.Default(primary_hue='orange'))
