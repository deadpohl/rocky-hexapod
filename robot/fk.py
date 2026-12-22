# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
fk.py -- DIRECT kinematics (forward kinematics) for a leg.

Input: the "wire" angles (degrees, what serial_driver sends in an S frame,
BEFORE firmware inversion), the body height.
Output: 3D positions shoulder / coxa_end / knee / foot, same conventions as
ik.py (X=forward, Y=up, Z=left, mm).

Exactly inverts the ik.solve_leg chain:
    wire = rel + REST_*_DEG + SERVO_TRIM_DEG
    abs  = rel + neutral offsets (depend on body_height, see _neutral_offsets)
then geometry identical to ik._ik_core.

Self-test: python fk.py -> IK-to-FK round trip on the 6 legs, several body
heights and positions; the error must be < 0.01 mm.
"""

from math import radians, degrees, cos, sin

import config
import ik as _ik


def _wire_to_rel(label, coxa_wire, femur_wire, tibia_wire):
    """Removes REST_*_DEG and the per-servo trim (last stage of solve_leg)."""
    t = config.SERVO_TRIM_DEG
    coxa_rel  = coxa_wire  - config.REST_COXA_DEG  - t[f"{label}_coxa"]
    femur_rel = femur_wire - config.REST_FEMUR_DEG - t[f"{label}_femur"]
    tibia_rel = tibia_wire - config.REST_TIBIA_DEG - t[f"{label}_tibia"]
    return coxa_rel, femur_rel, tibia_rel


def fk_leg(leg_index, coxa_wire, femur_wire, tibia_wire, body_height):
    """3D joint positions for given wire angles.

    Returns dict:
        shoulder, coxa_end, knee, foot: tuples (x, y, z) mm
        coxa_abs_deg:  absolute coxa heading in the XZ plane (0 = X+)
        femur_abs_deg: femur tilt vs horizontal (+ = upward)
        tibia_abs_deg: tibia tilt vs horizontal (-90 = straight down)
    """
    mount_x, mount_z, base_ang_deg, _grp, label = config.LEG_MOUNTS[leg_index]
    coxa_rel, femur_rel, tibia_rel = _wire_to_rel(
        label, coxa_wire, femur_wire, tibia_wire)

    femur_neu, tibia_neu = _ik._neutral_offsets(leg_index, body_height)
    femur_abs = radians(femur_rel + femur_neu)          # vs horizontal
    tibia_interior = radians(tibia_rel + tibia_neu)     # = pi - knee angle
    coxa_abs = radians(base_ang_deg + coxa_rel)         # absolute XZ heading

    # Tibia direction = femur direction folded back by tibia_interior
    tibia_abs = femur_abs - tibia_interior

    ca, sa = cos(coxa_abs), sin(coxa_abs)
    shoulder = (mount_x, body_height, mount_z)
    coxa_end = (shoulder[0] + ca * config.COXA_LENGTH,
                body_height,
                shoulder[2] + sa * config.COXA_LENGTH)
    knee = (coxa_end[0] + ca * cos(femur_abs) * config.FEMUR_LENGTH,
            coxa_end[1] + sin(femur_abs) * config.FEMUR_LENGTH,
            coxa_end[2] + sa * cos(femur_abs) * config.FEMUR_LENGTH)
    ball = (knee[0] + ca * cos(tibia_abs) * config.TIBIA_LENGTH,
            knee[1] + sin(tibia_abs) * config.TIBIA_LENGTH,
            knee[2] + sa * cos(tibia_abs) * config.TIBIA_LENGTH)
    # foot = lowest point of the ball (on the ground); hook = tip of the blade (display)
    foot = (ball[0], ball[1] - config.FOOT_RADIUS_MM, ball[2])
    blade_abs = tibia_abs - radians(config.TIBIA_LINE_OFFSET_DEG)
    hook = (knee[0] + ca * cos(blade_abs) * config.TIBIA_BLADE_MM,
            knee[1] + sin(blade_abs) * config.TIBIA_BLADE_MM,
            knee[2] + sa * cos(blade_abs) * config.TIBIA_BLADE_MM)

    return {
        "shoulder": shoulder, "coxa_end": coxa_end, "knee": knee, "foot": foot, "ball": ball,
        "hook": hook,
        "coxa_abs_deg":  degrees(coxa_abs),
        "femur_abs_deg": degrees(femur_abs),
        "tibia_abs_deg": degrees(tibia_abs),
    }


def fk_all(angles18, body_height):
    """FK of the 6 legs. angles18 = S-frame order (L1,L2,L3,R1,R2,R3 x coxa,femur,tibia)."""
    return [fk_leg(i, angles18[i*3], angles18[i*3+1], angles18[i*3+2], body_height)
            for i in range(6)]


def neutral_wire_angles(body_height):
    """Wire angles giving the neutral 'horizontal femur, vertical-down tibia'.

    femur_abs = 0 deg, interior tibia = 90 deg (knee at 90 deg means the
    tibia drops straight down), coxa along the mount axis. Feet on the
    ground if body_height = TIBIA_LENGTH.
    """
    t = config.SERVO_TRIM_DEG
    angles = []
    for i, (_mx, _mz, _ba, _g, label) in enumerate(config.LEG_MOUNTS):
        femur_neu, tibia_neu = _ik._neutral_offsets(i, body_height)
        angles.append(config.REST_COXA_DEG + t[f"{label}_coxa"])
        angles.append((0.0 - femur_neu) + config.REST_FEMUR_DEG + t[f"{label}_femur"])
        angles.append((90.0 - tibia_neu) + config.REST_TIBIA_DEG + t[f"{label}_tibia"])
    return angles


# -- Self-test: IK -> FK round trip -----------------------------------------
if __name__ == "__main__":
    from ik import solve_leg, get_rest_foot_position

    def dist(a, b):
        return sum((a[k] - b[k]) ** 2 for k in range(3)) ** 0.5

    worst = 0.0
    n_ok = n_skip = 0
    for bh in (60.0, 80.0, 110.0):
        for i in range(6):
            rest = get_rest_foot_position(i, bh)
            for dx, dy, dz in ((0, 0, 0), (25, 15, -20), (-30, 40, 15),
                               (10, 70, 0), (-15, 5, 30)):
                foot = (rest[0] + dx, rest[1] + dy, rest[2] + dz)
                r = solve_leg(i, foot, bh)
                if not r["valid"] or r["clamped"]:
                    n_skip += 1
                    continue
                f = fk_leg(i, r["coxa_deg"], r["femur_deg"], r["tibia_deg"], bh)
                e = max(dist(f["foot"], foot),
                        dist(f["knee"], r["joints"]["knee"]))
                worst = max(worst, e)
                n_ok += 1
    print(f"IK-to-FK round trip: {n_ok} poses tested, {n_skip} out of limits skipped")
    print(f"Max error: {worst:.6f} mm  ({'OK' if worst < 0.01 else 'FAIL'})")

    bh_n = config.TIBIA_LENGTH + config.FOOT_RADIUS_MM
    print("\nNeutral 'flat femur / vertical tibia' at body_height = TIBIA_LENGTH + FOOT_RADIUS_MM "
          f"({bh_n:.2f} mm):")
    wires = neutral_wire_angles(bh_n)
    legs = fk_all(wires, bh_n)
    for i, leg in enumerate(legs):
        label = config.LEG_MOUNTS[i][4]
        w = wires[i*3:i*3+3]
        print(f"  {label}: wire=({w[0]:6.1f},{w[1]:6.1f},{w[2]:6.1f})  "
              f"foot y={leg['foot'][1]:7.3f} mm  "
              f"femur_abs={leg['femur_abs_deg']:6.2f} deg  tibia_abs={leg['tibia_abs_deg']:7.2f} deg")
