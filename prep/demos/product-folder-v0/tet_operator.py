#!/usr/bin/env python3
"""The operator's one command. Simulation, design sketch: not a format. Test keys only.

    python3 tet_operator.py start
    python3 tet_operator.py record <log file> [--job J] [--robot R] [--site S] [--out <folder>] [--own-log <robot folder>]
    python3 tet_operator.py check <record folder> --contact-pin <file>

start   finds tet-cli, makes the operator's key folder if there is none, and prints the pin to give the site.
record  makes the record the site countersigns from one finished-job log (jobrecord.py make), and says
        which folder to send. --own-log also writes the chunked own-log package (own_log.py sign) beside it.
check   checks the countersigned record against the operator's own pin and chain and the contact's pin (jobrecord.py check).

Nothing is exported: tet-cli is the ready-made one beside this file when present, else the one built in
this repository (TET_CLI, when set, comes first), and the chain is the product folder's. Everything is kept
in one folder, ~/record (--home to change it); deleting it removes all of it, the key included.
"""

import json
import os
import platform
import stat
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "operator-kit-v0"), os.path.join(HERE, "..", "two-party-v0", "countersign")]
import jobrecord  # noqa: E402
import own_log  # noqa: E402
from run_e2e import CHAIN  # noqa: E402

kit, tp, nb = own_log.kit, jobrecord.tp, jobrecord.nb
HOME = os.path.join(os.path.expanduser("~"), "record")
ME = f"python3 {os.path.relpath(os.path.abspath(__file__))}"  # as typed from where the person is
READY_MADE = os.path.join(HERE, f"tet-cli-macos-{platform.machine()}")  # the names tet-cli/prebuilt/README.md gives


class Stop(Exception):
    """One sentence a person can act on: what is wrong and what to do next."""


def find_tet_cli():
    """(path, which one) and puts the path in TET_CLI for every tool below; Stop when there is none."""
    if os.environ.get("TET_CLI"):
        path, which = kit.tetcli_path.tet_cli(), "the one TET_CLI names"
    elif os.path.lexists(READY_MADE):
        path, which = READY_MADE, "the ready-made one beside this tool"
    else:
        path, which = os.path.join(kit.tetcli_path.ROOT, "target", "release", "tet-cli"), "the one built in this repository"
    if not os.path.isfile(path):
        raise Stop(f"tet-cli was not found ({path}): put the ready-made tet-cli-macos-{platform.machine()} beside "
                   f"tet_operator.py (tet-cli/prebuilt/README.md says how to check it), or build it (INSTALL.md).")
    if not os.access(path, os.X_OK):
        raise Stop(f"tet-cli at {path} is not allowed to run (unzipping drops that): type chmod +x {path} once, then again.")
    os.environ["TET_CLI"] = path
    return path, which


def key_folder(home):
    return os.path.join(home, "operator-key")


def own_key_mode(key):
    """A device.key saved by the browser page has the mode the browser gives downloads: set it to 600, and
    say so. Only a file that is already a key (a 12- or 24-word phrase), regular, this user's, with one name,
    changed through the one open, never through a link; any other refusal stays check_key_file's."""
    try:
        fd = os.open(key, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return  # missing or a link: check_key_file names it
    try:
        st = os.fstat(fd)
        if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_nlink != 1 or not st.st_mode & 0o7177
                or st.st_size > kit.KEY_FILE_MAX):
            return
        try:
            is_key = kit.PHRASE.fullmatch(os.read(fd, kit.KEY_FILE_MAX + 1).decode("ascii").strip()) is not None
        except UnicodeDecodeError:
            is_key = False
        if is_key:
            try:
                os.fchmod(fd, 0o600)
            except OSError:
                return  # a locked file or a read-only disk: check_key_file names the mode
            print(f"{key} had mode {stat.S_IMODE(st.st_mode):04o} (a browser saves a download that way); "
                  f"it is now 600, readable by you only.")
    finally:
        os.close(fd)


def ready_key(home):
    """The operator's key folder, checked: key file rules, a chain, and a device.pin that names its key."""
    d = key_folder(home)
    if not os.path.isfile(os.path.join(d, "device.key")):
        raise Stop(f"there is no operator key in {d}: run {ME} start first.")
    own_key_mode(os.path.join(d, "device.key"))
    kit.check_key_file(os.path.join(d, "device.key"))
    if not os.path.lexists(os.path.join(d, "chain.json")):  # a folder holding only what the page saved
        with open(os.path.join(d, "chain.json"), "x") as f:
            json.dump({"chain_id": CHAIN["TET_CHAIN_ID"], "genesis_hash": CHAIN["TET_GENESIS_HASH"]}, f)
        print(f"{d} had no chain.json; wrote the product folder's chain there.")
    tp.notebook_chain(d)
    try:
        with open(os.path.join(d, "device.pin")) as f:
            m = nb.PIN_RE.fullmatch(f.read())
    except (OSError, UnicodeDecodeError):
        m = None
    if not m or nb.derive_pin(kit.tetcli_path.tet_cli(), d) != (m.group(1), m.group(2)):
        raise Stop(f"{d}/device.pin does not name the key in device.key: save the device.pin made with that key "
                   f"beside it, or move the folder away and run start again for a new key.")
    return d


