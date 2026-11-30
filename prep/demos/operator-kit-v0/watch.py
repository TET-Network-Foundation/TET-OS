#!/usr/bin/env python3
"""Simulation, design sketch. The watcher: signs each finished job log in ONE folder, once.

    python3 watch.py <logs folder> --notebook <operator notebook> --outbox <folder> [--max-per-pass N]
                     [--every S] [--passes K]

It reads log files that the operator's own software writes; it does not reach into a robot. For each
finished log it makes the job record with the existing signing path, `jobrecord.py make` (the operator's
notebook signs through tet-cli, both halves; the v0.4 job record the console checks), into
<outbox>/<the log's SHA-256>-<log name>/. No new cryptography and no new format.

Finished, the rule: a `*.log` file is signed only when (1) its last line is the whole line
`<ms> job <id> end` and (2) its size, modification time and inode are the same as on the previous pass.
A log still being written fails (1) until its end line is there, and (2) on the pass where it grew. The
bytes signed are one read of the file, copied into a private scratch folder first, so a write after
the check cannot reach the signed copy.

Once only: a log whose SHA-256 is on the watcher's own list is never signed again, across passes and
restarts. The list (<outbox>.watcher-list.json, beside the outbox) names each record the watcher made and is
signed with the notebook's key; an outbox entry not on it is named on a line and never counted as signed, and a
list changed since the watcher wrote it (or that does not check at start) stops all signing until a person looks. The outbox is opened once at start, like
the folder: moved or replaced later, a pass says so and signs nothing; removed, the pass stops with a line.
A record is made in <outbox>/.part-<name> and renamed to its name through the handle only when whole. Only
the one record being made inside the current pass is the watcher's work in progress, known from memory, never
from a name: every other outbox entry not on the list, a .part- name included (a stop during signing leaves
one), is foreign. A foreign entry is named on a line and never renamed, signed, counted or removed; a log
whose record name or working name it holds is not signed until a person moves it out. An entry
<SHA-256>-<x> that is not a whole record is named on a line the same way.

Bounded: at most --max-per-pass files (default 50) are opened in one pass, in name order, going on from
where the last pass stopped. The bound is printed at start, and a pass that did not reach every file
says how many it left. A folder of more than MAX_LISTED entries is not scanned at all, and says so.
One line per record made; a refusal is one line too.
"""

import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "two-party-v0", "countersign"))
import jobrecord as jr  # noqa: E402

MAX_LISTED = 10000
DEFAULT_MAX = 50
END_LINE = re.compile(rb"[0-9]{1,15} job [A-Za-z0-9-]{1,32} end\n")  # the kit's job end line, whole
PART = ".part-"  # a record being made; renamed to <SHA-256>-<name> when whole
LOG_NAME = re.compile(r"[A-Za-z0-9._-]{1,100}\.log")
LIST_TAG = "tet-demo/watcher-list/v0"  # the kind tag inside the list; checked before use
LIST_TYPE = "application/vnd.tet.demo-watcher-list-v0"
MAX_RECORDS = MAX_LISTED  # records on the list; at the bound signing stops with a line
CHANGED = "was changed since this watcher wrote it"
MAX_LIST_FILE = 4 << 20  # MAX_RECORDS entries of about 170 bytes, base64 in an envelope
HEX64 = re.compile(r"[0-9a-f]{64}")


def list_payload(outbox, listed):
    """The bytes the watcher signs: its outbox and every record it made there, as (SHA-256, log name)."""
    return json.dumps({"v": LIST_TAG, "outbox": outbox, "signed": sorted(listed)}, separators=(",", ":"),
                      sort_keys=True).encode()


