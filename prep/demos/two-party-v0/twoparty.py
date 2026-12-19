#!/usr/bin/env python3
"""Simulation, design sketch: not a format. One record two parties both sign, kept in both notebooks (v0.2).

A throwaway prototype for the design paper two-party-record-v0. Two machine notebooks
(tools/machine-notebook/notebook.py), each with its own key, agree on something (named here by a
SHA-256 and a short summary), sign the SAME bytes with tet-cli agent sign (Ed25519 and ML-DSA-44),
and each appends the record to its own notebook at the log position written into those bytes. A third
party holding the record, both signatures, both pins and (optionally) both exports checks it with no
key.

The pre-image is netstrings (<decimal length>:<bytes>,), in this fixed order:

    tag            tet-demo/two-party-record/v0.1
    a.ed, a.ml     party a's pin: both key ids (a is the party whose Ed25519 key id sorts lower;
                   the two parties name two different Ed25519 keys and two different ML-DSA-44 keys)
    a.seq, a.prev  the notebook record number a will write it at, and the hash of a's record before it
    b.ed, b.ml, b.seq, b.prev
    agreed         agreed_of(document, random value): SHA-256 over netstrings of AGREED_TAG, a fresh
                   32-byte random value and the document. The value is kept beside the document, not
                   in the record, so a guessable document cannot be found by hashing guesses
    summary        a short plain summary: printable ASCII (U+0020 to U+007E), at most 200 bytes, single
                   spaces, none leading or trailing
    permit.party   "", "a" or "b": whose notebook holds a cited one-time permit
    permit.id      "" or the permit id (32 hex); that party's notebook record cites it

No time, no place and no name is in the record. The record shows order inside each log, never a date.

v0.2, the signer's side (the record bytes are unchanged from v0.1):
- sign() reserves the position it signs at, in the notebook folder, for that one record. Until the
  record is appended or an abort entry is written, this sketch's sign() and append() refuse any other
  record at that position. An ordinary notebook entry or a copied folder is not stopped by it.
- sign() refuses a record whose summary, or whose permit (none, or which side holds it and its id), is
  not the one this side was given.
- append() checks after writing that the entry landed at the position the record names.

v0.3, the checker's side (the record bytes and every signature are unchanged):
- every file handed to the check is read through read_input(): lstat first, so a symlink, FIFO, device,
  socket or folder is refused by name before any open; then a stated size bound, strict UTF-8 and JSON
  (no duplicate key, no NaN, nesting at most MAX_DEPTH), and the exact types each kind of file needs;
- an export is read whole through read_input() into a private copy, within stated bounds (MAX_ENTRIES
  entries, MAX_CITATIONS permit citations, MAX_PERMITS permits), under the chain the record is checked
  under, and only that copy is walked by notebook.check_chain;
- the summary rule is printable ASCII, the same on every Python and every Unicode version;
- the verdict says what was done: "not checked" only when a check did not run, a RECORD line when the
  bytes are not a v0 record.
"""

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
NOTEBOOK_DIR = os.path.normpath(os.path.join(HERE, "..", "..", "..", "tools", "machine-notebook"))
NOTEBOOK = os.path.join(NOTEBOOK_DIR, "notebook.py")
sys.path.insert(0, NOTEBOOK_DIR)
import notebook as nb  # noqa: E402
sys.path.insert(0, os.path.dirname(HERE))  # prep/demos
import tetcli_path  # noqa: E402  (the one place the tet-cli path is made absolute; reads the start folder at import)

TAG = b"tet-demo/two-party-record/v0.1"
AGREED_TAG = b"tet-demo/two-party-agreed/v0.1"
RANDOM_LEN = 32
PAYLOAD_TYPE = "application/vnd.tet.demo-two-party-v0.1"
UNIT = "two-party-v0.1"
FIELDS = ("a.ed", "a.ml", "a.seq", "a.prev", "b.ed", "b.ml", "b.seq", "b.prev",
          "agreed", "summary", "permit.party", "permit.id")
MAX_FIELD = 1024
MAX_SUMMARY = 200
# Bounds of the check. Every file handed over is read through read_input() within one of these; an export
# within the counts below. When a bound is hit the problem line names it.
MAX_RECORD = 4096        # the longest v0 record is under 1.2 kB
MAX_ENVELOPE = 64 << 10  # an envelope is about 6.4 kB
MAX_PIN = 256
MAX_CHAIN_JSON = 4096
MAX_TEXT = 16 << 10      # WHAT.txt
MAX_ENTRY = 64 << 10     # one notebook entry or permit in an export
MAX_DEPTH = 16           # JSON nesting
MAX_INT_DIGITS = 4300    # digits of one JSON integer: Python 3.11 and later refuse more, 3.9 reads them
# Entries in one export: one tet-cli run each. An export holds the whole notebook, so this admits the
# operator kit's longest honest robot log (its cap, 54 records); a bound here must not refuse what the kit makes.
MAX_ENTRIES = 54
MAX_CITATIONS = 4        # entries citing a permit in one export: one more tet-cli run each
MAX_PERMITS = 4          # permit files in one export
MAX_CHAIN_LINES = MAX_ENTRIES  # chain.txt: one line per entry of the notebook
MAX_NAMES = 3 * MAX_ENTRIES + 2 * MAX_PERMITS + 8  # names listed in one export folder before giving up
HEX64 = re.compile(r"[0-9a-f]{64}")
ED_RE = re.compile(r"tet-ed25519:[0-9a-f]{64}")
ML_RE = re.compile(r"tet-mldsa44:[0-9a-f]{64}")
SEQ_RE = re.compile(r"[1-9][0-9]{0,17}")
PID_RE = re.compile(r"[0-9a-f]{32}")


class Refused(Exception):
    pass


class ChainForm(Refused):
    """A chain.json whose genesis hash is not in the one form this check reads."""


class LogConflict(str):
    """A problem found in a party's export, not in the signatures: what the export holds differs from
    what the record promised. It says nothing about who caused it (a side can be framed)."""


class RecordRefusal(str):
    """record.bin is not a v0 record. The signatures over its bytes are still checked; the logs are not."""


class PinMismatch(str):
    """The record does not name the pins given: no party to check a signature or a log against."""


class NotChecked(str):
    """An input the checks need (record.bin, a pin, the chain) could not be read: nothing was checked."""


class ExportNotRead(str):
    """A party's export whose chain.json is not in the one form this check reads: nothing in it was walked,
    so it shows neither a conflict nor that the log is as promised."""


class Unread(str):
    """A signature file that could not be read, and why; check() reports it as that party's signature."""


