#!/usr/bin/env python3
"""Operator kit v0, a firm's own log. Simulation, design sketch: not a format. Test keys only.

A firm points the kit at ONE finished-job log file its own software wrote, and gets a package holding
those bytes exactly as given and a signed record of them, in fixed-size chunks, through the machine
notebook (every signature is `tet-cli agent sign`, Ed25519 and ML-DSA-44; every check is `notebook.py
verify`). Nothing is added to the file and nothing in the record is guessed from it: the job's, the
robot's and the site's names are typed by the person (flags, or three questions when run in a terminal).

    python3 own_log.py sign  <file> <package> --robot-dir <folder> [--job J] [--robot R] [--site S]
    python3 own_log.py check <package> --robot-pin <file>

The kit names the file's shape only by reading it as that shape: a PX4 ULog (read whole with
robot-sim/px4/ulog.py), JSON lines (every line one JSON object), CSV (every row the same number of
fields, at least two) or text (UTF-8, one line per event). Any other file, MCAP and binary logs
included, is still signed, and its record says "bytes signed as given; contents not read by TET". A
folder (a ROS 2 bag is one) is not one file; the kit says so and names the file to give instead.

Package layout:
    own.log           the file, byte for byte as given
    robot-log/        the robot's notebook export: one record per chunk, then the file record
    pins/robot.pin    the robot's pin as sign found it; check never reads it (it takes --robot-pin)
"""

import csv
import hashlib
import io
import json
import os
import re
import shutil
import stat
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "robot-sim", "px4"))
import kit  # noqa: E402
import ulog  # noqa: E402
import ulogsign  # noqa: E402

nb = kit.nb
TAG = "tet-demo/operator-kit/own-log/v0"
UNIT_CHUNK = "ownlog-chunk"
UNIT_FILE = "ownlog-file"
# The bounds, printed with every result. A record takes one tet-cli sign and one tet-cli verify, so the
# chunk cap bounds the whole run; the file cap follows from it.
CHUNK_BYTES = 256 * 1024
MAX_CHUNKS = 64
MAX_BYTES = CHUNK_BYTES * MAX_CHUNKS  # 16 MiB
MAX_NAME = 64
NOT_READ = "bytes signed as given; contents not read by TET"
LINE = re.compile(r"ownlog-chunk (0|[1-9][0-9]{0,14}) off=(0|[1-9][0-9]{0,14}) len=(0|[1-9][0-9]{0,14}) "
                  r"sha256=([0-9a-f]{64})")
FIELDS = {"v", "job", "robot", "site", "bytes", "sha256", "chunks", "chunk_bytes", "shape", "read"}
QUESTIONS = (("job", "--job", "What is this job called (for example its work order number)? "),
             ("robot", "--robot", "Which robot did the job (the name your team uses for it)? "),
             ("site", "--site", "Where was the job done (the site's name)? "))

SHOWS = ["that the key behind the robot pin you hold signed exactly these bytes, chunk by chunk, "
         "and the job, robot and site names written with them"]
DOES_NOT_SHOW = [
    "that the log is complete: anything the software did not write, or that was cut before signing, is not seen",
    "that the log is true: what it says happened is the software's word, not checked by TET",
    "that the job, robot and site names are right: they are what the person typed when signing",
    "when it was signed: there is no chain anchor in this version (planned)",
    "anything about what is inside a file whose record says its contents were not read",
    "which machine held the key, or that the site agreed: no countersign is in this package",
]

Fail = kit.Fail


def sha(b):
    return hashlib.sha256(b).hexdigest()


def limits_line():
    return f"limits: a file of at most {MAX_BYTES} bytes, in at most {MAX_CHUNKS} chunks of {CHUNK_BYTES} bytes"


# ── reading the file ──────────────────────────────────────────────────────────────────────────


