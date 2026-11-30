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
Each record is made in a private folder created for it in the outbox,
.part-<random> (mode 0700, opened once, held by its handle), written and read back through the handle, and moved
into the outbox only when it holds exactly what was signed, in one step that fails if the record's name exists.
Every other outbox entry not on the list, a .part- name included (a stop during signing leaves one), is foreign:
named on a line and never renamed, signed, counted or removed; a log whose record name, or working name of earlier
versions (.part-<SHA-256>-<name>), it holds is not signed until a person moves it out. An entry <SHA-256>-<x> that
is not a whole record is named on a line the same way.

Bounded: at most --max-per-pass files (default 50) are opened in one pass, in name order, going on from
where the last pass stopped. The bound is printed at start, and a pass that did not reach every file
says how many it left. A folder of more than MAX_LISTED entries is not scanned at all, and says so.
One line per record made; a refusal is one line too.
"""

import argparse
import ctypes
import fcntl
import hashlib
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import types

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
HANDLE = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def _no_replace():
    """The system's rename that fails when the new name exists, between two folder handles; None when there is none.
    Python's os has no such call: macOS has renameatx_np(RENAME_EXCL), Linux renameat2(RENAME_NOREPLACE)."""
    try:
        libc = ctypes.CDLL(None, use_errno=True)
    except OSError:
        return None
    for fn, flag in (("renameatx_np", 0x4), ("renameat2", 0x1)):
        f = getattr(libc, fn, None)
        if f is not None:
            f.argtypes, f.restype = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint], ctypes.c_int
            return lambda sfd, src, dfd, dst: f(sfd, os.fsencode(src), dfd, os.fsencode(dst), flag)
    return None


RENAME_NO_REPLACE = _no_replace()


def move_no_replace(src_fd, src, dst_fd, dst):
    """Move src in the folder held by src_fd to dst in the folder held by dst_fd, in one step; FileExistsError if
    dst exists, and nothing is replaced."""
    if RENAME_NO_REPLACE(src_fd, src, dst_fd, dst) != 0:
        e = ctypes.get_errno()
        raise OSError(e, os.strerror(e))


