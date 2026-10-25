# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Generation engine: rebuilds only the parts touched by the changed settings, bumps the version
of every part whose geometry really changed, then builds a release zip.
Used by the interface (ui.py) and by build_all.py."""
import os, sys, json, hashlib, shutil, subprocess, zipfile, datetime, importlib
try: sys.stdout.reconfigure(encoding='utf-8', errors='replace')   # Windows console
except Exception: pass

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
STL, BUILD, RELEASES = os.path.join(ROOT, 'stl'), os.path.join(ROOT, 'build'), os.path.join(ROOT, 'releases')
OLD = os.path.join(STL, 'archive')
SETTINGS = os.path.join(ROOT, 'settings.json')
LAST = os.path.join(BUILD, 'last_build.json')
VERSIONS = os.path.join(HERE, 'versions.json')
ENV = {**os.environ, 'PYTHONIOENCODING': 'utf-8', 'PYTHONUTF8': '1'}   # Windows: non-ASCII characters in the logs

# order in which the scripts run
STEPS = ['shell_skirt', 'shell_roof', 'screen_support', 'shell', 'base_core', 'base', 'latches', 'base_split',
         'coxa', 'femur', 'tibia', 'servos', 'assembly']
# what each script feeds downstream
DOWN = {'shell_skirt': ['shell_roof'], 'shell_roof': ['shell'], 'screen_support': ['shell', 'base'], 'shell': ['latches'],
        'base_core': ['base'], 'base': ['latches'], 'latches': ['base_split']}
# setting -> scripts it directly affects
PARAM_STEPS = {
    'FEMUR_LENGTH': ['femur'], 'TIBIA_LENGTH': ['tibia'], 'CAP': ['tibia'],
    'SERVO_CLR': ['coxa', 'femur'], 'SHELL_CLR': ['base_core', 'shell', 'latches'],
    'BEARING_SEAT_CLR': ['base_core', 'coxa', 'femur'], 'PIVOT_TAP_D': ['coxa', 'femur', 'tibia'],
    'SERVO_PILOT_D': ['base_core', 'tibia'], 'CABLE_SLOT': ['base_core'], 'SPLIT': ['base_core', 'base_split'],
    'LATCH': ['latches'], 'SHELL_T': ['shell_skirt', 'screen_support', 'base_core'],
    'SCREEN': ['screen_support'], 'Z_CAM': ['screen_support', 'shell'], 'SWITCH_D': ['base_core', 'shell'],
    'POSE': ['assembly'], 'DS3218': ['base_core', 'femur', 'shell', 'servos'], 'SER0066': ['coxa', 'servos']}
# parts produced by each script
STEP_PARTS = {'latches': ['base', 'shell', 'clip'], 'base_split': ['base_a', 'base_b', 'base_c', 'splice'],
              'coxa': ['coxa'], 'femur': ['femur'], 'tibia': ['tibia', 'cap_tpu']}
PART_NAMES = {
 'fr': {'base': 'Base (une pièce)', 'shell': 'Coque', 'clip': 'Clip de coque (x2)', 'coxa': 'Coxa (x6)',
        'femur': 'Fémur (x6)', 'tibia': 'Tibia (x6)', 'cap_tpu': 'Capuchon TPU (x6)',
        'base_a': 'Base 3 morceaux : A', 'base_b': 'Base 3 morceaux : B', 'base_c': 'Base 3 morceaux : C',
        'splice': 'Éclisses (base 3 morceaux)'},
 'en': {'base': 'Base (one piece)', 'shell': 'Shell', 'clip': 'Shell clip (x2)', 'coxa': 'Coxa (x6)',
        'femur': 'Femur (x6)', 'tibia': 'Tibia (x6)', 'cap_tpu': 'TPU foot cap (x6)',
        'base_a': '3-part base: A', 'base_b': '3-part base: B', 'base_c': '3-part base: C',
        'splice': 'Splice plates (3-part base)'}}
# messages (fr / en)
MSG = {
 'fem_min': ('Fémur < 90 mm : le servo de cheville toucherait la coxa.', 'Femur < 90 mm: the ankle servo would hit the coxa.'),
 'fem_max': ('Fémur > 126 mm : hors de la plage testée (90 → 126).', 'Femur > 126 mm: outside the tested range (90 → 126).'),
 'tib': ('Tibia hors de la plage testée (145 → 195 mm) : vérifier les évidements.', 'Tibia outside the tested range (145 → 195 mm): check the cut-outs.'),
 'clr_neg': ('{k} : un jeu ne peut pas être négatif.', '{k}: a clearance cannot be negative.'),
 'clr_big': ('{k} = {v} mm : jeu très large.', '{k} = {v} mm: very large clearance.'),
 'cap_neg': ('Capuchon : le jeu (épaisseur du capteur) ne peut pas être négatif.', 'Foot cap: the clearance (sensor thickness) cannot be negative.'),
 'cap_wall': ('Capuchon : paroi < 1,2 mm, fragile en TPU.', 'Foot cap: wall < 1.2 mm, fragile in TPU.'),
 'shell_t': ('Épaisseur de coque hors de 1,6 → 3 mm : non testé.', 'Shell thickness outside 1.6 → 3 mm: untested.'),
 'horn': ('Servo de hanche : palonnier à {d:.1f} mm des pattes (20 prévu), la coxa ne tombera plus pile sous le roulement.',
          'Hip servo: horn {d:.1f} mm from the mounting tabs (20 expected), the coxa will no longer line up with the bearing.'),
 'slot': ('Fente câble < 4 mm de large : les connecteurs ne passeront pas.', 'Cable slot < 4 mm wide: connectors will not fit through.'),
 'nothing': ("Rien à refaire : aucun réglage n'a changé depuis la dernière génération.", 'Nothing to do: no setting changed since the last build.'),
 'fail': ('échec de {s}.py (voir le journal)', '{s}.py failed (see the log)'),
}
def msg(key, lang='en', **kw): return MSG[key][0 if lang == 'fr' else 1].format(**kw)

def params():
    sys.path.insert(0, HERE); import params as P; return importlib.reload(P)
def defaults(): return params().DEFAULTS
def current():
    P = params(); out = {}
    for k in P.TUNABLES:
        v = getattr(P, k)
        out[k] = {kk: v[kk] for kk in P.DEFAULTS[k]} if isinstance(v, dict) else list(v) if isinstance(v, tuple) else v   # without the derived values
    return out

def check(r, lang='en'):
    """errors (blocking) and warnings for a set of settings"""
    err, warn = [], []
    if r['FEMUR_LENGTH'] < 90: err.append(msg('fem_min', lang))
    elif r['FEMUR_LENGTH'] > 126: warn.append(msg('fem_max', lang))
    if not 145 <= r['TIBIA_LENGTH'] <= 195: warn.append(msg('tib', lang))
    for k in ('SERVO_CLR', 'SHELL_CLR', 'BEARING_SEAT_CLR'):
        if r[k] < 0: err.append(msg('clr_neg', lang, k=k))
        elif r[k] > 0.8: warn.append(msg('clr_big', lang, k=k, v=r[k]))
    if r['CAP']['sensor_clr'] < 0: err.append(msg('cap_neg', lang))
    if r['CAP']['wall'] < 1.2: warn.append(msg('cap_wall', lang))
    if not 1.6 <= r['SHELL_T'] <= 3.0: warn.append(msg('shell_t', lang))
    d = r['DS3218']['bottom_to_horn_top'] - r['DS3218']['bottom_to_tab']
    if abs(d - 20.0) > 0.6: warn.append(msg('horn', lang, d=d))
    if r['CABLE_SLOT'][1] < 4: warn.append(msg('slot', lang))
    return err, warn

def plan(r, last):
    """scripts to run, in order"""
    missing = not os.path.exists(os.path.join(BUILD, 'base_core.stl')) or not os.path.exists(os.path.join(BUILD, 'shell_raw.stl'))
    if last is None or missing: return list(STEPS), []        # first build: redo everything, without assuming any change
    changed = [k for k in r if json.dumps(r[k], sort_keys=True) != json.dumps(last.get(k), sort_keys=True)]
    todo = set()
    for k in changed:
        stack = list(PARAM_STEPS.get(k, []))
        while stack:
            s = stack.pop()
            if s not in todo: todo.add(s); stack += DOWN.get(s, [])
    if todo: todo.add('assembly')
    return [s for s in STEPS if s in todo], changed

def _md5(p): return hashlib.md5(open(p, 'rb').read()).hexdigest() if os.path.exists(p) else None
def _part(name, v): return os.path.join(STL, f'{name}_v{v}.stl')

def generate(r, log=print, lang='en'):
    """r: full settings. Returns a summary (dict)."""
    err, warn = check(r, lang)
    if err: return dict(ok=False, errors=err, warnings=warn)
    d = defaults()
    diff = {k: v for k, v in r.items() if json.dumps(v, sort_keys=True) != json.dumps(d[k], sort_keys=True)}
    json.dump(diff, open(SETTINGS, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
    last = json.load(open(LAST, encoding='utf-8')) if os.path.exists(LAST) else None
    steps, changed = plan(r, last)
    if not steps:
        log(msg('nothing', lang))
        return dict(ok=True, steps=[], bumped={}, warnings=warn, release=_latest_release())
    V = json.load(open(VERSIONS, encoding='utf-8'))
    parts = sorted({p for s in steps for p in STEP_PARTS.get(s, [])})
    os.makedirs(os.path.join(BUILD, 'prev'), exist_ok=True)
    before = {}
    for p in parts:
        f = _part(p, V[p]); before[p] = _md5(f)
        if before[p]: shutil.copy(f, os.path.join(BUILD, 'prev', os.path.basename(f)))
    for s in steps:
        if s == 'assembly': continue
        log(f'--- {s}.py')
        pr = subprocess.Popen([sys.executable, '-u', s + '.py'], cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                              encoding='utf-8', errors='replace', env=ENV)
        for line in pr.stdout: log('    ' + line.rstrip())
        if pr.wait(): return dict(ok=False, errors=[msg('fail', lang, s=s)], warnings=warn)
    bumped = {}
    os.makedirs(OLD, exist_ok=True)
    for p in parts:
        f = _part(p, V[p])
        if _md5(f) == before[p]: continue
        if before[p]:                                             # the old version is archived, the new one takes the next number
            shutil.move(f, _part(p, V[p] + 1)); shutil.move(os.path.join(BUILD, 'prev', os.path.basename(f)), os.path.join(OLD, os.path.basename(f)))
            bumped[p] = (V[p], V[p] + 1); V[p] += 1
        else: bumped[p] = (None, V[p])
    if bumped or 'POSE' in changed or not os.path.exists(os.path.join(STL, f"Rocky_assembly_v{V['assembly']}.glb")):
        if bumped or 'POSE' in changed:
            for ext in ('3mf', 'glb'):
                f = os.path.join(STL, f"Rocky_assembly_v{V['assembly']}.{ext}")
                if os.path.exists(f): shutil.move(f, os.path.join(OLD, os.path.basename(f)))
            V['assembly'] += 1
        json.dump(V, open(VERSIONS, 'w', encoding='utf-8', newline='\n'), indent=1)
        log('--- assembly.py')
        pr = subprocess.run([sys.executable, 'assembly.py'], cwd=HERE, capture_output=True, text=True, encoding='utf-8', errors='replace', env=ENV)
        log('    ' + pr.stdout.strip().replace('\n', '\n    '))
        if pr.returncode: return dict(ok=False, errors=[msg('fail', lang, s='assembly'), pr.stderr[-800:]], warnings=warn)
    json.dump(V, open(VERSIONS, 'w', encoding='utf-8', newline='\n'), indent=1)
    json.dump(r, open(LAST, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
    rel = release(V, diff, bumped, lang)
    log(f'Release: {os.path.basename(rel)}')
    return dict(ok=True, steps=steps, bumped=bumped, warnings=warn, release=rel,
                glb=os.path.join(STL, f"Rocky_assembly_v{V['assembly']}.glb"))

def _latest_release():
    if not os.path.isdir(RELEASES): return None
    z = sorted(os.listdir(RELEASES), key=lambda f: os.path.getmtime(os.path.join(RELEASES, f)))
    return os.path.join(RELEASES, z[-1]) if z else None

def release(V, diff, bumped, lang='en'):
    os.makedirs(RELEASES, exist_ok=True)
    n = V['assembly']; zp = os.path.join(RELEASES, f'Rocky_release_v{n}.zip'); N = PART_NAMES[lang]; fr = lang == 'fr'
    one = ['base', 'shell', 'clip', 'coxa', 'femur', 'tibia', 'cap_tpu']; split = ['base_a', 'base_b', 'base_c', 'splice']
    lines = [f'Rocky - release {n} ({datetime.date.today():%Y-%m-%d})', '', f"{'Pièce' if fr else 'Part':<32}{'Fichier' if fr else 'File':<26}", '']
    for p in one + split: lines.append(f'{N[p]:<32}' + (f'base_3_parts/' if p in split else '') + f'{p}_v{V[p]}.stl')
    lines += ['', (f"Assemblage complet : Rocky_assembly_v{n}.3mf (contrôle uniquement)" if fr else f"Full assembly: Rocky_assembly_v{n}.3mf (for checking only)"), '']
    lines += ['Pièces modifiées depuis la release précédente :' if fr else 'Parts changed since the previous release:']
    lines += [f'  - {N[p]} : v{a} -> v{b}' if a else f'  - {N[p]} : v{b}' for p, (a, b) in bumped.items()] or ['  (aucune)' if fr else '  (none)']
    lines += ['', 'Réglages différents des valeurs par défaut (voir settings.json) :' if fr else 'Settings that differ from the defaults (see settings.json):']
    lines += [f'  - {k} = {v}' for k, v in diff.items()] or ['  (aucun : réglages par défaut)' if fr else '  (none: default settings)']
    with zipfile.ZipFile(zp, 'w', zipfile.ZIP_DEFLATED) as z:
        for p in one: z.write(_part(p, V[p]), f'{p}_v{V[p]}.stl')
        for p in split: z.write(_part(p, V[p]), f'base_3_parts/{p}_v{V[p]}.stl')
        z.write(os.path.join(STL, f'Rocky_assembly_v{n}.3mf'), f'Rocky_assembly_v{n}.3mf')
        z.writestr('CONTENTS.txt', '\n'.join(lines) + '\n')
        z.writestr('settings.json', json.dumps(diff, indent=1, ensure_ascii=False))
    return zp

if __name__ == '__main__':          # command line build with the current settings (settings.json if any)
    full = '--all' in sys.argv
    if full and os.path.exists(LAST): os.remove(LAST)
    res = generate(current())
    print(json.dumps({k: v for k, v in res.items() if k != 'glb'}, indent=1, ensure_ascii=False, default=str))
