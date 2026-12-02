#!/usr/bin/env python3
"""The console v0 answers only its own page, never shows a key, and reports the tools' own verdicts.

Each test (but one, which imports console.py to count the tools a check runs) starts console.py as a user does (python3 console.py --work <empty> --port 0), against the
real tools (signin.py, notebook.py, encounter.py) and the real tet-cli. Throwaway keys live in the
test's temp folder; no assertion message prints a response that could hold a phrase.

  - requests: the server is reachable on 127.0.0.1 and not on this computer's other address; another
    Host is refused for its Host; a missing, wrong or short token is refused for its token, also with a
    correct Host and body; an oversized or malformed body is refused for its size or body; every
    folder a request names outside the records folder (.., a name holding /, a hidden name, an
    absolute path, a symbolic link out) is refused for its path;
  - the key: the first run leaves exactly one key file, mode 0600, and the id the sign-in accepted;
    a second start does not replace it (same bytes, same inode); two requests at once make one key;
  - no response body, no page file and no line the server prints holds the phrase or three of its
    words in a row, over a full run of every route (the browser check repeats this on the page);
  - a tampered record reads INVALID with the first reason notebook.py verify itself gives;
  - the buttons of the steps that are not connected change nothing in the console folder;
  - a second start opens on the key that is there ("existing") and never makes one over it; a key file
    that was moved, made a link or made readable by others is reported for that, and nothing changes it;
  - the receiver's page (--receive FOLDER) reads INVALID, with the tool's own reason, for a changed
    record, for each signature half swapped for a valid one over other bytes, and for a log of another
    job; it answers only its state and its one check, makes no folder and writes no file;
  - a start refuses a records folder that is, holds or sits inside <work>/.console-temp, and names a
    port that is taken in one line; a second console on the same folder leaves the first one's practice
    step alone; an id is shown as the key only after a sign-in with the file worked in this start; a
    new key never writes through an old id file; an id file that is not text gets an answer; a tool
    that stops without a verdict is reported as a tool failure, not as INVALID;
  - a hand-over check the tool did not finish is a tool failure; a hand-over folder over 20000 entries or
    64 MiB, or with anything in registry/ but small plain files, is refused before the tool copies it;
    a hard-linked key file is named; a key file swapped after the sign-in is no longer shown;
  - an unreadable folder gets an answer (409 "unreadable"), not a dropped request (skipped when run
    as a user who can read a mode-000 folder, such as root); the folder list is cut after it is
    filtered, and says how many there were; a start removes the temp folders a killed practice step
    left in <work>/.console-temp, and no folder of the user's, whatever its name;
  - from a fresh folder, the steps the page names reach a checked record and a checked hand-over
    (FirstUse); the machine's folders are made by fixtures.py with the real tools, and the page holds no
    made-up record, job or machine;
  - a record folder, or a hand-over's two logs, over the record bound is refused before any tool runs,
    naming the bound; a name with a control character is refused (in a request, inside a hand-over
    folder, and as the folder given to --receive); a registry with a third key's pin is refused; a VALID
    hand-over says each log may be missing its newest records; --receive checks the folder the system
    opens for "<link>/..";
  - through the running console: a record folder or a hand-over log whose records/ is a link or a file
    is refused ("not-record") before any tool runs, and a folder over the record bound is refused with
    the bound named; a tool answer without its verdict line is a tool failure even when its other lines
    read as reasons; each check's table on the page has a message, in English and Japanese, for a check
    that ran out of time and for each refusal above.

Not judged here: the tools' own checks (their tests judge them); what a program running as this user
can read (the key file is readable by it); the page's look (browser_check.mjs, run by hand).

    TET_CLI=path/to/tet-cli python3 prep/demos/console-v0/test_console_v0.py
"""

import concurrent.futures
import hashlib
import http.client
import json
import os
import re
import select
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
CONSOLE = os.path.join(HERE, "console.py")
NOTEBOOK = os.path.join(ROOT, "tools", "machine-notebook", "notebook.py")
SIGNIN = os.path.join(ROOT, "tools", "sign-in", "signin.py")
ENCOUNTER = os.path.join(ROOT, "prep", "demos", "robot-sim", "encounter", "encounter.py")
TET_CLI = os.path.abspath(os.environ.get("TET_CLI") or os.path.join(ROOT, "target", "release", "tet-cli"))
os.environ["TET_CLI"] = TET_CLI  # fixtures.py (the machine's side of a test) runs the same tet-cli
sys.path.insert(0, HERE)
import fixtures  # noqa: E402


class Console:
    """console.py started as a user starts it; .out collects every line it prints."""

    def __init__(self, work, extra=()):
        self.work = work
        env = {k: v for k, v in os.environ.items() if k != "TET_MNEMONIC"}
        env.update(TET_CLI=TET_CLI, PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1")
        self.p = subprocess.Popen([sys.executable, CONSOLE, "--work", work, "--port", "0", *extra], stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, env=env)
        if os.environ.get("CONSOLE_TEST_PIDS"):  # a controls run accounts for every console it started
            with open(os.environ["CONSOLE_TEST_PIDS"], "a") as f:
                f.write(f"{self.p.pid}\n")
        self.out, end = b"", time.time() + 60
        self.port = self.token = None
        while self.port is None and time.time() < end and self.p.poll() is None:
            r, _, _ = select.select([self.p.stdout], [], [], 1)
            if r:
                line = self.p.stdout.readline()
                self.out += line
                m = re.match(rb"open http://127\.0\.0\.1:(\d+)/\?t=([A-Za-z0-9_-]+)\n", line)
                if m:
                    self.port, self.token = int(m.group(1)), m.group(2).decode()
        if self.port is None:
            self.stop()
            raise AssertionError("console did not print its address")
        self.bodies = []

    def request(self, method, path, body=b"", headers=None, token=True, host=None):
        h = {"Host": host or f"127.0.0.1:{self.port}", "Content-Type": "application/json"}
        if token is True:
            h["X-Console-Token"] = self.token
        elif token:
            h["X-Console-Token"] = token
        h.update(headers or {})
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=300)
        try:
            c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            for k, v in h.items():
                c.putheader(k, v)
            if "Content-Length" not in h:
                c.putheader("Content-Length", str(len(body)))
            c.endheaders()
            if body:
                c.send(body)
            r = c.getresponse()
            data = r.read()
        except (http.client.RemoteDisconnected, ConnectionResetError, BrokenPipeError):
            return 0, None, b""  # the server dropped the request: no answer, which no assertion accepts
        finally:
            c.close()
        self.bodies.append(data)
        try:
            j = json.loads(data)
        except ValueError:
            j = None
        return r.status, j, data

    def post(self, path, obj=None, **kw):
        return self.request("POST", path, json.dumps(obj or {}).encode(), **kw)

    def stop(self):
        if self.p.stdout.closed:
            return
        if self.p.poll() is None:
            self.p.terminate()
            try:
                self.p.wait(10)
            except subprocess.TimeoutExpired:
                self.p.kill()
                self.p.wait()
        rest = self.p.stdout.read()
        self.out += rest or b""
        self.p.stdout.close()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="console-v0-test-")
        self.work = os.path.join(self.tmp, "work")
        self.c = Console(self.work)
        self.records = os.path.join(self.work, "records")

    def machine(self, name="machine-1"):
        """A machine's exported record and its pin, put in the records folder as the page asks."""
        fixtures.machine_record(self.records, name)
        return [name]

    def handover(self, name="handover-1"):
        fixtures.handover(self.records, name)
        return [name]

    def tearDown(self):
        self.c.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def error_of(self, res):
        st, j, _ = res
        return st, (j or {}).get("error")


