#!/usr/bin/env python3
"""Simulation, design sketch: not a format. A job record beside the job, signed by the operator and
countersigned by the site's contact (v0.4).

    python3 jobrecord.py make <notebook> <log file> --summary "<what was agreed>" --out <folder>
    python3 jobrecord.py check <folder> [--pin-operator P] [--pin-contact P] [--chain C]

make: the operator's notebook (tools/machine-notebook) signs a job record with its key through tet-cli,
without touching the machine: the record names the operator's two key ids, the log or report file by
name and SHA-256, and a short summary of what was agreed. It writes a hand-over folder:

    record.bin          the record's exact bytes (netstrings, below)
    sig-operator.json   the operator's tet-cli agent envelope over them, both halves
    operator.pin        the operator's two key ids
    chain.json          the chain the signatures are bound to
    <log file>          a copy of the log or report
    countersign.html    the page the contact opens (built by countersign/build_page.mjs; needs node)

The contact opens countersign.html, offline, and saves countersigned.json into the folder. check then
reads the folder and names both sides. A pin or chain given with --pin-operator, --pin-contact or --chain
that lies inside the folder (by its real path, through any link, or a hard link to a file there) is
refused by its flag: the folder would vouch for itself. So is any such file with more than one name. Exit 0: both keys signed this record, each with both halves,
and the log in the folder is the one signed. Exit 1: anything else, each problem on its own line.
Exit 2: the check itself could not run.

The record is netstrings (<decimal length>:<bytes>,), in this order:
    tag "tet-demo/job-record/v0.4", op.ed, op.ml, log.name, log.sha256, summary
No date, no place and no person's name is in it.
"""

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import twoparty as tp  # noqa: E402
from twoparty import Refused, nb  # noqa: E402

TAG = b"tet-demo/job-record/v0.4"
JOB_TYPE = "application/vnd.tet.demo-job-record-v0.4"
COUNTER_TYPE = "application/vnd.tet.demo-job-countersign-v0.4"
FORMAT = "tet-demo/countersigned/v0.4"
FIELDS = ("op.ed", "op.ml", "log.name", "log.sha256", "summary")
LOG_NAME = re.compile(r"[A-Za-z0-9._-]{1,100}")
MAX_LOG = 64 << 20
BUILD_TIMEOUT = 60  # seconds for node to write countersign.html
MAX_COUNTERSIGNED = 3 * tp.MAX_ENVELOPE
COUNTERSIGNED = re.compile(r"countersigned.*\.json", re.IGNORECASE)
OWN_FILES = {"record.bin", "sig-operator.json", "operator.pin", "chain.json", "countersign.html"}
# The countersigned file, read through twoparty's one bounded reader under its own size bound.
tp.KINDS["countersigned"] = (MAX_COUNTERSIGNED, tp.strict_json)


def record_problem(rec):
    if not tp.ED_RE.fullmatch(rec["op.ed"]):
        return "op.ed is not tet-ed25519: and 64 lowercase hex"
    if not tp.ML_RE.fullmatch(rec["op.ml"]):
        return "op.ml is not tet-mldsa44: and 64 lowercase hex"
    if not LOG_NAME.fullmatch(rec["log.name"]) or set(rec["log.name"]) == {"."}:
        return "log.name is not a plain file name"
    if not tp.HEX64.fullmatch(rec["log.sha256"]):
        return "log.sha256 is not 64 lowercase hex"
    return tp.summary_problem(rec["summary"]) or ("summary is empty" if not rec["summary"] else None)


def encode(rec):
    return b"".join(tp.netstring(f) for f in [TAG] + [rec[k].encode() for k in FIELDS])


def decode(b):
    """record bytes -> dict, or Refused; encoded back and compared, so a record has one spelling."""
    parts = tp.decode_netstrings(b)
    if len(parts) != 1 + len(FIELDS) or parts[0] != TAG:
        raise Refused(f"record: is not a {TAG.decode()} record")
    try:
        rec = {k: v.decode("ascii") for k, v in zip(FIELDS, parts[1:])}
    except UnicodeDecodeError:
        raise Refused("record: a field is not ASCII")
    why = record_problem(rec)
    if why:
        raise Refused(f"record: {why}")
    if encode(rec) != b:
        raise Refused("record: is not in its one spelling")
    return rec


def log_sha256(path):
    """SHA-256 of a regular file of at most MAX_LOG bytes, read through one open; Refused otherwise."""
    st = os.lstat(path)
    if not stat.S_ISREG(st.st_mode):
        raise Refused(f"{os.path.basename(path)}: is {tp.file_kind_name(st.st_mode)}, not a file")
    h, n = hashlib.sha256(), 0
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            n += len(chunk)
            if n > MAX_LOG:
                raise Refused(f"{os.path.basename(path)}: is over {MAX_LOG >> 20} MiB, the bound of this sketch")
            h.update(chunk)
    return h.hexdigest()


