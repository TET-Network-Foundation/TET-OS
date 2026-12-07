#!/usr/bin/env python3
"""Simulation: no robot moved. Run one episode of a world in MuJoCo and write the simulator's own log.

    python3 simrun.py --world door3 --seed 7 --out DIR

Needs MuJoCo (the Python package `mujoco`) and a tet-cli build (TET_CLI, as for every demo here): the
door opens only after the two notebooks agreed a record with the one-time permit (permit.py).

Writes into DIR:
    sim.jsonl    the log. Line 1 is the header: the sha256 of the model file, the time step, the seed,
                 the MuJoCo version and the log rate. Then one row per 1/RATE_HZ seconds of simulation
                 time: t (seconds since the start of the run), R-2's position and heading, every
                 joint's angle, velocity and actuator force, every contact with its normal force, and
                 the parcel's position and orientation. A row where something happened carries "event".
    permit.json  each request at door 3 and its outcome, as the run saw it; no check result.
    record/      the record material build.py checks again (permit.py write_material).
    geoms.json   the world's shapes as the compiled model holds them, for the page's 3D view.

The run is the same bit for bit on one machine with the same seed, model and MuJoCo version (the log's
sha256 is the test). Across machines or versions it is not promised: floating point may differ.
"""

import argparse
import hashlib
import json
import math
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
WORLDS = os.path.join(HERE, "worlds")
RATE_HZ = 20
DIGITS = 5
BANNER = "simulation: no robot moved"

# R-2's wheels: radius and half the distance between them, as in worlds/door3.xml
WHEEL_R = 0.1
HALF_TRACK = 0.23


def r(x):
    return round(float(x), DIGITS) + 0.0  # + 0.0 turns -0.0 into 0.0, so equal states print equally


def yaw_of(q):
    w, x, y, z = q
    return math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))


def wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


