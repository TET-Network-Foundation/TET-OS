#!/usr/bin/env python3
"""Operator kit v0. Simulation, design sketch: not a format. Test keys only.

A made-up job log from an inspection robot is signed in about one-second chunks, a hand-over record
that the robot's side and the customer's side both sign names the job and the log's root hash, and
the whole thing is written as one folder that a stranger checks with no key and no server:

    python3 kit.py make  <package> --robot-dir <folder> [--customer-key <file>]
    python3 kit.py check <package> --robot-pin <file> [--customer-pin <file>]
                         [--expect-job <id>] [--expect-log-sha256 <hex>]

Without --customer-key, make signs the chunks with the robot's key only and writes no hand-over: the
package leaves the operator signed by the operator only (no customer-log/, no handover/, no customer.pin).
The site's key enters later, when the site countersigns a record of job.log outside this package. check
reads such a package with --robot-pin alone, says so on its first line, and refuses a --customer-pin for it.

make signs the job with the keys in their files: the robot's device folder (as `notebook.py init`
makes it, holding no records yet) and the customer's key file (a 12- or 24-word phrase, mode 0600,
such as the device.key `notebook.py init` writes). Both key files are checked before they are read,
with the rules and refusal texts of the sign-in prototype's key file. No copy of either phrase is
written anywhere. check takes each side's pin by path from OUTSIDE the package and prints VALID or
INVALID, then what it shows and does not; it never reads the pins inside the package.

It adds no cryptography. Every signature is `tet-cli agent sign` (Ed25519 and ML-DSA-44) through the
machine notebook (tools/machine-notebook/notebook.py); the hand-over record is the two-party sketch
(prep/demos/two-party-v0/twoparty.py), used as it is.

Step 3, the chain anchor ("existed before block N"), is NOT built. No tet-cli command and no REST
route mines a file stamp for a given hash today (tools/machine-notebook/README.md, "Anchoring: not
possible from the notebook yet"). The package carries anchor/anchor.json saying so, and the checker
refuses any package whose anchor file claims anything else, so no block can be faked into a VALID.

Package layout:
    job.log                       the robot's job log, exactly as written
    robot-log/                    the robot's notebook export: one signed record per chunk, then the hand-over
    customer-log/                 the customer side's notebook export: the hand-over
    pins/robot.pin, customer.pin  the two pins as make found them (both key ids of each side); check
                                  never reads them: it takes each side's pin from outside the package
    handover/record.bin           the two-party record both sides signed
    handover/sig.a.json, sig.b.json  each side's signature over it
    handover/document.txt         what the record's agreed hash opens to: job id, log hash, log root
    handover/random.hex           the random value the agreed hash was made with
    anchor/anchor.json            {"status": "not-anchored"} in this version
"""

import contextlib
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import traceback
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "two-party-v0"))
sys.path.insert(0, os.path.dirname(HERE))
import twoparty as tp  # noqa: E402
import tetcli_path  # noqa: E402

nb = tp.nb
# The genesis hash as the node's GET /chain gives it, "0x" + 64 lowercase hex: notebook.py signs for the string as
# written, and that is the string tet-core derives and binds.
CHAIN = {"TET_CHAIN_ID": "tet-operator-kit-local-sketch",
         "TET_GENESIS_HASH": "0x" + hashlib.sha256(b"operator kit v0, no chain").hexdigest()}
UNIT = "joblog-chunk"
# Every number in a chunk line is written as make writes it, with no leading zero, so a chunk has one signed form,
# and at most 15 digits: far over any job the check reads, and never near the size at which Python refuses to
# turn digits into a number.
N = r"(0|[1-9][0-9]{0,14})"
LINE = re.compile(rf"joblog-chunk {N} off={N} len={N} t0={N} t1={N} sha256=([0-9a-f]{{64}})")
# A line of job.log starts with its time in ms (as make writes it, '<ms> <event>'), then a space or the line's end.
LINE_TIME = re.compile(rb"([0-9]{1,15})(?: |\Z)")
ROOT_TAG = b"tet-demo/operator-kit/log-root/v0"
DOC_TAG = "tet-demo/operator-kit/handover/v0"
# The made-up job's id: the one place a job id is written. job.log, document.txt and the summary are all
# built from it, so a package names one job everywhere (make reads it when it runs).
JOB = "J-0412"
# The hand-over's summary: the sentence both sides sign and a customer reads first. make builds it from the
# package's job id; check reads the id back out of it by this exact form (summary_job) and compares it with
# the id job.log and document.txt name.
SUMMARY_FORM = "inspection job {} handed over"
SUMMARY_JOB = re.compile(r"inspection job ([A-Za-z0-9-]{1,32}) handed over")
NOT_ANCHORED = {"status": "not-anchored"}
MAX_LOG = 1 << 20
# The longest line of job.log the check reads. The made-up job's longest line is 58 bytes (59 with its newline); 1024 leaves room for
# a longer event line and keeps the job scans below cheap (their cost grows with MAX_LOG times this cap). A line
# over it is refused before any pattern reads job.log, never cut or skipped, also when the line is honest.
MAX_LINE = 1024
# The most records the check verifies in each side's log, counted before any record is verified. A record costs
# one tet-cli verify, two if it cites a permit, so these two numbers bound the whole check (README, "Limits").
# The robot's log of the made-up job holds 18 records (17 chunks and the hand-over); 54 is a job three times
# as long. The customer's log holds exactly one record, the hand-over (README, "What a log may hold"): any
# other record there is a signed statement the check would not read, so the cap is that one record. A log
# holding more is refused, also an honest one.
MAX_ROBOT_RECORDS = 54
MAX_CUSTOMER_RECORDS = 1
MAX_RECORDS = {"robot-log": MAX_ROBOT_RECORDS, "customer-log": MAX_CUSTOMER_RECORDS}
# The longest the whole check took on the machine it was built on with both record caps full and every reading
# citing a permit (README, "Limits"): the slowest of every run measured, one of them on a busy machine.
WORST_CASE_S = 18.1

class Fail(Exception):
    pass


def sha(b):
    return hashlib.sha256(b).hexdigest()


# ── the made-up job ───────────────────────────────────────────────────────────────────────────


def summary_of(job):
    """The summary both sides sign for the package of job `job`."""
    return SUMMARY_FORM.format(job)


def job_log(job=JOB):
    """A made-up tank inspection of job `job`, about 20 seconds of log, one line per event: '<ms> <event>'."""
    events = [
        (0, f"job {job} start: tank inspection, site T-3, route R2"),
        (120, "self-test ok: lidar, camera, ultrasonic probe, tether"),
        (900, "arm: wall crawler on hatch 1"),
    ]
    t = 1000
    for i in range(1, 15):
        events.append((t, f"waypoint {i}: reached, wall 2.{i:02d} m"))
        events.append((t + 300, f"probe {i}: thickness {11.2 - i * 0.03:.2f} mm, ok"))
        if i == 9:
            events.append((t + 600, "probe 9: pitting 0.4 mm deep, photo 9a taken, flagged"))
        t += 1000
    events += [
        (t, "route R2 done: 14 points, 1 flag"),
        (t + 400, "return to hatch 1"),
        (t + 1500, "tether stowed, crawler off"),
        (t + 1700, f"job {job} end"),
    ]
    return "".join(f"{ms} {ev}\n" for ms, ev in events).encode()


def chunks(log):
    """(off, len, t0, t1) for runs of whole lines in the same second of log time; every byte, in order. A line
    ends at a newline (LF) only, as the check counts lines; its time is read by LINE_TIME, as the check reads it.
    make runs make_log_problem first, so every line here has a time; a line with none raises Fail, never a
    traceback."""
    out, start, sec, t0, t1, off = [], 0, None, None, None, 0
    for line in re.findall(rb"[^\n]*\n|[^\n]+\Z", log):
        m = LINE_TIME.match(line.rstrip(b"\n"))
        if not m:
            no = log.count(b"\n", 0, off) + 1
            raise Fail(f"job.log: line {no} does not start with its time in ms")
        ms = int(m.group(1))
        if sec is not None and ms // 1000 != sec:
            out.append((start, off - start, t0, t1))
            start, t0 = off, None
        sec = ms // 1000
        t0 = ms if t0 is None else t0
        t1 = ms
        off += len(line)
    out.append((start, off - start, t0, t1))
    return out


def log_root(lines):
    """The log root: SHA-256 over netstrings of ROOT_TAG and every signed chunk line, in order."""
    return sha(tp.netstring(ROOT_TAG) + b"".join(tp.netstring(x.encode()) for x in lines))


def handover_document(job, log_sha, root, n):
    return f"{DOC_TAG}\njob={job}\nlog-sha256={log_sha}\nlog-root={root}\nchunks={n}\n".encode()


