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
  2. Add a machine, 3. Give a job: not connected yet. Their buttons change nothing.
  4. See the record: `tools/machine-notebook/notebook.py verify --dir <folder> --pin <folder>.pin`.
  5. Hand it over: `prep/demos/robot-sim/encounter/encounter.py check` over a folder with two logs.
  The "practice" buttons make a folder with the same tools (`notebook.py init/record/export`,
  `encounter.py run`), with throwaway keys made for that folder.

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
import hashlib
import hmac
import json
import os
import re
import secrets
import select
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
DEMOS = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(DEMOS))
sys.path.insert(0, DEMOS)
import local_server  # noqa: E402

SIGNIN = os.path.join(ROOT, "tools", "sign-in", "signin.py")
NOTEBOOK = os.path.join(ROOT, "tools", "machine-notebook", "notebook.py")
ENCOUNTER = os.path.join(DEMOS, "robot-sim", "encounter", "encounter.py")
KEY_NAME = "my.key"
KEYID_NAME = "my.keyid"
MAX_BODY = 4096
MAX_DEPTH = 8
MAX_LIST = 200
TOOL_S = 300
NAME = re.compile(r"[^/\\\x00]{1,128}")
KEYID = re.compile(r"tet-ed25519:([0-9a-f]{64})")
TEMP_DIR = ".console-temp"  # the console's own folder for practice steps; nothing else is ever removed
PRACTICE_TMP = re.compile(r"(device|flight)-[a-z0-9_]{8}")
# A practice chain for the practice folders only (the notebook signs for a chain id; this one is made up).
PRACTICE_CHAIN = {"TET_CHAIN_ID": "tet-console-practice",
                  "TET_GENESIS_HASH": hashlib.sha256(b"tet console practice chain").hexdigest()}
PAGE_FILES = {"/app.js": ("app.js", "text/javascript; charset=utf-8"),
              "/app.css": ("app.css", "text/css; charset=utf-8")}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
