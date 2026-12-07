#!/usr/bin/env python3
"""Sign a simulator log in chunks through the machine notebook, and check a copy of it.

This is the PX4 demo's chunk signing (../robot-sim/px4/ulogsign.py), reused: the notebook call, the
private copy of the folder handed in (snapshot), the record reads and the reading of notebook.py
verify all come from that file. Only two things differ, because the file is the simulator's log and
not a ULog: chunks are cut at line boundaries (about one second of simulation time each; chunk 0
holds the header line), and the record line's unit is `simlog-chunk`. The line has ulogsign's grammar:

    simlog-chunk <i> off=<first byte> len=<bytes> t0=<us> t1=<us> sha256=<hex of those bytes>

t0 and t1 are the first and last row times in the chunk, in microseconds since the start of the run.

    python3 simsign.py sign  --log sim.jsonl --dir DEVICE_DIR [--seconds 1]
    python3 simsign.py check --log COPY.jsonl --dir CHECKER_DIR --pin DEVICE.pin [--json OUT.json]

`check` prints VALID or INVALID, then one line per problem, 'chunk N: why' or 'file: why'. With
--json it writes every chunk with its verdict, and the rows of the log taken from checked chunks only
(each row marked with its chunk); the page replays nothing else.

What it does not judge: that anything moved (this is a simulation), which machine held the key, that
the simulator computed what the log says, or whether the file is complete at its end.
"""

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "robot-sim", "px4"))
import ulogsign as us  # noqa: E402  (the PX4 demo's signer and checker, reused)

nb = us.nb
UNIT = "simlog-chunk"
LINE = re.compile(UNIT + r" ([0-9]+) off=([0-9]+) len=([0-9]+) t0=([0-9]+) t1=([0-9]+) sha256=([0-9a-f]{64})")
LOG_MAX_BYTES = 64 << 20


def rows_with_offsets(buf):
    """(offset, length, parsed line or None) for every line of the file, the newline included."""
    out, off = [], 0
    while off < len(buf):
        end = buf.find(b"\n", off)
        end = len(buf) if end < 0 else end + 1
        try:
            obj = json.loads(buf[off:end])
        except ValueError:
            obj = None
        out.append((off, end - off, obj))
        off = end
    return out


def row_us(obj):
    if isinstance(obj, dict) and isinstance(obj.get("t"), (int, float)) and not isinstance(obj.get("t"), bool):
        return int(round(obj["t"] * 1e6))
    return None