# ── reading what is handed over ───────────────────────────────────────────────────────────────


def printable(s):
    """s with every character outside printable ASCII, and the backslash, written as an escape: every
    line the check prints goes through this, whatever file its text came from."""
    out = []
    for c in str(s):
        o = ord(c)
        if c == "\\":
            out.append("\\\\")
        elif 0x20 <= o <= 0x7E:
            out.append(c)
        elif o <= 0xFF:
            out.append(f"\\x{o:02x}")
        elif o <= 0xFFFF:
            out.append(f"\\u{o:04x}")
        else:
            out.append(f"\\U{o:08x}")
    return "".join(out)


def json_depth_problem(text):
    """Why text nests deeper than MAX_DEPTH, or None. A scan, not a parse: no Python's json recursion
    limit is reached whatever the input (the stock macOS python3 stops with RecursionError)."""
    depth, in_str, esc = 0, False, False
    for c in text:
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c in "[{":
            depth += 1
            if depth > MAX_DEPTH:
                return f"nests deeper than {MAX_DEPTH} levels, the bound of this check"
        elif c in "]}":
            depth -= 1
    return None


def strict_json(b, shown):
    """The JSON value in bytes b, or Refused naming `shown`: UTF-8 only, nesting at most MAX_DEPTH, no key
    twice in one object, no NaN or Infinity."""
    try:
        text = b.decode("utf-8")
    except UnicodeDecodeError:
        raise Refused(f"{shown}: is not UTF-8")
    why = json_depth_problem(text)
    if why:
        raise Refused(f"{shown}: {why}")

    def pairs(kv):
        d = {}
        for k, v in kv:
            if k in d:
                raise ValueError(f"the key {k!r} is in one object twice")
            d[k] = v
        return d

    def constant(c):
        raise ValueError(f"{c} is not a JSON number")

    def integer(s):
        # Python 3.11 and later refuse an integer of more than 4300 digits (notebook.py verify among them)
        # and 3.9 reads it, so a longer one is refused here, on every Python. A fraction or an exponent is
        # read the same way by every Python, and the file's own bound limits its length. The digits are
        # read 600 at a time, under the lowest limit a Python can be set to (640), so no setting of the
        # checking machine (PYTHONINTMAXSTRDIGITS, -X int_max_str_digits) changes the verdict.
        digits = s.lstrip("-")
        if len(digits) > MAX_INT_DIGITS:
            raise ValueError(f"an integer of more than {MAX_INT_DIGITS} digits")
        v = 0
        for i in range(0, len(digits), 600):
            part = digits[i:i + 600]
            v = v * 10 ** len(part) + int(part)
        return -v if s.startswith("-") else v

    try:
        return json.loads(text, object_pairs_hook=pairs, parse_constant=constant,
                          parse_int=integer)
    except RecursionError:
        raise Refused(f"{shown}: nests too deep to read")
    except ValueError as e:
        raise Refused(f"{shown}: is not JSON ({str(e)[:80]})")


def is_type(v, t):
    """Exact JSON types: true is not 1, 2.0 is not 2."""
    return type(v) is t


def envelope_problem(obj):
    if not isinstance(obj, dict):
        return "is not a JSON object"
    for k in ("payload", "payloadType"):
        if not is_type(obj.get(k), str):
            return f'"{k}" is not a string'
    sigs = obj.get("signatures")
    if not is_type(sigs, list) or not sigs:
        return '"signatures" is not a list of signatures'
    for s in sigs:
        if not is_type(s, dict) or not is_type(s.get("keyid"), str) or not is_type(s.get("sig"), str):
            return '"signatures" holds an item that is not {"keyid": string, "sig": string}'
    return None


def parse_envelope(b, shown):
    why = envelope_problem(strict_json(b, shown))
    if why:
        raise Refused(f"{shown}: {why}")
    return b


def parse_pin(b, shown):
    # A pin copied through Windows or e-mail: a BOM, CRLF line ends, spaces at line ends and blank lines at the end are taken.
    t = b.removeprefix(b"\xef\xbb\xbf").decode("ascii", "replace").rstrip()
    m = nb.PIN_RE.fullmatch("\n".join(ln.rstrip(" \t\r") for ln in t.split("\n")))
    if not m:
        raise Refused(f"{shown}: is not a pin file: two lines, tet-ed25519:<64 hex> and tet-mldsa44:<64 hex>")
    return m.group(1), m.group(2)


def genesis_form_problem(g):
    """Why g, a genesis hash as it came in from a chain or another tool, is not 64 lowercase hex digits
    after one leading "0x" is taken off, naming the form it has; None when it is. Nothing else is taken
    off or changed: capitals, "0X", a second "0x" or spaces are refused here, never fixed up later."""
    if not is_type(g, str):
        return "is not a string"
    h = g[2:] if g.startswith("0x") else g
    if HEX64.fullmatch(h):
        return None
    if g != h and h[:2] in ("0x", "0X"):
        return "starts with 0x twice; one 0x is taken off, no more"
    if h[:2] == "0X":
        return "starts with 0X, not 0x"
    if len(h) != 64:
        return f"is {len(h)} characters long after the 0x is taken off, not 64" if g != h else f"is {len(g)} characters long, not 64"
    if re.fullmatch(r"[0-9a-fA-F]{64}", h):
        return "is written with capital letters"
    return "holds a character that is not a hex digit"


GENESIS_RULE = "this check reads 64 lowercase hex digits, with or without one leading 0x"


def genesis_in(g):
    """The one form a genesis hash has inside this check: 64 lowercase hex digits, no 0x. Call only
    after genesis_form_problem(g) is None. This is the one place a 0x is taken off."""
    return g[2:] if g.startswith("0x") else g


def tet_cli_chain(chain_id, genesis):
    """The environment tet-cli signs and verifies under. tet-core binds the genesis hash into every
    signed pre-image as the string it derives, "0x" + 64 lowercase hex (genesis.rs genesis_hash_for), so
    that is the string given to tet-cli whatever form the hash came in."""
    return {"TET_CHAIN_ID": chain_id, "TET_GENESIS_HASH": "0x" + genesis}


def parse_chain(b, shown):
    c = strict_json(b, shown)
    if not isinstance(c, dict) or set(c) != {"chain_id", "genesis_hash"}:
        raise Refused(f'{shown}: is not a chain.json: an object with "chain_id" and "genesis_hash" only')
    if not is_type(c["chain_id"], str) or not re.fullmatch(r"[\x21-\x7e]{1,128}", c["chain_id"]):
        raise Refused(f'{shown}: "chain_id" is not 1 to 128 printable ASCII characters')
    why = genesis_form_problem(c["genesis_hash"])
    if why:
        raise ChainForm(f'{shown}: "genesis_hash" {why}; {GENESIS_RULE}')
    return tet_cli_chain(c["chain_id"], genesis_in(c["genesis_hash"]))


