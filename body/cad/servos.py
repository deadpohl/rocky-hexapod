# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""Simplified servo models (for the assembly). Frame: y = height (underside of the tabs y=0),
output shaft at (x=0, z=0) along +y, case z -10..30. Outputs: build/servo_ds3218.stl, build/servo_ser0066.stl
If the official DS3218 STEP file is placed in cad/vendor/, it is used instead of the simplified model."""
import trimesh, numpy as np, os, glob
import params as P
def box(x0,x1,y0,y1,z0,z1):
    b=trimesh.creation.box([x1-x0,y1-y0,z1-z0]); b.apply_translation([(x0+x1)/2,(y0+y1)/2,(z0+z1)/2]); return b
def cyl_y(r,y0,y1):
    c=trimesh.creation.cylinder(radius=r,height=y1-y0); c.apply_transform(trimesh.transformations.rotation_matrix(-np.pi/2,[1,0,0])); c.apply_translation([0,(y0+y1)/2,0]); return c
def servo(bottom_to_tab, case_top, spline_top, shoulder):
    parts=[box(-10,10,-bottom_to_tab,shoulder,-10,30), box(-9.5,9.5,shoulder,case_top,-9.5,29.5),
           box(-9.5,9.5,0,2.5,-17.25,37.25), box(-3.5,3.5,-bottom_to_tab+4,-bottom_to_tab+8,-14,-10),
           cyl_y(3.0,case_top,spline_top), cyl_y(7.0,case_top,case_top+1.5)]
    return trimesh.boolean.union(parts,engine='manifold')
servo(32.0, 11.0, 15.38, 7.5).export(P.b('servo_ser0066.stl'))
steps=glob.glob(os.path.join(P.HERE,'vendor','*DS3218*.STEP'))+glob.glob(os.path.join(P.HERE,'vendor','*DS3218*.step'))
if steps:
    from build123d import import_step, export_stl, Compound
    s=import_step(steps[0]); export_stl(Compound([so for so in s.solids() if so.volume>50]),P.b('servo_ds3218.stl'),tolerance=0.3,angular_tolerance=0.6)
    print('DS3218: STEP', os.path.basename(steps[0]))
else:
    servo(27.5, 14.0, 18.4, 10.0).export(P.b('servo_ds3218.stl')); print('DS3218: simplified model')
print('servos ok')
