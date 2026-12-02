#!/usr/bin/env python3
"""The operator's one command. Simulation, design sketch: not a format. Test keys only.

    bash tet.sh start
    bash tet.sh record <log file> [--job J] [--robot R] [--site S] [--out <folder>] [--own-log <robot folder>]
    bash tet.sh check <record folder> --contact-pin <file>

tet.sh starts this file with Ctrl-C ignored, so Ctrl-C during Python's own startup prints nothing; the first lines
below take Ctrl-C over. Started as python3 tet_operator.py, Ctrl-C in the first milliseconds can print Python's
traceback: Python checks for it before this file's first line runs.

start   finds tet-cli, makes the operator's key folder if there is none, and prints the pin to give the site.
record  makes the record the site countersigns from one finished-job log (jobrecord.py make), and says
        which folder to send. --own-log also writes the chunked own-log package (own_log.py sign) beside it.
check   checks the countersigned record against the operator's own pin and chain and the contact's pin (jobrecord.py check).

Nothing is exported: tet-cli is the ready-made one beside this file when present, else the one built in
this repository (TET_CLI, when set, comes first), and the chain is the product folder's. Everything is kept
in one folder, ~/record (--home to change it); deleting it removes all of it, the key included.
"""

import os
import _signal as signal  # the C module, already loaded: `import signal` runs Python code where Ctrl-C printed a traceback
import sys

STOPPED = "\nNOT DONE: stopped before the end; nothing half-made was left. Run the same command again to do it."


def _stopped_early(*_):
    print(STOPPED, flush=True)
    os._exit(130)  # nothing is made before main() takes Ctrl-C over, so there is nothing to clean up


signal.signal(signal.SIGINT, _stopped_early)  # first, before the imports below: Ctrl-C in them would print a traceback

import contextlib  # noqa: E402
import json  # noqa: E402
import platform  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import stat  # noqa: E402
import subprocess  # noqa: E402
import traceback  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "operator-kit-v0"), os.path.join(HERE, "..", "two-party-v0", "countersign")]
import jobrecord  # noqa: E402
import own_log  # noqa: E402
from run_e2e import CHAIN  # noqa: E402

kit, tp, nb = own_log.kit, jobrecord.tp, jobrecord.nb
HOME = os.path.join(os.path.expanduser("~"), "record")
ME = f"bash {os.path.relpath(os.path.join(HERE, 'tet.sh'))}"  # the command to type, from where the person is
READY_MADE = os.path.join(HERE, f"tet-cli-macos-{platform.machine()}")  # the names tet-cli/prebuilt/README.md gives
PROBE_S = 10  # seconds for tet-cli --version, which answers in well under one


class Stop(Exception):
    """One sentence a person can act on: what is wrong and what to do next. `raw`, when set, is the lower
    tool's own text: it is kept in <home>/problem.txt and never printed."""

    def __init__(self, sentence, raw=None):
        super().__init__(sentence)
        self.raw = raw