def notebook_chain(d):
    """The chain a notebook names, read through the one entry (read_input, parse_chain): its genesis hash
    with or without one leading 0x, anything else refused by name. For a caller that signs with this
    environment itself, never through notebook.py."""
    shown = os.path.join(os.path.basename(os.path.normpath(d)), "chain.json")
    return parse_chain(read_input(os.path.join(d, "chain.json"), shown, "record"), shown)


def notebook_signing_chain(d):
    """notebook_chain(d), for the calls where notebook.py signs (make, sign, append). notebook.py hands its
    chain.json to tet-cli as written, so a notebook whose genesis hash is not written "0x" + 64 lowercase
    hex signs its entries for a string tet-core does not derive; such a notebook is refused by name."""
    path = os.path.join(d, "chain.json")
    shown = os.path.join(os.path.basename(os.path.normpath(d)), "chain.json")
    b = read_input(path, shown, "record")
    env = parse_chain(b, shown)
    if json.loads(b)["genesis_hash"] != env["TET_GENESIS_HASH"]:
        raise Refused(f'{shown}: "genesis_hash" is not written 0x + 64 lowercase hex digits; notebook.py signs '
                      "with it as written, which is not the string tet-core binds; init the notebook with the "
                      "genesis hash as GET /chain gives it")
    return env


def parse_text(b, shown):
    try:
        return b.decode("utf-8")
    except UnicodeDecodeError:
        raise Refused(f"{shown}: is not UTF-8")


ENTRY_TYPES = (("v", int), ("kind", str), ("seq", int), ("prev", str))


def parse_entry(b, shown):
    """A notebook entry from an export: a JSON object whose fields have exactly the types notebook.py
    writes (v and seq integers, never true or 2.0), and a permit citation that is a string."""
    e = strict_json(b, shown)
    if not isinstance(e, dict):
        raise Refused(f"{shown}: is not a JSON object")
    for k, t in ENTRY_TYPES:
        if not is_type(e.get(k), t):
            raise Refused(f'{shown}: "{k}" is not {"an integer" if t is int else "a string"}')
    if "permit" in e and not is_type(e["permit"], str):
        raise Refused(f'{shown}: "permit" is not a string')
    return b


def parse_permit(b, shown):
    if not isinstance(strict_json(b, shown), dict):
        raise Refused(f"{shown}: is not a JSON object")
    return b


def parse_chain_txt(b, shown):
    if not re.fullmatch(rb"([0-9a-f]{64}\n)*", b):
        raise Refused(f"{shown}: is not lines of 64 hex")
    return b


# kind: (size bound in bytes, parser). The parser returns what the caller gets.
KINDS = {
    "record": (MAX_RECORD, lambda b, shown: b),
    "envelope": (MAX_ENVELOPE, parse_envelope),
    "pin": (MAX_PIN, parse_pin),
    "chain": (MAX_CHAIN_JSON, parse_chain),
    "text": (MAX_TEXT, parse_text),
    "entry": (MAX_ENTRY, parse_entry),
    "permit": (MAX_ENTRY, parse_permit),
    "chain.txt": (65 * MAX_CHAIN_LINES, parse_chain_txt),
}


def file_kind_name(mode):
    if stat.S_ISLNK(mode):
        return "a symlink"
    if stat.S_ISDIR(mode):
        return "a folder"
    if stat.S_ISFIFO(mode):
        return "a FIFO"
    if stat.S_ISSOCK(mode):
        return "a socket"
    if stat.S_ISCHR(mode) or stat.S_ISBLK(mode):
        return "a device"
    if stat.S_ISREG(mode):
        return "a file"
    return "not a regular file"


def read_input(path, shown, kind):
    """The one door for every file handed to the check: what the file holds, parsed as `kind`, or Refused
    with a reason that names the file as `shown` (never the path on this machine). lstat comes first: a
    symlink, FIFO, device, socket or folder is refused by name and never opened. Then the size bound of
    the kind, one read of at most that many bytes from a descriptor opened without following or blocking
    and checked to be the same file, and the kind's parser."""
    cap, parse = KINDS[kind]
    lines = f" ({MAX_CHAIN_LINES} lines of 64 hex)" if kind == "chain.txt" else ""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        raise Refused(f"{shown}: missing")
    except OSError as e:
        raise Refused(f"{shown}: cannot be looked at ({e.strerror})")
    if not stat.S_ISREG(st.st_mode):
        raise Refused(f"{shown}: is {file_kind_name(st.st_mode)}, not a file; not opened")
    if st.st_size > cap:
        raise Refused(f"{shown}: is {st.st_size} bytes, more than {cap}{lines}, the bound of this check")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as e:
        raise Refused(f"{shown}: cannot be opened ({e.strerror})")
    try:
        now = os.fstat(fd)
        if (now.st_dev, now.st_ino) != (st.st_dev, st.st_ino) or not stat.S_ISREG(now.st_mode):
            raise Refused(f"{shown}: changed while being read")
        b = os.read(fd, cap + 1)
    finally:
        os.close(fd)
    if len(b) > cap:
        raise Refused(f"{shown}: is more than {cap} bytes{lines}, the bound of this check")
    return parse(b, shown)


def list_names(path, shown, bound):
    """The names in folder `path`, at most `bound` of them, or Refused. A symlink is not followed."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        raise Refused(f"{shown}: missing")
    except OSError as e:
        raise Refused(f"{shown}: cannot be looked at ({e.strerror})")
    if not stat.S_ISDIR(st.st_mode):
        raise Refused(f"{shown}: is {file_kind_name(st.st_mode)}, not a folder; not opened")
    names = []
    try:
        with os.scandir(path) as it:
            for e in it:
                names.append(e.name)
                if len(names) > bound:
                    raise Refused(f"{shown}: holds more than {bound} names, the bound of this check")
    except OSError as e:
        raise Refused(f"{shown}: cannot be listed ({e.strerror})")
    return sorted(names)


MAX_FOLDER_NAMES = 512  # files and folders, at any depth, that the inside-the-folder test walks


def walk_bound(folder):
    """Refused for a folder holding more than MAX_FOLDER_NAMES files and folders (symlinks not followed)."""
    n = 0
    for _, dirs, files in os.walk(folder):
        n += len(dirs) + len(files)
        if n > MAX_FOLDER_NAMES:
            raise Refused(f"the folder: holds more than {MAX_FOLDER_NAMES} files and folders, the bound of this check")


def given_inside(path, folder, flag):
    """The one place test for a file given by `flag` (a pin or a chain kept outside `folder`), used by
    samples.py and the job record check alike so the two cannot disagree: True when it is in the folder
    (notebook.pin_is_inside), False when it is outside, Refused when that cannot be told: the folder is
    past the walk's bound, or the file has another name the walk may not reach."""
    walk_bound(folder)
    if nb.pin_is_inside(path, folder):
        return True
    try:  # a hard link has a second name the walk may not reach (a folder it cannot list, a deep path)
        links = os.stat(path).st_nlink
    except OSError:
        links = 1  # read_input names what is wrong with it
    if links > 1:
        raise Refused(f"{flag}: has {links} names (a hard link), so its other name may be inside the folder; "
                      "give a plain copy kept outside it")
    return False


