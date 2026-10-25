# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Builds ALL the Rocky body parts, then the assembly and a release zip (settings: settings.json if any).
Usage: python build_all.py [--render]
To rebuild only what changed, use the interface instead: python ui.py"""
import os, sys, subprocess
import generate as G
if os.path.exists(G.LAST): os.remove(G.LAST)          # forces a full rebuild
res = G.generate(G.current())
if not res['ok']: sys.exit('failed: ' + ' / '.join(res['errors']))
for w in res['warnings']: print('warning:', w)
if res['bumped']: print('changed parts:', ', '.join(f'{p} v{b}' for p, (a, b) in res['bumped'].items()))
if '--render' in sys.argv: subprocess.run([sys.executable, 'render.py'], cwd=G.HERE)
print('done: parts in stl/, release in releases/')