PROBLEM = "problem.txt"
AGAIN = "then run the same command again."
SEND = "its own words are in {problem}: send us that file."
# What the lower tools (jobrecord, notebook, kit, own_log, twoparty) say, in this tool's words, by the step that
# called them: (step, pattern in their text, our sentence). The first match wins; FALLBACK covers the rest.
SAID = [
    ("key", r"wider than 0600|readable by others", "your key file {key} can be read by others: type chmod 600 {key}, " + AGAIN),
    ("key", r"symbolic link|not a regular file|owned by another user|changed while",
     "{key} is not a plain file of your own (a link, a folder, or another user's): put your own device.key there, " + AGAIN),
    ("key", r"12- or 24-word|larger than", "{key} holds no key: put back the device.key you saved, or move {d} away and run start for a new key."),
    ("key", r"chain\.json: ", "{d}/chain.json is not one this tool wrote: move it out of {d} (the tool writes a new one), " + AGAIN),
    ("names", r"the (job|robot|site) name is not given",
     'the {0} name is not given; add --{0} "<name>" (or run record in Terminal, and it asks for it).'),
    ("names", r"the (job|robot|site) name must be",
     "the {0} name must be 1 to " + str(own_log.MAX_NAME) + " printable characters with no space at either end: type it again."),
    ("record", r"log\.name is not a plain file name",
     "the log's file name {name} holds a character this tool does not take (it takes letters, digits, dot, dash and "
     "underscore; no spaces): copy the log under a name like job-12.ulg and record the copy."),
    ("record", r"is the name of a file the hand-over folder holds",
     "the log's file name {name} is one the record folder uses itself: copy the log under another name, like job-12.ulg, and record the copy."),
    ("record", r"MiB, the bound", "the log is over " + str(jobrecord.MAX_LOG >> 20) + " MiB, more than this version takes: "
     "tell us its size and format."),
    ("record", r"^record: summary", "the job, robot and site names go into the record in plain letters, digits and single spaces "
     "(no accents, no other scripts): type them again that way."),
    ("record", r"^node was not found|build_page\.mjs \(node\)", "record needs node 20 or later to write the page the site opens: check-my-computer.sh (INSTALL.md item 2) says where to get it; " + AGAIN),
    ("own-log", r"exists; sign writes", "the record {out} is made and ready to send; the own-log package was not, because "
     "{out}.own-log exists already: move that away and run record again with a new --out."),
    ("pin", r"missing", "{cpin} was not found: give the device.pin file the contact sent you, with --contact-pin <file>."),
    ("pin", r"is not a pin file", "{cpin} is not a pin file (two lines, tet-ed25519:... and tet-mldsa44:...): "
     "ask the contact to send their device.pin again and give that file with --contact-pin."),
    ("pin", r"hard link|^inside$", "{cpin} is inside the record folder, or may be: keep a plain copy of the contact's pin "
     "outside it (in {home}, for example) and give that copy with --contact-pin."),
    ("pin", r"holds more than", "{folder} holds more files than this version looks through: give the folder record made, "
     "with only countersigned.json added."),
    ("check", r"^NOT CHECKED: expected the record folder",
     "NOT CHECKED: {folder} is not a record folder (the one record made, that holds record.bin): give that folder; record printed its name."),
    ("check", r"^NOT CHECKED", "NOT CHECKED: {folder} could not be read as a record folder; " + SEND),
    ("check", r"no countersigned\.json", "no countersigned.json in {folder} yet: put the file the contact sent back into that folder, "
     "then run check again."),
    ("check", r"countersigned files", "{folder} holds more than one countersigned file: keep only the one the contact sent back, "
     "then run check again."),
    ("check", r"over other bytes than record\.bin", "the countersigned file was made for another record, not this one: put it into the "
     "folder it was made from, or ask the contact to countersign this one."),
    ("check", r"is not a tet-demo/countersigned", "the countersigned file is not one the countersign page makes: ask the contact to "
     "countersign again with countersign.html from this folder and send back countersigned.json."),
    ("check", r"not --pin-contact", "the countersign was made with another key than the pin in {cpin}: ask the contact whether that pin "
     "is theirs; until it matches, this record is not countersigned by them."),
    ("check", r"made with the operator's key", "the countersign was made with your own key, not the contact's: the contact countersigns "
     "with their own key; send them the folder again."),
    ("check", r"^operator: (the record names another operator|the record names .* as its operator|(its ML-DSA-44 half is )?signed by .*, not the pinned)",
     "this record was made with another key than yours in {d}: check it with --home <the folder whose key made it>."),
    ("check", r"^log: .* is not the one signed", "the log in {folder} is not the one the record was made from: put that one back, "
     "then run check again."),
    ("check", r"^log: .* could not be read", "the log the record names is missing from {folder} or cannot be read: put back the copy "
     "record made, then run check again."),
]
FALLBACK = {
    "key": "your key in {d} could not be used; " + SEND,
    "names": "the job, robot or site name was not taken; " + SEND,
    "record": "the record could not be made; nothing was sent anywhere; " + SEND,
    "own-log": "the record {out} is made and ready to send; the own-log package was not; " + SEND,
    "pin": "{cpin} could not be read as the contact's pin ({problem} says why): give the device.pin file the contact sent you.",
    "check": "a problem this tool has no plain words for yet; " + SEND,
    "any": "the tool stopped on something it has no plain words for yet; nothing was sent anywhere; " + SEND,
}


def said(step, raw, **ctx):
    """Our sentence for a lower tool's `raw` text at `step`; `raw` itself never reaches the screen."""
    for s, pattern, sentence in SAID:
        m = re.search(pattern, raw) if s == step else None
        if m:
            return sentence.format(*m.groups(), **ctx)
    return FALLBACK[step].format(**ctx)