def read_plain(name, dir_fd, cap):
    """The bytes of plain file `name` in the folder held by dir_fd, never through a link; OSError otherwise."""
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dir_fd)
    with os.fdopen(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise OSError(0, f"{name} is not a plain file")
        b = f.read(cap + 1)
    if len(b) > cap:
        raise OSError(0, f"{name} is over {cap >> 20} MiB")
    return b


def open_own(name, dir_fd):
    """A handle on the folder at `name`, which this process just made, or OSError when it is not an empty mode-0700
    folder of this user; such a folder swapped in between the two calls is let go untouched. An empty mode-0700 folder
    of this user swapped in cannot be told apart and is used (README, "Not defended")."""
    fd = os.open(name, HANDLE, dir_fd=dir_fd)
    st = os.fstat(fd)
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.geteuid() or stat.S_IMODE(st.st_mode) != 0o700 or os.listdir(fd):
        os.close(fd)
        raise OSError(0, "was replaced between being made and being opened")
    return fd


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
        if RENAME_NO_REPLACE is None:
            raise SystemExit("this system has no rename that refuses an existing name (renameatx_np or renameat2); "
                             "the watcher does not run without one")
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

    def drop(self, s):
        """Clear the private folder of this record through its handles; what cannot be cleared is left, with a line,
        and named as foreign by the next pass."""
        try:
            if s.rec is not None:
                for f in os.listdir(s.rec):
                    os.unlink(f, dir_fd=s.rec)
                os.rmdir("r", dir_fd=s.fd)
            if s.fd is not None:
                now, held = os.lstat(s.name, dir_fd=self.obox), os.fstat(s.fd)
                if (now.st_dev, now.st_ino) != (held.st_dev, held.st_ino):
                    raise OSError(0, "its name in the outbox is now another entry's")
                # shortcut: checked, then removed by its name (no call removes a folder by handle); an empty folder
                # swapped in between the two could be removed, nothing else. Fine for a sketch.
                os.rmdir(s.name, dir_fd=self.obox)
        except FileNotFoundError:
            self.out(f"outbox: the private folder {s.name!r} this watcher made was moved away; it is left where it is")
        except OSError as e:
            self.out(f"outbox: the private folder {s.name!r} this watcher made could not be cleared ({e.strerror or e}); "
                     f"it is left and named on the next pass")
        finally:
            for fd in (s.rec, s.fd):
                if fd is not None:
                    os.close(fd)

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
        mine = {f"{d}-{x}" for d, x in self.listed}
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
                elif n not in mine:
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
        s = types.SimpleNamespace(name=PART + secrets.token_hex(16), fd=None, rec=None)
        try:
            return self.make_and_move(name, b, digest, s)
        finally:
            self.drop(s)

    def make_and_move(self, name, b, digest, s):
        """Make the record in a private folder held by handle, check it there, then move it into the outbox in one
        step that refuses an existing name. 1 when it is in the outbox and listed, 0 and a line otherwise."""
        final = f"{digest}-{name}"
        dest = os.path.join(self.outbox, final)
        try:  # in the outbox, so the move stays on one disk; known from here on by its handle, never its name
            os.mkdir(s.name, 0o700, dir_fd=self.obox)
            s.fd = open_own(s.name, self.obox)
            os.mkdir("r", 0o700, dir_fd=s.fd)
            s.rec = open_own("r", s.fd)
        except OSError as e:
            self.out(f"not signed: {name}: the private folder to make its record in {e.strerror or e}; tried again next pass")
            return 0
        # the two tools take paths: they work in a temporary folder of their own, and only what is read back from
        # it, written into the private folder through its handle and checked there, is ever in the record
        t = tempfile.mkdtemp(prefix="watch-")
        try:
            copy = os.path.join(t, name)
            with open(copy, "wb") as f:
                f.write(b)
            try:
                record = jr.make(self.notebook, copy, f"job log {name}", os.path.join(t, "r"))
                src = os.open(os.path.join(t, "r"), HANDLE)
                try:
                    wrote = {f: read_plain(f, src, jr.MAX_LOG) for f in sorted(jr.OWN_FILES) + [name]}
                finally:
                    os.close(src)
                if wrote["record.bin"] != record or wrote[name] != b:
                    raise jr.Refused("the signing tools gave back other bytes than the ones signed")
                for f, data in wrote.items():
                    fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=s.rec)
                    with os.fdopen(fd, "wb") as out:
                        out.write(data)
                # what was signed, read back through the handle: exactly these files, these bytes, a valid signature
                got = {f: read_plain(f, s.rec, jr.MAX_LOG) for f in os.listdir(s.rec)}
                why = ("holds other files or bytes than the ones written" if got != wrote else
                       jr.envelope_problem(record, got["sig-operator.json"], jr.JOB_TYPE, jr.tp.pin_of(self.notebook),
                                           jr.tp.notebook_chain(self.notebook), "operator"))
                if why:
                    raise jr.Refused(f"the record read back from its private folder {why}")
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
            shutil.rmtree(t)
        held = os.fstat(s.rec)
        try:
            os.fchmod(s.rec, 0o755)  # private while made; readable like any hand-over folder once whole
            now = os.lstat("r", dir_fd=s.fd)
            if (now.st_dev, now.st_ino) != (held.st_dev, held.st_ino):
                raise OSError(0, "the record was replaced inside its private folder")
            move_no_replace(s.fd, "r", self.obox, final)  # through both handles; a moved or replaced outbox is not followed
        except FileExistsError:
            self.out(f"not signed: {name}: the outbox holds {final!r}, which this watcher did not make; it is not "
                     f"counted as signed: move it out of the outbox and this log is signed")
            return 0
        except OSError as e:
            self.out(f"not signed: {name}: the record could not be moved into the outbox ({e.strerror or e}); tried again next pass")
            return 0
        os.close(s.rec)
        s.rec = None  # in the outbox now: no longer the scratch's to clear
        now = os.lstat(final, dir_fd=self.obox)
        if (now.st_dev, now.st_ino) != (held.st_dev, held.st_ino):
            self.out(f"not signed: {name}: {final!r} in the outbox is not the record just made; it is not counted as signed")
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