class Door3Episode:
    """R-2 drives along hallway B to door 3, asks, and goes in only if the door opened; leaves the
    parcel in room 3 by tilting its tray, backs out, the door closes, R-2 asks again with the same
    permit, is refused, and drives away. Every motion is computed by MuJoCo from the wheel, tray and
    door actuators; this class only sets their targets."""

    JOINTS = ("wheel_l", "wheel_r", "tray", "door3_hinge")
    DOOR_OPEN = 1.6
    MAX_T = 60.0

    def __init__(self, mj, model, data, ask):
        self.mj, self.m, self.d, self.ask = mj, model, data, ask
        self.base = model.joint("r2_base").qposadr[0]
        self.parcel = model.joint("parcel").qposadr[0]
        self.act = {n: model.actuator(n).id for n in ("wheel_l", "wheel_r", "tray", "door3")}
        self.plan = [("go", 9.0, 0.0), ("face", math.pi / 2), ("ask",), ("wait_door", self.DOOR_OPEN - 0.1),
                     ("go", 9.0, 2.75), ("tray", 0.9, 1.5), ("tray", 0.0, 1.0), ("back", 0.0),
                     ("close",), ("wait_door_closed",), ("ask",), ("face", math.pi), ("go", 6.0, 0.0), ("stop", 1.0)]
        self.step_i, self.hold_until, self.events = 0, None, []
        self.opened = None

    def pose(self):
        q = self.d.qpos
        return q[self.base], q[self.base + 1], q[self.base + 2], yaw_of(q[self.base + 3:self.base + 7])

    def drive(self, v, w):
        self.d.ctrl[self.act["wheel_l"]] = (v - w * HALF_TRACK) / WHEEL_R
        self.d.ctrl[self.act["wheel_r"]] = (v + w * HALF_TRACK) / WHEEL_R

    def door_angle(self):
        return self.d.qpos[self.m.joint("door3_hinge").qposadr[0]]

    def control(self):
        """Sets the actuator targets for this step. Returns False when the plan is finished."""
        if self.step_i >= len(self.plan):
            self.drive(0, 0)
            return False
        st = self.plan[self.step_i]
        x, y, _, yaw = self.pose()
        t = self.d.time
        done = False
        if st[0] == "go":
            dx, dy = st[1] - x, st[2] - y
            dist = math.hypot(dx, dy)
            err = wrap(math.atan2(dy, dx) - yaw)
            if dist < 0.03:
                self.drive(0, 0)
                done = True
            elif abs(err) > 0.25:
                self.drive(0, max(-1.2, min(1.2, 3 * err)))
            else:
                self.drive(min(0.6, 1.2 * dist), 3 * err)
        elif st[0] == "back":
            dist = y - st[1]
            if dist < 0.03:
                self.drive(0, 0)
                done = True
            else:
                err = wrap(math.pi / 2 - yaw) - 2.0 * (x - 9.0)  # reversing: the sign of the offset term flips
                self.drive(-min(0.5, 1.2 * dist), 3 * err)
        elif st[0] == "face":
            err = wrap(st[1] - yaw)
            if abs(err) < 0.01:
                self.drive(0, 0)
                done = True
            else:
                self.drive(0, max(-1.2, min(1.2, 3 * err)))
        elif st[0] == "ask":
            self.drive(0, 0)
            ok = self.ask()
            self.events.append(("ask", ok))
            n = sum(1 for e in self.events if e[0] == "ask")
            self.event = f"ask {n}: door 3 {'opens' if ok else 'stays closed, request refused'}"
            if ok:
                self.d.ctrl[self.act["door3"]] = self.DOOR_OPEN
            else:
                self.opened = False
            done = True
        elif st[0] == "wait_door":
            done = self.door_angle() >= st[1]
        elif st[0] == "tray":
            self.d.ctrl[self.act["tray"]] = st[1]
            if self.hold_until is None:
                self.hold_until = t + st[2]
            if t >= self.hold_until:
                self.hold_until = None
                done = True
        elif st[0] == "close":
            self.d.ctrl[self.act["door3"]] = 0.0
            self.event = "door 3 closes"
            done = True
        elif st[0] == "wait_door_closed":
            done = self.door_angle() <= 0.02
        elif st[0] == "stop":
            self.drive(0, 0)
            if self.hold_until is None:
                self.hold_until = t + st[1]
            if t >= self.hold_until:
                self.hold_until = None
                done = True
        if done:
            self.step_i += 1
        return True

    def row(self):
        m, d, mj = self.m, self.d, self.mj
        x, y, z, yaw = self.pose()
        joints = {}
        for n in self.JOINTS:
            j = m.joint(n)
            a = [i for i in range(m.nu) if m.actuator_trnid[i][0] == j.id]
            joints[n] = [r(d.qpos[j.qposadr[0]]), r(d.qvel[j.dofadr[0]]), r(d.actuator_force[a[0]]) if a else 0.0]
        contacts = []
        f6 = __import__("numpy").zeros(6)
        for i in range(d.ncon):
            c = d.contact[i]
            mj.mj_contactForce(m, d, i, f6)
            contacts.append([mj.mj_id2name(m, mj.mjtObj.mjOBJ_GEOM, c.geom1), mj.mj_id2name(m, mj.mjtObj.mjOBJ_GEOM, c.geom2), r(f6[0])])
        p = d.qpos[self.parcel:self.parcel + 7]
        out = {"t": r(d.time), "r2": [r(x), r(y), r(z), r(yaw)], "joints": joints, "contacts": contacts,
               "parcel": [r(v) for v in p]}
        return out


