#!/usr/bin/env python3
"""Tests of own_log.py on the real path: real tet-cli signatures through the machine notebook, one log file
of each shape the repository has a sample of, and for each one a copy with ONE byte changed that the check
must refuse for that chunk.

    TET_CLI=/path/to/tet-cli python3 prep/demos/operator-kit-v0/test_own_log.py

The samples. Text: the kit's own made-up job log (kit.job_log). PX4 ULog: robot-sim/px4/fixtures. MCAP:
fixtures/ros2-circle-1s.mcap, written by robot-sim/mcap/gen.py (branch demo/mcap-signer-v4, ad958750) with
--seconds 1. CSV and JSON lines: no sample of either is in the repository, so both are written here from
the PX4 fixture's message list (offset, type, length of each message), with the csv and json modules. A
ROS 2 bag folder: none is in the repository either; the folder test holds the MCAP sample only.
"""

import contextlib
import csv
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import own_log  # noqa: E402

kit, ulog = own_log.kit, own_log.ulog
ULG = os.path.join(HERE, "..", "robot-sim", "px4", "fixtures", "px4-sitl-excerpt.ulg")
MCAP = os.path.join(HERE, "fixtures", "ros2-circle-1s.mcap")
NAMES = ["--job", "WO 1182", "--robot", "crawler 2", "--site", "Plant T-3"]


def read(p):
    with open(p, "rb") as f:
        return f.read()


def message_rows():
    buf = read(ULG)
    return [(off, t, len(body)) for off, t, body in ulog.messages(buf)]


def csv_sample():
    out = io.StringIO(newline="")
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["offset", "type", "length"])
    w.writerows(message_rows())
    return out.getvalue().encode()


def jsonl_sample():
    return "".join(json.dumps({"offset": o, "type": t, "length": n}) + "\n" for o, t, n in message_rows()).encode()


def run(argv, ask=None):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = own_log.main(argv, ask=ask)
    return rc, out.getvalue()


