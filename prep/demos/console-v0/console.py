#!/usr/bin/env python3
"""The console, v0: one local page that drives the existing tools. Prototype.

    python3 prep/demos/console-v0/console.py

It prints one address (http://127.0.0.1:<port>/?t=<token>); open that in a browser on this computer.

What it does, and with which tool (each is run as it is, as a separate program; the console adds no
cryptography of its own and never reads the key file):

  1. Your key: `tools/sign-in/signin.py key new --file <work>/my.key` makes the key (the tool writes it
     with mode 0600 and never replaces a file). The console then signs in once with
     `signin.py login --key-file` against the tool's own challenge server (`signin.py serve`, started on
     127.0.0.1 for that one sign-in and stopped after it), and shows the key id that sign-in accepted.
  2. Add a machine, 3. Give a job: planned, not built. The page shows them as planned, with nothing to
     press; their routes answer 409 "not-connected" and change nothing.
  4. See the record: `tools/machine-notebook/notebook.py verify --dir <folder> --pin <folder>.pin`.
  5. Hand it over: `prep/demos/robot-sim/encounter/encounter.py check` over a folder with two logs.
  A second start opens on the key that is there: the page signs in once with it (`signin.py login`) and
  shows the last check made here (<work>/last.json: which folder, the verdict). It never makes a key
  over it.

  The receiver's page: `console.py --receive FOLDER` starts the console for someone who was handed a
  hand-over folder or a job-record folder. It has one control, "Check this folder". A folder holding
  record.bin is checked with `jobrecord.py check`, against --pin-operator, --pin-contact and --chain when
  they are given (kept outside the folder); without them the checker uses the keys inside the folder. The
  page shows the checker's FROM line as the checker printed it, and no provenance line of its own. Any other folder is checked with
  `encounter.py check`. In this mode the console makes no folder and writes no file, and every route but the state and the one
  check answers 404 "receive-only".
  The console makes no record and no hand-over of its own: every folder it shows is one that was put in
  its records folder, and every verdict is a tool's, run on that folder now.

The request rule (every request, in this order): local_server's rule (Host must be this server's own
127.0.0.1/localhost and port, Origin absent or the same, state routes POST only); then every route but
the bare page needs this start's token, compared in constant time (401 "token"). The bare page without
the token answers only with a notice, so a page that is not this console's own cannot read the token.
Bodies are JSON, at most 4096 bytes (413 "size", 400 "body"). A folder is named as a list of names
under the records folder; ".", "..", a name with "/" or a NUL, a hidden name, a symbolic link at any
level and anything outside the records folder are refused (400 "path").

Not judged: a program on this computer that reads the printed address or the terminal; anything that
runs as this user (it can read the key file directly, and can swap a folder for a link between the
console's check and the tool's read); the tools' own checks (their tests judge them). A tool's refusal
reaches the page as the last line of its error output, so what it holds is what the tool writes. An
existing --work folder keeps its own mode; the key file in it is 0600.
"""

import argparse
import base64
import errno
import hashlib
import fcntl
import hmac
import json
import os
import re
import secrets
import select
import shutil
import tempfile
import stat
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
DEMOS = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(DEMOS))
sys.path.insert(0, DEMOS)
import local_server  # noqa: E402

SIGNIN = os.path.join(ROOT, "tools", "sign-in", "signin.py")
NOTEBOOK = os.path.join(ROOT, "tools", "machine-notebook", "notebook.py")
ENCOUNTER = os.path.join(DEMOS, "robot-sim", "encounter", "encounter.py")
JOBRECORD = os.path.join(DEMOS, "two-party-v0", "countersign", "jobrecord.py")
KEY_NAME = "my.key"
KEYID_NAME = "my.keyid"
MAX_BODY = 4096
MAX_DEPTH = 8
MAX_LIST = 200
MAX_ENTRIES = 20000  # a hand-over folder, counted before the check tool copies it
MAX_BYTES = 64 * 2**20
# The check tool runs one tet-cli per record (about 0.17 s each), so a folder holding more records than
# this is refused before the tool starts, with the number in the refusal. A check under the bound can
# still pass TOOL_S on a slow computer (1000 records took about 200 s on the test machine); it is then
# stopped and answered 504 "timeout", which the page names.
MAX_RECORDS = 1000
RECORD_FILE = re.compile(r"[0-9]+\.json")  # notebook.py's own name for a record
FINISHED = re.compile(r"^(AGREE|MISMATCH)  ", re.M)
TOOL_S = 300
NAME = re.compile(r"[^/\\\x00-\x1f\x7f-\x9f\u2028\u2029]{1,128}")  # no separator, no control or line-breaking character
ENC_HEADER = re.compile(r"record [0-9]+: encounter [0-9a-f?]+( checked)?")
KEYID = re.compile(r"tet-ed25519:([0-9a-f]{64})")
LAST_NAME = "last.json"
LOG_END = "that each log is complete: its newest records may be missing (notebook.py verify's own caveat)"
LOCK_NOW = fcntl.LOCK_EX | fcntl.LOCK_NB  # one console per folder holds .console-temp/.lock
TEMP_DIR = ".console-temp"  # where console v0b's practice steps ran; only their leftovers are ever removed
PRACTICE_TMP = re.compile(r"(device|flight)-[a-z0-9_]{8}")
PAGE_FILES = {"/app.js": ("app.js", "text/javascript; charset=utf-8"),
              "/app.css": ("app.css", "text/css; charset=utf-8"),
              "/office.js": ("office.js", "text/javascript; charset=utf-8"),
              "/live.js": ("live.js", "text/javascript; charset=utf-8")}
# ── the live check: one arriving record folder, sent by the page, checked by itself ──
LIVE_MAX_BODY = 8 << 20  # one folder's files, base64 in JSON; the page says so when a folder is larger
LIVE_MAX_FILES = 16
PIN_WORDS = ", not --pin-contact"  # jobrecord.py's words for a countersign by another key than the pin
LIVE_SKIP = "countersign.html"  # the page the contact opens; jobrecord.py check does not read it
# ── job records (v1): the list, the filing, the key sheet ──
PIN_RE = re.compile(r"(tet-ed25519:[0-9a-f]{64})\n(tet-mldsa44:[0-9a-f]{64})\n?")  # notebook.py's own pin form
MAX_JOBS = 200  # rows checked and shown at once, oldest first; the answer names the bound and the total
JOB_DEPTH = 4  # records/filed/<site>/<month>/<job>
FILED = "filed"
NOT_COUNTERSIGNED = "contact: not countersigned: no countersigned.json in the folder"  # jobrecord.py's words
CONTACT_OK = re.compile(r"CONTACT: countersigned, both halves: (tet-ed25519:([0-9a-f]{64})) (tet-mldsa44:[0-9a-f]{64})")
COUNTERSIGNED_NAME = re.compile(r"countersigned.*\.json", re.IGNORECASE)  # the name jobrecord.py reads
SHEET_SAY = ("On the countersign page, under \u201cWho signed it first\u201d, you see two key ids. Compare them "
             "with the two lines on this sheet, every character. If any character differs, do not countersign; "
             "call us on a number you already have.")
