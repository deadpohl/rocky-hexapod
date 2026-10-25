# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Shared parameters of the Rocky body. All dimensions in mm.
Frame: body center at (CX, CY), base plate from z=0 to z=5, X = sides, Y = length (front = +X: screen)."""
import os, numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, '..', 'build')      # intermediate files
OUT = os.path.join(HERE, '..', 'stl')          # final parts
os.makedirs(BUILD, exist_ok=True); os.makedirs(OUT, exist_ok=True)
def b(name): return os.path.join(BUILD, name)
def o(name): return os.path.join(OUT, name)

# Part versions: cad/versions.json (bumped automatically by the generator, or by hand)
import json, copy
VERSIONS_FILE = os.path.join(HERE, 'versions.json')
VERSIONS = json.load(open(VERSIONS_FILE, encoding='utf-8'))
def part(name): return o(f'{name}_v{VERSIONS[name]}.stl')

CX, CY = 4.2, 67.4                 # body center

# =====================================================================================
#  SETTINGS: the parameters you may actually need to change (see the body guide)
#  These are the DEFAULT values. To change them without touching the code: the interface
#  (python cad/ui.py) or a settings.json file in body/, which overrides them.
# =====================================================================================
# --- Leg lengths (axis to axis, mm) ---
FEMUR_LENGTH = 96.2        # knee axis -> ankle axis          (parts: femur; tested range 90 to 126)
TIBIA_LENGTH = 165.0       # ankle axis -> foot tip           (parts: tibia, cap_tpu; tested range 145 to 195)
# --- Print clearances (adapt them to YOUR printer) ---
SERVO_CLR  = 0.2           # clearance per side in the coxa and femur servo pockets
SHELL_CLR  = 0.3           # clearance between the shell and the base walls / bulges (base, shell)
BEARING_SEAT_CLR = 0.1     # clearance on the bearing seat diameter (13 + 0.1)
# --- Screws ---
PIVOT_TAP_D  = 4.2         # pilot hole of the M5 pivot screws (tapped into the plastic); 4.0 = tighter
SERVO_PILOT_D = 2.5        # pilot hole of the servo tab screws (M3 or self-tapping)
# --- Cable passage through the plate, at the foot of each pocket (3 servo leads + pressure sensor) ---
CABLE_SLOT = (20.0, 6.0)   # length x width (mm) of the oblong slot (base)
# --- 3-part base (254 x 254 printers): cuts between the pockets, glued ---
SPLIT = dict(dx=40.0,          # front / rear cut, from the center (part A = front, with the screen)
             dy=26.0,          # left / right cut of the rear part (B / C), clears the switch
             band=9.0,         # half width of the vent-free band along the cuts (splice plates)
             gap=0.1)          # gap per face in the joints (for the glue)
# --- Shell / base latches (tool-free) ---
LATCH = dict(width=12.0, z_hook=32.0)   # clip width, height of the hook's locking face
# --- Shell ---
SHELL_T = 2.2              # shell wall thickness (base, shell)
# --- Screen / camera / switch ---
SCREEN = dict(d_pocket=38.4, d_view=33.0, module_t=5.0)   # GC9A01: pocket diameter, visible diameter, glass + PCB thickness
Z_CAM = 26.0               # height of the camera window center (base, shell)
SWITCH_D = 20.0            # diameter of the round switch (base, shell)
# --- TPU foot cap ---
CAP = dict(sensor_clr=0.5, wall=2.0, height=26.0, screw_from_top=8.0)   # clearance = pressure sensor thickness
# --- Assembly pose (degrees) ---
POSE = dict(femur=45.0, knee=55.0)
# =====================================================================================

# --- Servos (manufacturer drawings, checked with calipers) ---
DS3218 = dict(bottom_to_tab=27.5, bottom_to_horn_top=47.5, spline_offset=10.0, body=(40.0, 20.0))
SER0066 = dict(bottom_to_tab=32.0, bottom_to_spline_top=47.38, spline_offset=10.0, body=(40.0, 20.0))
BEARING = dict(d=5.0, D=13.0, w=4.0)   # 695 bearing (5x13x4)

# ---------- user settings (settings.json): override the defaults above ----------
TUNABLES = ['FEMUR_LENGTH', 'TIBIA_LENGTH', 'SERVO_CLR', 'SHELL_CLR', 'BEARING_SEAT_CLR', 'PIVOT_TAP_D', 'SERVO_PILOT_D',
            'CABLE_SLOT', 'SPLIT', 'LATCH', 'SHELL_T', 'SCREEN', 'Z_CAM', 'SWITCH_D', 'CAP', 'POSE', 'DS3218', 'SER0066']
DEFAULTS = {k: copy.deepcopy(globals()[k]) for k in TUNABLES}
SETTINGS_FILE = os.environ.get('ROCKY_SETTINGS', os.path.join(HERE, '..', 'settings.json'))
if os.path.exists(SETTINGS_FILE):
    for _k, _v in json.load(open(SETTINGS_FILE, encoding='utf-8')).items():
        if _k not in TUNABLES: continue
        _d = globals()[_k]
        globals()[_k] = {**_d, **_v} if isinstance(_d, dict) else tuple(_v) if isinstance(_d, tuple) else type(_d)(_v)
# ---------- derived values ----------
SPLIT = {**SPLIT, 'x': CX + SPLIT['dx'], 'y': CY + SPLIT['dy']}
BEARING_SEAT_R = (BEARING['D'] + BEARING_SEAT_CLR) / 2
POCKET_TOP_Z = DS3218['bottom_to_tab'] + 6.5                       # top of the hip pockets (6.5 cap: bearing 4 + 2.5)
COXA_Z = DS3218['bottom_to_tab'] - DS3218['bottom_to_horn_top'] + 30.0   # coxa center: lower flange resting on the horn

# --- Layout of the 6 hips: coxa servo axis (= bearing) and leg direction ---
_CORNER = (113.04, 68.91, 33.0)     # dx, dy, angle (deg) of the 4 corner hips
_END = 123.42                       # dy of the 2 front/rear hips
def _frame(dx, dy, ang):
    a = np.radians(ang); return dict(b=[CX + dx, CY + dy], u=[float(np.cos(a)), float(np.sin(a))])
POCKET_FRAMES = [_frame(-_CORNER[0], -_CORNER[1], -180 + _CORNER[2]), _frame(0, -_END, -90), _frame(0, _END, 90),
                 _frame(_CORNER[0], -_CORNER[1], -_CORNER[2]), _frame(_CORNER[0], _CORNER[1], _CORNER[2]),
                 _frame(-_CORNER[0], _CORNER[1], 180 - _CORNER[2])]
