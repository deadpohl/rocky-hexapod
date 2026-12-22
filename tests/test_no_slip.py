# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""A foot on the ground does not slide. Real code path (main.Hexapod.control_step),
scripted gamepad scenarios (sim/physics/walk_audit.py): start, stop, reversals,
pushing the stick again during a stop, turbo, gait changes while walking."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sim", "physics"))
import walk_audit as W  # noqa: E402

CASES = [
    ("start_stop", "tripod", W.SCENARIOS["start_stop"]),
    ("start_stop", "metachronal", W.SCENARIOS["start_stop"]),
    ("reverse", "tetrapod", W.SCENARIOS["reverse"]),
    ("rot_reverse", "tripod", W.SCENARIOS["rot_reverse"]),
    ("strafe_rot", "ripple", W.SCENARIOS["strafe_rot"]),
    ("repress", "tripod", W.SCENARIOS["repress"]),
    ("turbo", "tripod", W.SCENARIOS["turbo"]),
    ("switch", "tripod", [(3, W.F), (3, dict(W.F, gait="tetrapod")), (4, {})]),
    ("switch", "metachronal", [(3, W.F), (3, dict(W.F, gait="tripod")), (4, {})]),
    ("switch_stop", "ripple", [(3, W.F), (0.3, {}), (3, dict(gait="wave"))]),
]


@pytest.mark.parametrize("name,gait,script", CASES, ids=[f"{n}-{g}" for n, g, _ in CASES])
def test_a_foot_on_the_ground_does_not_slide(name, gait, script):
    r = W.run(script, gait, name, verbose=False)
    assert r["slip_total"] < 1.0, r["slip"]      # total in mm, feet less than 2 mm from the ground
    assert r["nground"][0] >= 3, r["nground"]    # never fewer than 3 feet on the ground
    assert not r["end_air"], r["end_air"]        # no leg left in the air after the stop