def other_address():
    """This computer's address on its network, if it has one (a UDP connect sends nothing)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))
        a = s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()
    return None if a.startswith("127.") or a == "0.0.0.0" else a


class Requests(Base):
    def test_answers_on_loopback_and_not_on_the_network_address(self):
        st, _, _ = self.c.request("GET", f"/?t={self.c.token}", token=False)
        self.assertEqual(st, 200)
        addr = other_address()
        if addr is None:
            self.skipTest("this computer has no network address to try")
        s = socket.socket()
        s.settimeout(5)
        try:
            refused = s.connect_ex((addr, self.c.port)) != 0
        finally:
            s.close()
        self.assertTrue(refused, "the console answered on this computer's network address, not only on 127.0.0.1")

    def test_another_host_is_refused_for_its_host(self):
        for host in ("attacker.example", f"attacker.example:{self.c.port}", f"127.0.0.1:{self.c.port + 1}", "127.0.0.1"):
            self.assertEqual(self.error_of(self.c.request("GET", f"/?t={self.c.token}", token=False, host=host)), (403, "host"), host)
            self.assertEqual(self.error_of(self.c.post("/api/state", host=host)), (403, "host"), host)

    def test_a_missing_or_wrong_token_is_refused_for_its_token(self):
        good = self.c.post("/api/state")
        self.assertEqual(good[0], 200)
        for tok in (False, "x" * len(self.c.token), self.c.token[:-1], self.c.token + "x", ""):
            self.assertEqual(self.error_of(self.c.post("/api/state", token=tok)), (401, "token"), f"token variant {len(tok or '')}")
            self.assertEqual(self.error_of(self.c.post("/api/key/new", token=tok)), (401, "token"))
        for path in ("/app.js", "/app.css", "/app.js?t=" + "x" * len(self.c.token), "/anything"):
            self.assertEqual(self.error_of(self.c.request("GET", path, token=False)), (401, "token"), path)
        self.assertFalse(os.path.exists(os.path.join(self.work, "my.key")), "a refused request made a key")

    def test_the_bare_page_without_the_token_holds_neither_the_token_nor_the_page(self):
        for path in ("/", "/?t=", "/?t=" + "x" * len(self.c.token), "/?t=" + self.c.token[:-1]):
            st, _, body = self.c.request("GET", path, token=False)
            self.assertEqual(st, 200, path)
            self.assertNotIn(self.c.token.encode(), body, path)
            self.assertNotIn(b"app.js", body, path)
        st, _, body = self.c.request("GET", f"/?t={self.c.token}", token=False)
        self.assertIn(b"app.js?t=" + self.c.token.encode(), body)

    def test_an_oversized_or_malformed_body_is_refused_for_its_size_or_body(self):
        self.assertEqual(self.error_of(self.c.request("POST", "/api/folders", b"{" + b" " * 5000 + b"}")), (413, "size"))
        for raw in (b"{", b"\xff\xfe", b"[1,2]", b'"path"', b"null"):
            self.assertEqual(self.error_of(self.c.request("POST", "/api/folders", raw)), (400, "body"), raw)
        for length in ("+2", "1_0", "2,2", "0x2"):
            self.assertEqual(self.error_of(self.c.request("POST", "/api/folders", b"{}", headers={"Content-Length": length})),
                             (400, "body"), f"Content-Length {length!r}")
        self.assertEqual(self.error_of(self.c.request("POST", "/api/folders", b"{}", headers={"Transfer-Encoding": "chunked"})),
                         (400, "body"), "a chunked body")

    def test_a_folder_outside_the_records_folder_is_refused_for_its_path(self):
        rec = os.path.join(self.work, "records")
        outside = os.path.join(self.tmp, "outside")
        os.makedirs(os.path.join(outside, "secret"))
        os.symlink(outside, os.path.join(rec, "link"))
        os.makedirs(os.path.join(rec, "real", "inner"))
        os.symlink(outside, os.path.join(rec, "real", "inner", "out"))
        self.assertEqual(self.c.post("/api/folders", {"path": ["real"]})[0], 200)
        name, link, many = "not a folder name", "a symbolic link", "a folder is a list of at most 8 names"
        cases = [([".."], name), (["..", ".."], name), (["real", "..", ".."], name), (["real/../.."], name), ([outside], name),
                 (["/etc"], name), ([".hidden"], name), (["\ud800"], name), (["a\udfffb"], name), (["."], name), ([""], name), (["a\x00b"], name), ([1], name),
                 (["link"], link), (["link", "secret"], link), (["real", "inner", "out"], link),
                 ("real", many), (["x"] * 9, many)]
        for route in ("/api/folders", "/api/record/check", "/api/handover/check"):
            for path, why in cases:
                st, j, _ = self.c.post(route, {"path": path})
                self.assertEqual((st, (j or {}).get("error"), (j or {}).get("detail")), (400, "path", why), f"{route} {path!r}")

    def test_an_unreadable_folder_is_refused_with_an_answer(self):
        locked = os.path.join(self.work, "records", "locked")
        os.makedirs(locked)
        os.chmod(locked, 0)
        try:
            if os.access(locked, os.R_OK):
                self.skipTest("this user can read a mode-000 folder")
            for route in ("/api/folders", "/api/handover/check"):
                self.assertEqual(self.error_of(self.c.post(route, {"path": ["locked"]})), (409, "unreadable"), route)
        finally:
            os.chmod(locked, 0o700)

    def test_the_folder_list_is_cut_after_filtering_and_says_so(self):
        rec = os.path.join(self.work, "records")
        for i in range(250):
            with open(os.path.join(rec, f"a{i:03d}"), "w") as f:
                f.write("x")
        os.makedirs(os.path.join(rec, "zz-record"))
        st, j, _ = self.c.post("/api/folders", {"path": []})
        self.assertEqual((st, [x["name"] for x in j["folders"]], j["total"]), (200, ["zz-record"], 1))
        for i in range(205):
            os.makedirs(os.path.join(rec, f"d{i:03d}"))
        st, j, _ = self.c.post("/api/folders", {"path": []})
        self.assertEqual((len(j["folders"]), j["total"], j["max"]), (200, 206, 200))

    def test_the_folder_list_names_only_folders_under_the_records_folder(self):
        rec = os.path.join(self.work, "records")
        os.makedirs(os.path.join(rec, "a"))
        with open(os.path.join(rec, "a.pin"), "w") as f:
            f.write("x\n")
        os.symlink(self.tmp, os.path.join(rec, "b"))
        st, j, _ = self.c.post("/api/folders", {"path": []})
        self.assertEqual((st, [x["name"] for x in j["folders"]]), (200, ["a"]))


def snapshot(top):
    out = {}
    for d, dirs, files in os.walk(top):
        for n in dirs + files:
            p = os.path.join(d, n)
            st = os.lstat(p)
            h = None
            if os.path.isfile(p) and not os.path.islink(p):
                with open(p, "rb") as f:
                    h = hashlib.sha256(f.read()).hexdigest()
            out[os.path.relpath(p, top)] = (st.st_mode, st.st_size, st.st_mtime_ns, st.st_ino, h)
    return out


def phrase_in(path):
    with open(path) as f:
        words = f.read().split()
    assert len(words) in (12, 24), "the key file does not hold a 12- or 24-word phrase"
    return words


def leaks(blob, words):
    """True when blob holds the phrase, or any three of its words in a row (whitespace of any kind)."""
    text = blob.decode("utf-8", "replace") if isinstance(blob, bytes) else blob
    flat = re.sub(r"\s+", " ", text)
    if " ".join(words) in flat:
        return True
    return any(re.search(r"\b" + r"\W+".join(map(re.escape, words[i:i + 3])) + r"\b", flat) for i in range(len(words) - 2))


class Start(unittest.TestCase):
    def test_a_start_removes_only_what_a_killed_practice_step_left(self):
        tmp = tempfile.mkdtemp(prefix="console-v0-test-")
        try:
            work = os.path.join(tmp, "work")
            left = os.path.join(work, ".console-temp", "device-ab12cd_3")
            os.makedirs(left)
            with open(os.path.join(left, "device.key"), "w") as f:
                f.write("left over\n")
            mine = [os.path.join(work, n) for n in ("device-ab12cd_3", "flight-20251103", "device-BACKUP01", "device-mine")]
            mine += [os.path.join(work, "records", "device-rec00001"), os.path.join(work, ".console-temp", "device-mine")]
            for d in mine:
                os.makedirs(d)
                with open(os.path.join(d, "keep.txt"), "w") as f:
                    f.write("the user's\n")
            c = Console(work)
            c.stop()
            self.assertFalse(os.path.exists(left), "the leftover practice folder is still there")
            self.assertEqual([d for d in mine if not os.path.exists(os.path.join(d, "keep.txt"))], [], "a folder that is not the console's was removed")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class Key(Base):
    def test_the_first_run_leaves_exactly_one_key_file_mode_0600(self):
        st, j, _ = self.c.post("/api/key/new")
        holders = []
        for d, _, files in os.walk(self.work):
            for n in files:
                p = os.path.join(d, n)
                with open(p, "rb") as f:
                    if re.fullmatch(rb"\s*([a-z]+ ){11}([a-z]+ ){0,12}[a-z]+\s*", f.read()):
                        holders.append(os.path.relpath(p, self.work))
        self.assertEqual(holders, ["my.key"])
        self.assertEqual(os.stat(os.path.join(self.work, "my.key")).st_mode & 0o7777, 0o600)
        self.assertEqual(st, 200, (j or {}).get("error"))
        self.assertRegex(j["key"]["id"], r"^tet-ed25519:[0-9a-f]{64}$")
        self.assertEqual(j["key"]["short"], j["key"]["hex"][:4] + " " + j["key"]["hex"][4:8])
        with open(os.path.join(self.work, "my.keyid")) as f:
            self.assertEqual(f.read().strip(), j["key"]["id"])

    def test_a_second_start_does_not_replace_the_key(self):
        st, j, _ = self.c.post("/api/key/new")
        self.assertEqual(st, 200)
        first = snapshot(self.work)["my.key"]
        self.c.stop()
        self.c = Console(self.work)
        st, j2, _ = self.c.post("/api/state")
        self.assertEqual((j2["key"], j2["known"], j2["start"]), (None, True, "existing"))
        self.assertEqual(self.error_of(self.c.post("/api/key/new")), (409, "exists"))
        self.assertEqual(snapshot(self.work)["my.key"], first)
        st, j3, _ = self.c.post("/api/key/use")
        self.assertEqual((st, j3["key"]["id"]), (200, j["key"]["id"]))
        self.assertEqual(self.c.post("/api/state")[1]["key"]["id"], j["key"]["id"])

    def test_two_requests_at_once_make_one_key(self):
        with concurrent.futures.ThreadPoolExecutor(3) as ex:
            res = list(ex.map(lambda _: self.error_of(self.c.post("/api/key/new")), range(3)))
        self.assertEqual(sorted(res, key=str), sorted([(200, None), (409, "exists"), (409, "exists")], key=str))
        self.assertEqual(sorted(n for n in os.listdir(self.work) if n.startswith("my.")), ["my.key", "my.keyid"])

    def test_no_output_holds_the_phrase_over_every_route(self):
        c = self.c
        self.assertEqual(c.post("/api/key/new")[0], 200)
        words = phrase_in(os.path.join(self.work, "my.key"))
        self.machine(), self.handover()
        steps = [("POST", "/api/state", {}), ("POST", "/api/key/use", {}), ("POST", "/api/key/new", {}),
                 ("POST", "/api/folders", {"path": []}),
                 ("POST", "/api/record/check", {"path": ["machine-1"]}),
                 ("POST", "/api/handover/check", {"path": ["handover-1"]}), ("POST", "/api/machine/add", {"code": "K7Q4M2"}),
                 ("POST", "/api/job/send", {"job": 0}), ("POST", "/api/folders", {"path": ["machine-1"]})]
        for m, p, b in steps:
            c.post(p, b)
        for p in (f"/?t={c.token}", f"/app.js?t={c.token}", f"/app.css?t={c.token}", "/"):
            st, _, _ = c.request("GET", p, token=False)
            self.assertEqual(st, 200, p)
        self.assertGreaterEqual(len(c.bodies), len(steps) + 5)
        bad = [i for i, b in enumerate(c.bodies) if leaks(b, words)]
        self.assertEqual(bad, [], "a response holds the phrase or three of its words in a row (response numbers)")
        c.stop()
        self.assertFalse(leaks(c.out, words), "a line the console printed holds the phrase")
        self.assertEqual(c.out.count(b"\n"), 1, "the console printed more than its address line")
        rec = os.path.join(self.work, "records")
        self.assertEqual([p for p in snapshot(rec) if p.endswith("device.key")], [], "a folder kept a machine's key")


class Record(Base):
    def verify_first_reason(self, d):
        r = subprocess.run([sys.executable, NOTEBOOK, "--tet-cli", TET_CLI, "verify", "--dir", d, "--pin", d + ".pin"],
                           capture_output=True, text=True)
        lines = r.stdout.splitlines()
        self.assertEqual((r.returncode, lines[0]), (1, "INVALID"))
        return lines[1].strip()

    def test_a_tampered_record_reads_invalid_with_the_tools_own_reason(self):
        name = self.machine()[0]
        st, good, _ = self.c.post("/api/record/check", {"path": [name]})
        self.assertEqual((st, good["verdict"], good["problems"]), (200, "VALID", []))
        self.assertIn("which key signed each record", good["shows"])
        self.assertIn("who runs the machine", good["does_not_show"])
        d = os.path.join(self.work, "records", name)
        rec = os.path.join(d, "records", "2.json")
        with open(rec, "rb") as f:
            raw = f.read()
        self.assertIn(b"22", raw)
        with open(rec, "wb") as f:
            f.write(raw.replace(b"22", b"23", 1))
        want = self.verify_first_reason(d)
        st, bad, _ = self.c.post("/api/record/check", {"path": [name]})
        self.assertEqual(st, 200)
        self.assertEqual(bad["verdict"], "INVALID")
        self.assertEqual(bad["problems"][0], want)

    def test_a_tampered_handover_reads_invalid(self):
        name = self.handover()[0]
        st, good, _ = self.c.post("/api/handover/check", {"path": [name]})
        self.assertEqual((st, good["verdict"]), (200, "VALID"))
        enc = os.path.join(self.work, "records", name, "aircraft-A", "encounters")
        target = os.path.join(enc, sorted(os.listdir(enc))[0], "seen.0.json")
        with open(target) as f:
            body = f.read()
        m = re.search(r'"alt_m"\s*:\s*(-?[0-9.]+)', body)
        self.assertIsNotNone(m, "the encounter message has no altitude to edit")
        with open(target, "w") as f:
            f.write(body[:m.start(1)] + "999" + body[m.end(1):])
        st, bad, _ = self.c.post("/api/handover/check", {"path": [name]})
        self.assertEqual((st, bad["verdict"]), (200, "INVALID"))
        self.assertTrue(bad["problems"], "INVALID with no reason")


class DayTwo(Base):
    def test_a_second_start_opens_on_the_existing_key_and_never_remakes_it(self):
        st, j, _ = self.c.post("/api/key/new")
        self.assertEqual(st, 200)
        key = os.path.join(self.work, "my.key")
        first = snapshot(self.work)["my.key"]
        st, s1, _ = self.c.post("/api/state")
        self.assertEqual((s1["start"], s1["last"]), ("existing", None))
        p = {"path": self.machine()}
        st, r, _ = self.c.post("/api/record/check", {"path": p["path"]})
        self.assertEqual(r["verdict"], "VALID")
        self.c.stop()
        self.c = Console(self.work)
        st, s2, _ = self.c.post("/api/state")
        self.assertEqual((st, s2["start"], s2["known"], s2["key_problem"]), (200, "existing", True, None),
                         "a second start did not open on the key that is there")
        self.assertEqual(s2["last"], {"what": "record", "path": p["path"], "verdict": "VALID"})
        st, u, _ = self.c.post("/api/key/use")
        self.assertEqual((st, u["key"]["id"]), (200, j["key"]["id"]))
        self.assertEqual(self.c.post("/api/state")[1]["key"]["id"], j["key"]["id"])
        self.assertEqual(self.error_of(self.c.post("/api/key/new")), (409, "exists"))
        self.assertEqual(snapshot(self.work)["my.key"], first, "the key file changed")
        self.assertEqual(os.stat(key).st_mode & 0o7777, 0o600)

    def test_a_moved_linked_or_wider_key_file_is_reported_and_left_as_it_is(self):
        st, j, _ = self.c.post("/api/key/new")
        self.assertEqual(st, 200)
        key = os.path.join(self.work, "my.key")
        kept = os.path.join(self.tmp, "kept.key")
        os.rename(key, kept)
        self.c.stop()
        self.c = Console(self.work)
        st, s, _ = self.c.post("/api/state")
        self.assertEqual((s["start"], s["key"], s["lost"]), ("lost", None, key), "a moved key file was not reported as lost")
        os.symlink(kept, key)
        st, s, _ = self.c.post("/api/state")
        self.assertEqual((s["start"], s["key_problem"]), ("existing", "link"))
        st, u, _ = self.c.post("/api/key/use")
        self.assertEqual((st, u["error"]), (409, "signin"))
        self.assertIn("symbolic link", u["detail"])
        self.assertTrue(os.path.islink(key))
        os.unlink(key)
        os.rename(kept, key)
        os.link(key, kept)  # a second name for the key file
        st, s, _ = self.c.post("/api/state")
        self.assertEqual((s["start"], s["key_problem"]), ("existing", "link"), "a hard-linked key file was not named")
        os.unlink(kept)
        os.chmod(key, 0o640)
        st, s, _ = self.c.post("/api/state")
        self.assertEqual((s["start"], s["key_problem"]), ("existing", "mode"))
        st, u, _ = self.c.post("/api/key/use")
        self.assertEqual((st, u["error"]), (409, "signin"))
        self.assertIn("wider than 0600", u["detail"])
        self.assertEqual(os.stat(key).st_mode & 0o7777, 0o640, "the console changed the key file's mode")
        self.assertEqual(self.error_of(self.c.post("/api/key/new")), (409, "exists"))


def tool_lines(d):
    """encounter.py check run directly on hand-over folder d: (exit code, its stripped output lines)."""
    r = subprocess.run([sys.executable, ENCOUNTER, "check", "--dir", os.path.join(d, "aircraft-A"), "--pin",
                        os.path.join(d, "registry", "A.pin"), "--registry", os.path.join(d, "registry"),
                        "--other", os.path.join(d, "aircraft-B"), "--other-pin", os.path.join(d, "registry", "B.pin")],
                       capture_output=True, text=True, env={**os.environ, "TET_CLI": TET_CLI})
    return r.returncode, [ln.strip() for ln in r.stdout.splitlines()]


class Receive(Base):
    """The receiver's page, on copies of two hand-overs made by the real tools (fixtures.py)."""

    def setUp(self):
        super().setUp()
        self.good, self.other = (os.path.join(self.records, self.handover(n)[0]) for n in ("handover-1", "handover-2"))
        self.given = os.path.join(self.tmp, "given", "harbour-bay3")
        shutil.copytree(self.good, self.given, symlinks=True)

    def start(self):
        self.c.stop()
        self.rwork = os.path.join(self.tmp, "receiver-work")
        self.c = Console(self.rwork, ("--receive", self.given))

    def restore(self):
        shutil.rmtree(self.given)
        shutil.copytree(self.good, self.given, symlinks=True)

    def test_the_receivers_page_reads_invalid_with_the_tools_own_reason(self):
        self.start()
        st, s, _ = self.c.post("/api/state")
        self.assertEqual((st, s), (200, {"mode": "receive", "folder": "harbour-bay3"}))
        st, good, _ = self.c.post("/api/receive/check")
        self.assertEqual((st, good["verdict"], good["problems"]), (200, "VALID", []))

        def changed(d):
            enc = os.path.join(d, "aircraft-A", "encounters")
            target = os.path.join(enc, sorted(os.listdir(enc))[0], "seen.0.json")
            with open(target) as f:
                body = f.read()
            m = re.search(r'"alt_m"\s*:\s*(-?[0-9.]+)', body)
            with open(target, "w") as f:
                f.write(body[:m.start(1)] + "999" + body[m.end(1):])

        def swap_half(i):
            # one half of a counter-signature is swapped for the SAME key's valid half over other bytes
            # (its seen message), so exactly that half is wrong and only a check of that half refuses it
            def f(d):
                enc = os.path.join(d, "aircraft-A", "encounters")
                e = os.path.join(enc, sorted(os.listdir(enc))[0])
                with open(os.path.join(e, "sig.0.json")) as g:
                    sig = json.load(g)
                with open(os.path.join(e, "seen.0.json.sig.json")) as g:
                    seen = json.load(g)
                self.assertEqual(sig["signatures"][i]["keyid"], seen["signatures"][i]["keyid"])
                self.assertNotEqual(sig["signatures"][i]["sig"], seen["signatures"][i]["sig"])
                sig["signatures"][i] = seen["signatures"][i]
                with open(os.path.join(e, "sig.0.json"), "w") as g:
                    json.dump(sig, g)
            return f

        def other_job(d):
            # B's log and pin come from another job (another hand-over)
            shutil.rmtree(os.path.join(d, "aircraft-B"))
            shutil.copytree(os.path.join(self.other, "aircraft-B"), os.path.join(d, "aircraft-B"), symlinks=True)
            shutil.copyfile(os.path.join(self.other, "registry", "B.pin"), os.path.join(d, "registry", "B.pin"))

        cases = [("changed record", changed, "differs from the message the encounter record names"),
                 ("ed25519 half swapped", swap_half(0), "ed25519 signature verification failed"),
                 ("ml-dsa-44 half swapped", swap_half(1), "ml-dsa-44 signature verification failed"),
                 ("log of another job", other_job, "is not in the registry")]
        for what, mutate, why in cases:
            self.restore()
            mutate(self.given)
            rc, lines = tool_lines(self.given)
            st, bad, _ = self.c.post("/api/receive/check")
            self.assertEqual((st, bad["verdict"]), (200, "INVALID"), what)
            self.assertEqual(rc, 1, what)
            self.assertIn(bad["problems"][0], lines, f"{what}: the reason is not a line the tool wrote")
            self.assertIn(why, bad["problems"][0], what)
        self.restore()
        st, again, _ = self.c.post("/api/receive/check")
        self.assertEqual(again["verdict"], "VALID")

    def test_the_receivers_page_checks_the_folder_the_system_opens(self):
        # "<link>/.." is the folder above the link's target, as the system opens it, not the folder above the link
        link = os.path.join(self.tmp, "elsewhere", "to-registry")
        os.makedirs(os.path.dirname(link))
        os.symlink(os.path.join(self.given, "registry"), link)
        self.c.stop()
        self.c = Console(os.path.join(self.tmp, "rw"), ("--receive", link + "/.."))
        st, s, _ = self.c.post("/api/state")
        self.assertEqual((st, s.get("folder")), (200, "harbour-bay3"))
        self.assertEqual(self.c.post("/api/receive/check")[1]["verdict"], "VALID")

    def test_the_receivers_page_answers_only_its_check_and_writes_nothing(self):
        parent = os.path.dirname(self.given)
        before = snapshot(parent)
        self.start()
        routes = ("/api/key/new", "/api/key/use", "/api/folders", "/api/record/check", "/api/handover/check",
                  "/api/practice/record", "/api/practice/handover", "/api/machine/add", "/api/job/send", "/api/anything")
        for path in routes:
            self.assertEqual(self.error_of(self.c.post(path, {"path": ["harbour-bay3"]})), (404, "receive-only"), path)
        self.assertEqual(self.c.post("/api/state")[0], 200)
        self.assertEqual(self.c.post("/api/receive/check")[1]["verdict"], "VALID")
        for p in (f"/?t={self.c.token}", f"/app.js?t={self.c.token}", f"/app.css?t={self.c.token}"):
            self.assertEqual(self.c.request("GET", p, token=False)[0], 200, p)
        self.assertEqual(snapshot(parent), before, "the receiver's page changed something next to the folder")
        self.assertFalse(os.path.exists(self.rwork), "the receiver's page made a console folder")
        self.c.stop()
        self.assertEqual(self.c.out.count(b"\n"), 1, "the receiver's console printed more than its address line")