# What a line of job.log may hold, at make and at check (log_text_problem): UTF-8 text and TAB. Each line ends at a
# newline (LF) and nowhere else: a CR, another separator a tool splits lines at (VT, FF, FS, GS, RS, NEL, U+2028,
# U+2029), any other control character, and any format character (a byte-order mark, a direction override, a
# zero-width character) is refused, because a reader's screen or tool could split, hide or reorder the line there,
# so what a reader sees would not be the lines the robot signed. Also when the log is honest.
LOG_TEXT_OK = re.compile(r"[\x20-\x7e\t]*")
LOG_REFUSED_CATEGORIES = ("Cc", "Cf", "Cs", "Zl", "Zp")
CHAR_NAMES = {0x00: "NUL", 0x08: "BS (backspace)", 0x0b: "VT (vertical tab)", 0x0c: "FF (form feed)",
              0x0d: "CR (carriage return)", 0x1b: "ESC (escape)", 0x1c: "FS (file separator)",
              0x1d: "GS (group separator)", 0x1e: "RS (record separator)", 0x1f: "US (unit separator)",
              0x7f: "DEL", 0x85: "NEL (next line)", 0x2028: "LS (line separator)",
              0x2029: "PS (paragraph separator)", 0x200b: "ZWSP (zero-width space)",
              0x202e: "RLO (right-to-left override)", 0xfeff: "BOM (byte-order mark)"}


def char_name(c):
    name = CHAR_NAMES.get(ord(c))
    return f"U+{ord(c):04X}" + (f" {name}" if name else "")


def log_text_problem(log):
    """The refusal for a job.log that is not lines of text, or None: not UTF-8, or a line holding a character
    LOG_REFUSED_CATEGORIES names (TAB aside). The reason names the line, the character and its place."""
    try:
        text = log.decode("utf-8")
    except UnicodeDecodeError as e:
        no = log.count(b"\n", 0, e.start) + 1
        return (f"job.log: byte {e.start} (line {no}) is not UTF-8 text; job.log is "
                f"read as UTF-8 text, so it is refused")
    for no, line in enumerate(text.split("\n"), 1):
        if LOG_TEXT_OK.fullmatch(line):
            continue
        for col, c in enumerate(line, 1):
            if c != "\t" and unicodedata.category(c) in LOG_REFUSED_CATEGORIES:
                return (f"job.log: line {no} holds {char_name(c)} at character {col}; a line ends at a newline (LF) "
                        f"only and holds no other control, format or separator character, because a reader's "
                        f"screen or tool could split or hide the line there; refused, also when the log is honest")
    return None


def make_log_problem(log):
    """Why make will not sign `log`, or None: every rule the check applies to job.log's form, so make never signs
    a log the check would refuse for its form. Its size and line caps, its text (log_text_problem), a newline
    at its end, a time of 1 to 15 digits at the start of every line (then a space or the line's end), times
    that never run backwards, no more chunks than the robot log's record cap leaves room for, and at least one
    line that names a job (a log naming none cannot be tied to any job, so the check always refuses it). The
    other job rules (which job the log names) are the check's alone: make names the job its document and summary
    give."""
    if len(log) > MAX_LOG:
        return f"job.log: {len(log)} bytes, over the cap of {MAX_LOG} bytes the check reads"
    if not log:
        return "job.log: empty"
    why = log_text_problem(log) or long_line(log)
    if why:
        return why
    if not log.endswith(b"\n"):
        return "job.log: its last line does not end with a newline, so it is not a whole line yet"
    prev = None
    for no, line in enumerate(log.split(b"\n")[:-1], 1):
        m = LINE_TIME.match(line)
        if not m:
            return (f"job.log: line {no} does not start with its time in ms: 1 to 15 digits, then a space or "
                    f"the line's end")
        at = int(m.group(1))
        if prev is not None and at < prev:
            return f"job.log: line {no} says time {at}, before line {no - 1}'s time {prev}; times may not run backwards"
        prev = at
    n = len(chunks(log))
    if n + 1 > MAX_ROBOT_RECORDS:
        return (f"job.log: {n} chunks; with the hand-over that is {n + 1} records, over the robot log's cap of "
                f"{MAX_ROBOT_RECORDS} records the check verifies")
    if not any(mentions_a_job(line) for line in log.split(b"\n")):
        return ("job.log: no line says which job this is (a start line such as '0 job J-0412 start: tank "
                "inspection'), so nobody checking the log could tell which job it records")
    return None


# ── make ──────────────────────────────────────────────────────────────────────────────────────


def notebook(argv, stdin=None):
    r = subprocess.run([sys.executable, tp.NOTEBOOK, "--tet-cli", tetcli_path.tet_cli()] + argv, input=stdin,
                       capture_output=True, text=True, env={**tetcli_path.tool_env(), **CHAIN})
    if r.returncode != 0:
        raise Fail(f"notebook.py {argv[0]} failed: {r.stderr.strip()[-300:]}")
    return r.stdout


KEY_FILE_MAX = 1024  # a 24-word phrase is under 250 bytes
PHRASE = re.compile(r"[a-z]+(?: [a-z]+){11}|[a-z]+(?: [a-z]+){23}")


def check_key_file(path):
    """Refuse `path` unless it is a key file: refused, before the file is opened, if it is a symbolic
    link, not a regular file, has any mode bit outside 0600 (setuid, setgid, sticky included) or is not
    the caller's own; refused after if the open file is not the one looked at or its bytes are not a
    12- or 24-word phrase. The rules and texts of the sign-in prototype's read_key_file; no refusal text
    holds the file's contents, and the phrase read here is dropped, never returned or written."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        raise Fail(f"key file {path}: not found") from None
    if stat.S_ISLNK(st.st_mode):
        raise Fail(f"key file {path}: is a symbolic link; give the file itself")
    if not stat.S_ISREG(st.st_mode):
        raise Fail(f"key file {path}: not a regular file")
    if st.st_mode & 0o7177:  # anything but owner read/write, setuid/setgid/sticky included
        raise Fail(f"key file {path}: mode {stat.S_IMODE(st.st_mode):04o} is wider than 0600; chmod 600 it")
    if st.st_uid != os.getuid():
        raise Fail(f"key file {path}: owned by another user")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        raise Fail(f"key file {path}: changed while being opened; not read") from None
    try:
        now = os.fstat(fd)
        if (now.st_dev, now.st_ino) != (st.st_dev, st.st_ino) or not stat.S_ISREG(now.st_mode) or now.st_mode & 0o7177:
            raise Fail(f"key file {path}: changed while being opened; not read")
        data = os.read(fd, KEY_FILE_MAX + 1)
    finally:
        os.close(fd)
    if len(data) > KEY_FILE_MAX:
        raise Fail(f"key file {path}: larger than {KEY_FILE_MAX} bytes; not a key file")
    try:
        ok = PHRASE.fullmatch(data.decode("ascii").strip()) is not None
    except UnicodeDecodeError:
        ok = False
    del data
    if not ok:
        raise Fail(f"key file {path}: not a 12- or 24-word phrase")


def robot_folder(d):
    """Refuse `d` unless it is a robot device folder make can write a job into: its device.key passes the
    key file rules, its device.pin names that key, it has a chain.json, and it holds no record yet."""
    if not os.path.isdir(d):
        raise Fail(f"robot folder {d}: not a folder; make one with notebook.py init --dir {d}")
    check_key_file(os.path.join(d, "device.key"))
    try:
        with open(os.path.join(d, "device.pin")) as f:
            m = nb.PIN_RE.fullmatch(f.read())
    except (OSError, UnicodeDecodeError):
        m = None
    if not m:
        raise Fail(f"robot folder {d}: no device.pin with both key ids; make the folder with notebook.py init")
    nb.chain_env(d)
    seq, _ = nb.read_head(d)
    records = os.listdir(os.path.join(d, "records")) if os.path.isdir(os.path.join(d, "records")) else []
    if seq != 0 or any(re.fullmatch(r"[0-9]+\.json", x) for x in records):
        raise Fail(f"robot folder {d}: already holds records; make writes one job into a robot folder that "
                   f"holds none yet (notebook.py init makes one)")
    if nb.derive_pin(tetcli_path.tet_cli(), d) != (m.group(1), m.group(2)):
        raise Fail(f"robot folder {d}: device.pin does not name the key in device.key")


def customer_folder(work, key, chain_dir):
    """A notebook folder in make's private scratch folder for the customer's side of the hand-over. Its
    device.key is a symbolic link to the customer's key file, so the phrase is never copied; the folder
    is signed for the same chain as `chain_dir`, the robot's folder. It goes when make ends."""
    d = os.path.join(work, "customer")
    os.makedirs(os.path.join(d, "records"), mode=0o700)
    os.symlink(os.path.abspath(key), os.path.join(d, "device.key"))
    shutil.copy(os.path.join(chain_dir, "chain.json"), os.path.join(d, "chain.json"))
    nb.write_head(d, 0, nb.ZERO)
    pin = nb.derive_pin(tetcli_path.tet_cli(), d)
    for n, text in (("device.keyid", f"{pin[0]}\n"), ("device.pin", f"{pin[0]}\n{pin[1]}\n")):
        with open(os.path.join(d, n), "w") as f:
            f.write(text)
    return d


