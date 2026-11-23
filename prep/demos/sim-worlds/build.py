#!/usr/bin/env python3
"""Simulation: no robot moved. Sign a simulator log in chunks, check it offline, and check three damaged
copies of it; write what the page reads.

    TET_CLI=... python3 build.py [--run DIR] [--out DIR]

--run is a folder simrun.py wrote (sim.jsonl, permit.json, geoms.json); the default is the committed
run in fixtures/door3-seed7, so this needs tet-cli but not MuJoCo. Writes OUT/door3.json (default:
out/ beside this file).

The log is signed by its own notebook, R-2's log notebook (a test key, made here), in chunks of about
one second, by simsign.py; its pin is copied out before anything is checked. Then, each on its own
copy of the log, with the same records and that pin:

    honest   the log as signed
    change   one sample changed: R-2's x position in the first row of the middle chunk, +0.5 m
    drop     the middle chunk's bytes taken out of the file
    swap     the middle chunk and the one after it change places in the file

Every verdict and reason the page shows is simsign.py check's, and the rows the page replays are the
ones that check marks checked.
"""

import argparse
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import simsign  # noqa: E402
import permit as door_permit  # noqa: E402  (its made-up chain: the log notebook signs for the same one)

FIXTURE = os.path.join(HERE, "fixtures", "door3-seed7")
BANNER = "simulation: no robot moved"
CASES = ("honest", "change", "drop", "swap")


def damaged(buf, parts, case):
    """A copy of the log bytes with one damage, and the chunk number it touches."""
    k = len(parts) // 2
    off, n, _, _ = parts[k]
    if case == "honest":
        return buf, None
    if case == "change":
        end = buf.index(b"\n", off) + 1
        row = json.loads(buf[off:end])
        row["r2"][0] = simsign_round(row["r2"][0] + 0.5)
        line = json.dumps(row, sort_keys=True, separators=(",", ":")).encode() + b"\n"
        return buf[:off] + line + buf[end:], k
    if case == "drop":
        return buf[:off] + buf[off + n:], k
    if case == "swap":
        off2, n2, _, _ = parts[k + 1]
        return buf[:off] + buf[off2:off2 + n2] + buf[off:off + n] + buf[off2 + n2:], k
    raise ValueError(case)


def simsign_round(x):
    return round(x, 5) + 0.0


def build(run_dir, out_dir):
    with open(os.path.join(run_dir, "sim.jsonl"), "rb") as f:
        buf = f.read()
    with open(os.path.join(run_dir, "permit.json"), encoding="utf-8") as f:
        permit = json.load(f)
    with open(os.path.join(run_dir, "geoms.json"), encoding="utf-8") as f:
        geoms = json.load(f)
    parts = simsign.chunks(buf)
    work = tempfile.mkdtemp(prefix="sim-worlds-build-")
    try:
        dev = os.path.join(work, "r2-log")
        os.environ.update(door_permit.CHAIN)
        rc, _, err = simsign.us.notebook(["init", "--dir", dev])
        if rc != 0:
            raise SystemExit(f"notebook.py init failed (exit {rc}); is TET_CLI set? {err.strip()[-200:]}")
        pin = os.path.join(work, "r2-log.pin")
        shutil.copy(os.path.join(dev, "device.pin"), pin)  # held outside before anything is checked
        logp = os.path.join(work, "sim.jsonl")
        with open(logp, "wb") as f:
            f.write(buf)
        simsign.cmd_sign(argparse.Namespace(log=logp, dir=dev, seconds=1.0))
        cases = {}
        for case in CASES:
            body, k = damaged(buf, parts, case)
            p = os.path.join(work, f"copy-{case}.jsonl")
            with open(p, "wb") as f:
                f.write(body)
            res = simsign.check(p, dev, pin)
            res["damaged_chunk"] = k
            cases[case] = res
    finally:
        shutil.rmtree(work)
    out = {"banner": BANNER, "chunks_signed": len(parts), "log_bytes": len(buf), "permit": permit,
           "geoms": geoms, "cases": cases}
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "door3.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", default=FIXTURE)
    ap.add_argument("--out", default=os.path.join(HERE, "out"))
    a = ap.parse_args(argv)
    out = build(a.run, a.out)
    print(BANNER)
    print(f"{out['chunks_signed']} chunks signed, {out['log_bytes']} bytes")
    for case in CASES:
        res = out["cases"][case]
        print(f"{case}: {res['verdict']}")
        for c in res["chunks"]:
            for why in c["reasons"]:
                print(f"  chunk {c['i']}: {why}")
        for why in res["file"]:
            print(f"  {why}")
    return 0 if out["cases"]["honest"]["verdict"] == "VALID" and all(out["cases"][c]["verdict"] == "INVALID" for c in CASES[1:]) else 1


if __name__ == "__main__":
    sys.exit(main())
