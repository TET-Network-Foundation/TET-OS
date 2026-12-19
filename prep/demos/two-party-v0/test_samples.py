#!/usr/bin/env python3
"""Tests for samples.py, through the real notebook.py and tet-cli; nothing mocked.

One sample set is made per run. Each broken sample must be refused for the reason it is named for and
no other: every test asserts the exact problem list, written here from the sample's own files, not
read from its WHAT.txt. Keys, hashes and permit ids are new in every run, so no test compares them with
a fixed value.

    TET_CLI=/path/to/tet-cli python3 -m unittest prep/demos/two-party-v0/test_samples.py
"""

import getpass
import json
import os
import re
import socket
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import samples  # noqa: E402
import twoparty as tp  # noqa: E402
sys.path.insert(0, os.path.join(HERE, "countersign"))
import jobrecord as jr  # noqa: E402

nb = tp.nb
SAMPLES = os.path.join(HERE, "samples.py")
FAULTY = os.path.join(HERE, "faulty_tet_cli.sh")  # the real tet-cli, failing at one chosen call
# tet-cli agent verify's own words (the first FAIL line), typed out here, not taken from samples.py.
ED_REFUSAL = "ed25519 signature verification failed: Ed25519Failed"
ML_REFUSAL = "ml-dsa-44 signature verification failed: invalid ml-dsa signature"
HONEST = ("honest-1", "honest-2-permit", "honest-3")
BROKEN = ("broken-a-ed25519-half", "broken-b-ml-dsa-half", "broken-c-summary-changed",
          "broken-d-permit-used-twice", "broken-e-number-skipped", "broken-f-one-key-both-parties")
# The only files a sample folder may hold. An export holds only the log's own files.
TOP = {"record.bin", "sig-a.json", "sig-b.json", "pin-1.txt", "pin-2.txt", "chain.json", "WHAT.txt"}
IN_EXPORT = re.compile(r"chain\.json|chain\.txt|records/[1-9][0-9]*\.json(\.sig\.json)?|permits/[0-9a-f]{32}\.json(\.sig\.json)?")
# A line that is a 12- to 24-word phrase of short lowercase words, as device.key holds.
PHRASE = re.compile(rb"(?m)^\s*[a-z]{3,8}( [a-z]{3,8}){11,23}\s*$")
# The one time a sample set may carry: the Unix epoch, typed out here, not taken from samples.py.
SAMPLE_TIME = "1970-01-01T00:00:00Z"
# A date with a year after 1970 written as digits, as a clock time is.
DATE = re.compile(rb"(?<![0-9])(197[1-9]|19[89][0-9]|2[0-9]{3})-[01][0-9]-[0-3][0-9]")
# The bytes that continue a name in lowercased text: letters, digits and '+', the base64 alphabet less
# '/' and '='. A folder is in a file as a path only where no such byte stands right before its first
# slash (a run of slashes counts as one) and none right after it.
NAME_BYTE = frozenset(b"abcdefghijklmnopqrstuvwxyz0123456789+")


def holds_path(folder, low):
    """True when the lowercased bytes `low` hold the folder `folder` (lowercased, starting with '/') as a
    path: itself, or followed by '/', a quote, a space, the end or any byte not in NAME_BYTE. Inside
    base64 a chance '/tmp' has a letter, digit or '+' on one side unless the base64 string itself begins
    with it and a '/' or '=' follows: about 1 in 10^8 per string, against 1 in 2 million per byte before."""
    i = low.find(folder)
    while i != -1:
        j = i
        while j > 0 and low[j - 1] == 0x2F:
            j -= 1
        end = i + len(folder)
        if (j == 0 or low[j - 1] not in NAME_BYTE) and (end == len(low) or low[end] not in NAME_BYTE):
            return True
        i = low.find(folder, i + 1)
    return False


def run(*argv):
    r = subprocess.run([sys.executable, SAMPLES] + list(argv), capture_output=True, text=True)
    return r.returncode, r.stdout, r.stderr