def make(pkg, robot, customer_key=None):
    """Signs job.log's chunks with the robot's key and, with `customer_key`, a hand-over both sides sign.
    Without it the package is the operator's alone: chunks only, no hand-over, no customer side."""
    if os.path.lexists(pkg):
        raise Fail(f"{pkg} exists; make writes a new folder")
    os.environ["TET_CLI"] = tetcli_path.tet_cli()
    if customer_key is not None:
        check_key_file(customer_key)  # both key files are judged before anything is read or signed
    robot_folder(robot)
    work = tempfile.mkdtemp(prefix="operator-kit-make-")
    try:
        scratch = os.path.join(work, "scratch")
        os.makedirs(scratch)
        customer = customer_folder(work, customer_key, robot) if customer_key is not None else None
        if customer and tp.pin_of(customer) == tp.pin_of(robot):
            raise Fail("the customer's key file holds the robot's key; each side signs with its own key")
        log = job_log()
        why = make_log_problem(log)  # before anything is signed
        if why:
            raise Fail(f"{why}; make signs nothing the check would refuse")
        lines = []
        for i, (off, n, t0, t1) in enumerate(chunks(log)):
            lines.append(f"{UNIT} {i} off={off} len={n} t0={t0} t1={t1} sha256={sha(log[off:off + n])}")
            notebook(["record", "--dir", robot, "--source", "stdin-json"], json.dumps({"value": lines[-1], "unit": UNIT}))
        if customer is None:
            os.makedirs(pkg)
            for sub in ("pins", "anchor"):
                os.makedirs(os.path.join(pkg, sub))
            with open(os.path.join(pkg, "job.log"), "wb") as f:
                f.write(log)
            notebook(["export", "--dir", robot, "--out", os.path.join(pkg, "robot-log")])
            shutil.copy(os.path.join(robot, "device.pin"), os.path.join(pkg, "pins", "robot.pin"))
            with open(os.path.join(pkg, "anchor", "anchor.json"), "w") as f:
                json.dump(NOT_ANCHORED, f)
                f.write("\n")
            return len(lines)
        job = JOB  # read once: the document and the summary name the same job
        document = handover_document(job, sha(log), log_root(lines), len(lines))
        summary = summary_of(job)
        rand = tp.new_random_value()
        agreed = tp.agreed_of(document, rand)
        record = tp.make(robot, customer, agreed, summary)
        rec = tp.decode(record)
        sigs = {}
        for d, other in ((robot, customer), (customer, robot)):
            sigs[tp.party_of(rec, tp.pin_of(d))] = tp.sign(d, record, scratch, tp.pin_of(other), agreed, summary, None)
        tp.append(robot, record, sigs, tp.pin_of(customer))
        tp.append(customer, record, sigs, tp.pin_of(robot))

        os.makedirs(pkg)
        for sub in ("pins", "handover", "anchor"):
            os.makedirs(os.path.join(pkg, sub))
        with open(os.path.join(pkg, "job.log"), "wb") as f:
            f.write(log)
        notebook(["export", "--dir", robot, "--out", os.path.join(pkg, "robot-log")])
        notebook(["export", "--dir", customer, "--out", os.path.join(pkg, "customer-log")])
        shutil.copy(os.path.join(robot, "device.pin"), os.path.join(pkg, "pins", "robot.pin"))
        shutil.copy(os.path.join(customer, "device.pin"), os.path.join(pkg, "pins", "customer.pin"))
        files = {"record.bin": record, "sig.a.json": sigs["a"], "sig.b.json": sigs["b"],
                 "document.txt": document, "random.hex": rand.hex().encode() + b"\n"}
        for n, b in files.items():
            with open(os.path.join(pkg, "handover", n), "wb") as f:
                f.write(b)
        with open(os.path.join(pkg, "anchor", "anchor.json"), "w") as f:
            json.dump(NOT_ANCHORED, f)
            f.write("\n")
    finally:
        shutil.rmtree(work)  # the scratch folder: the customer's link to its key file, record copies, no phrase
    return len(lines)


# ── check ─────────────────────────────────────────────────────────────────────────────────────


def read(pkg, *path, cap=MAX_LOG):
    p = os.path.join(pkg, *path)
    try:
        if os.path.islink(p) or not os.path.isfile(p):
            raise Fail(f"package: {'/'.join(path)} is missing or not a plain file")
        if os.path.getsize(p) > cap:
            raise Fail(f"package: {'/'.join(path)} is over {cap} bytes")
        with open(p, "rb") as f:
            return f.read()
    except OSError as e:
        raise Fail(f"package: {'/'.join(path)}: {e.strerror}")


PIN_FLAGS = ("--robot-pin", "--customer-pin")
# The most files and folders a package may hold, counted before anything else is read. The made-up job's package
# holds 60; one with both record caps full about 200. The pin check (nb.pin_is_inside) looks at every entry of
# the package, so this bounds it, and a folder the count cannot list is refused, never skipped.
MAX_ENTRIES = 512


def package_entries(pkg):
    """Refuse a package holding more than MAX_ENTRIES files and folders, or a folder the check cannot list."""
    n = 0

    def unlistable(e):
        where = "the package folder" if os.path.abspath(e.filename) == os.path.abspath(pkg) else os.path.relpath(e.filename, pkg)
        raise Fail(f"package: {where} cannot be listed, so the check cannot tell what it holds; refused")

    for top, dirs, files in os.walk(pkg, onerror=unlistable):
        n += len(dirs) + len(files)
        if n > MAX_ENTRIES:
            raise Fail(f"package: more than {MAX_ENTRIES} files and folders, over the cap the check reads; refused "
                       f"before anything in it is read, also an honest one")
        for name in dirs + files:
            link_problem(pkg, os.path.join(top, name))


def link_problem(pkg, p):
    """Refuse `p`, an entry of the package, if it is a symbolic link (to a file or a folder) or a file with
    another name (a hard link): the bytes the check would read through it live, or can be changed, outside
    the package, and a later change there would change the verdict."""
    where = os.path.relpath(p, pkg)
    try:
        st = os.lstat(p)
    except OSError:
        raise Fail(f"package: {where} cannot be read, so the check cannot tell what it is; refused") from None
    if stat.S_ISLNK(st.st_mode):
        raise Fail(f"package: {where} is a symbolic link; a package holds its files and folders themselves, so a "
                   f"link, whose target lies wherever it points, is refused")
    if stat.S_ISREG(st.st_mode) and st.st_nlink != 1:
        raise Fail(f"package: {where} has another name (a hard link), so its bytes can be changed from outside "
                   f"the package; give a copy; refused")


def operator_only(pkg):
    """True for a package make wrote without --customer-key: it holds neither customer-log nor handover.
    A package holding either is a two-sided one and is checked as one, so removing one of them is refused."""
    return not os.path.lexists(os.path.join(pkg, "customer-log")) and not os.path.lexists(os.path.join(pkg, "handover"))


def outside_pins(pkg, robot_pin, customer_pin):
    """Both sides' pins, each read from the path given for it, which must lie outside the package. The
    pins inside the package (pins/) are never read: whoever made the package chose them. For a package
    signed by the operator only, the robot's pin alone, and (robot pin, None)."""
    alone = operator_only(pkg)
    if alone and customer_pin:
        raise Fail("pins: --customer-pin given, but this package is signed by the operator only (it holds no "
                   "customer-log and no handover), so no key of the customer signed anything in it; check it "
                   "with --robot-pin alone")
    flags = PIN_FLAGS[:1] if alone else PIN_FLAGS
    missing = [flag for flag, p in zip(flags, (robot_pin, customer_pin)) if not p]
    if missing:
        raise Fail(f"pins: no {' and no '.join(missing)} given; the check takes each side's pin from a file "
                   f"kept outside the package, never from the package itself")
    pins = []
    for flag, p in zip(flags, (robot_pin, customer_pin)):
        if nb.pin_is_inside(p, pkg):
            raise Fail(f"pins: {flag} {p} is inside the package being checked; give a copy kept outside it")
        with contextlib.suppress(OSError):
            if os.lstat(p).st_nlink != 1:  # a second name could lie in the package, where it was not seen
                raise Fail(f"pins: {flag} {p} has another name (a hard link); give a copy of the pin")
        try:
            m = nb.PIN_RE.fullmatch(nb.read_file(p, 4096).decode("ascii"))
        except (OSError, nb.Unreadable, UnicodeDecodeError):
            m = None
        if not m:
            raise Fail(f"pins: {flag} {p} is not a pin file: two lines, tet-ed25519:<64 hex> and tet-mldsa44:<64 hex>")
        pins.append((m.group(1), m.group(2)))
    return pins if not alone else (pins[0], None)


def reading_of(body):
    """The reading of a verified record (canonical JSON, checked by the notebook) as (unit, value); a reading
    that is not an object gives (None, None)."""
    reading = json.loads(body).get("reading")
    return (reading.get("unit"), reading.get("value")) if isinstance(reading, dict) else (None, None)


# Every record of a package's two logs is exactly what make has the notebook write: these fields and no other,
# a reading of these fields and no other, read from stdin-json, and no permit (make cites none). Any other
# field is a signed statement the check would not read (another job, a site, a permit's action).
RECORD_FIELDS = ("clock_utc", "kind", "prev", "reading", "seq", "v")
READING_FIELDS = ("source", "unit", "value")
CLOCK_UTC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")


