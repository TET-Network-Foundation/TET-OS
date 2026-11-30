#!/usr/bin/env python3
"""The watcher (watch.py), through the real machine notebook, jobrecord.py and tet-cli; nothing mocked.

    TET_CLI=path/to/tet-cli python3 test_watch.py
"""

import contextlib
import os
import shutil
import signal
import sys
import tempfile
import types
import unittest
import unittest.mock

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
        if getattr(self, "w", None):  # a restart: the earlier watcher lets go of the outbox first
            self.w.close()
        self.w = watch.Watcher(self.logs, self.A, self.outbox, n, out=self.lines.append)
        self.addCleanup(lambda w=self.w: w.close() if w is self.w else None)
        return self.w

    def records(self):
        return sorted(os.listdir(self.outbox))

    def snap(self, n):
        """What a person would see of outbox entry n: its inode and the files in it."""
        p = os.path.join(self.outbox, n)
        return os.lstat(p).st_ino, sorted(os.listdir(p))

    @staticmethod
    def working_line(n):
        return (f"not signed: {n!r}: has the name of a record being made, but this watcher did not start it in this "
                f"pass; it is not counted as signed, moved or removed (a stop while signing leaves one): move it out "
                f"of the outbox")

    @staticmethod
    def held_line(log, n):
        return (f"not signed: {log}: the outbox holds {n!r}, which this watcher did not make; it is not counted as "
                f"signed: move it out of the outbox and this log is signed")

    def plant_during_make(self, *entries):
        """The real make, with entries made in the outbox just before its first call (as by another program)."""
        real = watch.jr.make
        def make(*a, **k):
            watch.jr.make = real
            for n in entries:
                os.makedirs(os.path.join(self.outbox, n))
            return real(*a, **k)
        watch.jr.make = make
        self.addCleanup(setattr, watch.jr, "make", real)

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

    def slow(self, tool, real, real_tool_env):
        """A wrapper for tool that, while the flag file exists, becomes `sleep 30` for one call (`exec`, so the
        stop reaches the sleep itself and nothing is left running); otherwise it runs the real tool."""
        flag, path = os.path.join(self.t, f"slow-{tool}"), os.path.join(self.t, f"slow-bin-{tool}", tool)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(f'#!/bin/sh\ncase "$1 $2" in {real}) [ -f "{flag}" ] && exec sleep 30;; esac\nexec "${real_tool_env}" "$@"\n')
        os.chmod(path, 0o755)
        write(flag, b"")
        self.addCleanup(lambda: os.path.exists(flag) and os.remove(flag))
        return path, flag

    def env(self, **kv):
        old = {k: os.environ.get(k) for k in kv}
        os.environ.update(kv)
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v) for k, v in old.items()])

    def test_a_really_slow_tet_cli_is_stopped_with_a_line_and_the_log_is_signed_later(self):
        # the real make and the real tet-cli, behind a wrapper that hangs in `agent sign`; only the bound is shorter
        cli, flag = self.slow("tet-cli", '"agent sign"', "REAL_TET_CLI")
        self.env(TET_CLI=cli, REAL_TET_CLI=os.path.abspath(jr.tp.cli()))
        old, watch.jr.nb.CLI_TIMEOUT = watch.jr.nb.CLI_TIMEOUT, 2
        self.addCleanup(setattr, watch.jr.nb, "CLI_TIMEOUT", old)
        write(os.path.join(self.logs, "a.log"), LOG)
        w = self.watcher()
        self.assertEqual(w.one_pass(), 0)
        t0 = watch.time.monotonic()
        self.assertEqual(w.one_pass(), 0)
        self.assertLess(watch.time.monotonic() - t0, 20, "stopped at the bound, not after the 30 s sleep")
        self.assertIn("not signed: a.log: the signing tool took too long and was stopped; tried again next pass", self.lines)
        self.assertEqual(self.records(), [], "nothing half made is left")
        os.remove(flag)
        self.assertEqual(w.one_pass(), 1, "the next pass signs it")
        self.assertEqual(len(self.records()), 1)

    def test_a_page_builder_that_hangs_is_stopped_with_a_line_and_the_log_is_signed_later(self):
        node, flag = self.slow("node", "*build_page.mjs*", "REAL_NODE")
        self.env(REAL_NODE=shutil.which("node"), PATH=os.path.dirname(node) + os.pathsep + os.environ["PATH"])
        old, watch.jr.BUILD_TIMEOUT = watch.jr.BUILD_TIMEOUT, 2
        self.addCleanup(setattr, watch.jr, "BUILD_TIMEOUT", old)
        write(os.path.join(self.logs, "a.log"), LOG)
        w = self.watcher()
        self.assertEqual(w.one_pass(), 0)
        self.assertEqual(w.one_pass(), 0)
        self.assertIn("not signed: a.log: build_page.mjs (node) gave no answer in 2 s and was stopped; countersign.html "
                      "was not written; tried again next pass", self.lines)
        self.assertEqual(self.records(), [])
        os.remove(flag)
        self.assertEqual(w.one_pass(), 1)
        self.assertEqual(len(self.records()), 1)

    def test_an_outbox_moved_away_and_replaced_signs_nothing_and_says_so(self):
        write(os.path.join(self.logs, "a.log"), LOG)
        w = self.watcher()
        self.assertEqual(sum(w.one_pass() for _ in range(2)), 1)
        os.rename(self.outbox, self.outbox + ".sent")
        os.makedirs(self.outbox)  # an empty folder where the outbox was: it remembers nothing
        write(os.path.join(self.logs, "c.log"), LOG.replace(b"J-1", b"J-3"))
        self.assertEqual(sum(w.one_pass() for _ in range(3)), 0)
        self.assertIn(f"pass: {self.outbox} is no longer the outbox opened at start (moved or replaced); nothing signed",
                      self.lines)
        self.assertEqual(self.records(), [])
        self.assertEqual(len(os.listdir(self.outbox + ".sent")), 1)

    def test_a_stop_while_signing_is_named_at_the_next_start_and_the_log_is_signed_exactly_once(self):
        # the real watcher process, stopped with SIGTERM while tet-cli signs (its default: no clean-up runs)
        cli, flag = self.slow("tet-cli", '"agent sign"', "REAL_TET_CLI")
        env = dict(os.environ, TET_CLI=cli, REAL_TET_CLI=os.path.abspath(jr.tp.cli()))
        write(os.path.join(self.logs, "a.log"), LOG)
        p = watch.subprocess.Popen([sys.executable, "-I", os.path.join(HERE, "watch.py"), self.logs, "--notebook", self.A,
                                    "--outbox", self.outbox, "--every", "0.2"], env=env, start_new_session=True,
                                   stdout=watch.subprocess.DEVNULL)
        try:
            for _ in range(300):
                part = [n for n in os.listdir(self.outbox) if n.startswith(watch.PART)] if os.path.isdir(self.outbox) else []
                if part and os.path.isdir(os.path.join(self.outbox, part[0], "r")):
                    break  # signing has started: tet-cli now sleeps 30 s before it would sign
                watch.time.sleep(0.1)
            self.assertTrue(part, "signing had started")
        finally:
            os.killpg(p.pid, signal.SIGTERM)  # the watcher and the sleep in its tet-cli, by this group only
            p.wait()
        os.remove(flag)
        half = part[0]
        before = self.snap(half)
        w = self.watcher()  # the next start: that process's work in progress is not this one's
        self.assertEqual(self.lines[1:], [], "nothing is moved or said at start")
        # the stopped one's private folder is never reused: a new one makes the record, the old one is only named
        self.assertEqual(sum(w.one_pass() for _ in range(3)), 1)
        self.assertEqual(sorted(set(ln for ln in self.lines[1:] if not ln.startswith("signed: "))), [self.working_line(half)])
        self.assertEqual(self.snap(half), before, "named, never moved, removed or added to")
        self.assertEqual(os.listdir(os.path.join(self.outbox, half, "r")), [], "and nothing was put in it")
        k = len(self.lines)
        self.assertEqual(sum(self.watcher().one_pass() for _ in range(3)), 0, "and not again after another restart")
        self.assertEqual(sorted(set(ln for ln in self.lines[k:] if not ln.startswith("watching "))), [self.working_line(half)],
                         "nor is a second signing tried")
        done = [n for n in self.records() if n != half]
        self.assertEqual(done, [f"{jr.hashlib.sha256(LOG).hexdigest()}-a.log"])
        rc, text = jr.check(os.path.join(self.outbox, done[0]))
        self.assertIn("OPERATOR: signed, both halves", text)
        self.assertEqual([ln for ln in self.lines if ln.startswith("signed: ")],
                         [f"signed: a.log sha256 {jr.hashlib.sha256(LOG).hexdigest()} -> {os.path.join(self.outbox, done[0])}"],
                         "signed once, and no second signing was tried")

    def test_an_entry_named_by_the_digest_that_is_not_a_whole_record_is_named_on_a_line(self):
        write(os.path.join(self.logs, "a.log"), LOG)
        squat = f"{jr.hashlib.sha256(LOG).hexdigest()}-x.log"
        os.makedirs(os.path.join(self.outbox, squat))
        w = self.watcher()
        self.assertEqual(sum(w.one_pass() for _ in range(3)), 0)
        self.assertIn(f"not signed: a.log: the outbox holds {squat!r}, which is not a whole record; move it out of the "
                      f"outbox and this log is signed", self.lines)
        os.rmdir(os.path.join(self.outbox, squat))
        self.assertEqual(w.one_pass(), 1)

    def planted_is_not_counted(self, planted):
        """A folder this watcher did not make, under the name the a.log record gets: named, never counted as signed."""
        w = self.watcher()
        self.assertEqual(sum(w.one_pass() for _ in range(3)), 0)
        self.assertIn(f"not signed: {planted!r}: is in the outbox but was not made by this watcher; it is not counted "
                      f"as signed", self.lines)
        self.assertIn(f"not signed: a.log: the outbox holds {planted!r}, which this watcher did not make; it is not "
                      f"counted as signed: move it out of the outbox and this log is signed", self.lines)
        self.assertEqual([ln for ln in self.lines if ln.startswith("signed: ")], [])
        shutil.move(os.path.join(self.outbox, planted), os.path.join(self.t, f"moved-out-{id(self)}"))
        self.assertEqual(w.one_pass(), 1, "moved out: the log is signed")
        self.assertEqual(sum(self.watcher().one_pass() for _ in range(3)), 0, "and once only, after a restart")

    def test_a_planted_folder_with_a_valid_looking_name_and_every_file_is_not_counted_as_signed(self):
        write(os.path.join(self.logs, "a.log"), LOG)
        planted = f"{jr.hashlib.sha256(LOG).hexdigest()}-a.log"
        os.makedirs(os.path.join(self.outbox, planted))
        for f in sorted(jr.OWN_FILES) + ["a.log"]:
            write(os.path.join(self.outbox, planted, f), b"fake")
        self.planted_is_not_counted(planted)

    def test_a_real_record_copied_in_under_its_own_name_is_not_counted_as_signed(self):
        # a genuine record, signed by the same notebook through another watcher and outbox, copied into this one
        other = os.path.join(os.path.dirname(self.outbox), "other-outbox")
        write(os.path.join(self.logs, "a.log"), LOG)
        w = watch.Watcher(self.logs, self.A, other, out=lambda s: None)
        self.assertEqual(sum(w.one_pass() for _ in range(2)), 1)
        w.close()
        (real,) = [n for n in os.listdir(other) if not n.startswith(".")]
        shutil.copytree(os.path.join(other, real), os.path.join(self.outbox, real))
        self.assertEqual(jr.check(os.path.join(self.outbox, real))[0], 1, "the copy checks as the operator's")
        self.planted_is_not_counted(real)

    def test_a_log_on_the_list_is_not_signed_again_after_its_record_is_moved_out(self):
        write(os.path.join(self.logs, "a.log"), LOG)
        w = self.watcher()
        self.assertEqual(sum(w.one_pass() for _ in range(2)), 1)
        (rec,) = self.records()
        shutil.move(os.path.join(self.outbox, rec), os.path.join(self.t, f"sent-{id(self)}"))  # handed over
        self.assertEqual(sum(w.one_pass() for _ in range(3)), 0, "the list remembers it, not the outbox")
        self.assertEqual(sum(self.watcher().one_pass() for _ in range(3)), 0, "also after a restart")
        self.assertEqual(self.records(), [])

    def test_the_list_changed_by_one_byte_is_said_and_signing_stops_until_a_person_looks(self):
        write(os.path.join(self.logs, "a.log"), LOG)
        w = self.watcher()
        self.assertEqual(sum(w.one_pass() for _ in range(2)), 1)
        path = os.path.normpath(self.outbox) + ".watcher-list.json"
        with open(path, "rb") as f:
            b = f.read()
        # one byte of the base64 payload, chosen so the list still parses as a list for this outbox: only the
        # signature can tell
        env = jr.json.loads(b)
        payload = jr.base64.b64decode(env["payload"])
        bad = None
        for i in range(len(payload)):
            if payload[i:i + 1] in b"0123456789abcdef" and bad is None:
                for c in b"0123456789abcdef":
                    q = payload[:i] + bytes([c]) + payload[i + 1:]
                    if q != payload and watch.list_problem(q, watch.os.path.realpath(self.outbox)) is None:
                        nb = b.replace(env["payload"].encode(), jr.base64.b64encode(q))
                        if sum(x != y for x, y in zip(nb, b)) == 1 and len(nb) == len(b):
                            bad = nb
                            break
        self.assertIsNotNone(bad, "a one-byte change that still parses was found")
        write(path, bad)
        write(os.path.join(self.logs, "b.log"), LOG.replace(b"J-1", b"J-2"))
        self.assertEqual(sum(w.one_pass() for _ in range(3)), 0)
        stop = (f"outbox: the list of records this watcher signed ({path}) was changed since this watcher wrote it; "
                f"nothing more is signed until a person looks at the outbox and the list, then restarts the watcher")
        self.assertEqual(self.lines.count(stop), 1, "said once")
        self.lines.clear()
        w2 = self.watcher()  # a restart does not take the changed list either
        self.assertEqual(sum(w2.one_pass() for _ in range(3)), 0)
        self.assertEqual(self.lines[1:], [f"outbox: the list of records this watcher signed ({path}) is not one this "
                                          f"watcher signed (the list: ed25519 signature verification failed: "
                                          f"Ed25519Failed); nothing more is signed until a person looks at the outbox "
                                          f"and the list, then restarts the watcher"])
        self.assertEqual(len([n for n in self.records() if not n.startswith(".")]), 1, "b.log was never signed")
        with open(path, "rb") as f:
            self.assertEqual(f.read(), bad, "the changed list is left for the person to look at")

    def test_a_list_nested_too_deep_is_refused_at_start_not_a_crash(self):
        # a payload no JSON reader can take whole; the signature is checked before it is read as a list
        path = os.path.normpath(self.outbox) + ".watcher-list.json"
        env = {"payload": jr.base64.b64encode(b"[" * 200000).decode(), "payloadType": watch.LIST_TYPE,
               "signatures": [{"keyid": "tet-ed25519:" + "0" * 64, "sig": "AA=="}]}
        write(path, jr.json.dumps(env).encode())
        w = self.watcher()
        self.assertEqual(self.lines[1:], [f"outbox: the list of records this watcher signed ({path}) is not one this "
                                          f"watcher signed (the list: tet-cli agent verify refused it); nothing more is "
                                          f"signed until a person looks at the outbox and the list, then restarts the "
                                          f"watcher"])
        write(os.path.join(self.logs, "a.log"), LOG)
        self.assertEqual(sum(w.one_pass() for _ in range(3)), 0)

    def test_signing_stops_inside_the_pass_that_reaches_the_bound(self):
        old, watch.MAX_RECORDS = watch.MAX_RECORDS, 1
        self.addCleanup(setattr, watch, "MAX_RECORDS", old)
        for i in range(3):
            write(os.path.join(self.logs, f"l{i}.log"), LOG.replace(b"J-1", f"J-{i}".encode()))
        w = self.watcher()
        self.assertEqual(w.one_pass(), 0)
        self.assertEqual(w.one_pass(), 1, "the pass stops at the bound, not after every log")
        self.assertEqual(sum(w.one_pass() for _ in range(2)), 0)
        self.assertEqual(len([ln for ln in self.lines if "the bound of this sketch" in ln]), 1)

    def test_a_list_not_written_when_the_bound_stops_signing_is_written_on_the_next_pass(self):
        old, watch.MAX_RECORDS = watch.MAX_RECORDS, 1
        self.addCleanup(setattr, watch, "MAX_RECORDS", old)
        for i in range(2):
            write(os.path.join(self.logs, f"l{i}.log"), LOG.replace(b"J-1", f"J-{i}".encode()))
        w = self.watcher()
        real, fails = w.write_list, [True]
        w.write_list = lambda: False if fails and fails.pop() else real()
        w.one_pass()
        self.assertEqual(w.one_pass(), 1)
        self.assertFalse(os.path.exists(w.list_path), "the first write of the list failed")
        w.one_pass()
        self.assertTrue(os.path.exists(w.list_path), "the list is written on the next pass, though signing has stopped")
        again = self.watcher()
        self.assertEqual(len(again.listed), 1)
        self.assertEqual(sum(again.one_pass() for _ in range(3)), 0, "a restart still holds the bound")

    def test_a_second_watcher_on_the_same_outbox_is_refused_at_start(self):
        self.watcher()
        with self.assertRaises(SystemExit) as e:
            watch.Watcher(self.logs, self.A, self.outbox, out=self.lines.append)
        self.assertEqual(str(e.exception), f"{self.outbox}: another watcher is already using this outbox; stop it first "
                                           f"(one watcher per outbox)")

    def test_a_log_under_a_name_not_taken_or_a_link_gets_one_line_each(self):
        for n in ("Job 1.log", "a.LOG", "x" * 101 + ".log", "\u00e9t\u00e9.log"):
            write(os.path.join(self.logs, n), LOG)
        os.symlink(os.path.join(self.t, "nowhere.log"), os.path.join(self.logs, "l.log"))
        w = self.watcher()
        self.assertEqual(sum(w.one_pass() for _ in range(3)), 0)
        rule = ("a log name is letters a-z or A-Z, digits, '.', '_' or '-', at most 100 characters, ending in .log; "
                "rename it to be signed")
        got = sorted(ln for ln in self.lines if ln.startswith("not signed: "))
        self.assertEqual(got, sorted([f"not signed: {n!r}: {rule}" for n in os.listdir(self.logs) if n != "l.log"]
                                     + ["not signed: 'l.log': is a link; only a plain file is signed"]), "once each")

    def test_a_half_made_folder_with_a_name_too_long_to_move_is_named_and_the_watcher_starts(self):
        os.makedirs(self.outbox)
        long = watch.PART + "z" * 240
        os.makedirs(os.path.join(self.outbox, long))
        w = self.watcher()
        self.assertEqual(sum(w.one_pass() for _ in range(2)), 0)
        self.assertEqual(self.lines[1:], [self.working_line(long)], "named once, at the first pass")
        self.assertEqual(self.records(), [long])

    def test_a_working_name_entry_planted_before_start_is_named_and_never_touched(self):
        # the exact working name the watcher would make a.log's record under, with a file in it
        write(os.path.join(self.logs, "a.log"), LOG)
        os.makedirs(self.outbox)
        planted = f"{watch.PART}{jr.hashlib.sha256(LOG).hexdigest()}-a.log"
        os.makedirs(os.path.join(self.outbox, planted))
        write(os.path.join(self.outbox, planted, "record.bin"), b"planted")
        before = self.snap(planted)
        w = self.watcher()
        self.assertEqual(self.lines[1:], [], "nothing is moved or said at start")
        self.assertEqual(sum(w.one_pass() for _ in range(3)), 0)
        self.assertEqual(sorted(set(self.lines[1:])), sorted([self.working_line(planted), self.held_line("a.log", planted)]))
        self.assertEqual(self.snap(planted), before)
        self.assertEqual(self.records(), [planted])
        shutil.move(os.path.join(self.outbox, planted), os.path.join(self.t, f"moved-out-{id(self)}"))
        self.assertEqual(w.one_pass(), 1, "moved out: the log is signed")
        self.assertEqual(sum(self.watcher().one_pass() for _ in range(3)), 0, "and once only, after a restart")

    def test_working_name_entries_planted_during_a_pass_are_named_and_never_touched(self):
        # while a.log is being signed, another program makes b.log's working name and one for no log at all
        log_b = LOG.replace(b"J-1", b"J-2")
        write(os.path.join(self.logs, "a.log"), LOG)
        write(os.path.join(self.logs, "b.log"), log_b)
        w = self.watcher()
        self.assertEqual(w.one_pass(), 0)
        b_work = f"{watch.PART}{jr.hashlib.sha256(log_b).hexdigest()}-b.log"
        other = f"{watch.PART}{'0' * 64}-other.log"
        self.plant_during_make(b_work, other)
        self.assertEqual(w.one_pass(), 1, "a.log is signed; b.log is not")
        self.assertEqual([ln for ln in self.lines if ln.startswith("not signed: ")], [self.held_line("b.log", b_work)])
        before = {n: self.snap(n) for n in (b_work, other)}
        del self.lines[:]
        self.assertEqual(sum(w.one_pass() for _ in range(2)), 0)
        self.assertEqual(sorted(set(self.lines)),
                         sorted([self.working_line(b_work), self.working_line(other), self.held_line("b.log", b_work)]))
        self.assertEqual({n: self.snap(n) for n in before}, before)
        self.assertEqual(len([n for n in self.records() if not n.startswith(watch.PART)]), 1)

    def test_an_entry_planted_under_the_records_name_during_signing_is_not_replaced(self):
        write(os.path.join(self.logs, "a.log"), LOG)
        final = f"{jr.hashlib.sha256(LOG).hexdigest()}-a.log"
        w = self.watcher()
        self.assertEqual(w.one_pass(), 0)
        self.plant_during_make(final)  # an empty folder: a rename over it would remove it without a word
        self.assertEqual(w.one_pass(), 0)
        self.assertEqual([ln for ln in self.lines if ln.startswith(("signed: ", "not signed: "))],
                         [self.held_line("a.log", final)])
        self.assertEqual(os.listdir(os.path.join(self.outbox, final)), [], "the planted folder is still there, empty")
        self.assertEqual(self.records(), [final], "and the record made for it is cleared from its private folder")

    # Swaps of the private folder a record is made in. Each one is done through a hook at the named moment, as
    # another program running beside the watcher would; the record must land whole, and the swapped-in entry
    # must be left exactly as it was: never written into, renamed, removed or followed.

    def private(self):
        (n,) = [n for n in os.listdir(self.outbox) if n.startswith(watch.PART)]
        return n

    def hook(self, owner, attr, before=None, after=None):
        real = getattr(owner, attr)
        def f(*a, **k):
            setattr(owner, attr, real)
            if before:
                before(*a)
            r = real(*a, **k)
            if after:
                after(*a)
            return r
        setattr(owner, attr, f)
        self.addCleanup(setattr, owner, attr, real)

    def swap_for_link(self):
        """The private folder moved out of the outbox and a link to a folder outside put under its name."""
        n, away, outside = self.private(), os.path.join(self.t, f"away-{id(self)}"), os.path.join(self.t, f"outside-{id(self)}")
        os.rename(os.path.join(self.outbox, n), away)
        os.makedirs(outside)
        os.symlink(outside, os.path.join(self.outbox, n))
        return n, away, outside

    def assert_record_whole(self, final):
        self.assertEqual(sorted(os.listdir(os.path.join(self.outbox, final))), sorted(jr.OWN_FILES | {"a.log"}))
        rc, text = jr.check(os.path.join(self.outbox, final))
        self.assertIn("OPERATOR: signed, both halves", text)
        self.assertIn((jr.hashlib.sha256(LOG).hexdigest(), "a.log"), self.w.listed)

    def test_the_private_folder_swapped_for_a_link_before_signing_gets_nothing_written_through_the_link(self):
        write(os.path.join(self.logs, "a.log"), LOG)
        final = f"{jr.hashlib.sha256(LOG).hexdigest()}-a.log"
        w = self.watcher()
        self.assertEqual(w.one_pass(), 0)
        got = []
        self.hook(watch.jr, "make", before=lambda *a: got.append(self.swap_for_link()))
        self.assertEqual(w.one_pass(), 1, "made through the handle, so the swap does not stop it")
        (n, away, outside), = got
        self.assert_record_whole(final)
        self.assertEqual(os.listdir(outside), [], "nothing was written through the link")
        self.assertTrue(os.path.islink(os.path.join(self.outbox, n)), "the link is left, not removed")
        self.assertEqual(os.listdir(away), [], "the moved-away private folder is empty")
        self.assertIn(f"outbox: the private folder {n!r} this watcher made could not be cleared (its name in the outbox "
                      f"is now another entry's); it is left and named on the next pass", self.lines)

    def test_the_private_folder_swapped_during_signing_and_a_file_planted_where_the_tools_write_stay_out(self):
        write(os.path.join(self.logs, "a.log"), LOG)
        final = f"{jr.hashlib.sha256(LOG).hexdigest()}-a.log"
        w = self.watcher()
        self.assertEqual(w.one_pass(), 0)
        got = []
        def planted(d, log, rec, record, env, ed, ml, out):
            write(os.path.join(out, "PLANTED-EXTRA"), b"not the watcher's")
        self.hook(watch.jr, "write_folder", before=lambda *a: got.append(self.swap_for_link()), after=planted)
        self.assertEqual(w.one_pass(), 1)
        (n, away, outside), = got
        self.assert_record_whole(final)  # exactly the files make writes: the planted one is not among them
        self.assertEqual(os.listdir(outside), [], "nothing was written through the link")
        self.assertTrue(os.path.islink(os.path.join(self.outbox, n)))

    def test_a_failure_after_the_private_folder_was_swapped_removes_nothing_of_a_persons(self):
        write(os.path.join(self.logs, "a.log"), LOG)
        w = self.watcher()
        self.assertEqual(w.one_pass(), 0)
        names = []
        def swap_and_fail(*a):
            n = self.private()
            names.append(n)
            os.rename(os.path.join(self.outbox, n), os.path.join(self.t, f"away-{id(self)}"))
            os.makedirs(os.path.join(self.outbox, n))
            write(os.path.join(self.outbox, n, "PERSONS-FILE"), b"x")
            raise jr.Refused("simulated failure after the swap")
        self.hook(watch.jr, "write_folder", before=swap_and_fail)
        self.assertEqual(w.one_pass(), 0)
        (n,) = names
        self.assertIn("not signed: a.log: simulated failure after the swap", self.lines)
        self.assertTrue(os.path.isdir(os.path.join(self.outbox, n)), "the person's folder is not removed")
        self.assertEqual(os.listdir(os.path.join(self.outbox, n)), ["PERSONS-FILE"], "the person's folder is untouched")
        self.assertEqual(self.records(), [n])

    def test_the_record_swapped_inside_its_private_folder_before_the_move_is_not_moved(self):
        write(os.path.join(self.logs, "a.log"), LOG)
        w = self.watcher()
        self.assertEqual(w.one_pass(), 0)
        names = []
        def swap_record():
            n = self.private()
            names.append(n)
            os.rename(os.path.join(self.outbox, n, "r"), os.path.join(self.t, f"made-{id(self)}"))
            os.makedirs(os.path.join(self.outbox, n, "r"))
            write(os.path.join(self.outbox, n, "r", "PERSONS-FILE"), b"x")
        real_lstat = watch.os.lstat
        def lstat(p, *a, dir_fd=None):  # the swap lands between the record's last write and the check before the move
            if p == "r" and dir_fd is not None and not names:
                swap_record()
            return real_lstat(p, *a, dir_fd=dir_fd)
        with unittest.mock.patch.object(watch.os, "lstat", lstat):
            self.assertEqual(w.one_pass(), 0)
        (n,) = names
        self.assertIn("not signed: a.log: the record could not be moved into the outbox (the record was replaced inside "
                      "its private folder); tried again next pass", self.lines)
        self.assertEqual(os.listdir(os.path.join(self.outbox, n, "r")), ["PERSONS-FILE"], "the swapped-in folder is untouched")
        self.assertEqual(self.records(), [n], "nothing was moved into the outbox")

    def test_a_folder_swapped_in_between_making_and_opening_the_private_folder_is_let_go_untouched(self):
        write(os.path.join(self.logs, "a.log"), LOG)
        w = self.watcher()
        self.assertEqual(w.one_pass(), 0)
        names = []
        real_mkdir = watch.os.mkdir
        def mkdir(p, mode=0o777, *, dir_fd=None):
            real_mkdir(p, mode, dir_fd=dir_fd)
            if p.startswith(watch.PART) and not names:  # another program's empty folder under the same name
                names.append(p)
                os.rename(os.path.join(self.outbox, p), os.path.join(self.t, f"made-{id(self)}"))
                real_mkdir(os.path.join(self.outbox, p), 0o755)
        with unittest.mock.patch.object(watch.os, "mkdir", mkdir):
            self.assertEqual(w.one_pass(), 0)
        (n,) = names
        self.assertIn("not signed: a.log: the private folder to make its record in was replaced between being made and "
                      "being opened; tried again next pass", self.lines)
        self.assertEqual(self.records(), [n], "the swapped-in folder is still there, and nothing else is")
        self.assertEqual(os.listdir(os.path.join(self.outbox, n)), [])

    def swap_private_folder_before_open(self, mode, plant):
        """One pass in which the first private folder is replaced, right after mkdir, by another program's folder."""
        write(os.path.join(self.logs, "a.log"), LOG)
        w = self.watcher()
        self.assertEqual(w.one_pass(), 0)
        names = []
        real_mkdir = watch.os.mkdir
        def mkdir(p, mode_=0o777, *, dir_fd=None):
            real_mkdir(p, mode_, dir_fd=dir_fd)
            if p.startswith(watch.PART) and not names:
                names.append(p)
                os.rename(os.path.join(self.outbox, p), os.path.join(self.t, f"made-{id(self)}"))
                real_mkdir(os.path.join(self.outbox, p), mode)
                os.chmod(os.path.join(self.outbox, p), mode)
                if plant:
                    write(os.path.join(self.outbox, p, "theirs"), b"theirs")
        with unittest.mock.patch.object(watch.os, "mkdir", mkdir):
            signed = w.one_pass()
        (n,) = names
        return signed, n

    def test_a_non_empty_0700_folder_swapped_in_before_the_private_folder_is_opened_is_let_go_untouched(self):
        signed, n = self.swap_private_folder_before_open(0o700, plant=True)
        self.assertEqual(signed, 0)
        self.assertIn("not signed: a.log: the private folder to make its record in was replaced between being made and "
                      "being opened; tried again next pass", self.lines)
        self.assertEqual(self.records(), [n], "the swapped-in folder is still there, and nothing else is")
        self.assertEqual(os.listdir(os.path.join(self.outbox, n)), ["theirs"])

    def test_known_limit_an_empty_0700_folder_of_the_same_user_swapped_in_before_open_is_used(self):
        # Pins the README's "Not defended" line: no call makes and opens a folder in one step, so this swap is unseen.
        signed, n = self.swap_private_folder_before_open(0o700, plant=False)
        self.assertEqual(signed, 1, "the swapped-in folder cannot be told apart from the private one")
        self.assertNotIn(n, os.listdir(self.outbox), "it is removed after the move, as the README says")

    def test_a_record_changed_in_its_private_folder_after_it_was_written_is_not_moved(self):
        write(os.path.join(self.logs, "a.log"), LOG)
        w = self.watcher()
        self.assertEqual(w.one_pass(), 0)
        real_listdir, done = watch.os.listdir, []
        def listdir(p="."):  # the read-back lists the folder first: the change lands just before it
            if isinstance(p, int) and not done and "sig-operator.json" in real_listdir(p):
                done.append(p)
                fd = os.open("record.bin", os.O_WRONLY | os.O_TRUNC, dir_fd=p)
                os.write(fd, b"changed")
                os.close(fd)
            return real_listdir(p)
        with unittest.mock.patch.object(watch.os, "listdir", listdir):
            self.assertEqual(w.one_pass(), 0)
        self.assertTrue(done)
        self.assertIn("not signed: a.log: the record read back from its private folder holds other files or bytes than "
                      "the ones written", self.lines)
        self.assertEqual(self.records(), [], "nothing moved, and the private folder is cleared")
        self.assertEqual(w.one_pass(), 1, "the next pass makes it again")

    def test_an_entry_planted_under_the_records_name_just_before_the_move_is_not_replaced(self):
        write(os.path.join(self.logs, "a.log"), LOG)
        final = f"{jr.hashlib.sha256(LOG).hexdigest()}-a.log"
        w = self.watcher()
        self.assertEqual(w.one_pass(), 0)
        self.hook(watch, "move_no_replace", before=lambda *a: os.makedirs(os.path.join(self.outbox, final)))
        self.assertEqual(w.one_pass(), 0)
        self.assertEqual([ln for ln in self.lines if ln.startswith(("signed: ", "not signed: "))], [self.held_line("a.log", final)])
        self.assertEqual(os.listdir(os.path.join(self.outbox, final)), [], "the planted folder is still there, empty")
        self.assertEqual(self.records(), [final])
        os.rmdir(os.path.join(self.outbox, final))  # a person looks and moves it out
        self.assertEqual(w.one_pass(), 1)
        self.assert_record_whole(final)

    def test_an_entry_that_differs_from_a_listed_record_only_in_its_separator_is_named(self):
        write(os.path.join(self.logs, "a.log"), LOG)
        d = jr.hashlib.sha256(LOG).hexdigest()
        w = self.watcher()
        self.assertEqual(sum(w.one_pass() for _ in range(2)), 1)
        for n in (f"{d}_a.log", f"{d}Xa.log"):
            os.makedirs(os.path.join(self.outbox, n))
        del self.lines[:]
        self.assertEqual(w.one_pass(), 0)
        self.assertEqual(sorted(self.lines), sorted(f"not signed: {n!r}: is in the outbox but was not made by this watcher; "
                                                    f"it is not counted as signed" for n in (f"{d}_a.log", f"{d}Xa.log")))

    def test_an_outbox_name_that_is_not_text_is_printed_escaped_and_does_not_stop_the_watcher(self):
        # a file system that keeps any bytes (Linux ext4) can hold an outbox name that is not UTF-8; print() of it raw
        # raises UnicodeEncodeError, which no pass catches. Whether this disk takes such a name is checked first.
        os.makedirs(self.outbox)
        bad = os.fsencode(watch.PART) + b"\xff"
        try:
            os.makedirs(os.path.join(os.fsencode(self.outbox), bad))
        except OSError:
            self.skipTest("this file system refuses names that are not UTF-8")
        printed = []
        w = watch.Watcher(self.logs, self.A, self.outbox, out=lambda s: (s.encode("utf-8"), printed.append(s)))
        try:
            w.one_pass()
        finally:
            w.close()
        self.assertEqual(len(printed), 2)
        self.assertIn(repr(os.fsdecode(bad)), printed[1])

    def test_an_outbox_name_that_is_not_text_is_printed_escaped_where_the_disk_refuses_such_names(self):
        # Stand-in for the test above where it skips (APFS): only the outbox listing is replaced, by the name a Linux
        # listing returns for those bytes; the line that names it must print it escaped.
        # The real variant is the test above, run by CI on Linux.
        bad = os.fsdecode(os.fsencode(watch.PART) + b"\xff")
        printed = []
        w = watch.Watcher(self.logs, self.A, self.outbox, out=printed.append)
        real = os.scandir
        fake = lambda p: contextlib.nullcontext([types.SimpleNamespace(name=bad)])
        try:
            with unittest.mock.patch.object(watch.os, "scandir", lambda p: fake(p) if p == w.obox else real(p)):
                w.one_pass()
        finally:
            w.close()
        self.assertEqual(printed[1:], [self.working_line(bad)])

    def test_the_bounds_the_readme_names_are_the_ones_used(self):
        with open(os.path.join(HERE, "README.md")) as f:
            readme = f.read()
        self.assertEqual((jr.nb.CLI_TIMEOUT, jr.BUILD_TIMEOUT, watch.DEFAULT_MAX), (120, 60, 50))
        self.assertIn("(tet-cli, 120 s) or page builder (node, 60 s)", readme)
        self.assertIn("At most `--max-per-pass` files (default 50)", readme)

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