LABELS_NAME = "labels.json"  # the firm's own names for contact keys: a local list, never signed, never sent
MAX_LABELS = 500
SITE_KEY_NAME = ".site-key"  # in filed/<label>/: the contact key that label's folder was made for
LABEL = re.compile(r"[^/\\\x00-\x1f\x7f-\x9f:]{1,64}")
ED_KEY = re.compile(r"tet-ed25519:[0-9a-f]{64}")
HOLDER_NAME = re.compile(r"[^\x00-\x1f\x7f-\x9f]{1,80}")  # the key sheet's name, as the firm types it
SHEET_SAY_JA = ("確認の署名のページの「Who signed it first」の下に、鍵の番号が2つ出ます。この紙の2行と、1文字ずつ"
                "見比べてください。1文字でも違えば署名せず、前から知っている私たちの番号に電話してください。")
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
NOTICE = (b"<!doctype html><meta charset=utf-8><title>TET console</title>"
          b"<p>Open the address the console printed when it started (it ends in ?t=...).</p>")


class StartRefused(Exception):
    """A start that would put the user's files at risk; the console prints this one line and stops."""


class Refused(Exception):
    def __init__(self, status, why, detail=""):
        super().__init__(why)
        self.status, self.why, self.detail = status, why, detail


def tool_env(extra=None):
    """The tools' environment: this one, without a phrase variable (the console never passes one)."""
    env = {k: v for k, v in os.environ.items() if k != "TET_MNEMONIC"}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.update(extra or {})
    return env