def record_shape_problem(side, bodies):
    """The refusal for the first record of a verified log (`bodies`, by seq) that is not in the form make
    writes, or None. One reason, naming the side, the record and the field."""
    for s in sorted(bodies):
        rec = json.loads(bodies[s])
        where = f"{side}: record {s}"
        extra = sorted(set(rec) - set(RECORD_FIELDS))
        if extra:
            return (f"{where}: carries the field {extra[0]!r}, which no record of a package carries; every signed "
                    f"field is read, so a record holding one the check does not read is refused")
        missing = [k for k in RECORD_FIELDS if k not in rec]
        if missing:
            return f"{where}: has no {missing[0]!r} field"
        bad_type = next((k for k in ("v", "seq") if type(rec[k]) is not int), None)  # True and 1.0 equal 1
        if bad_type:
            return f"{where}: its {bad_type} is not a whole number as make writes it"
        reading = rec["reading"]
        if not isinstance(reading, dict):
            return f"{where}: its reading is not an object"
        extra = sorted(set(reading) - set(READING_FIELDS))
        if extra:
            return (f"{where}: its reading carries the field {extra[0]!r}, which no reading of a package carries; "
                    f"every signed field is read, so a reading holding one the check does not read is refused")
        missing = [k for k in READING_FIELDS if k not in reading]
        if missing:
            return f"{where}: its reading has no {missing[0]!r} field"
        if reading["source"] != "stdin-json":
            return f"{where}: its reading's source is {reading['source']!r}, not 'stdin-json' as make writes it"
        if not all(isinstance(reading[k], str) for k in ("unit", "value")):
            return f"{where}: its reading's unit or value is not text"
        if not isinstance(rec["clock_utc"], str) or not CLOCK_UTC.fullmatch(rec["clock_utc"]):
            return f"{where}: its clock_utc is not a UTC time in the form YYYY-MM-DDTHH:MM:SSZ"
    return None


LOG_TOP = ("chain.json", "chain.txt", "permits", "records")
RECORD_FILE = re.compile(r"([0-9]+)\.json(\.sig\.json)?")


def log_files_problem(pkg, side):
    """The refusal for a side's log folder holding anything but the notebook's own files, or None: at its top
    chain.json, chain.txt, permits/ and records/; in records/ only N.json and its envelope N.json.sig.json,
    each envelope beside its record. Anything else there (a signed envelope with no record, a hash stamp, a
    note) would be a statement the check does not read."""
    d = os.path.join(pkg, side)
    try:
        top = sorted(os.listdir(d))
        recs = sorted(os.listdir(os.path.join(d, "records"))) if os.path.isdir(os.path.join(d, "records")) else []
    except OSError:
        return None  # an unlistable folder is refused by package_entries; a missing one by chain_of
    other = next((n for n in top if n not in LOG_TOP), None)
    if other is not None:
        return f"{side}/{other}: not one of the log's own files (chain.json, chain.txt, permits, records); refused"
    for n in recs:
        m = RECORD_FILE.fullmatch(n)
        if not m:
            return f"{side}/records/{n}: not a record (N.json) or its envelope (N.json.sig.json); refused"
        if m.group(2) and f"{m.group(1)}.json" not in recs:
            return (f"{side}/records/{n}: an envelope with no record {m.group(1)}.json beside it, so the check "
                    f"would not read what it signs; refused")
    return None


def permits_problem(pkg, side):
    """The refusal for a side's log whose permits/ folder holds anything, or None: make cites no permit, so a
    permit in a package is a signed statement the check does not read."""
    try:
        names = sorted(os.listdir(os.path.join(pkg, side, "permits")))
    except FileNotFoundError:
        return None
    except OSError:
        return f"{side}/permits: cannot be listed; refused"
    if names:
        return (f"{side}/permits/{names[0]}: a permit; a package's logs cite none, so a permit in one is a signed "
                f"statement the check does not read; refused")
    return None


def log_holds_problem(bodies, alone=False):
    """The refusal for a robot log that holds anything but the chunks of job.log, in order, then ONE hand-over
    record, and nothing after it; or None. Every record is a signed statement: one the check skipped would be
    a statement it never read (README, "What a log may hold"). Which chunk is which is judged after this.
    `alone` (a package signed by the operator only): the log holds the chunks and nothing else."""
    seqs = sorted(bodies)
    units = {s: reading_of(bodies[s])[0] for s in seqs}
    handovers = [s for s in seqs if units[s] == tp.UNIT]
    if alone:
        other = next((s for s in seqs if units[s] != UNIT), None)
        if other is None:
            return None
        what = "a hand-over" if units[other] == tp.UNIT else f"not a chunk of job.log (its unit is {units[other]!r})"
        return (f"robot log: record {other} is {what}, but the package holds no customer-log and no handover; "
                f"a package signed by the operator only holds the chunks and nothing else")
    if not handovers:
        return "robot log: holds no hand-over record; it must end with one"
    if len(handovers) > 1:
        return (f"robot log: records {', '.join(map(str, handovers))} are each a hand-over; the log holds one "
                f"hand-over, its last record")
    h = handovers[0]
    if h != seqs[-1]:
        return (f"robot log: record {h + 1} comes after the hand-over (record {h}); nothing may follow the "
                f"hand-over")
    other = next((s for s in seqs[:-1] if units[s] != UNIT), None)
    if other is not None:
        return (f"robot log: record {other} is neither a chunk of job.log nor the hand-over (its unit is "
                f"{units[other]!r}); before the hand-over the log holds only chunks")
    return None


def time_problem(log, i, off, n, t0, t1, prev):
    """The refusal for chunk i (job.log[off:off + n], signed with times t0 and t1) whose times disagree with the
    times on the job.log lines it covers, or with the chunk before it (`prev`: (i - 1, its t1) or None); or
    None. Every one of these is a reading of the robot's own clock: what is compared is that the signed
    statements agree with each other, not that a time is true."""
    if t0 > t1:
        return f"chunk {i}: its signed t0={t0} is after its signed t1={t1}"
    if prev is not None and t0 <= prev[1]:
        return (f"chunk {i}: its signed t0={t0} is not after chunk {prev[0]}'s signed t1={prev[1]}; chunks may "
                f"not overlap or run backwards")
    part = log[off:off + n]
    if not part.endswith(b"\n"):
        return f"chunk {i}: does not end at the end of a line of job.log, so its lines' times cannot be read"
    first = log.count(b"\n", 0, off) + 1
    for k, line in enumerate(part.split(b"\n")[:-1]):  # lines end at a newline only, as the job rules count them
        m = LINE_TIME.match(line)
        if not m:
            return f"chunk {i}: line {first + k} of job.log does not start with its time in ms"
        t = int(m.group(1))
        if not t0 <= t <= t1:
            return (f"chunk {i}: line {first + k} of job.log says time {t}, outside the chunk's signed "
                    f"t0={t0} to t1={t1}")
    return None


def chunk_problems(log, bodies):
    """(problems, signed chunk lines). The chunk records must cover every byte of job.log, in order, each with
    the SHA-256 of exactly its bytes, and each with times that agree with its lines' times (time_problem).
    The robot log holds nothing but chunks and its last record, the hand-over (log_holds_problem)."""
    problems, lines, expect_off, prev = [], [], 0, None
    for seq in sorted(bodies):
        unit, value = reading_of(bodies[seq])
        if unit != UNIT:
            continue
        m = LINE.fullmatch(str(value))
        if not m:
            problems.append(f"chunk record {seq}: not a chunk line")
            continue
        i, off, n = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if i != len(lines):
            problems.append(f"chunk {len(lines)}: missing (record {seq} is chunk {i})")
            return problems, lines
        if off != expect_off:
            problems.append(f"chunk {i}: starts at byte {off}, not {expect_off}")
        elif sha(log[off:off + n]) != m.group(6) or off + n > len(log):
            problems.append(f"chunk {i}: the bytes in job.log differ from the signed hash")
        elif why := time_problem(log, i, off, n, int(m.group(4)), int(m.group(5)), prev):
            return [why], lines
        prev = (i, int(m.group(5)))
        lines.append(m.group(0))
        expect_off = off + n
    if not lines:
        problems.append("chunks: the robot's log holds no signed chunk")
    elif expect_off != len(log):
        problems.append(f"chunks: job.log has {len(log) - expect_off} bytes after the last signed chunk")
    return problems, lines


RANDOM_HEX = re.compile(rb"[0-9a-f]{%d}\n" % (tp.RANDOM_LEN * 2))


def exact_files_problem(pkg, side):
    """The refusal for a side's chain.txt that is not byte for byte what the notebook writes for the records it
    holds (one line per record: the SHA-256 of its bytes in lower-case hex and a newline, in order), or None.
    The notebook's own check reads chain.txt leniently (spaces, blank lines and CR are passed over), so without
    this a changed byte there would still check VALID. Run after the log verifies, so every record is there."""
    rec_dir = os.path.join(pkg, side, "records")
    names = sorted((int(m.group(1)), n) for n in os.listdir(rec_dir) if (m := re.fullmatch(r"([0-9]+)\.json", n)))
    want = b"".join(sha(nb.read_file(os.path.join(rec_dir, n))).encode() + b"\n" for _, n in names)
    if nb.read_file(os.path.join(pkg, side, "chain.txt"), nb.MAX_CHAIN_TXT) != want:
        return (f"{side}/chain.txt: not byte for byte the lines the notebook writes for its records (each record's "
                f"SHA-256 in lower-case hex, then a newline); one form only, so one changed byte is refused")
    return None