NOTICE = (b"<!doctype html><meta charset=utf-8><title>TET console</title>"
          b"<p>Open the address the console printed when it started (it ends in ?t=...).</p>")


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
    def __init__(self, work, records, tet_cli):
        self.work = os.path.abspath(work)
        self.records = os.path.abspath(records)
        self.tet_cli = os.path.abspath(tet_cli)
        self.token = secrets.token_urlsafe(24)
        self.lock = threading.Lock()
        os.makedirs(self.work, mode=0o700, exist_ok=True)
        os.makedirs(self.records, mode=0o700, exist_ok=True)
        # A practice step that was killed half-way can leave its temp folder (and its throwaway key)
        # in <work>/.console-temp, which only the console makes. Only folders there that are named as
        # mkdtemp names them are removed; nothing else in <work> or the records folder is touched.
        self.temp = os.path.join(self.work, TEMP_DIR)
        if os.path.isdir(self.temp) and not os.path.islink(self.temp):
            for n in os.listdir(self.temp):
                q = os.path.join(self.temp, n)
                if PRACTICE_TMP.fullmatch(n) and os.path.isdir(q) and not os.path.islink(q):
                    shutil.rmtree(q, ignore_errors=True)

    def temp_dir(self, prefix):
        if os.path.islink(self.temp):
            raise Refused(409, "tool", f"{TEMP_DIR} in the console folder is a link; remove it")
        os.makedirs(self.temp, mode=0o700, exist_ok=True)
        return tempfile.mkdtemp(prefix=prefix, dir=self.temp)

    # ── running the tools ──────────────────────────────────────────────────────────────────

    def run(self, argv, extra_env=None, stdin=None):
        r = subprocess.run([sys.executable] + argv, input=stdin, capture_output=True, text=True,
                           env=tool_env(extra_env), timeout=TOOL_S, cwd=self.work)
        return r.returncode, r.stdout, r.stderr

    @property
    def key_path(self):
        return os.path.join(self.work, KEY_NAME)

    def known_keyid(self):
        p = os.path.join(self.work, KEYID_NAME)
        try:
            with open(p) as f:
                m = KEYID.fullmatch(f.read().strip())
        except OSError:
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

    def state(self):
        k = self.known_keyid()
        has_file = os.path.lexists(self.key_path)
        return {"key": self.key_view(k) if (k and has_file) else None, "key_file_present": has_file,
                "records": self.records, "connected": {"machine": False, "job": False}}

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
            fd = os.open(os.path.join(self.work, KEYID_NAME), os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(made + "\n")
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
        rc, out, err = self.run([NOTEBOOK, "--tet-cli", self.tet_cli, "verify", "--dir", d, "--pin", pin])
        if rc not in (0, 1):
            raise Refused(409, "tool", (err.strip().splitlines() or ["no answer"])[-1][:300])
        return parse_verify(rc, out)

    # ── screen 5 ───────────────────────────────────────────────────────────────────────────

    def check_handover(self, names):
        if not names:
            raise Refused(400, "path", "choose a hand-over folder")
        d = self.resolve(names)
        reg = os.path.join(d, "registry")
        logs = sorted(n for n in os.listdir(d) if n.startswith("aircraft-") and os.path.isdir(os.path.join(d, n))
                      and not os.path.islink(os.path.join(d, n)))
        if not os.path.isdir(reg) or os.path.islink(reg) or len(logs) != 2:
            raise Refused(409, "not-handover", "a hand-over folder holds registry/ and two logs, aircraft-<name>")
        pins = [os.path.join(reg, n[len("aircraft-"):] + ".pin") for n in logs]
        if not all(os.path.isfile(p) and not os.path.islink(p) for p in pins):
            raise Refused(409, "not-handover", "registry/ has no pin for each log")
        rc, out, err = self.run([ENCOUNTER, "check", "--dir", os.path.join(d, logs[0]), "--pin", pins[0], "--registry", reg,
                                 "--other", os.path.join(d, logs[1]), "--other-pin", pins[1]], {"TET_CLI": self.tet_cli})
        if rc not in (0, 1):
            raise Refused(409, "tool", (err.strip().splitlines() or ["no answer"])[-1][:300])
        return parse_encounter(rc, out)

    # ── practice folders (the same tools, throwaway keys) ─────────────────────────────────

    def practice_record(self):
        with self.lock:
            name = self.free_name("practice-machine")
            dev = self.temp_dir("device-")
            try:
                d = os.path.join(dev, "device")
                steps = [([NOTEBOOK, "--tet-cli", self.tet_cli, "init", "--dir", d], None)]
                for v in (21, 22, 21):
                    steps.append(([NOTEBOOK, "--tet-cli", self.tet_cli, "record", "--dir", d, "--source", "stdin-json"],
                                  json.dumps({"value": v, "unit": "celsius"})))
                steps.append(([NOTEBOOK, "--tet-cli", self.tet_cli, "export", "--dir", d, "--out", os.path.join(self.records, name)], None))
                for argv, stdin in steps:
                    rc, _, err = self.run(argv, PRACTICE_CHAIN, stdin)
                    if rc != 0:
                        raise Refused(409, "tool", (err.strip().splitlines() or ["no answer"])[-1][:300])
                shutil.copyfile(os.path.join(d, "device.pin"), os.path.join(self.records, name + ".pin"))
            finally:
                shutil.rmtree(dev, ignore_errors=True)  # the practice device's key goes with it
            return {"path": [name]}

    def practice_handover(self):
        with self.lock:
            name = self.free_name("practice-handover")
            tmp = self.temp_dir("flight-")
            try:
                rc, _, err = self.run([ENCOUNTER, "run", "--work", tmp], {"TET_CLI": self.tet_cli})
                if rc != 0:
                    raise Refused(409, "tool", (err.strip().splitlines() or ["no answer"])[-1][:300])
                out = os.path.join(self.records, name)
                os.makedirs(out)
                # a hand-over holds the two logs and the registry of pins, not the aircraft's own keys
                for n in sorted(os.listdir(tmp)):
                    if n.startswith("aircraft-") or n == "registry":
                        shutil.copytree(os.path.join(tmp, n), os.path.join(out, n), symlinks=True,
                                        ignore=shutil.ignore_patterns("device.key"))
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
            return {"path": [name]}

    def free_name(self, base):
        for i in range(1, 1000):
            n = base if i == 1 else f"{base}-{i}"
            if not os.path.lexists(os.path.join(self.records, n)) and not os.path.lexists(os.path.join(self.records, n + ".pin")):
                return n
        raise Refused(409, "full", "too many practice folders")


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
    problems = [] if verdict == "VALID" else [
        ln.strip() for ln in rest if ln.startswith("  ") and not ln.strip().endswith(" checked") and ": agree: " not in ln]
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
            if n < 0 or n > MAX_BODY:
                return self.send_json(413, {"error": "size"})
            raw = self.rfile.read(n) if n else b"{}"
            try:
                body = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                return self.send_json(400, {"error": "body"})
            if not isinstance(body, dict):
                return self.send_json(400, {"error": "body"})
            routes = {
                "/api/state": lambda: console.state(),
                "/api/key/new": lambda: console.key_new(),
                "/api/key/use": lambda: console.key_use(),
                "/api/folders": lambda: console.list_folder(body.get("path", [])),
                "/api/record/check": lambda: console.check_record(body.get("path")),
                "/api/handover/check": lambda: console.check_handover(body.get("path")),
                "/api/practice/record": lambda: console.practice_record(),
                "/api/practice/handover": lambda: console.practice_handover(),
            }
            if self.path in ("/api/machine/add", "/api/job/send"):
                return self.send_json(409, {"error": "not-connected"})
            fn = routes.get(self.path)
            if fn is None:
                return self.send_json(404, {"error": "not found"})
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
    a = ap.parse_args()
    if not os.path.isfile(a.tet_cli):
        sys.exit("tet-cli not found: set TET_CLI or give --tet-cli")
    console = Console(a.work, a.records or os.path.join(a.work, "records"), a.tet_cli)
    local_server.serve(make_handler(console), a.port, "?t=" + console.token)


if __name__ == "__main__":
    main()