class Console:
    def __init__(self, work, records, tet_cli, receive=None, notebook=None, receive_pins=(), live_pins=()):
        self.tet_cli = os.path.abspath(tet_cli)
        # the live check's site contact pins, one per label: read once here; a later change to a file is refused, not used
        self.live_pins = {}
        for given in live_pins:
            label, eq, path = given.partition("=")
            path = os.path.abspath(path)
            why = label_problem(label) if eq else "give it as LABEL=FILE"
            if why is None and fold_name(label) in {fold_name(x) for x in self.live_pins}:
                why = "one pin per label"
            pin = read_pin(path) if why is None else None
            if why or pin is None:
                raise StartRefused(f"--live-pin {given}: {why or 'the file is not a pin (two key ids, as device.pin holds them)'}")
            self.live_pins[label] = (path, pin)
        # the receiver's own pins and chain for a job record, kept outside the folder: passed to the checker as given
        self.receive_pins = list(receive_pins)
        self.notebook = None
        if notebook is not None:
            # the firm's own pin and chain, read from its notebook folder (never its device.key) and handed
            # to the checker, so a record folder never vouches for the key it is checked against
            nbk = os.path.abspath(notebook)
            self.notebook = (os.path.join(nbk, "device.pin"), os.path.join(nbk, "chain.json"))
            if self.firm_pin() is None or not plain_file(self.notebook[1]):
                raise StartRefused(f"--notebook {nbk}: needs device.pin and chain.json, plain files (the notebook folder the kit made)")
        self.token = secrets.token_urlsafe(24)
        self.lock = threading.Lock()
        self.receive = None
        if receive is not None:
            # The receiver's page: one folder, checked, nothing made or written. records is the folder's
            # parent and the folder is named by its own name, so resolve() applies every path rule to it.
            folder = os.path.realpath(receive)  # "x/link/.." is the folder the system opens, not "x"
            self.records, self.receive, self.work = os.path.dirname(folder), [os.path.basename(folder)], None
            return
        self.work = os.path.abspath(work)
        self.records = os.path.abspath(records)
        self.temp = os.path.join(self.work, TEMP_DIR)
        # The records folder may not be, sit inside or hold the console's own temp folder: the start-up
        # clean-up below removes folders there, and a user's records must never be among them.
        # compared folded (case and Unicode form), as a volume that ignores case would see them
        fold = lambda q: unicodedata.normalize("NFD", os.path.realpath(q)).casefold()
        rt, tt = fold(self.records), fold(self.temp)
        if os.path.commonpath([rt, tt]) in (rt, tt):
            raise StartRefused(f"--records may not be, hold or sit inside {self.temp}")
        os.makedirs(self.work, mode=0o700, exist_ok=True)
        os.makedirs(self.records, mode=0o700, exist_ok=True)
        # A practice step of console v0b that was killed half-way can leave its temp folder (and its
        # throwaway key) in <work>/.console-temp. This console makes no practice folder.
        # Only folders there that are named as
        # mkdtemp names them are removed; nothing else in <work> or the records folder is touched.
        # One console per folder holds <work>/.console-temp/.lock for its whole life. A second console on
        # the same folder does not get it and so does not clean up: the folders there may be the first
        # practice steps of a console v0b, still running.
        self.held = None
        self.checked = None  # the key id a sign-in accepted in this start
        if os.path.isdir(self.temp) and not os.path.islink(self.temp):
            self.take_lock()
        if self.held is not None:
            for n in os.listdir(self.temp):
                q = os.path.join(self.temp, n)
                if PRACTICE_TMP.fullmatch(n) and os.path.isdir(q) and not os.path.islink(q):
                    shutil.rmtree(q, ignore_errors=True)

    def take_lock(self):
        """Hold <work>/.console-temp/.lock until this console stops, if no other console holds it."""
        try:
            fd = os.open(os.path.join(self.temp, ".lock"), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        except OSError:
            return
        try:
            fcntl.flock(fd, LOCK_NOW)
        except OSError:
            os.close(fd)
            return
        self.held = fd

    # ── running the tools ──────────────────────────────────────────────────────────────────

    def run(self, argv, extra_env=None, stdin=None):
        r = subprocess.run([sys.executable] + argv, input=stdin, capture_output=True, text=True,
                           env=tool_env(extra_env), timeout=TOOL_S, cwd=self.work or self.records)
        return r.returncode, r.stdout, r.stderr

    @property
    def key_path(self):
        return os.path.join(self.work, KEY_NAME)

    def known_keyid(self):
        p = os.path.join(self.work, KEYID_NAME)
        try:
            fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except OSError:
            return None
        try:
            raw = os.read(fd, 256) if stat.S_ISREG(os.fstat(fd).st_mode) else b""
        finally:
            os.close(fd)
        try:
            m = KEYID.fullmatch(raw.decode("ascii").strip())
        except UnicodeDecodeError:
            return None
        return m.group(0) if m else None

    def sign_in(self):
        """One sign-in with the key file, through signin.py's own server and client. Returns the key id
        the server accepted, or raises Refused with the tool's reason."""
        srv = subprocess.Popen([sys.executable, SIGNIN, "--tet-cli", self.tet_cli, "serve", "--domain", "console.local",
                                "--port", "0"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                               env=tool_env(), cwd=self.work)
        try:
            url, end = None, time.time() + 60
            while url is None and time.time() < end and srv.poll() is None:
                r, _, _ = select.select([srv.stdout], [], [], 1)
                if r:
                    m = re.search(r"on (http://127\.0\.0\.1:\d+)$", srv.stdout.readline().strip())
                    if m:
                        url = m.group(1)
            if url is None:
                raise Refused(500, "signin", "the sign-in tool's server did not start")
            rc, out, err = self.run([SIGNIN, "--tet-cli", self.tet_cli, "login", "--server", url, "--key-file", self.key_path])
        finally:
            srv.terminate()
            try:
                srv.wait(10)
            except subprocess.TimeoutExpired:
                srv.kill()
                srv.wait()
            srv.stdout.close()
        last = (out.strip().splitlines() or [""])[-1]
        try:
            res = json.loads(last)
        except ValueError:
            res = {}
        if rc == 0 and res.get("accepted") is True and KEYID.fullmatch(str(res.get("key", ""))):
            return res["key"]
        reason = res.get("refused") or (err.strip().splitlines() or ["no answer"])[-1]
        raise Refused(409, "signin", reason[:300])

    def key_view(self, keyid):
        hexid = KEYID.fullmatch(keyid).group(1)
        return {"id": keyid, "short": f"{hexid[:4]} {hexid[4:8]}", "hex": hexid, "file": self.key_path,
                "mode": oct(stat.S_IMODE(os.lstat(self.key_path).st_mode))[2:]}

    # ── screen 1 ───────────────────────────────────────────────────────────────────────────

    def key_identity(self):
        """Which file the key path names now (device, inode, size, change time): a key file swapped
        after a sign-in is not the one that signed in."""
        try:
            st = os.lstat(self.key_path)
        except OSError:
            return None
        return (st.st_dev, st.st_ino, st.st_size, st.st_ctime_ns)

    def key_problem(self):
        """What is wrong with the key file as it stands, before anything reads it: None, "missing",
        "link", "not-file" or "mode" (any bit beyond 0600). The sign-in tool checks the same again."""
        try:
            st = os.lstat(self.key_path)
        except FileNotFoundError:
            return "missing"
        if stat.S_ISLNK(st.st_mode):
            return "link"
        if not stat.S_ISREG(st.st_mode):
            return "not-file"
        if st.st_nlink != 1:
            return "link"  # a second name for the same file (a hard link) is a copy nobody sees
        return "mode" if st.st_mode & 0o7177 else None

    def last(self):
        """The last check made with this console (<work>/last.json), or None. Read, never trusted beyond
        its shape: it only says where the page opens."""
        try:
            fd = os.open(os.path.join(self.work, LAST_NAME), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except OSError:
            return None
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                return None
            raw = os.read(fd, 4097)
        finally:
            os.close(fd)
        try:
            j = json.loads(raw.decode("utf-8")) if len(raw) <= 4096 else None
        except (ValueError, UnicodeDecodeError):
            return None
        if not (isinstance(j, dict) and j.get("what") in ("record", "handover") and j.get("verdict") in ("VALID", "INVALID")
                and isinstance(j.get("path"), list) and 0 < len(j["path"]) <= MAX_DEPTH and all(isinstance(n, str) and NAME.fullmatch(n) for n in j["path"])):
            return None
        return {"what": j["what"], "path": j["path"], "verdict": j["verdict"]}

    def save_last(self, what, names, verdict):
        """Note the check just made, for the next start. A failure to write it costs only that note."""
        tmp = os.path.join(self.work, f".{LAST_NAME}.{secrets.token_hex(4)}")
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "w") as f:
                json.dump({"what": what, "path": names, "verdict": verdict}, f)
            os.replace(tmp, os.path.join(self.work, LAST_NAME))
        except OSError:
            try:
                os.unlink(tmp)
            except OSError:
                pass

    def state(self):
        if self.receive is not None:
            return {"mode": "receive", "folder": self.receive[-1]}
        k = self.known_keyid()
        has_file = os.path.lexists(self.key_path)
        problem = self.key_problem()
        # start: "new" only when there is no key file and no id of one; "existing" when a key is there;
        # "lost" when this console made a key whose file is no longer in its place.
        start = "existing" if has_file else ("lost" if k else "new")
        # the id is shown as this user's key only after a sign-in with the file worked in this start
        checked = k is not None and has_file and (k, self.key_identity()) == self.checked
        return {"mode": "console", "key": self.key_view(k) if checked else None, "known": k is not None, "key_file_present": has_file,
                "key_problem": None if problem == "missing" else problem, "start": start,
                "lost": (self.key_path if start == "lost" else None), "last": self.last() if has_file else None,
                "records": self.records, "connected": {"machine": False, "job": False},
                "limits": {"records": MAX_RECORDS}}

    def key_new(self):
        with self.lock:
            if os.path.lexists(self.key_path):
                raise Refused(409, "exists", self.known_keyid() or "")
            rc, out, err = self.run([SIGNIN, "--tet-cli", self.tet_cli, "key", "new", "--file", self.key_path])
            m = KEYID.fullmatch(out.strip())
            if rc != 0 or not m:
                raise Refused(409, "cannot-save", (err.strip().splitlines() or ["no answer"])[-1][:300])
            made = m.group(0)
            accepted = self.sign_in()
            if accepted != made:
                raise Refused(409, "signin", "the sign-in accepted a different key id than key new printed")
            # an old id (of a key file that is gone) is unlinked, never written through: it may be a link
            idp = os.path.join(self.work, KEYID_NAME)
            if os.path.lexists(idp):
                os.unlink(idp)
            excl = os.O_EXCL
            fd = os.open(idp, os.O_WRONLY | os.O_CREAT | excl | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(made + "\n")
            self.checked = (made, self.key_identity())
            return {"key": self.key_view(made), "signed_in": True}

    def key_use(self):
        with self.lock:
            if not os.path.lexists(self.key_path):
                raise Refused(409, "no-key", "")
            accepted = self.sign_in()
            known = self.known_keyid()
            if known and known != accepted:
                raise Refused(409, "signin", "this key file is not the key this console made")
            if not known:
                fd = os.open(os.path.join(self.work, KEYID_NAME), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                with os.fdopen(fd, "w") as f:
                    f.write(accepted + "\n")
            self.checked = (accepted, self.key_identity())
            return {"key": self.key_view(accepted), "signed_in": True}

    # ── folders ────────────────────────────────────────────────────────────────────────────

    def resolve(self, names):
        """The folder the list of names points to under the records folder, or Refused(400, "path")."""
        if not isinstance(names, list) or len(names) > MAX_DEPTH:
            raise Refused(400, "path", "a folder is a list of at most 8 names")
        p = self.records
        for n in names:
            if not isinstance(n, str) or not NAME.fullmatch(n) or n in (".", "..") or n.startswith("."):
                raise Refused(400, "path", "not a folder name")
            try:
                n.encode("utf-8")
            except UnicodeEncodeError:
                raise Refused(400, "path", "not a folder name") from None
            p = os.path.join(p, n)
            if os.path.islink(p):
                raise Refused(400, "path", "a symbolic link")
        real, top = os.path.realpath(p), os.path.realpath(self.records)
        if os.path.commonpath([real, top]) != top:
            raise Refused(400, "path", "outside the records folder")
        if not os.path.isdir(p):
            raise Refused(404, "missing", "no such folder")
        return p

    def list_folder(self, names):
        p = self.resolve(names)
        out = []
        for n in sorted(os.listdir(p)):
            q = os.path.join(p, n)
            if n.startswith(".") or os.path.islink(q) or not os.path.isdir(q):
                continue
            kind = ("record" if os.path.isfile(os.path.join(q, "chain.txt")) else
                    "handover" if os.path.isdir(os.path.join(q, "registry")) else "folder")
            out.append({"name": n, "kind": kind})
        # the list is cut at MAX_LIST folders, and the answer says how many there were
        return {"path": names, "folders": out[:MAX_LIST], "total": len(out), "max": MAX_LIST}

    # ── screen 4 ───────────────────────────────────────────────────────────────────────────

    def check_record(self, names):
        if not names:
            raise Refused(400, "path", "choose a record folder")
        d = self.resolve(names)
        pin = d + ".pin"
        if not os.path.isfile(pin) or os.path.islink(pin):
            raise Refused(409, "no-pin", os.path.basename(pin))
        self.few_records([d])
        rc, out, err = self.run([NOTEBOOK, "--tet-cli", self.tet_cli, "verify", "--dir", d, "--pin", pin])
        if rc not in (0, 1) or not out.startswith(("VALID\n", "INVALID\n")):
            raise Refused(409, "tool", (err.strip().splitlines() or ["no answer"])[-1][:300])
        res = parse_verify(rc, out)
        if res["verdict"] == "INVALID" and not res["problems"]:
            raise Refused(409, "tool", (err.strip().splitlines() or ["no answer"])[-1][:300])
        self.save_last("record", names, res["verdict"])
        return res

    # ── screen 5 ───────────────────────────────────────────────────────────────────────────

    def check_handover(self, names):
        if not names:
            raise Refused(400, "path", "choose a hand-over folder")
        d = self.resolve(names)
        reg = os.path.join(d, "registry")
        names_here = os.listdir(d)
        logs = sorted(n for n in names_here if n.startswith("aircraft-") and os.path.isdir(os.path.join(d, n))
                      and not os.path.islink(os.path.join(d, n)))
        if not os.path.isdir(reg) or os.path.islink(reg) or len(logs) != 2:
            raise Refused(409, "not-handover", "a hand-over folder holds registry/ and two logs, aircraft-<name>")
        if not all(NAME.fullmatch(n) for n in names_here):
            raise Refused(409, "not-handover", "a name in this folder holds a control character")
        pins = [os.path.join(reg, n[len("aircraft-"):] + ".pin") for n in logs]
        if not all(os.path.isfile(p) and not os.path.islink(p) for p in pins):
            raise Refused(409, "not-handover", "registry/ has no pin for each log")
        # a hand-over is checked against the two logs' keys and no other
        if sorted(os.listdir(reg)) != sorted(os.path.basename(p) for p in pins):
            raise Refused(409, "not-handover", "registry/ holds a pin for each of the two logs and nothing else")
        self.bounded(d, reg)
        self.few_records([os.path.join(d, n) for n in logs])
        rc, out, err = self.run([ENCOUNTER, "check", "--dir", os.path.join(d, logs[0]), "--pin", pins[0], "--registry", reg,
                                 "--other", os.path.join(d, logs[1]), "--other-pin", pins[1]], {"TET_CLI": self.tet_cli})
        # the tool's answer counts only when it finished: its last verdict line (AGREE or MISMATCH) is there
        if rc not in (0, 1) or not out.startswith(("VALID  ", "INVALID  ")) or not FINISHED.search(out):
            raise Refused(409, "tool", (err.strip().splitlines() or ["no answer"])[-1][:300])
        res = parse_encounter(rc, out)
        # notebook.py's caveat on the end of each log holds for a hand-over's two logs too
        res["does_not_show"].append(LOG_END)
        if self.receive is None:
            self.save_last("handover", names, res["verdict"])
        return res

    def bounded(self, d, reg):
        """Refuse a hand-over folder before the tool copies it (encounter.py check reads each log from a
        private copy in the system's temp folder): at most MAX_ENTRIES entries and MAX_BYTES bytes in all,
        counted without following any link, and registry/ holding only small plain files."""
        entries, total, stack = 0, 0, [d]
        while stack:
            with os.scandir(stack.pop()) as it:
                for e in it:
                    entries += 1
                    st = e.stat(follow_symlinks=False)
                    total += st.st_size
                    if entries > MAX_ENTRIES or total > MAX_BYTES:
                        raise Refused(409, "too-big", f"more than {MAX_ENTRIES} entries or {MAX_BYTES // 2**20} MiB")
                    if stat.S_ISDIR(st.st_mode):
                        stack.append(e.path)
        with os.scandir(reg) as it:
            for e in it:
                st = e.stat(follow_symlinks=False)
                if not stat.S_ISREG(st.st_mode) or st.st_size > 4096:
                    raise Refused(409, "not-handover", "registry/ may hold only small plain files")

    def few_records(self, logs):
        """Refuse, before any tool runs, logs that hold more than MAX_RECORDS records between them."""
        n = 0
        for log in logs:
            rec = os.path.join(log, "records")
            try:
                st = os.lstat(rec)
            except OSError:
                continue  # no records/ is the tool's to report, in its own words
            # the tool lists records/ itself; a records/ that is not a plain folder is refused, never counted around
            if not stat.S_ISDIR(st.st_mode):
                raise Refused(409, "not-record", "records/ in this folder is not a plain folder")
            try:
                with os.scandir(rec) as it:
                    n += sum(1 for e in it if RECORD_FILE.fullmatch(e.name))
            except OSError:
                pass  # a folder that cannot be listed is the tool's to report, in its own words
        if n > MAX_RECORDS:
            raise Refused(409, "too-many-records", f"{n} records; this console checks at most {MAX_RECORDS} at once")


    # ── job records (v1) ──────────────────────────────────────────────────────────────────

    def firm_pin(self):
        """The firm's two key ids, as the pin file holds them, or None."""
        return read_pin(self.notebook[0]) if self.notebook else None

    def need_notebook(self):
        if self.notebook is None:
            raise Refused(409, "no-notebook", "start the console with --notebook <your notebook folder>")

    def job_folders(self):
        """Every folder under the records folder that holds record.bin, without following a link, at most
        JOB_DEPTH deep: (names, path). A job folder is not searched further."""
        found, stack = [], [([], self.records)]
        while stack:
            names, p = stack.pop()
            try:
                with os.scandir(p) as it:
                    entries = sorted(it, key=lambda e: e.name)
            except OSError:
                continue
            for e in entries:
                if e.name.startswith(".") or not e.is_dir(follow_symlinks=False):
                    continue
                sub = names + [e.name]
                if os.path.lexists(os.path.join(e.path, "record.bin")):
                    found.append((sub, e.path))
                elif len(sub) < JOB_DEPTH:
                    stack.append((sub, e.path))
        return found

    def check_job(self, names, path, keep_lines=False, extra=()):
        """One row, its state worked out by jobrecord.py check alone: countersigned, ours-only, refused or
        unreadable, with the checker's own lines."""
        row = {"path": names, "name": names[-1], "filed": names[0].casefold() == FILED and len(names) > 1}
        try:
            row["date"] = time.strftime("%Y-%m-%d", time.localtime(os.lstat(os.path.join(path, "record.bin")).st_mtime))
        except OSError:
            row["date"] = None
        if any(len(n) > 128 for n in names):
            return dict(row, state="unreadable", reasons=["a folder name is longer than 128 characters"])
        if not all(NAME.fullmatch(n) for n in names):
            return dict(row, state="unreadable", reasons=["a folder name holds a control or line-breaking character"])
        try:
            pins = self.receive_pins if self.receive is not None else ["--pin-operator", self.notebook[0], "--chain", self.notebook[1]]
            rc, out, err = self.run([JOBRECORD, "check", path, *pins, *extra], {"TET_CLI": self.tet_cli})
        except subprocess.TimeoutExpired:
            return dict(row, state="unreadable", reasons=["the check took too long and was stopped"])
        row.update(classify_job(rc, out, err))
        if keep_lines and self.receive is None:  # the live check reads each side's line from the checker's answer
            row["lines"] = out.splitlines()[:80]
        if self.receive is not None:  # the receiver's page shows the checker's whole answer
            row["lines"] = out.splitlines()[:80]
            row["from"] = [ln for ln in row["lines"] if ln.startswith("FROM:")]  # the checker's words, never the console's
        return row

    def check_received(self):
        """The receiver's one check: a folder holding record.bin is a job record, read by jobrecord.py check
        with the pins and chain given at start (or, without them, the ones in the folder, and the answer says
        so); any other folder is a hand-over, read by encounter.py check."""
        d = self.resolve(self.receive)
        if not os.path.lexists(os.path.join(d, "record.bin")):
            return self.check_handover(self.receive)
        return dict(self.check_job(self.receive, d), kind="job")

    def live_pin_list(self):
        self.need_notebook()
        return {"pins": [{"label": k, "short": pin_short(p), "ed": p[0], "ml": p[1]} for k, (_, p) in self.live_pins.items()]}

    def live_check(self, files, label=None):
        """One record folder the page read from its inbox, checked by itself: its files are written to a new
        scratch folder, jobrecord.py check runs on that alone, and the folder is removed. Nothing is kept
        between two checks, so a row's state is never an earlier answer. With a label, the countersign must
        be by the contact key pinned for it at start; with none, no row is VALID."""
        self.need_notebook()
        pin = None
        if label is not None:
            if not isinstance(label, str) or label not in self.live_pins:
                raise Refused(400, "label", "no pin was given at start for that label")
            path, pin = self.live_pins[label]
            if read_pin(path) != pin:
                raise Refused(409, "pin-changed", f"the pin file for {label} changed after the console started (or cannot "
                              "be read); it is not used: start the console again to check against the new pin")
        if not isinstance(files, dict) or not files:
            raise Refused(400, "body", "no files")
        if len(files) > LIVE_MAX_FILES:
            raise Refused(413, "too-many-files", f"the folder holds {len(files)} files; at most {LIVE_MAX_FILES} are read")
        seen = {}
        for n in sorted(x for x in files if isinstance(x, str)):
            if fold_name(n) in seen:
                raise Refused(400, "same-name", f"the folder holds two files whose names differ only in capital letters "
                              f"({seen[fold_name(n)]} and {n}); this computer cannot keep both, so the folder is not "
                              f"checked. Ask the sender for the folder again")
            seen[fold_name(n)] = n
        scratch = tempfile.mkdtemp(prefix="live-check-")
        try:
            d = os.path.join(scratch, "record")
            os.mkdir(d)
            for name, b64 in files.items():
                if not isinstance(name, str) or not NAME.fullmatch(name) or name.startswith(".") or not isinstance(b64, str):
                    raise Refused(400, "name", "a file name the check does not take")
                try:
                    data = base64.b64decode(b64, validate=True)
                except ValueError:
                    raise Refused(400, "body", "a file that is not base64")
                with open(os.path.join(d, name), "xb") as f:
                    f.write(data)
            extra = []
            if pin is not None:  # the pin as read at start, written outside the record folder
                with open(os.path.join(scratch, "contact.pin"), "x") as f:
                    f.write(f"{pin[0]}\n{pin[1]}\n")
                extra = ["--pin-contact", os.path.join(scratch, "contact.pin")]
            row = self.check_job(["record"], d, keep_lines=True, extra=extra)
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
        if pin is not None:  # the checker names the flag; the page names the label
            row["reasons"] = [r[:-len(PIN_WORDS)] + f", not the key pinned for {label}" if r.startswith("contact: signed by ")
                              and r.endswith(PIN_WORDS) else r for r in row.get("reasons", [])]
        elif row["state"] == "countersigned":
            row["state"] = "unpinned"
        return dict(row, sides=live_sides(row, row.pop("lines", []), label))

    def jobs(self):
        self.need_notebook()
        found = self.job_folders()
        # oldest first, by the date this computer gives record.bin (the record itself holds no date)
        def when(f):
            try:
                return os.lstat(os.path.join(f[1], "record.bin")).st_mtime
            except OSError:
                return 0
        found.sort(key=lambda f: (when(f), f[0]))
        rows = [self.check_job(n, p) for n, p in found[:MAX_JOBS]]
        labels = self.labels()
        for r in rows:
            if r["state"] == "countersigned":
                r["label"] = (labels or {}).get(r["site"][0])  # the firm's own label, not a signed value
        waiting = [r for r in rows if r["state"] == "ours-only"]
        return {"rows": rows, "total": len(found), "max": MAX_JOBS, "waiting": len(waiting), "pin": self.firm_pin(),
                "labels_readable": labels is not None}

    def file_jobs(self):
        """Move each countersigned job folder that is not filed yet to filed/<site>/<YYYY-MM>/<name>. Each is
        checked again now; nothing the checker does not read as countersigned moves. A move is a rename on
        the same disk: no byte is rewritten, and every file's SHA-256 is compared before and after. Every
        folder on the way to the destination must be a plain folder (never a link, never a record folder);
        at most MAX_JOBS folders are filed per press, and the answer names how many were not reached."""
        self.need_notebook()
        moved, left = [], []
        with self.lock:
            labels = self.labels()
            if labels is None:
                raise Refused(409, "labels", f"{LABELS_NAME} in the console folder cannot be read; nothing was filed")
            todo = [(n, p) for n, p in self.job_folders() if n[0].casefold() != FILED]
            for names, path in todo[:MAX_JOBS]:
                row = self.check_job(names, path)
                if row["state"] != "countersigned":  # refused or unreadable: the checker's (or the console's) reason goes with it
                    left.append({"path": names, "state": row["state"], **({"why": "; ".join(row["reasons"])}
                                                                         if row["state"] in ("refused", "unreadable") and row["reasons"] else {})})
                    continue
                try:
                    cs = [n for n in os.listdir(path) if COUNTERSIGNED_NAME.fullmatch(n)]
                    if not cs:
                        raise ValueError("its countersigned file went away after the check; not filed")
                    month = time.strftime("%Y-%m", time.localtime(os.lstat(os.path.join(path, cs[0])).st_mtime))
                    label = labels.get(row["site"][0])
                    dest_names = [FILED, label if label else "site-" + row["site_hex"][:16], month, names[-1]]
                    why = self.label_folder_problem(label, row["site"][0]) if label else None
                    why = why or self.filing_path(dest_names[:-1])
                    if why is None and label:
                        self.claim_label_folder(label, row["site"][0])
                    dest = os.path.join(self.records, *dest_names)
                    if why is None and os.path.lexists(dest):
                        why = "a folder of that name is already filed there"
                    if why is None:
                        before = tree_sha256(path)  # raises before any move if the folder holds a special file
                        os.rename(path, dest)
                except (OSError, ValueError) as e:
                    why = str(e) if isinstance(e, ValueError) else f"could not be moved ({e.strerror or 'error'})"
                if why is not None:
                    left.append({"path": names, "state": "countersigned", "why": why})
                    continue
                try:
                    after = tree_sha256(dest)
                except (OSError, ValueError):
                    after = None
                same = before == after
                n = len(after) if after is not None else len(before)
                moved.append({"from": names, "to": dest_names, "files": n, "same": same})
                print(f"filed {'/'.join(names)} -> {'/'.join(dest_names)} ({n} files, "
                      f"{'every SHA-256 the same' if same else 'A FILE CHANGED OR COULD NOT BE READ'})", flush=True)
        return {"moved": moved, "left": left, "max": MAX_JOBS, "not_reached": max(0, len(todo) - MAX_JOBS)}

    def filing_path(self, names):
        """Make records/<names...> one plain folder at a time; the reason it cannot be used, or None. A link,
        a file or a record folder anywhere on the way is refused, so a move never leaves the records folder
        and never lands inside another record."""
        p = self.records
        for n in names:
            p = os.path.join(p, n)
            shown = "/".join(os.path.relpath(p, self.records).split(os.sep))
            try:
                os.mkdir(p, 0o700)
            except FileExistsError:
                pass
            st = os.lstat(p)
            if not stat.S_ISDIR(st.st_mode):  # a link or a file on the way to the filing folder
                return f"records/{shown} is not a plain folder"
            if os.path.lexists(os.path.join(p, "record.bin")):
                return f"records/{shown} is a record folder; rename that folder, then file again"
        return None

    # ── the firm's own labels for contact keys ──

    def labels(self):
        """{ed25519 key id: label} from <work>/labels.json; {} when there is none; None when it is there and
        cannot be read (then nothing is filed by label and nothing is written over it)."""
        path = os.path.join(self.work, LABELS_NAME)
        if not os.path.lexists(path):
            return {}
        raw = read_small(path, 64 * 1024)
        try:
            j = json.loads(raw.decode("utf-8")) if raw is not None else None
        except (ValueError, UnicodeDecodeError):
            j = None
        if not isinstance(j, dict) or len(j) > MAX_LABELS or not all(
                isinstance(k, str) and ED_KEY.fullmatch(k) and isinstance(v, str) and label_problem(v) is None for k, v in j.items()) \
                or len({fold_name(v) for v in j.values()}) != len(j):
            return None
        return j

    def label_folder_problem(self, label, key):
        """Why records of key may not be filed in filed/<label>, or None. The folder holds SITE_KEY_NAME, the key it
        was made for; a folder made for another key, or not by this console, is refused."""
        d = os.path.join(self.records, FILED, label)
        if not os.path.lexists(d):
            return None
        raw = read_small(os.path.join(d, SITE_KEY_NAME), 200)
        if raw != (key + "\n").encode():
            return (f"records/filed/{label} holds records of another site key, or was not made by this console; "
                    "give this site another label")
        return None

    def claim_label_folder(self, label, key):
        """Write SITE_KEY_NAME in a label's filing folder the first time a record is filed there."""
        q = os.path.join(self.records, FILED, label, SITE_KEY_NAME)
        fd = None
        try:
            fd = os.open(q, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(key + "\n")
        except FileExistsError:  # only the open raises it: the folder's own .site-key, checked before
            return
        except OSError:  # a failed create or write: a partial .site-key, or a label folder without one, would lock this label out for good
            if fd is not None:
                try:
                    os.unlink(q)
                except OSError:
                    pass
            d = os.path.dirname(q)  # made by this press (an older one holds .site-key): remove its empty folders
            try:
                names = os.listdir(d)
            except OSError:  # the original error is the one to raise
                names = []
            for n in names + [os.curdir]:
                try:
                    os.rmdir(os.path.normpath(os.path.join(d, n)))
                except OSError:
                    pass
            raise

    def filed_names(self):
        try:
            return os.listdir(os.path.join(self.records, FILED))
        except OSError:
            return []

    def set_label(self, key, label):
        """Give a contact key the firm's own label ("" removes it). Labels are unique, folded as the disk folds names."""
        self.need_notebook()
        if not isinstance(key, str) or not ED_KEY.fullmatch(key):
            raise Refused(400, "key", "a contact key is tet-ed25519: and 64 hex")
        if not isinstance(label, str):
            raise Refused(400, "label", "a label is text")
        with self.lock:
            labels = self.labels()
            if labels is None:
                raise Refused(409, "labels", f"{LABELS_NAME} in the console folder cannot be read; nothing was changed")
            if label == "":
                labels.pop(key, None)
            else:
                why = label_problem(label)
                if why:
                    raise Refused(400, "label", why)
                if any(fold_name(v) == fold_name(label) for k, v in labels.items() if k != key):
                    raise Refused(409, "label-taken", "another site key already has that label")
                if labels.get(key) != label and any(fold_name(n) == fold_name(label) for n in self.filed_names()):
                    raise Refused(409, "label-taken", "a folder of that name is already in filed/ (records filed under an "
                                  "earlier label stay there); choose another label")
                if key not in labels and len(labels) >= MAX_LABELS:
                    raise Refused(409, "label", f"at most {MAX_LABELS} labels")
                labels[key] = label
            tmp = os.path.join(self.work, f".{LABELS_NAME}.{secrets.token_hex(8)}.new")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(labels, f, ensure_ascii=False, indent=1, sort_keys=True)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, os.path.join(self.work, LABELS_NAME))
        return {"key": key, "label": labels.get(key)}

    def key_sheet(self, holder=None, lang="en"):
        self.need_notebook()
        pin = self.firm_pin()
        if pin is None:
            raise Refused(409, "no-pin", "device.pin is not two key ids")
        if holder is not None and (not HOLDER_NAME.fullmatch(holder) or holder.strip() != holder or invisible(holder)):
            raise Refused(400, "name", "a name is 1 to 80 characters, with no control character and no space at either end")
        made = time.strftime("%Y-%m-%d")
        e = lambda x: x.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
        ja = lang == "ja"
        w = (lambda en, jp: jp if ja else en)
        name = ("" if holder is None else
                f"<p class=sheet-holder>{w('Name as written by the holder of this key:', 'この鍵を持つ者が書いた名前:')} <b>{e(holder)}</b><br>"
                f"<small>{w('Typed on the console that made this sheet. It is not signed and not checked by anything.', 'この紙を作ったコンソールで入力されたものです。署名はなく、何も確かめていません。')}</small></p>")
        return (f"<!doctype html><html lang={'ja' if ja else 'en'}><meta charset=utf-8><title>{w('Our public keys', '私たちの公開鍵')}</title>"
                f"<link rel=stylesheet href=\"/app.css?t={self.token}\"><body class=sheet><main class=sheet-page>"
                f"<h1>{w('Our public keys', '私たちの公開鍵')}</h1>"
                f"<p>{w('This sheet was made on', 'この紙を作った日:')} <b>{made}</b>{w('.', '')}</p>"
                f"<p>{w('These are the two key ids our records are signed with:', '私たちの記録は、次の2つの鍵の番号で署名されています:')}</p>"
                f"<pre class=sheet-keys>{e(pin[0])}\n{e(pin[1])}</pre>"
                f"<p class=sheet-say>{e(SHEET_SAY_JA if ja else SHEET_SAY)}</p>"
                + name +
                f"<p class=sheet-note>{w('This sheet holds public key ids only: no private key, no words, nothing that can sign. Print it with your browser (File, Print) and hand it to the site.', 'この紙にあるのは公開の鍵の番号だけです。秘密鍵も、鍵を元に戻す単語も、署名に使えるものもありません。ブラウザで印刷(ファイル、印刷)して、現場に渡してください。')}</p>"
                "</main></body></html>").encode()


def inside(path, folder):
    """Whether path lies in folder, by device and inode of each parent (not by spelling: a volume that ignores
    case or Unicode form opens one folder under several names)."""
    try:
        top = os.stat(folder)
    except OSError:
        return False
    p = os.path.realpath(path)
    while True:
        try:
            st = os.stat(p)
            if (st.st_dev, st.st_ino) == (top.st_dev, top.st_ino):
                return True
        except OSError:
            pass
        up = os.path.dirname(p)
        if up == p:
            return False
        p = up


def fold_name(n):
    return unicodedata.normalize("NFD", n).casefold()


def invisible(text):
    """A character that is not seen as written: format (direction, zero width), or a space other than U+0020."""
    return any(unicodedata.category(c) in ("Cf", "Zl", "Zp", "Mn", "Me", "Cn", "Co", "Cs") or (unicodedata.category(c) == "Zs" and c != " ")
               or c in "\u115f\u1160\u3164\uffa0\u2800" for c in unicodedata.normalize("NFC", text))


def label_problem(label):
    """Why a label cannot name a filing folder, or None. A label never looks like a key's own folder."""
    if invisible(label):
        return "a label may not hold an invisible or direction-changing character"
    if not LABEL.fullmatch(label) or label.strip() != label or label.startswith("."):
        return "a label is 1 to 64 characters, with no / \\ : or control character, no space at either end, not starting with ."
    if fold_name(label) == FILED or fold_name(label).startswith("site-"):
        return "a label may not be filed or start with site-: those names belong to the console"
    return None


def read_pin(path):
    """A pin file's two key ids, or None."""
    raw = read_small(path)
    try:
        m = PIN_RE.fullmatch(raw.decode("ascii")) if raw is not None else None
    except UnicodeDecodeError:  # not ascii, so not a pin
        return None
    return (m.group(1), m.group(2)) if m else None


def pin_short(pin):
    h = pin[0].split(":")[1]
    return f"{h[:4]} {h[4:8]}"


def read_small(path, limit=4096):
    """A small plain file's bytes, read without following a link; None otherwise."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        raw = os.read(fd, limit + 1)
    finally:
        os.close(fd)
    return raw if len(raw) <= limit else None


def plain_file(path):
    try:
        return stat.S_ISREG(os.lstat(path).st_mode)
    except OSError:
        return False


def tree_sha256(d):
    """{relative path: SHA-256} of every file under d, links named as links and never followed."""
    out = {}
    def unreadable(e):
        raise ValueError(f"holds a folder that cannot be read ({e.strerror or 'error'}); not filed")
    for top, dirs, files in os.walk(d, onerror=unreadable):
        for n in sorted(files + [x for x in dirs if os.path.islink(os.path.join(top, x))]):
            q = os.path.join(top, n)
            rel = os.path.relpath(q, d)
            if os.path.islink(q):
                out[rel] = "link:" + os.readlink(q)
                continue
            if not stat.S_ISREG(os.lstat(q).st_mode):
                raise ValueError(f"holds {rel}, which is not a plain file; not filed")
            h = hashlib.sha256()
            fd = os.open(q, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as f:
                while chunk := f.read(1 << 20):
                    h.update(chunk)
            out[rel] = h.hexdigest()
    return out


def classify_job(rc, out, err):
    """jobrecord.py check's exit and lines -> the row's state and the checker's own reasons."""
    lines = out.splitlines()
    summary = next((ln[len("RECORD: "):] for ln in lines if ln.startswith("RECORD: ")), None)
    if rc == 1 and lines[:1] and lines[0].startswith("NOT CHECKED: "):
        return {"state": "unreadable", "reasons": [lines[0][len("NOT CHECKED: "):]], "summary": None}
    verdict = next((i for i, ln in enumerate(lines) if ln.startswith("VERDICT: ")), None)
    if rc not in (0, 1) or verdict is None:
        return {"state": "unreadable", "reasons": [(err.strip().splitlines() or ["the check gave no verdict"])[-1][:300]],
                "summary": None}
    problems = []
    for ln in lines[verdict + 1:]:
        if not ln.startswith("  ") or ln.startswith("  - "):
            break
        problems.append(ln[2:])
    contact = next((CONTACT_OK.fullmatch(ln) for ln in lines if CONTACT_OK.fullmatch(ln)), None)
    if rc == 0 and not problems and lines[verdict] == "VERDICT: both keys signed this record (the operator's and the contact's)" and contact:
        return {"state": "countersigned", "reasons": [], "summary": summary, "site": [contact.group(1), contact.group(3)],
                "site_hex": contact.group(2)}
    operator_ok = any(ln.startswith("OPERATOR: signed, both halves: ") for ln in lines)
    if rc == 1 and problems == [NOT_COUNTERSIGNED] and operator_ok:
        return {"state": "ours-only", "reasons": [], "summary": summary}
    if rc == 1 and problems:
        return {"state": "refused", "reasons": problems, "summary": summary}
    return {"state": "unreadable", "reasons": ["the check gave no reason it could name"], "summary": summary}


def live_sides(row, lines, label=None):
    """Each side's two signature halves as the checker judged them: (state, the checker's words). A side
    is "valid" only from the checker's own "signed, both halves" / "countersigned, both halves" line."""
    problems = row.get("reasons", []) if row["state"] in ("refused", "ours-only") else []
    m = next((CONTACT_OK.fullmatch(ln) for ln in lines if CONTACT_OK.fullmatch(ln)), None)
    def side(who, ok_line):
        # the checker prefixes a contact problem "contact: " and a log problem "log: "; an operator problem is
        # prefixed "operator: " or, when sig-operator.json cannot be read, names that file
        mine = [p for p in problems if p.startswith(who + ": ") or
                (who == "operator" and not p.startswith(("contact: ", "log: ")))]
        if who == "contact" and (row["state"] == "ours-only" or NOT_COUNTERSIGNED in mine):
            return {"state": "waiting", "why": ["waiting for countersign"]}
        if mine:
            return {"state": "refused", "why": mine}
        ok = next((ln[len(ok_line):] for ln in lines if ln.startswith(ok_line)), None)
        if ok is not None and who == "contact" and label is None:
            # no pin for this inbox: the signatures hold, but nothing says whose key countersigned
            return {"state": "unpinned", "why": [
                "the signatures match the record, but the site contact's key is not pinned, so this does not show "
                f"that the site you expect countersigned (it was key {pin_short((m.group(1), ''))})"]}
        if ok is not None:
            return {"state": "valid", "why": ["Ed25519 and ML-DSA-44: both halves checked"] +
                    ([f"countersigned by the key pinned for {label} ({pin_short((m.group(1), ''))})"] if who == "contact" else [])}
        return {"state": "unknown", "why": ["not checked"]}
    if row["state"] == "unreadable":
        return {"operator": {"state": "unknown", "why": ["not checked"]}, "contact": {"state": "unknown", "why": ["not checked"]}}
    return {"operator": side("operator", "OPERATOR: signed, both halves: "),
            "contact": side("contact", "CONTACT: countersigned, both halves: ")}


def parse_verify(rc, out):
    lines = out.splitlines()
    verdict = "VALID" if rc == 0 and lines[:1] == ["VALID"] else "INVALID"
    problems, shows, not_shows, other, mode = [], [], [], [], None
    for ln in lines[1:]:
        if ln == "Shows:":
            mode = shows
        elif ln == "Does not show:":
            mode = not_shows
        elif mode is not None and ln.startswith("  - "):
            mode.append(ln[4:])
        elif mode is None and ln.startswith("  ") and verdict == "INVALID":
            problems.append(ln.strip())
        else:
            other.append(ln.strip())
            mode = None
    return {"verdict": verdict, "problems": problems, "shows": shows, "does_not_show": not_shows,
            "lines": [ln for ln in other if ln], "tool": "notebook.py verify"}


def parse_encounter(rc, out):
    lines = [ln for ln in out.splitlines() if ln.strip()]
    shows, not_shows, rest = [], [], []
    for ln in lines:
        if ln.startswith("Shows: "):
            s, _, d = ln[len("Shows: "):].partition(" Does not show: ")
            shows = [s.rstrip(".")]
            not_shows = [d.rstrip(".")] if d else []
        else:
            rest.append(ln)
    verdict = "VALID" if rc == 0 and any(ln.startswith("AGREE") for ln in rest) else "INVALID"
    # a reason is an indented line that is not a record's own header ("record 2: encounter <hash>", which
    # the tool prints above that record's reasons) and not an agreeing row
    problems = [] if verdict == "VALID" else [
        ln.strip() for ln in rest if ln.startswith("  ") and not ENC_HEADER.fullmatch(ln.strip()) and ": agree: " not in ln]
    if verdict == "INVALID" and not problems:
        problems = [ln.strip() for ln in rest if ln.startswith(("INVALID", "MISMATCH"))][:1]
    return {"verdict": verdict, "problems": problems, "shows": shows, "does_not_show": not_shows,
            "lines": [ln.strip() for ln in rest], "tool": "encounter.py check"}


def make_handler(console):
    page_dir = HERE

    class ConsoleHandler(local_server.Handler):
        STATE_PATHS = ("/api/",)

        def send(self, status, body, ctype="application/json", extra=()):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            for k, v in extra:
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def send_json(self, status, obj):
            self.send(status, json.dumps(obj).encode())

        def token_ok(self, given):
            return isinstance(given, str) and hmac.compare_digest(given.encode(), console.token.encode())

        def do_GET(self):
            url = urllib.parse.urlsplit(self.path)
            q = urllib.parse.parse_qs(url.query)
            given = (q.get("t") or [None])[0]
            if url.path == "/":
                if not self.token_ok(given):
                    return self.send(200, NOTICE, "text/html; charset=utf-8")
                with open(os.path.join(page_dir, "page.html"), "rb") as f:
                    body = f.read().replace(b"__TOKEN__", console.token.encode())
                return self.send(200, body, "text/html; charset=utf-8")
            if url.path in ("/office", "/keysheet", "/live"):
                if not self.token_ok(given):  # the job pages answer as the bare page does without the token
                    return self.send(200, NOTICE, "text/html; charset=utf-8")
                if console.receive is not None:
                    return self.send_json(404, {"error": "receive-only"})
                if url.path in ("/office", "/live"):
                    with open(os.path.join(page_dir, url.path[1:] + ".html"), "rb") as f:
                        return self.send(200, f.read().replace(b"__TOKEN__", console.token.encode()), "text/html; charset=utf-8")
                try:
                    holder = (q.get("name") or [None])[0]
                    return self.send(200, console.key_sheet(holder, (q.get("lang") or ["en"])[0]), "text/html; charset=utf-8")
                except Refused as e:
                    return self.send_json(e.status, {"error": e.why, "detail": e.detail})
            if url.path in PAGE_FILES:
                if not self.token_ok(given):
                    return self.send_json(401, {"error": "token"})
                name, ctype = PAGE_FILES[url.path]
                with open(os.path.join(page_dir, name), "rb") as f:
                    return self.send(200, f.read(), ctype)
            if not self.token_ok(given):
                return self.send_json(401, {"error": "token"})
            return self.send_json(404, {"error": "not found"})

        do_HEAD = do_GET

        def do_POST(self):
            if not self.token_ok(self.headers.get("X-Console-Token")):
                return self.send_json(401, {"error": "token"})
            length = self.headers.get_all("Content-Length") or ["0"]
            if len(length) != 1 or not re.fullmatch(r"[0-9]{1,12}", length[0]) or self.headers.get("Transfer-Encoding"):
                return self.send_json(400, {"error": "body"})
            n = int(length[0])
            if n < 0 or n > (LIVE_MAX_BODY if self.path == "/api/live/check" else MAX_BODY):
                return self.send_json(413, {"error": "size"})
            raw = self.rfile.read(n) if n else b"{}"
            try:
                body = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                return self.send_json(400, {"error": "body"})
            if not isinstance(body, dict):
                return self.send_json(400, {"error": "body"})
            if console.receive is not None:
                # the receiver's page: the state and the one check, nothing that makes or writes anything
                fn = {"/api/state": lambda: console.state(),
                      "/api/receive/check": lambda: console.check_received()}.get(self.path)
                if fn is None:
                    return self.send_json(404, {"error": "receive-only"})
                return self.answer(fn)
            routes = {
                "/api/state": lambda: console.state(),
                "/api/key/new": lambda: console.key_new(),
                "/api/key/use": lambda: console.key_use(),
                "/api/folders": lambda: console.list_folder(body.get("path", [])),
                "/api/record/check": lambda: console.check_record(body.get("path")),
                "/api/handover/check": lambda: console.check_handover(body.get("path")),
                "/api/jobs": lambda: console.jobs(),
                "/api/live/pins": lambda: console.live_pin_list(),
                "/api/jobs/file": lambda: console.file_jobs(),
                "/api/labels/set": lambda: console.set_label(body.get("key"), body.get("label")),
                "/api/live/check": lambda: console.live_check(body.get("files"), body.get("label")),
            }
            if self.path in ("/api/machine/add", "/api/job/send"):
                return self.send_json(409, {"error": "not-connected"})
            fn = routes.get(self.path)
            if fn is None:
                return self.send_json(404, {"error": "not found"})
            return self.answer(fn)

        def answer(self, fn):
            try:
                return self.send_json(200, fn())
            except Refused as e:
                return self.send_json(e.status, {"error": e.why, "detail": e.detail})
            except subprocess.TimeoutExpired:
                return self.send_json(504, {"error": "timeout", "detail": "a tool did not answer in time"})
            except OSError as e:
                return self.send_json(409, {"error": "unreadable", "detail": e.strerror or "cannot read that folder"})

    return ConsoleHandler


def default_tet_cli():
    return os.environ.get("TET_CLI") or os.path.join(ROOT, "target", "release", "tet-cli")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--work", default=os.path.join(os.path.expanduser("~"), "TET-console"),
                    help="your console folder: your key file lives here (default ~/TET-console)")
    ap.add_argument("--records", help="the folder the record picker shows (default <work>/records)")
    ap.add_argument("--port", type=int, default=8770)
    ap.add_argument("--tet-cli", default=default_tet_cli())
    ap.add_argument("--notebook", metavar="FOLDER",
                    help="your notebook folder (the kit made it): its device.pin and chain.json are what job records are "
                         "checked against; its device.key is never opened")
    ap.add_argument("--receive", metavar="FOLDER",
                    help="only check FOLDER, a hand-over or job-record folder you were given; makes and writes nothing")
    for opt, what in (("--pin-operator", "the operator's pin"), ("--pin-contact", "the contact's pin"), ("--chain", "the chain file")):
        ap.add_argument(opt, metavar="FILE", help=f"with --receive and a job record: {what}, kept outside the folder")
    ap.add_argument("--live-pin", metavar="LABEL=FILE", action="append", default=[],
                    help="with --notebook: the site contact's pin for LABEL, for the live check; one per label, read once at start")
    a = ap.parse_args()
    if a.live_pin and a.notebook is None:
        sys.exit("--live-pin goes with --notebook")
    given = [x for opt, v in (("--pin-operator", a.pin_operator), ("--pin-contact", a.pin_contact), ("--chain", a.chain))
             if v is not None for x in (opt, os.path.abspath(v))]
    if given and a.receive is None:
        sys.exit("--pin-operator, --pin-contact and --chain go with --receive")
    if given and len(given) != 6:
        sys.exit("--pin-operator, --pin-contact and --chain go together: give all three, or none")
    if given:
        for f in given[1::2]:
            if inside(f, a.receive):
                sys.exit(f"{f}: a pin or chain file given with --receive must be kept outside the folder it checks")
    a.tet_cli = os.path.abspath(a.tet_cli)  # against the start folder: the tools run with another cwd
    if not os.path.isfile(a.tet_cli):
        sys.exit("tet-cli not found: set TET_CLI or give --tet-cli")
    if a.receive is not None and inside(a.tet_cli, a.receive):
        sys.exit("--tet-cli: is inside the folder given with --receive; a folder cannot supply the program that checks it")
    if a.receive is not None and (os.path.islink(a.receive.rstrip("/") or "/") or not os.path.isdir(a.receive)
                                  or not NAME.fullmatch(os.path.basename(os.path.realpath(a.receive)))):
        sys.exit("--receive: give a folder (not a link, and a name with no control character)")
    try:
        console = Console(a.work, a.records or os.path.join(a.work, "records"), a.tet_cli, a.receive, a.notebook, given, a.live_pin)
    except StartRefused as e:
        sys.exit(str(e))
    try:
        local_server.serve(make_handler(console), a.port, "?t=" + console.token)
    except OSError as e:
        if e.errno != errno.EADDRINUSE:
            raise
        sys.exit(f"port {a.port} is taken; give another with --port (0 picks a free one)")


if __name__ == "__main__":
    main()