ENTRY_NAME = re.compile(r"([1-9][0-9]{0,8})\.json")
ENTRY_SIG_NAME = re.compile(r"[1-9][0-9]{0,8}\.json\.sig\.json")
STAMP_NAME = re.compile(r"[1-9][0-9]{0,8}\.hash\.sig\.json")
PERMIT_NAME = re.compile(r"[0-9a-f]{32}\.json(\.sig\.json)?")
IGNORED = {".DS_Store"}


def read_export(folder, shown, chain_env):
    """A private copy of the export in `folder` (a TemporaryDirectory), holding exactly the bytes read here
    through read_input(), or Refused. Within the bounds MAX_ENTRIES, MAX_CITATIONS, MAX_PERMITS; bound to
    the chain the record is checked under (chain_env), whatever the export's chain.json says. Only the
    copy is walked afterwards, so no later read can see other bytes. Stamp envelopes are not read."""
    files = {}
    top = list_names(folder, shown, 16)
    for n in top:
        if n not in ("chain.json", "chain.txt", "records", "permits") and n not in IGNORED:
            raise Refused(f"{shown}: holds {n!r}, which is not part of an export")
    cenv = read_input(os.path.join(folder, "chain.json"), f"{shown}/chain.json", "chain")
    if cenv != chain_env:
        raise Refused(f"{shown}/chain.json: names chain {cenv['TET_CHAIN_ID']!r}, genesis {cenv['TET_GENESIS_HASH']}, not "
                      f"{chain_env.get('TET_CHAIN_ID')!r}, genesis {chain_env.get('TET_GENESIS_HASH')}, the chain the record is checked under")
    # The copy's chain.json is written from the values just read and compared: one read of the file.
    files["chain.json"] = json.dumps({"chain_id": cenv["TET_CHAIN_ID"], "genesis_hash": cenv["TET_GENESIS_HASH"]}).encode()
    if "chain.txt" in top:
        files["chain.txt"] = read_input(os.path.join(folder, "chain.txt"), f"{shown}/chain.txt", "chain.txt")
    entries = citations = 0
    if "records" in top:
        for n in list_names(os.path.join(folder, "records"), f"{shown}/records", MAX_NAMES):
            where = f"{shown}/records/{n}"
            if n in IGNORED or STAMP_NAME.fullmatch(n):
                continue
            if ENTRY_NAME.fullmatch(n):
                entries += 1
                if entries > MAX_ENTRIES:
                    raise Refused(f"{shown}: holds more than {MAX_ENTRIES} entries, the bound of this check")
                b = read_input(os.path.join(folder, "records", n), where, "entry")
                if "permit" in json.loads(b):
                    citations += 1
                    if citations > MAX_CITATIONS:
                        raise Refused(f"{shown}: cites a permit in more than {MAX_CITATIONS} entries, the bound of this check")
            elif ENTRY_SIG_NAME.fullmatch(n):
                b = read_input(os.path.join(folder, "records", n), where, "envelope")
            else:
                raise Refused(f"{where}: is not a name an export holds")
            files[os.path.join("records", n)] = b
    if "permits" in top:
        names = list_names(os.path.join(folder, "permits"), f"{shown}/permits", 2 * MAX_PERMITS + 2)
        for n in names:
            where = f"{shown}/permits/{n}"
            if n in IGNORED:
                continue
            if not PERMIT_NAME.fullmatch(n):
                raise Refused(f"{where}: is not a name an export holds")
            kind = "envelope" if n.endswith(".sig.json") else "permit"
            files[os.path.join("permits", n)] = read_input(os.path.join(folder, "permits", n), where, kind)
        if sum(not n.endswith(".sig.json") for n in names if n not in IGNORED) > MAX_PERMITS:
            raise Refused(f"{shown}: holds more than {MAX_PERMITS} permits, the bound of this check")
    copy = tempfile.TemporaryDirectory(prefix="two-party-export-")
    for sub in ("records", "permits"):
        os.makedirs(os.path.join(copy.name, sub))
    for n, b in files.items():
        with open(os.path.join(copy.name, n), "xb") as f:
            f.write(b)
    return copy


def sha(b):
    return hashlib.sha256(b).hexdigest()


class ToolFault(nb.Fail):
    """tet-cli gave no answer this check can read: it was killed, crashed, said nothing, or exited 0
    without its OK line. A fault of this machine, never a verdict: every caller lets it through to exit 2."""


class ToolInsideFolder(ToolFault):
    """The tet-cli this process would run lies inside a folder it is checking. A folder never supplies the
    program that judges its own signatures: nothing is run, nothing is judged, exit 2."""


# The folders this process is checking now (real paths). cli() refuses a tet-cli inside any of them.
UNDER_CHECK = []


def path_inside(path, folder):
    """True when `path` is `folder` or lies under it: some parent of its absolute name or of its real name (links
    followed) is the folder by device and inode, not by spelling (a volume that ignores case or Unicode form
    opens one folder under several names; console.py's inside() reads it the same way)."""
    try:
        top = os.stat(folder)
    except OSError:
        return False
    for p in (os.path.abspath(path), os.path.realpath(path)):
        while True:
            try:
                st = os.stat(p)
            except OSError:
                st = None
            if st is not None and (st.st_dev, st.st_ino) == (top.st_dev, top.st_ino):
                return True
            parent = os.path.dirname(p)
            if parent == p:
                break
            p = parent
    return False


def helper(name):
    """The absolute path of a helper program found on PATH (node), or None. Only absolute PATH entries are
    searched: an empty or relative entry (".", "bin") would mean the current folder, which may be a received one."""
    dirs = [x for x in os.environ.get("PATH", "").split(os.pathsep) if os.path.isabs(x)]
    found = shutil.which(name, path=os.pathsep.join(dirs)) if dirs else None
    return os.path.abspath(found) if found else None


