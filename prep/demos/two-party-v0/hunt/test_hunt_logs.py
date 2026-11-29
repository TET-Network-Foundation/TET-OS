#!/usr/bin/env python3
"""The log side of twoparty.check(): a party's export, read through notebook.check_chain.

Each test asserts what check() should do with an export the party controls byte for byte (its own key
signs every record): the one problem it is named for, with every earlier check passing. Real notebook.py and tet-cli; nothing
mocked, no network.

    TET_CLI=/path/to/tet-cli python3 -m unittest prep/demos/two-party-v0/hunt/test_hunt_logs.py
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import twoparty as tp  # noqa: E402
from cli_count import MOST_RUNS, counting_cli  # noqa: E402

nb = tp.nb
CHAIN = {"TET_CHAIN_ID": "tet-two-party-log-tests", "TET_GENESIS_HASH": "0x" + hashlib.sha256(b"log tests").hexdigest()}
OTHER_CHAIN = {"chain_id": "another-chain", "genesis_hash": hashlib.sha256(b"another chain").hexdigest()}
AGREED = tp.agreed_of(b"a made-up document", bytes(range(32)))


def notebook(*argv, stdin=None):
    r = subprocess.run([sys.executable, tp.NOTEBOOK, "--tet-cli", tp.cli()] + list(argv), input=stdin,
                       capture_output=True, text=True, env={**os.environ, **CHAIN})
    if r.returncode != 0:
        raise AssertionError(f"notebook.py {argv[0]}: {r.stderr.strip()[-300:]}")
    return r.stdout.strip()


class Logs(unittest.TestCase):
    def setUp(self):
        os.environ.update(CHAIN)
        self.t = tempfile.mkdtemp(prefix="two-party-logs-")
        self.scratch = os.path.join(self.t, "scratch")
        os.makedirs(self.scratch)
        self.A, self.B = self.new_notebook("A"), self.new_notebook("B")

    def tearDown(self):
        shutil.rmtree(self.t)

    def new_notebook(self, n):
        d = os.path.join(self.t, n)
        notebook("init", "--dir", d)
        notebook("record", "--dir", d, "--source", "stdin-json", stdin='{"value": "start", "unit": "note"}')
        return d

    def signed(self, permit=None):
        """A record both sides signed through sign(); permit is (folder, id) or None."""
        rec = tp.make(self.A, self.B, AGREED, "box 7 handed over", permit)
        r = tp.decode(rec)
        sigs = {}
        for d, o in ((self.A, self.B), (self.B, self.A)):
            meant = None if permit is None else ("me" if os.path.samefile(permit[0], d) else "them", permit[1])
            sigs[tp.party_of(r, tp.pin_of(d))] = tp.sign(d, rec, self.scratch, tp.pin_of(o), AGREED, "box 7 handed over", meant)
        return rec, sigs

    def hand_entry(self, d, reading, permit=None):
        """The key holder writes and signs its next notebook entry by hand, with any reading."""
        chain = nb.chain_lines(d)
        seq = len(chain) + 1
        entry = {"v": 1, "kind": nb.KIND, "seq": seq, "prev": chain[-1] if chain else nb.ZERO,
                 "reading": reading, "clock_utc": "1970-01-01T00:00:00Z"}
        if permit:
            entry["permit"] = permit
        body = nb.canonical(entry)
        path = os.path.join(d, "records", f"{seq}.json")
        with open(path, "xb") as f:
            f.write(body)
        nb.write_head(d, seq, tp.sha(body))
        nb.sign(tp.cli(), d, path, nb.PAYLOAD_TYPE)
        with open(os.path.join(d, "chain.txt"), "a") as f:
            f.write(tp.sha(body) + "\n")
        return seq

    def export(self, d):
        out = os.path.join(self.t, "export-" + str(len(os.listdir(self.t))))
        notebook("export", "--dir", d, "--out", out)
        return out

    def check(self, rec, sigs, exports):
        """check() with pin index 0 = A, 1 = B; exports maps a folder to A or B by pin index. An exception
        out of check() is a failure of the test, not an error: check() must answer every input."""
        try:
            return tp.check(rec, sigs, [tp.pin_of(self.A), tp.pin_of(self.B)], CHAIN, exports)
        except Exception as e:
            self.fail(f"check() raised {type(e).__name__}: {e}")

    def a_logs_by_hand(self, reading):
        """B appends through append(); A writes its entry at the named number by hand, with `reading`."""
        rec, sigs = self.signed()
        tp.append(self.B, rec, sigs, tp.pin_of(self.A))
        seq = self.hand_entry(self.A, reading)
        return rec, sigs, seq, tp.party_of(tp.decode(rec), tp.pin_of(self.A))

    # ── a crash where a conflict is due ─────────────────────────────────────────────────────────

    def test_reading_that_is_a_list_is_a_log_conflict_not_a_crash(self):
        rec, sigs, seq, p = self.a_logs_by_hand(["two-party", "a list, not an object"])
        problems, _ = self.check(rec, sigs, {0: self.export(self.A), 1: self.export(self.B)})
        self.assertEqual(problems, [f"{p}: record {seq} is not this record"])

    def test_reading_that_is_a_string_is_a_log_conflict_not_a_crash(self):
        rec, sigs = self.signed()
        tp.append(self.B, rec, sigs, tp.pin_of(self.A))
        seq = self.hand_entry(self.A, f"two-party {tp.sha(rec)}")
        p = tp.party_of(tp.decode(rec), tp.pin_of(self.A))
        problems, _ = self.check(rec, sigs, {0: self.export(self.A), 1: self.export(self.B)})
        self.assertEqual(problems, [f"{p}: record {seq} is not this record"])

    def test_export_without_chain_json_is_a_log_conflict_not_a_crash(self):
        rec, sigs = self.signed()
        tp.append(self.A, rec, sigs, tp.pin_of(self.B))
        tp.append(self.B, rec, sigs, tp.pin_of(self.A))
        ea = self.export(self.A)
        os.remove(os.path.join(ea, "chain.json"))
        p = tp.party_of(tp.decode(rec), tp.pin_of(self.A))
        problems, _ = self.check(rec, sigs, {0: ea, 1: self.export(self.B)})
        self.assertEqual(problems, [f"{p}: log: {os.path.basename(ea)}/chain.json: missing"])
        self.assertIsInstance(problems[0], tp.LogConflict)

    def test_export_chain_json_with_a_number_is_a_log_conflict_not_a_crash(self):
        rec, sigs = self.signed()
        tp.append(self.A, rec, sigs, tp.pin_of(self.B))
        tp.append(self.B, rec, sigs, tp.pin_of(self.A))
        ea = self.export(self.A)
        with open(os.path.join(ea, "chain.json"), "w") as f:
            json.dump({"chain_id": 1, "genesis_hash": CHAIN["TET_GENESIS_HASH"]}, f)
        p = tp.party_of(tp.decode(rec), tp.pin_of(self.A))
        problems, _ = self.check(rec, sigs, {0: ea, 1: self.export(self.B)})
        self.assertEqual(problems, [f'{p}: log: {os.path.basename(ea)}/chain.json: "chain_id" is not 1 to 128 printable ASCII characters'])
        self.assertIsInstance(problems[0], tp.LogConflict)

    # ── the export chooses its own chain ────────────────────────────────────────────────────────

    def test_export_signed_under_another_chain_is_not_as_promised(self):
        """A's record signature is checked against the chain the checker gives; A's log is checked
        against the chain.json inside A's own export. A log whose every entry is bound to another chain
        is not the log of the record the checker checked, and must not read as promised."""
        rec, sigs = self.signed()
        tp.append(self.A, rec, sigs, tp.pin_of(self.B))
        tp.append(self.B, rec, sigs, tp.pin_of(self.A))
        moved = os.path.join(self.t, "A-other-chain")
        shutil.copytree(self.A, moved)
        with open(os.path.join(moved, "chain.json"), "w") as f:
            json.dump(OTHER_CHAIN, f)
        for n in sorted(os.listdir(os.path.join(moved, "records"))):
            if n.endswith(".json") and not n.endswith(".sig.json"):
                path = os.path.join(moved, "records", n)
                os.remove(path + ".sig.json")
                nb.sign(tp.cli(), moved, path, nb.PAYLOAD_TYPE)
        em = self.export(moved)
        problems, _ = self.check(rec, sigs, {0: em, 1: self.export(self.B)})
        p = tp.party_of(tp.decode(rec), tp.pin_of(self.A))
        self.assertEqual(problems, [f"{p}: log: {os.path.basename(em)}/chain.json: names chain 'another-chain', genesis "
                                    f"0x{OTHER_CHAIN['genesis_hash']}, not '{CHAIN['TET_CHAIN_ID']}', genesis "
                                    f"{CHAIN['TET_GENESIS_HASH']}, the chain the record is checked under"])

    # ── a permit the record does not name ───────────────────────────────────────────────────────

    def test_entry_spending_a_permit_the_record_does_not_name_is_a_conflict(self):
        """The record says no permit (permit.party ""), and A's entry for it spends one of A's permits.
        What the log holds differs from what the record promised."""
        pid = notebook("permit", "--dir", self.A, "--action", "hand-over", "--expires-seq", "20")
        rec, sigs = self.signed()
        tp.append(self.B, rec, sigs, tp.pin_of(self.A))
        seq = self.hand_entry(self.A, {"value": f"two-party {tp.sha(rec)}", "unit": tp.UNIT}, permit=pid)
        problems, _ = self.check(rec, sigs, {0: self.export(self.A), 1: self.export(self.B)})
        p = tp.party_of(tp.decode(rec), tp.pin_of(self.A))
        self.assertEqual(problems, [f"{p}: record {seq} cites permit {pid}, which the record does not name for {p}"])

    # ── bounded ─────────────────────────────────────────────────────────────────────────────────

    def padded(self, copies=None, total=None):
        """A's export with copies of one validly signed entry under `copies` more record numbers: no key
        is needed to make them. Every one would cost a tet-cli run in check_chain."""
        rec, sigs = self.signed()
        tp.append(self.A, rec, sigs, tp.pin_of(self.B))
        tp.append(self.B, rec, sigs, tp.pin_of(self.A))
        ea = self.export(self.A)
        r = os.path.join(ea, "records")
        last = max(int(n.split(".")[0]) for n in os.listdir(r))
        if total is not None:
            copies = total - last
        for k in range(last + 1, last + 1 + copies):
            shutil.copyfile(os.path.join(r, "1.json"), os.path.join(r, f"{k}.json"))
            shutil.copyfile(os.path.join(r, "1.json.sig.json"), os.path.join(r, f"{k}.json.sig.json"))
        eb = self.export(self.B)
        problems, runs = self.counted_check(rec, sigs, {0: ea, 1: eb})
        return problems, runs, last, ea, tp.party_of(tp.decode(rec), tp.pin_of(self.A))

    def counted_check(self, rec, sigs, exports):
        """check() with tet-cli run through a counter: (problems, tet-cli runs)."""
        cli = counting_cli(tempfile.mkdtemp(dir=self.t))
        old = os.environ.get("TET_CLI")
        os.environ["TET_CLI"] = cli.path
        try:
            problems, _ = self.check(rec, sigs, exports)
        finally:
            if old is None:
                del os.environ["TET_CLI"]
            else:
                os.environ["TET_CLI"] = old
        return problems, cli.runs()

    def test_check_of_an_export_padded_with_copies_is_bounded(self):
        # 100 copies: over 200 names in records/, so the bound on names listed refuses it before any
        # file is read.
        problems, runs, last, ea, p = self.padded(100)
        self.assertEqual(problems, [f"{p}: log: {os.path.basename(ea)}/records: holds more than {tp.MAX_NAMES} names, "
                                    "the bound of this check"])
        # The record's two signatures, then B's export (its start entry and the record); none of A's.
        self.assertEqual(runs, 2 + 2, f"check ran tet-cli {runs} times over an export of {last + 100} entries")

    def test_an_export_with_more_entries_than_the_bound_is_refused_by_its_entry_count(self):
        # Copies up to MAX_ENTRIES + 1 entries: within the bound on names, so the entry count refuses it.
        problems, runs, last, ea, p = self.padded(total=tp.MAX_ENTRIES + 1)
        self.assertLessEqual(2 * (tp.MAX_ENTRIES + 1), tp.MAX_NAMES)
        self.assertEqual(problems, [f"{p}: log: {os.path.basename(ea)}: holds more than {tp.MAX_ENTRIES} entries, "
                                    "the bound of this check"])
        self.assertEqual(runs, 2 + 2, f"check ran tet-cli {runs} times")

    def test_a_check_at_every_bound_runs_tet_cli_at_most_most_runs_times(self):
        # Both exports hold MAX_ENTRIES entries, MAX_CITATIONS of them citing a permit (MAX_PERMITS permits,
        # each cited once): an honest log in which every signature the check may verify is there to verify.
        # The bound is a count of tet-cli runs, the same on any machine.
        self.assertEqual(MOST_RUNS, 118)
        self.assertEqual(tp.MAX_CITATIONS, tp.MAX_PERMITS)
        pids = {d: [notebook("permit", "--dir", d, "--action", "hand-over", "--expires-seq", "99")
                    for _ in range(tp.MAX_PERMITS)] for d in (self.A, self.B)}
        rec, sigs = self.signed()
        tp.append(self.A, rec, sigs, tp.pin_of(self.B))
        tp.append(self.B, rec, sigs, tp.pin_of(self.A))
        for d in (self.A, self.B):
            cited = 0
            while len(nb.chain_lines(d)) < tp.MAX_ENTRIES:
                cite = cited < tp.MAX_CITATIONS
                self.hand_entry(d, {"value": "filler", "unit": "note"}, permit=pids[d][cited] if cite else None)
                cited += cite
        exports = {0: self.export(self.A), 1: self.export(self.B)}
        for e in exports.values():
            self.assertEqual(len(os.listdir(os.path.join(e, "records"))), 2 * tp.MAX_ENTRIES)
        problems, runs = self.counted_check(rec, sigs, exports)
        self.assertEqual(problems, [])
        self.assertEqual(runs, MOST_RUNS)


if __name__ == "__main__":
    unittest.main()
