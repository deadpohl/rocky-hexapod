# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Shell skirt (outer / inner prisms) -> build/."""
from params import b
src=open('shell_lib.py', encoding='utf-8').read(); ns={}; exec(src,ns)
from build123d import export_stl
ZR=ns['Z_DOME0']+0.3   # the skirt stops at the equator of the roof's ring of spheres
export_stl(ns['prism'](0,ns['Z_BOT'],ZR),b('skirt_outer.stl')); export_stl(ns['prism'](ns['T'],ns['Z_BOT']-1,ZR),b('skirt_inner.stl'))
print('skirt ok')
