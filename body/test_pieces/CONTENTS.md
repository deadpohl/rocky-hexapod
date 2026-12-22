# Test pieces

Cut from the real parts with your current settings (`python cad/test_pieces.py`). Print them in minutes
to check a fit before printing the base or the shell. Change a clearance in the generator, rebuild, regenerate.

## test_hip_pocket.stl

33.0 cm3, 82 x 34 x 34 mm. Print it like the base: plate on the bed, supports in the pocket.

- the DS3218 slides in **from below**, no force, no wobble (pocket 20.4 x 41 mm with the default clearance)
- its 4 tab screws bite in the 2.5 mm pilot holes (M3, depth 10)
- a 695ZZ bearing presses into the 13.1 mm seat from the top, and spins free
- the servo shaft passes the 6.8 mm hole; the connector passes the open cable slot and the oblong slot in the plate

## test_screen_ring.stl

4.6 cm3, 46 x 47 x 11 mm. Printed lip down, the opening faces up.

- the GC9A01 module drops in from the back, glass against the lip, without play and without forcing
- the ribbon sits in the side notch
- the visible window is not cut by the lip
- the screen plug (stl/screen_plug.stl, cut side toward the ribbon) pushes in behind the module and holds it

## test_clip_seat.stl

5.4 cm3, 32 x 17 x 33 mm. Printed upright, like the base.

- the clip drops in from above, hook outward, into the blind slot just outside the low wall, down to its bottom
- it is a tight fit across its thickness (0.08 mm per side), that is what holds it: too tight, sand the clip lightly; too loose, a drop of glue
- across its width the clip is 0.5 mm narrower than the slot: printed on its side, its width comes out wide
- the low wall is flush with the slot and guides the clip in; pressing the hook flexes the blade above it and it springs back

## test_clip_shell_window.stl

2.6 cm3, 32 x 40 x 3 mm. Printed flat.

- it goes down to the real lower edge of the shell: with the clip in the seat piece, slide it down outside the wall until it
- rests on the plate; it clicks at the bottom and the hook shows through the window, flush
- pressing the hook flexes it and it springs back

## test_clip.stl

1.0 cm3, 4 x 39 x 12 mm. Print it lying on its side (L profile flat on the bed), no support. Never upright.
