#!/usr/bin/env python3
"""The watcher (watch.py), through the real machine notebook, jobrecord.py and tet-cli; nothing mocked.

    TET_CLI=path/to/tet-cli python3 test_watch.py
"""

import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "two-party-v0"))
import watch  # noqa: E402
import samples  # noqa: E402
from watch import jr  # noqa: E402

LOG = b"0 job J-1 start: tank inspection\n900 probe 1: ok\n1700 job J-1 end\n"


def write(p, b):
    with open(p, "wb") as f:
        f.write(b)


@unittest.skipUnless(os.path.isfile(jr.tp.cli()) and os.access(jr.tp.cli(), os.X_OK) and shutil.which("node"),
                     "set TET_CLI to a tet-cli binary and put node on PATH")
class Watch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.mkdtemp(prefix="watch-test-")
        cls.m = samples.Maker(os.path.join(cls.t, "samples"))
        cls.A = cls.m.A  # the operator's notebook

    @classmethod
    def tearDownClass(cls):
        cls.m.close()
        shutil.rmtree(cls.t, ignore_errors=True)

    def setUp(self):
        d = tempfile.mkdtemp(dir=self.t)
        self.logs, self.outbox, self.lines = os.path.join(d, "logs"), os.path.join(d, "outbox"), []
        os.makedirs(self.logs)

    def watcher(self, n=watch.DEFAULT_MAX):
        return watch.Watcher(self.logs, self.A, self.outbox, n, out=self.lines.append)

    def records(self):
        return sorted(os.listdir(self.outbox))

    def test_a_finished_log_is_signed_once_and_checks_as_the_operators(self):
        write(os.path.join(self.logs, "a.log"), LOG)
        w = self.watcher()
        self.assertEqual(w.one_pass(), 0, "first sight: not yet known to be still")
        self.assertEqual(w.one_pass(), 1)
        (rec,) = self.records()
        rc, text = jr.check(os.path.join(self.outbox, rec))
        self.assertEqual(rc, 1, text)
        self.assertIn("OPERATOR: signed, both halves", text)
        self.assertIn("  contact: not countersigned: no countersigned.json in the folder\n", text)
        self.assertEqual([ln for ln in self.lines if ln.startswith("signed: ")],
                         [f"signed: a.log sha256 {jr.hashlib.sha256(LOG).hexdigest()} -> {os.path.join(self.outbox, rec)}"])

    def test_a_log_is_never_signed_twice_across_passes_and_restarts(self):
        write(os.path.join(self.logs, "a.log"), LOG)
        w = self.watcher()
        made = sum(w.one_pass() for _ in range(4))
        w2 = self.watcher()  # a restart: only the outbox remembers
        made += sum(w2.one_pass() for _ in range(3))
        write(os.path.join(self.logs, "copy-of-a.log"), LOG)  # the same bytes under another name
        made += sum(w2.one_pass() for _ in range(3))
        self.assertEqual(made, 1)
        self.assertEqual(len(self.records()), 1)

    def test_a_half_written_log_is_not_signed(self):
        p = os.path.join(self.logs, "b.log")
        half = LOG[:LOG.index(b"1700")]
        write(p, half)  # no end line yet
        w = self.watcher()
        self.assertEqual(sum(w.one_pass() for _ in range(3)), 0)
        self.assertEqual(self.records(), [])
        write(p, half + b"1700 job J-1 en")  # the end line, not whole yet
        self.assertEqual(sum(w.one_pass() for _ in range(3)), 0)
        self.assertEqual(self.records(), [])

    def test_a_log_that_grew_since_the_last_pass_waits_one_more_pass(self):
        p = os.path.join(self.logs, "c.log")
        write(p, LOG)
        w = self.watcher()
        w.one_pass()
        write(p, LOG + b"1800 job J-2 start: again\n1900 job J-2 end\n")  # still being written
        self.assertEqual(w.one_pass(), 0, "changed since the last pass")
        self.assertEqual(self.records(), [])
        self.assertEqual(w.one_pass(), 1)

    def swapped_after_lstat(self, name, swap):
        """lstat sees the honest log; `swap` then puts something else at its path before the open."""
        p = os.path.join(self.logs, name)
        write(p, LOG)
        w = self.watcher()
        w.one_pass()
        real = watch.os.lstat
        def lstat(q, **kw):  # the watcher reads the log by name, under the folder handle it opened at start
            st = real(q, **kw)
            if q in (p, name) and (q == p or kw.get("dir_fd") is not None):
                swap(p)
                watch.os.lstat = real
            return st
        watch.os.lstat = lstat
        try:
            return w.one_pass()
        finally:
            watch.os.lstat = real

    def test_a_fifo_swapped_in_after_lstat_is_not_read_and_does_not_hang(self):
        def fifo(p):
            os.remove(p)
            os.mkfifo(p)
        self.assertEqual(self.swapped_after_lstat("f.log", fifo), 0)  # a blocking open would hang here
        self.assertEqual(self.records(), [])
        self.assertIn("not signed: f.log: changed while being opened", self.lines)

    def test_a_link_out_of_the_folder_swapped_in_after_lstat_is_not_signed(self):
        outside = os.path.join(os.path.dirname(self.logs), "outside.log")
        write(outside, LOG.replace(b"probe 1", b"probe 2"))  # same size, ends in an end line
        def link(p):
            os.remove(p)
            os.symlink(outside, p)
        self.assertEqual(self.swapped_after_lstat("s.log", link), 0)
        self.assertEqual(self.records(), [])
        self.assertTrue(any(ln.startswith("not signed: s.log: could not be opened") for ln in self.lines), self.lines)

    def test_a_hard_link_to_a_file_outside_the_folder_is_not_signed(self):
        outside = os.path.join(os.path.dirname(self.logs), "elsewhere.log")
        write(outside, LOG)
        os.link(outside, os.path.join(self.logs, "h.log"))
        w = self.watcher()
        self.assertEqual(sum(w.one_pass() for _ in range(3)), 0)
        self.assertEqual(self.records(), [])
        self.assertIn("not signed: h.log: has 2 names (hard links); a log must have one", self.lines)

    def test_a_folder_swapped_in_after_lstat_ends_the_pass_with_a_line_not_a_crash(self):
        def folder(p):
            os.remove(p)
            os.mkdir(p)
        self.assertEqual(self.swapped_after_lstat("d.log", folder), 0)
        self.assertIn("not signed: d.log: changed while being opened", self.lines)

    def test_the_watched_folder_replaced_by_a_link_is_not_read(self):
        write(os.path.join(self.logs, "a.log"), LOG + b"0 job J-1 start: again\n")  # not finished: never signed here
        outside = os.path.join(os.path.dirname(self.logs), "outside")
        os.makedirs(outside)
        write(os.path.join(outside, "x.log"), LOG)
        w = self.watcher()
        self.assertEqual(w.one_pass(), 0)
        os.rename(self.logs, self.logs + ".old")
        os.symlink(outside, self.logs)
        self.assertEqual(sum(w.one_pass() for _ in range(3)), 0)
        self.assertEqual(self.records(), [])
        self.assertIn(f"pass: {self.logs} is no longer the folder watched at start (moved, removed or replaced); not scanned",
                      self.lines)

    def test_a_folder_or_outbox_that_goes_away_ends_the_pass_with_a_line_not_a_crash(self):
        write(os.path.join(self.logs, "a.log"), LOG)
        w = self.watcher()
        self.assertEqual(w.one_pass(), 0)
        shutil.rmtree(self.outbox)
        self.assertEqual(w.one_pass(), 0)
        self.assertIn("pass: stopped early (No such file or directory); the next pass tries again", self.lines)
        shutil.rmtree(self.logs)
        self.assertEqual(w.one_pass(), 0)
        self.assertIn(f"pass: {self.logs} is no longer the folder watched at start (moved, removed or replaced); not scanned",
                      self.lines)

    def test_a_signing_tool_that_times_out_ends_with_a_line_and_the_log_is_signed_later(self):
        # the real make, with tet-cli's timeout standing in for a tool that hangs (a 120 s wait is too slow for a test)
        write(os.path.join(self.logs, "a.log"), LOG)
        w = self.watcher()
        self.assertEqual(w.one_pass(), 0)
        real = watch.jr.make
        def slow(*a, **k):
            raise watch.subprocess.TimeoutExpired(["tet-cli", "agent", "sign"], 120)
        watch.jr.make = slow
        try:
            self.assertEqual(w.one_pass(), 0)
        finally:
            watch.jr.make = real
        self.assertIn("not signed: a.log: the signing tool took too long and was stopped; tried again next pass", self.lines)
        self.assertEqual(w.one_pass(), 1, "the next pass signs it with the real tool")
        self.assertEqual(len(self.records()), 1)

    def test_the_scan_is_bounded_says_so_and_reaches_every_log(self):
        for i in range(5):
            write(os.path.join(self.logs, f"l{i}.log"), LOG.replace(b"J-1", f"J-{i}".encode()))
        w = self.watcher(2)
        self.assertEqual(self.lines[0][:len(f"watching {self.logs}: at most 2 files per pass (effective bound 2)")],
                         f"watching {self.logs}: at most 2 files per pass (effective bound 2)")
        opened = []
        real = w.consider
        w.consider = lambda name: (opened.append(name), real(name))[1]
        w.one_pass()
        self.assertEqual(len(opened), 2, "no more than the bound is opened in one pass")
        self.assertIn("pass: looked at 2 of 5 logs (bound 2); 3 left for the next pass", self.lines)
        for _ in range(8):
            w.one_pass()
        self.assertEqual(len(self.records()), 5, "every log is reached in later passes")
        self.assertLessEqual(max(opened.count(n) for n in set(opened)), 4)


if __name__ == "__main__":
    unittest.main()