class Samples(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.mkdtemp(prefix="two-party-samples-test-")
        cls.set = os.path.join(cls.t, "set")
        cls.made_from = time.time()
        rc, out, err = run("make", cls.set)
        cls.made_to = time.time()
        assert rc == 0, err

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.t)

    def folder(self, name):
        return os.path.join(self.set, name)

    def load(self, name):
        return samples.read_folder(self.folder(name))

    def checked(self, name):
        record, sigs, pins, cenv, exports = self.load(name)
        return tp.check(record, sigs, pins, cenv, exports)

    def what(self, name):
        with open(os.path.join(self.folder(name), "WHAT.txt"), encoding="utf-8") as f:
            return f.read().splitlines()

    def letter(self, name, i):
        """The party letter of the pin at pin-<i>.txt in this sample's record."""
        record, _, pins, _, _ = self.load(name)
        return tp.party_of(tp.decode(record), pins[i - 1])

    def assert_refused(self, name, problems, notes=()):
        """check() gives exactly these problems and notes; `check` prints the verdict and them and exits
        1; WHAT.txt names the same lines."""
        got = self.checked(name)
        self.assertEqual(got, (list(problems), list(notes)))
        rc, out, _ = run("check", self.folder(name))
        self.assertEqual(rc, 1 if problems else 0)
        lines = out.splitlines()
        # v0.3: two lines before the verdict say where the pins and the chain came from (here, the folder).
        self.assertTrue(lines[0].startswith("FROM: the pins and the chain id came from this folder"), lines[0])
        self.assertTrue(lines[1].startswith("CHAIN: tet-two-party-samples, genesis "), lines[1])
        shown = lines[2:lines.index("Shows:")]
        verdict = [ln for ln in shown if not ln.startswith("  ")]
        self.assertEqual(shown[len(verdict):], ["  " + x for x in list(problems) + list(notes)])
        self.assertEqual(self.what(name)[1:], shown)
        return verdict

    # ── the set ──

    def test_the_set_holds_exactly_the_nine_samples(self):
        self.assertEqual(sorted(os.listdir(self.set)), sorted(HONEST + BROKEN))

    def test_check_all_matches_every_folder(self):
        rc, out, _ = run("check-all", self.set)
        self.assertEqual(rc, 0, out)
        lines = out.splitlines()
        self.assertEqual(len(lines), 9)
        self.assertTrue(all(ln.endswith("; MATCH") for ln in lines), out)

    def test_check_all_says_differs_when_a_verdict_is_not_the_expected_one(self):
        d = os.path.join(self.t, "edited")
        shutil.copytree(self.set, d)
        what = os.path.join(d, "honest-1", "WHAT.txt")
        with open(what, encoding="utf-8") as f:
            text = f.read()
        with open(what, "w", encoding="utf-8") as f:
            f.write(text.replace("SIGNATURES: valid", "SIGNATURES: invalid"))
        rc, out, _ = run("check-all", d)
        self.assertEqual(rc, 1)
        self.assertIn("honest-1: expected SIGNATURES: invalid / LOGS: as promised; got SIGNATURES: valid / LOGS: as promised; DIFFERS", out)
        self.assertEqual(sum(ln.endswith("; DIFFERS") for ln in out.splitlines()), 1)

    def test_no_private_key_anywhere_in_the_set(self):
        seen = 0
        for root, dirs, files in os.walk(self.set):
            for n in files:
                path = os.path.join(root, n)
                rel = os.path.relpath(path, self.set).split(os.sep)
                inner = "/".join(rel[1:])
                if len(rel) == 2:
                    self.assertIn(inner, TOP)
                else:
                    self.assertIn(rel[1], samples.EXPORTS, inner)
                    self.assertRegex("/".join(rel[2:]), IN_EXPORT)
                with open(path, "rb") as f:
                    self.assertIsNone(PHRASE.search(f.read()), path)
                seen += 1
        self.assertGreater(seen, 100)

    def records(self):
        """(path, parsed JSON) of every notebook record in every export of the set."""
        out = []
        for root, _, files in os.walk(self.set):
            if os.path.basename(root) == "records":
                for n in files:
                    if re.fullmatch(r"[1-9][0-9]*\.json", n):
                        with open(os.path.join(root, n), encoding="utf-8") as f:
                            out.append((os.path.join(root, n), json.load(f)))
        return out

    def test_every_record_carries_the_sample_time_and_not_the_clock_at_make_time(self):
        records = self.records()
        self.assertGreater(len(records), 50)
        made = (time.strftime("%Y-%m-%dT%H:%M", time.gmtime(t)) for t in (self.made_from, self.made_to))
        made = set(made)
        for path, r in records:
            self.assertEqual(r["clock_utc"], SAMPLE_TIME, path)
            self.assertNotIn(r["clock_utc"][:16], made, path)

    def test_nothing_of_the_machine_that_made_it_is_in_the_set(self):
        """No user name, home path, host name, temporary folder or date after 1970 in any file; no number
        within two days of make time (in seconds or milliseconds) in any JSON; every file and folder
        carries the sample time as its modification time."""
        marks = {getpass.getuser(), os.path.expanduser("~"), socket.gethostname(),
                 socket.gethostname().split(".")[0], os.path.realpath(tempfile.gettempdir()), tempfile.gettempdir()}
        marks = {m.lower().encode() for m in marks if len(m) >= 3}
        # Folders (the home and temporary folder) are looked for as paths, everything else as plain bytes.
        folders = {m for m in marks if m.startswith(b"/")}
        near = (self.made_from - 2 * 86400, self.made_to + 2 * 86400)

        def numbers(v):
            if isinstance(v, bool):
                return
            if isinstance(v, (int, float)):
                yield v
            elif isinstance(v, dict):
                for x in v.values():
                    yield from numbers(x)
            elif isinstance(v, list):
                for x in v:
                    yield from numbers(x)

        seen = 0
        for root, dirs, files in os.walk(self.set):
            for n in dirs + files:
                path = os.path.join(root, n)
                self.assertEqual(os.lstat(path).st_mtime, 0, path)
            for n in files:
                path = os.path.join(root, n)
                with open(path, "rb") as f:
                    b = f.read()
                low = b.lower()
                for m in marks - folders:
                    self.assertNotIn(m, low, path)
                for m in folders:
                    self.assertFalse(holds_path(m, low), (path, m))
                self.assertIsNone(DATE.search(b), path)
                if n.endswith(".json"):
                    for x in numbers(json.loads(b)):
                        self.assertFalse(near[0] <= x <= near[1] or near[0] <= x / 1000 <= near[1], (path, x))
                seen += 1
        self.assertEqual(os.lstat(self.set).st_mtime, 0)
        self.assertGreater(seen, 100)

    # ── honest ──

    def test_honest_samples_have_no_problem(self):
        for name in HONEST:
            with self.subTest(name):
                self.assertEqual(self.assert_refused(name, []), ["SIGNATURES: valid", "LOGS: as promised"])

    def test_honest_2_cites_a_permit_held_by_the_side_at_pin_1(self):
        rec = tp.decode(self.load("honest-2-permit")[0])
        self.assertEqual(rec["permit.party"], self.letter("honest-2-permit", 1))
        self.assertRegex(rec["permit.id"], r"^[0-9a-f]{32}$")
        for name in ("honest-1", "honest-3"):
            self.assertEqual(tp.decode(self.load(name)[0])["permit.id"], "")

    # ── broken, one reason each ──

    def one_half_swapped(self, name, prefix):
        """The sample's signatures are honest-3's except one half of the side at pin-1.txt, which is a
        different, validly made half by the same key."""
        record, sigs, _, _, _ = self.load(name)
        h3_record, h3_sigs, _, _, _ = self.load("honest-3")
        self.assertEqual(record, h3_record)
        p = self.letter(name, 1)
        q = "b" if p == "a" else "a"
        self.assertEqual(sigs[q], h3_sigs[q])
        env, h3 = json.loads(sigs[p]), json.loads(h3_sigs[p])
        for s, t in zip(env["signatures"], h3["signatures"]):
            self.assertEqual(s["keyid"], t["keyid"])
            if s["keyid"].startswith(prefix):
                self.assertNotEqual(s["sig"], t["sig"])
            else:
                self.assertEqual(s["sig"], t["sig"])
        return p

    def test_a_ed25519_half_of_another_record_is_refused_for_that_half(self):
        p = self.one_half_swapped("broken-a-ed25519-half", nb.ED)
        self.assertEqual(self.assert_refused("broken-a-ed25519-half", [f"{p}: signature: {ED_REFUSAL}"]),
                         ["SIGNATURES: invalid", "LOGS: not judged, the signatures are not valid; no conflict in the exports of a, b"])

    def test_b_ml_dsa_half_of_another_record_is_refused_for_that_half(self):
        p = self.one_half_swapped("broken-b-ml-dsa-half", nb.ML)
        self.assertEqual(self.assert_refused("broken-b-ml-dsa-half", [f"{p}: signature: {ML_REFUSAL}"]),
                         ["SIGNATURES: invalid", "LOGS: not judged, the signatures are not valid; no conflict in the exports of a, b"])

    def test_c_summary_changed_after_signing_is_refused_by_both_signatures(self):
        record, sigs, _, _, exports = self.load("broken-c-summary-changed")
        h3_record, h3_sigs, _, _, _ = self.load("honest-3")
        rec, h3 = tp.decode(record), tp.decode(h3_record)
        self.assertNotEqual(rec["summary"], h3["summary"])
        self.assertEqual({k: v for k, v in rec.items() if k != "summary"}, {k: v for k, v in h3.items() if k != "summary"})
        self.assertEqual(sigs, h3_sigs)
        self.assertEqual(exports, {})
        a, b = self.letter("broken-c-summary-changed", 1), self.letter("broken-c-summary-changed", 2)
        why = f"signature: record is not the {len(h3_record)} bytes this envelope signed"
        self.assertEqual(self.assert_refused("broken-c-summary-changed", [f"{a}: {why}", f"{b}: {why}"],
                                             [f"{p}: no export, so nothing here shows that {p} kept this record" for p in (a, b)]),
                         ["SIGNATURES: invalid", "LOGS: not judged, the signatures are not valid; no export for a, b"])

    def test_d_second_use_of_a_permit_is_a_log_conflict_at_the_permit_holder(self):
        name = "broken-d-permit-used-twice"
        rec = tp.decode(self.load(name)[0])
        first = tp.decode(self.load("honest-2-permit")[0])
        p = self.letter(name, 1)
        self.assertEqual((rec["permit.party"], rec["permit.id"]), (p, first["permit.id"]))
        self.assertEqual(self.assert_refused(name, [
            f"{p}: log: record {rec[p + '.seq']}: permit: {rec['permit.id']} was already used by record {first[p + '.seq']}"]),
            ["SIGNATURES: valid", f"LOGS: conflict at {p} (cause not shown)"])

    def test_e_record_number_past_the_next_one_is_a_log_conflict_at_that_side(self):
        name = "broken-e-number-skipped"
        record, _, _, _, exports = self.load(name)
        rec = tp.decode(record)
        p = self.letter(name, 1)
        last = len(nb.chain_lines(exports[0]))
        self.assertEqual(int(rec[p + ".seq"]), last + 1)
        with open(os.path.join(exports[0], "records", f"{last}.json"), "rb") as f:
            self.assertEqual(json.loads(f.read())["reading"]["value"], f"two-party {tp.sha(record)}")
        self.assertEqual(self.assert_refused(name, [f"{p}: log ends at record {last}, before record {last + 1}"]),
                         ["SIGNATURES: valid", f"LOGS: conflict at {p} (cause not shown)"])

    def test_f_one_key_for_both_parties_is_refused_as_a_record(self):
        name = "broken-f-one-key-both-parties"
        record, sigs, pins, _, _ = self.load(name)
        fields = tp.decode_netstrings(record)
        self.assertEqual(fields[1:5], fields[5:9])
        self.assertEqual(pins[0], pins[1])
        # v0.3: both envelopes verify over these bytes; it is the record that is refused, not a signature.
        self.assertEqual(self.assert_refused(name, ["record: parties are not two keys in key-id order"]),
                         ["SIGNATURES: valid", "LOGS: not checked: the record is not a v0 record", "RECORD: not a v0 record"])

    def check_with_faulty_cli(self, name, at, how):
        """samples.py check <name> with tet-cli failing `how` at call `at`: (result, calls made)."""
        sd = tempfile.mkdtemp(dir=self.t)
        env = dict(os.environ, TET_CLI=FAULTY, REAL_TET_CLI=os.path.abspath(tp.cli()), STUB_DIR=sd,
                   DIE_AT=str(at), DIE_HOW=how)
        r = subprocess.run([sys.executable, SAMPLES, "check", self.folder(name)], capture_output=True, text=True, env=env)
        with open(os.path.join(sd, "n")) as f:
            return r, int(f.read())

    def test_a_tet_cli_that_fails_at_any_call_gives_exit_2_and_no_verdict(self):
        r, calls = self.check_with_faulty_cli("honest-1", 0, "none")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertGreater(calls, 2, "both signatures and the exports' entries are verified")
        for how in ("signal", "panic", "silent1", "zero"):
            for at in range(1, calls + 1):
                with self.subTest(how=how, at=at):
                    r, _ = self.check_with_faulty_cli("honest-1", at, how)
                    self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                    self.assertNotIn("SIGNATURES:", r.stdout)
                    self.assertNotIn("LOGS:", r.stdout)

    def test_a_tet_cli_that_says_nothing_and_exits_0_does_not_pass_a_broken_half(self):
        r, _ = self.check_with_faulty_cli("broken-a-ed25519-half", "every", "zero")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertNotIn("SIGNATURES:", r.stdout)

    def test_a_tet_cli_that_cannot_be_started_gives_exit_2_and_no_verdict(self):
        d = tempfile.mkdtemp(dir=self.t)
        link = os.path.join(d, "tet-cli")
        os.symlink(FAULTY, link)
        with open(os.path.join(d, "real"), "w") as f:  # the real tet-cli, behind a script that removes the link
            f.write(f'#!/bin/sh\nrm -f "{link}"\nexec "{os.path.abspath(tp.cli())}" "$@"\n')
        os.chmod(os.path.join(d, "real"), 0o755)
        for how, env in (("missing", dict(os.environ, TET_CLI=os.path.join(d, "missing", "tet-cli"))),
                         ("gone before the second call", dict(os.environ, TET_CLI=link, REAL_TET_CLI=os.path.join(d, "real"),
                                                              STUB_DIR=d, DIE_AT="0", DIE_HOW="none"))):
            with self.subTest(how=how):
                r = subprocess.run([sys.executable, SAMPLES, "check", self.folder("honest-1")], capture_output=True,
                                   text=True, env=env)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertNotIn("SIGNATURES:", r.stdout)
                self.assertIn("cannot check: tet-cli not found", r.stderr)

    def test_make_refuses_an_existing_folder(self):
        rc, out, _ = run("make", self.set)
        self.assertEqual((rc, out.strip()), (2, f"{self.set} exists; make writes a new folder"))


    # ── where the pins came from: the place test is twoparty.given_inside, the one the job record uses ──

    def given_through_the_folder(self, shape):
        """(folder, pin-1 path): a copy of honest-1, its pins and chain copied to a folder kept outside it,
        and a --pin-1 path that runs through the folder by `shape`. Every other input is the honest one,
        so only the place test can refuse it."""
        t = tempfile.mkdtemp(dir=self.t)
        f, out = os.path.join(t, "folder"), os.path.join(t, "kept")
        shutil.copytree(self.folder("honest-1"), f)
        os.makedirs(out)
        for n in ("pin-1.txt", "pin-2.txt", "chain.json"):
            shutil.copyfile(os.path.join(f, n), os.path.join(out, n))
        if shape == "absolute symlink":
            os.symlink(out, os.path.join(f, "door"))
            return f, out, os.path.join(f, "door", "pin-1.txt")
        if shape == "relative symlink":
            os.symlink(os.path.join("..", "kept"), os.path.join(f, "door"))
            return f, out, os.path.join(f, "door", "pin-1.txt")
        if shape == "plain copy kept outside":
            return f, out, os.path.join(out, "pin-1.txt")
        if shape == "folder past the walk's bound":
            os.makedirs(os.path.join(f, "extra"))
            for i in range(tp.MAX_FOLDER_NAMES):
                open(os.path.join(f, "extra", str(i)), "w").close()
            return f, out, os.path.join(out, "pin-1.txt")
        os.makedirs(os.path.join(f, "sub"))  # a hard link whose other name is in a subfolder
        os.link(os.path.join(out, "pin-1.txt"), os.path.join(f, "sub", "x"))
        if shape == "hard link in a subfolder the walk cannot list":
            os.chmod(os.path.join(f, "sub"), 0)
            self.addCleanup(os.chmod, os.path.join(f, "sub"), 0o700)
            if os.access(os.path.join(f, "sub"), os.R_OK):
                self.skipTest("running as a user who can read a mode-000 folder")
        return f, out, os.path.join(out, "pin-1.txt")

    def check_given_through_the_folder(self, shape):
        f, out, pin1 = self.given_through_the_folder(shape)
        rc, text, _ = run("check", f, "--pin-1", pin1, "--pin-2", os.path.join(out, "pin-2.txt"),
                          "--chain", os.path.join(out, "chain.json"))
        lines = text.splitlines()
        self.assertEqual((rc, lines[0]), (1, "FROM: pin-1 came from this folder, so for it the folder vouches for "
                                             "itself; pin-2, the chain id came from outside it"), text)
        self.assertEqual(lines[2:5], ["SIGNATURES: not checked", "LOGS: not checked: an input could not be read",
                                      "  --pin-1: the file given is in the folder being checked; give one kept outside it"], text)

    def test_a_pin_through_an_absolute_symlink_the_folder_holds_is_from_the_folder(self):
        self.check_given_through_the_folder("absolute symlink")

    def test_a_pin_through_a_relative_symlink_the_folder_holds_is_from_the_folder(self):
        self.check_given_through_the_folder("relative symlink")

    def test_a_pin_hard_linked_into_a_subfolder_of_the_folder_is_from_the_folder(self):
        self.check_given_through_the_folder("hard link in a subfolder")

    def test_the_same_pins_kept_outside_are_from_outside(self):
        f, out, _ = self.given_through_the_folder("absolute symlink")
        rc, text, _ = run("check", f, "--pin-1", os.path.join(out, "pin-1.txt"), "--pin-2", os.path.join(out, "pin-2.txt"),
                          "--chain", os.path.join(out, "chain.json"))
        self.assertEqual((rc, text.splitlines()[0]), (0, samples.FROM_OUTSIDE), text)

    # ── one place test, twoparty.given_inside: samples.py and the job record check answer alike ──

    def both_answers(self, shape):
        """(samples.py's lines 0 and 4, the job record check's text) for a --pin-1 / --pin-operator path
        given by `shape`; every other file given is a plain copy kept outside the folder."""
        f, out, pin1 = self.given_through_the_folder(shape)
        rc, text, _ = run("check", f, "--pin-1", pin1, "--pin-2", os.path.join(out, "pin-2.txt"),
                          "--chain", os.path.join(out, "chain.json"))
        lines = text.splitlines()
        jrc, jtext = jr.check(f, pin1, os.path.join(out, "pin-2.txt"), os.path.join(out, "chain.json"))
        return (rc, lines[0], lines[4] if len(lines) > 4 else None), (jrc, jtext)

    def assertBothInside(self, shape):
        (rc, first, why), j = self.both_answers(shape)
        self.assertEqual((rc, first, why), (1, "FROM: pin-1 came from this folder, so for it the folder vouches for "
                                               "itself; pin-2, the chain id came from outside it",
                                            "  --pin-1: the file given is in the folder being checked; give one kept outside it"))
        self.assertEqual(j, (1, "NOT CHECKED: --pin-operator: is inside the folder being checked; give a copy kept outside it\n"))

    def test_both_tools_call_a_pin_through_an_absolute_symlink_inside(self):
        self.assertBothInside("absolute symlink")

    def test_both_tools_call_a_pin_through_a_relative_symlink_inside(self):
        self.assertBothInside("relative symlink")

    def test_both_tools_call_a_pin_hard_linked_into_a_subfolder_inside(self):
        self.assertBothInside("hard link in a subfolder")

    def test_both_tools_refuse_a_pin_hard_linked_into_a_subfolder_the_walk_cannot_list_in_one_sentence(self):
        (rc, first, why), j = self.both_answers("hard link in a subfolder the walk cannot list")
        sentence = "has 2 names (a hard link), so its other name may be inside the folder; give a plain copy kept outside it"
        self.assertEqual((rc, first, why), (1, "FROM: where pin-1 came from cannot be told, so nothing is checked",
                                            "  --pin-1: " + sentence))
        self.assertEqual(j, (1, "NOT CHECKED: --pin-operator: " + sentence + "\n"))

    def test_both_tools_refuse_a_folder_past_the_walks_bound_in_one_sentence(self):
        (rc, first, why), j = self.both_answers("folder past the walk's bound")
        sentence = f"the folder: holds more than {tp.MAX_FOLDER_NAMES} files and folders, the bound of this check"
        self.assertEqual((rc, first, why), (1, "FROM: where pin-1, pin-2, the chain id came from cannot be told, "
                                               "so nothing is checked", "  " + sentence))
        self.assertEqual(j, (1, "NOT CHECKED: " + sentence + "\n"))

    def test_both_tools_call_a_plain_copy_kept_outside_outside(self):
        (rc, first, why), (jrc, jtext) = self.both_answers("plain copy kept outside")
        self.assertEqual((rc, first), (0, samples.FROM_OUTSIDE))
        # past the place test, the job record check reads the folder and finds a sample, not a job record
        self.assertEqual((jrc, jtext), (1, "NOT CHECKED: record: is not a tet-demo/job-record/v0.4 record\n"))


class SideOrder(unittest.TestCase):
    """The side at pin-1.txt and export-1/ is a, and it is the side d and e change, in every run."""

    RUNS = 5

    def test_broken_d_and_e_name_side_a_in_five_fresh_sets(self):
        t = tempfile.mkdtemp(prefix="two-party-samples-order-")
        try:
            got = []
            for i in range(self.RUNS):
                out = os.path.join(t, f"set-{i}")
                rc, _, err = run("make", out)
                self.assertEqual(rc, 0, err)
                for name in ("broken-d-permit-used-twice", "broken-e-number-skipped"):
                    record, _, pins, _, _ = samples.read_folder(os.path.join(out, name))
                    with open(os.path.join(out, name, "WHAT.txt"), encoding="utf-8") as f:
                        lines = f.read().splitlines()
                    got.append((tp.party_of(tp.decode(record), pins[0]), lines[2], lines[3][:5]))
            self.assertEqual(got, [("a", "LOGS: conflict at a (cause not shown)", "  a: ")] * (2 * self.RUNS))
        finally:
            shutil.rmtree(t)


if __name__ == "__main__":
    unittest.main()