def robot_place_problems(p, rec, h, bodies):
    """What the robot's verified log (`bodies`) says about the hand-over record `rec` (sha `h`) at party p's place,
    as two-party's own log check words it: the record is at the seq the record names, follows the prev it names,
    is `two-party <h>`, and cites the permit the record names for p. That it cites no other is not judged here: it
    cannot be reached. A record citing a permit verifies only with that permit in its log's permits/ (the
    notebook's own check), and permits_problem refuses any permit there before any record is verified."""
    seq = int(rec[p + ".seq"])
    if seq not in bodies:
        return [f"{p}: log ends at record {max(bodies)}, before record {seq}"]
    entry = json.loads(bodies[seq])
    if entry.get("prev") != rec[p + ".prev"]:
        return [f"{p}: record {seq} follows {str(entry.get('prev'))[:16]}, not the {rec[p + '.prev'][:16]} the record names"]
    reading = entry.get("reading")
    if not isinstance(reading, dict) or reading.get("value") != f"two-party {h}" or reading.get("unit") != tp.UNIT:
        return [f"{p}: record {seq} is not this record"]
    if rec["permit.party"] == p and entry.get("permit") != rec["permit.id"]:
        return [f"{p}: record {seq} does not cite permit {rec['permit.id']}"]
    return []


def handover_problems(pkg, log, lines, robot_pin, customer_pin, cenv, bodies):
    record = read(pkg, "handover", "record.bin")
    sigs = {p: read(pkg, "handover", f"sig.{p}.json") for p in ("a", "b")}
    # The robot's log goes to tp.check as no export: the kit verified all of it already (up to MAX_ROBOT_RECORDS,
    # more than a two-party export may hold), and robot_place_problems judges the hand-over's place in it.
    problems, notes = tp.check(record, sigs, [robot_pin, customer_pin], cenv, {1: os.path.join(pkg, "customer-log")})
    problems, notes = [str(x) for x in problems], [str(x) for x in notes]
    p = tp.party_of(tp.decode(record), robot_pin) if notes else None
    if p is not None:  # tp.check reached the logs: the robot's place goes after the signatures, before the customer's
        notes.remove(f"{p}: no export, so nothing here shows that {p} kept this record")
        at = sum(1 for x in problems if x.startswith(("a: signature", "b: signature")))
        problems[at:at] = robot_place_problems(p, tp.decode(record), tp.sha(record), bodies)
    problems = [f"handover: {x}" for x in problems] + [f"handover: {x}" for x in notes]
    if problems:
        return problems
    rec = tp.decode(record)
    document = read(pkg, "handover", "document.txt", cap=4096)
    try:
        text = read(pkg, "handover", "random.hex", cap=200)
        if not RANDOM_HEX.fullmatch(text):
            return [f"handover: random.hex is not {tp.RANDOM_LEN * 2} lower-case hex digits and a newline, as make "
                    f"writes it; one form only, so one changed byte is refused"]
        rand = bytes.fromhex(text.decode())
        opens = tp.agreed_of(document, rand) == rec["agreed"]
    except (ValueError, tp.Refused):
        opens = False
    if not opens:
        return ["handover: the agreed hash does not open to document.txt with random.hex"]
    log_job, why = job_and_reason(log)
    if log_job is None:
        return [f"handover: job.log does not name one job from its start to its end: {why}"]
    if job_of(document) != log_job:
        return [f"handover: document.txt names job {job_of(document) or '(none)'}, "
                f"but job.log is job {log_job}"]
    want = handover_document(job_of(document), sha(log), log_root(lines), len(lines))
    if document != want:
        return ["handover: document.txt does not name this job.log and its signed chunks"]
    summary_id, why = summary_job(rec["summary"])
    if summary_id is None:
        return [f"handover: the summary both sides signed in record.bin, '{rec['summary']}', {why}"]
    if summary_id != log_job:
        return [f"handover: the summary both sides signed in record.bin names job {summary_id}, "
                f"but job.log and document.txt name job {log_job}"]
    return []


def summary_job(summary):
    """(job id, None) if the signed summary names one job by the exact rule, else (None, the reason).

    The rule, read from the summary's text (the record has no field of its own for the job, and the signed
    format is not changed): the word job, in any case and also inside a longer word, must appear exactly
    once, and the whole summary must be 'inspection job <id> handed over', the id 1 to 32 letters, digits
    or hyphens, as in job.log's start line. No word job: it names no job. Two or more: it names more than
    one. One, in any other form: it is not in the exact form."""
    n = len(JOB_WORD.findall(summary.encode("utf-8", "surrogatepass")))
    if n == 0:
        return None, "names no job"
    if n > 1:
        return None, f"says job {n} times, so it names more than one job; it must name one job, once"
    m = SUMMARY_JOB.fullmatch(summary)
    if not m:
        return None, "is not in the exact form 'inspection job <id> handed over'"
    return m.group(1), None


def long_line(log):
    """The refusal for the first line of job.log longer than MAX_LINE bytes (the newline not counted), or None."""
    for no, line in enumerate(log.split(b"\n"), 1):
        if len(line) > MAX_LINE:
            return (f"job.log: line {no} is {len(line)} bytes, over the cap of {MAX_LINE} bytes for one line; "
                    f"a longer line is refused, also an honest one")
    return None


def too_many_records(pkg, side):
    """The refusal for a side's log holding more records than its cap (MAX_RECORDS[side]), or None. Every
    N.json in records/ is counted, as check_chain counts them, so the reason gives the real count; nothing
    is read or verified. A missing folder is left to the log check, which names it."""
    cap = MAX_RECORDS[side]
    try:
        with os.scandir(os.path.join(pkg, side, "records")) as it:
            n = sum(1 for e in it if re.fullmatch(r"[0-9]+\.json", e.name))
    except OSError:
        return None
    if n > cap and side == "customer-log":
        return (f"customer-log: {n} records; it holds exactly one, the hand-over, so the other {n - 1} would be "
                f"signed statements the check does not read; refused before any record is verified")
    if n > cap:
        return (f"{side}: {n} records, over its cap of {cap} records the check verifies in that log; "
                f"a longer log is refused before any record is verified, also an honest one")
    return None


def log_bytes(d):
    """Every file under log folder d, by name, with its bytes, chain.json by the values it holds (the notebook
    reads it only through json.loads): a copy of a log is the same log. Two-party v0.4d checks a private copy it
    makes of each export, chain.json rewritten without its newline, so a key by path or by bytes alone would
    verify the customer's log twice."""
    out = []
    for root, dirs, files in os.walk(d):
        dirs.sort()
        for n in sorted(files):
            q, name = os.path.join(root, n), os.path.relpath(os.path.join(root, n), d)
            b = nb.read_file(q)
            if name == "chain.json":
                with contextlib.suppress(ValueError):
                    b = ("parsed", json.dumps(json.loads(b), sort_keys=True))
            out.append((name, b))
    return tuple(out)


@contextlib.contextmanager
def each_log_verified_once():
    """While the check runs, a log handed to nb.check_chain a second time with the same bytes and signer is
    not verified again: the earlier result is reused. The kit verifies the robot's log (only the kit does) and
    the customer's log, to read its record's form; the two-party check (tp.check) verifies the customer's log
    again, the folder itself or a copy of it, with the same pin, for the hand-over's place in it. Both calls
    judge the same thing (every record's signatures, pin, chain and permits), so one verify serves both."""
    real, seen = nb.check_chain, {}

    def once(d, cli, pin):
        key = (log_bytes(d), cli, tuple(pin))
        if key not in seen:
            seen[key] = real(d, cli, pin)
        return seen[key]

    nb.check_chain = once
    try:
        yield
    finally:
        nb.check_chain = real


# The bytes of every file the reading tools read while a check runs, by identity: {id(bytes): (bytes, path)}.
HELD = {}


@contextlib.contextmanager
def files_held():
    """While the check runs, every file the notebook's reader returns is remembered with its path, so that
    a crash while its bytes are parsed can name that file (unreadable), also when the parsing function holds
    only the bytes (an envelope, records/N.json.sig.json, is parsed apart from its path)."""
    real = nb.read_file

    def remembered(path, *a, **k):
        b = real(path, *a, **k)
        HELD[id(b)] = (b, path)
        return b

    nb.read_file = remembered
    HELD.clear()
    try:
        yield
    finally:
        nb.read_file = real  # HELD is kept until the check has named a crash (check clears it)


def held_file(frame):
    """The path of the one remembered file whose bytes `frame` holds, or None (none, or several)."""
    held = {id(v): HELD[id(v)][1] for v in frame.f_locals.values()
            if id(v) in HELD and HELD[id(v)][0] is v}
    return next(iter(held.values())) if len(held) == 1 else None


def unreadable(pkg, step, e):
    """The refusal for an exception raised while a handed-over file was read or checked (a crash in a
    reading tool, e.g. RecursionError on deeply nested JSON). It names the innermost file the reading
    tools held when it was raised: going out from the innermost frame, the first that holds the bytes of
    exactly one file read (files_held), or else a `path` inside the package; else the part of the package
    being checked. And the class of the error."""
    where, top = step, os.path.realpath(pkg)
    for frame, _ in reversed(list(traceback.walk_tb(e.__traceback__))):
        for p in (held_file(frame), frame.f_locals.get("path")):
            if isinstance(p, str) and os.path.realpath(p).startswith(top + os.sep):
                where = os.path.relpath(os.path.realpath(p), top)
                break
        else:
            continue
        break
    return (f"{where}: could not be read: the check raised {type(e).__name__} while reading it, "
            f"so it is refused")