class checking:
    """with checking(folder): ...  every cli() inside the block refuses a tet-cli that lies inside folder."""

    def __init__(self, folder):
        self.folder = folder

    def __enter__(self):
        UNDER_CHECK.append(self.folder)
        return self

    def __exit__(self, *exc):
        UNDER_CHECK.remove(self.folder)
        return False


def cli():
    """The tet-cli to run: always an absolute path, never found relative to the current folder.
    tetcli_path.tet_cli(): TET_CLI made absolute against the folder this process was started from (read at
    import, before any folder is read), else <repo>/target/release/tet-cli from this file's own location."""
    path = tetcli_path.tet_cli()
    for folder in UNDER_CHECK:
        if path_inside(path, folder):
            raise ToolInsideFolder(f"the tet-cli this check would run ({path}) is inside the folder being checked; "
                                   f"a folder cannot supply the program that checks it. Set TET_CLI to a tet-cli kept "
                                   f"outside the folder")
    return path


VERIFY_OK = re.compile(r"OK +: ed25519 \+ ML-DSA-44 both verify")


def verify_bytes(cli, cenv, sig_bytes, payload_bytes, shown):
    """notebook.verify_bytes, but an answer counts only in one of two shapes: exit 0 with the OK line and
    the payload line for exactly these bytes (valid), or exit 1 with a FAIL line or tet-cli's own
    "not a TET agent envelope" (refused). Anything else raises ToolFault."""
    with tempfile.TemporaryDirectory() as t:
        p = os.path.join(t, "payload")
        with open(p, "wb") as f:
            f.write(payload_bytes)
        with open(p + ".sig.json", "wb") as f:
            f.write(sig_bytes)
        rc, out, err = nb.run_cli(cli, ["agent", "verify", "--sig", p + ".sig.json", "--payload", p], cenv)
    out = out.replace(p, shown)
    lines = re.sub(r"\x1b\[[0-9;]*m", "", out).splitlines()
    if rc == 0 and any(VERIFY_OK.fullmatch(ln) for ln in lines) \
            and f"payload    : {shown} matches ({len(payload_bytes)} bytes)" in lines:
        return rc, out
    if rc == 1 and (any(ln.startswith("FAIL") for ln in lines) or "is not a TET agent envelope" in err):
        return rc, out
    raise ToolFault(f"tet-cli agent verify gave no readable answer (exit {rc}); nothing was judged")


_nb_run_cli = nb.run_cli


def run_cli(cli, argv, env_extra=None):
    """notebook.run_cli, but a tet-cli that cannot be started raises ToolFault, not a plain nb.Fail that a
    caller could print as a refusal of the folder. nb.run_cli raises Fail only when the start fails."""
    try:
        return _nb_run_cli(cli, argv, env_extra)
    except nb.Fail as e:
        raise ToolFault(f"{e}; nothing was judged") from e


# shortcut: replaces notebook's verifier and its tet-cli runner for every call in this process (check_chain
# and sign take neither as a parameter), remove once notebook.py classifies tool faults itself.
nb.verify_bytes = verify_bytes
nb.run_cli = run_cli


# ── encoding ──────────────────────────────────────────────────────────────────────────────────


def netstring(b):
    return str(len(b)).encode() + b":" + b + b","


def encode_fields(fields):
    """Length-prefixed, so no two field lists give the same bytes, whatever the fields contain."""
    return b"".join(netstring(f.encode("utf-8")) for f in fields)


def new_random_value():
    return os.urandom(RANDOM_LEN)


def agreed_of(document, random_value):
    """The agreed hash: the document with a fresh random value, so that the hash of a guessable
    document cannot be matched by hashing guesses. Both parties keep the value beside the document."""
    if len(random_value) != RANDOM_LEN:
        raise Refused(f"agreed: the random value is {len(random_value)} bytes, not {RANDOM_LEN}")
    return sha(netstring(AGREED_TAG) + netstring(random_value) + netstring(document))


def encode(rec):
    return netstring(TAG) + encode_fields([rec[k] for k in FIELDS])


def decode_netstrings(b):
    if len(b) > MAX_RECORD:
        raise Refused(f"record: {len(b)} bytes, more than {MAX_RECORD}, the bound of this check")
    out, i = [], 0
    while i < len(b):
        if len(out) > 1 + len(FIELDS):
            raise Refused(f"record: more than {len(FIELDS) + 1} fields, not {len(FIELDS)}")
        m = re.compile(rb"(0|[1-9][0-9]{0,3}):").match(b, i)
        if not m:
            raise Refused("record: not netstrings")
        n = int(m.group(1))
        if n > MAX_FIELD:
            raise Refused(f"record: a field is longer than {MAX_FIELD} bytes")
        start = m.end()
        if b[start + n:start + n + 1] != b",":
            raise Refused("record: not netstrings")
        out.append(b[start:start + n])
        i = start + n + 1
    return out


def summary_problem(s):
    """The one rule for the summary: printable ASCII (U+0020 to U+007E), at most MAX_SUMMARY bytes, no
    leading, trailing or double space. Printable ASCII because it is the one repertoire whose every
    property is the same in every Unicode version: a rule using Unicode tables (NFC, general category)
    gives a different verdict on the same bytes by the version of the checker's tables."""
    if len(s.encode("utf-8")) > MAX_SUMMARY:
        return f"summary is longer than {MAX_SUMMARY} bytes"
    for i, byte in enumerate(s.encode("utf-8")):
        if not 0x20 <= byte <= 0x7E:
            return f"summary holds the byte 0x{byte:02x} at offset {i}, outside printable ASCII (0x20 to 0x7e)"
    if s != s.strip(" ") or "  " in s:
        return "summary has a leading, trailing or double space"
    return None


def field_problem(rec):
    """Why these fields are not a v0 record, or None. One reason, in field order."""
    for p in ("a", "b"):
        if not ED_RE.fullmatch(rec[p + ".ed"]):
            return f"{p}.ed is not an Ed25519 key id"
        if not ML_RE.fullmatch(rec[p + ".ml"]):
            return f"{p}.ml is not an ML-DSA-44 key id"
        if not SEQ_RE.fullmatch(rec[p + ".seq"]):
            return f"{p}.seq is not a record number"
        if not HEX64.fullmatch(rec[p + ".prev"]):
            return f"{p}.prev is not a SHA-256"
    if not rec["a.ed"] < rec["b.ed"]:
        return "parties are not two keys in key-id order"
    if rec["a.ml"] == rec["b.ml"]:
        return "the two parties name the same ML-DSA-44 key"
    if not HEX64.fullmatch(rec["agreed"]):
        return "agreed is not a SHA-256"
    why = summary_problem(rec["summary"])
    if why:
        return why
    if (rec["permit.party"], rec["permit.id"]) != ("", "") and not (
        rec["permit.party"] in ("a", "b") and PID_RE.fullmatch(rec["permit.id"])
    ):
        return "permit is not empty or a party and a permit id"
    return None