def list_problem(payload, outbox):
    """Why payload is not a list for this outbox, or None; it must also serialize back to the same bytes."""
    try:
        o = json.loads(payload)
    except ValueError:
        return "is not JSON"
    if not isinstance(o, dict) or o.get("v") != LIST_TAG:
        return f"is not a {LIST_TAG} list"
    if o.get("outbox") != outbox:
        return f"is the list of another outbox ({o.get('outbox')!r})"
    sig = o.get("signed")
    if not isinstance(sig, list) or not all(isinstance(e, list) and len(e) == 2 and all(isinstance(x, str) for x in e)
                                            and HEX64.fullmatch(e[0]) and LOG_NAME.fullmatch(e[1]) for e in sig):
        return "holds an entry that is not [SHA-256, log name]"
    if list_payload(outbox, [tuple(e) for e in sig]) != payload:
        return "is not written the way this watcher writes it"
    return None


def last_line(b):
    i = b.rfind(b"\n", 0, len(b) - 1)
    return b[i + 1:]


def finished(b):
    """Rule (1): the file ends with a whole job end line."""
    return b.endswith(b"\n") and END_LINE.fullmatch(last_line(b)) is not None


class Watcher:
    def __init__(self, folder, notebook, outbox, max_per_pass=DEFAULT_MAX, out=print):
        if max_per_pass < 1:
            raise SystemExit("--max-per-pass must be at least 1")
        self.folder, self.notebook, self.outbox = folder, notebook, outbox
        self.max, self.out = max_per_pass, out
        self.seen = {}    # name -> (size, mtime_ns, ino) on the previous pass: rule (2)
        self.cursor = ""  # the last name opened; the next pass goes on after it
        # the folder is opened once, not through a link, and every later read goes through this handle: a
        # folder swapped for a link (or another folder) later is never read; the pass says so instead
        try:
            self.dir = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        except OSError as e:
            raise SystemExit(f"{folder}: cannot be watched ({e.strerror}); give a folder, not a link")
        os.makedirs(outbox, exist_ok=True)
        try:
            self.obox = os.open(outbox, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        except OSError as e:
            raise SystemExit(f"{outbox}: cannot be the outbox ({e.strerror}); give a folder, not a link")
        try:  # one watcher per outbox: a second one would take the first one's work for a stopped one
            fcntl.flock(self.obox, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit(f"{outbox}: another watcher is already using this outbox; stop it first (one watcher per outbox)")
        # the watcher trusts only what it wrote: the records it made are on a list it signs with the notebook's
        # key, kept beside the outbox; an outbox entry not on it is never counted as signed
        self.where = os.path.realpath(outbox)
        self.list_path = os.path.normpath(outbox) + ".watcher-list.json"
        self.listed, self.held, self.halt, self.dirty = set(), None, None, False
        self.told = set()  # names already given a "not signed" line for their name or kind; shortcut: grows with
        # distinct names seen, fine for a sketch's folder; bound it when a folder may see millions of names
        out(f"watching {folder}: at most {self.max} files per pass (effective bound {self.max}); "
            f"a folder of more than {MAX_LISTED} entries is not scanned; records go to {outbox}")
        self.open_list(out)

    def read_list(self):
        """The list file's bytes as they are now, or None when there is none; never through a link."""
        try:
            fd = os.open(self.list_path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError:
            return None
        with os.fdopen(fd, "rb") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                raise OSError(0, "not a plain file")
            return f.read(MAX_LIST_FILE + 1)

    def stop_signing(self, why, out=None):
        self.halt = why
        (out or self.out)(f"outbox: the list of records this watcher signed ({self.list_path}) {why}; nothing more is "
                          f"signed until a person looks at the outbox and the list, then restarts the watcher")

    def open_list(self, out):
        try:
            b = self.read_list()
        except OSError as e:
            return self.stop_signing(f"cannot be read ({e.strerror})", out)
        if b is None:
            # a first start: no record in the outbox is this watcher's yet. shortcut: the list's freshness is not
            # checked; upgrade before the watcher leaves the sketch
            return
        try:
            if len(b) > MAX_LIST_FILE:
                raise jr.Refused(f"is over {MAX_LIST_FILE >> 20} MiB")
            payload = jr.base64.b64decode(jr.nb.parse_env(jr.tp.parse_envelope(b, "the list"))["payload"], validate=True)
            # the signature first: only bytes the notebook's key signed are parsed as a list
            why = jr.envelope_problem(payload, b, LIST_TYPE, jr.tp.pin_of(self.notebook),
                                      jr.tp.notebook_chain(self.notebook), "the list") or list_problem(payload, self.where)
        except (jr.Refused, jr.nb.Fail, OSError, ValueError, KeyError, TypeError, RecursionError) as e:
            why = str(e)
        if why:
            return self.stop_signing(f"is not one this watcher signed ({why})", out)
        self.listed, self.held = {tuple(e) for e in json.loads(payload)["signed"]}, b
        if len(self.listed) >= MAX_RECORDS:  # a restart at the bound signs nothing more
            self.stop_signing(f"holds {MAX_RECORDS} records, the bound of this sketch", out)

    def write_list(self):
        """Sign the list with the notebook's key, write it next to the outbox in one rename. False and a line when not."""
        t = tempfile.mkdtemp(prefix="watch-list-")
        try:
            p = os.path.join(t, "list")
            with open(p, "wb") as f:
                f.write(list_payload(self.where, self.listed))
            jr.nb.sign(jr.tp.cli(), self.notebook, p, LIST_TYPE, out=p + ".sig.json")
            with open(p + ".sig.json", "rb") as f:
                b = f.read(MAX_LIST_FILE + 1)
            if len(b) > MAX_LIST_FILE:
                raise jr.Refused(f"the signed list is over {MAX_LIST_FILE >> 20} MiB")
            try:
                now = self.read_list()
            except OSError as e:
                now = e
            if now != self.held:  # changed since this watcher wrote it: not written over
                self.stop_signing(CHANGED)
                return False
            fd, tmp = tempfile.mkstemp(dir=os.path.dirname(self.list_path), prefix=os.path.basename(self.list_path) + ".new-")
            with os.fdopen(fd, "wb") as f:
                f.write(b)
            os.rename(tmp, self.list_path)
            self.held = b
            return True
        except (subprocess.TimeoutExpired, jr.Refused, jr.nb.Fail, OSError) as e:
            self.out(f"outbox: the list of records this watcher signed could not be written ({e}); tried again next pass")
            return False
        finally:
            shutil.rmtree(t)

    def close(self):
        os.close(self.obox)  # also lets the outbox go to the next watcher
        os.close(self.dir)

    def tell_once(self, name, why):
        if name not in self.told:
            self.told.add(name)
            self.out(f"not signed: {name!r}: {why}")

    def whole(self, n):
        """A record folder with every file make writes, the log copy last: by its files, not checked here."""
        log = n[65:]
        try:
            if not (LOG_NAME.fullmatch(log) and stat.S_ISDIR(os.lstat(n, dir_fd=self.obox).st_mode)):
                return False
            return all(stat.S_ISREG(os.lstat(os.path.join(n, f), dir_fd=self.obox).st_mode)
                       for f in sorted(jr.OWN_FILES) + [log])
        except FileNotFoundError:
            return False

    def signed(self, digest, name):
        """True when this log must not be signed now: a whole record for it is in the outbox, or an entry by
        its SHA-256 that is not one (that is named on a line). Only a record on the watcher's own list counts."""
        if any(d == digest for d, _ in self.listed):
            return True
        for n in os.listdir(self.obox):  # a working name here is not this pass's: this process makes one at a time
            if n.startswith((digest + "-", PART + digest + "-")):
                if not n.startswith(PART) and not self.whole(n):
                    self.out(f"not signed: {name}: the outbox holds {n!r}, which is not a whole record; "
                             f"move it out of the outbox and this log is signed")
                else:
                    self.out(f"not signed: {name}: the outbox holds {n!r}, which this watcher did not make; it is not "
                             f"counted as signed: move it out of the outbox and this log is signed")
                return True
        return False

    def one_pass(self):
        """One scan. Returns the number of records made. A file system error ends the pass with a line, never
        the watcher: the next pass tries again."""
        try:
            return self.scan()
        except OSError as e:
            self.out(f"pass: stopped early ({e.strerror}); the next pass tries again")
            return 0

    def scan(self):
        try:
            now, held = os.lstat(self.folder), os.fstat(self.dir)
        except FileNotFoundError:
            now = held = None
        if now is None or (now.st_dev, now.st_ino) != (held.st_dev, held.st_ino):
            self.out(f"pass: {self.folder} is no longer the folder watched at start (moved, removed or replaced); not scanned")
            return 0
        now, held = os.lstat(self.outbox), os.fstat(self.obox)  # removed: OSError, the pass stops with a line
        if (now.st_dev, now.st_ino) != (held.st_dev, held.st_ino):
            self.out(f"pass: {self.outbox} is no longer the outbox opened at start (moved or replaced); nothing signed")
            return 0
        if self.halt is None:
            try:
                now = self.read_list()
            except OSError as e:
                now = e
            if now != self.held:
                self.stop_signing(CHANGED)
        if self.dirty and self.halt != CHANGED:  # a list not yet written is tried again after the bound stops signing too
            self.dirty = not self.write_list()
        if self.halt is not None:
            return 0
        with os.scandir(self.obox) as it:
            for i, e in enumerate(it):
                if i >= MAX_LISTED:
                    self.out(f"pass: {self.outbox} holds more than {MAX_LISTED} entries; nothing signed")
                    return 0
                n = e.name
                if n.startswith(PART):  # named before this pass makes anything: none is this process's own work
                    self.tell_once(n, "has the name of a record being made, but this watcher did not start it in this "
                                      "pass; it is not counted as signed, moved or removed (a stop while signing leaves "
                                      "one): move it out of the outbox")
                elif (n[:64], n[65:]) not in self.listed:
                    self.tell_once(n, "is in the outbox but was not made by this watcher; it is not counted as signed")
        names = []
        with os.scandir(self.dir) as it:
            for e in it:
                if len(names) >= MAX_LISTED:
                    self.out(f"pass: {self.folder} holds more than {MAX_LISTED} entries; not scanned")
                    return 0
                names.append(e.name)
        logs = sorted(n for n in names if LOG_NAME.fullmatch(n))
        for n in names:
            if n.lower().endswith(".log") and not LOG_NAME.fullmatch(n):
                self.tell_once(n, "a log name is letters a-z or A-Z, digits, '.', '_' or '-', at most 100 characters, "
                                  "ending in .log; rename it to be signed")
        start = next((i for i, n in enumerate(logs) if n > self.cursor), 0)
        order = logs[start:] + logs[:start]
        todo, rest = order[:self.max], len(order) - min(len(order), self.max)
        made = 0
        for name in todo:
            if self.halt is not None:  # stopped during this pass (the list changed, or the bound): no more signing
                break
            self.cursor = name
            made += self.consider(name)
        if rest:
            self.out(f"pass: looked at {len(todo)} of {len(logs)} logs (bound {self.max}); {rest} left for the next pass")
        return made

    def consider(self, name):
        try:
            st = os.lstat(name, dir_fd=self.dir)
        except OSError:
            return 0
        if stat.S_ISLNK(st.st_mode):
            self.tell_once(name, "is a link; only a plain file is signed")
            return 0
        if not stat.S_ISREG(st.st_mode):
            return 0
        if st.st_nlink != 1:  # a hard link can name a file outside the folder; lstat cannot tell which name is its own
            self.out(f"not signed: {name}: has {st.st_nlink} names (hard links); a log must have one")
            return 0
        ident = (st.st_size, st.st_mtime_ns, st.st_ino)
        before, self.seen[name] = self.seen.get(name), ident
        if before != ident:  # rule (2): new or changed since the last pass; look again next pass
            return 0
        if st.st_size > jr.MAX_LOG:
            self.out(f"not signed: {name}: over {jr.MAX_LOG >> 20} MiB")
            return 0
        # opened without following a link and without blocking, then judged again by what was opened: a
        # file swapped in after lstat (a link out of the folder, a FIFO) is not read
        try:
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=self.dir)
        except OSError as e:
            self.out(f"not signed: {name}: could not be opened ({e.strerror})")
            return 0
        fst = os.fstat(fd)
        if not stat.S_ISREG(fst.st_mode) or fst.st_nlink != 1 or (fst.st_size, fst.st_mtime_ns, fst.st_ino) != ident:
            os.close(fd)
            self.out(f"not signed: {name}: changed while being opened")
            return 0
        with os.fdopen(fd, "rb") as f:
            b = f.read(jr.MAX_LOG + 1)
        if len(b) != st.st_size or not finished(b):  # rule (1), on the bytes read now
            return 0
        digest = hashlib.sha256(b).hexdigest()
        if self.signed(digest, name):  # once only
            return 0
        scratch = tempfile.mkdtemp(prefix="watch-")
        try:
            copy = os.path.join(scratch, name)
            with open(copy, "wb") as f:
                f.write(b)
            final = f"{digest}-{name}"
            dest = os.path.join(self.outbox, final)
            try:
                jr.make(self.notebook, copy, f"job log {name}", os.path.join(self.outbox, PART + final))
            except subprocess.TimeoutExpired:  # tet-cli gave no answer in time: this log waits for a later pass
                self.out(f"not signed: {name}: the signing tool took too long and was stopped; tried again next pass")
                return 0
            except jr.tp.ToolFault as e:  # a tool fault says nothing about the log: no folder is left, so it waits
                self.out(f"not signed: {name}: {e}; tried again next pass")
                return 0
            except (jr.Refused, jr.nb.Fail, OSError) as e:
                self.out(f"not signed: {name}: {e}")
                return 0
        finally:
            shutil.rmtree(scratch)
        try:  # an entry planted under the record's name during make is not replaced; shortcut: lstat then rename
            # leaves a short window (macOS has no rename-no-replace in Python); upgrade before leaving the sketch
            os.lstat(final, dir_fd=self.obox)
            self.out(f"not signed: {name}: the outbox holds {final!r}, which this watcher did not make; it is not "
                     f"counted as signed: move it out of the outbox and this log is signed ({PART + final!r}, made in "
                     f"this pass, is left beside it)")
            return 0
        except FileNotFoundError:
            pass
        try:  # through the handle: an outbox moved or replaced during make is not where the record lands
            os.rename(PART + final, final, src_dir_fd=self.obox, dst_dir_fd=self.obox)
        except OSError as e:
            self.out(f"not signed: {name}: the outbox changed while it was being signed ({e.strerror}); "
                     f"{PART + final} may be left in the folder now at {self.outbox}")
            return 0
        self.listed.add((digest, name))
        self.out(f"signed: {name} sha256 {digest} -> {dest}")
        self.dirty = not self.write_list()  # not written: kept here, so this run signs no log twice, and tried again next pass
        if len(self.listed) >= MAX_RECORDS:
            self.stop_signing(f"holds {MAX_RECORDS} records, the bound of this sketch")
        return 1


def main(argv=None):
    ap = argparse.ArgumentParser(description="Sign each finished job log in one folder, once.")
    ap.add_argument("folder")
    ap.add_argument("--notebook", required=True)
    ap.add_argument("--outbox", required=True)
    ap.add_argument("--max-per-pass", type=int, default=DEFAULT_MAX)
    ap.add_argument("--every", type=float, default=2.0, help="seconds between passes")
    ap.add_argument("--passes", type=int, default=0, help="stop after this many passes (0: run until Ctrl-C)")
    a = ap.parse_args(argv)
    if not os.path.isdir(a.folder):
        raise SystemExit(f"{a.folder}: not a folder")
    w = Watcher(a.folder, a.notebook, a.outbox, a.max_per_pass, out=lambda s: print(s, flush=True))
    n = 0
    try:
        while True:
            w.one_pass()
            n += 1
            if a.passes and n >= a.passes:
                return 0
            time.sleep(a.every)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