def lower(step, fn, *args, **ctx):
    """fn(*args), with a refusal from below turned into our sentence (ctx fills it in)."""
    try:
        return fn(*args)
    except (tp.Refused, nb.Fail, kit.Fail) as e:  # ToolFault included
        raise Stop(said(step, str(e), **ctx), raw=str(e)) from None


def keep(home, raw):
    """The lower tool's own words, for us: <home>/problem.txt, readable by this user only."""
    try:
        os.makedirs(home, mode=0o700, exist_ok=True)
        with open(os.open(os.path.join(home, PROBLEM), os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600), "w") as f:
            f.write(raw)
    except OSError:  # a --home that is a file, read-only, or a linked problem.txt: say so, never a traceback
        print(f"NOT DONE: {home}/{PROBLEM} could not be written: give --home a folder of your own that you can write in, "
              f"then run the same command again.")


def find_tet_cli():
    """(path, which one) and puts the path in TET_CLI for every tool below; Stop when there is none."""
    if os.environ.get("TET_CLI"):
        path, which = kit.tetcli_path.tet_cli(), "the one TET_CLI names"
    elif os.path.lexists(READY_MADE):
        path, which = READY_MADE, "the ready-made one beside this tool"
    else:
        path, which = os.path.join(kit.tetcli_path.ROOT, "target", "release", "tet-cli"), "the one built in this repository"
    if not os.path.isfile(path):
        raise Stop(f"tet-cli was not found: put the ready-made tet-cli-macos-{platform.machine()} from the zip back beside "
                   f"tet_operator.py ({HERE}); INSTALL.md item 3 says how to check it.")
    if not os.access(path, os.X_OK):
        raise Stop(f"tet-cli at {path} is not allowed to run (unzipping drops that): type chmod +x {path} once, then again.")
    try:  # a short first call: macOS can hold a downloaded tet-cli in silence far longer than any real call takes
        subprocess.run([path, "--version"], capture_output=True, timeout=PROBE_S)
        raw = None  # an exit that is not 0 (macOS killing it at once, too) is named by the call that needs it
    except subprocess.TimeoutExpired:
        raw = f"tet-cli --version: no answer within {PROBE_S} s"
    except OSError as e:
        raw = f"tet-cli --version: {e}"
    if raw:
        raise Stop(f"tet-cli did not answer (macOS may be holding or blocking it the first time it runs): FIRST-RUN-ON-A-MAC.md "
                   f"says what to click; then run the same command again.", raw=raw)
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
    key = os.path.join(d, "device.key")
    ctx = {"key": key, "d": d, "problem": os.path.join(home, PROBLEM)}
    if not os.path.isdir(d):
        raise Stop(f"there is no operator key in {home}: if you moved that folder, add --home <where it is now>; "
                   f"if you have no key yet, run {ME} start.")
    if not os.path.lexists(key):  # not "run start": start would come back here
        raise Stop(f"{d} holds no device.key: put your device.key back into it, or move {d} away and run {ME} start for a new key.")
    own_key_mode(key)
    lower("key", kit.check_key_file, key, **ctx)
    if not os.path.lexists(os.path.join(d, "chain.json")):  # a folder holding only what the page saved
        part = os.path.join(d, "chain.json.part")  # written whole, then named: a stop half-way leaves no empty chain.json
        with open(part, "w") as f:
            json.dump({"chain_id": CHAIN["TET_CHAIN_ID"], "genesis_hash": CHAIN["TET_GENESIS_HASH"]}, f)
        os.rename(part, os.path.join(d, "chain.json"))
        print(f"{d} had no chain.json; wrote the product folder's chain there.")
    lower("key", tp.notebook_chain, d, **ctx)
    try:  # the reader check uses, so start and check agree on a linked or odd device.pin
        pin = tp.read_input(os.path.join(d, "device.pin"), "device.pin", "pin")
    except tp.Refused:
        pin = None
    if not pin or lower("key", nb.derive_pin, kit.tetcli_path.tet_cli(), d, **ctx) != tuple(pin):
        raise Stop(f"{d}/device.pin does not name the key in device.key: save the device.pin made with that key "
                   f"beside it (the file itself, not a link), or move {d} away and run start again for a new key.")
    return d