def decode(b):
    """The record's fields, or Refused. Decoding is checked by encoding again: equal bytes only."""
    parts = decode_netstrings(b)
    if not parts or parts[0] != TAG:
        raise Refused("record: not a two-party v0 record")
    if len(parts) != 1 + len(FIELDS):
        raise Refused(f"record: {len(parts) - 1} fields, not {len(FIELDS)}")
    try:
        rec = dict(zip(FIELDS, (p.decode("utf-8") for p in parts[1:])))
    except UnicodeDecodeError:
        raise Refused("record: a field is not UTF-8")
    why = field_problem(rec)
    if why:
        raise Refused(f"record: {why}")
    if encode(rec) != b:
        raise Refused("record: does not encode back to the same bytes")
    return rec


# ── one side ──────────────────────────────────────────────────────────────────────────────────


def pin_of(d):
    with open(os.path.join(d, "device.pin")) as f:
        m = nb.PIN_RE.fullmatch(f.read())
    return m.group(1), m.group(2)


def next_position(d):
    seq, h = nb.read_head(d)
    return str(seq + 1), h


def make(dir1, dir2, agreed, summary, permit=None):
    """The record two notebooks would agree on now: both pins, each side's next position. permit is
    (folder holding it, permit id) or None."""
    if notebook_signing_chain(dir1) != notebook_signing_chain(dir2):
        raise Refused("record: the two notebooks sign for two different chains")
    sides = sorted([dir1, dir2], key=lambda d: pin_of(d)[0])
    rec = {}
    for p, d in zip(("a", "b"), sides):
        rec[p + ".ed"], rec[p + ".ml"] = pin_of(d)
        rec[p + ".seq"], rec[p + ".prev"] = next_position(d)
    rec["agreed"], rec["summary"] = agreed, summary
    rec["permit.party"], rec["permit.id"] = "", ""
    if permit:
        rec["permit.party"] = "a" if os.path.samefile(permit[0], sides[0]) else "b"
        rec["permit.id"] = permit[1]
    why = field_problem(rec)
    if why:
        raise Refused(f"record: {why}")
    return encode(rec)


RESERVED = "reserved"


def reservation_path(d):
    return os.path.join(d, "two-party", RESERVED)


def read_reservation(d):
    """(seq, prev, record hash) this notebook reserved, or None."""
    try:
        with open(reservation_path(d)) as f:
            seq, prev, h = f.read().split()
        return seq, prev, h
    except FileNotFoundError:
        return None


def reserve(d, seq, prev, h):
    """Reserve (seq, prev) for the record with hash h, or Refused if it is reserved for another one.
    A reservation for a position this notebook has already left is stale and is replaced."""
    os.makedirs(os.path.join(d, "two-party"), exist_ok=True)
    for _ in range(2):
        try:
            fd = os.open(reservation_path(d), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            held = read_reservation(d)
            if held == (seq, prev, h):
                return
            if held is not None and (held[0], held[1]) == (seq, prev):
                raise Refused(f"sign: record {seq} is reserved for another record")
            os.remove(reservation_path(d))
            continue
        with os.fdopen(fd, "w") as f:
            f.write(f"{seq} {prev} {h}\n")
        return
    raise Refused("sign: could not reserve the position")


def reserved_for_another(d, seq, prev, h):
    held = read_reservation(d)
    return held is not None and (held[0], held[1]) == (seq, prev) and held[2] != h


def permit_meant(me, permit):
    """The (permit.party, permit.id) this side means, from permit = None or ("me" | "them", id)."""
    if permit is None:
        return ("", "")
    who, pid = permit
    them = "b" if me == "a" else "a"
    return (me if who == "me" else them, pid)


def sign(d, record, scratch, peer_pin, agreed, summary, permit):
    """This notebook's signature (both halves) over the record's exact bytes, only if the record names
    this notebook at the position it is at now, names the counterparty this side pinned, carries the
    agreed hash this side computed, the summary this side was given and the permit this side means
    (None, or ("me" | "them", permit id)), and the position is not reserved for another record."""
    notebook_signing_chain(d)
    rec = decode(record)
    me = party_of(rec, pin_of(d))
    if me is None:
        raise Refused("sign: the record does not name this notebook")
    them = "b" if me == "a" else "a"
    if (rec[them + ".ed"], rec[them + ".ml"]) != tuple(peer_pin):
        raise Refused("sign: the record does not name the pinned counterparty")
    if rec["agreed"] != agreed:
        raise Refused("sign: the record does not carry the agreed hash this side computed")
    if rec["summary"] != summary:
        raise Refused("sign: the record does not carry the summary this side was given")
    if (rec["permit.party"], rec["permit.id"]) != permit_meant(me, permit):
        raise Refused("sign: the record does not name the permit this side means")
    if next_position(d) != (rec[me + ".seq"], rec[me + ".prev"]):
        raise Refused(f"sign: this notebook is not at record {rec[me + '.seq']} after the record the record names")
    reserve(d, rec[me + ".seq"], rec[me + ".prev"], sha(record))
    p = os.path.join(scratch, "record-" + sha(record)[:16] + "-" + pin_of(d)[0][12:20])
    with open(p, "wb") as f:
        f.write(record)
    nb.sign(cli(), d, p, PAYLOAD_TYPE, out=p + ".sig.json")
    with open(p + ".sig.json", "rb") as f:
        return f.read()


def party_of(rec, pin):
    for p in ("a", "b"):
        if (rec[p + ".ed"], rec[p + ".ml"]) == tuple(pin):
            return p
    return None


def signature_problem(record, env_bytes, pin, chain_env, shown="envelope"):
    """Why env_bytes is not the pinned signer's signature (both halves) over exactly record."""
    if isinstance(env_bytes, Unread):
        return f"signature: {env_bytes}"
    try:
        parse_envelope(env_bytes, shown)
    except Refused as e:
        return f"signature: {e}"
    rc, out = verify_bytes(cli(), chain_env, env_bytes, record, "record")
    if rc != 0:
        return f"signature: {nb.refusal(out)}"
    env = nb.parse_env(env_bytes)
    if env.get("payloadType") != PAYLOAD_TYPE:
        return f"signature: payload type is {env.get('payloadType')!r}, not {PAYLOAD_TYPE}"
    why = key_problem(nb.half_keyids(env), pin)
    return "signature: " + why if why else None


def key_problem(got, pin):
    """Why an envelope's two key ids are not the pin's, or None; one line per half, so each half has
    its own check (a valid half of another key must be refused by name)."""
    if got[0] != pin[0]:
        return f"signed by {got[0]}, not the pinned {pin[0]}"
    if got[1] != pin[1]:
        return f"its ML-DSA-44 half is signed by {got[1]}, not the pinned {pin[1]}"
    return None


def append(d, record, sigs, peer_pin):
    """Write the record into this notebook at the position it names, after checking both signatures.
    sigs maps "a"/"b" to envelope bytes. Refused, and nothing written, if this notebook moved on."""
    rec = decode(record)
    me = party_of(rec, pin_of(d))
    if me is None:
        raise Refused("append: the record does not name this notebook")
    them = "b" if me == "a" else "a"
    if (rec[them + ".ed"], rec[them + ".ml"]) != tuple(peer_pin):
        raise Refused("append: the record does not name the pinned counterparty")
    cenv = notebook_signing_chain(d)
    for p, pin in ((me, pin_of(d)), (them, tuple(peer_pin))):
        why = signature_problem(record, sigs[p], pin, cenv)
        if why:
            raise Refused(f"append: {p}: {why}")
    if next_position(d) != (rec[me + ".seq"], rec[me + ".prev"]):
        raise Refused(f"append: this notebook is no longer at record {rec[me + '.seq']}; the record cannot be written where it says")
    h = sha(record)
    if reserved_for_another(d, rec[me + ".seq"], rec[me + ".prev"], h):
        raise Refused(f"append: record {rec[me + '.seq']} is reserved for another record")
    out = os.path.join(d, "two-party", h)
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "record.bin"), "wb") as f:
        f.write(record)
    for p in ("a", "b"):
        with open(os.path.join(out, f"sig.{p}.json"), "wb") as f:
            f.write(sigs[p])
    argv = ["record", "--dir", d, "--source", "stdin-json"]
    if rec["permit.party"] == me:
        argv += ["--permit", rec["permit.id"]]
    before_write(d)
    r = subprocess.run([sys.executable, NOTEBOOK, "--tet-cli", cli()] + argv,
                       input=json.dumps({"value": f"two-party {h}", "unit": UNIT}), capture_output=True, text=True)
    if r.returncode != 0:
        raise Refused(f"append: notebook.py record refused: {r.stderr.strip()[-200:]}")
    landed = nb.read_head(d)[0]
    if str(landed) != rec[me + ".seq"]:
        raise Refused(f"append: the record landed at record {landed}, not {rec[me + '.seq']}: another write came between")
    if read_reservation(d) == (rec[me + ".seq"], rec[me + ".prev"], h):
        os.remove(reservation_path(d))
    return h