def job_of(document):
    m = re.search(rb"\njob=([A-Za-z0-9-]{1,32})\n", document)
    return m.group(1).decode() if m else ""


# A line "mentions a job" if it holds the word job and the word start or end anywhere, in any case and
# any spacing: deliberately loose, so a line that is almost a start or end line is seen and refused.
# Plain substring tests, so the cost is linear in the line (a lookahead pattern here was quadratic).
def mentions_a_job(line):
    low = line.lower()
    return b"job" in low and (b"start" in low or b"end" in low)


# The exact forms, matched against the whole line (no space, tab or CR before the newline).
JOB_START = re.compile(rb"[0-9]+ job ([A-Za-z0-9-]{1,32}) start(?:: [\x20-\x7e]*[\x21-\x7e])?")
JOB_END = re.compile(rb"[0-9]+ job ([A-Za-z0-9-]{1,32}) end")
# The word job (any case, also inside a longer word) followed, on the same line, by any bytes that are not
# a letter or digit (or none: 'jobJ-0413') and then an id-shaped token. Every such token in job.log must be
# the start line's id. The next word job is looked for right after the last one, not after its token, so
# every 'job' is judged, also one inside a token.
JOB_WORD = re.compile(rb"(?i)job")
ID_FIRST = re.compile(rb"[A-Za-z0-9]")
ID_HEAD = re.compile(rb"[A-Za-z0-9][A-Za-z0-9-]{0,32}")  # one byte longer than any start id
ID_TOKEN = re.compile(rb"[A-Za-z0-9][A-Za-z0-9-]*")


def other_job(line, sid):
    """The first id-shaped token after a word job in `line` that is not `sid`, or None. Linear in the line:
    each word job reads at most 33 bytes of its token (a token that long is not a start id), the bytes
    between a word job and its token hold no letter, so no later word job starts inside them, and the
    whole token is read only once, for the refusal."""
    pos = 0
    while (w := JOB_WORD.search(line, pos)) and (k := ID_FIRST.search(line, w.end())):
        head = ID_HEAD.match(line, k.start()).group(0)
        if head != sid:
            return ID_TOKEN.match(line, k.start()).group(0)
        pos = w.end()
    return None


def whole_line(rx, line):
    return rx.fullmatch(line)


def job_and_reason(log):
    """(job id, None) if job.log names exactly one job, else (None, the reason, naming the line).

    The first line that mentions a job must be its start line in the exact form, the last such line its
    end line in the exact form with the same id, and no other line may mention a job at all. Then every place
    in any line where the word job is followed by an id-shaped token must carry that same id: a line naming
    another job is refused, even in an honest log (this fails closed). The hand-over
    document's job= must equal this id, so a document naming a different job than its job.log is refused
    (the id is not taken from the document itself, which proves nothing)."""
    mentions = [(i + 1, line) for i, line in enumerate(log.split(b"\n")) if mentions_a_job(line)]
    if not mentions:
        return None, "no line names a job start"
    (first_no, first), (last_no, last) = mentions[0], mentions[-1]
    start = whole_line(JOB_START, first)
    if not start:
        return None, (f"line {first_no}, the first line that mentions a job, is not a start line in the "
                      f"exact form '<ms> job <id> start: <text>'")
    end = whole_line(JOB_END, last) if last_no != first_no else None
    if not end:
        return None, (f"line {last_no}, the last line that mentions a job, is not an end line in the "
                      f"exact form '<ms> job <id> end'")
    if end.group(1) != start.group(1):
        return None, f"line {last_no} ends a different job than line {first_no} starts"
    if len(mentions) > 2:
        return None, (f"line {mentions[1][0]} mentions a job start or end between the job's start line and "
                      f"its end line")
    for no, line in enumerate(log.split(b"\n"), 1):
        other = other_job(line, start.group(1))
        if other is not None:
            return None, (f"line {no} names job {other.decode()}, another job than the one its start line "
                          f"{first_no} and end line {last_no} name")
    return start.group(1).decode(), None


def job_in_log(log):
    """The job id job.log names from its start to its end, or None (job_and_reason gives the reason)."""
    return job_and_reason(log)[0]


# A chain binding's two values: what tet-cli is given in its environment, so printable ASCII only (no NUL, no
# control or surrogate character that the environment could not hold or that would print as something else).
CHAIN_VALUE = re.compile(r"[\x20-\x7e]{1,256}")


def chain_of(pkg, side):
    """The chain binding of one side's log, as nb.chain_env reads it, or Fail naming what is wrong: the log
    folder missing, or its chain.json missing, not JSON, naming a key twice, or chain_id or genesis_hash not
    a string of printable characters. Judged here, by type, before anything else uses them, so a refusal
    names chain.json and not the first file that would have used them."""
    d = os.path.join(pkg, side)
    if not os.path.lexists(d):
        raise Fail(f"{side}: the folder is missing")
    if os.path.islink(d) or not os.path.isdir(d):
        raise Fail(f"{side}: is not a folder")
    bad = (f"{side}: chain.json is not a chain binding: a plain file of JSON naming chain_id and "
           f"genesis_hash, as notebook.py init writes it")
    try:
        c = json.loads(nb.read_file(os.path.join(d, "chain.json")), object_pairs_hook=no_duplicate_keys)
    except FileNotFoundError:
        raise Fail(f"{side}: chain.json is missing") from None
    except DuplicateKey:
        raise Fail(f"{side}: chain.json names a key twice, so which chain it names cannot be told; refused") from None
    except (OSError, nb.Unreadable, ValueError, RecursionError):
        raise Fail(bad) from None
    if not isinstance(c, dict) or "chain_id" not in c or "genesis_hash" not in c:
        raise Fail(bad)
    extra = sorted(set(c) - {"chain_id", "genesis_hash"})
    if extra:
        raise Fail(f"{side}: chain.json holds the field {extra[0]!r} besides chain_id and genesis_hash; a field the "
                   f"check does not read is refused")
    for k in ("chain_id", "genesis_hash"):
        if not isinstance(c[k], str) or not CHAIN_VALUE.fullmatch(c[k]):
            raise Fail(f"{side}: chain.json: {k} is not a string of 1 to 256 printable ASCII characters; refused")
    if nb.read_file(os.path.join(d, "chain.json")) != (json.dumps(c) + "\n").encode():
        raise Fail(f"{side}: chain.json is not byte for byte in the form notebook.py init writes it "
                   f"({{\"chain_id\": ..., \"genesis_hash\": ...}} on one line, then a newline); one form only, "
                   f"so one changed byte is refused")
    env = nb.chain_env(d)
    if env != {"TET_CHAIN_ID": c["chain_id"], "TET_GENESIS_HASH": c["genesis_hash"]}:
        raise Fail(f"{side}: chain.json changed while being read; refused")
    return env


def envelope_problem(pkg, side):
    """The refusal for an envelope (records/N.json.sig.json) in a side's log whose signatures member is not a
    list of signature objects, or None. Judged by type before the notebook reads the envelope, so the refusal
    names the envelope. An envelope that is missing, not JSON or not an object is left to the notebook's
    check, which names it."""
    rec_dir = os.path.join(pkg, side, "records")
    try:
        names = sorted(n for n in os.listdir(rec_dir) if re.fullmatch(r"[0-9]+\.json", n))
    except OSError:
        return None
    for name in names:
        where = f"{side}/records/{name}.sig.json"
        try:
            env = json.loads(nb.read_file(os.path.join(rec_dir, name + ".sig.json")))
        except (OSError, nb.Unreadable, ValueError):
            continue
        except RecursionError:
            continue  # the notebook's reader raises it again, and the refusal names the envelope (unreadable)
        if not isinstance(env, dict) or "signatures" not in env:
            continue
        sigs = env["signatures"]
        if not isinstance(sigs, list) or not all(isinstance(x, dict) for x in sigs):
            return f"{where}: its signatures member is not a list of signature objects; refused"
    return None


class DuplicateKey(ValueError):
    pass


def no_duplicate_keys(pairs):
    keys = [k for k, _ in pairs]
    if len(set(keys)) != len(keys):
        raise DuplicateKey()
    return dict(pairs)


ANCHOR_BYTES = (json.dumps(NOT_ANCHORED) + "\n").encode()  # what make writes: json.dump, then a newline


def anchor_line(pkg):
    raw = read(pkg, "anchor", "anchor.json", cap=4096)
    try:
        a = json.loads(raw, object_pairs_hook=no_duplicate_keys)
    except DuplicateKey:
        return None, "anchor: anchor.json names a key twice, so what it says cannot be told; refused"
    except ValueError:
        a = None
    if a != NOT_ANCHORED:
        return None, "anchor: this version reads no chain proof, so an anchor claim is refused"
    if raw != ANCHOR_BYTES:
        return None, ("anchor: anchor.json is not byte for byte what make writes "
                      f"({ANCHOR_BYTES.decode().strip()} and a newline); one form only, so one changed byte is refused")
    return ("CHAIN: not anchored. PLANNED (設計中), not built: a running local TET node and a signed "
            "TxV1::FileFee carrying the hand-over record's stamp, posted to POST /tx/submit and mined; "
            "no tet-cli command signs one yet (prep/design/CHAIN-ANCHOR-OPTIONS.md)"), None


