#!/usr/bin/env python3
"""Tests for the operator kit v0, all through the real notebook.py and tet-cli; nothing mocked.
Every refusal test asserts the exact list of problems, so another check answering instead fails it.

    TET_CLI=/path/to/tet-cli python3 prep/demos/operator-kit-v0/test_kit.py
"""

import contextlib
import hashlib
import io
import itertools
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kit  # noqa: E402

tp = kit.tp

START = b"0 job J-0412 start: tank inspection, site T-3, route R2"
END = b"16700 job J-0412 end"
NOT_ONE_JOB = "handover: job.log does not name one job from its start to its end: "
TEXT_REFUSED = ("job.log: line {} holds {} at character {}; a line ends at a newline (LF) only and holds no other "
                "control, format or separator character, because a reader's screen or tool could split or hide the "
                "line there; refused, also when the log is honest")
FIRST_NOT_START = ("line {}, the first line that mentions a job, is not a start line in the exact form "
                   "'<ms> job <id> start: <text>'")
LAST_NOT_END = "line {}, the last line that mentions a job, is not an end line in the exact form '<ms> job <id> end'"


# Each package's two pins, kept outside every package, as the side that made each key handed them over.
# A copy of the class's template package is checked against the template's pins.
PINS = {}


def pins_for(pkg):
    return PINS.get(pkg, PINS["template"])


def pin_args(pkg):
    r, c = pins_for(pkg)
    return ["--robot-pin", r, "--customer-pin", c]


def check(pkg):
    """kit.check with the package's own outside pins."""
    return kit.check(pkg, *pins_for(pkg))


def new_robot(t, name):
    """A fresh robot device folder, made by notebook.py init, and a copy of its pin kept outside it."""
    d = os.path.join(t, "robots", name)
    os.makedirs(os.path.dirname(d), exist_ok=True)
    kit.notebook(["init", "--dir", d])
    pin = os.path.join(t, "outside-pins", name + ".robot.pin")
    os.makedirs(os.path.dirname(pin), exist_ok=True)
    shutil.copy(os.path.join(d, "device.pin"), pin)
    return d, pin


def make_args(pkg, key=None):
    """The make options for `pkg`: a fresh robot folder and the customer's key file (by default the class's).
    Records the outside pins `pkg` is to be checked against."""
    t = os.path.dirname(pkg)
    robot, robot_pin = new_robot(t, os.path.basename(pkg))
    key, customer_pin = key or CUSTOMER["key"], CUSTOMER["pin"] if key is None else os.path.join(os.path.dirname(key), "device.pin")
    PINS[pkg] = (robot_pin, customer_pin)
    return ["--robot-dir", robot, "--customer-key", key]


@contextlib.contextmanager
def make_signs_any_log():
    """make with its own job.log rules (kit.make_log_problem) turned off: the package is what a signer that does
    not apply them would write, every signature real, so only the check's own rules can refuse it. make's rules
    are tested apart (the make-refusal tests)."""
    real = kit.make_log_problem
    kit.make_log_problem = lambda log: None
    try:
        yield
    finally:
        kit.make_log_problem = real


CUSTOMER = {}
REFUSED = itertools.count()  # a name for each package make is to refuse


def run_check(pkg):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = kit.main(["check", pkg] + pin_args(pkg))
    return rc, out.getvalue()