def chunks(buf, seconds=1.0):
    """Cut at line boundaries, about `seconds` of simulation time per chunk. Returns (off, len, t0, t1)
    for each chunk; together they cover every byte of the file, in order, with no gap."""
    step = int(round(seconds * 1e6))
    out, start, t0, t1, boundary = [], 0, None, None, None
    for off, n, obj in rows_with_offsets(buf):
        ts = row_us(obj)
        if ts is None:
            continue
        if boundary is None:
            boundary = (ts // step + 1) * step
        elif ts >= boundary and off > start:
            out.append((start, off - start, t0 or 0, t1 or 0))
            start, t0 = off, None
            boundary = (ts // step + 1) * step
        t0 = ts if t0 is None else t0
        t1 = ts
    out.append((start, len(buf) - start, t0 or 0, t1 or 0))
    return out


def cmd_sign(a):
    with open(a.log, "rb") as f:
        buf = f.read()
    parts = chunks(buf, a.seconds)
    for i, (off, n, t0, t1) in enumerate(parts):
        h = hashlib.sha256(buf[off:off + n]).hexdigest()
        value = f"{UNIT} {i} off={off} len={n} t0={t0} t1={t1} sha256={h}"
        rc, _, err = us.notebook(["record", "--dir", a.dir, "--source", "stdin-json"], json.dumps({"value": value, "unit": UNIT}))
        if rc != 0:
            sys.exit(f"notebook.py record failed on chunk {i} (exit {rc}): {err.strip()[-200:]}")
    print(f"{len(parts)} chunks signed, {len(buf)} bytes")


def check(log_path, d, pin):
    """As ulogsign.check: the pin is read first, the folder is copied once (snapshot) and verify and
    the record reads run on the copy."""
    try:
        nb.read_pin(pin, d)
    except nb.Fail as e:
        return {"verdict": "ERROR", "chunks": [], "file": [f"pin: {e}"], "rows": []}
    with tempfile.TemporaryDirectory(prefix="simsign-check-") as tmp:
        try:
            copy = us.snapshot(d, os.path.join(tmp, "log"))
        except us.SnapshotRefused as e:
            return {"verdict": "ERROR", "chunks": [], "file": [f"log: {e}"], "rows": []}
        res = check_copy(log_path, copy, pin)
    res["file"] = [w.replace(copy, d) for w in res["file"]]
    for r in res["chunks"]:
        r["reasons"] = [w.replace(copy, d) for w in r["reasons"]]
    return res


def check_copy(log_path, d, pin):
    rc, out, err = us.notebook(["verify", "--dir", d, "--pin", pin])
    verdict, by_seq, log = us.parse_verify(out)
    if rc not in (0, 1) or verdict not in ("VALID", "INVALID"):
        return {"verdict": "ERROR", "chunks": [], "file": [(err or out).strip()[-300:]], "rows": []}
    with open(log_path, "rb") as f:
        buf = f.read(LOG_MAX_BYTES + 1)
    if len(buf) > LOG_MAX_BYTES:
        return {"verdict": "ERROR", "chunks": [], "file": [f"log: larger than {LOG_MAX_BYTES} bytes; not checked"], "rows": []}
    rows, expect_off = [], 0
    problems = [f"notebook: {w}" for w in log]
    records, twice = us.read_records(d)
    problems += [f"records: {name} gives a record number another file already gives" for name in twice]
    for seq, value in sorted(records.items()):
        reasons = [f"record: {w}" for w in by_seq.get(seq, [])]
        m = LINE.fullmatch(value) if isinstance(value, str) else None
        if not m:
            rows.append({"i": None, "record": seq, "status": "refused", "reasons": reasons + [f"record: not a {UNIT} line"]})
            continue
        i, off, n, t0, t1 = (int(m.group(k)) for k in range(1, 6))
        h = m.group(6)
        if off != expect_off:
            reasons.append(f"range: starts at byte {off}, the previous chunk ended at {expect_off}")
        expect_off = off + n
        if off + n > len(buf):
            reasons.append(f"bytes: the file ends at {len(buf)}, before this chunk's end {off + n}")
        elif hashlib.sha256(buf[off:off + n]).hexdigest() != h:
            reasons.append("sha256: the file's bytes in this range are not the signed ones")
        rows.append({"i": i, "record": seq, "off": off, "len": n, "t0": t0, "t1": t1, "sha256": h,
                     "status": "refused" if reasons else "checked", "reasons": reasons})
    if expect_off < len(buf):
        problems.append(f"file: {len(buf) - expect_off} bytes after byte {expect_off} are in no signed chunk")
    ok = verdict == "VALID" and not problems and all(r["status"] == "checked" for r in rows)
    return {"verdict": "VALID" if ok else "INVALID", "chunks": rows, "file": problems,
            "rows": replay_rows(buf, rows)}


def replay_rows(buf, chunk_rows):
    """Every line of the log with the chunk that holds it, and 'checked' only when that chunk passed and
    starts and ends on a line boundary of this file. The header (the first line) is given back only
    when it is checked; when it is not, no row is marked checked, since the rows are read by it."""
    lines = rows_with_offsets(buf)
    starts = {off for off, _, _ in lines} | {len(buf)}
    spans = [(r["off"], r["off"] + r["len"], r) for r in chunk_rows if r.get("off") is not None]

    def owner(off):
        return next((r for a, b, r in spans if a <= off < b), None)

    def trusted(r):
        return r is not None and r["status"] == "checked" and r["off"] in starts and r["off"] + r["len"] in starts

    if not lines:
        return []
    head_ok = trusted(owner(0)) and isinstance(lines[0][2], dict) and lines[0][2].get("kind") == "header"  # control:header
    out = []
    for off, n, obj in lines:
        r = owner(off)
        out.append({"chunk": r["i"] if r else None, "checked": head_ok and trusted(r), "row": obj})
    return out


def cmd_check(a):
    res = check(a.log, a.dir, a.pin)
    print(res["verdict"])
    for r in res["chunks"]:
        for why in r["reasons"]:
            print(f"  chunk {r['i']}: {why}")
    for why in res["file"]:
        print(f"  {why}")
    print("Shows: which key signed which chunk of this file, in the order of the log it is given; checked offline.")
    if a.json:
        with open(a.json, "w") as f:
            json.dump(res, f)
    return 0 if res["verdict"] == "VALID" else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sign")
    s.add_argument("--log", required=True)
    s.add_argument("--dir", required=True)
    s.add_argument("--seconds", type=float, default=1.0)
    s = sub.add_parser("check")
    s.add_argument("--log", required=True, help=f"the log copy, outside --dir; at most {LOG_MAX_BYTES} bytes")
    s.add_argument("--dir", required=True)
    s.add_argument("--pin", required=True)
    s.add_argument("--json")
    a = ap.parse_args(argv)
    if a.cmd == "sign":
        cmd_sign(a)
        return 0
    return cmd_check(a)


if __name__ == "__main__":
    sys.exit(main())