def start_refused(args):
    """console.py started with args, expected to refuse: (exit code or None if it kept running, output)."""
    env = {k: v for k, v in os.environ.items() if k != "TET_MNEMONIC"}
    env.update(TET_CLI=TET_CLI, PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.Popen([sys.executable, CONSOLE, *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    try:
        out, _ = p.communicate(timeout=30)
        return p.returncode, out.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        p.kill()
        out, _ = p.communicate()
        return None, out.decode("utf-8", "replace")


class StartRefusals(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="console-v0-test-")
        self.work = os.path.join(self.tmp, "work")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_a_records_folder_in_or_around_the_temp_folder_is_refused_and_kept(self):
        temp = os.path.join(self.work, ".console-temp")
        cases = [(os.path.join(temp, "flight-myrecord"), os.path.join(temp, "flight-myrecord", "chain.txt")),
                 (temp, os.path.join(temp, "device-abcdefgh", "chain.txt")),
                 (self.work, os.path.join(temp, "device-12345678", "chain.txt")),
                 (os.path.join(self.work, ".Console-Temp", "flight-myrecor2"), os.path.join(temp, "flight-myrecor2", "chain.txt"))]
        for records, keep in cases:
            os.makedirs(os.path.dirname(keep), exist_ok=True)
            with open(keep, "w") as f:
                f.write("the user's record\n")
            rc, out = start_refused(["--work", self.work, "--records", records, "--port", "0"])
            self.assertIsNotNone(rc, f"{records}: the console started")
            self.assertNotEqual(rc, 0, records)
            self.assertIn("--records may not be", out, records)
            self.assertTrue(os.path.exists(keep), f"{records}: a start removed the user's record")

    def test_a_port_that_is_taken_is_named_in_one_line(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        s.listen(1)
        try:
            rc, out = start_refused(["--work", self.work, "--port", str(s.getsockname()[1])])
        finally:
            s.close()
        self.assertIsNotNone(rc, "the console started on a port that was taken")
        self.assertNotEqual(rc, 0)
        self.assertNotIn("Traceback", out)
        self.assertEqual((out.count("\n"), "is taken" in out), (1, True), "not one line naming the port")


class KeyFiles(Base):
    def test_a_swapped_key_file_is_not_shown_as_your_key(self):
        st, j, _ = self.c.post("/api/key/new")
        self.assertEqual(st, 200)
        other = os.path.join(self.tmp, "other.key")
        r = subprocess.run([sys.executable, SIGNIN, "--tet-cli", TET_CLI, "key", "new", "--file", other], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        self.assertNotEqual(r.stdout.strip(), j["key"]["id"])
        os.replace(other, os.path.join(self.work, "my.key"))
        self.c.stop()
        self.c = Console(self.work)
        st, s, _ = self.c.post("/api/state")
        self.assertEqual((s["key"], s["known"]), (None, True), "an id nobody signed in with was shown as the key")
        st, u, _ = self.c.post("/api/key/use")
        self.assertEqual((st, u["error"]), (409, "signin"))
        self.assertIn("not the key this console made", u["detail"])
        self.assertIsNone(self.c.post("/api/state")[1]["key"])

    def test_a_key_file_swapped_after_the_sign_in_is_no_longer_shown(self):
        st, j, _ = self.c.post("/api/key/new")
        self.assertEqual(st, 200)
        self.assertEqual(self.c.post("/api/state")[1]["key"]["id"], j["key"]["id"])
        other = os.path.join(self.tmp, "other.key")
        r = subprocess.run([sys.executable, SIGNIN, "--tet-cli", TET_CLI, "key", "new", "--file", other], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        os.replace(other, os.path.join(self.work, "my.key"))
        self.assertIsNone(self.c.post("/api/state")[1]["key"], "the id of a key file that was swapped out is still shown")

    def test_a_new_key_never_writes_through_an_old_id_file(self):
        idp = os.path.join(self.work, "my.keyid")
        decoy = os.path.join(self.tmp, "decoy.txt")
        with open(decoy, "w") as f:
            f.write("tet-ed25519:" + "0" * 64 + "\n")
        os.link(decoy, idp)
        with open(decoy, "rb") as f:
            before = f.read()
        st, s, _ = self.c.post("/api/state")
        self.assertEqual(s["start"], "lost")
        st, j, _ = self.c.post("/api/key/new")
        self.assertEqual(st, 200, (j or {}).get("detail"))
        with open(decoy, "rb") as f:
            self.assertEqual(f.read(), before, "a new key wrote through a linked id file")
        with open(idp) as f:
            self.assertEqual(f.read().strip(), j["key"]["id"])

    def test_an_id_file_that_is_not_text_gets_an_answer(self):
        with open(os.path.join(self.work, "my.keyid"), "wb") as f:
            f.write(b"\xff\xfe")
        st, s, _ = self.c.post("/api/state")
        self.assertEqual((st, (s or {}).get("known"), (s or {}).get("start")), (200, False, "new"))


class ToolAnswers(Base):
    def test_a_tool_that_stops_without_a_verdict_is_not_read_as_invalid(self):
        j = {"path": self.machine()}
        recs = os.path.join(self.records, j["path"][0], "records")
        os.chmod(recs, 0)
        try:
            if os.access(recs, os.R_OK):
                self.skipTest("this user can read a mode-000 folder")
            self.assertEqual(self.error_of(self.c.post("/api/record/check", {"path": j["path"]})), (409, "tool"))
        finally:
            os.chmod(recs, 0o700)

    def test_a_second_console_on_the_same_folder_does_not_clean_up_while_the_first_runs(self):
        # a console that starts on a folder holding .console-temp takes its lock for the console's life
        self.c.stop()
        os.makedirs(os.path.join(self.work, ".console-temp"))
        self.c = Console(self.work)
        running = os.path.join(self.work, ".console-temp", "flight-abcd1234")
        os.makedirs(running)  # stands for a practice step of the first (older) console that is still running
        second = Console(self.work)
        second.stop()
        self.assertTrue(os.path.isdir(running), "a second console removed the first one's practice folder")
        self.c.stop()
        third = Console(self.work)  # once the first has stopped, a start cleans up as before
        third.stop()
        self.assertFalse(os.path.exists(running), "a start after the first stopped did not clean up")

    def test_a_hand_over_check_that_does_not_finish_is_a_tool_failure(self):
        # a correctly signed record in B's log names an encounter file the tool cannot read through:
        # encounter.py check stops with a traceback after it printed A's line
        run = os.path.join(self.tmp, "run")
        env = {**os.environ, "TET_CLI": TET_CLI}
        subprocess.run([sys.executable, ENCOUNTER, "run", "--work", run], check=True, capture_output=True, env=env)
        ids = []
        for n in ("A", "B"):
            with open(os.path.join(run, f"aircraft-{n}", "device.keyid")) as f:
                ids.append(f.read().strip())
        enc = json.dumps({"kind": "tet_demo_encounter_v1", "parties": sorted(ids)}, sort_keys=True, separators=(",", ":")).encode()
        h = hashlib.sha256(enc).hexdigest()
        b = os.path.join(run, "aircraft-B")
        r = subprocess.run([sys.executable, NOTEBOOK, "--tet-cli", TET_CLI, "record", "--dir", b, "--source", "stdin-json"],
                           input=json.dumps({"value": f"encounter {h} peer={ids[0]}", "unit": "encounter"}), capture_output=True, text=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr[-300:])
        e = os.path.join(b, "encounters", h)
        os.makedirs(e)
        for name, body in (("encounter.json", enc), ("seen.0.json", b"{}"), ("seen.1.json", b"{}")):
            with open(os.path.join(e, name), "wb") as f:
                f.write(body)
        given = os.path.join(self.tmp, "given", "unfinished")
        for n in ("aircraft-A", "aircraft-B", "registry"):
            shutil.copytree(os.path.join(run, n), os.path.join(given, n), ignore=shutil.ignore_patterns("device.key"))
        rc, lines = tool_lines(given)
        self.assertEqual(rc, 1)
        self.assertFalse(any(ln.startswith(("AGREE", "MISMATCH")) for ln in lines), "the tool finished; the case does not test a stop")
        self.c.stop()
        self.c = Console(os.path.join(self.tmp, "rwork"), ("--receive", given))
        self.assertEqual(self.error_of(self.c.post("/api/receive/check")), (409, "tool"))

    def test_a_hand_over_folder_too_big_or_with_odd_registry_entries_is_refused_before_the_tool(self):
        j = {"path": self.handover()}
        d = os.path.join(self.records, j["path"][0])
        pad = os.path.join(d, "aircraft-A", "pad.bin")
        with open(pad, "wb") as f:
            f.truncate(100 * 2**20)  # sparse: 100 MiB that the tool's copy would write out
        self.assertEqual(self.error_of(self.c.post("/api/handover/check", {"path": j["path"]})), (409, "too-big"))
        os.unlink(pad)
        # a pin past the size of a pin file (the registry's names are right, so only the size rule refuses it)
        with open(os.path.join(d, "registry", "A.pin"), "ab") as f:
            f.write(b"x" * 5000)
        st, r, _ = self.c.post("/api/handover/check", {"path": j["path"]})
        self.assertEqual((st, (r or {}).get("error")), (409, "not-handover"))
        self.assertIn("small plain files", r["detail"])
        # a pin that is not a plain file (a fifo in A.pin's place) is refused, and never read
        os.unlink(os.path.join(d, "registry", "A.pin"))
        os.mkfifo(os.path.join(d, "registry", "A.pin"))
        st, r, _ = self.c.post("/api/handover/check", {"path": j["path"]})
        self.assertEqual((st, (r or {}).get("error")), (409, "not-handover"))
        self.assertIn("no pin for each log", r["detail"])

    def test_a_registry_with_a_pin_for_a_third_key_is_refused(self):
        d = os.path.join(self.records, self.handover()[0])
        st, r, _ = self.c.post("/api/handover/check", {"path": ["handover-1"]})
        self.assertEqual((st, r["verdict"]), (200, "VALID"))
        shutil.copyfile(os.path.join(d, "registry", "A.pin"), os.path.join(d, "registry", "C.pin"))
        st, r, _ = self.c.post("/api/handover/check", {"path": ["handover-1"]})
        self.assertEqual((st, (r or {}).get("error")), (409, "not-handover"))
        self.assertIn("nothing else", r["detail"])

    def test_a_name_with_a_control_character_is_refused_and_never_reaches_a_tool(self):
        forged = "job-17\nsecond line"
        made = os.path.join(self.records, self.machine()[0])
        os.rename(made, os.path.join(self.records, forged))
        os.rename(made + ".pin", os.path.join(self.records, forged + ".pin"))  # so only the name rule stands in the way
        self.assertEqual(self.error_of(self.c.post("/api/record/check", {"path": [forged]})), (400, "path"))
        d = os.path.join(self.records, self.handover()[0])
        os.makedirs(os.path.join(d, "notes\nsecond line"))
        st, r, _ = self.c.post("/api/handover/check", {"path": ["handover-1"]})
        self.assertEqual((st, (r or {}).get("error")), (409, "not-handover"))
        self.assertIn("control character", r["detail"])
        given = os.path.join(self.tmp, "given", forged)
        shutil.copytree(os.path.join(self.records, "handover-1"), given)
        shutil.rmtree(os.path.join(given, "notes\nsecond line"))
        code, out = start_refused(["--work", os.path.join(self.tmp, "rw"), "--port", "0", "--receive", given])
        self.assertEqual(code, 1, out)
        self.assertIn("control character", out)

    def test_a_valid_hand_over_still_says_the_newest_records_may_be_missing(self):
        d = os.path.join(self.records, self.handover()[0])
        a = os.path.join(d, "aircraft-A")
        # A's log one record shorter: its last record, envelope and chain line gone
        with open(os.path.join(a, "chain.txt")) as f:
            chain = f.read().splitlines(True)
        n = len(chain)
        with open(os.path.join(a, "chain.txt"), "w") as f:
            f.writelines(chain[:-1])
        for x in os.listdir(os.path.join(a, "records")):
            if x.split(".")[0] == str(n):
                os.unlink(os.path.join(a, "records", x))
        st, r, _ = self.c.post("/api/handover/check", {"path": ["handover-1"]})
        self.assertEqual(st, 200, (r or {}).get("detail"))
        self.assertEqual(r["verdict"], "VALID", "the case needs a shortened log the tool still reads VALID")
        self.assertTrue(any("newest records may be missing" in x for x in r["does_not_show"]),
                        "a VALID hand-over with its newest record gone does not say records may be missing")


class FirstUse(Base):
    """From a fresh folder to a checked record and a checked hand-over, by the steps the page names:
    make your key; put the machine's record folder and its .pin in the records folder the page names;
    choose it and check it; then the same for a hand-over folder. Every answer is the console's own."""

    def page_words(self):
        st, _, body = self.c.request("GET", f"/app.js?t={self.c.token}", token=False)
        self.assertEqual(st, 200)
        return body.decode()

    def test_a_fresh_folder_reaches_a_checked_record_and_hand_over_by_following_the_page(self):
        js = self.page_words()
        st, s, _ = self.c.post("/api/state")
        self.assertEqual((st, s["start"], s["key"], s["last"]), (200, "new", None, None))
        self.assertEqual(s["connected"], {"machine": False, "job": False})  # steps 2 and 3 are planned
        # step 1
        st, k, _ = self.c.post("/api/key/new")
        self.assertEqual(st, 200, (k or {}).get("error"))
        self.assertEqual(self.c.post("/api/state")[1]["key"]["id"], k["key"]["id"])
        # step 4, empty: the page names the folder to put the record in, from the state's own answer
        self.assertEqual(s["records"], self.records)
        self.assertIn("{records}", js.split("s4none:", 1)[1].split("\n", 1)[0])
        st, ls, _ = self.c.post("/api/folders", {"path": []})
        self.assertEqual((st, ls["folders"]), (200, []))
        name = self.machine()  # the machine's export, put where the page said
        st, ls, _ = self.c.post("/api/folders", {"path": []})
        self.assertEqual(ls["folders"], [{"name": name[0], "kind": "record"}])
        st, r, _ = self.c.post("/api/record/check", {"path": name})
        self.assertEqual((st, r["verdict"], r["problems"], r["tool"]), (200, "VALID", [], "notebook.py verify"))
        self.assertTrue(r["shows"] and r["does_not_show"])
        # step 5
        ho = self.handover()
        st, ls, _ = self.c.post("/api/folders", {"path": []})
        self.assertIn({"name": ho[0], "kind": "handover"}, ls["folders"])
        st, h, _ = self.c.post("/api/handover/check", {"path": ho})
        self.assertEqual((st, h["verdict"], h["tool"]), (200, "VALID", "encounter.py check"))
        # the next start opens on this key and names the last check
        self.c.stop()
        self.c = Console(self.work)
        st, s2, _ = self.c.post("/api/state")
        self.assertEqual((s2["start"], s2["last"]), ("existing", {"what": "handover", "path": ho, "verdict": "VALID"}))
        # nothing on the page is a made-up record, job or machine
        for made_up in ("practice", "Practice", "練習", "Harbour Logistics", "Unload bay 3", "made-up"):
            self.assertNotIn(made_up, js)


def console_module():
    """console.py imported, for a test that must see which tools a check runs (none, for a refusal)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("console_under_test", CONSOLE)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Bounds(unittest.TestCase):
    def test_a_folder_of_too_many_records_is_refused_before_any_tool_runs(self):
        cm = console_module()
        tmp = tempfile.mkdtemp(prefix="console-v0-test-")
        self.addCleanup(shutil.rmtree, tmp, True)
        con = cm.Console(os.path.join(tmp, "work"), os.path.join(tmp, "records"), TET_CLI)
        ran = []
        con.run = lambda argv, *a, **k: (ran.append(argv), (1, "", "a tool ran"))[1]

        def log(path, n):
            os.makedirs(os.path.join(path, "records"))
            for i in range(1, n + 1):
                open(os.path.join(path, "records", f"{i}.json"), "w").close()
        rec = os.path.join(tmp, "records", "big")
        log(rec, cm.MAX_RECORDS + 1)
        open(rec + ".pin", "w").close()
        ho = os.path.join(tmp, "records", "bighand")
        log(os.path.join(ho, "aircraft-A"), cm.MAX_RECORDS // 2 + 1)
        log(os.path.join(ho, "aircraft-B"), cm.MAX_RECORDS // 2)
        os.makedirs(os.path.join(ho, "registry"))
        for n in ("A", "B"):
            open(os.path.join(ho, "registry", n + ".pin"), "w").close()
        for fn, name in ((con.check_record, "big"), (con.check_handover, "bighand")):
            t0 = time.time()
            with self.assertRaises(cm.Refused) as e:
                fn([name])
            self.assertEqual(e.exception.why, "too-many-records", name)
            self.assertIn(str(cm.MAX_RECORDS), e.exception.detail)  # the bound is named, not silent
            self.assertLess(time.time() - t0, 5)
        self.assertEqual(ran, [], "a tool ran on a folder over the record bound")
        # one record fewer is not refused by the bound: the tool runs
        os.unlink(os.path.join(rec, "records", f"{cm.MAX_RECORDS + 1}.json"))
        with self.assertRaises(cm.Refused) as e:
            con.check_record(["big"])
        self.assertEqual((e.exception.why, len(ran)), ("tool", 1))


class RecordShapes(Base):
    """Through console.py as a user starts it, with the real tools: the record bound and the shape of records/."""

    def test_a_records_folder_that_is_not_a_plain_folder_is_refused_before_any_tool_runs(self):
        rec = os.path.join(self.records, self.machine()[0])
        moved = os.path.join(self.tmp, "elsewhere")
        shutil.move(os.path.join(rec, "records"), moved)
        os.symlink(moved, os.path.join(rec, "records"))
        st, j, _ = self.c.post("/api/record/check", {"path": ["machine-1"]})
        self.assertEqual((st, (j or {}).get("error")), (409, "not-record"), "a record folder whose records/ is a link")
        os.unlink(os.path.join(rec, "records"))
        open(os.path.join(rec, "records"), "w").close()
        self.assertEqual(self.error_of(self.c.post("/api/record/check", {"path": ["machine-1"]})), (409, "not-record"),
                         "a record folder whose records/ is a plain file")
        ho = os.path.join(self.records, self.handover()[0])
        log = sorted(n for n in os.listdir(ho) if n.startswith("aircraft-"))[0]
        shutil.move(os.path.join(ho, log, "records"), os.path.join(self.tmp, "elsewhere-ho"))
        os.symlink(os.path.join(self.tmp, "elsewhere-ho"), os.path.join(ho, log, "records"))
        self.assertEqual(self.error_of(self.c.post("/api/handover/check", {"path": ["handover-1"]})), (409, "not-record"),
                         "a hand-over log whose records/ is a link")

    def test_a_record_folder_over_the_bound_is_refused_by_the_running_console(self):
        bound = console_module().MAX_RECORDS
        recs = os.path.join(self.records, self.machine()[0], "records")
        have = [n for n in os.listdir(recs) if re.fullmatch(r"[0-9]+\.json", n)]
        for i in range(len(have) + 1, bound + 2):
            shutil.copyfile(os.path.join(recs, "1.json"), os.path.join(recs, f"{i}.json"))
        self.assertEqual(len([n for n in os.listdir(recs) if re.fullmatch(r"[0-9]+\.json", n)]), bound + 1)
        t0 = time.time()
        st, j, _ = self.c.post("/api/record/check", {"path": ["machine-1"]})
        self.assertEqual((st, (j or {}).get("error")), (409, "too-many-records"))
        self.assertIn(str(bound), j["detail"])
        self.assertLess(time.time() - t0, 5, "the refusal came after a tool ran")


class ToolOutput(unittest.TestCase):
    def test_an_answer_without_its_verdict_line_is_a_tool_failure_even_with_lines_that_read_as_reasons(self):
        # the real tool's stop without a verdict is ToolAnswers.test_a_tool_that_stops_without_a_verdict_is_not_read_as_invalid;
        # this one holds the verdict-line check alone, with output a reason parser would accept
        cm = console_module()
        tmp = tempfile.mkdtemp(prefix="console-v0-test-")
        self.addCleanup(shutil.rmtree, tmp, True)
        os.makedirs(os.path.join(tmp, "records", "m", "records"))
        open(os.path.join(tmp, "records", "m.pin"), "w").close()
        con = cm.Console(os.path.join(tmp, "work"), os.path.join(tmp, "records"), TET_CLI)
        con.run = lambda argv, *a, **k: (1, "checking 3 records\n  record 2: signature does not verify\n", "Traceback: stopped")
        with self.assertRaises(cm.Refused) as e:
            con.check_record(["m"])
        self.assertEqual(e.exception.why, "tool")


class PageMessages(unittest.TestCase):
    def test_every_check_refusal_has_its_own_message_in_english_and_japanese(self):
        need = {"timeout", "not-record", "too-many-records", "tool", "unreadable", "path"}
        tables = re.findall(r"^ (s4f|s5f|rf):(\{.*?\}),$", open(os.path.join(HERE, "app.js"), encoding="utf-8").read(), re.M)
        self.assertEqual(sorted(t for t, _ in tables), ["rf", "rf", "s4f", "s4f", "s5f", "s5f"])  # en and ja
        for name, body in tables:
            missing = need - set(json.loads(body))
            self.assertEqual(missing, set(), f"{name}: no message for {sorted(missing)}")


class NotConnected(Base):
    def test_the_buttons_of_steps_not_connected_change_nothing(self):
        before = snapshot(self.work)
        for path, body in (("/api/machine/add", {"code": "K7Q4M2"}), ("/api/job/send", {"job": 0, "with": 1}),
                           ("/api/machine/add", {}), ("/api/job/send", {})):
            self.assertEqual(self.error_of(self.c.post(path, body)), (409, "not-connected"), path)
        self.assertEqual(snapshot(self.work), before)


if __name__ == "__main__":
    if not os.path.exists(TET_CLI):
        sys.exit("tet-cli not found: set TET_CLI")
    unittest.main(verbosity=2)