def make(d, log, summary, out):
    """The hand-over folder `out` (which must not exist) for the job log `log`, signed by notebook d."""
    env = tp.notebook_chain(d)
    ed, ml = tp.pin_of(d)
    rec = {"op.ed": ed, "op.ml": ml, "log.name": os.path.basename(log), "log.sha256": log_sha256(log), "summary": summary}
    why = record_problem(rec)
    if why:
        raise Refused(f"record: {why}")
    if rec["log.name"].lower() in OWN_FILES or COUNTERSIGNED.fullmatch(rec["log.name"]):
        raise Refused(f"log: {rec['log.name']} is the name of a file the hand-over folder holds itself; rename the log")
    record = encode(rec)
    os.makedirs(out)
    try:
        write_folder(d, log, rec, record, env, ed, ml, out)
    except BaseException:
        shutil.rmtree(out)  # made by this call just above: no half-made folder is left to hand over
        raise
    return record


def write_folder(d, log, rec, record, env, ed, ml, out):
    page = os.path.join(out, "countersign.html")
    node = tp.helper("node")  # absolute, from absolute PATH entries only: never a node in the current folder
    if node is None:
        raise tp.ToolFault("node was not found: making the record needs node 20 or later")
    try:
        r = subprocess.run([node, os.path.join(HERE, "build_page.mjs"), page], capture_output=True, text=True,
                           timeout=BUILD_TIMEOUT)
    except FileNotFoundError:
        raise tp.ToolFault("node was not found: making the record needs node 20 or later") from None
    except subprocess.TimeoutExpired:
        raise tp.ToolFault(f"build_page.mjs (node) gave no answer in {BUILD_TIMEOUT} s and was stopped; "
                           f"countersign.html was not written")
    if r.returncode != 0 or not os.path.isfile(page) or os.path.getsize(page) == 0:
        raise Refused(f"countersign.html was not written: {r.stderr.strip()[-200:]}")
    with open(os.path.join(out, "record.bin"), "wb") as f:
        f.write(record)
    sig = os.path.join(out, "sig-operator.json")
    # Signed under env, the chain read at the one entry ("0x" + 64 lowercase hex for tet-cli), not through
    # notebook.sign, which hands tet-cli the notebook's chain.json as written. read_phrase's Fail (a device.key
    # others can read) stays a refusal; a tet-cli that cannot start raises ToolFault in run_cli.
    argv = ["agent", "sign", "--in", os.path.join(out, "record.bin"), "--payload-type", JOB_TYPE, "--out", sig]
    rc, _, err = nb.run_cli(tp.cli(), argv, {**env, "TET_MNEMONIC": nb.read_phrase(d)})
    if rc != 0:
        raise tp.ToolFault(f"tet-cli agent sign gave no signature (signing failed: {err.strip()[-300:]})")
    # tet-cli's exit 0 is not taken on its word: the folder is made only around a signature that verifies.
    try:
        why = envelope_problem(record, tp.read_input(sig, "sig-operator.json", "envelope"), JOB_TYPE, (ed, ml), env, "operator")
    except Refused as e:
        why = str(e)
    if why:
        raise tp.ToolFault(f"tet-cli agent sign gave no valid signature ({why})")
    with open(os.path.join(out, "operator.pin"), "w") as f:
        f.write(f"{ed}\n{ml}\n")
    with open(os.path.join(out, "chain.json"), "w") as f:
        json.dump({"chain_id": env["TET_CHAIN_ID"], "genesis_hash": env["TET_GENESIS_HASH"]}, f)
    shutil.copyfile(log, os.path.join(out, rec["log.name"]))


def envelope_problem(record, env_bytes, payload_type, pin, chain_env, who):
    """Why env_bytes is not `pin`'s signature, both halves, over exactly record under payload_type."""
    try:
        tp.parse_envelope(env_bytes, who)
    except Refused as e:
        return str(e)
    rc, out = tp.verify_bytes(tp.cli(), chain_env, env_bytes, record, "record")
    if rc != 0:
        return f"{who}: {nb.refusal(out)}"
    env = nb.parse_env(env_bytes)
    if env.get("payloadType") != payload_type:
        return f"{who}: payload type is {env.get('payloadType')!r}, not {payload_type}"
    why = tp.key_problem(nb.half_keyids(env), pin)
    return f"{who}: {why}" if why else None


