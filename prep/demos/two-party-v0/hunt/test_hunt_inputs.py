#!/usr/bin/env python3
"""What `samples.py check <folder>` and `samples.py check-all <dir>` do with handed-over files that are
missing, of the wrong kind, of the wrong JSON type, too large, FIFOs or symlinks.

Each test asserts the behaviour a checker of files from someone else should have: the one problem line
it is named for and exit 1, never a traceback, never a hang, never a file from outside the folder
printed. Every other file of the fixture is honest, so that every earlier check passes.

Fixtures are built here, in temporary folders, with the real notebook.py and tet-cli; nothing mocked.

    TET_CLI=/path/to/tet-cli python3 -m unittest prep/demos/two-party-v0/hunt/test_hunt_inputs.py
"""

import json
import os
import socket
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
DEMO = os.path.dirname(HERE)
sys.path.insert(0, DEMO)
import samples  # noqa: E402
import sample_clock  # noqa: E402
import twoparty as tp  # noqa: E402
from cli_count import MOST_RUNS, counting_cli  # noqa: E402

nb = tp.nb
SAMPLES = os.path.join(DEMO, "samples.py")
# A check still running after this long counts as a hang (a FIFO opened, a loop without end). It is not
# the bound on a check: that is the number of tet-cli runs, counted (cli_count.py), because a time depends
# on the load of the machine the test runs on.
HANG_S = 120