class OwnLog(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="own-log-test-")
        self.n = 0

    def tearDown(self):
        shutil.rmtree(self.t)

    def robot(self):
        self.n += 1
        d = os.path.join(self.t, f"robot{self.n}")
        kit.notebook(["init", "--dir", d])
        pin = os.path.join(self.t, f"robot{self.n}.pin")
        shutil.copy(os.path.join(d, "device.pin"), pin)
        return d, pin

    def file(self, name, data):
        p = os.path.join(self.t, name)
        with open(p, "wb") as f:
            f.write(data)
        return p

    def sign(self, path, names=NAMES):
        d, pin = self.robot()
        pkg = os.path.join(self.t, f"pkg{self.n}")
        rc, out = run(["sign", path, pkg, "--robot-dir", d] + names)
        self.assertEqual(rc, 0, out)
        return pkg, pin, out

    def flip(self, pkg, at):
        p = os.path.join(pkg, "own.log")
        b = bytearray(read(p))
        b[at] ^= 0x01
        with open(p, "wb") as f:
            f.write(b)

    def shape_and_flip(self, path, shape, read_note):
        pkg, pin, out = self.sign(path)
        self.assertIn(f"  shape: {shape} ({read_note}", out)
        self.assertIn(own_log.limits_line(), out)
        self.assertIn("Does not show:\n  that the log is complete", out)
        self.assertEqual(read(os.path.join(pkg, "own.log")), read(path))  # the bytes as given, nothing added
        verdict, problems, head = own_log.check(pkg, pin)
        self.assertEqual((verdict, problems), ("VALID", []))
        self.assertEqual((head["job"], head["robot"], head["site"], head["shape"]), ("WO 1182", "crawler 2", "Plant T-3", shape))
        self.flip(pkg, len(read(path)) // 2)
        verdict, problems, _ = own_log.check(pkg, pin)
        self.assertEqual(verdict, "INVALID")
        n = len(read(path))
        self.assertIn(f"chunk 0: bytes 0 to {n} of own.log are not the signed ones", problems)

    def test_text_log_is_read_as_text_and_a_changed_byte_is_refused(self):
        self.shape_and_flip(self.file("job.log", kit.job_log()), "text", f"read as text: {len(kit.job_log().splitlines())} lines")

    def test_csv_log_is_read_as_csv_and_a_changed_byte_is_refused(self):
        rows = len(message_rows()) + 1
        self.shape_and_flip(self.file("job.csv", csv_sample()), "CSV", f"read as CSV: {rows} rows of 3 fields")

    def test_json_lines_log_is_read_as_json_lines_and_a_changed_byte_is_refused(self):
        n = len(message_rows())
        self.shape_and_flip(self.file("job.jsonl", jsonl_sample()), "JSON lines", f"read as JSON lines: {n} lines")

    def test_px4_ulog_is_read_as_ulog_and_a_changed_byte_is_refused(self):
        self.shape_and_flip(ULG, "PX4 ULog", f"read as PX4 ULog: {len(message_rows())} whole messages")

    def test_mcap_is_signed_as_bytes_not_read_and_a_changed_byte_is_refused(self):
        self.shape_and_flip(MCAP, "bytes", own_log.NOT_READ)

    def test_a_cut_ulog_is_still_signed_as_bytes_not_refused(self):
        self.shape_and_flip(self.file("cut.ulg", read(ULG)[:-1]), "bytes", own_log.NOT_READ)

    def test_a_folder_such_as_a_ros2_bag_gets_one_sentence_naming_the_file_to_give(self):
        bag = os.path.join(self.t, "bag")
        os.makedirs(bag)
        shutil.copy(MCAP, bag)
        d, _ = self.robot()
        rc, out = run(["sign", bag, os.path.join(self.t, "pkg"), "--robot-dir", d] + NAMES)
        self.assertEqual(rc, 2)
        self.assertEqual(out.splitlines()[0], f"NOT DONE: log {bag}: is a folder, not one file (a ROS 2 bag is a "
                         f"folder); give the one recording file inside it (its .mcap or .db3 file), and the kit "
                         f"signs that file's bytes")
        self.assertFalse(os.path.lexists(os.path.join(self.t, "pkg")))
        pkg, pin, _ = self.sign(os.path.join(bag, os.path.basename(MCAP)))
        self.assertEqual(own_log.check(pkg, pin)[0], "VALID")

    def test_a_file_over_the_bound_gets_one_sentence_and_nothing_is_signed(self):
        big = os.path.join(self.t, "big.log")
        with open(big, "wb") as f:
            f.truncate(own_log.MAX_BYTES + 1)
        d, _ = self.robot()
        rc, out = run(["sign", big, os.path.join(self.t, "pkg"), "--robot-dir", d] + NAMES)
        self.assertEqual(rc, 2)
        self.assertEqual(out.splitlines(), [
            f"NOT DONE: log {big}: is {own_log.MAX_BYTES + 1} bytes, over the {own_log.MAX_BYTES} bytes this version "
            f"signs; sign the log of one shorter job, or tell us the size you need",
            own_log.limits_line()])
        self.assertEqual(os.listdir(os.path.join(d, "records")), [])

    def test_a_file_at_the_bound_is_signed_in_the_most_chunks(self):
        # the printed numbers, written out: a bound read back from own_log would move with it
        self.assertEqual(own_log.limits_line(), "limits: a file of at most 16777216 bytes, in at most 64 chunks of 262144 bytes")
        at = self.file("at.log", b"\x00" * 16777216)
        pkg, pin, out = self.sign(at)
        self.assertIn("in 64 signed chunk(s)", out)
        self.assertEqual(own_log.check(pkg, pin)[:2], ("VALID", []))

    def test_each_name_missing_without_a_terminal_is_one_sentence_naming_its_flag(self):
        path = self.file("job.log", kit.job_log())
        for i, (what, flag, _) in enumerate(own_log.QUESTIONS):
            names = NAMES[:2 * i] + NAMES[2 * i + 2:]
            d, _ = self.robot()
            rc, out = run(["sign", path, os.path.join(self.t, f"none{i}"), "--robot-dir", d] + names)
            self.assertEqual(rc, 2)
            self.assertEqual(out.splitlines()[0], f'NOT DONE: the {what} name is not given; add {flag} "<name>" '
                             f"(the kit never takes it from the file)")
            self.assertEqual(os.listdir(os.path.join(d, "records")), [])

    def test_the_three_questions_are_asked_and_the_answers_signed(self):
        asked = []
        answers = iter(["  WO 77 ", "arm A", "Dock 4"])

        def ask(q):
            asked.append(q)
            return next(answers)
        path = self.file("job.log", kit.job_log())
        d, pin = self.robot()
        pkg = os.path.join(self.t, "asked")
        rc, out = run(["sign", path, pkg, "--robot-dir", d], ask=ask)
        self.assertEqual(rc, 0, out)
        self.assertEqual(asked, [q for _, _, q in own_log.QUESTIONS])
        head = own_log.check(pkg, pin)[2]
        self.assertEqual((head["job"], head["robot"], head["site"]), ("WO 77", "arm A", "Dock 4"))

    def test_a_signed_shape_the_file_does_not_read_as_is_refused(self):
        path = self.file("job.log", kit.job_log())
        real = own_log.shape_of
        own_log.shape_of = lambda buf: ("PX4 ULog", "read as PX4 ULog: 1 whole messages; nothing in them judged")
        try:
            pkg, pin, _ = self.sign(path)
        finally:
            own_log.shape_of = real
        verdict, problems, _ = own_log.check(pkg, pin)
        self.assertEqual(verdict, "INVALID")
        self.assertIn("file record: shape is 'PX4 ULog', the file gives 'text'", problems)

    def test_a_changed_byte_in_a_later_chunk_names_that_chunk_only(self):
        path = self.file("at.log", bytes(range(256)) * (own_log.CHUNK_BYTES * 3 // 256))
        pkg, pin, _ = self.sign(path)
        c = own_log.CHUNK_BYTES
        self.flip(pkg, c + 5)
        verdict, problems, _ = own_log.check(pkg, pin)
        self.assertEqual(verdict, "INVALID")
        self.assertEqual([p for p in problems if p.startswith("chunk ")],
                         [f"chunk 1: bytes {c} to {2 * c} of own.log are not the signed ones"])

    def test_bytes_added_after_the_signed_ones_are_refused(self):
        path = self.file("job.log", kit.job_log())
        pkg, pin, _ = self.sign(path)
        with open(os.path.join(pkg, "own.log"), "ab") as f:
            f.write(b"x")
        verdict, problems, _ = own_log.check(pkg, pin)
        self.assertEqual(verdict, "INVALID")
        n = len(kit.job_log())
        self.assertIn(f"file record: bytes is {n}, the file gives {n + 1}", problems)

    def test_another_robots_pin_is_refused_by_verify(self):
        pkg, _, _ = self.sign(self.file("job.log", kit.job_log()))
        _, other = self.robot()
        verdict, problems, _ = own_log.check(pkg, other)
        self.assertEqual(verdict, "INVALID")
        self.assertTrue(problems)
        self.assertEqual([p for p in problems if not p.startswith("record ")], [])

    def test_more_records_than_the_bound_are_refused_before_any_is_verified(self):
        pkg, pin, _ = self.sign(self.file("job.log", kit.job_log()))
        rec = os.path.join(pkg, "robot-log", "records")
        for i in range(10, 10 + own_log.MAX_CHUNKS + 1):
            shutil.copy(os.path.join(rec, "1.json"), os.path.join(rec, f"{i}.json"))
        rc, out = run(["check", pkg, "--robot-pin", pin])
        self.assertEqual(rc, 2)
        self.assertTrue(out.startswith(f"NOT DONE: package: robot-log holds {own_log.MAX_CHUNKS + 3} records, more "
                                       f"than the {own_log.MAX_CHUNKS + 1} this version checks"), out)

    def test_a_refused_check_prints_names_as_claims_not_as_checked(self):
        pkg, pin, _ = self.sign(self.file("job.log", kit.job_log()))
        self.flip(pkg, 3)
        rc, out = run(["check", pkg, "--robot-pin", pin])
        self.assertEqual(rc, 1)
        self.assertEqual(out.splitlines()[0], "INVALID")
        self.assertIn("what the package claims (not checked, not agreed):\n  job: WO 1182", out)
        self.assertNotIn("checked:\n", out.replace("not checked, not agreed):\n", ""))
        self.assertIn("Shows: nothing; the check did not give VALID\nDoes not show:", out)
        self.assertNotIn(own_log.SHOWS[0], out)

    def signed_with(self, attr, fake):
        """A package whose file record is what `fake` makes it, signed by the robot's key (a signer holding its
        own key can sign any record), so only the check's own reading of the record can refuse it."""
        path = self.file("job.log", kit.job_log())
        real = getattr(own_log, attr)
        setattr(own_log, attr, fake)
        try:
            return self.sign(path)[:2]
        finally:
            setattr(own_log, attr, real)

    def test_a_signed_file_record_with_a_name_that_is_not_text_is_one_line_not_a_traceback(self):
        real = own_log.file_record
        pkg, pin = self.signed_with("file_record", lambda *a: {**real(*a), "job": 5})
        rc, out = run(["check", pkg, "--robot-pin", pin])
        self.assertEqual(rc, 1)
        self.assertEqual(out.splitlines()[:2], ["INVALID", "  record 2: not the file record this version writes"])

    def test_a_signed_file_record_with_a_size_that_is_not_a_whole_number_is_refused(self):
        real = own_log.file_record
        pkg, pin = self.signed_with("file_record", lambda *a: {**real(*a), "bytes": float(real(*a)["bytes"])})
        self.assertEqual(own_log.check(pkg, pin)[:2], ("INVALID", ["record 2: not the file record this version writes"]))

    def test_a_signed_file_record_nested_too_deep_is_one_line_not_a_traceback(self):
        pkg, pin = self.signed_with("canonical", lambda obj: "[" * 200000)
        # its own process, as a firm runs it: a traceback there is output to assert on, not an error of this test
        r = subprocess.run([sys.executable, os.path.join(HERE, "own_log.py"), "check", pkg, "--robot-pin", pin],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertNotIn("Traceback", r.stderr)
        self.assertEqual((r.returncode, r.stdout.splitlines()[:2]),
                         (1, ["INVALID", "  record 2: not the file record this version writes"]))


    def test_a_signed_shape_holding_a_control_character_prints_escaped(self):
        path = self.file("job.log", kit.job_log())
        real = own_log.shape_of
        own_log.shape_of = lambda buf: ("text\x1b[2J", "read\x1b[2J")
        try:
            pkg, pin, _ = self.sign(path)
        finally:
            own_log.shape_of = real
        rc, out = run(["check", pkg, "--robot-pin", pin])
        self.assertEqual(rc, 1)
        self.assertNotIn("\x1b", out)
        self.assertIn("  shape: text\\x1b[2J (read\\x1b[2J)", out)

if __name__ == "__main__":
    unittest.main()