JOB_ID = re.compile(r"[A-Za-z0-9-]{1,32}")
SHA256_HEX = re.compile(r"[0-9a-f]{64}")


def expect_problem(expect_job, expect_log_sha256):
    """The refusal for an --expect-job that is not a job id or an --expect-log-sha256 that is not 64 hex
    digits, or None. Judged before the package is read: a mistyped expectation never compares as a match."""
    if expect_job is not None and not JOB_ID.fullmatch(expect_job):
        return f"--expect-job {expect_job}: not a job id (1 to 32 letters, digits or hyphens)"
    if expect_log_sha256 is not None and not SHA256_HEX.fullmatch(expect_log_sha256.lower()):
        return f"--expect-log-sha256 {expect_log_sha256}: not a SHA-256 (64 hex digits)"
    return None


def check(pkg, robot_pin=None, customer_pin=None, expect_job=None, expect_log_sha256=None, facts=None):
    """(problems, chain line). `robot_pin` and `customer_pin` are paths to pin files outside the package;
    without both the check refuses. `expect_job` and `expect_log_sha256`, if given, are what the reader
    agreed: a package naming another job or another job.log is INVALID, the mismatch named. On VALID,
    `facts` (a dict, if given) is filled with what the package was checked FOR: the job, job.log's SHA-256,
    the log root, the chunk count and both pins' key ids (FACTS), so the report names them. Problems are in order: pins, job.log, record caps, both chain bindings,
    envelopes' types, permits, robot log, its records' form and what it holds, the customer's records' form,
    chunks and their times, hand-over, anchor. Any exception raised while a handed-over file is read or checked ends in a refusal
    that names the file, never a traceback (unreadable)."""
    os.environ["TET_CLI"] = tetcli_path.tet_cli()  # twoparty.py reads it
    bad_expect = expect_problem(expect_job, expect_log_sha256)
    if bad_expect:
        return [bad_expect], None
    step = "pins"
    try:
        with each_log_verified_once(), files_held():
            package_entries(pkg)
            alone = operator_only(pkg)
            robot_pin, customer_pin = outside_pins(pkg, robot_pin, customer_pin)
            step = "job.log"
            log = read(pkg, "job.log")
            too_long = log_text_problem(log) or long_line(log)  # before any other pattern reads a line of job.log
            if too_long:
                return [too_long], None
            too_many = too_many_records(pkg, "robot-log") or too_many_records(pkg, "customer-log")
            if too_many:  # before any record is verified
                return [too_many], None
            step = "robot-log"
            cenv = chain_of(pkg, "robot-log")
            sides = ("robot-log",) if alone else ("robot-log", "customer-log")
            step = "customer-log"
            if not alone and chain_of(pkg, "customer-log") != cenv:
                return ["package: the two logs are signed for different chains"], None
            bad_envelope = next(filter(None, (envelope_problem(pkg, x) for x in sides)), None)
            if bad_envelope:
                return [bad_envelope], None
            permits = next(filter(None, [log_files_problem(pkg, x) for x in sides] +
                                  [permits_problem(pkg, x) for x in sides]), None)
            if permits:
                return [permits], None
            step = "robot-log"
            lp, _, _, bodies = nb.check_chain(os.path.join(pkg, "robot-log"), tetcli_path.tet_cli(), robot_pin)
            if lp:
                return [f"robot log: {'record ' + str(s) if s is not None else 'log'}: {why}" for s, why in lp], None
            holds = (exact_files_problem(pkg, "robot-log") or record_shape_problem("robot-log", bodies) or
                     log_holds_problem(bodies, alone))
            if holds:
                return [holds], None
            if not alone:
                # The customer's log, verified here only to read its record's form: the two-party check below
                # reuses this result (each_log_verified_once), and names any problem the verify found.
                cp, _, _, cbodies = nb.check_chain(os.path.join(pkg, "customer-log"), tetcli_path.tet_cli(), customer_pin)
                shape = None if cp else (exact_files_problem(pkg, "customer-log") or
                                         record_shape_problem("customer-log", cbodies))
                if shape:
                    return [shape], None
            problems, lines = chunk_problems(log, bodies)
            if problems:
                return problems, None
            step = "job.log" if alone else "handover"
            if alone:  # no document names the job here, so job.log's own job rules are the check's
                log_job, why = job_and_reason(log)
                problems = [] if log_job else [f"job.log does not name one job from its start to its end: {why}"]
            else:
                problems = handover_problems(pkg, log, lines, robot_pin, customer_pin, cenv, bodies)
            if problems:
                return problems, None
            step = "anchor/anchor.json"
            chain, why = anchor_line(pkg)
            if why:
                return [why], None
            found = {"job": job_in_log(log), "log_sha256": sha(log), "log_root": log_root(lines),
                     "chunks": len(lines), "robot_pin": robot_pin, "customer_pin": customer_pin, "alone": alone}
            mismatch = []
            if expect_job is not None and expect_job != found["job"]:
                mismatch.append(f"expected job {expect_job} (--expect-job), but this package is job {found['job']}")
            if expect_log_sha256 is not None and expect_log_sha256.lower() != found["log_sha256"]:
                mismatch.append(f"expected job.log SHA-256 {expect_log_sha256.lower()} (--expect-log-sha256), but "
                                f"this package's job.log has SHA-256 {found['log_sha256']}")
            if mismatch:
                return mismatch, None
            if facts is not None:
                facts.update(found, expected=[k for k, v in (("job", expect_job), ("log_sha256", expect_log_sha256))
                                              if v is not None])
            return [], chain
    except (Fail, nb.Fail, tp.Refused) as e:
        return [str(e)], None
    except Exception as e:  # noqa: BLE001 - fail closed on any crash in a reading tool, with a report
        return [unreadable(pkg, step, e)], None
    finally:
        HELD.clear()


SHOWS = [
    "that the robot's pinned key signed every chunk of job.log (both halves, Ed25519 and ML-DSA-44), "
    "in order, with no byte changed, added or left out",
    "that both pinned keys signed one hand-over record, and that its agreed hash opens to a document "
    "naming the job, the job.log SHA-256, the log root and the chunk count printed under FOR",
    "with --expect-job or --expect-log-sha256: that the package names that job, or that job.log; a package naming "
    "another is INVALID, with the mismatch named",
    "that job.log is lines of UTF-8 text, each ending at a newline (LF) and holding no CR, no other line "
    "separator, control or format character (TAB aside), so the lines a reader sees are the lines that were "
    "signed; make refuses to sign any other log, and refuses a log the check would refuse for its form",
    "that the summary both sides signed names the same job as job.log and document.txt",
    "that each side's log holds the hand-over at the place the record names, and nothing else: the robot's log "
    "holds the chunks of job.log, in order, then the hand-over; the customer's log holds the hand-over alone; and "
    "every record holds only the fields make writes, so no signed field goes unread",
    "that the times the robot signed on each chunk (t0, t1) agree with the times written on the job.log lines it "
    "covers, and that the chunks' times neither overlap nor run backwards",
]
DOES_NOT_SHOW = [
    "that the job physically happened, or that any line of job.log is true: only that these bytes were signed",
    "when anything happened: a log line's time and a chunk's t0 and t1 are the robot's own clock readings, and "
    "each notebook record's clock_utc is what the signing machine wrote; the check shows that these statements "
    "agree with each other where it compares them (README, What the check compares), not that any time is true",
    "anything in a file the check does not read: only the files listed in the README are checked; extra files "
    "are not judged (a symbolic link or a file with a second name anywhere in the package is refused)",
    "that this is the job you agreed, unless you gave --expect-job and --expect-log-sha256: without them, "
    "compare the job and the job.log SHA-256 printed under FOR with your own record; a package of another job "
    "signed by the same two keys also checks VALID",
    "that this is the only hand-over of the job: the same two keys can sign another, different hand-over of "
    "the same job, and it would check VALID too; each package's customer log is made fresh, so it never shows "
    "how many hand-overs the customer's key signed",
    "that two packages of one job are the same bytes: every make draws a new random value and signs again, so "
    "two makes of one job.log with the same keys differ in most files (job.log and document.txt do not)",
    "the layout of the signature files (handover/sig.a.json, sig.b.json and each records/N.json.sig.json): "
    "what each signs is checked byte for byte, but their JSON spacing is not compared",
    "the chain: NOTHING is anchored in this version. The chain anchor is PLANNED (設計中), not built. "
    "It will need a running local TET node and a signed TxV1::FileFee carrying the hand-over record's "
    "stamp, posted to POST /tx/submit and mined; no tet-cli command signs one yet. It will be a local "
    "test chain, never a public one: no public TET node runs today",
    "that two parties took part: here one person made and held both sides' keys, the robot's and the "
    "customer's, on one machine",
    "that any of it is real: the job, the company and the customer are made up; there is no real customer",
    "who holds either key, or that the 'customer' is a different organisation from the robot's operator",
    "that the robot's operator did not sign a second, different log with the same key",
    "anything about a line that names a job with neither the words job and start or end (in any case and "
    "spacing) nor the word job followed by an id on the same line: a look-alike letter from another alphabet "
    "('jоb J-0412' with a Cyrillic о), a word split by another character ('j-ob J-0412') or over two lines "
    "('job' / 'J-0412 start'), another noun ('task J-0412'), an id with no word "
    "job right before it ('switched to J-0413'), or begin or finish where no "
    "'job <id>' is written ('J-0412 begin') is not seen, so neither job rule judges it",
    "that every honest log checks VALID: wherever the word job is followed by an id, it must "
    "be the start line's id, so an honest log that names a second job, the job site, or 'jobs', is refused too",
    f"that every honest log checks VALID, also a long one: a line of job.log over {MAX_LINE} bytes, a robot log "
    f"holding more than {MAX_ROBOT_RECORDS} records, or a customer log holding more than {MAX_CUSTOMER_RECORDS}, "
    f"is refused before it is read further, also when it is honest",
    f"how long a check takes on another machine: with both record caps full and every reading citing a permit, "
    f"the slowest whole check measured took {WORST_CASE_S} s on the machine this was built on (README, Limits)",
    f"anything about a package of more than {MAX_ENTRIES} files and folders, or one holding a folder the check "
    f"cannot list: it is refused before anything in it is read, also when it is honest",
    "that the pins handed to the check are the right ones: it takes each side's pin from the file it is given, "
    "outside the package, and trusts that file; here one person made both pin files and handed them over",
    "who can read the key files: these are test keys, each in its own file of mode 0600 on one machine; "
    "make checks each file before reading it and writes no copy of either phrase, but anyone who can read a "
    "key file can sign as that side",
    "that this is a format: it is a sketch",
]

