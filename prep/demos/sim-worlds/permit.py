#!/usr/bin/env python3
"""Simulation: no robot moved. The one-time permit of the Door 3 world, through the two-party sketch.

Two simulated machines, each with its own machine notebook (tools/machine-notebook/notebook.py) and its
own test key on a made-up chain:

    R  R-2, a delivery robot on wheels; its notebook stands for the operator's side.
    D  the door controller of door 3; its notebook stands for the building's side. It holds one
       one-time permit, "open door 3 once".

R asks D to open door 3. The record is made, checked field by field and signed by both sides, and
appended to both notebooks, by the two-party sketch (../two-party-v0/twoparty.py, unchanged), the same
calls the home permit scene (../home-permit/scene.py) makes. D's entry cites the permit. A second
request citing the same permit is refused by D's notebook, with the notebook's own line; both sides
then write an abort entry at its position.

Nothing here is a new signed format. The record is about an agreement; the door in the simulator opens
only when ask() returned True, and that is all the coupling there is.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import tetcli_path  # noqa: E402

os.environ["TET_CLI"] = tetcli_path.tet_cli()
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "two-party-v0"))
import twoparty as tp  # noqa: E402

nb = tp.nb
CHAIN = {"TET_CHAIN_ID": "tet-sim-worlds-door3", "TET_GENESIS_HASH": hashlib.sha256(b"sim worlds door 3 simulation").hexdigest()}
REQUEST = "open door 3 once"
ACTION = "open.door-3"
EXPIRES_SEQ = 10
NAMES = {"R": "R-2, delivery robot (simulated)", "D": "door 3 controller (simulated)"}


class PermitError(Exception):
    pass


def notebook(*argv, stdin=None):
    r = subprocess.run([sys.executable, tp.NOTEBOOK, "--tet-cli", tp.cli()] + list(argv), input=stdin,
                       capture_output=True, text=True, env={**os.environ, **CHAIN})
    if r.returncode != 0:
        raise PermitError(f"notebook.py {argv[0]}: {r.stderr.strip()[-300:]}")
    return r.stdout


class Door3Permit:
    """ask() is called by the simulation each time R-2 asks at door 3. It returns True only when D's
    notebook wrote the record citing the permit; every outcome is kept in self.asks."""

    def __init__(self, work):
        os.environ.update(CHAIN)
        self.work = work
        self.scratch = os.path.join(work, "scratch")
        os.makedirs(self.scratch)
        self.dirs = {n: os.path.join(work, n) for n in ("R", "D")}
        for d in self.dirs.values():
            notebook("init", "--dir", d)
            notebook("record", "--dir", d, "--source", "stdin-json", stdin='{"value": "start", "unit": "note"}')
        self.pins_dir = os.path.join(work, "pins-held-outside")
        os.makedirs(self.pins_dir)
        for n, d in self.dirs.items():
            shutil.copy(os.path.join(d, "device.pin"), os.path.join(self.pins_dir, n + ".pin"))
        self.pin = {n: tp.pin_of(d) for n, d in self.dirs.items()}
        self.permit_id = notebook("permit", "--dir", self.dirs["D"], "--action", ACTION,
                                  "--expires-seq", str(EXPIRES_SEQ)).strip()
        self.asks = []

    def party(self, rec, n):
        return tp.party_of(tp.decode(rec), self.pin[n])

    def ask(self):
        value = tp.new_random_value()
        agreed = tp.agreed_of(REQUEST.encode("utf-8"), value)
        rec = tp.make(self.dirs["D"], self.dirs["R"], agreed, REQUEST, (self.dirs["D"], self.permit_id))
        sigs = {}
        for me, them in (("R", "D"), ("D", "R")):
            permit = ("me" if me == "D" else "them", self.permit_id)
            sigs[self.party(rec, me)] = tp.sign(self.dirs[me], rec, self.scratch, self.pin[them], agreed, REQUEST, permit)
        fields = tp.decode(rec)
        entry = {"n": len(self.asks) + 1, "summary": fields["summary"], "permit_id": fields["permit.id"],
                 "signed_by": sorted(n for n in ("R", "D") if self.party(rec, n) in sigs),
                 "record_sha256": tp.sha(rec)}
        try:
            tp.append(self.dirs["D"], rec, sigs, self.pin["R"])
        except tp.Refused as e:
            tp.abort(self.dirs["D"], rec)
            tp.abort(self.dirs["R"], rec)
            entry.update(opened=False, refusal=str(e))
        else:
            tp.append(self.dirs["R"], rec, sigs, self.pin["D"])
            entry.update(opened=True, refusal=None, d_seq=fields[self.party(rec, "D") + ".seq"])
            self.record, self.sigs = rec, sigs
        self.asks.append(entry)
        return entry["opened"]

    def outside_check(self):
        """The sketch's own check, offline, on fresh exports and the pins held outside."""
        box = os.path.join(self.work, "checker")
        os.makedirs(box, exist_ok=True)
        exports = {}
        for n, d in self.dirs.items():
            exports[n] = os.path.join(box, "export-" + n)
            shutil.rmtree(exports[n], ignore_errors=True)
            notebook("export", "--dir", d, "--out", exports[n])
        pins = {}
        for n in ("D", "R"):
            with open(os.path.join(self.pins_dir, n + ".pin")) as f:
                m = nb.PIN_RE.fullmatch(f.read())
            pins[n] = (m.group(1), m.group(2))
        order = ("D", "R")
        problems, notes = tp.check(self.record, self.sigs, [pins[n] for n in order], nb.chain_env(exports["D"]),
                                   {i: exports[n] for i, n in enumerate(order)})
        _, _, uses, _ = nb.check_chain(exports["D"], tp.cli(), pins["D"])
        cited = sum(1 for _, p in uses if p["permit_id"] == self.permit_id)
        return {"problems": problems, "notes": notes, "verdict": list(tp.verdict(problems, notes)), "cited": cited}

    def seals(self):
        """The two seals of each side's signature on the accepted record (Ed25519, ML-DSA-44): the key id
        and the first 24 characters of each signature, for the page. The check is notebook.py's."""
        out = {}
        for n in ("D", "R"):
            env = json.loads(self.sigs[self.party(self.record, n)])
            out[n] = [{"keyid": s["keyid"], "sig": s["sig"][:24] + "…", "sig_len": len(s["sig"])} for s in env["signatures"]]
        return out