def read_log(path, what):
    """The bytes of the regular file `path`, read once, at most MAX_BYTES of them. Every refusal is one
    sentence that says what to do."""
    try:
        st = os.lstat(path)
    except OSError:
        raise Fail(f"{what} {path}: not found; give the path of the finished job's log file") from None
    if stat.S_ISLNK(st.st_mode):
        raise Fail(f"{what} {path}: is a link; give the file itself")
    if stat.S_ISDIR(st.st_mode):
        raise Fail(f"{what} {path}: is a folder, not one file (a ROS 2 bag is a folder); give the one recording "
                   f"file inside it (its .mcap or .db3 file), and the kit signs that file's bytes")
    if not stat.S_ISREG(st.st_mode):
        raise Fail(f"{what} {path}: not a regular file; give the log file itself")
    if st.st_size > MAX_BYTES:
        raise Fail(f"{what} {path}: is {st.st_size} bytes, over the {MAX_BYTES} bytes this version signs; "
                   f"sign the log of one shorter job, or tell us the size you need")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        raise Fail(f"{what} {path}: could not be opened; check that you may read it") from None
    try:
        now = os.fstat(fd)
        if (now.st_dev, now.st_ino) != (st.st_dev, st.st_ino):
            raise Fail(f"{what} {path}: changed while being opened; run again once the software has finished writing it")
        parts, size = [], 0
        while size <= MAX_BYTES:
            b = os.read(fd, 1 << 20)
            if not b:
                break
            parts.append(b)
            size += len(b)
    finally:
        os.close(fd)
    if size > MAX_BYTES:
        raise Fail(f"{what} {path}: grew past the {MAX_BYTES} bytes this version signs while it was read; "
                   f"run again once the software has finished writing it")
    if size == 0:
        raise Fail(f"{what} {path}: is empty; there is nothing to sign; give the finished job's log")
    return b"".join(parts)


def _json_object(line):
    try:
        return isinstance(json.loads(line), dict)
    except (ValueError, RecursionError):
        return False


def shape_of(buf):
    """(shape, what was read) for the file's bytes. A shape is named only when the whole file reads as it;
    otherwise ("bytes", NOT_READ). Nothing read here is judged true or complete."""
    if buf[:len(ulog.MAGIC)] == ulog.MAGIC:
        try:
            n = len(ulog.ULog(buf).msgs)
        except (ulog.ULogError, ValueError, IndexError, UnicodeDecodeError):
            return "bytes", NOT_READ
        return "PX4 ULog", f"read as PX4 ULog: {n} whole messages; nothing in them judged"
    try:
        text = buf.decode("utf-8")
    except UnicodeDecodeError:
        return "bytes", NOT_READ
    if "\x00" in text:
        return "bytes", NOT_READ
    lines = [x for x in text.splitlines() if x.strip()]
    if not lines:
        return "bytes", NOT_READ
    if all(_json_object(x) for x in lines):
        return "JSON lines", f"read as JSON lines: {len(lines)} lines, each one JSON object; nothing in them judged"
    try:
        rows = [r for r in csv.reader(io.StringIO(text, newline="")) if r]
    except csv.Error:
        rows = []
    if len(rows) >= 2 and len(rows[0]) >= 2 and all(len(r) == len(rows[0]) for r in rows):
        return "CSV", f"read as CSV: {len(rows)} rows of {len(rows[0])} fields; nothing in them judged"
    return "text", f"read as text: {len(lines)} lines; nothing in them judged"


def chunk_ranges(size):
    return [(off, min(CHUNK_BYTES, size - off)) for off in range(0, size, CHUNK_BYTES)]


def name_problem(what, v):
    if not isinstance(v, str) or not v or v != v.strip() or len(v) > MAX_NAME or not v.isprintable():
        return f"the {what} name must be 1 to {MAX_NAME} printable characters, with no space at either end"
    return None


def file_record(job, robot, site, buf):
    shape, read = shape_of(buf)
    return {"v": TAG, "job": job, "robot": robot, "site": site, "bytes": len(buf), "sha256": sha(buf),
            "chunks": len(chunk_ranges(len(buf))), "chunk_bytes": CHUNK_BYTES, "shape": shape, "read": read}


def typed(head):
    """Every field of a file record has the type this version writes: whole numbers (not bool), else strings."""
    return all(type(head[k]) is int if k in ("bytes", "chunks", "chunk_bytes") else type(head[k]) is str for k in FIELDS)


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


# ── sign ──────────────────────────────────────────────────────────────────────────────────────


def ask_names(given, ask=None):
    """The three names from the flags, asking for each one missing when the input is a terminal."""
    out = {}
    for what, flag, question in QUESTIONS:
        v = given.get(what)
        if v is None:
            if ask is None:
                raise Fail(f"the {what} name is not given; add {flag} \"<name>\" (the kit never takes it from the file)")
            v = ask(question).strip()
        why = name_problem(what, v)
        if why:
            raise Fail(why)
        out[what] = v
    return out