def before_write(d):
    """Nothing; a test puts another write here to show the check after writing."""


def abort(d, record):
    """Give up a record this notebook reserved and never appended: write an abort entry at its position
    and release the reservation. A counterparty already holding this side's signature can still complete
    the record; its check then shows a conflict at this side (there is no fair exchange)."""
    rec = decode(record)
    me = party_of(rec, pin_of(d))
    if me is None:
        raise Refused("abort: the record does not name this notebook")
    h = sha(record)
    if read_reservation(d) != (rec[me + ".seq"], rec[me + ".prev"], h):
        raise Refused("abort: this notebook holds no reservation for this record")
    if next_position(d) != (rec[me + ".seq"], rec[me + ".prev"]):
        raise Refused(f"abort: this notebook is no longer at record {rec[me + '.seq']}; the abort entry cannot be written there")
    r = subprocess.run([sys.executable, NOTEBOOK, "--tet-cli", cli(), "record", "--dir", d, "--source", "stdin-json"],
                       input=json.dumps({"value": f"two-party-abort {h}", "unit": UNIT}), capture_output=True, text=True)
    if r.returncode != 0:
        raise Refused(f"abort: notebook.py record refused: {r.stderr.strip()[-200:]}")
    os.remove(reservation_path(d))


# ── third party ───────────────────────────────────────────────────────────────────────────────

SHOWS = [
    "that both pinned keys signed exactly this record, each with both halves",
    "which two keys the record names, that they are the two pins given, and that the parties name two different keys of each kind",
    "with a party's export: that this export holds the record at the named number, after the named record",
    "with a cited permit and that party's export: that this export cites the permit once, from that record",
    "that both signatures and every entry of an export given are bound to the one chain the check names (its id and genesis hash)",
]
DOES_NOT_SHOW = [
    "that what was agreed is true, or what the agreed document says (only its hash is here)",
    "that either side still holds the agreed document and its random value, or that anyone received them; without the value nobody can open the agreed hash in a dispute",
    "that the random value was fresh: nothing enforces it, and one document and value used for two deals link their records",
    "when anything happened: the record shows order inside each log, never a date",
    "who signed before the other, that either side received the other's signature, or that both logged it at about the same time",
    "which person or organisation holds a key, that a key was not copied, or that a person and not software decided to sign",
    "with one signature: only that one key signed; it is not a deal, and it does not show that the other side saw it",
    "without a party's export: that it kept its copy",
    "that a party keeps only one log: its key holder can copy the folder and write another record at the same number",
    "who caused two records at one number: there is no fair exchange, so a side that held back its signature can complete an old record later",
    "that a key signed only one record per number: the reservation binds this sketch's sign() and append(), not the key; a signature made with another tool, an ordinary notebook entry or a copied folder can still take the number",
    "that a log was not cut back or rewritten after the last position a counterparty holds; before it, only if the counterparty brings its record",
    "that anyone but the device allowed anything: the permit is signed by the same key that cites it, and its terms are not in the record",
    "that a permit was not used in another notebook: once is once per notebook",
    "privacy of the rest of the log: an export holds the whole log, and the same two key ids link every record of one pair",
    "that the summary looks like what it says: it is printable ASCII, so nothing in it is invisible, but it can still mislead",
    "that the summary holds no name: the tool cannot tell",
    "anything against a quantum forger for a checker whose pins came over a channel such a forger can fake",
    "with pins or a chain taken from the folder checked: that they are the parties' keys or the chain they meant; the folder vouches for itself",
    "anything about an export longer than the bounds of this check (entries, permit citations, permits, bytes): it is refused, not read",
    "that the format is final: this is a design sketch in review",
]