def geoms(mj, m, d):
    """Every geom as the model was compiled: name, type, size, its body, position and orientation in
    that body, colour. The page draws the world from this and moves the bodies by the log."""
    names = {mj.mjtGeom.mjGEOM_PLANE: "plane", mj.mjtGeom.mjGEOM_BOX: "box", mj.mjtGeom.mjGEOM_SPHERE: "sphere",
             mj.mjtGeom.mjGEOM_CYLINDER: "cylinder"}
    out = []
    for i in range(m.ngeom):
        g = m.geom(i)
        out.append({"name": g.name, "type": names.get(int(g.type[0]), str(int(g.type[0]))),
                    "body": m.body(int(g.bodyid[0])).name, "size": [r(v) for v in g.size],
                    "pos": [r(v) for v in g.pos], "quat": [r(v) for v in g.quat], "rgba": [r(v) for v in g.rgba]})
    bodies = {}
    for b in ("r2", "r2_tray", "r2_wheel_l", "r2_wheel_r", "door_3", "parcel"):
        bb = m.body(b)
        bodies[b] = {"parent": m.body(int(bb.parentid[0])).name, "pos": [r(v) for v in bb.pos], "quat": [r(v) for v in bb.quat]}
    return {"geoms": out, "bodies": bodies}


def run(world, seed, out_dir, work):
    import mujoco as mj
    import numpy as np
    import permit as P
    if world != "door3":
        raise SystemExit(f"unknown world: {world}")
    path = os.path.join(WORLDS, world + ".xml")
    with open(path, "rb") as f:
        xml = f.read()
    model = mj.MjModel.from_xml_string(xml.decode("utf-8"))
    data = mj.MjData(model)
    rng = np.random.default_rng(seed)
    # the seed moves the parcel's start on the tray by up to 5 mm, so a run is tied to its seed
    pq = model.joint("parcel").qposadr[0]
    data.qpos[pq] += rng.uniform(-0.005, 0.005)
    data.qpos[pq + 1] += rng.uniform(-0.005, 0.005)
    mj.mj_forward(model, data)
    permit = P.Door3Permit(os.path.join(work, "notebooks"))
    ep = Door3Episode(mj, model, data, permit.ask)
    header = {"kind": "header", "world": world, "model_sha256": hashlib.sha256(xml).hexdigest(),
              "timestep": model.opt.timestep, "seed": seed, "mujoco": mj.__version__, "rate_hz": RATE_HZ,
              "units": "metres, radians, seconds, newtons (newton-metres for hinge actuators)",
              "note": BANNER}
    every = round(1.0 / RATE_HZ / model.opt.timestep)
    lines = [json.dumps(header, sort_keys=True)]
    steps = 0
    going = True
    while going and data.time < Door3Episode.MAX_T:
        ep.event = None
        going = ep.control()
        mj.mj_step(model, data)
        steps += 1
        if not going and not ep.event:
            # The episode's last row is written when it stops, which is off the 20 Hz grid; it is an
            # event row, so a reader of the regular rows sees only the grid.
            ep.event = "run ends"
        if steps % every == 0 or ep.event:
            row = ep.row()
            if ep.event:
                row["event"] = ep.event
            lines.append(json.dumps(row, sort_keys=True, separators=(",", ":")))
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "sim.jsonl"), "w") as f:
        f.write("\n".join(lines) + "\n")
    # The record material, for build.py to check again; the run stores no verdict of its own.
    permit.write_material(out_dir)
    info = {**permit.summary(), "finished": not going, "sim_seconds": r(data.time)}
    with open(os.path.join(out_dir, "permit.json"), "w") as f:
        json.dump(info, f, indent=1, ensure_ascii=False)
    with open(os.path.join(out_dir, "geoms.json"), "w") as f:
        json.dump(geoms(mj, model, data), f, separators=(",", ":"))
    return info


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--world", default="door3")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    sys.path.insert(0, HERE)
    work = tempfile.mkdtemp(prefix="simrun-")
    try:
        info = run(a.world, a.seed, a.out, work)
    finally:
        shutil.rmtree(work)
    print(BANNER)
    for ask in info["asks"]:
        print(f"ask {ask['n']}: {'door opened' if ask['opened'] else ask['refusal']}")
    print(f"finished: {info['finished']}, {info['sim_seconds']} s of simulation time")
    return 0 if info["finished"] else 1


if __name__ == "__main__":
    sys.exit(main())