def sign(path, pkg, robot_dir, names):
    """Signs the file's chunks and its file record with the robot's key; writes the package. Returns the
    file record."""
    if os.path.lexists(pkg):
        raise Fail(f"{pkg} exists; sign writes a new folder")
    buf = read_log(path, "log")
    os.environ["TET_CLI"] = kit.tetcli_path.tet_cli()
    kit.robot_folder(robot_dir)
    head = file_record(names["job"], names["robot"], names["site"], buf)
    for i, (off, n) in enumerate(chunk_ranges(len(buf))):
        line = f"{UNIT_CHUNK} {i} off={off} len={n} sha256={sha(buf[off:off + n])}"
        kit.notebook(["record", "--dir", robot_dir, "--source", "stdin-json"], json.dumps({"value": line, "unit": UNIT_CHUNK}))
    kit.notebook(["record", "--dir", robot_dir, "--source", "stdin-json"],
                 json.dumps({"value": canonical(head), "unit": UNIT_FILE}))
    os.makedirs(os.path.join(pkg, "pins"))
    try:
        with open(os.path.join(pkg, "own.log"), "wb") as f:
            f.write(buf)
        kit.notebook(["export", "--dir", robot_dir, "--out", os.path.join(pkg, "robot-log")])
        shutil.copy(os.path.join(robot_dir, "device.pin"), os.path.join(pkg, "pins", "robot.pin"))
    except BaseException:
        shutil.rmtree(pkg)  # made by this call just above: a stop half-way (Ctrl-C) leaves no half a package
        raise
    return head


# ── check ─────────────────────────────────────────────────────────────────────────────────────


def check(pkg, robot_pin):
    """(verdict, problems, file record or None). VALID only when notebook.py verify passes every record
    against the outside pin, every chunk's bytes hash to the signed value, and the file record matches
    the file: its size, hash, chunk count and the shape the check reads itself."""
    nb.read_pin(robot_pin, pkg)  # a pin inside the package is refused here
    buf = read_log(os.path.join(pkg, "own.log"), "package: own.log")
    with tempfile.TemporaryDirectory(prefix="own-log-check-") as tmp:
        try:
            copy = ulogsign.snapshot(os.path.join(pkg, "robot-log"), os.path.join(tmp, "log"))
        except ulogsign.SnapshotRefused as e:
            raise Fail(f"package: robot-log: {e}") from None
        rec_dir = os.path.join(copy, "records")
        held = [x for x in os.listdir(rec_dir) if re.fullmatch(r"[0-9]+\.json", x)] if os.path.isdir(rec_dir) else []
        if len(held) > MAX_CHUNKS + 1:  # counted before any record is verified
            raise Fail(f"package: robot-log holds {len(held)} records, more than the {MAX_CHUNKS + 1} this version "
                       f"checks ({MAX_CHUNKS} chunks and the file record); not checked")
        rc, out, err = ulogsign.notebook(["verify", "--dir", copy, "--pin", robot_pin])
        verdict, by_seq, log = ulogsign.parse_verify(out)
        if rc not in (0, 1) or verdict not in ("VALID", "INVALID"):
            raise Fail("package: robot-log could not be checked by notebook.py verify")
        records, twice = ulogsign.read_records(copy)
    problems = [f"notebook: {w}".replace(copy, os.path.join(pkg, "robot-log")) for w in log]
    problems += [f"record {s}: {w}".replace(copy, os.path.join(pkg, "robot-log")) for s, ws in sorted(by_seq.items()) for w in ws]
    problems += [f"records: {n} gives a record number another file already gives" for n in twice]
    seqs = sorted(records)
    if not seqs:
        return "INVALID", problems + ["records: none"], None
    head_seq = seqs[-1]
    head = None
    try:
        head = json.loads(records[head_seq]) if isinstance(records[head_seq], str) else None
    except (ValueError, RecursionError):
        pass
    if not isinstance(head, dict) or set(head) != FIELDS or canonical(head) != records[head_seq] or not typed(head):
        return "INVALID", problems + [f"record {head_seq}: not the file record this version writes"], None
    expect = file_record(head["job"], head["robot"], head["site"], buf)
    for k in ("v", "bytes", "sha256", "chunks", "chunk_bytes", "shape", "read"):
        if head[k] != expect[k]:
            problems.append(f"file record: {k} is {head[k]!r}, the file gives {expect[k]!r}")
    for what in ("job", "robot", "site"):
        why = name_problem(what, head[what])
        if why:
            problems.append(f"file record: {why}")
    chunk_seqs = seqs[:-1]
    if len(chunk_seqs) != len(chunk_ranges(len(buf))):
        problems.append(f"records: {len(chunk_seqs)} chunk records, the file has {len(chunk_ranges(len(buf)))} chunks")
    for i, (s, (off, n)) in enumerate(zip(chunk_seqs, chunk_ranges(len(buf)))):
        m = LINE.fullmatch(records[s]) if isinstance(records[s], str) else None
        if not m or (int(m.group(1)), int(m.group(2)), int(m.group(3))) != (i, off, n):
            problems.append(f"chunk {i}: record {s} is not the record of bytes {off} to {off + n}")
        elif sha(buf[off:off + n]) != m.group(4):
            problems.append(f"chunk {i}: bytes {off} to {off + n} of own.log are not the signed ones")
    ok = verdict == "VALID" and not problems
    return ("VALID" if ok else "INVALID"), problems, head