def log_problems(p, rec, h, export, pin, chain_env):
    """What party p's export says about the record, as LogConflicts. The export is read once, within the
    bounds, into a private copy (read_export) bound to chain_env, and only that copy is walked."""
    shown = os.path.basename(os.path.normpath(export)) or "export"
    try:
        copy = read_export(export, shown, chain_env)
    except ChainForm as e:
        return [ExportNotRead(f"{p}: log: {e}")]
    except Refused as e:
        return [LogConflict(f"{p}: log: {e}")]
    with copy:
        problems, _, _, bodies = nb.check_chain(copy.name, cli(), tuple(pin))
        problems = [(seq, str(why).replace(copy.name, shown)) for seq, why in problems]
    if problems:
        seq, why = problems[0]
        return [LogConflict(f"{p}: log: {'record ' + str(seq) if seq is not None else 'log'}: {why}")]
    seq = int(rec[p + ".seq"])
    if seq not in bodies:
        return [LogConflict(f"{p}: log ends at record {max(bodies)}, before record {seq}")]
    entry = json.loads(bodies[seq])  # read and type-checked by read_export (parse_entry)
    if entry["prev"] != rec[p + ".prev"]:
        return [LogConflict(f"{p}: record {seq} follows {entry['prev'][:16]}, not the {rec[p + '.prev'][:16]} the record names")]
    reading = entry.get("reading")
    if not isinstance(reading, dict) or reading.get("value") != f"two-party {h}" or reading.get("unit") != UNIT:
        return [LogConflict(f"{p}: record {seq} is not this record")]
    if rec["permit.party"] == p and entry.get("permit") != rec["permit.id"]:
        return [LogConflict(f"{p}: record {seq} does not cite permit {rec['permit.id']}")]
    if rec["permit.party"] != p and "permit" in entry:
        return [LogConflict(f"{p}: record {seq} cites permit {entry['permit']}, which the record does not name for {p}")]
    return []


def letters_by_pin_order(pins):
    """The party letters of the two pins by the format's own rule (a is the lower Ed25519 key id), for a
    record that cannot be decoded and so cannot say which pin is which party."""
    if pins[0][0] <= pins[1][0]:
        return ["a", "b"]
    return ["b", "a"]


def check(record, sigs, pins, chain_env, exports=None):
    """(problems, notes). pins: the two pins given from outside; exports: {pin index: folder}. A value of
    sigs may be bytes or an Unread (a signature file that could not be read)."""
    exports = exports or {}
    if len(record) > MAX_RECORD:
        return [NotChecked(f"record: {len(record)} bytes, more than {MAX_RECORD}, the bound of this check")], []
    h = sha(record)
    try:
        rec = decode(record)
    except Refused as e:
        # Not a v0 record: its bytes can still be checked against both signatures, each under the pin
        # its letter names by the format's own rule. The logs cannot be: no number or prev is known.
        problems = [RecordRefusal(str(e))]
        for i, p in enumerate(letters_by_pin_order(pins)):
            why = signature_problem(record, sigs[p], pins[i], chain_env, f"sig-{p}.json") if sigs.get(p) else "signature: missing"
            if why:
                problems.append(f"{p}: {why}")
        return problems, []
    parties = []
    for i, pin in enumerate(pins):
        p = party_of(rec, pin)
        if p is None:
            return [PinMismatch(f"record: does not name the pinned party {pin[0]}")], []
        parties.append(p)
    if parties[0] == parties[1]:
        return [PinMismatch("record: the two pins are the same party")], []
    problems, notes = [], []
    for i, p in enumerate(parties):
        why = signature_problem(record, sigs[p], pins[i], chain_env, f"sig-{p}.json") if sigs.get(p) else "signature: missing"
        if why:
            problems.append(f"{p}: {why}")
    for i, p in enumerate(parties):
        if i in exports:
            problems += log_problems(p, rec, h, exports[i], pins[i], chain_env)
        else:
            notes.append(f"{p}: no export, so nothing here shows that {p} kept this record")
    return problems, notes


def verdict(problems, notes):
    """The verdict lines: the signatures, what the exports say about the logs, and, when record.bin is not a
    v0 record, a RECORD line. Each says what was done: "not checked" only for a check that did not run.
    A log conflict is not an invalid signature, and says nothing about who caused it."""
    unread = [x for x in problems if isinstance(x, NotChecked)]
    refused = [x for x in problems if isinstance(x, RecordRefusal)]
    mismatch = [x for x in problems if isinstance(x, PinMismatch)]
    logs = [x for x in problems if isinstance(x, LogConflict)]
    notread = [x for x in problems if isinstance(x, ExportNotRead)]
    sig = [x for x in problems if not isinstance(x, (LogConflict, RecordRefusal, NotChecked, ExportNotRead))]
    if unread or mismatch:
        sig_line = "SIGNATURES: not checked"
    else:
        sig_line = "SIGNATURES: invalid" if sig else "SIGNATURES: valid"
    no_export = sorted({x.split(":")[0] for x in notes})
    if unread:
        second = "LOGS: not checked: an input could not be read"
    elif refused:
        second = "LOGS: not checked: the record is not a v0 record"
    elif mismatch:
        second = "LOGS: not checked: the record does not name the two pins given"
    elif logs:
        second = "LOGS: conflict at " + ", ".join(sorted({x.split(":")[0] for x in logs})) + " (cause not shown)"
    elif notread:
        second = ("LOGS: not checked at " + ", ".join(sorted({x.split(":")[0] for x in notread}))
                  + ": the export's chain.json is not in the one form this check reads")
    elif sig:
        checked = sorted({"a", "b"} - set(no_export))
        parts = []
        if checked:
            parts.append(f"no conflict in the export{'s' if len(checked) > 1 else ''} of " + ", ".join(checked))
        if no_export:
            parts.append("no export for " + ", ".join(no_export))
        second = "LOGS: not judged, the signatures are not valid; " + "; ".join(parts)
    elif notes:
        second = "LOGS: as promised where an export was given; no export for " + ", ".join(no_export)
    else:
        second = "LOGS: as promised"
    if refused:
        return sig_line, second, "RECORD: not a v0 record"
    return sig_line, second


def report(problems, notes):
    """Every line through printable(): nothing a handed-over file holds reaches the terminal unescaped."""
    for ln in verdict(problems, notes):
        print(printable(ln))
    for ln in problems + notes:
        print("  " + printable(ln))
    print("Shows:")
    for s in SHOWS:
        print("  - " + s)
    print("Does not show:")
    for s in DOES_NOT_SHOW:
        print("  - " + s)