def start(home):
    print("Checking that tet-cli runs. The first time, macOS may hold it for some seconds, or stop it and show a window "
          "about it: FIRST-RUN-ON-A-MAC.md says what to do.", flush=True)
    path, which = find_tet_cli()
    print(f"tet-cli: {which} ({path})")
    d = key_folder(home)
    if not os.path.lexists(d):
        os.makedirs(home, mode=0o700, exist_ok=True)
        part = d + ".part"  # the key is made here and moved to d whole: a stop half-way (Ctrl-C) leaves no half a key
        shutil.rmtree(part, ignore_errors=True)  # this tool's own, left by a run that was killed; never a key in use
        try:
            r = subprocess.run([sys.executable, tp.NOTEBOOK, "--tet-cli", path, "init", "--dir", part],
                               capture_output=True, text=True, env={**os.environ, **CHAIN})
            if r.returncode == 0:
                os.rename(part, d)
        finally:
            shutil.rmtree(part, ignore_errors=True)
        if r.returncode != 0:
            raise Stop(f"the key could not be made; nothing to undo. If macOS showed a window about tet-cli, "
                       f"FIRST-RUN-ON-A-MAC.md says what to click; then run start again. If it says the same, "
                       + SEND.format(problem=os.path.join(home, PROBLEM)), raw=r.stderr)
        print(f"made your key in {d}. It stays on this computer; nobody else needs it.")
    d = ready_key(home)
    with open(os.path.join(d, "device.pin")) as f:
        pin = f.read()
    print(f"Give the site's contact your pin, the two lines below (or the file {d}/device.pin):")
    print(pin.rstrip("\n"))
    print("They compare it with the pin the record shows before they countersign.")
    print(f"For their own check in the page (optional), also give them {d}/chain.json.")
    print(f"Everything is in {home}: deleting that folder removes it all, your key too.")
    print(f"Next, when a job is finished: {ME} record <its log file>")


def record(home, log, names, out, own_log_dir, ask):
    find_tet_cli()
    d = ready_key(home)
    if not os.path.isfile(log):
        raise Stop(f"{log} is not a file: give the finished-job log file itself (dragging it into Terminal types its path).")
    if not os.access(log, os.R_OK):
        raise Stop(f"{log} cannot be read by you: copy it somewhere you can read it (or ask whoever owns it), then record the copy.")
    if os.path.getsize(log) == 0:  # a record of nothing would still end "both keys signed"
        raise Stop(f"{log} is empty (0 bytes), so a record of it would say nothing about the job: give the log of a finished "
                   f"job, or wait until the robot's software has finished writing it.")
    problem = os.path.join(home, PROBLEM)
    names = lower("names", own_log.ask_names, names, ask, problem=problem)
    out = out or os.path.join(home, "to-send", os.path.basename(log) + ".record")
    if os.path.lexists(out):
        raise Stop(f"{out} exists already: give --out <new folder>, or move that one away.")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    lower("record", jobrecord.make, d, log, f"job {names['job']}, robot {names['robot']}, site {names['site']}", out,
          name=os.path.basename(log), problem=problem)
    print(f"made {out}")
    print(f"Send the whole folder {out} to the site's contact (zip it and email it, or a USB stick).")
    print("They open countersign.html in it, countersign, and send back countersigned.json and their device.pin.")
    print(f"Put countersigned.json into {out}, then run: {ME} check {out} --contact-pin <their device.pin>")
    if own_log_dir:
        pkg = out + ".own-log"
        lower("own-log", own_log.sign, log, pkg, own_log_dir, names, out=out, problem=problem)
        print(f"also made {pkg}, the log signed in chunks by the robot's key (not needed by the site).")


HEAD = re.compile(r"(FROM|CHAIN|RECORD|OPERATOR|CONTACT|LOG|VERDICT): |Shows:$|What a pass would show:$|Does not show:$|  - ")