def start(home):
    path, which = find_tet_cli()
    print(f"tet-cli: {which} ({path})")
    d = key_folder(home)
    if not os.path.lexists(d):
        os.makedirs(home, mode=0o700, exist_ok=True)
        r = subprocess.run([sys.executable, tp.NOTEBOOK, "--tet-cli", path, "init", "--dir", d],
                           capture_output=True, text=True, env={**os.environ, **CHAIN})
        if r.returncode != 0:
            try:
                os.rmdir(d)  # made by init before tet-cli failed (macOS stops it on a first run); only when empty
            except OSError:
                pass
            raise Stop(f"the key could not be made ({r.stderr.strip()[-200:]}); nothing to undo: run start again, "
                       f"and if it says the same, send us this line.")
        print(f"made your key in {d}. It stays on this computer; nobody else needs it.")
    d = ready_key(home)
    with open(os.path.join(d, "device.pin")) as f:
        pin = f.read()
    print(f"Give the site's contact your pin, the two lines below (or the file {d}/device.pin):")
    print(pin.rstrip("\n"))
    print("They compare it with the pin the record shows before they countersign.")
    print(f"Everything is in {home}: deleting that folder removes it all, your key too.")


def record(home, log, names, out, own_log_dir, ask):
    find_tet_cli()
    d = ready_key(home)
    if not os.path.isfile(log):
        raise Stop(f"{log} is not a file: give the finished-job log file itself (dragging it into Terminal types its path).")
    names = own_log.ask_names(names, ask)
    out = out or os.path.join(home, "to-send", os.path.basename(log) + ".record")
    if os.path.lexists(out):
        raise Stop(f"{out} exists already: give --out <new folder>, or move that one away.")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    jobrecord.make(d, log, f"job {names['job']}, robot {names['robot']}, site {names['site']}", out)
    print(f"made {out}")
    print(f"Send the whole folder {out} to the site's contact (zip it and email it, or a USB stick).")
    print("They open countersign.html in it, countersign, and send back countersigned.json.")
    print(f"Put countersigned.json into {out}, then run: {ME} check {out}")
    if own_log_dir:
        pkg = out + ".own-log"
        own_log.sign(log, pkg, own_log_dir, names)
        print(f"also made {pkg}, the log signed in chunks by the robot's key (not needed by the site).")


def check(home, folder, contact_pin):
    find_tet_cli()
    d = ready_key(home)
    if not contact_pin:  # without it any key's countersign would pass as the contact's
        raise Stop("give --contact-pin <the device.pin the contact gave you>: without it nobody can tell whose countersign this is.")
    rc, text = jobrecord.check(folder, os.path.join(d, "device.pin"), contact_pin, os.path.join(d, "chain.json"))
    sys.stdout.write(text)
    return rc


def parse(argv):
    flags = {"start": (), "record": ("--job", "--robot", "--site", "--out", "--own-log"), "check": ("--contact-pin",)}
    if not argv or argv[0] not in flags:
        raise Stop(f"say what to do: {ME} start, {ME} record <log file>, or {ME} check <record folder>.")
    cmd, pos, opts, it = argv[0], [], {}, iter(argv[1:])
    for a in it:
        if a in flags[cmd] + ("--home",):
            v = next(it, None)
            if v is None or a in opts:
                raise Stop(f"{a} takes one value, once: type it again with one.")
            opts[a] = v
        elif a.startswith("--"):
            raise Stop(f"{a} is not something {cmd} takes; it takes {', '.join(flags[cmd] + ('--home',))}.")
        else:
            pos.append(a)
    if len(pos) != (0 if cmd == "start" else 1):
        raise Stop({"start": "start takes nothing after it.", "record": "record takes one log file: record <log file>.",
                    "check": "check takes one folder: check <record folder>."}[cmd])
    return cmd, pos, opts


def main(argv=None, ask=None):
    argv = sys.argv[1:] if argv is None else argv
    if ask is None and sys.stdin.isatty():
        ask = input
    try:
        cmd, pos, o = parse(argv)
        home = o.get("--home", HOME)
        if cmd == "start":
            start(home)
            return 0
        if cmd == "record":
            names = {k: o.get("--" + k) for k in ("job", "robot", "site")}
            record(home, pos[0], names, o.get("--out"), o.get("--own-log"), ask)
            return 0
        return check(home, pos[0], o.get("--contact-pin"))
    except Stop as e:
        print(f"NOT DONE: {e}")
    except (tp.Refused, nb.Fail, kit.Fail) as e:  # the tools' own sentence, which names the file; ToolFault included
        print(f"NOT DONE: {kit.shown(str(e))}")
        print("Nothing was sent anywhere. Fix that one thing and run the same command again.")
    return 2


if __name__ == "__main__":
    sys.exit(main())
