# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
skins.py -- Interchangeable display contents ("skins") for the GC9A01 screen.

Depending on the color insert mounted on the robot, you pick what is shown
(HAL eye, logo, stencil numbers...). Each skin is a class with the same
interface, registered in SKINS. The runner (display_main.py) instantiates one.

Skin interface:
    __init__(self, dev)         dev = GC9A01 instance
    frame(self, dt, t)          updates the state AND draws one frame (blit)
    set_activity(moving, lr)    (optional) robot activity info to react to
    close(self)                 turns off cleanly

Adding a skin = subclass Skin, implement it, add it to SKINS.
"""
import json
import os
import random
import sys
import time
from math import sin, cos, pi, atan2, log

import numpy as np

from gc9a01 import GC9A01, WIDTH, HEIGHT
from hal9000 import Hal9000
from behaviors import HalBehavior

ASSETS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from robot_state import is_standing
from robot_activity import read_activity
from display_state import read_display_on
from eye_look import read_eye_look
from rocky_face import read_face
from emote_now import read_emote
import custom_skin_state

ACTIVITY_STALE_S = 1.0   # beyond this, no fresh direction: recenter


class Skin:
    """Base interface. A skin draws one frame per call to frame()."""
    name = "base"

    def __init__(self, dev):
        self.dev = dev

    def frame(self, dt, t):
        raise NotImplementedError

    def set_activity(self, moving, lr=None, omega=None, ry=None):
        pass  # default: skin ignores the robot activity

    def close(self):
        self.dev.fill((0, 0, 0))


class HalSkin(Skin):
    """Animated HAL 9000 eye + behavior state machine (BLACK insert).

    Driven by the real robot state on every frame (JSON files written by
    separate processes: startup.py for standing/lying, controller_walk.py for
    the direction, see robot_state.py / robot_activity.py): wakes up when the
    robot stands up, sleeps when it lies down, the gaze follows left/right
    while walking. set_activity() can still be called directly (e.g. another
    integration in the same process) and wins over the file read for that tick.
    """
    name = "hal"

    def __init__(self, dev):
        super().__init__(dev)
        self.hal = Hal9000(dev=dev)
        self.beh = HalBehavior(self.hal)
        self._display_on = True   # cache: avoids writing the backlight GPIO every frame

    def set_activity(self, moving, lr=None, omega=None, ry=None):
        self.beh.set_activity(moving, lr, omega, ry)

    def frame(self, dt, t):
        # Screen turned off on request (gamepad button, see display_state.py),
        # useful for videos where a glowing eye is not wanted in the shot.
        # Cuts the backlight AND stops the animation/SPI rendering (saves the
        # SPI bus and the CPU while off); resumes normally once back on.
        on = read_display_on()
        if on != self._display_on:
            self._display_on = on
            self.dev.backlight(on)
            if not on:
                self.dev.fill((0, 0, 0))
        if not on:
            return

        standing = is_standing()
        self.beh.set_standing(standing)
        if standing:
            act = read_activity()
            fresh = act.get("ts") is not None and (time.time() - act["ts"]) < ACTIVITY_STALE_S
            moving = fresh and act.get("moving", False)
            lr = act.get("lr", 0.0) if moving else 0.0
            # omega is kept independently of `moving`: a turn in place must
            # make the eye react, but the `moving` flag sent by the control
            # code does not always fire on a pure rotation depending on the
            # code path. Without this, HalBehavior never gets a rotation to
            # follow.
            omega = act.get("omega", 0.0) if fresh else 0.0
            # ry (right stick vertical): same logic as omega, gated only by
            # freshness (drives the up/down gaze, see behaviors.py::_st_walk).
            ry = act.get("ry", 0.0) if fresh else 0.0
            self.beh.set_activity(moving, lr, omega, ry)
        else:
            self.beh.set_activity(False, 0.0, 0.0)

        # Manual look (L2, a boolean only, see eye_look.py): override, read
        # even when the robot is not standing (the channel is independent of
        # the real movement). Only affects the eye; the body reacts
        # separately through control_modes.py::set_look().
        look = read_eye_look()
        look_fresh = look.get("ts") is not None and (time.time() - look["ts"]) < ACTIVITY_STALE_S
        self.beh.set_manual_look(look_fresh and look.get("active", False))
        self.beh.set_rocky(*read_face())   # see rocky_face.py

        self.beh.update(dt)
        self.hal.render(t)

    def close(self):
        self.hal.close()


class _EyeRenderer:
    """Render target for the realistic eye, driven by HalBehavior through
    duck typing: it exposes the same surface as Hal9000 for gaze and mood
    (set_mood(), set_gaze(), breath_period/gaze_slew attributes), so
    HalBehavior (the walk/idle/drowsy/sleep/waking state machine already
    proven with HAL) drives it unchanged. Only the rendering differs (photo
    texture instead of a procedural gradient). No eyelid: one was tried to
    make blinks visible on this skin and removed (the blink flickered too
    much on the real screen); the `lid` attribute HalBehavior still writes
    every tick is ignored at render time.

    "Spherical rendering": a 2D elliptical squash alone does not look
    realistic in 3D, since it is only an affine approximation of a flat
    tilting disc. A real eye is a GLOBE: the iris texture is painted on a
    rotating sphere, seen in orthographic projection by a fixed camera. The
    visible outline of the eye stays a FIXED circle (the sphere does not
    move on screen, only the texture painted on it turns with the gaze),
    unlike a pan + constant squash, which gives a UNIFORM foreshortening and
    an ellipse too "clean" to be believable.

    Method (per screen pixel (X,Y), origin = screen center):
      1. Rebuild Z = sqrt(R² - X² - Y²): the matching 3D point on the FRONT
         hemisphere of the globe (always the same whatever the gaze: the
         outline/volume of the eye does not move).
      2. Apply the INVERSE gaze rotation (yaw around the vertical axis,
         pitch around the horizontal axis) to that 3D point: this finds
         where that point of the sphere was BEFORE rotation, in the
         CANONICAL frame (centered gaze) where the texture was painted.
      3. Sample the flat texture at the canonical coordinates (X0, Y0)
         (Z0 ignored: 2D texture, not a full spherical unwrap, but correct
         near the pole where the iris is painted).
    This 3D rotation naturally gives a NON-LINEAR compression that grows
    toward the edge (real spherical "pupil foreshortening") instead of a
    single scale factor, with no special case at the center (the formula
    degenerates cleanly into the identity at zero gaze, theta=phi=0).
    "Dilation": approximated by a blend between two precomputed textures at
    two scales. Disabled in practice (it looked odd, see render()); the
    lo/hi textures are kept in memory for later tuning but averaged (fixed
    scale) at render time.
    """
    MAX_EYE_ANGLE = pi / 180.0 * 34.0   # MAX globe rotation (deg -> rad) at
                                        # |gaze|=1 (34° validated on the robot,
                                        # not too timid)
    # PAD: the canonical coordinates (X0,Y0) after rotation stay on the
    # sphere of radius R=WIDTH/2 (a rotation keeps the norm), so
    # |X0|,|Y0| <= R. Generous margin (beyond the iris the texture is plain
    # sclera, a clamp at the edges is invisible).
    PAD = int(WIDTH / 2.0) + 8
    IRIS_FRAC_LO = 0.58   # iris diameter / screen width, min (breathing)
    IRIS_FRAC_HI = 0.74   # iris diameter / screen width, max: a light margin
                          # ("white of the eye") always stays visible
    SCLERA_COLOR = (217.0, 210.0, 210.0)   # #d9d2d2 (reference: white of the
                                           # Hackaday animatronic eyes); pure
                                           # white looked too "plastic"

    # Catchlight (corneal reflection): the sharp specular highlight on the
    # cornea is the cue most often cited to sell a "living wet globe" rather
    # than a flat painted texture. Position almost FIXED on screen (reflection
    # of an external light source on the curved cornea, it does NOT follow
    # the iris), with a slight parallax (gain well below 1) to stay believable
    # in 3D.
    HIGHLIGHT_OFFSET = (-0.30, -0.32)   # fraction of (W,H) from the center,
                                        # "light from top left" convention
    HIGHLIGHT_PARALLAX = 0.15          # gaze follow gain (iris = gain 1),
                                        # applied to the REAL (3D) displacement
                                        # of the eye pole
    HIGHLIGHT_SIGMA = WIDTH * 0.05
    HIGHLIGHT_INTENSITY = 235.0        # added (additive, 0..255), before clip

    def __init__(self, dev, iris_path):
        self.dev = dev
        self.lid = 1.0     # written by HalBehavior, unused (no eyelid)
        self.intensity = 1.0
        self.breath_period = 3.2   # overwritten every tick by HalBehavior
        self.gaze_slew = 0.35
        self._gx = self._gy = 0.0
        self._cx = self._cy = 0.0

        big = WIDTH + 2 * self.PAD
        self._big = big
        self._lo, self._hi = self._load_iris(iris_path, big)
        # Frozen texture (lo/hi average) precomputed ONCE: with breathing
        # removed (no t dependent blend), redoing this average EVERY frame
        # was a real CPU waste (74% of one core measured before this fix).
        # uint8 (not float32): the per-frame gather (window = big[src_row,
        # src_col]) reads a ~500x500x3 array with random access (bad for the
        # Pi cache); a 4x smaller array (uint8 vs float32) measurably cut the
        # CPU cost (profiled). Recast to float32 only AFTER the gather (on
        # the small 240x240 window, not the whole canvas).
        self._tex = np.clip((self._lo + self._hi) * 0.5, 0, 255).astype(np.uint8)

        # Geometry at REDUCED resolution (profiled with cProfile): the body
        # of render() (sphere rebuild + rotation + gather + highlight) cost
        # 23 ms/frame on its own, and the uint8 texture barely helped
        # (28.2 -> 27.5 ms): the real cost is the NUMBER of pixels, not the
        # size of the source texture. One pixel out of 2 on each axis (same
        # PHYSICAL coordinates as full resolution, every other value) gives
        # 1/4 of the work, scaled back up in 2x2 blocks (nearest, almost
        # free) just before sending to the screen. Some loss of sharpness,
        # acceptable on a 24 mm screen.
        # Currently set to 1 (full resolution): at 2, fine details (faint
        # fade pixels, short thin veins) fall into the skipped pixels and
        # disappear on the real screen. Set back to 2 to save CPU.
        RENDER_STEP = 1
        lens_r = WIDTH / 2.0 - 2.0
        yy, xxg = np.mgrid[0:HEIGHT:RENDER_STEP, 0:WIDTH:RENDER_STEP].astype(np.float32)
        d = np.hypot(xxg - WIDTH / 2.0, yy - HEIGHT / 2.0)
        self._circle = np.clip((lens_r - d) / 3.0, 0.0, 1.0).astype(np.float32)[..., None]

        # precomputed 2D offsets of each output pixel from the screen
        # center, reused every frame for the rotation + radial compression
        # without rebuilding the grid.
        self._dx0 = xxg - WIDTH / 2.0
        self._dy0 = yy - HEIGHT / 2.0
        self._xxg = xxg
        self._yy = yy
        self._render_step = RENDER_STEP
        self._yy = yy

    @staticmethod
    def _load_iris(path, big):
        from PIL import Image
        src = Image.open(path).convert("RGB")

        def to_canvas(size):
            im = src.resize((size, size), Image.LANCZOS)
            arr = np.asarray(im, dtype=np.float32)
            if size <= big:
                # "sclera" margin: pure white, matching the background of the
                # source image (already pure white) to avoid a visible seam
                canvas = np.full((big, big, 3), 255.0, dtype=np.float32)
                off = (big - size) // 2
                canvas[off:off + size, off:off + size] = arr
            else:
                o = (size - big) // 2
                canvas = arr[o:o + big, o:o + big]
            return canvas

        lo = to_canvas(int(WIDTH * _EyeRenderer.IRIS_FRAC_LO))
        hi = to_canvas(int(WIDTH * _EyeRenderer.IRIS_FRAC_HI))
        lo = _EyeRenderer._add_veins(lo, big)
        hi = _EyeRenderer._add_veins(hi, big)
        return lo, hi

    @staticmethod
    def _add_veins(canvas, big, seed=42):
        """Thin procedural red veins in the white (sclera). Never touches
        the iris/pupil (limited to a "near white area" mask). Drawn once at
        load time (PIL), no per-frame cost. Fixed seed shared between lo/hi:
        same pattern at every start, and no "swimming" of the pattern during
        the dilation blend (only the area covered by the iris changes, not
        the pattern).
        """
        from PIL import Image, ImageDraw
        rng = random.Random(seed)
        white_mask = np.all(canvas > 248, axis=-1)

        # Tint the sclera (photo + fill margin, both pure white at this
        # point, same "near white" mask as the veins) with a RADIAL
        # GRADIENT: SCLERA_COLOR (#d9d2d2, off-white) near the iris, fading
        # to pink toward the visible edge. Same visible bounds as the vein
        # gradient (see NEAR_R/FAR_R below) to stay consistent and not go
        # past the circle shown on screen.
        canvas = canvas.copy()
        cx0 = cy0 = big / 2.0
        yy_c, xx_c = np.mgrid[0:big, 0:big].astype(np.float32)
        rad = np.hypot(xx_c - cx0, yy_c - cy0)
        # MID_R (gradient start) set DIRECTLY near the iris, not halfway
        # between iris and EDGE_R: with EDGE_R far beyond the visible screen,
        # the midpoint landed almost at the real edge and the gradient was
        # invisible.
        SCLERA_MID_R = WIDTH * 0.40          # just past the iris edge (~0.37)
        # EDGE_R deliberately BEYOND the circle actually visible (~0.5*WIDTH,
        # see self._circle): the transition must never end "flat" before the
        # edge of the screen (otherwise it reads as a saturated pink disc).
        SCLERA_EDGE_R = WIDTH * 0.56
        SCLERA_FAR_COLOR = (216.0, 160.0, 158.0)   # stronger pink
        sfrac = np.clip((rad - SCLERA_MID_R) / (SCLERA_EDGE_R - SCLERA_MID_R), 0.0, 1.0)[..., None]
        near = np.array(_EyeRenderer.SCLERA_COLOR, dtype=np.float32)
        far = np.array(SCLERA_FAR_COLOR, dtype=np.float32)
        sclera_grad = near * (1.0 - sfrac) + far * sfrac
        canvas[white_mask] = sclera_grad[white_mask]

        overlay = Image.new("RGBA", (big, big), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        cx = cy = big / 2.0

        # Gradient from deep red (near the limbus) to pink (toward the edge
        # of the eye), as on real eyes. Evaluated PER SEGMENT (not one color
        # per vessel) from the actual distance to the center at that point.
        # The gradient range fits ENTIRELY inside the circle visible on
        # screen (visible radius = WIDTH/2 - 2px, see self._circle): a wider
        # range put half the gradient outside the circle, never seen.
        # NEAR_R just BELOW the minimal vessel start radius (0.40) so ALL
        # vessels start close to full red (frac~0); otherwise the red was
        # hidden by the fade-in near the iris and never really visible.
        NEAR_R = WIDTH * 0.39
        FAR_R = WIDTH * 0.49
        COLOR_NEAR = (150.0, 35.0, 42.0)
        COLOR_FAR = (222.0, 145.0, 150.0)

        def vessel_color(x, y, a):
            r = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
            frac = max(0.0, min(1.0, (r - NEAR_R) / (FAR_R - NEAR_R)))
            rr = COLOR_NEAR[0] + (COLOR_FAR[0] - COLOR_NEAR[0]) * frac
            gg = COLOR_NEAR[1] + (COLOR_FAR[1] - COLOR_NEAR[1]) * frac
            bb = COLOR_NEAR[2] + (COLOR_FAR[2] - COLOR_NEAR[2]) * frac
            return (int(rr), int(gg), int(bb), max(0, int(a)))

        def vessel(x, y, ang, vwidth_peak, alpha_peak, n_seg, curve_amp,
                   branch_prob, far_decay, fade_in_frac=0.45, depth=0):
            """One vessel: fades in on the LIMBUS side (fade-in over the
            first segments, a capillary starts thin then settles), then a
            SOFT and VARIABLE decay toward the edge (far_decay per vessel,
            not a fixed rate, so lengths vary). The fade-in is deliberately
            LONG (0.45 of the total length) and far_decay is close to 1 (see
            the call ranges below): with a short fade-in, the slow decay at
            the far end dominated and read as THE fade, on the wrong side.
            Soft curvature + per-segment micro jitter (fine zigzag) +
            multi-level branching (bounded depth)."""
            phase = rng.uniform(0, 2 * pi)
            curve_freq = rng.uniform(0.5, 1.0)
            fade_in_n = max(3, int(n_seg * fade_in_frac))
            cur_alpha = alpha_peak
            cur_vwidth = vwidth_peak
            for i in range(n_seg):
                wiggle = curve_amp * sin(phase + i * curve_freq)
                jag = rng.uniform(-0.20, 0.20)      # high frequency micro zigzag
                seg_ang = ang + wiggle + jag
                step = rng.uniform(WIDTH * 0.018, WIDTH * 0.032)
                nx, ny = x + step * cos(seg_ang), y + step * sin(seg_ang)

                if i < fade_in_n:
                    t = (i + 1) / fade_in_n
                    cur_alpha = alpha_peak * t
                    cur_vwidth = vwidth_peak * (0.3 + 0.7 * t)
                else:
                    cur_alpha = alpha_peak * (far_decay ** (i - fade_in_n))
                    cur_vwidth = vwidth_peak * max(0.35, far_decay ** (i - fade_in_n))

                draw.line([(x, y), (nx, ny)], fill=vessel_color(x, y, cur_alpha),
                          width=max(1, round(cur_vwidth)))
                x, y = nx, ny
                ang += rng.uniform(-0.07, 0.07)     # drift of the overall direction,
                                                     # enough that the end of the vessel
                                                     # does not always point at the iris
                if depth < 2 and fade_in_n < i < n_seg - 2 and rng.random() < branch_prob:
                    branch_ang = ang + rng.choice((-1, 1)) * rng.uniform(0.4, 0.8)
                    vessel(x, y, branch_ang, cur_vwidth * 0.7, cur_alpha * 0.85,
                           max(2, n_seg - i - 1), curve_amp * 0.85,
                           branch_prob * 0.6, far_decay, fade_in_frac=0.15, depth=depth + 1)
                if i >= fade_in_n and cur_alpha < 3:
                    break                            # already invisible, no need to go on

        # Network with two populations (anatomy: the episcleral plexus is
        # RADIAL but netlike/branched), with THIN and NUMEROUS vessels (a
        # delicate capillary network, not a few thick lines).
        # 1) RADIAL vessels (majority, anatomically correct, but drifting
        #    enough not to all point at the iris at their end).
        for _ in range(70):
            ang = rng.uniform(0, 2 * pi)
            # Real iris radius (photo) ~0.29-0.37*WIDTH (IRIS_FRAC_LO/HI):
            # start pushed beyond it with a clear margin (veins must not
            # touch the iris).
            r = rng.uniform(WIDTH * 0.40, WIDTH * 0.48)
            x, y = cx + r * cos(ang), cy + r * sin(ang)
            vwidth = rng.uniform(0.9, 1.8)
            alpha = rng.randint(70, 150)
            # n_seg varies a lot so vessels have different lengths; the
            # length comes mostly from n_seg, with far_decay CLOSE TO 1 so
            # the far end stays solid and does not compete with the fade-in
            # on the iris side (otherwise the fade shows on the wrong side).
            vessel(x, y, ang, vwidth, alpha, rng.randint(6, 32),
                   curve_amp=rng.uniform(0.3, 0.55), branch_prob=0.22,
                   far_decay=rng.uniform(0.95, 0.99))

        # 2) TANGENTIAL/connecting vessels (minority): breaks the "100%
        #    radial" look, gives a net rather than N independent lines all
        #    oriented the same way.
        for _ in range(28):
            ang0 = rng.uniform(0, 2 * pi)
            r = rng.uniform(WIDTH * 0.42, WIDTH * 0.62)
            x, y = cx + r * cos(ang0), cy + r * sin(ang0)
            tang_ang = ang0 + (pi / 2.0) * rng.choice((-1, 1)) + rng.uniform(-0.35, 0.35)
            vwidth = rng.uniform(0.6, 1.3)
            alpha = rng.randint(45, 110)
            vessel(x, y, tang_ang, vwidth, alpha, rng.randint(4, 18),
                   curve_amp=rng.uniform(0.3, 0.5), branch_prob=0.10,
                   far_decay=rng.uniform(0.94, 0.985))

        ov = np.asarray(overlay, dtype=np.float32)
        ov_rgb, ov_a = ov[..., :3], ov[..., 3:4] / 255.0
        ov_a = ov_a * white_mask[..., None]                 # never on the iris/pupil
        return canvas * (1.0 - ov_a) + ov_rgb * ov_a

    def set_mood(self, intensity):
        self.intensity = max(0.0, min(1.5, intensity))

    def set_gaze(self, x, y):
        self._gx = max(-1.0, min(1.0, x))
        self._gy = max(-1.0, min(1.0, y))

    def render(self, t):
        self._cx += (self._gx - self._cx) * self.gaze_slew
        self._cy += (self._gy - self._cy) * self.gaze_slew

        theta = self._cx * self.MAX_EYE_ANGLE    # yaw: vertical axis, left/right
        # Inverted sign: without the "-", gy>0 ("look down", the convention
        # of _st_sleep/_st_drowsy in behaviors.py and Hal9000) moved the gaze
        # UP on screen (seen on the real robot: drowsy looked up).
        phi = -self._cy * self.MAX_EYE_ANGLE     # pitch: horizontal axis, up/down

        # Breathing (periodic lo/hi blend) removed: the "swelling" iris
        # looked odd. Fixed scale (self._tex, precomputed ONCE in __init__).
        # self.breath_period is still written by HalBehavior every tick
        # (duck typing) but no longer read here.
        big = self._tex

        # Rebuild the 3D point of the FRONT hemisphere of the globe for each
        # screen pixel (fixed globe outline, see the class docstring).
        R = WIDTH / 2.0
        X, Y = self._dx0, self._dy0
        Z = np.sqrt(np.clip(R * R - X * X - Y * Y, 0.0, None))

        # Inverse rotation (pitch then yaw, reverse order of the
        # canonical->gaze composition): brings the point back to the frame
        # where the texture was painted (centered gaze).
        cphi, sphi = cos(phi), sin(phi)
        Y1 = Y * cphi + Z * sphi
        Z1 = -Y * sphi + Z * cphi

        ctheta, stheta = cos(theta), sin(theta)
        X0 = X * ctheta - Z1 * stheta
        Y0 = Y1
        # Z0 = X*stheta + Z1*ctheta: not needed, flat 2D texture (see docstring)

        src_col = np.clip(self.PAD + WIDTH / 2.0 + X0, 0, self._big - 1).astype(np.int32)
        src_row = np.clip(self.PAD + HEIGHT / 2.0 + Y0, 0, self._big - 1).astype(np.int32)

        window = big[src_row, src_col]   # full 2D gather (uint8, fast)

        img = window.astype(np.float32) * self._circle * self.intensity

        # Catchlight: NO gather on the iris texture (the highlight is not a
        # property of the rotating iris, it is an external reflection on the
        # cornea), computed directly in screen space. Parallax from the real
        # projected 3D position of the eye pole after the FORWARD rotation
        # (here we want where the pole LANDS on screen, not where it comes
        # from on the texture), gain HIGHLIGHT_PARALLAX << 1 to stay almost
        # fixed.
        pole_x = R * sin(theta)
        pole_y = -R * cos(theta) * sin(phi)
        hlx = WIDTH / 2.0 + self.HIGHLIGHT_OFFSET[0] * WIDTH + pole_x * self.HIGHLIGHT_PARALLAX
        hly = HEIGHT / 2.0 + self.HIGHLIGHT_OFFSET[1] * HEIGHT + pole_y * self.HIGHLIGHT_PARALLAX
        hd2 = (self._xxg - hlx) ** 2 + (self._yy - hly) ** 2
        highlight = self.HIGHLIGHT_INTENSITY * np.exp(-hd2 / (2 * self.HIGHLIGHT_SIGMA ** 2))
        img = img + highlight[..., None] * self._circle

        small = np.clip(img, 0, 255).astype(np.uint8)
        step = self._render_step
        # Block upscale (nearest, almost free): image computed at
        # WIDTH/step x HEIGHT/step, spread back to WIDTH x HEIGHT for the SPI
        # transfer (see RENDER_STEP in __init__).
        full = np.repeat(np.repeat(small, step, axis=0), step, axis=1)
        self.dev.blit(full)

    def close(self):
        self.dev.fill((0, 0, 0))


class RealisticEyeSkin(Skin):
    """Realistic eye (generated iris, see make_iris.py; deliberately a bit creepy). Reuses
    HalBehavior as is (duck typing on _EyeRenderer, see its docstring): same
    waking/sleeping/direction following as HalSkin, but a photo rendering
    (spherical projection, no eyelid) instead of a procedural gradient.
    """
    name = "eye"

    def __init__(self, dev, iris_path=None):
        super().__init__(dev)
        path = iris_path or os.path.join(ASSETS_DIR, "iris.jpg")
        self.eye = _EyeRenderer(dev, path)
        self.beh = HalBehavior(self.eye)
        self._display_on = True

    def set_activity(self, moving, lr=None, omega=None, ry=None):
        self.beh.set_activity(moving, lr, omega, ry)

    def frame(self, dt, t):
        on = read_display_on()
        if on != self._display_on:
            self._display_on = on
            self.dev.backlight(on)
            if not on:
                self.dev.fill((0, 0, 0))
        if not on:
            return

        standing = is_standing()
        self.beh.set_standing(standing)
        if standing:
            act = read_activity()
            fresh = act.get("ts") is not None and (time.time() - act["ts"]) < ACTIVITY_STALE_S
            moving = fresh and act.get("moving", False)
            lr = act.get("lr", 0.0) if moving else 0.0
            # omega is kept independently of `moving`: a turn in place must
            # make the eye react, but the `moving` flag sent by the control
            # code does not always fire on a pure rotation depending on the
            # code path. Without this, HalBehavior never gets a rotation to
            # follow.
            omega = act.get("omega", 0.0) if fresh else 0.0
            # ry (right stick vertical): same logic as omega, gated only by
            # freshness (drives the up/down gaze, see behaviors.py::_st_walk).
            ry = act.get("ry", 0.0) if fresh else 0.0
            self.beh.set_activity(moving, lr, omega, ry)
        else:
            self.beh.set_activity(False, 0.0, 0.0)

        # Manual look (L2, a boolean only, see eye_look.py): override, read
        # even when the robot is not standing (the channel is independent of
        # the real movement). Only affects the eye; the body reacts
        # separately through control_modes.py::set_look().
        look = read_eye_look()
        look_fresh = look.get("ts") is not None and (time.time() - look["ts"]) < ACTIVITY_STALE_S
        self.beh.set_manual_look(look_fresh and look.get("active", False))
        self.beh.set_rocky(*read_face())   # see rocky_face.py

        self.beh.update(dt)
        self.eye.render(t)

    def close(self):
        self.eye.close()


class ScannerSkin(Skin):
    """Horizontal red line, KITT/Cylon scanner style (a "wow effect" with no
    extra hardware).

    The bar is fixed vertically; a hot spot sweeps left to right and back
    continuously. The back and forth uses a sine (not a linear ping-pong)
    for a natural ease at the ends, no abrupt bounce, same idea as the
    quintic smoothing used in the gait.
    """
    name = "scanner"

    SCAN_PERIOD_S = 2.2        # duration of one full back and forth
    LINE_Y_FRAC = 0.5          # vertical position of the line (0..1, 0.5=center)
    CORE_HALF_HEIGHT = 6       # thickness of the sharp core (px on each side)
    GLOW_HALF_HEIGHT = 18      # vertical extent of the blurred glow (px)
    HOTSPOT_SIGMA = 26         # width of the sharp hot spot along X (px)
    BASE_INTENSITY = 0.4       # red kept outside the hot spot (0..1); at 0.5
                               # the sweep was no longer noticeable
    HOTSPOT_INTENSITY = 1.0
    HALO_SIGMA = 70            # wide soft halo around the hot spot (px)
    HALO_INTENSITY = 0.22      # halo amplitude, added on top (subtle)

    def __init__(self, dev):
        super().__init__(dev)
        self._xs = np.arange(WIDTH, dtype=np.float32)
        line_y = int(HEIGHT * self.LINE_Y_FRAC)
        dy = np.abs(np.arange(HEIGHT, dtype=np.float32) - line_y)
        core = (dy <= self.CORE_HALF_HEIGHT).astype(np.float32)
        glow = np.exp(-(dy ** 2) / (2 * (self.GLOW_HALF_HEIGHT / 2.5) ** 2)) * 0.35
        self._vprofile = np.clip(core + glow, 0.0, 1.0)  # (H,), fixed, precomputed
        self._display_on = True

    def frame(self, dt, t):
        on = read_display_on()
        if on != self._display_on:
            self._display_on = on
            self.dev.backlight(on)
            if not on:
                self.dev.fill((0, 0, 0))
        if not on:
            return

        margin = self.HOTSPOT_SIGMA * 1.5
        x_center = margin + (WIDTH - 2 * margin) * (0.5 + 0.5 * sin(2 * pi * t / self.SCAN_PERIOD_S))

        core_gauss = np.exp(-((self._xs - x_center) ** 2) / (2 * self.HOTSPOT_SIGMA ** 2))
        halo_gauss = np.exp(-((self._xs - x_center) ** 2) / (2 * self.HALO_SIGMA ** 2))
        hotspot = self.BASE_INTENSITY \
            + (self.HOTSPOT_INTENSITY - self.BASE_INTENSITY) * core_gauss \
            + self.HALO_INTENSITY * halo_gauss
        hotspot = np.clip(hotspot, 0.0, self.HOTSPOT_INTENSITY)

        intensity = np.outer(self._vprofile, hotspot)  # (H, W), 0..~1
        img = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
        img[..., 0] = np.clip(intensity * 255.0, 0, 255).astype(np.uint8)
        self.dev.blit(img)


class CustomSkin(Skin):
    """Generic skin driven from the web page (templates/skin_custom.html):
    a solid color (color picker) or an uploaded still image. Avoids writing
    a new Python skin for each costume idea (color insert, droid head...).
    Static by nature (no animation): only redraws (fill/blit, expensive on
    the SPI bus) when the state REALLY changed, same caching idea as
    _display_on on the other skins.
    """
    name = "custom"

    def __init__(self, dev):
        super().__init__(dev)
        self._display_on = True
        self._last_mode = None
        self._last_color = None
        self._image_mtime = None
        self._image_cache = None

    def frame(self, dt, t):
        on = read_display_on()
        if on != self._display_on:
            self._display_on = on
            self.dev.backlight(on)
            if not on:
                self.dev.fill((0, 0, 0))
        if not on:
            return

        state = custom_skin_state.read_state()
        mode, color = state["mode"], tuple(state["color"])

        if mode == "image":
            try:
                mtime = os.path.getmtime(custom_skin_state.IMAGE_PATH)
            except OSError:
                mtime = None
            if mtime != self._image_mtime:
                # Image changed (or first time in image mode): reload and
                # force the redraw below even if the mode did not change.
                self._image_mtime = mtime
                self._image_cache = self._load_image(custom_skin_state.IMAGE_PATH)
                self._last_mode = None
            if self._image_cache is not None and self._last_mode != "image":
                self.dev.blit(self._image_cache)
                self._last_mode = "image"
        else:
            if mode != self._last_mode or color != self._last_color:
                self.dev.fill(color)
                self._last_mode, self._last_color = mode, color

    @staticmethod
    def _load_image(path):
        """PNG already resized to 240x240 by server.py on upload; resized
        here anyway (defense in depth, free if already 240x240)."""
        from PIL import Image
        im = Image.open(path).convert("RGB").resize((WIDTH, HEIGHT), Image.LANCZOS)
        return np.asarray(im, dtype=np.uint8)


class _TwinEyesRenderer:
    """Two white eyes with rounded corners on a black background ("rocky"
    skin, less unsettling than the single HAL style eye). Driven by
    HalBehavior through duck typing, like _EyeRenderer (set_gaze, set_mood,
    lid, gaze_slew, breath_period): same waking, sleeping, walk following and
    gaze toward what Rocky looks at.

    Emotions go through the SHAPE of the eyes, never the color:
    - speaking: the height follows the voice (intensity, see HalBehavior._apply_rocky);
    - listening: a bit bigger; thinking: the eye on the gaze side squints;
    - lying down (HalBehavior eyelid almost closed): two thin lines;
    - aggressive emote: frowning brows; dance: pulse on the beats;
    - expressions sent by Rocky (rocky_face expr), see EXPRESSIONS.
    Edges antialiased with a signed distance to the rounded rectangle.
    Nothing is sent to the screen if the image did not change (frees the SPI
    bus and the CPU)."""
    EYE_W = 52.0
    EYE_H = 84.0
    RADIUS = 18.0
    GAP = 40.0              # between the two eyes
    RANGE_X = 34.0          # max gaze displacement (px)
    RANGE_Y = 26.0
    COLOR = (244, 244, 240)
    SMOOTH_S = 0.12         # shape smoothing (time constant)
    LID_SMOOTH_S = 0.03     # eyelid (wink): a sharp snap, smoothed it did not read
    # At rest ("idle" behavior state, Rocky not directing the gaze): the
    # glances made for the realistic eye (every 0.3-0.8 s, almost the whole
    # screen) moved these two eyes too much. Here: a new glance every
    # IDLE_HOLD_*_S, half as far. Walking and Rocky's gaze: unchanged.
    IDLE_HOLD_MIN_S = 1.5
    IDLE_HOLD_MAX_S = 4.0
    IDLE_GAZE_SCALE = 0.5
    # Frowning brows during aggressive emotes, from the gamepad or Rocky
    # (see emote_now.py): top of the eyes cut at an angle, lower toward the
    # center.
    AGGRESSIVE_EMOTES = ("defensive_aggressive", "aggressive_stance")
    BROW_DROP = 0.42        # brow drop (fraction of the height)
    # Dance: the eyes pulse on the music beats (rhythm sent by Rocky, see
    # rocky_face beat): +PULSE on the beat, falling back quickly.
    PULSE = 0.12
    PULSE_DECAY = 5.0
    # Rest shape; each expression changes only a few values.
    # sx, sy: size of both eyes; scale_l/r, dy_l/r, open_l/r: per eye
    # (l = left of the screen); cut: smiling eyes; brow, brow_l/r: brows
    # (+ frowning toward the center, - drooping outward), on both eyes or
    # one; lid_top: top of both eyes planed flat; squint: the eye on the gaze
    # side squints; sparkle: small twinkling stars above the eyes; round:
    # corner rounding; tilt: head tilt (degrees); look_x/y: offset gaze;
    # sweep: sweeping gaze.
    # eq ("DJ eyes"): each eye becomes an equalizer, see _eq.
    NEUTRAL = {"sx": 1.0, "sy": 1.0, "scale_l": 1.0, "scale_r": 1.0, "dy_l": 0.0, "dy_r": 0.0, "open_l": 1.0,
               "open_r": 1.0, "cut": 0.0, "brow": 0.0, "brow_l": 0.0, "brow_r": 0.0, "lid_top": 0.0, "squint": 0.0,
               "sparkle": 0.0, "round": 1.0, "tilt": 0.0, "look_x": 0.0, "look_y": 0.0, "sweep": 0.0,
               "merge": 0.0, "red": 0.0, "glow": 0.0, "glitch": 0.0, "facets": 0.0, "proboscis": 0.0, "eq": 0.0,
               "amber": 0.0, "slit": 0.0, "ears": 0.0, "whiskers": 0.0}
    CAT_AMBER = (250, 196, 40)
    RED = (255, 28, 18)
    FLY_RED = (190, 40, 30)   # fruit fly eyes: dark red
    # Expressions sent by Rocky (rocky_face.EXPRESSIONS), they give him his
    # personality. Lessons from the mockups: a black dot in the eye read as a
    # pupil looking up-right (amazed uses stars above instead); wary looked
    # like impatient (now a single frowning brow); "all round" tender did
    # not read (now a head tilt and a small smile).
    EXPRESSIONS = {
        "happy":     {"cut": 1.0, "sy": 0.95},                                  # smiling eyes
        # curious: one eye bigger and higher read as "puzzled"; here wide
        # eyes, head slightly tilted (no smile, opposite side to tender),
        # gaze slightly up.
        "curious":   {"sx": 1.08, "sy": 1.12, "tilt": -8.0, "look_y": -0.2},
        "amazed":    {"sx": 1.15, "sy": 1.15, "sparkle": 1.0},                  # big, with stars
        "focused":   {"sy": 0.55, "sx": 1.05},                                  # squinting
        "searching": {"sy": 0.55, "sx": 1.05, "sweep": 1.0},                    # squinting, sweeping gaze
        "puzzled":   {"dy_l": -10.0, "dy_r": 8.0, "scale_r": 0.9},              # not at the same height
        "sad":       {"brow": -0.8, "sy": 0.92, "look_y": 0.3},                 # drooping corners, looking down
        "impatient": {"lid_top": 0.45, "look_x": 0.55, "look_y": -0.6},         # half closed, eye roll (bored)
        "wink":      {"open_r": 0.06},                                          # one eye closed
        "wary":      {"brow_r": 1.0, "scale_r": 0.92, "look_x": 0.3},           # one frowning brow, sideways look
        "tender":    {"tilt": 12.0, "cut": 0.4, "sx": 0.94, "sy": 0.94},        # head tilt, small smile
        "closed":    {"open_l": 0.06, "open_r": 0.06},                          # eyes closed (hide and seek, counting)
        # DJ eyes: during music, an equalizer jumping on the beats
        "dj":        {"eq": 1.0, "sx": 1.12, "sy": 1.05, "round": 0.45},
    }
    STAR = 16.0             # star size (amazed), px
    # DJ eyes equalizer: EQ_BARS bars per eye, bass on the nose side, treble
    # outward. Without the music spectrum (it would have to be sent from the
    # PC 15x/s): animated on the rhythm already received (see _pulse). Bass
    # hits on every beat, treble on half beats, with a slightly different
    # height each hit; a peak line falls back slowly.
    EQ_BARS = 4
    EQ_GAP = 3.0            # between two bars, px
    EQ_DECAY = (2.6, 3.4, 4.5, 6.5)     # fall of each bar after its hit (slow bass)
    EQ_FLOOR = (0.22, 0.18, 0.14, 0.12)
    EQ_PEAK_FALL = 0.9      # fall of the peak line (eye heights per second)
    EQ_PERIOD = 0.5         # music with no known rhythm: 120 beats per minute
    EQ_COLORS = ((40, 230, 90), (235, 225, 50), (255, 50, 35))   # low, middle, high (VU meter)
    EQ_DIM = 0.12           # unlit part of the bar: barely visible

    def __init__(self, dev):
        self.dev = dev
        self.beh = None             # HalBehavior, plugged in by the skin (Rocky state, expression)
        self.lid = 1.0
        self.intensity = 1.0
        self.breath_period = 3.2
        self.gaze_slew = 0.35
        self._gx = self._gy = 0.0
        self._cx = self._cy = 0.0
        self._idle_hold_until = 0.0
        self._shape = dict(self.NEUTRAL)
        self._surprise_t = None
        self._last_key = None
        self._t = None
        yy, xx = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float32)
        self._xx, self._yy = xx + 0.5, yy + 0.5
        self._color = np.array(self.COLOR, dtype=np.float32)

    def set_mood(self, intensity):
        self.intensity = max(0.0, min(1.5, intensity))

    def set_gaze(self, x, y):
        x, y = max(-1.0, min(1.0, x)), max(-1.0, min(1.0, y))
        beh = self.beh
        if beh is not None and beh.state == "idle" and getattr(beh, "_rocky_look", None) is None:
            # At rest: rarer and smaller glances (see IDLE_*)
            now = time.monotonic()
            if now < self._idle_hold_until:
                return
            self._idle_hold_until = now + random.uniform(self.IDLE_HOLD_MIN_S, self.IDLE_HOLD_MAX_S)
            x, y = x * self.IDLE_GAZE_SCALE, y * self.IDLE_GAZE_SCALE
        else:
            self._idle_hold_until = 0.0   # when back at rest, first glance right away
        self._gx, self._gy = x, y

    def _targets(self, t):
        beh = self.beh
        st = getattr(beh, "_rocky_state", None) if beh is not None else None
        expr = getattr(beh, "_rocky_expr", None) if beh is not None else None
        awake = beh is None or beh.state not in ("sleep", "waking")
        s = dict(self.NEUTRAL)
        if awake and st == "speaking":
            v = max(0.0, min(1.0, (self.intensity - 0.75) / 0.6))   # voice level
            s["sy"] = 0.82 + 0.3 * v
        elif awake and st == "listening":
            s["sx"] = s["sy"] = 1.07
        elif awake and st == "thinking":
            s["squint"] = 0.35
        if awake and expr in self.EXPRESSIONS:
            s.update(self.EXPRESSIONS[expr])
        if expr == "surprised":
            if self._surprise_t is None:
                self._surprise_t = t
            k = np.exp(-(t - self._surprise_t) / 1.2)
            s["sx"], s["sy"] = 1.05 + 0.25 * k, 1.08 + 0.35 * k
        else:
            self._surprise_t = None
        if awake and read_emote() in self.AGGRESSIVE_EMOTES:
            s.update(brow=1.0, cut=0.0)   # no smiling eyes while frowning
        return s

    def _pulse(self):
        """Size factor on the music beats (1 outside of dancing)."""
        beat = getattr(self.beh, "_rocky_beat", None) if self.beh is not None else None
        if not beat:
            return 1.0
        period, phase, ts = beat
        ph = (phase + (time.time() - ts) / period) % 1.0
        return 1.0 + self.PULSE * float(np.exp(-ph * self.PULSE_DECAY))

    @staticmethod
    def _hash01(k, b):
        """Pseudo-random number 0..1, the same for a given beat k and bar b."""
        return ((int(k) * 2654435761 + b * 40503) & 0xFFFF) / 65535.0

    def _eq_levels(self, now):
        """Height (0..1) of each equalizer bar at time now."""
        beat = getattr(self.beh, "_rocky_beat", None) if self.beh is not None else None
        if beat:
            period, phase, ts = beat
            t0 = ts - phase * period   # time of a beat
        else:
            period, t0 = self.EQ_PERIOD, 0.0
        x = (now - t0) / period
        n = int(np.floor(x)) + int(round(t0 / period))   # beat number, stable from one PC update to the next
        ph = x - np.floor(x)
        levels = []
        for b in range(self.EQ_BARS):
            decay = self.EQ_DECAY[b]
            if b == self.EQ_BARS - 1:   # treble: on every half beat
                k, p = 2 * n + (ph >= 0.5), (ph * 2.0) % 1.0
                hit = (0.5 + 0.5 * self._hash01(k, b)) * np.exp(-p * decay)
            else:
                hit = (0.55 + 0.45 * self._hash01(n, b)) * np.exp(-ph * decay)
                if b == self.EQ_BARS - 2 and ph >= 0.5:   # mid: an offbeat, weaker
                    hit = max(hit, 0.6 * self._hash01(2 * n + 1, b) * np.exp(-(ph - 0.5) * decay))
            wobble = 0.05 * np.sin(now * (5.0 + 3.1 * b) + b)
            floor = self.EQ_FLOOR[b]
            levels.append(float(np.clip(floor + (1.0 - floor) * hit + wobble, 0.0, 1.0)))
        return levels

    def _eq(self, eyes, cov, dt):
        """Image (HEIGHT, WIDTH, 3) of the equalizer eyes: bars lit from the
        bottom up to their level (green, yellow, red going up), unlit part
        barely visible, peak line. The eyes keep their shape (cov)."""
        levels = self._eq_levels(time.time())
        peaks = getattr(self, "_eq_peaks", None) or [0.0] * self.EQ_BARS
        self._eq_peaks = peaks = [max(lv, pk - self.EQ_PEAK_FALL * dt) for lv, pk in zip(levels, peaks)]
        levels, peaks = np.array(levels, np.float32), np.array(peaks, np.float32)
        # Computed only in the eyes' bounding box (4x fewer pixels than the screen, for the Pi 3B+)
        x0 = max(0, int(min(e[0] - e[2] / 2 for e in eyes)) - 2)
        x1 = min(WIDTH, int(max(e[0] + e[2] / 2 for e in eyes)) + 3)
        y0 = max(0, int(min(e[1] - e[3] / 2 for e in eyes)) - 6)
        y1 = min(HEIGHT, int(max(e[1] + e[3] / 2 for e in eyes)) + 3)
        full = cov
        cov = cov[y0:y1, x0:x1]
        xs, ys = self._xx[0, x0:x1], self._yy[y0:y1, :1]
        lit = np.zeros_like(cov)
        cap = np.zeros_like(cov)
        bars = np.zeros_like(cov)
        frac = np.zeros_like(cov)
        for x, y, ew, eh, _, inner, _ in eyes:
            slot = ew / self.EQ_BARS
            u = xs - (x - ew / 2)   # 0..ew across this eye
            inside = (u >= 0) & (u < ew)
            idx = np.clip((u // slot).astype(int), 0, self.EQ_BARS - 1)
            band = (self.EQ_BARS - 1 - idx) if inner > 0 else idx   # bass on the nose side
            w = u % slot
            col = (np.clip(0.5 + np.minimum(w - self.EQ_GAP / 2, slot - self.EQ_GAP / 2 - w), 0.0, 1.0)
                   * inside)[None, :]
            bottom = y + eh / 2
            top = (bottom - levels[band] * eh)[None, :]
            peak_y = (bottom - peaks[band] * eh)[None, :] - 2.0
            lit = np.maximum(lit, col * np.clip(0.5 + (ys - top), 0.0, 1.0))
            cap = np.maximum(cap, col * np.clip(1.6 - np.abs(ys - peak_y), 0.0, 1.0))
            bars = np.maximum(bars, col * np.ones_like(ys))
            frac = np.where(inside[None, :], np.clip((bottom - ys) / max(eh, 1.0), 0.0, 1.0), frac)
        c0, c1, c2 = (np.array(c, np.float32) for c in self.EQ_COLORS)
        f = frac[..., None]
        grad = c0 + (c1 - c0) * np.clip(f / 0.55, 0.0, 1.0) + (c2 - c1) * np.clip((f - 0.55) / 0.35, 0.0, 1.0)
        on = np.maximum(lit, cap)
        out = np.zeros(full.shape + (3,), np.float32)
        out[y0:y1, x0:x1] = (cov * (on + bars * (1.0 - on) * self.EQ_DIM))[..., None] * grad
        return out

    @staticmethod
    def _box(X, Y, w, h, r):
        """Coverage (0..1) of a rounded rectangle centered on the origin (X, Y:
        coordinates in the eye frame)."""
        r = min(r, w / 2, h / 2)
        qx = np.abs(X) - (w / 2 - r)
        qy = np.abs(Y) - (h / 2 - r)
        d = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - r
        return np.clip(0.5 - d, 0.0, 1.0)

    def _eye(self, cx, cy, w, h, r, cut=0.0, top_cut=0.0, brow=0.0, inner=1, tilt_deg=0.0):
        """Coverage (0..1) of an eye centered at (cx, cy), tilted by tilt_deg:
        rounded rectangle, top optionally planed flat (top_cut, px), bottom
        optionally eaten by an arc (cut, happy), top cut at an angle (brow:
        + lower toward the center, - toward the outside; inner: +1 if the
        screen center is to the right of this eye)."""
        a = np.radians(tilt_deg)
        dx, dy = self._xx - cx, self._yy - cy
        X, Y = dx * np.cos(a) + dy * np.sin(a), -dx * np.sin(a) + dy * np.cos(a)   # eye frame
        cov = self._box(X, Y, w, h, r)
        top = -h / 2 + top_cut
        if top_cut > 0.5:   # eyelid: STRAIGHT cut, sharp corners (not a smaller eye)
            cov *= np.clip(Y - top + 0.5, 0.0, 1.0)
        if cut > 0.01:
            R = w * 0.95
            ey = h / 2 + R * 0.55 - cut * h * 0.42
            de = (np.hypot(X / R, (Y - ey) / (R * 0.8)) - 1.0) * R * 0.8
            cov *= np.clip(0.5 + de, 0.0, 1.0)
        if abs(brow) > 0.01:
            outer_x, inner_x = -inner * w / 2, inner * w / 2
            y_in = top + max(brow, 0.0) * self.BROW_DROP * h
            y_out = top + max(-brow, 0.0) * self.BROW_DROP * h
            slope = (y_in - y_out) / (inner_x - outer_x)
            y_line = y_out + slope * (X - outer_x)
            cov *= np.clip(0.5 + (Y - y_line) / np.sqrt(1 + slope * slope), 0.0, 1.0)
        return cov

    def _star(self, cx, cy, size):
        """Four-pointed star (astroid): the cartoon sparkle."""
        if size < 1.0:
            return 0.0
        q = (np.abs(self._xx - cx) / size) ** (2 / 3) + (np.abs(self._yy - cy) / size) ** (2 / 3)
        return np.clip((1.0 - q) * size * 0.6, 0.0, 1.0)


    # While speaking, the eye pulses with his voice: no breathing, and a
    # glow from HAL_VOICE_DIM (silence) to HAL_VOICE_BRIGHT (loud voice),
    # from the level sent by the PC (smoothed by HalBehavior).
    HAL_VOICE_DIM = 0.35
    HAL_VOICE_BRIGHT = 1.5
    FULL_EYES = ("hal",)
    HAL_GAZE_SLEW = 0.06
    HAL_BREATH_S = 4.0

    def _render_hal(self, t):
        hal = self.__dict__.get("_hal")
        if hal is None:
            hal = self._hal = Hal9000(dev=self.dev)
            hal.breath_period = self.HAL_BREATH_S
        hal.gaze_slew = self.HAL_GAZE_SLEW
        # Fixed, straight ahead: no upward gaze while thinking, no glances
        # (the red eye looked like it was staring at the ceiling)
        hal.set_gaze(0.0, 0.0)
        beh = self.beh
        if beh is not None and getattr(beh, "_rocky_state", None) == "speaking":
            level = max(0.0, min(1.0, getattr(beh, "_rocky_level", 0.0)))
            hal.breath_lo, hal.breath_amp = 1.0, 0.0
            hal.set_mood(self.HAL_VOICE_DIM + (self.HAL_VOICE_BRIGHT - self.HAL_VOICE_DIM) * level)
        else:
            hal.breath_lo, hal.breath_amp = 0.78, 0.22   # hal9000.py breathing
            hal.set_mood(self.intensity)
        hal.lid = self.lid
        hal.render(t)
        self._last_key = ("hal",)   # when the eyes come back: redraw everything
        self._t = t

    def render(self, t):
        beh = self.beh
        expr = getattr(beh, "_rocky_expr", None) if beh is not None else None
        if expr in self.FULL_EYES:
            self._render_hal(t)
            return
        dt = 0.0 if self._t is None else max(0.0, t - self._t)
        self._t = t
        self._cx += (self._gx - self._cx) * self.gaze_slew
        self._cy += (self._gy - self._cy) * self.gaze_slew
        k = 1.0 - np.exp(-dt / self.SMOOTH_S) if dt > 0 else 1.0
        k_lid = 1.0 - np.exp(-dt / self.LID_SMOOTH_S) if dt > 0 else 1.0
        for key, val in self._targets(t).items():
            self._shape[key] += (val - self._shape[key]) * (k_lid if key in ("open_l", "open_r") else k)
        s = self._shape
        pulse = self._pulse()   # after smoothing, otherwise it would flatten the pulse
        pulse = 1.0 + (pulse - 1.0) * (1.0 - min(1.0, s["eq"]))   # equalizer: its bars already keep the beat
        w = self.EYE_W * s["sx"] * pulse
        h = max(4.0, self.EYE_H * s["sy"] * pulse * max(0.05, self.lid))
        look_x = s["look_x"] + s["sweep"] * 0.75 * np.sin(t * 2.4)
        cx = WIDTH / 2 + max(-1.2, min(1.2, self._cx + look_x)) * self.RANGE_X
        cy = HEIGHT / 2 + max(-1.2, min(1.2, self._cy + s["look_y"])) * self.RANGE_Y
        half = (self.GAP / 2 + self.EYE_W / 2) * (1.0 - min(1.0, s["merge"]))   # merge 1: a single eye
        side = 1 if self._cx > 0 else -1
        r = self.RADIUS * s["round"]
        tilt = s["tilt"]
        ca, sa = np.cos(np.radians(tilt)), np.sin(np.radians(tilt))
        eyes = []
        for which, off, inner in (("l", -half, 1), ("r", half, -1)):
            ew = w * s["scale_" + which]
            eh = max(4.0, h * s["scale_" + which] * max(0.04, s["open_" + which]))
            squint = s["squint"] if (side < 0) == (which == "l") else 0.0
            top_cut = eh * max(s["lid_top"], squint)
            dy = s["dy_" + which]
            # head tilt: the pair of eyes rotates around its center
            ex, ey = cx + off * ca - dy * sa, cy + off * sa + dy * ca
            eyes.append((ex, ey, ew, eh, top_cut, inner, s["brow"] + s["brow_" + which]))
        twinkle = s["sparkle"] * (0.65 + 0.35 * np.sin(t * 7.0)) if s["sparkle"] > 0.05 else 0.0
        glitch = s["glitch"] > 0.05
        eq = s["eq"] > 0.05
        key = tuple(round(v * 2) for e in eyes for v in e[:5]) + tuple(round(e[6] * 20) for e in eyes) + tuple(
            round(v * 20) for v in (s["cut"], s["round"], tilt / 10, twinkle, s["red"], s["glow"], s["facets"],
                                    s["proboscis"], s["amber"], s["slit"], s["ears"], s["whiskers"]))
        if key == self._last_key and not glitch and not eq:
            return   # nothing moved: no resend to the screen (glitch and equalizer change every frame)
        self._last_key = key
        cov = np.maximum(*(self._eye(x, y, ew, eh, r, s["cut"], top_cut, brow, inner, tilt)
                           for x, y, ew, eh, top_cut, inner, brow in eyes))
        if twinkle:
            # amazed: a twinkling star above each eye, on the outer side
            for x, y, ew, eh, _, inner, _ in eyes:
                cov = np.maximum(cov, self._star(x - inner * ew * 0.66, y - eh * 0.56, self.STAR * twinkle))
        img = cov[..., None] * self._tint(s)
        if eq:
            k_eq = min(1.0, s["eq"])
            img = img * (1.0 - k_eq) + self._eq(eyes, cov, dt) * k_eq
        else:
            self._eq_peaks = None
        self.dev.blit(np.clip(img, 0, 255).astype(np.uint8))


    def _tint(self, s):
        red = np.array(self.RED, np.float32) * (1 - s["facets"]) + np.array(self.FLY_RED, np.float32) * s["facets"]
        a = min(1.0, s["amber"])
        base = self._color * (1 - a) + np.array(self.CAT_AMBER, np.float32) * a
        return base * (1 - min(1.0, s["red"])) + red * min(1.0, s["red"])


    def close(self):
        self.dev.fill((0, 0, 0))


class RockyEyesSkin(RealisticEyeSkin):
    """"rocky" skin: two eyes (see _TwinEyesRenderer). Same integration as
    RealisticEyeSkin (robot state, walking, manual look, Rocky), only the
    rendering differs."""
    name = "rocky"

    def __init__(self, dev):
        Skin.__init__(self, dev)
        self.eye = _TwinEyesRenderer(dev)
        self.beh = HalBehavior(self.eye)
        self.eye.beh = self.beh
        self._display_on = True

    def frame(self, dt, t):
        was_on = self._display_on
        super().frame(dt, t)
        if self._display_on != was_on:
            self.eye._last_key = None   # screen turned back on (or off): redraw everything


SKINS = {
    RockyEyesSkin.name: RockyEyesSkin,
    HalSkin.name: HalSkin,
    ScannerSkin.name: ScannerSkin,
    RealisticEyeSkin.name: RealisticEyeSkin,
    CustomSkin.name: CustomSkin,
}


def make_skin(name, dev, **kw):
    if name not in SKINS:
        raise ValueError(f"unknown skin '{name}'. Available: {list(SKINS)}")
    return SKINS[name](dev, **kw)