def pin_from(path, shown):
    return tp.read_input(path, shown, "pin") if path else None


MAX_FOLDER_NAMES = tp.MAX_FOLDER_NAMES  # the place test is twoparty.given_inside, shared with samples.py


def not_a_record_folder(folder):
    """None for a folder holding record.bin; else the NOT CHECKED line naming the folder expected and the one given."""
    if os.path.isdir(folder) and os.path.lexists(os.path.join(folder, "record.bin")):
        return None  # anything else wrong with record.bin is named by the read below
    if not os.path.lexists(folder):
        got = "does not exist"
    elif not os.path.isdir(folder):
        got = "is a file, not a folder" + (" (unzip it first)" if folder.lower().endswith(".zip") else "")
    else:
        try:  # at most 64 names looked at, the bound list_names uses for the folder itself
            with os.scandir(folder) as it:
                names = [e.name for _, e in zip(range(64), it)]
        except OSError:
            names = []
        inside = sorted(n for n in names if os.path.isfile(os.path.join(folder, n, "record.bin")))
        got = "holds no record.bin" + (f"; the record folder inside it is {os.path.join(folder, inside[0])}"
                                       if len(inside) == 1 else "")
    return (f"NOT CHECKED: expected the record folder, the one that holds record.bin (as made by jobrecord.py make); "
            f"got {folder}, which {got}")


def check(folder, pin_operator=None, pin_contact=None, chain_path=None):
    """(exit code, report text). No tet-cli inside `folder` is ever run (tp.checking)."""
    with tp.checking(folder):
        return _check(folder, pin_operator, pin_contact, chain_path)


def _check(folder, pin_operator=None, pin_contact=None, chain_path=None):
    wrong = not_a_record_folder(folder)
    if wrong:
        return 1, tp.printable(wrong) + "\n"
    lines, problems = [], []
    outside = [bool(pin_operator), bool(pin_contact), bool(chain_path)]
    try:
        given = [(f, x) for f, x in (("--pin-operator", pin_operator), ("--pin-contact", pin_contact), ("--chain", chain_path)) if x]
        for flag, path in given:  # where the file is decides FROM, not which flags were given
            if tp.given_inside(path, folder, flag):
                raise Refused(f"{flag}: is inside the folder being checked; give a copy kept outside it")
        chain_env = tp.read_input(chain_path or os.path.join(folder, "chain.json"), "--chain" if chain_path else "chain.json", "chain")
        record = tp.read_input(os.path.join(folder, "record.bin"), "record.bin", "record")
        rec = decode(record)
        op_pin = pin_from(pin_operator, "--pin-operator") or (rec["op.ed"], rec["op.ml"])
        ct_pin_given = pin_from(pin_contact, "--pin-contact")
        names = [n for n in tp.list_names(folder, "the folder", 64) if COUNTERSIGNED.fullmatch(n)]
    except Refused as e:
        return 1, f"NOT CHECKED: {e}\n"
    lines.append("FROM: " + ("the pins and the chain came from outside this folder" if all(outside) else
                             "some of the pins and the chain came from this folder, so the folder vouches for them; "
                             "give --pin-operator, --pin-contact and --chain kept outside it to check against what you hold"))
    lines.append(f"CHAIN: {chain_env['TET_CHAIN_ID']}, genesis {chain_env['TET_GENESIS_HASH']}")
    lines.append(f"RECORD: {rec['summary']}")

    if (rec["op.ed"], rec["op.ml"]) != tuple(op_pin):
        problems.append("operator: the record names another operator than --pin-operator")
        problems.append(f"operator: the record names {rec['op.ed']} as its operator; this key is not the one you were given "
                        f"by the operator ({op_pin[0]} in --pin-operator): stop, ask them")
    try:
        op_env = tp.read_input(os.path.join(folder, "sig-operator.json"), "sig-operator.json", "envelope")
        why = envelope_problem(record, op_env, JOB_TYPE, op_pin, chain_env, "operator")
    except Refused as e:
        why = str(e)
    if why:
        problems.append(why)
    lines.append(f"OPERATOR: {'signed, both halves' if not why else 'NOT VALID'}: {op_pin[0]} {op_pin[1]}")

    contact = None
    if not names:
        problems.append("contact: not countersigned: no countersigned.json in the folder")
    elif len(names) > 1:
        problems.append(f"contact: the folder holds {len(names)} countersigned files ({', '.join(sorted(names))}); "
                        "one record has one countersign: keep the one the contact gave you")
    else:
        contact = countersigned_problems(folder, names[0], record, op_env if not why else None, chain_env, ct_pin_given,
                                         (rec["op.ed"], rec["op.ml"]))  # the key the record names, not the pin given
        problems += contact[1]
        lines.append(f"CONTACT: {'countersigned, both halves' if not contact[1] else 'NOT VALID'}: {contact[0][0]} {contact[0][1]}")
    if contact is None:
        lines.append("CONTACT: not countersigned")

    try:
        got = log_sha256(os.path.join(folder, rec["log.name"]))
        if got != rec["log.sha256"]:
            problems.append(f"log: {rec['log.name']} in the folder is not the one signed: its SHA-256 differs")
            lines.append(f"LOG: {rec['log.name']} differs from the one signed")
        else:
            lines.append(f"LOG: {rec['log.name']} in the folder is the one signed (SHA-256 {got})")
    except (OSError, Refused) as e:
        problems.append(f"log: {rec['log.name']} could not be read from the folder ({e.__class__.__name__ if isinstance(e, OSError) else e})")
        lines.append(f"LOG: not checked; the record names {rec['log.name']}, SHA-256 {rec['log.sha256']}")

    lines.append("VERDICT: " + ("both keys signed this record (the operator's and the contact's)" if not problems else "problems found"))
    lines += [f"  {p}" for p in problems]
    lines += ["Shows:" if not problems else "What a pass would show:",
              "  - that the operator's key and the contact's key each signed exactly this record, with both halves",
              "  - that the log file in the folder has the SHA-256 the record names",
              "Does not show:",
              "  - that the work was done, or that the log is complete or true",
              "  - who holds either key: compare the key ids with ones you got another way",
              "  - when anything was signed: the record holds no date"]
    return (0 if not problems else 1), "\n".join(tp.printable(x) for x in lines) + "\n"