# ── the command line ──────────────────────────────────────────────────────────────────────────


def print_record(head, label):
    print(label)
    for k in ("job", "robot", "site"):
        print(f"  {k}: {kit.shown(str(head[k]))}")
    v = {k: kit.shown(str(head[k])) for k in ("bytes", "sha256", "chunks", "shape", "read")}  # a refused record is the signer's text
    print(f"  file: {v['bytes']} bytes, sha256 {v['sha256']}, in {v['chunks']} signed chunk(s)")
    print(f"  shape: {v['shape']} ({v['read']})")


def print_limits(shows):
    """`shows`: the heading over SHOWS, or None when the check did not give VALID (then nothing is shown)."""
    print(limits_line())
    print(shows or "Shows: nothing; the check did not give VALID")
    for x in SHOWS if shows else []:
        print(f"  {x}")
    print("Does not show:")
    for x in DOES_NOT_SHOW:
        print(f"  {x}")


def parse(argv):
    if not argv or argv[0] not in ("sign", "check"):
        raise Fail("give sign <file> <package> --robot-dir <folder>, or check <package> --robot-pin <file>")
    cmd, rest = argv[0], argv[1:]
    want = {"sign": ("--robot-dir", "--job", "--robot", "--site"), "check": ("--robot-pin",)}[cmd]
    pos, opts = [], {}
    it = iter(rest)
    for a in it:
        if a in want:
            v = next(it, None)
            if v is None or a in opts:
                raise Fail(f"{a} takes one value, once")
            opts[a] = v
        elif a.startswith("--"):
            raise Fail(f"{a}: not an option of {cmd}")
        else:
            pos.append(a)
    if len(pos) != (2 if cmd == "sign" else 1):
        raise Fail(f"{cmd}: wrong number of paths")
    need = "--robot-dir" if cmd == "sign" else "--robot-pin"
    if need not in opts:
        raise Fail(f"{cmd}: {need} is needed")
    return cmd, pos, opts


def main(argv=None, ask=None):
    argv = sys.argv[1:] if argv is None else argv
    if ask is None and sys.stdin.isatty():
        ask = input
    try:
        cmd, pos, opts = parse(argv)
        if cmd == "sign":
            names = ask_names({k: opts.get("--" + k) for k in ("job", "robot", "site")}, ask)
            head = sign(pos[0], pos[1], opts["--robot-dir"], names)
            print(f"SIGNED: {kit.shown(pos[1])}")
            print_record(head, "signed:")
            if head["shape"] == "bytes":
                print("  the kit did not read this file's contents; the record says so")
            print_limits("Shows, once checked against the robot pin kept outside the package:")
            return 0
        verdict, problems, head = check(pos[0], opts["--robot-pin"])
        print(verdict)
        for p in problems:
            print(f"  {kit.shown(p)}")
        if head is not None:
            print_record(head, "checked:" if verdict == "VALID" else "what the package claims (not checked, not agreed):")
        print_limits("Shows:" if verdict == "VALID" else None)
        return 0 if verdict == "VALID" else 1
    except (Fail, nb.Fail) as e:
        print(f"NOT DONE: {kit.shown(str(e))}")
        print(limits_line())
        return 2


if __name__ == "__main__":
    sys.exit(main())