def run(*argv, python=None, timeout=HANG_S, cli=None, flags=("-I",), env_extra=None):
    """(exit code, stdout, stderr, seconds); exit code None when it was stopped at `timeout`. With `cli`
    (a cli_count.Counter), tet-cli is run through it and every run is counted."""
    t0 = time.time()
    env = dict(os.environ)
    env.update(env_extra or {})
    if cli is not None:
        env["TET_CLI"] = cli.path
    try:
        r = subprocess.run([python or sys.executable] + list(flags) + [SAMPLES] + list(argv), capture_output=True,
                           text=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return None, "", "", time.time() - t0
    return r.returncode, r.stdout, r.stderr, time.time() - t0


def hand_entry_with_reading(d, reading):
    """The key holder writes, with its own key, a notebook entry at its next number whose reading is
    `reading` (any JSON value): an export holder controls every byte of its own log."""
    chain = nb.chain_lines(d)
    seq = len(chain) + 1
    entry = {"v": 1, "kind": nb.KIND, "seq": seq, "prev": chain[-1] if chain else nb.ZERO,
             "reading": reading, "clock_utc": sample_clock.SAMPLE_CLOCK_UTC}
    body = nb.canonical(entry)
    path = os.path.join(d, "records", f"{seq}.json")
    with open(path, "xb") as f:
        f.write(body)
    nb.write_head(d, seq, tp.sha(body))
    nb.sign(tp.cli(), d, path, nb.PAYLOAD_TYPE)
    with open(os.path.join(d, "chain.txt"), "a") as f:
        f.write(tp.sha(body) + "\n")


class ChainTxtBound(unittest.TestCase):
    """chain.txt is the whole notebook's chain, one line per entry. The bound admits the operator kit's longest
    honest robot log (54 records), and the refusal past it says the bound in lines."""

    def export_with_lines(self, n):
        d = tempfile.mkdtemp(prefix="two-party-chain-txt-")
        self.addCleanup(shutil.rmtree, d)
        with open(os.path.join(d, "chain.json"), "w") as f:
            json.dump({"chain_id": "chain-txt-bound", "genesis_hash": "0x" + "ab" * 32}, f)
        with open(os.path.join(d, "chain.txt"), "w") as f:
            f.write("".join(f"{i:064x}\n" for i in range(n)))
        return d, tp.read_input(os.path.join(d, "chain.json"), "chain.json", "chain")

    def test_chain_txt_of_the_kits_longest_robot_log_and_at_the_bound_is_read(self):
        self.assertGreaterEqual(tp.MAX_CHAIN_LINES, 54)
        for n in (54, tp.MAX_CHAIN_LINES):
            d, cenv = self.export_with_lines(n)
            copy = tp.read_export(d, "export-1", cenv)
            self.addCleanup(copy.cleanup)
            with open(os.path.join(copy.name, "chain.txt"), "rb") as f:
                self.assertEqual(len(f.read().splitlines()), n)

    def test_chain_txt_one_line_past_the_bound_is_refused_naming_the_bound_in_lines(self):
        n = tp.MAX_CHAIN_LINES + 1
        d, cenv = self.export_with_lines(n)
        with self.assertRaises(tp.Refused) as e:
            tp.read_export(d, "export-1", cenv)
        self.assertEqual(str(e.exception), f"export-1/chain.txt: is {65 * n} bytes, more than {65 * tp.MAX_CHAIN_LINES} "
                                           f"({tp.MAX_CHAIN_LINES} lines of 64 hex), the bound of this check")


@unittest.skipUnless(os.path.isfile(tp.cli()) and os.access(tp.cli(), os.X_OK), "set TET_CLI to a tet-cli binary")
class HandedOverInputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.mkdtemp(prefix="two-party-inputs-test-")
        cls.set = os.path.join(cls.t, "set")
        os.makedirs(cls.set)
        m = samples.Maker(cls.set)
        try:
            A, B = m.A, m.B
            rec, sigs = m.signed(A, B, "inputs: box 1 handed over")
            tp.append(A, rec, sigs, tp.pin_of(B))
            tp.append(B, rec, sigs, tp.pin_of(A))
            m.write("honest", "honest: both sides signed and logged it", rec, sigs, (A, B),
                    (m.export(A), m.export(B)), samples.verdict_lines())
            # Both sign a record; B logs it through append(); A logs it with an entry whose reading is a
            # list, signed with A's own key.
            fA, fB = m.fork("list")
            rec, sigs = m.signed(fA, fB, "inputs: box 2 handed over")
            tp.append(fB, rec, sigs, tp.pin_of(fA))
            hand_entry_with_reading(fA, [f"two-party {tp.sha(rec)}", tp.UNIT])
            m.write("reading-list", "broken: the side at pin-1.txt logged it with a reading that is a list",
                    rec, sigs, (fA, fB), (m.export(fA), m.export(fB)), [])
        finally:
            m.close()
        cls.honest = os.path.join(cls.set, "honest")
        # Read directly, not through the check's door for chain.json, so a control that changes that door
        # still reaches the tests' assertions.
        with open(os.path.join(cls.honest, "record.bin"), "rb") as f:
            record = f.read()
        with open(os.path.join(cls.honest, "pin-1.txt"), "rb") as f:
            pin1 = tp.parse_pin(f.read(), "pin-1.txt")
        cls.p1 = tp.party_of(tp.decode(record), pin1)  # the party letter of pin-1.txt
        cls.list_seq = len(os.listdir(os.path.join(cls.set, "reading-list", "export-1", "records"))) // 2

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.t, ignore_errors=True)

    def copy(self, name):
        d = os.path.join(tempfile.mkdtemp(dir=self.t), name)
        shutil.copytree(self.honest, d, symlinks=True)
        return d

    def counter(self):
        return counting_cli(tempfile.mkdtemp(dir=self.t))

    def assertRefusedCleanly(self, folder, *more, problem=None, runs=None):
        """check ends with exit 1, no traceback, the FROM / CHAIN / SIGNATURES lines, at most MOST_RUNS
        tet-cli runs (exactly `runs` when given), and, when `problem` is given, exactly that one problem
        line."""
        cli = self.counter()
        rc, out, err, s = run("check", folder, *more, cli=cli)
        self.assertIsNotNone(rc, f"check did not finish in {HANG_S} s")
        if runs is None:
            self.assertLessEqual(cli.runs(), MOST_RUNS, f"check ran tet-cli {cli.runs()} times")
        else:
            self.assertEqual(cli.runs(), runs, f"check ran tet-cli {cli.runs()} times, not {runs}")
        self.assertNotIn("Traceback", err, err[-600:])
        self.assertEqual(rc, 1, out + err[-600:])
        lines = out.splitlines()
        self.assertTrue(lines[0].startswith("FROM: ") and lines[1].startswith("CHAIN: ")
                        and lines[2].startswith("SIGNATURES: "), out[:400] + err[-300:])
        if problem is not None:
            got = [ln[2:] for ln in lines[:lines.index("Shows:")] if ln.startswith("  ")]
            self.assertEqual(got, [problem], out[:800])
        return out

    def test_honest_fixture_is_valid(self):
        rc, out, err, _ = run("check", self.honest)
        self.assertEqual(rc, 0, out + err)

    # ── a file that is missing or not a regular file ─────────────────────────────────────────

    def test_missing_record_bin_is_a_problem_line_not_a_traceback(self):
        d = self.copy("no-record")
        os.remove(os.path.join(d, "record.bin"))
        self.assertRefusedCleanly(d, problem="record.bin: missing")

    def test_record_bin_that_is_a_folder_is_a_problem_line_not_a_traceback(self):
        d = self.copy("record-folder")
        os.remove(os.path.join(d, "record.bin"))
        os.mkdir(os.path.join(d, "record.bin"))
        self.assertRefusedCleanly(d, problem="record.bin: is a folder, not a file; not opened")

    def test_sig_json_that_is_a_folder_is_a_problem_line_not_a_traceback(self):
        d = self.copy("sig-folder")
        os.remove(os.path.join(d, "sig-a.json"))
        os.mkdir(os.path.join(d, "sig-a.json"))
        self.assertRefusedCleanly(d, problem="a: signature: sig-a.json: is a folder, not a file; not opened")

    def test_missing_pin_is_a_problem_line_not_a_traceback(self):
        d = self.copy("no-pin")
        os.remove(os.path.join(d, "pin-2.txt"))
        self.assertRefusedCleanly(d, problem="pin-2.txt: missing")

    def test_missing_chain_json_is_a_problem_line_not_a_traceback(self):
        d = self.copy("no-chain")
        os.remove(os.path.join(d, "chain.json"))
        self.assertRefusedCleanly(d, problem="chain.json: missing")

    def test_chain_json_with_a_number_for_chain_id_is_a_problem_line_not_a_traceback(self):
        d = self.copy("chain-number")
        with open(os.path.join(d, "chain.json"), "w") as f:
            f.write('{"chain_id": 1, "genesis_hash": "00"}')
        self.assertRefusedCleanly(d, problem='chain.json: "chain_id" is not 1 to 128 printable ASCII characters')

    # ── FIFOs: a check of handed-over files never waits for a writer ─────────────────────────

    def test_fifo_in_place_of_record_bin_does_not_hang(self):
        d = self.copy("fifo-record")
        os.remove(os.path.join(d, "record.bin"))
        os.mkfifo(os.path.join(d, "record.bin"))
        self.assertRefusedCleanly(d, problem="record.bin: is a FIFO, not a file; not opened")

    def test_fifo_in_place_of_sig_json_does_not_hang(self):
        d = self.copy("fifo-sig")
        os.remove(os.path.join(d, "sig-a.json"))
        os.mkfifo(os.path.join(d, "sig-a.json"))
        self.assertRefusedCleanly(d, problem="a: signature: sig-a.json: is a FIFO, not a file; not opened")

    def test_fifo_in_place_of_pin_does_not_hang(self):
        d = self.copy("fifo-pin")
        os.remove(os.path.join(d, "pin-1.txt"))
        os.mkfifo(os.path.join(d, "pin-1.txt"))
        self.assertRefusedCleanly(d, problem="pin-1.txt: is a FIFO, not a file; not opened")

    def test_symlink_in_place_of_record_bin_is_refused_by_name_and_not_followed(self):
        d = self.copy("link-record")
        target = os.path.join(os.path.dirname(d), "record-elsewhere.bin")
        shutil.move(os.path.join(d, "record.bin"), target)  # the honest record, one link away
        os.symlink(target, os.path.join(d, "record.bin"))
        self.assertRefusedCleanly(d, problem="record.bin: is a symlink, not a file; not opened")

    def test_symlink_in_place_of_a_pin_is_refused_by_name_and_not_followed(self):
        d = self.copy("link-pin")
        target = os.path.join(os.path.dirname(d), "pin-elsewhere.txt")
        shutil.move(os.path.join(d, "pin-1.txt"), target)
        os.symlink(target, os.path.join(d, "pin-1.txt"))
        self.assertRefusedCleanly(d, problem="pin-1.txt: is a symlink, not a file; not opened")

    def test_socket_in_place_of_a_pin_is_refused_by_name(self):
        d = tempfile.mkdtemp(prefix="s", dir="/tmp")  # a short path: a socket path is at most 104 bytes
        self.addCleanup(shutil.rmtree, d)
        d = os.path.join(d, "f")
        shutil.copytree(self.honest, d)
        os.remove(os.path.join(d, "pin-1.txt"))
        s = socket.socket(socket.AF_UNIX)
        self.addCleanup(s.close)
        s.bind(os.path.join(d, "pin-1.txt"))
        self.assertRefusedCleanly(d, problem="pin-1.txt: is a socket, not a file; not opened")

    # ── size: a record is a few KiB ──────────────────────────────────────────────────────────

    def test_record_bin_of_30_MiB_of_empty_netstrings_is_refused_by_its_size_before_any_tet_cli_run(self):
        d = self.copy("netstring-flood")
        with open(os.path.join(d, "record.bin"), "wb") as f:
            f.write(tp.netstring(tp.TAG) + b"0:," * (10 << 20))
        cli = self.counter()
        rc, out, err, s = run("check", d, cli=cli)
        self.assertEqual(rc, 1, out + err[-300:])
        self.assertEqual(cli.runs(), 0, f"a 30 MiB record.bin ran tet-cli {cli.runs()} times before it was refused")
        n = os.path.getsize(os.path.join(d, "record.bin"))
        self.assertIn(f"  record.bin: is {n} bytes, more than {tp.MAX_RECORD}, the bound of this check\n", out)

    # ── an export from someone else ──────────────────────────────────────────────────────────

    def test_export_envelope_whose_signatures_is_a_string_is_a_log_conflict_not_a_traceback(self):
        d = self.copy("export-sig-string")
        with open(os.path.join(d, "export-1", "records", "1.json.sig.json"), "w") as f:
            f.write('{"payload": "", "payloadType": "x", "signatures": "abc"}')
        out = self.assertRefusedCleanly(
            d, problem=f'{self.p1}: log: export-1/records/1.json.sig.json: "signatures" is not a list of signatures')
        self.assertIn("LOGS: conflict at", out)

    def test_export_envelope_whose_signatures_are_numbers_is_a_log_conflict_not_a_traceback(self):
        d = self.copy("export-sig-numbers")
        with open(os.path.join(d, "export-1", "records", "1.json.sig.json"), "w") as f:
            f.write('{"payload": "", "payloadType": "x", "signatures": [1, 2]}')
        out = self.assertRefusedCleanly(d, problem=(
            f'{self.p1}: log: export-1/records/1.json.sig.json: "signatures" holds an item that is not '
            '{"keyid": string, "sig": string}'))
        self.assertIn("LOGS: conflict at", out)

    def test_export_without_chain_json_is_a_log_conflict_not_a_traceback(self):
        d = self.copy("export-no-chain")
        os.remove(os.path.join(d, "export-1", "chain.json"))
        out = self.assertRefusedCleanly(d, problem=f"{self.p1}: log: export-1/chain.json: missing")
        self.assertIn("LOGS: conflict at", out)

    def test_export_entry_signed_by_its_own_key_with_a_reading_that_is_a_list_is_a_log_conflict(self):
        out = self.assertRefusedCleanly(os.path.join(self.set, "reading-list"),
                                        problem=f"{self.p1}: record {self.list_seq} is not this record")
        self.assertIn("SIGNATURES: valid", out)
        self.assertIn("LOGS: conflict at", out)

    def test_export_padded_past_the_name_bound_is_refused_by_its_name_count_before_its_entries_are_verified(self):
        d = self.copy("export-many")
        # A fixed count, not one taken from the bound, so a check without the bound cannot also move the padding.
        for i in range(100, 200):
            for suffix in (".json", ".json.sig.json"):
                with open(os.path.join(d, "export-1", "records", f"{i}{suffix}"), "w") as f:
                    f.write("{}")
        # The record's two signatures and one per entry of export-2; no entry of export-1 is verified.
        other = len([n for n in os.listdir(os.path.join(d, "export-2", "records")) if n.endswith(".sig.json")])
        out = self.assertRefusedCleanly(
            d, problem=f"{self.p1}: log: export-1/records: holds more than {tp.MAX_NAMES} names, the bound of this check",
            runs=2 + other)
        self.assertIn("LOGS: conflict at", out)
        self.assertGreater(200, tp.MAX_NAMES)  # the padding alone is past the bound

    def test_export_folder_that_cannot_be_listed_is_a_log_conflict_not_a_traceback(self):
        d = self.copy("export-unlistable")
        r = os.path.join(d, "export-1", "records")
        os.chmod(r, 0)
        self.addCleanup(os.chmod, r, 0o700)
        if os.access(r, os.R_OK):
            self.skipTest("running as a user who can read a mode-000 folder")
        self.assertRefusedCleanly(
            d, problem=f"{self.p1}: log: export-1/records: cannot be listed (Permission denied)")

    def big_integer_permit(self, name, digits):
        d = self.copy(name)
        with open(os.path.join(d, "export-1", "permits", "1" * 32 + ".json"), "w") as f:
            f.write('{"x": -' + "7" * digits + "}")
        return d

    def test_an_integer_of_4301_digits_in_an_export_file_gets_one_verdict_on_every_python(self):
        # Python 3.11 and later refuse to read an integer of more than 4300 digits, 3.9 reads it. The bound
        # refuses it on every Python, for one reason.
        self.assertEqual(tp.MAX_INT_DIGITS, 4300)
        for python in sorted({sys.executable, "/usr/bin/python3"}):
            if not os.access(python, os.X_OK):
                continue
            with self.subTest(python=python):
                d = self.big_integer_permit("export-big-number", tp.MAX_INT_DIGITS + 1)
                rc, out, err, _ = run("check", d, python=python)
                self.assertEqual(rc, 1, out + err[-600:])
                self.assertIn(f"  {self.p1}: log: export-1/permits/{'1' * 32}.json: is not JSON "
                              f"(an integer of more than {tp.MAX_INT_DIGITS} digits)\n", out)

    def test_an_integer_of_4300_digits_in_an_export_file_is_read(self):
        # At the bound: notebook.py verify reads it on every Python, so the check must too. The permit is
        # cited by nothing, so the folder checks as the honest one does.
        for python in sorted({sys.executable, "/usr/bin/python3"}):
            if not os.access(python, os.X_OK):
                continue
            with self.subTest(python=python):
                d = self.big_integer_permit("export-number-at-bound", tp.MAX_INT_DIGITS)
                rc, out, err, _ = run("check", d, python=python)
                self.assertEqual((rc, err), (0, ""), out)
                self.assertIn("LOGS: as promised", out)

    def test_a_genesis_hash_is_read_with_one_0x_taken_off_and_any_other_form_refused_naming_it(self):
        lower = "ab" * 32
        for g in (lower, "0x" + lower):
            with self.subTest(g=g):
                self.assertEqual(tp.parse_chain(('{"chain_id": "c", "genesis_hash": "%s"}' % g).encode(), "chain.json"),
                                 {"TET_CHAIN_ID": "c", "TET_GENESIS_HASH": "0x" + lower})
        tail = "; this check reads 64 lowercase hex digits, with or without one leading 0x"
        for g, form in (("0X" + lower, "starts with 0X, not 0x"), ("0x0x" + lower, "starts with 0x twice; one 0x is taken off, no more"),
                        ("0x0X" + lower, "starts with 0x twice; one 0x is taken off, no more"),
                        ("0x" + lower.upper(), "is written with capital letters"), (lower.upper(), "is written with capital letters"),
                        ("aB" * 32, "is written with capital letters"), (lower[:-2], "is 62 characters long, not 64"),
                        ("0x" + lower[:-2], "is 62 characters long after the 0x is taken off, not 64"),
                        (lower + "00", "is 66 characters long, not 64"), ("0x12", "is 2 characters long after the 0x is taken off, not 64"),
                        (" " + lower, "is 65 characters long, not 64"), ("x" + lower, "is 65 characters long, not 64"),
                        ("g" + lower[1:], "holds a character that is not a hex digit")):
            with self.subTest(g=g):
                # Any outcome but this refusal is a failure of the assertion, never an error.
                try:
                    tp.parse_chain(('{"chain_id": "c", "genesis_hash": "%s"}' % g).encode(), "chain.json")
                    got = "read"
                except tp.Refused as e:
                    got = str(e)
                self.assertEqual(got, f'chain.json: "genesis_hash" {form}{tail}')

    def rewrite_genesis(self, path, how):
        with open(path) as f:
            c = json.load(f)
        c["genesis_hash"] = how(c["genesis_hash"])
        with open(path, "w") as f:
            json.dump(c, f)

    def test_a_chain_json_in_capitals_is_refused_by_its_form_not_counted_a_log_conflict(self):
        # tet-cli verifies under capitals too, so an exact comparison with the exports would accuse both
        # honest parties. One form only: the folder's chain.json is refused, and nothing is verified.
        d = self.copy("genesis-capitals")
        self.rewrite_genesis(os.path.join(d, "chain.json"), lambda g: "0x" + g[2:].upper())
        out = self.assertRefusedCleanly(d, problem=(
            'chain.json: "genesis_hash" is written with capital letters; this check reads 64 lowercase hex '
            "digits, with or without one leading 0x"), runs=0)
        self.assertIn("SIGNATURES: not checked", out)
        self.assertNotIn("conflict", out)

    def test_an_export_chain_json_with_0x_twice_is_refused_naming_the_form(self):
        d = self.copy("genesis-0x-export")
        self.rewrite_genesis(os.path.join(d, "export-1", "chain.json"), lambda g: "0x" + g)
        out = self.assertRefusedCleanly(d, problem=(
            f'{self.p1}: log: export-1/chain.json: "genesis_hash" starts with 0x twice; one 0x is taken off, '
            "no more; this check reads 64 lowercase hex digits, with or without one leading 0x"))
        self.assertIn("SIGNATURES: valid\n", out)
        self.assertIn(f"LOGS: not checked at {self.p1}: the export's chain.json is not in the one form this check reads\n", out)

    def test_a_genesis_hash_with_or_without_0x_names_one_chain(self):
        # The samples are made on a chain written as tet-core writes it, 0x + hex. The same hash written
        # without 0x, in the folder's chain.json and in one export's, is the same chain: as promised.
        d = self.copy("genesis-bare")
        self.rewrite_genesis(os.path.join(d, "chain.json"), lambda g: g[2:])
        self.rewrite_genesis(os.path.join(d, "export-1", "chain.json"), lambda g: g[2:])
        rc, out, err, _ = run("check", d)
        self.assertEqual((rc, err), (0, ""), out)
        self.assertIn("SIGNATURES: valid\n", out)
        self.assertIn("LOGS: as promised", out)

    def test_a_record_made_on_a_chain_written_as_tet_core_writes_it_checks_valid(self):
        # tet-core writes a genesis hash 0x + 64 lowercase hex (genesis_hash_for) and notebook.py init keeps
        # it as given; the sample notebooks are made that way. Such a record must check as promised, and
        # so must the same folder checked under a --chain kept outside that is written without the 0x.
        with open(os.path.join(self.honest, "chain.json")) as f:
            g = json.load(f)["genesis_hash"]
        self.assertRegex(g, r"\A0x[0-9a-f]{64}\Z")
        outside = os.path.join(tempfile.mkdtemp(dir=self.t), "chain.json")
        with open(outside, "w") as f:
            json.dump({"chain_id": samples.CHAIN["TET_CHAIN_ID"], "genesis_hash": g[2:]}, f)
        for more in ((), ("--chain", outside)):
            with self.subTest(more=more):
                rc, out, err, _ = run("check", self.honest, *more)
                self.assertEqual((rc, err), (0, ""), out)
                self.assertIn("SIGNATURES: valid\n", out)
                self.assertIn("LOGS: as promised", out)

    def test_a_notebook_whose_genesis_hash_is_written_without_0x_is_not_signed_for(self):
        # notebook.py signs with its chain.json as written; without the 0x its entries would be bound to a
        # string tet-core does not derive. make() refuses it by name, before anything is signed.
        m = samples.Maker(tempfile.mkdtemp(dir=self.t))
        try:
            path = os.path.join(m.A, "chain.json")
            self.rewrite_genesis(path, lambda g: g[2:])
            try:
                tp.make(m.A, m.B, "00" * 32, "inputs: box 3 handed over")
                got = "made"
            except tp.Refused as e:
                got = str(e)
            self.assertEqual(got, os.path.basename(m.A) + '/chain.json: "genesis_hash" is not written 0x + 64 '
                             "lowercase hex digits; notebook.py signs with it as written, which is not the string "
                             "tet-core binds; init the notebook with the genesis hash as GET /chain gives it")
        finally:
            m.close()

    def test_an_export_chain_json_in_capitals_is_not_checked_and_not_called_a_conflict(self):
        # tet-cli reads capitals as the same chain, so the party's log may be honest: nothing in the export
        # was walked, and the verdict says that, not that the log disagrees with the record.
        d = self.copy("genesis-capitals-export")
        self.rewrite_genesis(os.path.join(d, "export-1", "chain.json"), lambda g: "0x" + g[2:].upper())
        out = self.assertRefusedCleanly(d, problem=(
            f'{self.p1}: log: export-1/chain.json: "genesis_hash" is written with capital letters; this check '
            "reads 64 lowercase hex digits, with or without one leading 0x"))
        self.assertIn("SIGNATURES: valid\n", out)
        self.assertIn(f"LOGS: not checked at {self.p1}: the export's chain.json is not in the one form this check reads\n", out)
        self.assertNotIn("conflict", out)

    def test_an_integer_gets_one_verdict_whatever_the_python_integer_setting(self):
        # The lowest limit Python 3.11 and later can be set to is 640 digits; within the bound of 4300 the
        # verdict must not depend on it. Not run with -I, so the environment variable is read.
        d = self.big_integer_permit("export-number-low-setting", 1000)
        for how, flags, extra in (("PYTHONINTMAXSTRDIGITS=640", (), {"PYTHONINTMAXSTRDIGITS": "640"}),
                                  ("-X int_max_str_digits=640", ("-X", "int_max_str_digits=640"), {})):
            with self.subTest(how=how):
                rc, out, err, _ = run("check", d, flags=flags, env_extra=extra)
                self.assertEqual((rc, err), (0, ""), out)
                self.assertIn("LOGS: as promised", out)

    def test_export_1_that_is_a_file_is_a_problem_not_a_missing_export(self):
        d = self.copy("export-file")
        shutil.rmtree(os.path.join(d, "export-1"))
        with open(os.path.join(d, "export-1"), "w") as f:
            f.write("x")
        self.assertRefusedCleanly(d, problem=f"{self.p1}: log: export-1: is a file, not a folder; not opened")

    def test_deeply_nested_export_envelope_is_a_log_conflict_on_the_system_python(self):
        py = "/usr/bin/python3"
        if not os.path.isfile(py):
            self.skipTest("no /usr/bin/python3")
        v = subprocess.run([py, "-c", "import sys; print(sys.version_info >= (3, 14))"], capture_output=True, text=True)
        if v.stdout.strip() != "False":
            self.skipTest("/usr/bin/python3 is 3.14 or later, whose json reads deep nesting")
        d = self.copy("export-deep")
        with open(os.path.join(d, "export-1", "records", "1.json.sig.json"), "w") as f:
            # 20000 levels in 40000 bytes: under the size bound, so only the nesting bound can refuse it;
            # deep enough that the stock python3's json stops with RecursionError.
            f.write("[" * 20000 + "]" * 20000)
        rc, out, err, _ = run("check", d, python=py)
        self.assertNotIn("Traceback", err, err[-600:])
        self.assertEqual(rc, 1, out + err[-300:])
        self.assertIn("LOGS: conflict at", out)
        self.assertIn(f"  {self.p1}: log: export-1/records/1.json.sig.json: nests deeper than {tp.MAX_DEPTH} levels, "
                      "the bound of this check\n", out)

    def test_deeply_nested_signature_is_refused_on_this_python(self):
        d = self.copy("sig-deep")
        with open(os.path.join(d, "sig-a.json"), "w") as f:
            f.write("[" * 20000 + "]" * 20000)  # under the size bound: only the nesting bound refuses it
        self.assertRefusedCleanly(
            d, problem=f"a: signature: sig-a.json: nests deeper than {tp.MAX_DEPTH} levels, the bound of this check")

    # ── check-all ────────────────────────────────────────────────────────────────────────────

    def test_check_all_does_not_print_a_file_outside_the_folder_through_a_symlinked_WHAT_txt(self):
        top = tempfile.mkdtemp(dir=self.t)
        outside = os.path.join(top, "outside-secret")
        with open(outside, "w") as f:
            f.write("first line\nOUTSIDE-SECRET-LINE-2\nOUTSIDE-SECRET-LINE-3\n")
        d = os.path.join(top, "set", "s")
        shutil.copytree(self.honest, d)
        os.remove(os.path.join(d, "WHAT.txt"))
        os.symlink(outside, os.path.join(d, "WHAT.txt"))
        rc, out, err, _ = run("check-all", os.path.join(top, "set"))
        self.assertNotIn("OUTSIDE-SECRET", out + err)
        self.assertEqual(out, "s: WHAT.txt: is a symlink, not a file; not opened; DIFFERS\n")

    def test_check_all_does_not_open_a_sample_folder_that_is_a_symlink(self):
        top = tempfile.mkdtemp(dir=self.t)
        os.makedirs(os.path.join(top, "set"))
        shutil.copytree(self.honest, os.path.join(top, "elsewhere"))
        os.symlink(os.path.join(top, "elsewhere"), os.path.join(top, "set", "s"))
        rc, out, err, _ = run("check-all", os.path.join(top, "set"))
        self.assertEqual((rc, out), (1, "s: is a symlink, not a folder; not opened; DIFFERS\n"))

    def test_check_all_names_a_sample_folder_it_cannot_look_into(self):
        top = tempfile.mkdtemp(dir=self.t)
        shutil.copytree(self.honest, os.path.join(top, "a-closed"))
        shutil.copytree(self.honest, os.path.join(top, "b-honest"))
        os.chmod(os.path.join(top, "a-closed"), 0)
        self.addCleanup(os.chmod, os.path.join(top, "a-closed"), 0o700)
        if os.access(os.path.join(top, "a-closed"), os.X_OK):
            self.skipTest("running as a user who can enter a mode-000 folder")
        rc, out, err, _ = run("check-all", top)
        self.assertEqual(rc, 1, out + err[-300:])
        self.assertIn("a-closed: cannot be looked into (Permission denied); DIFFERS\n", out)
        self.assertIn("b-honest: expected", out)

    def test_check_all_prints_what_a_WHAT_txt_holds_only_escaped(self):
        top = tempfile.mkdtemp(dir=self.t)
        d = os.path.join(top, "s")
        shutil.copytree(self.honest, d)
        with open(os.path.join(d, "WHAT.txt"), "w", encoding="utf-8") as f:
            f.write("x\nSIGNATURES: valid\x1b[2J\u202e\nLOGS: as promised\n")
        rc, out, err, _ = run("check-all", top)
        self.assertEqual(rc, 1)
        self.assertNotIn("\x1b", out)
        self.assertNotIn("\u202e", out)
        self.assertIn("expected SIGNATURES: valid\\x1b[2J\\u202e / LOGS: as promised;", out)

    def test_check_all_with_a_WHAT_txt_that_is_not_UTF_8_reports_that_folder_not_a_traceback(self):
        top = tempfile.mkdtemp(dir=self.t)
        d = os.path.join(top, "s")
        shutil.copytree(self.honest, d)
        with open(os.path.join(d, "WHAT.txt"), "wb") as f:
            f.write(b"x\n\xff\xfe\n")
        rc, out, err, _ = run("check-all", top)
        self.assertNotIn("Traceback", err, err[-600:])
        self.assertEqual(rc, 1)
        self.assertEqual(out, "s: WHAT.txt: is not UTF-8; DIFFERS\n")

    def test_check_all_reports_every_folder_when_one_folder_cannot_be_read(self):
        top = tempfile.mkdtemp(dir=self.t)
        shutil.copytree(self.honest, os.path.join(top, "a-no-pin"))
        os.remove(os.path.join(top, "a-no-pin", "pin-2.txt"))
        shutil.copytree(self.honest, os.path.join(top, "b-honest"))
        rc, out, err, _ = run("check-all", top)
        self.assertNotIn("Traceback", err, err[-600:])
        self.assertEqual(rc, 1)
        self.assertIn("b-honest: expected SIGNATURES: valid / LOGS: as promised; got SIGNATURES: valid / LOGS: as promised; MATCH", out)
        self.assertIn("a-no-pin: expected SIGNATURES: valid / LOGS: as promised; got SIGNATURES: not checked / "
                      "LOGS: not checked: an input could not be read; DIFFERS", out)


if __name__ == "__main__":
    unittest.main()
