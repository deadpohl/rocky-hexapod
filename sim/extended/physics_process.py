# Rocky hexapod -- by DeadPohl (https://www.instagram.com/_deadpohl_)
# SPDX-License-Identifier: PolyForm-Noncommercial-1.0.0
"""
physics_process.py -- one test with gravity, contacts and servo torque, in PyBullet.
Started by physics.py, not by hand: a separate process, because PyBullet would
hold up the simulated robot, which runs in real time.

The robot model, its torque and speed limits and the friction of its feet are the
ones of sim/physics/run_pybullet.py. stdin: {"targets": joint angles (rad) at
RATE Hz, "height": hips above the ground at the start (m), "settle": seconds on
his feet before the test starts}. stdout: what
happened, one frame out of two.
"""
import json
import os
import sys

RATE = 60                    # orders to the servos per second
FRAME_EVERY = 2              # orders per frame: 30 frames per second
PRESSED_N = 0.5              # a foot that carries less than this does not count as slipping


def run(p, model, d):
    p.connect(p.DIRECT)
    p.setGravity(0, 0, -9.81)
    floor = p.createMultiBody(0, p.createCollisionShape(p.GEOM_PLANE))
    p.changeDynamics(floor, -1, lateralFriction=1.0)         # as plane.urdf, used by run_pybullet.py
    robot = model._load_robot(p, [0, 0, d["height"] + 0.001])
    names = {p.getJointInfo(robot, j)[1].decode(): j for j in range(p.getNumJoints(robot))}
    joints = [names[f"{m[4]}_{j}"] for m in model.config.LEG_MOUNTS for j in ("coxa", "femur", "tibia")]
    feet = joints[2::3]
    for j in feet:
        p.changeDynamics(robot, j, lateralFriction=1.2, spinningFriction=0.05, restitution=0.0)
    masses = {j: p.getDynamicsInfo(robot, j)[0] for j in (-1, *joints)}
    to_origin = p.invertTransform(*p.getDynamicsInfo(robot, -1)[3:5])
    for j, q in zip(joints, d["targets"][0]):
        p.resetJointState(robot, j, q)

    steps = model.PHYS_HZ // RATE
    load, slip = [0.0] * 18, [0.0] * 6

    def order(targets):
        for j, q in zip(joints, targets):
            p.setJointMotorControl2(robot, j, p.POSITION_CONTROL, targetPosition=q, force=model.MAX_TORQUE, maxVelocity=model.MAX_VEL)
        for _ in range(steps):
            p.stepSimulation()
            for k, state in enumerate(p.getJointStates(robot, joints)):
                load[k] += abs(state[3]) / steps / FRAME_EVERY

    def touching():
        """Points on the ground: [link, x, y, force]."""
        return [[c[3], *c[5][:2], c[9]] for c in p.getContactPoints(robot, floor) if c[8] < 0.001]

    def slide(contacts):
        for link, x, y, force in contacts:
            if link in feet and force > PRESSED_N:
                s = p.getLinkState(robot, link, computeLinkVelocity=1)
                v, w, arm = s[6], s[7], (x - s[0][0], y - s[0][1], -s[0][2])
                slip[feet.index(link)] += ((v[0] + w[1] * arm[2] - w[2] * arm[1]) ** 2
                                           + (v[1] + w[2] * arm[0] - w[0] * arm[2]) ** 2) ** 0.5 / RATE

    def frame(contacts):
        com, orientation = p.getBasePositionAndOrientation(robot)
        pos, turn = p.multiplyTransforms(com, orientation, *to_origin)
        centers = [(masses[-1], com)] + [(masses[j], p.getLinkState(robot, j)[0]) for j in joints]
        whole = sum(masses.values())
        return {
            "pos": pos, "rot": p.getMatrixFromQuaternion(turn), "joints": [s[0] for s in p.getJointStates(robot, joints)],
            "com": [sum(m * c[i] for m, c in centers) / whole for i in range(2)],
            "down": sorted({feet.index(c[0]) for c in contacts if c[0] in feet}),
            "body": any(c[0] not in feet for c in contacts), "points": [c[1:3] for c in contacts],
            "load": [v / model.MAX_TORQUE for v in load], "slip": list(slip)}

    for _ in range(round(d["settle"] * RATE)):
        load[:] = [0.0] * 18
        order(d["targets"][0])
    load[:] = [v * FRAME_EVERY for v in load]                # of one order, not two
    frames = [frame(touching())]
    for k, targets in enumerate(d["targets"][1:], 1):
        if k % FRAME_EVERY == 1:
            load[:] = [0.0] * 18
        order(targets)
        contacts = touching()
        slide(contacts)
        if k % FRAME_EVERY == 0:
            frames.append(frame(contacts))
    p.disconnect()
    return {"frames": frames}


def main():
    out = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)            # what PyBullet and the imports print must not mix with the answer
    try:
        import pybullet
    except ImportError:
        json.dump({"missing": True}, out)
        return out.close()
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path[0:1] = [os.path.join(os.path.dirname(here), "physics")]
    import run_pybullet
    json.dump(run(pybullet, run_pybullet, json.load(sys.stdin)), out)
    out.close()


if __name__ == "__main__":
    main()
