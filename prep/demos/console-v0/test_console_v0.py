#!/usr/bin/env python3
"""The console v0 answers only its own page, never shows a key, and reports the tools' own verdicts.

Each test starts console.py as a user does (python3 console.py --work <empty> --port 0), against the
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
  - an unreadable folder gets an answer (409 "unreadable"), not a dropped request (skipped when run
    as a user who can read a mode-000 folder, such as root); the folder list is cut after it is
    filtered, and says how many there were; a start removes the temp folders a killed practice step
    left in <work>/.console-temp, and no folder of the user's, whatever its name.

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
TET_CLI = os.path.abspath(os.environ.get("TET_CLI") or os.path.join(ROOT, "target", "release", "tet-cli"))


class Console:
    """console.py started as a user starts it; .out collects every line it prints."""

    def __init__(self, work):
        self.work = work
        env = {k: v for k, v in os.environ.items() if k != "TET_MNEMONIC"}
        env.update(TET_CLI=TET_CLI, PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1")
        self.p = subprocess.Popen([sys.executable, CONSOLE, "--work", work, "--port", "0"], stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, env=env)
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
        self.assertEqual(j2["key"]["id"], j["key"]["id"])
        self.assertEqual(self.error_of(self.c.post("/api/key/new")), (409, "exists"))
        self.assertEqual(snapshot(self.work)["my.key"], first)
        st, j3, _ = self.c.post("/api/key/use")
        self.assertEqual((st, j3["key"]["id"]), (200, j["key"]["id"]))

    def test_two_requests_at_once_make_one_key(self):
        with concurrent.futures.ThreadPoolExecutor(3) as ex:
            res = list(ex.map(lambda _: self.error_of(self.c.post("/api/key/new")), range(3)))
        self.assertEqual(sorted(res, key=str), sorted([(200, None), (409, "exists"), (409, "exists")], key=str))
        self.assertEqual(sorted(n for n in os.listdir(self.work) if n.startswith("my.")), ["my.key", "my.keyid"])

    def test_no_output_holds_the_phrase_over_every_route(self):
        c = self.c
        self.assertEqual(c.post("/api/key/new")[0], 200)
        words = phrase_in(os.path.join(self.work, "my.key"))
        steps = [("POST", "/api/state", {}), ("POST", "/api/key/use", {}), ("POST", "/api/key/new", {}),
                 ("POST", "/api/folders", {"path": []}), ("POST", "/api/practice/record", {}),
                 ("POST", "/api/record/check", {"path": ["practice-machine"]}), ("POST", "/api/practice/handover", {}),
                 ("POST", "/api/handover/check", {"path": ["practice-handover"]}), ("POST", "/api/machine/add", {"code": "K7Q4M2"}),
                 ("POST", "/api/job/send", {"job": 0}), ("POST", "/api/folders", {"path": ["practice-machine"]})]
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
        self.assertEqual([p for p in snapshot(rec) if p.endswith("device.key")], [], "a practice folder kept a machine's key")


class Record(Base):
    def verify_first_reason(self, d):
        r = subprocess.run([sys.executable, NOTEBOOK, "--tet-cli", TET_CLI, "verify", "--dir", d, "--pin", d + ".pin"],
                           capture_output=True, text=True)
        lines = r.stdout.splitlines()
        self.assertEqual((r.returncode, lines[0]), (1, "INVALID"))
        return lines[1].strip()

    def test_a_tampered_record_reads_invalid_with_the_tools_own_reason(self):
        st, j, _ = self.c.post("/api/practice/record")
        self.assertEqual(st, 200, (j or {}).get("detail"))
        name = j["path"][0]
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
        st, j, _ = self.c.post("/api/practice/handover")
        self.assertEqual(st, 200, (j or {}).get("detail"))
        name = j["path"][0]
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
