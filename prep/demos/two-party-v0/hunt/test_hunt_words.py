"""Sentences of the README, the printed lists and the docstrings held against what the code does.

    TET_CLI=/path/to/tet-cli python3 -m unittest prep/demos/two-party-v0/hunt/test_hunt_words.py
"""

import contextlib
import io
import os
import shutil
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
sys.path.insert(0, PKG)
import test_twoparty as t2  # noqa: E402
import twoparty as tp  # noqa: E402

nb = tp.nb


def readme():
    with open(os.path.join(PKG, "README.md"), encoding="utf-8") as f:
        return f.read()


def lines(problems, notes):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        tp.report(problems, notes)
    return out.getvalue().splitlines()


class Words(t2.Base):
    def test_logs_line_does_not_say_not_checked_when_the_exports_were_checked(self):
        rec, sigs = self.signed()
        self.both_append(rec, sigs)
        a, b = self.party(rec, "A"), self.party(rec, "B")
        bad = {a: sigs[b], b: sigs[b]}  # a signature that is not a's
        called = []
        real = tp.log_problems
        tp.log_problems = lambda *x, **k: (called.append(1), real(*x, **k))[1]
        try:
            problems, notes = self.check(rec, bad, exports={0: self.export("A"), 1: self.export("B")})
        finally:
            tp.log_problems = real
        self.assertTrue(called, "the exports were read")
        self.assertNotEqual(lines(problems, notes)[1], "LOGS: not checked")
        self.assertEqual(lines(problems, notes)[:2], ["SIGNATURES: invalid",
                         "LOGS: not judged, the signatures are not valid; no conflict in the exports of a, b"])

    def folder(self):
        """A sample folder of an honest record, made by hand: its own pins and chain.json inside it."""
        rec, sigs = self.signed()
        self.both_append(rec, sigs)
        f = os.path.join(self.t, "folder")
        os.makedirs(f)
        with open(os.path.join(f, "record.bin"), "wb") as o:
            o.write(rec)
        for p, s in sigs.items():
            with open(os.path.join(f, f"sig-{p}.json"), "wb") as o:
                o.write(s)
        for i, n in ((1, "A"), (2, "B")):
            shutil.copy(os.path.join(self.dirs[n], "device.pin"), os.path.join(f, f"pin-{i}.txt"))
        shutil.copy(os.path.join(self.dirs["A"], "chain.json"), os.path.join(f, "chain.json"))
        return rec, f

    def run_check(self, f, *more):
        return subprocess.run([sys.executable, os.path.join(PKG, "samples.py"), "check", f] + list(more),
                              capture_output=True, text=True)

    def test_a_sample_folder_check_says_its_pins_came_from_the_folder(self):
        _, f = self.folder()
        r = self.run_check(f)
        before = r.stdout.split("Shows:")[0].lower()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(before, r"pins? .*(from|in) (this|the) folder")
        self.assertEqual(r.stdout.splitlines()[0], "FROM: the pins and the chain id came from this folder, so the "
                         "folder vouches for itself; give --pin-1, --pin-2 and --chain kept outside it to check "
                         "against what you hold")

    def outside(self, name, src):
        d = os.path.join(self.t, "kept-outside")
        os.makedirs(d, exist_ok=True)
        shutil.copy(src, os.path.join(d, name))
        return os.path.join(d, name)

    def test_pins_and_chain_given_from_outside_are_used_and_said_to_be(self):
        _, f = self.folder()
        p1, p2 = self.outside("p1", os.path.join(f, "pin-1.txt")), self.outside("p2", os.path.join(f, "pin-2.txt"))
        c = self.outside("c.json", os.path.join(f, "chain.json"))
        r = self.run_check(f, "--pin-1", p1, "--pin-2", p2, "--chain", c)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.splitlines()[0],
                         "FROM: the pins and the chain id came from outside this folder (--pin-1, --pin-2, --chain)")

    def test_a_pin_given_from_outside_is_the_one_checked_against(self):
        # The folder's own pin-1.txt is honest; the outside one names a key the record does not name.
        rec, f = self.folder()
        other = "tet-ed25519:" + "ab" * 32 + "\ntet-mldsa44:" + "cd" * 32 + "\n"
        d = os.path.join(self.t, "kept-outside")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "other.pin"), "w") as o:
            o.write(other)
        r = self.run_check(f, "--pin-1", os.path.join(d, "other.pin"))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("\n  record: does not name the pinned party tet-ed25519:" + "ab" * 32 + "\n", r.stdout)
        # No signature was checked against a pin the record does not name, so none is called invalid.
        self.assertEqual(r.stdout.splitlines()[2:4], ["SIGNATURES: not checked",
                                                      "LOGS: not checked: the record does not name the two pins given"])
        self.assertTrue(r.stdout.startswith("FROM: pin-2, the chain id came from this folder, so for them the "
                                            "folder vouches for itself; pin-1 came from outside it\n"), r.stdout[:300])

    def test_a_pin_given_from_inside_the_folder_is_refused(self):
        _, f = self.folder()
        r = self.run_check(f, "--pin-1", os.path.join(f, "pin-1.txt"))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("\n  --pin-1: the file given is in the folder being checked; give one kept outside it\n", r.stdout)


if __name__ == "__main__":
    unittest.main()
