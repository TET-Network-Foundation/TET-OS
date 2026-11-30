#!/usr/bin/env python3
"""Tests for sweep_refusals.py on a small planted kit (no tet-cli): one refusal no test reaches, one whose test
passes with it off, and the same kit with both tested, which must sweep clean.

    python3 prep/demos/operator-kit-v0/test_sweep_refusals.py
"""

import os
import subprocess
import sys
import tempfile
import textwrap
import unittest

SWEEP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sweep_refusals.py")

KIT = textwrap.dedent('''\
    import subprocess, sys
    def size_problem(n):
        if n > 10:
            return f"size {n}: over the cap of 10"
        return None
    def name_problem(name):
        try:
            name.encode("ascii")
        except UnicodeEncodeError:
            return "name: not ASCII, refused"
        return None
    def kind(n):
        return "ok" if n % 2 == 0 else f"odd {n}, refused"
    def held(n):
        why = f"held {n}, refused"
        if n < 0:
            return [why], None
        return [], n
    if __name__ == "__main__":
        print(size_problem(int(sys.argv[1])))
    ''')
TESTED = textwrap.dedent('''\
    import os, subprocess, sys, unittest
    import kit
    class T(unittest.TestCase):
        def test_held(self):
            self.assertEqual(kit.held(-1), (["held -1, refused"], None))
        def test_kind(self):
            self.assertEqual(kit.kind(3), "odd 3, refused")
        def test_size_in_a_process(self):  # reached only inside kit.py started as a process
            out = subprocess.run([sys.executable, os.path.join(os.path.dirname(kit.__file__), "kit.py"), "11"],
                                 capture_output=True, text=True).stdout
            self.assertEqual(out, "size 11: over the cap of 10\\n")
    ''')
# Methods of TESTED's class T, so four spaces in.
NAME_TEST = (
    "    def test_name(self):\n"
    "        self.assertEqual(kit.name_problem('\\u00e9'), 'name: not ASCII, refused')\n")
WEAK_NAME_TEST = (
    "    def test_name(self):\n"
    "        try:  # reaches the refusal, and passes whatever name_problem does\n"
    "            kit.name_problem('\\u00e9')\n"
    "        except UnicodeEncodeError:\n"
    "            pass\n")


def sweep(tests):
    t = tempfile.mkdtemp(prefix="sweep-selftest-")
    d = os.path.join(t, "kitdir")
    os.makedirs(d)
    for n, body in (("kit.py", KIT), ("test_kit.py", tests)):
        with open(os.path.join(d, n), "w") as f:
            f.write(body)
    r = subprocess.run([sys.executable, SWEEP, "--root", t, "--dir", d, "--jobs", "2"], capture_output=True, text=True)
    return r.returncode, r.stdout


class Sweep(unittest.TestCase):
    def test_a_planted_refusal_no_test_reaches_is_a_survivor_and_exits_1(self):
        rc, out = sweep(TESTED)
        self.assertEqual(rc, 1, out)
        self.assertIn("kit.py:9 (except; refusal line 10): SURVIVES: no test reaches it", out)
        self.assertIn("1 survivors", out)
        # the other two are refused by their tests, one of them reached only through a subprocess
        self.assertIn("kit.py:3 (if; refusal line 4): refused by a test (FAIL; 1 test(s) reach it)", out)
        self.assertIn("kit.py:13 (ifexp; refusal line 13): refused by a test (FAIL; 1 test(s) reach it)", out)

    def test_a_refusal_whose_test_passes_with_it_off_is_a_survivor(self):
        rc, out = sweep(TESTED + WEAK_NAME_TEST)
        self.assertEqual(rc, 1, out)
        self.assertIn("kit.py:9 (except; refusal line 10): SURVIVES: its 1 test(s) still pass with it off", out)

    def test_a_refusal_reached_only_in_a_class_fixture_counts_for_that_class(self):
        """The size refusal is reached only in setUpClass, and its test reads what the fixture kept."""
        fixture = TESTED.replace("    def test_size_in_a_process(self):", (
            "    @classmethod\n    def setUpClass(cls):\n        cls.size = kit.size_problem(11)\n"
            "    def test_size_from_the_fixture(self):\n        self.assertEqual(self.size, 'size 11: over the cap of 10')\n"
            "    def _unused(self):"), 1)
        rc, out = sweep(fixture + NAME_TEST)
        self.assertIn("kit.py:3 (if; refusal line 4): refused by a test (FAIL; 4 test(s) reach it)", out)
        self.assertEqual(rc, 0, out)

    def test_every_refusal_tested_sweeps_clean_and_exits_0(self):
        rc, out = sweep(TESTED + NAME_TEST)
        self.assertEqual(rc, 0, out)
        self.assertIn("4 refusal guards found", out)  # the held reason counts
        self.assertIn("0 survivors", out)


if __name__ == "__main__":
    unittest.main()