def countersigned_problems(folder, name, record, op_env, chain_env, ct_pin_given, op_pin):
    """(contact pin, [problems]) for the countersigned file `name`."""
    try:
        f = tp.read_input(os.path.join(folder, name), name, "countersigned")
    except Refused as e:
        return ("?", "?"), [f"contact: {e}"]
    if not isinstance(f, dict) or set(f) != {"format", "record", "operator", "contact"} or f.get("format") != FORMAT:
        return ("?", "?"), [f"contact: {name}: is not a {FORMAT} file: format, record, operator and one contact, nothing else"]
    try:
        inner = base64.b64decode(f["record"], validate=True) if isinstance(f["record"], str) else None
    except ValueError:
        inner = None
    if inner != record:
        return ("?", "?"), [f"contact: {name}: is over other bytes than record.bin"]
    ct_env = json.dumps(f["contact"]).encode()
    for part in ("operator", "contact"):
        why = tp.envelope_problem(f[part])
        if why:
            return ("?", "?"), [f"contact: {name}: its {part} part {why}"]
    ct_pin = tuple(nb.half_keyids(f["contact"]))
    problems = []
    if ct_pin_given and ct_pin != tuple(ct_pin_given):
        problems.append(f"contact: signed by {ct_pin[0]} {ct_pin[1]}, not --pin-contact")
    if ct_pin[0] == op_pin[0] or ct_pin[1] == op_pin[1]:
        problems.append("contact: the countersign is made with the operator's key")
    why = envelope_problem(record, ct_env, COUNTER_TYPE, ct_pin, chain_env, "contact")
    if why:
        problems.append(why)
    if op_env is not None and nb.parse_env(op_env) != f["operator"]:
        problems.append(f"contact: {name} holds another operator envelope than sig-operator.json")
    return ct_pin, problems


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make")
    m.add_argument("notebook")
    m.add_argument("log")
    m.add_argument("--summary", required=True)
    m.add_argument("--out", required=True)
    c = sub.add_parser("check")
    c.add_argument("folder")
    c.add_argument("--pin-operator")
    c.add_argument("--pin-contact")
    c.add_argument("--chain")
    a = p.parse_args(argv)
    try:
        if a.cmd == "make":
            make(a.notebook, a.log, a.summary, a.out)
            print(f"made {a.out}: give the folder to the site's contact; they open countersign.html")
            return 0
        rc, text = check(a.folder, a.pin_operator, a.pin_contact, a.chain)
        sys.stdout.write(text)
        return rc
    except tp.ToolFault as e:  # tet-cli missing, or gave no readable answer: no verdict, exit 2
        print(f"{'make' if a.cmd == 'make' else 'the check'} could not run: {e}", file=sys.stderr)
        return 2
    except (Refused, nb.Fail) as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    except Exception as e:  # noqa: BLE001 - a fault of the tool, not a verdict
        print(f"{'make' if a.cmd == 'make' else 'the check'} could not run: {e.__class__.__name__}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