def check(home, folder, contact_pin):
    find_tet_cli()
    d = ready_key(home)
    if not contact_pin:  # without it any key's countersign would pass as the contact's
        raise Stop("give --contact-pin <the device.pin the contact gave you>: without it nobody can tell whose countersign this is.")
    ctx = {"cpin": contact_pin, "folder": folder, "d": d, "home": home, "problem": os.path.join(home, PROBLEM)}
    pin = lower("pin", tp.read_input, contact_pin, "the contact's pin", "pin", **ctx)
    if tuple(pin) == tuple(tp.read_input(os.path.join(d, "device.pin"), "device.pin", "pin")):
        raise Stop(f"{contact_pin} is your own pin, not the contact's: give the device.pin the contact sent you.")
    if os.path.isdir(folder) and lower("pin", tp.given_inside, contact_pin, folder, "--contact-pin", **ctx):
        raise Stop(said("pin", "inside", **ctx))
    rc, text = jobrecord.check(folder, os.path.join(d, "device.pin"), contact_pin, os.path.join(d, "chain.json"))
    if rc != 0:
        keep(home, text)
    shown = []
    for line in text.splitlines():  # the check's own lines pass; each problem line is said in our words
        line = line if HEAD.match(line) else ("  " if line.startswith("  ") else "") + said("check", line.strip(), **ctx)
        line = line.replace("NOT VALID: ? ?", "NOT VALID: no key could be read from the countersigned file")
        if line not in shown:
            shown.append(line)
    print("\n".join(shown))
    return rc


def parse(argv):
    flags = {"start": (), "record": ("--job", "--robot", "--site", "--out", "--own-log"), "check": ("--contact-pin",)}
    if "-h" in argv or "--help" in argv:
        return "help", [], {}
    if not argv or argv[0] not in flags:
        raise Stop(f"say what to do: {ME} start, {ME} record <log file>, or {ME} check <record folder>.")
    cmd, pos, opts, it = argv[0], [], {}, iter(argv[1:])
    for a in it:
        if a in flags[cmd] + ("--home",):
            v = next(it, None)
            if v is None or a in opts:
                raise Stop(f"{a} takes one value, once: type it again with one.")
            opts[a] = v if a in ("--job", "--robot", "--site") else os.path.expanduser(v)  # a quoted "~/..." too
        elif a.startswith("--"):
            raise Stop(f"{a} is not something {cmd} takes; it takes {', '.join(flags[cmd] + ('--home',))}.")
        else:
            pos.append(os.path.expanduser(a))
    if len(pos) != (0 if cmd == "start" else 1):
        raise Stop({"start": "start takes nothing after it.", "record": "record takes one log file: record <log file>.",
                    "check": "check takes one folder: check <record folder>."}[cmd])
    return cmd, pos, opts


def main(argv=None, ask=None):
    argv = sys.argv[1:] if argv is None else argv
    if ask is None and sys.stdin.isatty():
        ask = input
    home = HOME
    try:
        signal.signal(signal.SIGINT, signal.default_int_handler)  # from here Ctrl-C unwinds, so each step cleans up
        cmd, pos, o = parse(argv)
        home = o.get("--home", HOME)
        if cmd == "help":
            print(f"{ME} start\n{ME} record <log file> [--job J] [--robot R] [--site S] [--out <folder>] [--own-log <robot folder>]"
                  f"\n{ME} check <record folder> --contact-pin <their device.pin>\n"
                  "Each takes --home <folder> (~/record when not given). INSTALL.md has the steps.")
            return 0
        if cmd == "start":
            start(home)
        elif cmd == "record":
            names = {k: o.get("--" + k) for k in ("job", "robot", "site")}
            record(home, pos[0], names, o.get("--out"), o.get("--own-log"), ask)
        else:
            rc = check(home, pos[0], o.get("--contact-pin"))
            if rc:
                return rc
        with contextlib.suppress(OSError):  # an earlier run's words no longer apply once a run ends well
            os.remove(os.path.join(home, PROBLEM))
        return 0
    except (KeyboardInterrupt, EOFError):  # Ctrl-C anywhere, Ctrl-D at a question; each step leaves nothing half-made
        print(STOPPED)
        return 130
    except Stop as e:
        if e.raw is not None:
            keep(home, e.raw)
        print(f"NOT DONE: {kit.shown(str(e))}")
    except Exception:  # noqa: BLE001 - whatever else a lower tool raises: its words go to the file, never the screen
        keep(home, traceback.format_exc())
        print(f"NOT DONE: {said('any', '', problem=os.path.join(home, PROBLEM))}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
