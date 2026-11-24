#!/usr/bin/env python3
"""Simulation: no robot moved. Sign a simulator log in chunks, check it offline, and check three damaged
copies of it; write what the page reads.

    TET_CLI=... python3 build.py [--run DIR] [--out DIR]

--run is a folder simrun.py wrote (sim.jsonl, permit.json, geoms.json, record/); the default is the
committed run in fixtures/door3-seed7, so this needs tet-cli but not MuJoCo. Writes OUT/door3.json
(default: out/ beside this file).

The log is signed by its own notebook, R-2's log notebook (a test key, made here), in chunks of about
one second, by simsign.py; its pin is copied out before anything is checked. Then, each on its own
copy of the log, with the same records and that pin:

    honest   the log as signed
    change   one sample changed: R-2's x position in the first row of the middle chunk, +0.5 m
    drop     the middle chunk's bytes taken out of the file
    swap     the middle chunk and the one after it change places in the file

Every verdict and reason the page shows is simsign.py check's, and the rows the page replays are the
ones that check marks checked.

The permit's record is checked again here, at build time, by the two-party sketch's own check
(twoparty.check, through notebook.py and tet-cli), on the material in RUN/record/: the record's bytes,
both sides' signatures, both pins and both exports. The page shows that check's verdict lines and
problems, and the seals of the signatures it has just checked. Nothing the run stored about a check is
copied. If material is missing the page says "not checked here" and what is missing.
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

tp = door_permit.tp
nb = door_permit.nb

FIXTURE = os.path.join(HERE, "fixtures", "door3-seed7")
BANNER = "Simulation: no robot moved."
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


RECORD_FILES = ("accepted.record.bin", "accepted.sig.D.json", "accepted.sig.R.json", "D.pin", "R.pin")
ORDER = ("D", "R")  # the pins are given to the check in this order: the door controller, then R-2


def seal(env_bytes):
    """The two seals of one signature as the page shows them: key id, the first 24 characters of the
    signature and its length. Taken from the envelope the check has just been given."""
    env = json.loads(env_bytes)
    return [{"keyid": x["keyid"], "sig": x["sig"][:24] + "…", "sig_len": len(x["sig"])} for x in env["signatures"]]


def check_record(run_dir):
    """The two-party sketch's check, run now on RUN/record/. Returns what the page shows about the
    record; "ran" is False, with the reason in the check's place, when the material is not all there."""
    box = os.path.join(run_dir, "record")
    missing = [n for n in RECORD_FILES if not os.path.isfile(os.path.join(box, n))]
    if missing:
        return {"ran": False, "said": "not checked here: the run folder has no " + ", ".join("record/" + m for m in missing)}
    with open(os.path.join(box, "accepted.record.bin"), "rb") as f:
        record = f.read()
    pins = {}
    for n in ORDER:
        with open(os.path.join(box, n + ".pin"), encoding="utf-8") as f:
            m = nb.PIN_RE.fullmatch(f.read())
        if not m:
            return {"ran": False, "said": f"not checked here: record/{n}.pin is not a pin"}
        pins[n] = (m.group(1), m.group(2))
    envs = {}
    for n in ORDER:
        with open(os.path.join(box, f"accepted.sig.{n}.json"), "rb") as f:
            envs[n] = f.read()
    try:
        rec = tp.decode(record)
    except tp.Refused:
        rec = None
    party = {n: (tp.party_of(rec, pins[n]) if rec else None) for n in ORDER}
    sigs = {party[n]: envs[n] for n in ORDER if party[n]}
    exports = {i: os.path.join(box, "export-" + n) for i, n in enumerate(ORDER)
               if os.path.isdir(os.path.join(box, "export-" + n))}
    chain = nb.chain_env(next(iter(exports.values()))) if exports else dict(door_permit.CHAIN)
    problems, notes = tp.check(record, sigs, [pins[n] for n in ORDER], chain, exports)
    out = {"ran": True, "verdict": list(tp.verdict(problems, notes)), "problems": [str(x) for x in problems],
           "notes": [str(x) for x in notes], "parties": {n: party[n] for n in ORDER}, "seals": {}, "refused": {}}
    for n in ORDER:
        mine = [str(x) for x in problems if party[n] and str(x).startswith(party[n] + ": signature")]
        if party[n] and not mine and party[n] in sigs:
            out["seals"][n] = seal(envs[n])
        else:
            out["refused"][n] = mine[0] if mine else "the record does not name this pin"
    if rec:
        out["covered"] = covered(record, rec, {party[n]: out["seals"].get(n) or "refused: " + out["refused"][n]
                                               for n in ORDER if party[n]})
    # The permit's use is looked up in the export of the party the signed record names as its holder,
    # whatever its pin file is called.
    holder = next((i for i, n in enumerate(ORDER) if rec and party[n] and party[n] == rec["permit.party"]), None)
    if not problems and holder in exports:
        _, _, uses, _ = nb.check_chain(exports[holder], tp.cli(), pins[ORDER[holder]])
        out["cited"] = sum(1 for _, u in uses if u["permit_id"] == rec["permit.id"])
        out["d_seq"] = rec[rec["permit.party"] + ".seq"]
    return out


def covered(record, rec, signed):
    """What the page may show inside the record check's box: fields read from the decoded record bytes,
    and, per party letter the record names, the seals the check has just verified against the pin that
    matches that letter (or why it refused them). No file name, display name or permit.json text."""
    return {"record_sha256": tp.sha(record), "summary": rec["summary"],
            "permit": {"party": rec["permit.party"], "id": rec["permit.id"]},
            "parties": {p: {"ed": rec[p + ".ed"], "ml": rec[p + ".ml"], "seq": rec[p + ".seq"],
                            "signature": signed.get(p, "no signature given for this party")} for p in ("a", "b")}}


def permit_view(run_dir, permit):
    """What door3.json holds about the permit: the record check made now (its "covered" part is all the
    page shows inside the check's box), and, outside that box and not covered by it, the names the run
    gave its pin files and the second request's refusal as the run's notebook wrote it. permit.json's
    "request" text is not shown: the record's own summary is."""
    return {"permit": {"names": permit["names"],
                       "second_request": permit["asks"][1]["refusal"] if len(permit["asks"]) > 1 else None},
            "record_check": check_record(run_dir)}  # control:record-check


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
    out = {"banner": BANNER, "chunks_signed": len(parts), "log_bytes": len(buf),
           **permit_view(run_dir, permit), "geoms": geoms, "cases": cases}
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
    rc = out["record_check"]
    print("record: " + ("; ".join(rc["verdict"]) if rc["ran"] else rc["said"]))
    for why in rc.get("problems", []) + rc.get("notes", []):
        print(f"  {why}")
    return 0 if out["cases"]["honest"]["verdict"] == "VALID" and all(out["cases"][c]["verdict"] == "INVALID" for c in CASES[1:]) else 1


if __name__ == "__main__":
    sys.exit(main())