NOT_NEVER = ("a two-sided package cut down to its chunks (its customer-log, handover and customer.pin removed, and"
             " the hand-over record and its chain.txt line taken off the robot log) checks VALID as signed by the operator"
             " only")

# For a package signed by the operator only (make without --customer-key): what of SHOWS holds, and what
# of DOES_NOT_SHOW, each picked by position, with the lines that say what such a package is.
SHOWS_ALONE = [SHOWS[0],
               "that the robot's log holds the chunks of job.log, in order, and nothing else (no hand-over), and that "
               "job.log names one job from its start to its end",
               SHOWS[2], SHOWS[3], SHOWS[6]]
DOES_NOT_SHOW_ALONE = [
    "that anyone but the operator signed: this package is signed by the robot's key only and holds no hand-over; "
    "the customer's key enters when the customer countersigns a record of job.log, and this check does not read "
    "that countersign",
    "that this is the job you agreed, unless you gave --expect-job and --expect-log-sha256: without them, "
    "compare the job and the job.log SHA-256 printed under FOR with your own record; a package of another job "
    "signed by the same robot key also checks VALID",
    "who holds the robot's key: compare its key ids with ones you got another way",
    "that the site never countersigned: " + NOT_NEVER,
] + [DOES_NOT_SHOW[i] for i in (0, 1, 2, 7, 9, 11, 12, 13, 16)] + [
    "that the pin handed to the check is the right one: it takes the robot's pin from the file given with "
    "--robot-pin, outside the package, and trusts that file; here one person made that pin file and handed it over",
    DOES_NOT_SHOW[19]]
ALONE_VERDICT = "VALID: signed by the operator only (the robot's key, from --robot-pin); no countersign in this package"
# Printed under ALONE_VERDICT: make signs the chunks the same with or without a countersign, so no byte left in
# a cut-down package can show that one was made.
ALONE_NOT_NEVER = ("no countersign in this package does not mean the site never countersigned: "
                   + NOT_NEVER)


ESCAPED = ("Zl", "Zp")  # line and paragraph separators; every C category is escaped as well


def shown(s, stream=None):
    """`s` as it can be printed on `stream` (stdout) as ONE line: every control (the newline included), format,
    surrogate or unassigned character and the line and paragraph separators (U+2028, U+2029) escaped (\\n,
    \\x1b, \\ud800, \\u2028), so text quoted from a package can never print a line of its own, and every
    character the stream's encoding cannot write escaped too, so printing never raises (PYTHONIOENCODING=ascii
    writes the report's Japanese words as \\u...)."""
    enc = getattr(stream or sys.stdout, "encoding", None) or "utf-8"
    s = "".join(c.encode("unicode_escape").decode("ascii") if unicodedata.category(c) in ESCAPED or
                unicodedata.category(c)[0] == "C" else c for c in s)
    return s.encode(enc, "backslashreplace").decode(enc)


def facts_lines(facts):
    """What a VALID was checked FOR, one line each: the job, job.log's SHA-256, the log root, the chunk count
    and both pins' key ids; and whether the job and job.log were compared with what the reader gave."""
    said = facts.get("expected", [])
    lines = ["FOR: this package names the following; compare them with what you agreed:",
             f"  job: {facts['job']}" + ("  (matches --expect-job)" if "job" in said else ""),
             f"  job.log SHA-256: {facts['log_sha256']}" + ("  (matches --expect-log-sha256)" if "log_sha256" in said else ""),
             f"  log root: {facts['log_root']}",
             f"  chunks: {facts['chunks']}",
             f"  robot key (from --robot-pin): {facts['robot_pin'][0]} {facts['robot_pin'][1]}",
             f"  customer key (from --customer-pin): {facts['customer_pin'][0]} {facts['customer_pin'][1]}"
             if facts["customer_pin"] else "  customer key: none; this package is signed by the operator only"]
    if len(said) < 2:
        lines.append("  not compared by the check: " + " and ".join(
            w for k, w in (("job", "the job (give --expect-job)"), ("log_sha256", "job.log (give --expect-log-sha256)"))
            if k not in said) + "; a package of another job signed by the same "
            + ("two keys" if facts["customer_pin"] else "robot key") + " also checks VALID")
    return lines


def report(problems, chain, facts=None, alone=False):
    """Prints the verdict, the reasons, the chain line, what a VALID was checked for, and both lists; every line
    through shown(): a reason may quote bytes from the package, and the lists hold words the stream's encoding
    may not have. `alone`: the package holds no customer side, and the verdict and lists say so."""
    verdict = "INVALID" if problems else ALONE_VERDICT if alone else "VALID"
    lines = [verdict] + (["  " + ALONE_NOT_NEVER] if alone and not problems else [])
    lines += ["  " + p for p in problems] + ([chain] if chain else [])
    lines += facts_lines(facts) if facts and not problems else []
    lines += ["What a VALID would show (this package is INVALID, so it shows none of it):" if problems else
              "What this shows:"] + ["  - " + s for s in (SHOWS_ALONE if alone else SHOWS)]
    lines += ["What this does NOT show:"] + ["  - " + s for s in (DOES_NOT_SHOW_ALONE if alone else DOES_NOT_SHOW)]
    for line in lines:
        print(shown(line))


EXPECT_FLAGS = ("--expect-job", "--expect-log-sha256")
OPTIONS = {"make": ("--robot-dir", "--customer-key"), "check": PIN_FLAGS + EXPECT_FLAGS}


def parse(argv):
    """(command, package, {option: value}) or None. Each option at most once, each with a value."""
    if len(argv) < 2 or argv[0] not in OPTIONS or argv[1].startswith("--"):
        return None
    opts, rest = {}, argv[2:]
    while rest:
        if len(rest) < 2 or rest[0] not in OPTIONS[argv[0]] or rest[0] in opts:
            return None
        opts[rest[0]], rest = rest[1], rest[2:]
    return argv[0], argv[1], opts


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    parsed = parse(argv)
    if parsed is None:
        for line in __doc__.split("\n\n")[1].split("\n"):
            print(shown(line, sys.stderr), file=sys.stderr)
        return 2
    cmd, pkg, opts = parsed
    try:
        if cmd == "make":
            if "--robot-dir" not in opts:
                raise Fail("no --robot-dir given; make signs with the keys in their files")
            n = make(pkg, opts["--robot-dir"], opts.get("--customer-key"))
            with open(os.path.join(pkg, "job.log"), "rb") as f:
                log_sha = sha(f.read())
            if "--customer-key" not in opts:
                print(shown(f"made {pkg}: {n} chunks signed by the robot's key only, no hand-over, not anchored"))
                print(shown(f"  job: {JOB}; job.log SHA-256: {log_sha}"))
                print(shown("  the customer's key enters when the customer countersigns a record of job.log; "
                            f"check this package with --robot-pin alone, --expect-job {JOB} --expect-log-sha256 {log_sha}"))
                return 0
            print(shown(f"made {pkg}: {n} chunks signed, hand-over signed by both sides, not anchored"))
            print(shown(f"  job: {JOB}; job.log SHA-256: {log_sha}"))
            print(shown(f"  give these two to the customer with the package; they check it with "
                        f"--expect-job {JOB} --expect-log-sha256 {log_sha}"))
            return 0
    except (Fail, nb.Fail, tp.Refused) as e:
        print(shown(f"make: {e}", sys.stderr), file=sys.stderr)
        return 1
    facts = {}
    problems, chain = check(pkg, opts.get("--robot-pin"), opts.get("--customer-pin"),
                            opts.get("--expect-job"), opts.get("--expect-log-sha256"), facts)
    # the verdict names what the check found; an INVALID's lists follow what the folder holds now
    report(problems, chain, facts, facts["alone"] if facts else os.path.isdir(pkg) and operator_only(pkg))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