class Kit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.mkdtemp(prefix="operator-kit-test-")
        cls.made = os.path.join(cls.t, "made")
        customer = os.path.join(cls.t, "customer-keys")
        kit.notebook(["init", "--dir", customer])  # its device.key is the customer's key file
        CUSTOMER.update(key=os.path.join(customer, "device.key"), pin=os.path.join(cls.t, "customer.pin"))
        shutil.copy(os.path.join(customer, "device.pin"), CUSTOMER["pin"])
        with contextlib.redirect_stdout(io.StringIO()):
            assert kit.main(["make", cls.made] + make_args(cls.made)) == 0
        PINS["template"] = PINS[cls.made]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.t)

    def setUp(self):
        self.pkg = tempfile.mkdtemp(prefix="pkg-", dir=self.t)
        os.rmdir(self.pkg)
        shutil.copytree(self.made, self.pkg)

    def path(self, *p):
        return os.path.join(self.pkg, *p)

    def rewrite(self, f, *p):
        with open(self.path(*p), "rb") as h:
            b = h.read()
        with open(self.path(*p), "wb") as h:
            h.write(f(b))

    def robot_party(self):
        with open(self.path("handover", "record.bin"), "rb") as f:
            rec = tp.decode(f.read())
        return tp.party_of(rec, kit.outside_pins(self.pkg, *pins_for(self.pkg))[0])

    def fail_line(self, sig_path, payload_path):
        """What tet-cli agent verify says about this envelope over this payload, as the checks quote it."""
        with open(sig_path, "rb") as f:
            s = f.read()
        with open(payload_path, "rb") as f:
            p = f.read()
        rc, out = kit.nb.verify_bytes(kit.tetcli_path.tet_cli(), kit.CHAIN, s, p, "record")
        self.assertNotEqual(rc, 0)
        return kit.nb.refusal(out)

    # ── the whole story ──

    def test_made_package_is_valid_and_says_it_is_not_anchored(self):
        rc, out = run_check(self.pkg)
        self.assertEqual(rc, 0, out)
        self.assertEqual(out.splitlines()[0], "VALID")
        self.assertIn("CHAIN: not anchored.", out)
        self.assertEqual(check(self.pkg), ([], out.splitlines()[1]))
        # The chain line says the anchor is planned, not built, and names exactly what it needs.
        chain = out.splitlines()[1]
        self.assertTrue(chain.startswith("CHAIN: not anchored. PLANNED (設計中), not built:"), chain)
        for need in ("a running local TET node", "TxV1::FileFee", "POST /tx/submit", "mined",
                     "no tet-cli command signs one yet"):
            self.assertIn(need, chain)
        self.assertIn("The chain anchor is PLANNED (設計中), not built.", out)

    def test_package_holds_every_chunk_and_no_key(self):
        chunks = kit.chunks(kit.job_log())
        self.assertGreaterEqual(len(chunks), 15)
        with open(self.path("handover", "document.txt"), "rb") as f:
            self.assertIn(f"chunks={len(chunks)}\n".encode(), f.read())
        for root, _, files in os.walk(self.pkg):
            self.assertNotIn("device.key", files, root)

    def test_report_names_its_limits(self):
        _, out = run_check(self.pkg)
        shows, not_shows = out.split("What this does NOT show:")
        for must in ("that the job physically happened", "only that these bytes were signed",
                     "NOTHING is anchored in this version", "a local test chain, never a public one",
                     "no public TET node runs today", "test keys", "it is a sketch",
                     "one person made and held both sides' keys",
                     "the job, the company and the customer are made up; there is no real customer"):
            self.assertIn(must, not_shows)
        self.assertNotIn("physically", shows)
        self.assertIn(f"a line of job.log over {kit.MAX_LINE} bytes, a robot log holding more than "
                      f"{kit.MAX_ROBOT_RECORDS} records, or a customer log holding more than {kit.MAX_CUSTOMER_RECORDS}, "
                      f"is refused before it is read further, also when it is honest", not_shows)
        self.assertIn(f"the slowest whole check measured took {kit.WORST_CASE_S} s on the machine this was built on",
                      not_shows)

    def test_readme_says_it_is_made_up_and_one_person_held_both_keys(self):
        """The README says before anything else that no real customer is behind this and that one person
        made both sides' keys, as the checker's own list does."""
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "README.md"), encoding="utf-8") as f:
            before = f.read().split("## ", 1)[0]
        self.assertIn("There is no real customer.", before)
        self.assertIn("One person made and held both sides' keys here", before)

    def test_a_false_story_signed_the_same_way_checks_valid(self):
        """The checker judges bytes and keys, never the world: a log of a job that never ran, signed the
        same way, is VALID, and the report says it does not show the job happened."""
        real = kit.job_log
        kit.job_log = lambda: real().replace(b"tank inspection", b"tank inspection that never ran")
        try:
            pkg = os.path.join(self.t, "false-story")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(kit.main(["make", pkg] + make_args(pkg)), 0)
        finally:
            kit.job_log = real
        rc, out = run_check(pkg)
        self.assertEqual((rc, out.splitlines()[0]), (0, "VALID"))
        self.assertIn("that the job physically happened", out)

    # ── each tamper refused for its own reason ──

    def test_changed_byte_in_the_log_is_refused_for_its_chunk(self):
        chunks = kit.chunks(kit.job_log())
        off, n = chunks[9][0], chunks[9][1]
        self.rewrite(lambda b: b[:off + n // 2] + bytes([b[off + n // 2] ^ 1]) + b[off + n // 2 + 1:], "job.log")
        self.assertEqual(check(self.pkg), (["chunk 9: the bytes in job.log differ from the signed hash"], None))

    def test_bytes_added_after_the_last_chunk_are_refused(self):
        self.rewrite(lambda b: b + b"99999 extra line\n", "job.log")
        self.assertEqual(check(self.pkg), (["chunks: job.log has 17 bytes after the last signed chunk"], None))

    def swap_half(self, target, donor, half):
        """Put the `half` signature of `donor` (same key, another payload: valid, but not over this one)
        into `target`, so that exactly one half is wrong."""
        with open(donor) as f:
            d = json.load(f)
        with open(target) as f:
            t = json.load(f)
        for i, s in enumerate(t["signatures"]):
            if s["keyid"].startswith(half):
                t["signatures"][i] = next(x for x in d["signatures"] if x["keyid"].startswith(half))
        with open(target, "w") as f:
            json.dump(t, f)

    def test_one_swapped_half_of_a_handover_signature_is_refused(self):
        for half in ("tet-ed25519:", "tet-mldsa44:"):
            with self.subTest(half=half):
                self.setUp()
                p = self.robot_party()
                target = self.path("handover", f"sig.{p}.json")
                self.swap_half(target, self.path("robot-log", "records", "1.json.sig.json"), half)
                why = self.fail_line(target, self.path("handover", "record.bin"))
                self.assertIn("ed25519" if half.startswith("tet-ed") else "ml-dsa", why.lower())
                self.assertNotIn("ml-dsa" if half.startswith("tet-ed") else "ed25519", why.lower())
                self.assertEqual(check(self.pkg), ([f"handover: {p}: signature: {why}"], None))

    def test_one_swapped_half_of_a_chunk_signature_is_refused(self):
        for half in ("tet-ed25519:", "tet-mldsa44:"):
            with self.subTest(half=half):
                self.setUp()
                target = self.path("robot-log", "records", "4.json.sig.json")
                self.swap_half(target, self.path("robot-log", "records", "5.json.sig.json"), half)
                why = self.fail_line(target, self.path("robot-log", "records", "4.json"))
                self.assertIn("ed25519" if half.startswith("tet-ed") else "ml-dsa", why.lower())
                self.assertNotIn("ml-dsa" if half.startswith("tet-ed") else "ed25519", why.lower())
                self.assertEqual(check(self.pkg), ([f"robot log: record 4: signature: {why}"], None))

    def test_changed_handover_field_is_refused_by_both_signatures(self):
        def other_summary(b):
            rec = tp.decode(b)
            rec["summary"] = "inspection job J-0412 handed over, no flags"
            return tp.encode(rec)
        self.rewrite(other_summary, "handover", "record.bin")
        p = self.robot_party()
        q = "b" if p == "a" else "a"
        with open(self.path("handover", "record.bin"), "rb") as f:
            rec = tp.decode(f.read())
        why = {x: self.fail_line(self.path("handover", f"sig.{x}.json"), self.path("handover", "record.bin")) for x in "ab"}
        self.assertEqual(check(self.pkg), ([
            f"handover: {p}: signature: {why[p]}", f"handover: {q}: signature: {why[q]}",
            f"handover: {p}: record {rec[p + '.seq']} is not this record",
            f"handover: {q}: record {rec[q + '.seq']} is not this record"], None))

    def test_a_correctly_signed_handover_the_logs_do_not_hold_is_refused_by_the_log_record_check_alone(self):
        """record.bin and both its signatures are valid for the pinned keys, but the two logs hold another record,
        just as validly signed, at the same place: the signatures pass, and only the check of what each log holds
        for the record can answer, once for the robot's log and once for the customer's."""
        pkg = os.path.join(self.t, "logs-hold-another")
        real_make, real_append, dirs, done = tp.make, tp.append, [], []

        def make(robot, customer, agreed, summary, permit=None):
            dirs[:] = [robot, customer]
            return real_make(robot, customer, agreed, summary, permit)

        def append(d, record, sigs, peer_pin):
            if done:
                return
            robot, customer = dirs
            for x in dirs:  # the place is reserved for the package's record; free it for the other one
                os.remove(tp.reservation_path(x))
            agreed = tp.agreed_of(b"another document\n", tp.new_random_value())
            summary = tp.decode(record)["summary"]
            other = real_make(robot, customer, agreed, summary)
            scratch = tempfile.mkdtemp(dir=self.t)
            rec = tp.decode(other)
            other_sigs = {tp.party_of(rec, tp.pin_of(x)): tp.sign(x, other, scratch, tp.pin_of(y), agreed, summary, None)
                          for x, y in ((robot, customer), (customer, robot))}
            real_append(robot, other, other_sigs, tp.pin_of(customer))
            real_append(customer, other, other_sigs, tp.pin_of(robot))
            done.append(other)

        tp.make, tp.append = make, append
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(kit.main(["make", pkg] + make_args(pkg)), 0)
        finally:
            tp.make, tp.append = real_make, real_append
        with open(os.path.join(pkg, "handover", "record.bin"), "rb") as f:
            record = f.read()
        self.assertNotEqual(record, done[0])
        rec, cenv = tp.decode(record), kit.nb.chain_env(os.path.join(pkg, "robot-log"))
        for x in "ab":  # both signatures over the package's record verify against the pinned keys
            with open(os.path.join(pkg, "handover", f"sig.{x}.json"), "rb") as f:
                self.assertIsNone(tp.signature_problem(record, f.read(), (rec[x + ".ed"], rec[x + ".ml"]), cenv))
        p = tp.party_of(rec, kit.nb.PIN_RE.fullmatch(kit.nb.read_file(PINS[pkg][0], 4096).decode()).groups())
        q = "b" if p == "a" else "a"
        self.assertEqual(check(pkg), ([f"handover: {p}: record {rec[p + '.seq']} is not this record",
                                       f"handover: {q}: record {rec[q + '.seq']} is not this record"], None))

    def robot_place_refusal(self, change):
        """check's problems for a hand-over record.bin re-encoded with `change(rec, robot party)` applied."""
        p = self.robot_party()

        def edit(b):
            rec = tp.decode(b)
            change(rec, p)
            return tp.encode(rec)
        self.rewrite(edit, "handover", "record.bin")
        return p, check(self.pkg)

    def test_handover_naming_a_robot_place_past_the_log_is_refused_for_that_place(self):
        """The record names a robot seq past the end of the robot's log: the kit's own judging of the robot's
        place (the two-party check no longer reads the robot log) names it."""
        p, (problems, _) = self.robot_place_refusal(lambda rec, p: rec.update({p + ".seq": "999"}))
        self.assertIn(f"handover: {p}: log ends at record 18, before record 999", problems)

    def test_handover_naming_another_robot_prev_is_refused_for_that_prev(self):
        prev = json.loads(kit.read(self.pkg, "robot-log", "records", "18.json"))["prev"]
        p, (problems, _) = self.robot_place_refusal(lambda rec, p: rec.update({p + ".prev": "0" * 64}))
        self.assertIn(f"handover: {p}: record 18 follows {prev[:16]}, not the 0000000000000000 the record names",
                      problems)

    def test_a_correctly_signed_handover_naming_a_robot_permit_its_log_does_not_cite_is_refused_for_the_permit(self):
        """Both sides correctly sign a record naming a permit held by the robot, and both logs hold that record at
        the place it names, but the robot's log entry cites no permit: signatures, chain, place and hand-over all
        pass, so only the robot-side permit rule can refuse it."""
        pkg, pid = os.path.join(self.t, "robot-permit-not-cited"), "ab" * 16
        real_make, real_sign, real_append, robot = tp.make, tp.sign, tp.append, []

        def make(r, customer, agreed, summary, permit=None):
            robot[:] = [r]
            return real_make(r, customer, agreed, summary, (r, pid))

        def sign(d, record, scratch, peer_pin, agreed, summary, permit):
            return real_sign(d, record, scratch, peer_pin, agreed, summary,
                             ("me" if os.path.samefile(d, robot[0]) else "them", pid))

        def append(d, record, sigs, peer_pin):
            if not os.path.samefile(d, robot[0]):
                return real_append(d, record, sigs, peer_pin)
            run = tp.subprocess.run  # the robot's notebook writes the record without its --permit

            def no_permit(argv, **k):
                return run([x for x in argv if x not in ("--permit", pid)], **k)
            tp.subprocess.run = no_permit
            try:
                return real_append(d, record, sigs, peer_pin)
            finally:
                tp.subprocess.run = run

        tp.make, tp.sign, tp.append = make, sign, append
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(kit.main(["make", pkg] + make_args(pkg)), 0)
        finally:
            tp.make, tp.sign, tp.append = real_make, real_sign, real_append
        with open(os.path.join(pkg, "handover", "record.bin"), "rb") as f:
            rec = tp.decode(f.read())
        p = tp.party_of(rec, kit.nb.PIN_RE.fullmatch(kit.nb.read_file(PINS[pkg][0], 4096).decode()).groups())
        self.assertEqual((rec["permit.party"], rec["permit.id"]), (p, pid))
        self.assertNotIn("permit", json.loads(kit.read(pkg, "robot-log", "records", rec[p + ".seq"] + ".json")))
        self.assertEqual(check(pkg), ([f"handover: {p}: record {rec[p + '.seq']} does not cite permit {pid}"], None))

    def test_changed_document_does_not_open_the_agreed_hash(self):
        self.rewrite(lambda b: b.replace(b"job=J-0412", b"job=J-0413"), "handover", "document.txt")
        self.assertEqual(check(self.pkg),
                         (["handover: the agreed hash does not open to document.txt with random.hex"], None))

    def test_handover_signed_over_another_log_root_is_refused(self):
        """Both sides correctly sign a hand-over whose document names another log root: every signature
        is valid and the agreed hash opens, so only the root binding can refuse it."""
        real = kit.handover_document
        kit.handover_document = lambda job, s, root, n: real(job, s, "0" * 64, n)
        try:
            pkg = os.path.join(self.t, "other-root")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(kit.main(["make", pkg] + make_args(pkg)), 0)
        finally:
            kit.handover_document = real
        self.assertEqual(check(pkg), (["handover: document.txt does not name this job.log and its signed chunks"], None))

    def test_a_package_stripped_of_its_customer_side_is_refused(self):
        """A two-sided package with customer-log and handover removed reads as one signed by the operator only.
        Every remaining signature is valid, and the chunk check passes over the hand-over record, so only the rule
        that such a package's log holds chunks and nothing else can refuse it. With --customer-pin the reader
        who expects both sides is told the package holds no customer side."""
        shutil.rmtree(self.path("customer-log"))
        shutil.rmtree(self.path("handover"))
        robot_pin, customer_pin = pins_for(self.pkg)
        last = max(int(n.split(".")[0]) for n in os.listdir(self.path("robot-log", "records")) if n.endswith(".json")
                   and not n.endswith(".sig.json"))
        self.assertEqual(kit.check(self.pkg, robot_pin, None),
                         ([f"robot log: record {last} is a hand-over, but the package holds no customer-log and no "
                           "handover; a package signed by the operator only holds the chunks and nothing else"], None))
        self.assertEqual(kit.check(self.pkg, robot_pin, customer_pin), ([CUSTOMER_PIN_FOR_ALONE], None))

    def test_a_package_cut_down_to_its_chunks_checks_as_the_operators_alone_and_says_so(self):
        """The two-sided package cut down further: the customer side, the hand-over record and its chain.txt line
        removed. The chunks are signed the same either way, so it checks VALID as the operator's alone, and the
        line under the verdict says that this does not mean the site never countersigned (INSTALL.md, 2a)."""
        shutil.rmtree(self.path("customer-log"))
        shutil.rmtree(self.path("handover"))
        os.remove(self.path("pins", "customer.pin"))
        rec_dir = self.path("robot-log", "records")
        last = max(int(n.split(".")[0]) for n in os.listdir(rec_dir) if n.endswith(".json") and not n.endswith(".sig.json"))
        os.remove(os.path.join(rec_dir, f"{last}.json"))
        os.remove(os.path.join(rec_dir, f"{last}.json.sig.json"))
        with open(self.path("robot-log", "chain.txt"), "rb") as f:
            kept = f.read().splitlines(keepends=True)[:-1]
        with open(self.path("robot-log", "chain.txt"), "wb") as f:
            f.write(b"".join(kept))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = kit.main(["check", self.pkg, "--robot-pin", pins_for(self.pkg)[0]])
        lines = out.getvalue().splitlines()
        self.assertEqual((rc, lines[:2]), (0, [kit.ALONE_VERDICT, "  no countersign in this package does not mean the "
                                              "site never countersigned: " + kit.NOT_NEVER]))

    def test_handover_naming_another_job_than_the_log_is_refused(self):
        """Both sides correctly sign a hand-over whose document names a job the log does not: every
        signature is valid and the agreed hash opens to the document, so only the job binding can
        refuse it. job.log still names J-0412 (job_log's own default id); the document names J-9999."""
        real_job = kit.JOB
        kit.JOB = "J-9999"  # make builds the document and the summary from it
        try:
            pkg = os.path.join(self.t, "other-job")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(kit.main(["make", pkg] + make_args(pkg)), 0)
        finally:
            kit.JOB = real_job
        self.assertIn(b"job J-0412 start", kit.read(pkg, "job.log"))
        self.assertIn(b"job=J-9999", kit.read(pkg, "handover", "document.txt"))
        self.assertEqual(check(pkg),
                         (["handover: document.txt names job J-9999, but job.log is job J-0412"], None))

    def test_a_log_naming_two_jobs_is_refused(self):
        """The robot signs a log in which a second job starts before the first ends; both sides sign a
        hand-over naming the first job. Every signature is valid, so only the one-job rule can refuse it."""
        real = kit.job_log

        def two_jobs():
            log = real()
            return log.replace(b"\n2000 ", b"\n1950 job J-0413 start: other tank\n2000 ", 1)
        kit.job_log = two_jobs
        try:
            pkg = os.path.join(self.t, "two-jobs")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(kit.main(["make", pkg] + make_args(pkg)), 0)
        finally:
            kit.job_log = real
        self.assertIn(b"job J-0413 start", kit.read(pkg, "job.log"))
        n = self.line_no(pkg, b"1950 job J-0413 start: other tank")
        self.assertEqual(check(pkg), ([NOT_ONE_JOB + f"line {n} mentions a job start or end between the "
                                           "job's start line and its end line"], None))

    # ── job.log names one job: the first job line is its exact start, the last its exact end ──

    def make_with_log(self, name, change, job=None):
        """Make a package whose job.log is the honest one changed by `change`, signed by the robot and
        handed over by both sides naming `job` (default J-0412): every signature is valid and the document
        names this job.log, so only the one-job rule can refuse it."""
        real, real_job = kit.job_log, kit.JOB
        kit.job_log = lambda: change(real())
        if job:
            kit.JOB = job  # make builds the document and the summary from it
        try:
            pkg = os.path.join(self.t, name)
            with contextlib.redirect_stdout(io.StringIO()), make_signs_any_log():
                self.assertEqual(kit.main(["make", pkg] + make_args(pkg)), 0)
        finally:
            kit.job_log, kit.JOB = real, real_job
        return pkg

    @staticmethod
    def line_no(pkg, line):
        return kit.read(pkg, "job.log").split(b"\n").index(line) + 1

    @staticmethod
    def no_job(log):
        """The honest log with its start and end lines reworded so that no line mentions a job; every other
        line, every time and the order stay as they are."""
        log = log.replace(START, b"0 tank inspection, site T-3, route R2", 1)
        return log.replace(b"\n" + END + b"\n", b"\n16700 inspection over\n", 1)

    def test_a_signed_log_that_names_no_job_is_refused_for_naming_none(self):
        """A log that names no job at all, signed by a signer that does not apply make's rules, both sides
        handing it over (every signature real, the document naming this log): every check before the job rules
        passes, so only the refusal of a log naming no job can answer."""
        pkg = self.make_with_log("no-job", self.no_job)
        self.assertFalse(any(kit.mentions_a_job(x) for x in kit.read(pkg, "job.log").split(b"\n")))
        self.assertEqual(check(pkg), ([NOT_ONE_JOB + "no line names a job start"], None))

    def test_near_miss_job_lines_around_another_job_are_refused(self):
        """The log's own start and end lines are near misses (a space before the colon, a space after
        'end'); exact lines for J-0413 sit inside; both sides hand over J-0413. The first line that
        mentions a job is not an exact start, so the check refuses it and names line 1."""
        def nested(log):
            log = log.replace(START, b"0 job J-0412 start : tank inspection, site T-3, route R2\n5 job J-0413 start: x", 1)
            return log.replace(b"\n" + END + b"\n", b"\n16600 job J-0413 end\n" + END + b" \n", 1)
        pkg = self.make_with_log("near-miss-nested", nested, job="J-0413")
        self.assertIn(b"\n5 job J-0413 start: x\n", kit.read(pkg, "job.log"))
        self.assertIn(b"job=J-0413", kit.read(pkg, "handover", "document.txt"))
        self.assertEqual(check(pkg), ([NOT_ONE_JOB + FIRST_NOT_START.format(1)], None))

    def test_a_near_miss_start_inside_the_job_is_refused(self):
        """A second job's start with a space before the colon, inside the job, is a mention, not ignored."""
        bad = b"1950 job J-0413 start : other tank"
        pkg = self.make_with_log("near-miss-start", lambda log: log.replace(b"\n2000 ", b"\n" + bad + b"\n2000 ", 1))
        n = self.line_no(pkg, bad)
        self.assertEqual(check(pkg), ([NOT_ONE_JOB + f"line {n} mentions a job start or end between the "
                                           "job's start line and its end line"], None))

    def test_near_miss_end_lines_are_refused(self):
        """The end line with a trailing space, a tab, a CR, or text after 'end' is not the exact end line."""
        for tail in (b" ", b"\t", b"\r", b" ok"):
            with self.subTest(tail=tail):
                pkg = self.make_with_log(f"near-miss-end-{tail.hex()}",
                                         lambda log, tail=tail: log.replace(END + b"\n", END + tail + b"\n", 1))
                n = self.line_no(pkg, END + tail)
                # A CR anywhere in job.log is refused by its own rule, before the job rules read a line.
                want = (TEXT_REFUSED.format(n, "U+000D CR (carriage return)", len(END) + 1) if tail == b"\r" else
                        NOT_ONE_JOB + LAST_NOT_END.format(n))
                self.assertEqual(check(pkg), ([want], None))

    def test_a_near_miss_end_after_the_end_line_is_refused(self):
        """An exact end line followed by a near-miss end line: the LAST job line is what must be exact, so
        the near miss is refused for itself, not passed over for the exact line before it."""
        bad = END + b" "
        pkg = self.make_with_log("end-after-end", lambda log: log.replace(END + b"\n", END + b"\n" + bad + b"\n", 1))
        n = self.line_no(pkg, bad)
        self.assertEqual(check(pkg), ([NOT_ONE_JOB + LAST_NOT_END.format(n)], None))

    def test_a_numbered_job_mention_in_the_middle_of_a_line_is_refused(self):
        """'<ms> job <id> start' written inside a waypoint line, inside the job, is a mention too."""
        bad = b"2000 waypoint 2: reached, 1950 job J-0413 start: other tank"
        pkg = self.make_with_log("midline", lambda log: log.replace(b"\n2000 waypoint 2: reached, wall 2.02 m\n",
                                                                     b"\n" + bad + b"\n", 1))
        n = self.line_no(pkg, bad)
        self.assertEqual(check(pkg), ([NOT_ONE_JOB + f"line {n} mentions a job start or end between the "
                                           "job's start line and its end line"], None))

    def test_the_start_line_is_matched_as_a_whole_line(self):
        """A first line that only CONTAINS an exact start line ('0 note 0 job J-0412 start: ...') is refused:
        the start form must match the whole line, from its first byte to its last."""
        pkg = self.make_with_log("whole-start", lambda log: log.replace(START, b"0 note " + START, 1))
        self.assertEqual(check(pkg), ([NOT_ONE_JOB + FIRST_NOT_START.format(1)], None))

    # ── wherever the word job is followed by an id, it is the start line's id ──
    # Each input below passes every earlier check (the v0c rules judge it VALID), so only this rule refuses it.

    def another_job(self, n, other, start_no, end_no):
        return [NOT_ONE_JOB + f"line {n} names job {other}, another job than the one its start line {start_no} "
                f"and end line {end_no} name"], None

    def test_an_outer_job_split_over_two_lines_around_another_job_is_refused(self):
        """The log's own start is split over two lines ('0 job J-0412' / '1 start: ...') and its end too,
        around exact lines for J-0413; both sides hand over J-0413. Neither outer line mentions a job start
        or end, so the exact J-0413 lines are the first and last; line 1 still names job J-0412."""
        def split(log):
            log = log.replace(START, b"0 job J-0412\n1 start: tank inspection, site T-3, route R2\n"
                                     b"5 job J-0413 start: x", 1)
            return log.replace(b"\n" + END + b"\n", b"\n16600 job J-0413 end\n16700 job J-0412\n16701 done\n", 1)
        pkg = self.make_with_log("split-outer", split, job="J-0413")
        self.assertIn(b"job=J-0413", kit.read(pkg, "handover", "document.txt"))
        self.assertEqual(check(pkg), self.another_job(1, "J-0412", 3,
                                                          self.line_no(pkg, b"16600 job J-0413 end")))

    def test_a_start_line_whose_text_names_another_job_is_refused(self):
        """The exact start line's own text says 'switched to job J-0413 start'; the hand-over names J-0412.
        The line is a whole-line start for J-0412, so only the id after the second 'job' can refuse it."""
        bad = b"0 job J-0412 start: switched to job J-0413 start"
        pkg = self.make_with_log("start-text", lambda log: log.replace(START, bad, 1))
        self.assertEqual(check(pkg), self.another_job(1, "J-0413", 1, self.line_no(pkg, END)))

    def test_a_middle_line_naming_another_job_is_refused(self):
        """'now doing job J-0413' inside the job, with no start or end word, so it is not a job line; the
        hand-over names J-0412. Fails closed: an honest log naming a second job is refused the same way."""
        bad = b"5 now doing job J-0413"
        pkg = self.make_with_log("middle-other", lambda log: log.replace(START, START + b"\n" + bad, 1))
        self.assertEqual(check(pkg), self.another_job(2, "J-0413", 1, self.line_no(pkg, END)))

    def test_an_id_glued_to_the_word_job_is_seen(self):
        """'now doing jobJ-0413': no space between the word job and the id; the hand-over names J-0412."""
        bad = b"5 now doing jobJ-0413"
        pkg = self.make_with_log("glued-id", lambda log: log.replace(START, START + b"\n" + bad, 1))
        self.assertEqual(check(pkg), self.another_job(2, "J-0413", 1, self.line_no(pkg, END)))

    def test_every_word_job_is_judged_also_one_inside_the_id(self):
        """The job's id is the word job itself ('0 job job start: x' ... '16700 job job end'), a middle line
        says 'now doing job job J-0413', and the hand-over names job. Read 'job <id>' by 'job <id>' without
        overlap, every 'job job' is one match and J-0413 is never looked at. Judging every 'job' refuses
        line 1 already: its second 'job' is followed by 'start', another id than the start line's."""
        def change(log):
            log = log.replace(START, b"0 job job start: x\n5 now doing job job J-0413", 1)
            return log.replace(b"\n" + END + b"\n", b"\n16700 job job end\n", 1)
        pkg = self.make_with_log("id-is-job", change, job="job")
        self.assertIn(b"job=job", kit.read(pkg, "handover", "document.txt"))
        self.assertEqual(check(pkg), self.another_job(1, "start", 1, self.line_no(pkg, b"16700 job job end")))

    def test_job_in_log_takes_one_whole_line_start_and_end(self):
        ok = b"0 job A start: x\n5 job A end\n"
        self.assertEqual(kit.job_in_log(ok), "A")
        for bad in (b"0 job A start: x\n5 job B start: y\n9 job A end\n",   # a second job starts
                    b"0 job A end\n5 job A start: x\n",                       # the end before the start
                    b"0 note: job A start\n1 job A end\n",                   # a mention inside a line
                    b"0 job A start: x\n1 job B end\n",                       # start and end differ
                    b"0 job A start: x\n1 job A end\n2 job B start: y\n3 job B end\n"):  # two jobs
            self.assertIsNone(kit.job_in_log(bad), bad)
        # Each of these also names job B after the word job, so the id rule would refuse it too: the reason
        # pins the check that must answer first.
        self.assertEqual(kit.job_and_reason(b"0 job A start: x\n5 job B start: y\n9 job A end\n"),
                         (None, "line 2 mentions a job start or end between the job's start line and its end line"))
        self.assertEqual(kit.job_and_reason(b"0 job A start: x\n1 job B end\n"),
                         (None, "line 2 ends a different job than line 1 starts"))

    # ── the caps: a line of job.log, the records of each side's log ──
    # Each input is signed by the real notebook and tet-cli and handed over by both sides, so every signature is
    # valid; each over-long line also holds what a job rule refuses, so a cap that ran after the job rules, or not
    # at all, would be answered by that rule instead and the exact assertion would fail.

    @staticmethod
    def too_long(no, n):
        return [f"job.log: line {no} is {n} bytes, over the cap of {kit.MAX_LINE} bytes for one line; "
                "a longer line is refused, also an honest one"], None

    def test_a_line_one_byte_over_the_cap_is_refused(self):
        """Line 1 is a near-miss start line (a space before the colon) padded to one byte over the cap."""
        head = b"0 job J-0412 start : "
        bad = head + b"x" * (kit.MAX_LINE + 1 - len(head))
        pkg = self.make_with_log("cap-over-by-one", lambda log: log.replace(START, bad, 1))
        self.assertEqual(len(kit.read(pkg, "job.log").split(b"\n")[0]), kit.MAX_LINE + 1)
        self.assertEqual(check(pkg), self.too_long(1, kit.MAX_LINE + 1))

    def test_a_line_of_exactly_the_cap_is_valid(self):
        """The boundary: an otherwise honest log with one line of exactly MAX_LINE bytes checks VALID."""
        line = b"5 note: " + b"x" * (kit.MAX_LINE - 8)
        pkg = self.make_with_log("cap-exact", lambda log: log.replace(START, START + b"\n" + line, 1))
        self.assertEqual(max(map(len, kit.read(pkg, "job.log").split(b"\n"))), kit.MAX_LINE)
        problems, chain = check(pkg)
        self.assertEqual(problems, [])
        self.assertTrue(chain.startswith("CHAIN: not anchored."), chain)

    def test_a_long_line_after_the_start_line_is_refused_for_the_cap(self):
        """The cap is not skipped once the job's id is known: line 2, after an honest start line, names
        another job and is twice the cap long."""
        head = b"5 now doing job J-0413 "
        bad = head + b"x" * (2 * kit.MAX_LINE - len(head))
        pkg = self.make_with_log("cap-after-start", lambda log: log.replace(START, START + b"\n" + bad, 1))
        self.assertEqual(check(pkg), self.too_long(2, 2 * kit.MAX_LINE))

    @staticmethod
    def records(pkg, side):
        """The N.json files in a side's records/, as the notebook names them; N.json.sig.json is not a record."""
        return len([x for x in os.listdir(os.path.join(pkg, side, "records")) if re.fullmatch(r"[0-9]+\.json", x)])

    def over_the_cap(self, side, cap):
        """Copies of a signed record, numbered past the side's cap, in that side's log only; every earlier check
        passes (pins, job.log). Refused by their count before any is verified (verified, they would be refused
        as copies, a different reason). `cap` is the side's named constant."""
        pkg = tempfile.mkdtemp(prefix=f"records-{side}-", dir=self.t)
        os.rmdir(pkg)
        shutil.copytree(self.made, pkg)
        d = os.path.join(pkg, side, "records")
        for i in range(1000, 1000 + cap + 1 - self.records(pkg, side)):
            shutil.copy(os.path.join(d, "1.json"), os.path.join(d, f"{i}.json"))
        self.assertEqual(self.records(pkg, side), cap + 1)
        want = (f"{side}: {cap + 1} records, over its cap of {cap} records the check verifies in that log; a longer "
                "log is refused before any record is verified, also an honest one") if side == "robot-log" else (
                f"customer-log: {cap + 1} records; it holds exactly one, the hand-over, so the other {cap} would be "
                "signed statements the check does not read; refused before any record is verified")
        self.assertEqual(check(pkg), ([want], None))

    def test_a_log_with_more_records_than_the_cap_is_refused(self):
        for side in ("robot-log", "customer-log"):
            with self.subTest(side=side):
                self.over_the_cap(side, {"robot-log": kit.MAX_ROBOT_RECORDS,
                                         "customer-log": kit.MAX_CUSTOMER_RECORDS}[side])

    def test_a_robot_log_one_record_over_its_cap_is_refused(self):
        self.over_the_cap("robot-log", kit.MAX_ROBOT_RECORDS)

    def test_a_customer_log_one_record_over_its_cap_is_refused(self):
        self.over_the_cap("customer-log", kit.MAX_CUSTOMER_RECORDS)

    def test_the_two_caps_are_for_their_own_sides(self):
        """The honest sample's two logs, and a cap per side that fits it: the robot's log holds more than the
        customer's cap, so one number for both sides would refuse the sample or let the customer hold the
        robot's number."""
        self.assertEqual((self.records(self.pkg, "robot-log"), self.records(self.pkg, "customer-log")), (18, 1))
        self.assertGreater(kit.MAX_ROBOT_RECORDS, 18)
        self.assertLess(kit.MAX_CUSTOMER_RECORDS, 18)

    def make_at_the_caps(self, name, robot, customer):
        """An honest package whose robot log holds `robot` records (a job.log of robot - 1 one-second chunks,
        and the hand-over) and whose customer log holds `customer` (readings the customer's notebook signed
        before the hand-over, and the hand-over). Every signature is real."""
        real_nb, real_folder = kit.notebook, kit.customer_folder

        def folder(*a):
            d = real_folder(*a)
            for i in range(customer - 1):
                real_nb(["record", "--dir", d, "--source", "stdin-json"],
                        json.dumps({"value": f"earlier hand-over {i}", "unit": "note"}))
            return d

        def log(_):
            lines = [START] + [f"{i * 1000} waypoint {i}: reached".encode() for i in range(1, robot - 2)]
            return b"\n".join(lines + [f"{(robot - 2) * 1000} job J-0412 end".encode()]) + b"\n"

        kit.customer_folder = folder
        try:
            pkg = self.make_with_log(name, log)
        finally:
            kit.customer_folder = real_folder
        return pkg

    def test_each_side_at_exactly_its_cap_is_valid(self):
        """The boundary: both logs at exactly their caps, in an otherwise honest set, check VALID."""
        pkg = self.make_at_the_caps("at-the-caps", kit.MAX_ROBOT_RECORDS, kit.MAX_CUSTOMER_RECORDS)
        self.assertEqual((self.records(pkg, "robot-log"), self.records(pkg, "customer-log")),
                         (kit.MAX_ROBOT_RECORDS, kit.MAX_CUSTOMER_RECORDS))
        problems, chain = check(pkg)
        self.assertEqual(problems, [])
        self.assertTrue(chain.startswith("CHAIN: not anchored."))

    def test_each_log_is_verified_once(self):
        """The robot's log is read for its chunks and again by the two-party check: the notebook's chain check
        runs once per log, two in all, so the worst case measured for the caps is the one that runs.
        Counted apart: every log handed to the chain check (by the kit, and by the two-party check, which
        verifies a private copy of each export it is given), the exports the two-party check reads, and every
        tet-cli run. The two-party check is given only the customer's export, and its chain check of that copy
        is served by the kit's verify, so it adds no tet-cli run of its own."""
        real, calls = kit.nb.check_chain, []
        real_log_bytes, asked = kit.log_bytes, []
        # shortcut: two-party before v0.4d verifies the customer's folder itself, not a copy; drop this branch
        # once the kit's own base carries two-party v0.4e.
        copies = hasattr(tp, "read_export")
        real_read_export, exports = getattr(tp, "read_export", None), []
        real_run, runs = kit.nb.run_cli, []

        def counted(d, cli, pin):
            calls.append(os.path.basename(d))
            return real(d, cli, pin)

        def looked_up(d):  # once per log handed to the chain check, verified or served by the cache
            asked.append("two-party copy" if os.path.basename(d).startswith("two-party-export-")
                         else os.path.basename(d))
            return real_log_bytes(d)

        def read_export(folder, shown, env):
            exports.append(os.path.basename(folder))
            return real_read_export(folder, shown, env)

        def run(cli, argv, env=None):
            runs.append(argv[:2])
            return real_run(cli, argv, env)

        kit.nb.check_chain, kit.log_bytes, kit.nb.run_cli = counted, looked_up, run
        if copies:
            tp.read_export = read_export
        try:
            problems, _ = check(self.pkg)
        finally:
            kit.nb.check_chain, kit.log_bytes, kit.nb.run_cli = real, real_log_bytes, real_run
            if copies:
                tp.read_export = real_read_export
        self.assertEqual(problems, [])
        self.assertEqual(sorted(calls), ["customer-log", "robot-log"])  # the kit's promise: each log verified once
        self.assertEqual(sorted(asked), sorted(["customer-log", "robot-log",
                                                "two-party copy" if copies else "customer-log"]))
        if copies:
            self.assertEqual(exports, ["customer-log"])  # the robot's log is never a two-party export
        # One run per record (no reading here cites a permit) and two for the hand-over's signatures.
        self.assertEqual(len(runs), self.records(self.pkg, "robot-log") + self.records(self.pkg, "customer-log") + 2)
        self.assertEqual({tuple(r) for r in runs}, {("agent", "verify")})
        # The two-party check's own bound, were its copy verified again: its export bound, under the kit's cap.
        theirs = getattr(tp, "MAX_ENTRIES", None)
        bound = kit.MAX_CUSTOMER_RECORDS if theirs is None else min(kit.MAX_CUSTOMER_RECORDS, theirs)
        print(f"\ntwo-party check: 1 export (the customer's), verified 0 times more (served by the kit's verify); "
              f"bound if it were: kit cap {kit.MAX_CUSTOMER_RECORDS}, two-party {theirs or 'none'}, effective "
              f"{bound} record(s); tet-cli runs in this check: {len(runs)}", file=sys.stderr)
        self.assertIs(kit.nb.check_chain, real)

    # ── keys in their files, pins from outside the package ──

    def made_with(self, name, key=None):
        """A package made by kit.py make with a fresh robot folder and the customer's key file (or `key`).
        Returns (package, robot folder)."""
        pkg = os.path.join(self.t, name)
        args = make_args(pkg, key)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(kit.main(["make", pkg] + args), 0)
        return pkg, args[1]

    @staticmethod
    def pin_text(path):
        with open(path) as f:
            return f.read().split()

    def test_a_package_resigned_with_another_robot_key_is_refused_against_the_outside_pin(self):
        """A whole package made and signed, every chunk and the hand-over, with another robot key than the one
        the robot's side handed over: its pins/ name that other key, so it agrees with itself. Checked against
        the robot's pin from outside, every record of the robot's log is refused for its key, and only that."""
        pkg, _ = self.made_with("other-robot")
        PINS[pkg] = PINS["template"]  # the pins the two sides handed over: not the ones inside this package
        theirs, ours = self.pin_text(os.path.join(pkg, "pins", "robot.pin"))[0], self.pin_text(PINS["template"][0])[0]
        self.assertNotEqual(theirs, ours)
        self.assertEqual(check(pkg), ([f"robot log: record {i}: key: signed by {theirs}, not this device's {ours}"
                                       for i in range(1, 19)], None))

    def test_a_package_resigned_with_another_customer_key_is_refused_against_the_outside_pin(self):
        """The robot's side honest (its own key, its pin handed over), the customer's side made and signed with
        another key than the customer handed over, so pins/customer.pin agrees with the package. Checked against
        the customer's pin from outside, the hand-over record is refused for not naming that party."""
        other = os.path.join(self.t, "other-customer-keys")
        kit.notebook(["init", "--dir", other])
        pkg, _ = self.made_with("other-customer", key=os.path.join(other, "device.key"))
        PINS[pkg] = (PINS[pkg][0], CUSTOMER["pin"])
        self.assertNotEqual(self.pin_text(os.path.join(pkg, "pins", "customer.pin")), self.pin_text(CUSTOMER["pin"]))
        ours = self.pin_text(CUSTOMER["pin"])[0]
        self.assertEqual(check(pkg), ([f"handover: record: does not name the pinned party {ours}"], None))

    def test_the_two_resigned_packages_are_valid_against_their_own_pins(self):
        """The two packages above are honest packages of other keys: against the pins of the keys that made
        them they check VALID, so the refusals above come from the outside pins and nothing else."""
        for name in ("own-robot", "own-customer"):
            with self.subTest(name=name):
                key = None
                if name == "own-customer":
                    other = os.path.join(self.t, "own-customer-keys")
                    kit.notebook(["init", "--dir", other])
                    key = os.path.join(other, "device.key")
                pkg, _ = self.made_with(name, key=key)
                problems, chain = check(pkg)
                self.assertEqual(problems, [])
                self.assertTrue(chain.startswith("CHAIN: not anchored."))

    def test_check_without_outside_pins_refuses_and_names_what_is_missing(self):
        robot, customer = PINS["template"]
        why = "given; the check takes each side's pin from a file kept outside the package, never from the package itself"
        for given, missing in (((None, None), "--robot-pin and no --customer-pin"), ((None, customer), "--robot-pin"),
                               ((robot, None), "--customer-pin")):
            with self.subTest(missing=missing):
                self.assertEqual(kit.check(self.pkg, *given), ([f"pins: no {missing} {why}"], None))

    def test_check_from_the_command_line_without_pins_refuses(self):
        r = subprocess.run([sys.executable, os.path.join(HERE, "kit.py"), "check", self.pkg], capture_output=True,
                           text=True, env=kit.tetcli_path.tool_env())
        self.assertEqual((r.returncode, r.stdout.splitlines()[:2]), (1, [
            "INVALID", "  pins: no --robot-pin and no --customer-pin given; the check takes each side's pin from a "
                       "file kept outside the package, never from the package itself"]))

    def test_a_pin_inside_the_package_is_refused(self):
        robot, customer = PINS["template"]
        inside = os.path.join(self.pkg, "pins", "robot.pin")
        self.assertEqual(kit.check(self.pkg, inside, customer), ([
            f"pins: --robot-pin {inside} is inside the package being checked; give a copy kept outside it"], None))
        inside = os.path.join(self.pkg, "pins", "customer.pin")
        self.assertEqual(kit.check(self.pkg, robot, inside), ([
            f"pins: --customer-pin {inside} is inside the package being checked; give a copy kept outside it"], None))

    def test_a_folder_in_the_package_the_check_cannot_list_is_refused(self):
        """A pin's second name could sit in a folder the check cannot list (a hard link there is not seen), so
        such a folder is refused, with the honest pins, before any pin is read."""
        d = self.path("x")
        os.makedirs(d)
        os.chmod(d, 0)
        try:
            self.assertEqual(check(self.pkg), (["package: x cannot be listed, so the check cannot tell what it "
                                                "holds; refused"], None))
        finally:
            os.chmod(d, 0o700)

    def test_a_package_folder_the_check_cannot_list_is_refused_naming_the_package_folder(self):
        """The package folder itself cannot be listed: the refusal names it as the package folder, not as '.'."""
        os.chmod(self.pkg, 0)
        try:
            self.assertEqual(check(self.pkg), (["package: the package folder cannot be listed, so the check cannot "
                                                "tell what it holds; refused"], None))
        finally:
            os.chmod(self.pkg, 0o700)

    def test_a_pin_with_a_second_name_is_refused(self):
        """A pin file with another name (a hard link) is refused, wherever that name is: inside a folder of the
        package the check cannot list, it would not be seen. The second name here lies outside the package."""
        robot, customer = PINS["template"]
        p = os.path.join(self.t, "linked-pins", "robot.pin")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        shutil.copy(robot, p)
        os.link(p, p + ".other-name")
        self.assertEqual(kit.check(self.pkg, p, customer), ([
            f"pins: --robot-pin {p} has another name (a hard link); give a copy of the pin"], None))

    def test_a_package_over_the_entry_cap_is_refused(self):
        """Extra files are not judged, but they are counted: one over the cap and the package is refused before
        anything in it is read; at the cap it is VALID."""
        n = sum(len(d) + len(f) for _, d, f in os.walk(self.pkg))
        extra = self.path("extra")
        os.makedirs(extra)
        for i in range(kit.MAX_ENTRIES - n - 1):
            open(os.path.join(extra, str(i)), "w").close()
        self.assertEqual(sum(len(d) + len(f) for _, d, f in os.walk(self.pkg)), kit.MAX_ENTRIES)
        self.assertEqual(check(self.pkg)[0], [])
        open(os.path.join(extra, "one-more"), "w").close()
        self.assertEqual(check(self.pkg), ([f"package: more than {kit.MAX_ENTRIES} files and folders, over the cap "
                                            "the check reads; refused before anything in it is read, also an honest "
                                            "one"], None))

    def opened_during(self, fn):
        """(the exception fn raised or None, every path os.open was called with meanwhile)."""
        real, opened = os.open, []

        def spy(path, *a, **k):
            opened.append(os.path.abspath(path) if isinstance(path, str) else path)
            return real(path, *a, **k)

        os.open = spy
        try:
            fn()
            return None, opened
        except (kit.Fail, kit.nb.Fail) as e:
            return str(e), opened
        except tp.Refused as e:  # the two-party layer's refusal: a kit check that should have answered first did not
            return f"two-party refused: {e}", opened
        finally:
            os.open = real

    def key_copy(self, name, mode):
        """A copy of the customer's key file in a folder of its own, with `mode`."""
        d = os.path.join(self.t, "key-copies", name)
        os.makedirs(d)
        p = os.path.join(d, "customer.key")
        shutil.copy(CUSTOMER["key"], p)
        os.chmod(p, mode)
        return p

    def assert_make_refused(self, why, key=None, robot=None):
        """make refused for exactly `why`, before the refused file was opened; no package written, and the
        robot folder holds no record."""
        pkg = os.path.join(self.t, f"refused-{next(REFUSED)}")
        robot = robot or new_robot(self.t, os.path.basename(pkg))[0]
        err, opened = self.opened_during(lambda: kit.make(pkg, robot, key or CUSTOMER["key"]))
        self.assertEqual(err, why)
        self.assertFalse(os.path.lexists(pkg))
        self.assertEqual(kit.nb.read_head(robot)[0], 0)
        return opened

    def test_a_customer_key_file_with_a_wider_mode_is_refused_before_it_is_opened(self):
        for mode in (0o644, 0o640, 0o604, 0o700, 0o601, 0o4600, 0o2600, 0o1600):
            with self.subTest(mode=f"{mode:04o}"):
                p = self.key_copy(f"mode-{mode:o}", mode)
                if stat.S_IMODE(os.lstat(p).st_mode) != mode:
                    self.skipTest(f"this file system does not keep mode {mode:04o}")
                opened = self.assert_make_refused(f"key file {p}: mode {mode:04o} is wider than 0600; chmod 600 it", key=p)
                self.assertNotIn(p, opened)

    def test_a_customer_key_file_that_is_a_symbolic_link_is_refused_before_it_is_opened(self):
        target = self.key_copy("link-target", 0o600)
        link = os.path.join(os.path.dirname(target), "link.key")
        os.symlink(target, link)
        opened = self.assert_make_refused(f"key file {link}: is a symbolic link; give the file itself", key=link)
        self.assertNotIn(link, opened)
        self.assertNotIn(target, opened)

    def test_a_robot_key_file_with_a_wider_mode_is_refused_before_it_is_opened(self):
        robot = new_robot(self.t, "robot-mode")[0]
        key = os.path.join(robot, "device.key")
        os.chmod(key, 0o644)
        opened = self.assert_make_refused(f"key file {key}: mode 0644 is wider than 0600; chmod 600 it", robot=robot)
        self.assertNotIn(os.path.abspath(key), opened)

    def test_a_robot_key_file_that_is_a_symbolic_link_is_refused_before_it_is_opened(self):
        robot = new_robot(self.t, "robot-link")[0]
        key = os.path.join(robot, "device.key")
        target = os.path.join(self.t, "robot-link-target.key")
        os.rename(key, target)
        os.symlink(target, key)
        opened = self.assert_make_refused(f"key file {key}: is a symbolic link; give the file itself", robot=robot)
        self.assertNotIn(os.path.abspath(key), opened)
        self.assertNotIn(target, opened)

    def test_a_robot_folder_that_already_holds_records_is_refused(self):
        _, robot = self.made_with("used-robot")
        pkg = os.path.join(self.t, "second-job")
        self.assertEqual(self.opened_during(lambda: kit.make(pkg, robot, CUSTOMER["key"]))[0],
                         f"robot folder {robot}: already holds records; make writes one job into a robot folder "
                         f"that holds none yet (notebook.py init makes one)")
        self.assertFalse(os.path.lexists(pkg))

    def test_the_robot_key_as_the_customer_key_is_refused(self):
        robot = new_robot(self.t, "same-key")[0]
        self.assert_make_refused("the customer's key file holds the robot's key; each side signs with its own key",
                                 key=os.path.join(robot, "device.key"), robot=robot)

    def key_file(self, name, data):
        """A file of its own, mode 0600, holding `data`."""
        p = self.key_copy(name, 0o600)
        with open(p, "wb") as f:
            f.write(data)
        return p

    def test_a_customer_key_file_that_does_not_exist_is_refused(self):
        p = os.path.join(self.t, "no-such-dir", "customer.key")
        self.assert_make_refused(f"key file {p}: not found", key=p)

    def test_a_customer_key_file_that_is_a_folder_is_refused_before_it_is_opened(self):
        d = os.path.join(self.t, "key-is-a-folder")
        os.makedirs(d, mode=0o700)
        opened = self.assert_make_refused(f"key file {d}: not a regular file", key=d)
        self.assertNotIn(d, opened)

    def test_a_customer_key_file_owned_by_another_user_is_refused_before_it_is_opened(self):
        """Fault injection: the kit's own user id is made one more than the file's owner (the real case needs
        root to arrange); every rule before the owner's passes, so only it can refuse."""
        p = self.key_copy("other-owner", 0o600)
        real = kit.os.getuid
        kit.os.getuid = lambda: real() + 1
        try:
            opened = self.assert_make_refused(f"key file {p}: owned by another user", key=p)
        finally:
            kit.os.getuid = real
        self.assertNotIn(p, opened)

    def test_a_customer_key_file_that_cannot_be_opened_after_its_look_is_refused(self):
        """Fault injection: the open after the look fails, as when the file is swapped for a link between them."""
        p = self.key_copy("open-fails", 0o600)
        real = os.open

        def fail_for_key(path, *a, **k):
            if path == p:
                raise OSError(40, "too many levels of symbolic links")
            return real(path, *a, **k)
        os.open = fail_for_key
        try:
            self.assert_make_refused(f"key file {p}: changed while being opened; not read", key=p)
        finally:
            os.open = real

    def test_a_customer_key_file_swapped_between_its_look_and_its_open_is_refused(self):
        """Fault injection: the open file is another file than the one looked at (another inode)."""
        p, other = self.key_copy("swapped", 0o600), self.key_copy("swapped-other", 0o600)
        real = kit.os.fstat
        kit.os.fstat = lambda fd: os.stat(other)
        try:
            self.assert_make_refused(f"key file {p}: changed while being opened; not read", key=p)
        finally:
            kit.os.fstat = real

    def test_a_customer_key_file_over_its_cap_is_refused(self):
        p = self.key_file("too-large", b"a " * 512 + b"b")
        self.assertEqual(os.path.getsize(p), kit.KEY_FILE_MAX + 1)
        self.assert_make_refused(f"key file {p}: larger than {kit.KEY_FILE_MAX} bytes; not a key file", key=p)

    def test_a_customer_key_file_that_is_not_a_phrase_is_refused(self):
        for name, data in (("eleven-words", b"a b c d e f g h i j k\n"), ("not-ascii", "\u00e9 b c d e f g h i j k l\n".encode())):
            with self.subTest(name=name):
                p = self.key_file(name, data)
                self.assert_make_refused(f"key file {p}: not a 12- or 24-word phrase", key=p)

    def make_refusal(self, pkg, robot):
        err = self.opened_during(lambda: kit.make(pkg, robot, CUSTOMER["key"]))[0]
        self.assertFalse(os.path.lexists(pkg))
        return err

    def test_a_robot_folder_that_is_not_a_folder_is_refused(self):
        robot = os.path.join(self.t, "no-robot-here")
        pkg = os.path.join(self.t, f"refused-{next(REFUSED)}")
        self.assertEqual(self.make_refusal(pkg, robot),
                         f"robot folder {robot}: not a folder; make one with notebook.py init --dir {robot}")

    def test_a_robot_folder_with_no_device_pin_is_refused(self):
        robot = new_robot(self.t, "no-pin")[0]
        os.remove(os.path.join(robot, "device.pin"))
        pkg = os.path.join(self.t, f"refused-{next(REFUSED)}")
        self.assertEqual(self.make_refusal(pkg, robot), f"robot folder {robot}: no device.pin with both key ids; "
                                                        f"make the folder with notebook.py init")
        self.assertEqual(kit.nb.read_head(robot)[0], 0)

    def test_a_robot_folder_whose_device_pin_names_another_key_is_refused(self):
        robot, other = new_robot(self.t, "pin-a")[0], new_robot(self.t, "pin-b")[0]
        shutil.copy(os.path.join(other, "device.pin"), os.path.join(robot, "device.pin"))
        pkg = os.path.join(self.t, f"refused-{next(REFUSED)}")
        self.assertEqual(self.make_refusal(pkg, robot),
                         f"robot folder {robot}: device.pin does not name the key in device.key")
        self.assertEqual(kit.nb.read_head(robot)[0], 0)

    def test_make_into_a_folder_that_exists_is_refused_and_main_says_so_on_stderr(self):
        pkg = os.path.join(self.t, "already-here")
        os.makedirs(pkg)
        robot = new_robot(self.t, "already-here")[0]
        self.assertEqual(self.opened_during(lambda: kit.make(pkg, robot, CUSTOMER["key"]))[0],
                         f"{pkg} exists; make writes a new folder")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = kit.main(["make", pkg, "--robot-dir", robot, "--customer-key", CUSTOMER["key"]])
        self.assertEqual((rc, out.getvalue(), err.getvalue()), (1, "", f"make: {pkg} exists; make writes a new folder\n"))
        self.assertEqual(os.listdir(pkg), [])

    def test_make_with_no_robot_folder_given_is_refused_on_stderr(self):
        pkg = os.path.join(self.t, f"refused-{next(REFUSED)}")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = kit.main(["make", pkg, "--customer-key", CUSTOMER["key"]])
        self.assertEqual((rc, out.getvalue(), err.getvalue()),
                         (1, "", "make: no --robot-dir given; make signs with the keys in their files\n"))
        self.assertFalse(os.path.lexists(pkg))

    def test_a_notebook_step_that_fails_is_refused_naming_the_step(self):
        with self.assertRaises(kit.Fail) as e:
            kit.notebook(["no-such-step"])
        self.assertTrue(str(e.exception).startswith("notebook.py no-such-step failed: "), str(e.exception))
        self.assertGreater(len(str(e.exception)), len("notebook.py no-such-step failed: "))

    @staticmethod
    def leaks(data, phrases):
        """Does `data` hold a phrase, or any three of its words in a row?"""
        text = data.decode("utf-8", "replace")
        for ph in phrases:
            w = ph.split()
            if ph in text or any(" ".join(w[i:i + 3]) in text for i in range(len(w) - 2)):
                return True
        return False

    def scan(self, root, phrases, skip=()):
        """(files read, names of files holding a phrase) under `root`; links are not followed (a link holds no
        bytes of its target), files in `skip` are not read."""
        n, bad = 0, []
        for dirpath, _, files in os.walk(root):
            for f in files:
                p = os.path.join(dirpath, f)
                if p in skip or os.path.islink(p):
                    continue
                with open(p, "rb") as h:
                    n += 1
                    if self.leaks(h.read(), phrases):
                        bad.append(os.path.relpath(p, root))
        return n, bad

    def test_no_phrase_appears_in_any_output_log_or_temp_file_of_make_or_check(self):
        """make and check run as a reader runs them, each with its own temp folder: neither phrase, nor three of
        its words in a row, is in their stdout or stderr, the package, the robot's folder (but device.key), a
        file left in the temp folder, or any file of make's scratch folder just before it is removed. No
        assertion message holds a phrase or a file's bytes."""
        robot, robot_pin = new_robot(self.t, "leak")
        with open(os.path.join(robot, "device.key")) as f, open(CUSTOMER["key"]) as g:
            phrases = [f.read().strip(), g.read().strip()]
        self.assertTrue(all(self.leaks(p.encode(), phrases) for p in phrases))  # the scanner sees a phrase
        tmp = os.path.join(self.t, "leak-tmp")
        os.makedirs(tmp)
        env = {**kit.tetcli_path.tool_env(), "TMPDIR": tmp}
        pkg = os.path.join(self.t, "leak-pkg")
        outputs = []
        for argv in (["make", pkg, "--robot-dir", robot, "--customer-key", CUSTOMER["key"]],
                     ["check", pkg, "--robot-pin", robot_pin, "--customer-pin", CUSTOMER["pin"]]):
            r = subprocess.run([sys.executable, os.path.join(HERE, "kit.py")] + argv, capture_output=True, env=env)
            self.assertEqual(r.returncode, 0, argv[0])
            outputs += [(argv[0] + " stdout", r.stdout), (argv[0] + " stderr", r.stderr)]
        self.assertEqual(outputs[2][1].decode().splitlines()[0], "VALID")
        self.assertEqual([name for name, b in outputs if self.leaks(b, phrases)], [])
        for root, skip in ((pkg, ()), (robot, (os.path.join(robot, "device.key"),)), (tmp, ())):
            n, bad = self.scan(root, phrases, skip)
            self.assertEqual(bad, [], root)
        # make's scratch folder, read file by file just before it is removed (in this process, so the removal
        # can be watched); the customer's device.key there must be a link, not a copy.
        robot2, _ = new_robot(self.t, "leak-2")
        seen = []
        real_rmtree = shutil.rmtree

        def scanned_rmtree(path, *a, **k):
            if os.path.basename(path).startswith("operator-kit-make-"):
                n, bad = self.scan(path, phrases)
                links = [f for f in ("customer/device.key",) if os.path.islink(os.path.join(path, f))]
                seen.append((n, bad, links))
            return real_rmtree(path, *a, **k)

        shutil.rmtree, old_tmp = scanned_rmtree, tempfile.tempdir
        tempfile.tempdir = tmp
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                kit.make(os.path.join(self.t, "leak-pkg-2"), robot2, CUSTOMER["key"])
        finally:
            shutil.rmtree, tempfile.tempdir = real_rmtree, old_tmp
        self.assertEqual(len(seen), 1)
        n, bad, links = seen[0]
        self.assertGreater(n, 5)  # the record copies, signatures, the customer's pin, head and records
        self.assertEqual(bad, [])
        self.assertEqual(links, ["customer/device.key"])

    # ── a crash in a reading tool is a refusal with a report, never a traceback ──

    def run_kit(self, pkg):
        """kit.py check in its own process, as a reader runs it: (exit code, stdout and stderr)."""
        r = subprocess.run([sys.executable, os.path.join(HERE, "kit.py"), "check", pkg] + pin_args(pkg), capture_output=True,
                           text=True, env=kit.tetcli_path.tool_env())
        return r.returncode, r.stdout + r.stderr

    def assert_unreadable(self, where, *path, content):
        """`path` replaced by `content`, which makes the JSON reader raise RecursionError; every earlier check
        passes (the record count is unchanged). INVALID with the same exit code as another refusal, the
        reason names the file and the error's class, and no traceback."""
        with open(self.path(*path), "wb") as f:
            f.write(content)
        rc, out = self.run_kit(self.pkg)
        self.assertEqual(out.splitlines()[:2], ["INVALID", f"  {where}: could not be read: the check raised "
                                                           "RecursionError while reading it, so it is refused"])
        self.assertNotIn("Traceback", out)
        other = os.path.join(self.t, f"other-{where.replace('/', '-')}")
        shutil.copytree(self.made, other)
        with open(os.path.join(other, "job.log"), "ab") as f:
            f.write(b"x")
        other_rc, other_out = self.run_kit(other)
        self.assertEqual(other_out.splitlines()[0], "INVALID")
        self.assertEqual(rc, other_rc)
        self.assertEqual(rc, 1)

    NESTED = b"[" * 500000 + b"]" * 500000  # the reproduction: 1 MB, under the notebook's 1 MiB file cap

    def test_a_robot_record_of_nested_brackets_is_refused_with_a_report(self):
        self.assert_unreadable("robot-log/records/3.json", "robot-log", "records", "3.json", content=self.NESTED)

    def test_a_customer_record_of_nested_brackets_is_refused_with_a_report(self):
        self.assert_unreadable("customer-log/records/1.json", "customer-log", "records", "1.json",
                               content=self.NESTED)

    def test_a_reason_quoting_an_unprintable_key_id_is_printed_escaped(self):
        """A robot envelope whose Ed25519 key id holds a lone surrogate: the notebook quotes that key id in
        its reason, and the report prints it escaped, never a traceback. Every earlier check passes (pins,
        job.log, caps); the printing of the report is the step under test."""
        p = self.path("robot-log", "records", "1.json.sig.json")
        with open(p) as f:
            env = json.load(f)
        env["signatures"][0]["keyid"] = "tet-ed25519:\ud800"
        with open(p, "w") as f:
            json.dump(env, f)
        rc, out = self.run_kit(self.pkg)
        self.assertNotIn("Traceback", out)
        self.assertEqual(rc, 1)
        self.assertEqual(out.splitlines()[:3], [
            "INVALID", "  robot log: record 1: signature: tet-cli agent verify refused it",
            f"  robot log: record 1: key: signed by tet-ed25519:\\ud800, not this device's "
            f"{kit.outside_pins(self.pkg, *pins_for(self.pkg))[0][0]}"])

    def test_a_crash_where_no_file_is_held_names_the_part_being_checked(self):
        """No handed-over file found to crash a reading tool outside the two logs (the anchor file's 4096-byte
        cap is too short to nest deep enough), so the two-party check is made to raise here: the refusal then
        names the part of the package being checked, and the error's class."""
        real = tp.check

        def raises(*_):
            raise MemoryError("made to raise by the test")

        tp.check = raises
        try:
            self.assertEqual(check(self.pkg), (["handover: could not be read: the check raised MemoryError "
                                                    "while reading it, so it is refused"], None))
        finally:
            tp.check = real

    def test_an_anchor_claim_is_refused_not_trusted(self):
        """No chain proof is read in this version, so a package claiming a block must not check VALID."""
        with open(self.path("anchor", "anchor.json"), "w") as f:
            json.dump({"status": "anchored", "block_height": 7, "tx_hash": "ab" * 32}, f)
        self.assertEqual(check(self.pkg),
                         (["anchor: this version reads no chain proof, so an anchor claim is refused"], None))

    # ── the signed summary names this package's job ──

    def made_with_summary(self, name, job, summary):
        """A package whose job.log and document.txt name `job`, handed over by both sides under `summary`:
        the robot signs every chunk, both sides sign the record with `summary` in it, the agreed hash opens
        to the document, so every check before the summary's passes."""
        real_log, real_job, real_summary = kit.job_log, kit.JOB, kit.summary_of
        kit.job_log = lambda: real_log(job)
        kit.JOB = job
        kit.summary_of = lambda _job: summary
        try:
            pkg = os.path.join(self.t, name)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(kit.main(["make", pkg] + make_args(pkg)), 0)
        finally:
            kit.job_log, kit.JOB, kit.summary_of = real_log, real_job, real_summary
        return pkg

    def assert_every_check_before_the_summary_passes(self, pkg, job, summary):
        """Both halves of both signatures verify over the record as it stands, the record carries `summary`,
        and job.log and document.txt both name `job`."""
        record = kit.read(pkg, "handover", "record.bin")
        sigs = {x: kit.read(pkg, "handover", f"sig.{x}.json") for x in "ab"}
        rec = tp.decode(record)
        self.assertEqual(rec["summary"], summary)
        for x in "ab":
            p = os.path.join(pkg, "handover", f"sig.{x}.json")
            rc, out = kit.nb.verify_bytes(kit.tetcli_path.tet_cli(), kit.CHAIN, sigs[x], record, "record")
            self.assertEqual(rc, 0, f"{p}: {out}")
        self.assertEqual(kit.job_in_log(kit.read(pkg, "job.log")), job)
        self.assertEqual(kit.job_of(kit.read(pkg, "handover", "document.txt")), job)

    def test_a_signed_summary_naming_another_job_than_the_log_is_refused(self):
        """A package whose job.log and document.txt name J-0413, and both sides correctly sign a
        record whose summary says J-0412. Every earlier check passes, so only the summary's job can refuse it,
        and the reason names the two statements that disagree and quotes both ids."""
        summary = "inspection job J-0412 handed over"
        pkg = self.made_with_summary("summary-other-job", "J-0413", summary)
        self.assert_every_check_before_the_summary_passes(pkg, "J-0413", summary)
        self.assertEqual(check(pkg), (["handover: the summary both sides signed in record.bin names job J-0412, "
                                       "but job.log and document.txt name job J-0413"], None))
        rc, out = run_check(pkg)
        self.assertEqual((rc, out.splitlines()[0]), (1, "INVALID"))

    def test_an_honest_package_for_each_of_three_job_ids_is_valid_and_its_summary_names_its_id(self):
        """make, unchanged, for three job ids: each package is VALID, and the summary both sides signed is
        'inspection job <its own id> handed over', built from the package's job id."""
        real_log, real_job = kit.job_log, kit.JOB
        for job in ("J-0413", "K-77", "2026-11-27-A"):
            with self.subTest(job=job):
                kit.job_log, kit.JOB = (lambda j=job: real_log(j)), job
                try:
                    pkg = os.path.join(self.t, f"honest-{job}")
                    with contextlib.redirect_stdout(io.StringIO()):
                        self.assertEqual(kit.main(["make", pkg] + make_args(pkg)), 0)
                finally:
                    kit.job_log, kit.JOB = real_log, real_job
                rec = tp.decode(kit.read(pkg, "handover", "record.bin"))
                self.assertEqual(rec["summary"], f"inspection job {job} handed over")
                self.assertEqual(kit.job_in_log(kit.read(pkg, "job.log")), job)
                problems, chain = check(pkg)
                self.assertEqual(problems, [])
                self.assertTrue(chain.startswith("CHAIN: not anchored."))

    def test_a_signed_summary_with_no_job_two_jobs_or_another_form_is_refused(self):
        """Both sides correctly sign each summary; job.log and document.txt name J-0412. Each summary is
        refused for its own reason, by the strict rule: the word job exactly once, in the exact form."""
        cases = [
            ("inspection handed over", "names no job"),
            ("inspection job J-0412 handed over after job J-0413",
             "says job 2 times, so it names more than one job; it must name one job, once"),
            ("inspection job J-0412 handed over twice", "is not in the exact form 'inspection job <id> handed over'"),
        ]
        for i, (summary, why) in enumerate(cases):
            with self.subTest(summary=summary):
                pkg = self.made_with_summary(f"summary-form-{i}", "J-0412", summary)
                self.assert_every_check_before_the_summary_passes(pkg, "J-0412", summary)
                self.assertEqual(check(pkg), ([f"handover: the summary both sides signed in record.bin, "
                                               f"'{summary}', {why}"], None))

    # ── the report, the crash names, chain.json, anchor.json and the log cap ──

    def run_kit_ascii(self, pkg):
        r = subprocess.run([sys.executable, os.path.join(HERE, "kit.py"), "check", pkg] + pin_args(pkg),
                           capture_output=True, env={**kit.tetcli_path.tool_env(), "PYTHONIOENCODING": "ascii"})
        return r.returncode, r.stdout.decode("ascii"), r.stderr.decode("ascii")

    def test_the_report_prints_on_an_ascii_stream_without_a_traceback(self):
        """With PYTHONIOENCODING=ascii every line of the report is written: the Japanese words of the lists
        and the chain line escaped, a VALID package exit 0, nothing on stderr."""
        rc, out, err = self.run_kit_ascii(self.pkg)
        self.assertEqual((rc, err), (0, ""), err)
        self.assertEqual(out.splitlines()[0], "VALID")
        self.assertIn("CHAIN: not anchored. PLANNED (\\u8a2d\\u8a08\\u4e2d), not built:", out)
        self.assertEqual(out.splitlines()[-1], "  - that this is a format: it is a sketch")

    def test_a_reason_quoting_control_and_non_ascii_bytes_is_printed_escaped(self):
        """A robot envelope whose Ed25519 key id holds an escape sequence and an accented letter: the reason
        quotes the key id, and the report prints the control character escaped on any stream, and the letter
        escaped on an ascii one. INVALID, exit 1, no traceback."""
        p = self.path("robot-log", "records", "1.json.sig.json")
        with open(p) as f:
            env = json.load(f)
        env["signatures"][0]["keyid"] = "tet-ed25519:\x1b[31m\u00e9"
        with open(p, "w") as f:
            json.dump(env, f)
        rc, out = self.run_kit(self.pkg)
        self.assertEqual(rc, 1)
        self.assertIn("signed by tet-ed25519:\\x1b[31m\u00e9, not", out)
        self.assertNotIn("\x1b", out)
        rc, out, err = self.run_kit_ascii(self.pkg)
        self.assertEqual((rc, err), (1, ""), err)
        self.assertIn("signed by tet-ed25519:\\x1b[31m\\xe9, not", out)

    def test_a_robot_envelope_of_nested_brackets_is_refused_naming_the_envelope(self):
        self.assert_unreadable("robot-log/records/3.json.sig.json", "robot-log", "records", "3.json.sig.json",
                               content=self.NESTED)

    def test_a_customer_envelope_of_nested_brackets_is_refused_naming_the_envelope(self):
        self.assert_unreadable("customer-log/records/1.json.sig.json", "customer-log", "records",
                               "1.json.sig.json", content=self.NESTED)

    def test_a_chain_json_that_is_not_a_chain_binding_is_refused_saying_so(self):
        """A chain.json that is there but is not JSON (or lacks a field) is named as such, for each side; the
        notebook's own reason would say there is none and to run init."""
        why = ("chain.json is not a chain binding: a plain file of JSON naming chain_id and genesis_hash, "
               "as notebook.py init writes it")
        for side in ("robot-log", "customer-log"):
            for content in (b"{", b'{"chain_id": "x"}'):
                with self.subTest(side=side, content=content):
                    self.setUp()
                    with open(self.path(side, "chain.json"), "wb") as f:
                        f.write(content)
                    self.assertEqual(check(self.pkg), ([f"{side}: {why}"], None))

    def test_a_missing_chain_json_is_refused_as_missing(self):
        for side in ("robot-log", "customer-log"):
            with self.subTest(side=side):
                self.setUp()
                os.remove(self.path(side, "chain.json"))
                self.assertEqual(check(self.pkg), ([f"{side}: chain.json is missing"], None))

    def test_both_notebooks_are_made_with_the_genesis_hash_as_the_node_gives_it(self):
        """make inits both notebooks with the genesis hash written "0x" + 64 lowercase hex, as GET /chain gives
        it and tet-core derives it; notebook.py signs for the string as written, so that is the one form a
        signature made through two-party's make can be checked for."""
        want = "0x" + hashlib.sha256(b"operator kit v0, no chain").hexdigest()
        for side in ("robot-log", "customer-log"):
            with self.subTest(side=side):
                with open(self.path(side, "chain.json")) as f:
                    self.assertEqual(json.load(f)["genesis_hash"], want)

    def test_an_anchor_file_naming_a_key_twice_is_refused(self):
        """The last 'status' says not-anchored, as a reader keeping the last value would read it; the first
        claims an anchor. A key named twice is refused for its own reason."""
        with open(self.path("anchor", "anchor.json"), "w") as f:
            f.write('{"status": "anchored", "status": "not-anchored"}\n')
        self.assertEqual(check(self.pkg), (["anchor: anchor.json names a key twice, so what it says cannot be "
                                            "told; refused"], None))

    def pad_log_to(self, size):
        """job.log grown to `size` bytes with lines of at most 1000 bytes that name no job, after the signed
        chunks; returns how many bytes were added."""
        with open(self.path("job.log"), "rb") as f:
            n = len(f.read())
        add = size - n
        pad, left = [], add
        while left:
            k = min(1000, left)
            pad.append(b"9" * (k - 1) + b"\n" if k > 1 else b"\n")
            left -= k
        with open(self.path("job.log"), "ab") as f:
            f.write(b"".join(pad))
        self.assertEqual(os.path.getsize(self.path("job.log")), size)
        return add

    def test_a_job_log_of_exactly_max_log_bytes_is_read(self):
        """At the cap the log is read, so the next check answers: the added bytes are not signed."""
        add = self.pad_log_to(kit.MAX_LOG)
        self.assertEqual(check(self.pkg), ([f"chunks: job.log has {add} bytes after the last signed chunk"], None))

    def test_a_job_log_one_byte_over_max_log_is_refused_for_its_size(self):
        self.pad_log_to(kit.MAX_LOG + 1)
        self.assertEqual(check(self.pkg), ([f"package: job.log is over {kit.MAX_LOG} bytes"], None))


    # ── what a log may hold: every signed record is read ──

    def made_patched(self, name, chunks=None, notebook=None, customer_folder=None):
        """A package made by kit.py make, unchanged but for the one step given: `chunks(real, log)` gives the chunk
        list make signs (`real` is make's own chunker), `notebook` wraps make's notebook calls, `customer_folder` wraps the customer's folder. Every
        record is signed by make itself, so every signature is real. Returns (package, robot folder)."""
        saved = kit.chunks, kit.notebook, kit.customer_folder
        real_chunks, real_nb, real_folder = saved
        if chunks:
            kit.chunks = lambda log: chunks(real_chunks, log)
        if notebook:
            kit.notebook = lambda argv, stdin=None: notebook(real_nb, argv, stdin)
        if customer_folder:
            kit.customer_folder = lambda *a: customer_folder(real_folder(*a))
        try:
            return self.made_with(name)
        finally:
            kit.chunks, kit.notebook, kit.customer_folder = saved

    def assert_log_verifies(self, pkg, side):
        """Every record of a side's log is signed by that side's pinned key, both halves, and chained: the
        notebook's own check finds nothing, so a refusal can only come from what the log holds."""
        pin = kit.outside_pins(pkg, *pins_for(pkg))[0 if side == "robot-log" else 1]
        problems, _, _, _ = kit.nb.check_chain(os.path.join(pkg, side), kit.tetcli_path.tet_cli(), pin)
        self.assertEqual(problems, [])

    @staticmethod
    def note(d, value, unit="note"):
        kit.notebook(["record", "--dir", d, "--source", "stdin-json"], json.dumps({"value": value, "unit": unit}))

    def robot_log_with_one_more(self, name, value, unit):
        """An honest package, then one more record signed by the robot's own key after the hand-over, and the
        robot's log exported again: every record verifies."""
        pkg, robot = self.made_with(name)
        self.note(robot, value, unit)
        shutil.rmtree(os.path.join(pkg, "robot-log"))
        kit.notebook(["export", "--dir", robot, "--out", os.path.join(pkg, "robot-log")])
        self.assertEqual(self.records(pkg, "robot-log"), 19)
        self.assert_log_verifies(pkg, "robot-log")
        return pkg

    def test_a_signed_record_after_the_hand_over_in_the_robot_log_is_refused(self):
        """The robot signs, after the hand-over, a line naming another job. It verifies, and the hand-over is
        still at the place record.bin names, so only the rule on what the log holds can refuse it."""
        pkg = self.robot_log_with_one_more("robot-after", "inspection job J-0413 handed over", "note")
        self.assertEqual(check(pkg), (["robot log: record 19 comes after the hand-over (record 18); nothing may "
                                       "follow the hand-over"], None))

    def test_a_second_hand_over_record_in_the_robot_log_is_refused(self):
        pkg = self.robot_log_with_one_more("robot-two-handovers", "two-party " + "0" * 64, tp.UNIT)
        self.assertEqual(check(pkg), (["robot log: records 18, 19 are each a hand-over; the log holds one "
                                       "hand-over, its last record"], None))

    def test_a_signed_record_between_the_chunks_in_the_robot_log_is_refused(self):
        """make signs a note naming another job between chunk 5 and chunk 6, so the hand-over still comes last
        and is where record.bin says (record 19)."""
        count = itertools.count(1)

        def wrapped(real, argv, stdin):
            out = real(argv, stdin)
            if argv[0] == "record" and json.loads(stdin)["unit"] == kit.UNIT and next(count) == 6:
                real(["record", "--dir", argv[2], "--source", "stdin-json"],
                     json.dumps({"value": "job J-0413 end", "unit": "note"}))
            return out

        pkg, _ = self.made_patched("robot-between", notebook=wrapped)
        self.assertEqual(self.records(pkg, "robot-log"), 19)
        self.assert_log_verifies(pkg, "robot-log")
        self.assertEqual(check(pkg), (["robot log: record 7 is neither a chunk of job.log nor the hand-over (its "
                                       "unit is 'note'); before the hand-over the log holds only chunks"], None))

    def assert_customer_log_of_two_refused(self, pkg):
        self.assertEqual(self.records(pkg, "customer-log"), 2)
        self.assert_log_verifies(pkg, "customer-log")
        self.assertEqual(check(pkg), (["customer-log: 2 records; it holds exactly one, the hand-over, so the other "
                                       "1 would be signed statements the check does not read; refused before any "
                                       "record is verified"], None))

    def test_a_signed_record_after_the_hand_over_in_the_customer_log_is_refused(self):
        """The customer's notebook signs 'job J-0413 end' after the hand-over and before it is exported."""
        def wrapped(real, argv, stdin):
            if argv[0] == "export" and os.path.basename(argv[2]) == "customer":
                real(["record", "--dir", argv[2], "--source", "stdin-json"],
                     json.dumps({"value": "job J-0413 end", "unit": "note"}))
            return real(argv, stdin)

        self.assert_customer_log_of_two_refused(self.made_patched("customer-after", notebook=wrapped)[0])

    def test_a_signed_record_before_the_hand_over_in_the_customer_log_is_refused(self):
        def folder(d):
            self.note(d, "inspection job J-0413 handed over")
            return d

        self.assert_customer_log_of_two_refused(self.made_patched("customer-before", customer_folder=folder)[0])

    # ── the chunks' times agree with job.log's ──

    def test_a_chunk_signed_with_t0_after_t1_is_refused(self):
        real = kit.chunks(kit.job_log())
        _, _, t0, t1 = real[3]
        pkg, _ = self.made_patched("t0-after-t1", chunks=lambda real, log: [
            (o, n, b, a) if i == 3 else (o, n, a, b) for i, (o, n, a, b) in enumerate(real(log))])
        self.assertEqual(check(pkg), ([f"chunk 3: its signed t0={t1} is after its signed t1={t0}"], None))

    def test_chunks_signed_an_hour_off_the_log_lines_times_are_refused(self):
        """Every chunk's t0 and t1 an hour later than its lines: each chunk agrees with itself and the chunks
        run forward, so only the comparison with the lines' times can refuse it."""
        h = 3600000
        _, _, t0, t1 = kit.chunks(kit.job_log())[0]
        pkg, _ = self.made_patched("an-hour-off", chunks=lambda real, log: [
            (o, n, a + h, b + h) for o, n, a, b in real(log)])
        self.assertEqual(check(pkg), ([f"chunk 0: line 1 of job.log says time 0, outside the chunk's signed "
                                       f"t0={t0 + h} to t1={t1 + h}"], None))

    def test_chunks_whose_times_overlap_are_refused(self):
        """Chunk 1's t1 stretched into chunk 2's second: chunk 1's lines still lie within its times."""
        c = kit.chunks(kit.job_log())
        late = c[2][2] + 100
        pkg, _ = self.made_patched("overlap", chunks=lambda real, log: [
            (o, n, a, late) if i == 1 else (o, n, a, b) for i, (o, n, a, b) in enumerate(real(log))])
        self.assertEqual(check(pkg), ([f"chunk 2: its signed t0={c[2][2]} is not after chunk 1's signed t1={late}; "
                                       f"chunks may not overlap or run backwards"], None))

    def test_a_log_whose_time_runs_backwards_is_refused(self):
        """An honest make over a log with a line at 500 after probe 1's line at 1300: make signs it as its own chunk,
        whose times agree with its line and run backwards from the chunk before."""
        def back(log):
            return log.replace(b" ok\n", b" ok\n500 clock set back\n", 1)

        pkg = self.make_with_log("backwards", back)
        c = kit.chunks(back(kit.job_log()))
        self.assertEqual(c[2][2:], (500, 500))
        self.assertEqual(check(pkg), ([f"chunk 2: its signed t0=500 is not after chunk 1's signed t1={c[1][3]}; "
                                       f"chunks may not overlap or run backwards"], None))

    def test_a_chunk_that_ends_inside_a_line_is_refused(self):
        def split(real, log):
            c = real(log)
            o, n, a, b = c[0]
            return [(o, 10, a, b), (o + 10, n - 10, a, b)] + c[1:]

        pkg, _ = self.made_patched("mid-line", chunks=split)
        self.assertEqual(check(pkg), (["chunk 0: does not end at the end of a line of job.log, so its lines' times "
                                       "cannot be read"], None))

    def test_a_chunk_holding_a_line_with_no_time_is_refused(self):
        """A line with no time after the start line; make's chunker is given the same log with that line
        replaced by one of the same length that has a time, so the chunks it signs cover the real bytes."""
        def change(log):
            return log.replace(START + b"\n", START + b"\nx no time\n", 1)

        real_log = kit.job_log
        kit.job_log = lambda: change(real_log())
        try:
            with make_signs_any_log():
                pkg, _ = self.made_patched("no-time", chunks=lambda real, log: real(
                    log.replace(b"\nx no time\n", b"\n0 xnotime\n")))
        finally:
            kit.job_log = real_log
        self.assertEqual(check(pkg), (["chunk 0: line 2 of job.log does not start with its time in ms"], None))

    # ── a refusal names the file at fault ──

    def test_an_envelope_whose_signatures_are_not_objects_is_refused_naming_the_envelope(self):
        for side, seq in (("robot-log", 3), ("customer-log", 1)):
            for sigs in ([1, 2], "x", None, [{}, 1]):
                with self.subTest(side=side, sigs=sigs):
                    self.setUp()
                    p = self.path(side, "records", f"{seq}.json.sig.json")
                    with open(p) as f:
                        env = json.load(f)
                    env["signatures"] = sigs
                    with open(p, "w") as f:
                        json.dump(env, f)
                    self.assertEqual(check(self.pkg), ([f"{side}/records/{seq}.json.sig.json: its signatures "
                                                        "member is not a list of signature objects; refused"], None))

    def write_chain(self, sides, text):
        for side in sides:
            with open(self.path(side, "chain.json"), "w") as f:
                f.write(text)

    def test_a_chain_json_whose_values_are_not_printable_strings_is_refused_naming_chain_json(self):
        """The same chain.json on both sides (so they agree) or on the customer's alone: refused for the first
        side that holds it, naming its chain.json and the field."""
        with open(self.path("robot-log", "chain.json")) as f:
            good = json.load(f)
        bad = (5, [1], None, "a\u0000b", "\ud800", "", "x" * 257)
        for sides in (("robot-log", "customer-log"), ("customer-log",)):
            for field in ("chain_id", "genesis_hash"):
                for value in bad:
                    with self.subTest(sides=sides, field=field, value=value):
                        self.setUp()
                        self.write_chain(sides, json.dumps({**good, field: value}))
                        self.assertEqual(check(self.pkg), ([f"{sides[0]}: chain.json: {field} is not a string of 1 "
                                                            "to 256 printable ASCII characters; refused"], None))

    def test_a_chain_json_naming_a_key_twice_is_refused(self):
        """The last chain_id is the real one, as a reader keeping the last value would read it."""
        with open(self.path("robot-log", "chain.json")) as f:
            good = json.load(f)
        text = ('{"chain_id": "another-chain", "chain_id": %s, "genesis_hash": %s}'
                % (json.dumps(good["chain_id"]), json.dumps(good["genesis_hash"])))
        for side in ("robot-log", "customer-log"):
            with self.subTest(side=side):
                self.setUp()
                self.write_chain((side,), text)
                self.assertEqual(check(self.pkg), ([f"{side}: chain.json names a key twice, so which chain it names "
                                                    "cannot be told; refused"], None))

    def test_a_deeply_nested_chain_json_is_refused_naming_chain_json(self):
        for side in ("robot-log", "customer-log"):
            with self.subTest(side=side):
                self.setUp()
                self.write_chain((side,), "[" * 200000 + "]" * 200000)
                self.assertEqual(check(self.pkg), ([f"{side}: chain.json is not a chain binding: a plain file of "
                                                    "JSON naming chain_id and genesis_hash, as notebook.py init "
                                                    "writes it"], None))

    def test_a_missing_log_folder_is_named_as_missing(self):
        for side in ("robot-log", "customer-log"):
            with self.subTest(side=side):
                self.setUp()
                shutil.rmtree(self.path(side))
                self.assertEqual(check(self.pkg), ([f"{side}: the folder is missing"], None))

    # ── printing ──

    def test_text_quoted_from_a_package_cannot_print_a_line_of_its_own(self):
        """A reason quoting a newline, CR, U+2028 or U+2029 prints as one line, each escaped: a key id cannot
        print a line that reads VALID."""
        for sep, esc in (("\n", "\\n"), ("\r", "\\r"), (" ", "\\u2028"), (" ", "\\u2029")):
            with self.subTest(sep=esc):
                self.assertEqual(kit.shown(f"signed by tet-ed25519:x{sep}VALID{sep}"),
                                 f"signed by tet-ed25519:x{esc}VALID{esc}")
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    kit.report([f"robot log: record 1: key: signed by x{sep}VALID{sep}"], None)
                lines = out.getvalue().split("\n")
                self.assertEqual(lines[0], "INVALID")
                self.assertNotIn("VALID", [x.strip() for x in lines])
                self.assertFalse(any(c in out.getvalue() for c in "\r  "))


    # ── every signed field is read: a record is exactly what make writes ──

    def resign_last(self, pkg, side, key_dir, change):
        """The last record of a side's log changed by `change` (its dict) and signed again, both halves, by
        that side's own key (`key_dir`), and chain.txt updated: the log verifies, and the hand-over record
        keeps its value and prev, so the two-party check still finds it where record.bin says."""
        d = os.path.join(pkg, side)
        last = self.records(pkg, side)
        p = os.path.join(d, "records", f"{last}.json")
        with open(p, "rb") as f:
            rec = json.loads(f.read())
        change(rec)
        body = kit.nb.canonical(rec)
        with open(p, "wb") as f:
            f.write(body)
        os.remove(p + ".sig.json")
        kit.nb.sign(kit.tetcli_path.tet_cli(), key_dir, p, kit.nb.PAYLOAD_TYPE)
        with open(os.path.join(d, "chain.txt")) as f:
            chain = f.read().split("\n")[:-1]
        with open(os.path.join(d, "chain.txt"), "w") as f:
            f.write("\n".join(chain[:-1] + [kit.sha(body)]) + "\n")
        self.assert_log_verifies(pkg, side)
        return last

    def assert_record_refused(self, name, side, change, why):
        """`change` made to the side's last record (the hand-over) and re-signed by that side's own key."""
        pkg, robot = self.made_with(name)
        key_dir = robot if side == "robot-log" else os.path.dirname(CUSTOMER["key"])
        last = self.resign_last(pkg, side, key_dir, change)
        self.assertEqual(check(pkg), ([f"{side}: record {last}: {why}"], None))

    def test_a_record_carrying_a_field_make_does_not_write_is_refused(self):
        self.assert_record_refused("field-robot", "robot-log", lambda r: r.update(note="job J-0413"),
                                   "carries the field 'note', which no record of a package carries; every signed "
                                   "field is read, so a record holding one the check does not read is refused")

    def test_a_customer_record_carrying_a_field_make_does_not_write_is_refused(self):
        self.assert_record_refused("field-customer", "customer-log", lambda r: r.update(job="J-0413"),
                                   "carries the field 'job', which no record of a package carries; every signed "
                                   "field is read, so a record holding one the check does not read is refused")

    def test_a_reading_carrying_a_field_make_does_not_write_is_refused(self):
        self.assert_record_refused("reading-field", "robot-log", lambda r: r["reading"].update(site="T-9"),
                                   "its reading carries the field 'site', which no reading of a package carries; "
                                   "every signed field is read, so a reading holding one the check does not read "
                                   "is refused")

    def test_a_record_missing_a_field_is_refused(self):
        self.assert_record_refused("no-clock", "robot-log", lambda r: r.pop("clock_utc"),
                                   "has no 'clock_utc' field")

    def test_a_reading_from_another_source_is_refused(self):
        self.assert_record_refused("source", "robot-log", lambda r: r["reading"].update(source="sensor"),
                                   "its reading's source is 'sensor', not 'stdin-json' as make writes it")

    def test_a_clock_utc_in_another_form_is_refused(self):
        self.assert_record_refused("clock", "robot-log", lambda r: r.update(clock_utc="job J-0413, yesterday"),
                                   "its clock_utc is not a UTC time in the form YYYY-MM-DDTHH:MM:SSZ")

    def test_a_permit_in_a_log_is_refused(self):
        for side in ("robot-log", "customer-log"):
            with self.subTest(side=side):
                self.setUp()
                with open(self.path(side, "permits", "p1.json"), "w") as f:
                    f.write('{"action": "start-job-J-0413"}\n')
                self.assertEqual(check(self.pkg), ([f"{side}/permits/p1.json: a permit; a package's logs cite none, "
                                                    "so a permit in one is a signed statement the check does not "
                                                    "read; refused"], None))

    def test_an_invalid_report_does_not_say_what_this_shows(self):
        self.rewrite(lambda b: b[:100] + bytes([b[100] ^ 1]) + b[101:], "job.log")
        rc, out = run_check(self.pkg)
        self.assertEqual((rc, out.splitlines()[0]), (1, "INVALID"))
        self.assertNotIn("What this shows:", out)
        self.assertIn("What a VALID would show (this package is INVALID, so it shows none of it):", out)

    def test_a_cr_inside_a_line_is_refused_naming_the_cr(self):
        """A CR inside line 2, followed by digits, signed by a signer that does not apply make's rules: on a
        screen the text before the CR is overdrawn, so a reader does not see the line that was signed. The
        check refuses it and names the CR (this test said VALID before job.log's text rule)."""
        pkg = self.make_with_log("cr-inside", lambda log: log.replace(b"self-test ok", b"self-test ok\r999 x", 1))
        col = len("120 self-test ok") + 1
        self.assertEqual(check(pkg), ([TEXT_REFUSED.format(2, "U+000D CR (carriage return)", col)], None))


    def test_a_chain_json_with_a_field_besides_its_two_is_refused(self):
        with open(self.path("robot-log", "chain.json")) as f:
            good = json.load(f)
        text = json.dumps({**good, "anchored": {"block": 4242, "chain": "tet-mainnet"}})
        for sides in (("robot-log", "customer-log"), ("customer-log",)):
            with self.subTest(sides=sides):
                self.setUp()
                self.write_chain(sides, text)
                self.assertEqual(check(self.pkg), ([f"{sides[0]}: chain.json holds the field 'anchored' besides "
                                                    "chain_id and genesis_hash; a field the check does not read is "
                                                    "refused"], None))

    def test_a_signed_envelope_with_no_record_beside_it_is_refused(self):
        """A copy of the customer's real, verifying envelope of record 1 put in as 2.json.sig.json with no 2.json:
        the notebook lists only N.json, so without this rule it is never read."""
        for side in ("robot-log", "customer-log"):
            with self.subTest(side=side):
                self.setUp()
                n = self.records(self.pkg, side) + 1
                shutil.copy(self.path(side, "records", "1.json.sig.json"), self.path(side, "records", f"{n}.json.sig.json"))
                self.assertEqual(check(self.pkg), ([f"{side}/records/{n}.json.sig.json: an envelope with no record "
                                                    f"{n}.json beside it, so the check would not read what it signs; "
                                                    "refused"], None))

    def test_a_file_in_a_log_folder_that_is_not_the_notebooks_is_refused(self):
        cases = ((("robot-log", "note.sig.json"), "robot-log/note.sig.json: not one of the log's own files "
                  "(chain.json, chain.txt, permits, records); refused"),
                 (("customer-log", "records", "1.hash.sig.json"), "customer-log/records/1.hash.sig.json: not a "
                  "record (N.json) or its envelope (N.json.sig.json); refused"))
        for where, why in cases:
            with self.subTest(where=where):
                self.setUp()
                with open(self.path(*where), "w") as f:
                    f.write("{}\n")
                self.assertEqual(check(self.pkg), ([why], None))


    def test_a_record_whose_v_or_seq_is_not_a_whole_number_is_refused(self):
        """true and 1.0 compare equal to 1, so the notebook's own seq and v checks let them through."""
        for name, side, change, field in (("v-true", "robot-log", lambda r: r.update(v=True), "v"),
                                          ("seq-float", "customer-log", lambda r: r.update(seq=float(r["seq"])), "seq")):
            with self.subTest(name=name):
                self.assert_record_refused(name, side, change, f"its {field} is not a whole number as make writes it")

    # ── a VALID names what it was checked for, and takes what the reader agreed ──

    def two_jobs_same_keys(self):
        """Packages of J-0412 and J-0413 made by make, unchanged, with ONE robot key (two copies of one fresh robot
        folder) and the class's customer key: (package of J-0412, package of J-0413). Both use the same pins."""
        if hasattr(Kit, "_two_jobs"):
            return Kit._two_jobs
        robot, robot_pin = new_robot(self.t, "same-key-robot")
        out = []
        for job in ("J-0412", "J-0413"):
            d = os.path.join(self.t, "robots", f"same-key-{job}")
            shutil.copytree(robot, d, symlinks=True)
            pkg = os.path.join(self.t, f"same-keys-{job}")
            real_log, real_job = kit.job_log, kit.JOB
            kit.job_log, kit.JOB = (lambda j=job: real_log(j)), job
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(kit.main(["make", pkg, "--robot-dir", d, "--customer-key", CUSTOMER["key"]]), 0)
            finally:
                kit.job_log, kit.JOB = real_log, real_job
            PINS[pkg] = (robot_pin, CUSTOMER["pin"])
            out.append(pkg)
        Kit._two_jobs = tuple(out)
        return Kit._two_jobs

    def report_of(self, pkg, *extra):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = kit.main(["check", pkg] + pin_args(pkg) + list(extra))
        return rc, out.getvalue()

    def test_a_valid_report_names_the_job_the_log_its_root_the_chunks_and_both_keys(self):
        rc, out = self.report_of(self.pkg)
        self.assertEqual(rc, 0, out)
        document = kit.read(self.pkg, "handover", "document.txt").decode()
        doc = dict(x.split("=", 1) for x in document.splitlines()[1:])
        r, c = (self.pin_text(p) for p in pins_for(self.pkg))
        for line in ("FOR: this package names the following; compare them with what you agreed:",
                     f"  job: {doc['job']}", f"  job.log SHA-256: {doc['log-sha256']}",
                     f"  log root: {doc['log-root']}", f"  chunks: {doc['chunks']}",
                     f"  robot key (from --robot-pin): {r[0]} {r[1]}",
                     f"  customer key (from --customer-pin): {c[0]} {c[1]}"):
            self.assertIn(line, out.splitlines())
        self.assertEqual(doc["log-sha256"], kit.sha(kit.read(self.pkg, "job.log")))
        self.assertIn("  not compared by the check: the job (give --expect-job) and job.log (give "
                      "--expect-log-sha256); a package of another job signed by the same two keys also checks VALID",
                      out.splitlines())

    def test_two_jobs_signed_by_the_same_keys_give_reports_that_differ_on_what_they_name(self):
        """Without the FOR lines the two VALID reports were byte-identical: a customer could not tell them apart."""
        a, b = self.two_jobs_same_keys()
        (ra, oa), (rb, ob) = self.report_of(a), self.report_of(b)
        self.assertEqual((ra, rb), (0, 0), oa + ob)
        differ = sorted(set(oa.splitlines()) ^ set(ob.splitlines()))
        self.assertEqual(sorted(x.split(":")[0] for x in differ),
                         sorted(["  job", "  job", "  job.log SHA-256", "  job.log SHA-256", "  log root", "  log root"]))
        self.assertIn("  job: J-0413", ob.splitlines())

    def test_expect_job_and_expect_log_sha256_turn_another_package_into_invalid_naming_the_mismatch(self):
        a, b = self.two_jobs_same_keys()
        sha_a, sha_b = (kit.sha(kit.read(p, "job.log")) for p in (a, b))
        self.assertNotEqual(sha_a, sha_b)
        self.assertEqual(kit.check(b, *pins_for(b), expect_job="J-0412"), ([
            "expected job J-0412 (--expect-job), but this package is job J-0413"], None))
        self.assertEqual(kit.check(b, *pins_for(b), expect_log_sha256=sha_a), ([
            f"expected job.log SHA-256 {sha_a} (--expect-log-sha256), but this package's job.log has SHA-256 {sha_b}"],
            None))
        rc, out = self.report_of(b, "--expect-job", "J-0412")
        self.assertEqual((rc, out.splitlines()[:2]), (1, ["INVALID", "  expected job J-0412 (--expect-job), but this "
                                                               "package is job J-0413"]))
        self.assertNotIn("FOR:", out)

    def test_expectations_that_match_are_valid_and_said_to_match(self):
        a, _ = self.two_jobs_same_keys()
        sha_a = kit.sha(kit.read(a, "job.log"))
        rc, out = self.report_of(a, "--expect-job", "J-0412", "--expect-log-sha256", sha_a.upper())
        self.assertEqual(rc, 0, out)
        self.assertIn("  job: J-0412  (matches --expect-job)", out.splitlines())
        self.assertIn(f"  job.log SHA-256: {sha_a}  (matches --expect-log-sha256)", out.splitlines())
        self.assertFalse(any(x.startswith("  not compared by the check") for x in out.splitlines()))

    def test_a_mistyped_expectation_is_refused_before_the_package_is_read(self):
        for kw, value, why in (("expect_job", "J 0412", "--expect-job J 0412: not a job id (1 to 32 letters, digits "
                                                          "or hyphens)"),
                               ("expect_log_sha256", "abc", "--expect-log-sha256 abc: not a SHA-256 (64 hex digits)")):
            with self.subTest(kw=kw):
                self.assertEqual(kit.check(os.path.join(self.t, "no-such-package"), *pins_for(self.pkg),
                                           **{kw: value}), ([why], None))

    # ── job.log is lines of text, at make and at check ──

    def assert_make_refuses_log(self, change, why):
        """make, given the honest log changed by `change`, refuses for exactly `why` (and its own suffix) before it
        signs anything: no package, and the robot folder holds no record."""
        real = kit.job_log
        kit.job_log = lambda: change(real())
        try:
            self.assert_make_refused(f"{why}; make signs nothing the check would refuse")
        finally:
            kit.job_log = real

    SEPARATORS = (("\r", "U+000D CR (carriage return)"), ("\x0b", "U+000B VT (vertical tab)"),
                  ("\x0c", "U+000C FF (form feed)"), ("\x1c", "U+001C FS (file separator)"),
                  ("\x1d", "U+001D GS (group separator)"), ("\x1e", "U+001E RS (record separator)"),
                  ("\x85", "U+0085 NEL (next line)"), (" ", "U+2028 LS (line separator)"),
                  (" ", "U+2029 PS (paragraph separator)"), ("﻿", "U+FEFF BOM (byte-order mark)"),
                  ("‮", "U+202E RLO (right-to-left override)"), ("\x1b", "U+001B ESC (escape)"),
                  ("\x00", "U+0000 NUL"))
    COL = len("120 self-test ok") + 1

    def test_make_refuses_a_log_with_a_separator_or_control_character_inside_a_line_naming_it(self):
        for ch, name in self.SEPARATORS:
            with self.subTest(name=name):
                self.assert_make_refuses_log(
                    lambda log, ch=ch: log.replace(b"self-test ok", ("self-test ok" + ch + "999 x").encode(), 1),
                    TEXT_REFUSED.format(2, name, self.COL))

    def test_the_check_refuses_a_signed_log_with_a_separator_inside_a_line_naming_it(self):
        """CR, FS, NEL and U+2028 inside line 2, each signed by a signer that does not apply make's rules (every
        signature real): each is refused by the check, naming the character."""
        for ch, name in (self.SEPARATORS[0], self.SEPARATORS[3], self.SEPARATORS[6], self.SEPARATORS[7]):
            with self.subTest(name=name):
                pkg = self.make_with_log(f"sep-{ord(ch):x}", lambda log, ch=ch: log.replace(
                    b"self-test ok", ("self-test ok" + ch + "999 x").encode(), 1))
                self.assertEqual(check(pkg), ([TEXT_REFUSED.format(2, name, self.COL)], None))

    def test_make_refuses_crlf_and_cr_only_logs_naming_the_cr(self):
        for name, change in (("crlf", lambda log: log.replace(b"\n", b"\r\n")),
                             ("cr-only", lambda log: log.replace(b"\n", b"\r"))):
            with self.subTest(name=name):
                self.assert_make_refuses_log(change, TEXT_REFUSED.format(1, "U+000D CR (carriage return)",
                                                                         len(START) + 1))

    def test_make_refuses_a_log_that_is_not_utf8(self):
        self.assert_make_refuses_log(lambda log: log.replace(b"self-test ok", b"self-test \xff ok", 1),
                                     f"job.log: byte {len(START) + 1 + len('120 self-test ')} (line 2) is not UTF-8 "
                                     "text; job.log is read as UTF-8 text, so it is refused")

    def test_make_refuses_a_line_with_no_time_naming_it_never_with_a_traceback(self):
        """A blank line, a TAB after the time, a quoted line break of a CSV export and a 16-digit time: before, make
        crashed in int() on the first three and signed the fourth, which the check then refused."""
        no_time = ("job.log: line {} does not start with its time in ms: 1 to 15 digits, then a space or the "
                   "line's end")
        for name, change, line in (
                ("blank", lambda log: log.replace(b"\n120 ", b"\n\n120 ", 1), 2),
                ("tab", lambda log: log.replace(b"\n120 ", b"\n120\t", 1), 2),
                ("csv", lambda log: log.replace(b"self-test ok", b'self-test "ok\nstill ok"', 1), 3),
                ("16-digit", lambda log: log.replace(b"\n120 ", b"\n1000000000000120 ", 1), 2)):
            with self.subTest(name=name):
                self.assert_make_refuses_log(change, no_time.format(line))

    def test_make_refuses_a_log_with_no_final_newline_or_running_backwards(self):
        self.assert_make_refuses_log(lambda log: log[:-1], "job.log: its last line does not end with a newline, so "
                                                           "it is not a whole line yet")
        self.assert_make_refuses_log(lambda log: log.replace(b" ok\n", b" ok\n500 clock set back\n", 1),
                                     "job.log: line 6 says time 500, before line 5's time 1300; times may not "
                                     "run backwards")

    def test_make_refuses_a_log_over_any_cap_the_check_applies(self):
        """The size cap, the line cap and the record cap: before, make signed each and the check refused it."""
        def big(log):
            pad = b"".join(b"16700 " + b"x" * 993 + b"\n" for _ in range(kit.MAX_LOG // 1000 + 1))
            return log.replace(END + b"\n", pad + END + b"\n")
        n = len(big(kit.job_log()))
        self.assert_make_refuses_log(big, f"job.log: {n} bytes, over the cap of {kit.MAX_LOG} bytes the check reads")
        long = b"120 " + b"x" * kit.MAX_LINE
        self.assert_make_refuses_log(lambda log: log.replace(b"120 self-test ok: lidar, camera, ultrasonic probe, "
                                                             b"tether", long, 1),
                                     f"job.log: line 2 is {len(long)} bytes, over the cap of {kit.MAX_LINE} bytes for "
                                     f"one line; a longer line is refused, also an honest one")

        def many(log):
            return log.replace(END + b"\n", b"".join(b"%d tick\n" % (17000 + 1000 * i) for i in range(40)) +
                               b"60000 " + END.split(b" ", 1)[1] + b"\n")
        k = len(kit.chunks(many(kit.job_log())))
        self.assertGreater(k + 1, kit.MAX_ROBOT_RECORDS)
        self.assert_make_refuses_log(many, f"job.log: {k} chunks; with the hand-over that is {k + 1} records, over "
                                           f"the robot log's cap of {kit.MAX_ROBOT_RECORDS} records the check verifies")

    def test_make_prints_the_job_and_the_log_sha256_to_hand_over(self):
        pkg = os.path.join(self.t, "printed")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(kit.main(["make", pkg] + make_args(pkg)), 0)
        h = kit.sha(kit.read(pkg, "job.log"))
        self.assertIn(f"  job: J-0412; job.log SHA-256: {h}", out.getvalue().splitlines())
        self.assertIn(f"--expect-job J-0412 --expect-log-sha256 {h}", out.getvalue())

    # ── links inside the package ──

    def test_a_symbolic_link_anywhere_in_the_package_is_refused(self):
        """A folder or file of the package replaced by a link to an identical copy outside it: before, the copy
        decided the verdict (VALID), and a later change there would change it."""
        for where in (("handover",), ("anchor",), ("robot-log", "records"), ("robot-log", "chain.json"),
                      ("customer-log",), ("job.log",)):
            with self.subTest(where=where):
                self.setUp()
                p = self.path(*where)
                outside = os.path.join(self.t, "outside-" + "-".join(where) + "-" + os.path.basename(self.pkg))
                os.rename(p, outside)
                os.symlink(outside, p)
                self.assertEqual(check(self.pkg), ([f"package: {os.path.join(*where)} is a symbolic link; a package "
                                                    "holds its files and folders themselves, so a link, whose target "
                                                    "lies wherever it points, is refused"], None))

    def test_a_file_with_a_second_name_is_refused(self):
        for where in (("job.log",), ("handover", "document.txt")):
            with self.subTest(where=where):
                self.setUp()
                os.link(self.path(*where), os.path.join(self.t, "second-name-" + os.path.basename(self.pkg)))
                self.assertEqual(check(self.pkg), ([f"package: {os.path.join(*where)} has another name (a hard "
                                                    "link), so its bytes can be changed from outside the package; "
                                                    "give a copy; refused"], None))

    # ── one changed byte in a file the check reads ──

    def test_one_changed_byte_in_random_hex_chain_txt_chain_json_or_anchor_json_is_refused(self):
        """Each change leaves the meaning the same (case, spacing, a line end), so before they all checked VALID."""
        rand_why = ["handover: random.hex is not 64 lower-case hex digits and a newline, as make writes it; one "
                    "form only, so one changed byte is refused"]
        cases = [(("handover", "random.hex"), f, rand_why) for f in (
                    lambda b: b[:-1] + b"\x0b", lambda b: b[:-1] + b" \n", lambda b: b.upper(),
                    lambda b: b[:-1] + b"\r\n")]
        for side in ("robot-log", "customer-log"):
            why = [f"{side}/chain.txt: not byte for byte the lines the notebook writes for its records (each record's "
                   "SHA-256 in lower-case hex, then a newline); one form only, so one changed byte is refused"]
            cases += [((side, "chain.txt"), f, why) for f in (
                lambda b: b[:-1] + b"\x0b", lambda b: b[:-1] + b" \n", lambda b: b.replace(b"\n", b"\r\n"),
                lambda b: b + b"\n")]
            cases.append(((side, "chain.json"), lambda b: json.dumps(json.loads(b), indent=1).encode() + b"\n",
                          [f"{side}: chain.json is not byte for byte in the form notebook.py init writes it "
                           '({"chain_id": ..., "genesis_hash": ...} on one line, then a newline); one form only, so '
                           "one changed byte is refused"]))
        cases.append((("anchor", "anchor.json"), lambda b: b[:-1],
                      ['anchor: anchor.json is not byte for byte what make writes ({"status": "not-anchored"} and a '
                       'newline); one form only, so one changed byte is refused']))
        for i, (where, change, why) in enumerate(cases):
            with self.subTest(i=i, where=where):
                self.setUp()
                self.rewrite(change, *where)
                self.assertEqual(check(self.pkg), (why, None))

    # ── each remaining refusal, reached on its own: the input passes every check before it ──

    def test_a_pin_file_that_is_not_a_pin_is_refused(self):
        """The robot's pin given is a file kept outside the package, with one name, holding text that is not
        the two pin lines: the pin checks before it pass, so only the pin's own form can refuse it."""
        robot, customer = PINS["template"]
        bad = os.path.join(self.t, "outside-pins", "not-a-pin.pin")
        with open(bad, "w") as f:
            f.write("tet-ed25519:" + "0" * 64 + "\n")
        self.assertEqual(kit.check(self.pkg, bad, customer), ([
            f"pins: --robot-pin {bad} is not a pin file: two lines, tet-ed25519:<64 hex> and tet-mldsa44:<64 hex>"],
            None))

    def test_a_missing_job_log_is_refused_as_missing(self):
        os.remove(self.path("job.log"))
        self.assertEqual(check(self.pkg), (["package: job.log is missing or not a plain file"], None))

    def test_a_job_log_the_check_cannot_open_is_refused_naming_it(self):
        os.chmod(self.path("job.log"), 0)
        try:
            self.assertEqual(check(self.pkg), (["package: job.log: Permission denied"], None))
        finally:
            os.chmod(self.path("job.log"), 0o600)

    def test_an_entry_the_check_can_list_but_not_look_at_is_refused(self):
        """A folder that can be listed (read) but not entered (no search bit): its file's name is seen and its
        kind cannot be told, so it is refused, never skipped."""
        d = self.path("x")
        os.makedirs(d)
        with open(os.path.join(d, "f"), "w") as f:
            f.write("x")
        os.chmod(d, 0o444)
        try:
            self.assertEqual(check(self.pkg), (["package: x/f cannot be read, so the check cannot tell what it is; "
                                                "refused"], None))
        finally:
            os.chmod(d, 0o700)

    def test_a_log_side_that_is_a_file_is_refused_as_not_a_folder(self):
        for side in ("robot-log", "customer-log"):
            with self.subTest(side=side):
                self.setUp()
                shutil.rmtree(self.path(side))
                with open(self.path(side), "w") as f:
                    f.write("{}\n")
                self.assertEqual(check(self.pkg), ([f"{side}: is not a folder"], None))

    def test_two_logs_bound_to_different_chains_are_refused(self):
        """The customer's chain.json names another genesis hash, in the exact form init writes: each side's
        binding passes on its own, so only their comparison can refuse it."""
        with open(self.path("customer-log", "chain.json")) as f:
            c = json.load(f)
        c["genesis_hash"] = "0x" + "ab" * 32
        self.write_chain(("customer-log",), json.dumps(c) + "\n")
        self.assertEqual(check(self.pkg), (["package: the two logs are signed for different chains"], None))

    def test_a_chain_json_that_changes_while_it_is_read_is_refused(self):
        """Fault injection: the robot's chain.json is rewritten, in the exact form init writes, between the
        check's own reads and the notebook's read of it. Every check of the file passes, so only the
        comparison of the two reads can refuse it."""
        real = kit.nb.chain_env

        def changed(d):
            with open(os.path.join(d, "chain.json")) as f:
                c = json.load(f)
            c["chain_id"] = "another-chain"
            with open(os.path.join(d, "chain.json"), "w") as f:
                f.write(json.dumps(c) + "\n")
            return real(d)

        kit.nb.chain_env = changed
        try:
            self.assertEqual(check(self.pkg), (["robot-log: chain.json changed while being read; refused"], None))
        finally:
            kit.nb.chain_env = real

    def test_a_permits_entry_that_is_not_a_folder_is_refused(self):
        for side in ("robot-log", "customer-log"):
            with self.subTest(side=side):
                self.setUp()
                os.rmdir(self.path(side, "permits"))
                with open(self.path(side, "permits"), "w") as f:
                    f.write("")
                self.assertEqual(check(self.pkg), ([f"{side}/permits: cannot be listed; refused"], None))

    def test_a_reading_that_is_not_an_object_is_refused(self):
        self.assert_record_refused("reading-text", "robot-log", lambda r: r.update(reading="two-party"),
                                   "its reading is not an object")

    def test_a_reading_missing_a_field_is_refused(self):
        self.assert_record_refused("reading-no-unit", "robot-log", lambda r: r["reading"].pop("unit"),
                                   "its reading has no 'unit' field")

    def test_a_reading_whose_value_is_not_text_is_refused(self):
        self.assert_record_refused("reading-number", "robot-log", lambda r: r["reading"].update(value=5),
                                   "its reading's unit or value is not text")

    def test_a_two_sided_package_whose_robot_log_holds_no_hand_over_is_refused(self):
        """The hand-over record and its chain.txt line taken off the robot's log; the customer side kept. The
        robot's log still verifies, so only the rule that it ends with a hand-over can refuse it."""
        rec_dir = self.path("robot-log", "records")
        last = self.records(self.pkg, "robot-log")
        os.remove(os.path.join(rec_dir, f"{last}.json"))
        os.remove(os.path.join(rec_dir, f"{last}.json.sig.json"))
        self.rewrite(lambda b: b"".join(b.splitlines(keepends=True)[:-1]), "robot-log", "chain.txt")
        self.assert_log_verifies(self.pkg, "robot-log")
        self.assertEqual(check(self.pkg), (["robot log: holds no hand-over record; it must end with one"], None))

    @staticmethod
    def after_chunk(k, extra):
        """A notebook wrapper for make: after the k-th chunk record (1-based), `extra(real, argv, stdin)` too."""
        count = itertools.count(1)

        def wrapped(real, argv, stdin):
            out = real(argv, stdin)
            if argv[0] == "record" and json.loads(stdin)["unit"] == kit.UNIT and next(count) == k:
                extra(real, argv, stdin)
            return out
        return wrapped

    def test_a_signed_chunk_record_that_is_not_a_chunk_line_is_refused(self):
        """make signs, after chunk 5, a record of the chunk unit whose value is not a chunk line. The log
        verifies and holds only chunk records before the hand-over, so only the chunk line's form refuses it."""
        def bad(real, argv, stdin):
            real(argv, json.dumps({"value": "joblog-chunk 6 of job J-0413", "unit": kit.UNIT}))

        pkg, _ = self.made_patched("not-a-chunk-line", notebook=self.after_chunk(6, bad))
        self.assert_log_verifies(pkg, "robot-log")
        self.assertEqual(check(pkg), (["chunk record 7: not a chunk line"], None))

    def test_a_chunk_signed_twice_is_refused_as_the_next_one_missing(self):
        """make signs chunk 2 twice (records 3 and 4): every record is a chunk line, so only the chunks'
        numbering can refuse it."""
        pkg, _ = self.made_patched("chunk-twice", notebook=self.after_chunk(3, lambda real, argv, stdin:
                                                                              real(argv, stdin)))
        self.assert_log_verifies(pkg, "robot-log")
        self.assertEqual(check(pkg), (["chunk 3: missing (record 4 is chunk 2)"], None))

    def test_a_chunk_that_starts_after_the_byte_the_one_before_ends_is_refused(self):
        """Chunk 1 signed one byte later and one byte shorter, its hash over exactly those bytes: the chunks
        still end where job.log ends, so only the start of chunk 1 refuses it."""
        def gap(real, log):
            c = real(log)
            o, n, a, b = c[1]
            return c[:1] + [(o + 1, n - 1, a, b)] + c[2:]

        pkg, _ = self.made_patched("gap", chunks=gap)
        start = kit.chunks(kit.job_log())[1][0]
        self.assertEqual(check(pkg), ([f"chunk 1: starts at byte {start + 1}, not {start}"], None))

    def test_a_robot_log_holding_the_hand_over_and_no_chunk_is_refused(self):
        pkg, _ = self.made_patched("no-chunks", chunks=lambda real, log: [])
        self.assertEqual(self.records(pkg, "robot-log"), 1)
        self.assert_log_verifies(pkg, "robot-log")
        self.assertEqual(check(pkg), (["chunks: the robot's log holds no signed chunk"], None))

    def test_make_refuses_an_empty_job_log(self):
        self.assert_make_refuses_log(lambda log: b"", "job.log: empty")

    def test_make_refuses_a_log_that_names_no_job(self):
        self.assert_make_refuses_log(self.no_job, (
            "job.log: no line says which job this is (a start line such as '0 job J-0412 start: tank "
            "inspection'), so nobody checking the log could tell which job it records"))

    def test_make_with_its_log_rules_off_still_refuses_a_line_with_no_time_and_never_with_a_traceback(self):
        """make's own log rules (make_log_problem) turned off: its chunker still refuses a line with no time,
        naming the line, as a refusal, never a crash."""
        real = kit.job_log
        kit.job_log = lambda: real().replace(START + b"\n", START + b"\nx no time\n", 1)
        pkg = os.path.join(self.t, f"refused-{next(REFUSED)}")
        robot = new_robot(self.t, os.path.basename(pkg))[0]
        try:
            with make_signs_any_log():
                kit.make(pkg, robot, CUSTOMER["key"])
            raised = None
        except Exception as e:  # noqa: BLE001 - a crash must fail this test, not error it
            raised = e
        finally:
            kit.job_log = real
        self.assertEqual((type(raised), str(raised)), (kit.Fail, "job.log: line 2 does not start with its time in ms"))
        self.assertFalse(os.path.lexists(pkg))
        self.assertEqual(kit.nb.read_head(robot)[0], 0)


CUSTOMER_PIN_FOR_ALONE = ("pins: --customer-pin given, but this package is signed by the operator only (it holds no "
                         "customer-log and no handover), so no key of the customer signed anything in it; check it "
                         "with --robot-pin alone")


class OperatorOnly(unittest.TestCase):
    """make without --customer-key: the package leaves the operator signed by the robot's key only, and its
    check names that, through the real notebook.py and tet-cli."""

    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.mkdtemp(prefix="operator-kit-alone-")
        cls.made = os.path.join(cls.t, "made")
        cls.robot, cls.pin = new_robot(cls.t, "made")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cls.rc = kit.main(["make", cls.made, "--robot-dir", cls.robot])
        cls.out = out.getvalue()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.t)

    def setUp(self):
        self.pkg = os.path.join(tempfile.mkdtemp(dir=self.t), "pkg")
        shutil.copytree(self.made, self.pkg)

    def run_main(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = kit.main(["check", self.pkg] + list(args))
        return rc, out.getvalue().splitlines()

    def test_make_without_a_customer_key_signs_for_the_operator_only(self):
        self.assertEqual(self.rc, 0)
        self.assertEqual(self.out.splitlines()[0],
                         f"made {self.made}: 17 chunks signed by the robot's key only, no hand-over, not anchored")
        self.assertEqual(sorted(os.listdir(self.made)), ["anchor", "job.log", "pins", "robot-log"])
        self.assertEqual(os.listdir(os.path.join(self.made, "pins")), ["robot.pin"])
        recs = sorted(n for n in os.listdir(os.path.join(self.made, "robot-log", "records")) if n.endswith(".json")
                      and not n.endswith(".sig.json"))
        units = {json.loads(kit.read(self.made, "robot-log", "records", n))["reading"]["unit"] for n in recs}
        self.assertEqual((len(recs), units), (17, {kit.UNIT}))

    def test_its_check_says_it_is_signed_by_the_operator_only(self):
        with open(os.path.join(self.made, "job.log"), "rb") as f:
            log_sha = kit.sha(f.read())
        rc, lines = self.run_main("--robot-pin", self.pin, "--expect-job", "J-0412", "--expect-log-sha256", log_sha)
        self.assertEqual(rc, 0, lines)
        self.assertEqual(lines[0], "VALID: signed by the operator only (the robot's key, from --robot-pin); no countersign in this package")
        self.assertIn("  customer key: none; this package is signed by the operator only", lines)
        self.assertNotIn("  - " + kit.SHOWS[1], lines)  # the two-sided hand-over line is not claimed
        self.assertIn("  - " + kit.DOES_NOT_SHOW_ALONE[0], lines)

    def test_its_check_names_the_one_pin_file_it_was_given(self):
        """A check with --robot-pin alone reads one pin file: its list says so, and never 'both pin files'."""
        rc, lines = self.run_main("--robot-pin", self.pin)
        self.assertEqual(rc, 0, lines)
        self.assertIn("  - that the pin handed to the check is the right one: it takes the robot's pin from the file "
                      "given with --robot-pin, outside the package, and trusts that file; here one person made that "
                      "pin file and handed it over", lines)
        self.assertEqual([x for x in lines if "both pin files" in x or "each side's pin" in x], [])

    def test_a_customer_pin_for_it_is_refused(self):
        _, other_pin = new_robot(self.t, "a-customer")  # a real pin of another key, kept outside the package
        self.assertEqual(kit.check(self.pkg, self.pin, other_pin), ([CUSTOMER_PIN_FOR_ALONE], None))

    def test_no_robot_pin_is_refused(self):
        self.assertEqual(kit.check(self.pkg, None, None),
                         (["pins: no --robot-pin given; the check takes each side's pin from a file kept outside "
                           "the package, never from the package itself"], None))

    def test_a_changed_byte_in_its_log_is_refused_for_its_chunk(self):
        with open(os.path.join(self.pkg, "job.log"), "rb") as f:
            log = f.read()
        i = log.index(b"probe 9")
        with open(os.path.join(self.pkg, "job.log"), "wb") as f:
            f.write(log[:i] + b"Probe 9" + log[i + 7:])
        n = next(k for k, (off, ln, _, _) in enumerate(kit.chunks(log)) if off <= i < off + ln)
        self.assertEqual(kit.check(self.pkg, self.pin, None),
                         ([f"chunk {n}: the bytes in job.log differ from the signed hash"], None))

    def test_its_log_naming_two_jobs_is_refused(self):
        """The robot signs a log in which a second job starts before the first ends. With no hand-over, every
        signature is valid and every chunk matches, so only the one-job rule on job.log can refuse it."""
        real = kit.job_log
        kit.job_log = lambda: real().replace(b"\n2000 ", b"\n1950 job J-0413 start: other tank\n2000 ", 1)
        pkg = os.path.join(self.t, "two-jobs")
        robot, pin = new_robot(self.t, "two-jobs")
        try:
            with contextlib.redirect_stdout(io.StringIO()), make_signs_any_log():
                self.assertEqual(kit.main(["make", pkg, "--robot-dir", robot]), 0)
        finally:
            kit.job_log = real
        n = kit.read(pkg, "job.log").split(b"\n").index(b"1950 job J-0413 start: other tank") + 1
        self.assertEqual(kit.check(pkg, pin, None),
                         ([f"job.log does not name one job from its start to its end: line {n} mentions a job start "
                           "or end between the job's start line and its end line"], None))


class InstallPage(unittest.TestCase):
    """INSTALL.md, the page for a firm with no engineer: it says what this version cannot do, and every refusal
    it quotes is the kit's own text, so the page cannot drift from what the kit prints."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(HERE, "INSTALL.md"), encoding="utf-8") as f:
            cls.page = f.read()

    def test_it_says_what_this_version_cannot_do(self):
        for must in ("**In this version the kit signs only its own made-up job log**",
                     "It cannot take your robot's log yet.",
                     "The site's side does not countersign in a browser in this version.",
                     "Nothing is put on a chain.", "**That the job happened**", "**That this is the job you agreed**",
                     "**That it is the only record of the job.**", "**Anything on a chain.**"):
            self.assertIn(must, self.page)

    def test_every_refusal_it_quotes_is_the_kits_own_text(self):
        with open(os.path.join(HERE, "kit.py"), encoding="utf-8") as f:
            source = f.read()
        quoted = ("(--expect-job), but this package is job", ": the bytes in job.log differ from the signed hash",
                  ": already holds records", "is wider than 0600; chmod 600 it", "exists; make writes a new folder",
                  "make signs nothing the check would refuse",
                  "What a VALID would show", "  give these two to the customer with the package; they check it with ")
        page = " ".join(self.page.split())  # a quote may wrap across lines of the page
        for q in quoted:
            with self.subTest(q=q):
                self.assertTrue(" ".join(q.split()) in page, q)
                self.assertTrue(q in source, q)


if __name__ == "__main__":
    unittest.main()
