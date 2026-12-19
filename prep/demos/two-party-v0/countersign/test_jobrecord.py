#!/usr/bin/env python3
"""The job record end to end, on the real path: the operator's notebook signs with tet-cli, the contact
countersigns with the countersign page's own code (countersign_cli.mjs runs the scripts of the built
page in node), and jobrecord.py check verifies both with tet-cli. Needs TET_CLI and node.

    TET_CLI=target/debug/tet-cli python3 prep/demos/two-party-v0/countersign/test_jobrecord.py

Each must-be-refused case breaks one thing. A half is broken by putting in a VALID signature of the same
key over other bytes, once per half, so only a check of that half refuses it.
"""

import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import jobrecord as jr  # noqa: E402
import samples  # noqa: E402
import twoparty as tp  # noqa: E402

CLI_JS = os.path.join(HERE, "countersign_cli.mjs")
FAULTY = os.path.join(os.path.dirname(HERE), "faulty_tet_cli.sh")  # the real tet-cli, failing at one chosen call
LOG = b"t=0 start job J-7\nt=1 box 7 placed on shelf 3\nt=2 end job J-7\n"


def node(*argv):
    return subprocess.run(["node", CLI_JS, *argv], capture_output=True, text=True, timeout=120)


def problem_lines(text):
    lines = text.splitlines()
    return [ln[2:] for ln in lines[lines.index(next(x for x in lines if x.startswith("VERDICT: "))) + 1:] if ln.startswith("  ") and not ln.startswith("  - ")]


@unittest.skipUnless(os.path.isfile(tp.cli()) and os.access(tp.cli(), os.X_OK) and shutil.which("node"),
                     "set TET_CLI to a tet-cli binary and put node on PATH")
class JobRecord(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.mkdtemp(prefix="job-record-test-")
        cls.m = samples.Maker(os.path.join(cls.t, "samples"))
        cls.A, cls.B = cls.m.A, cls.m.B  # A: the operator's notebook; B's device.key: the contact's key file
        cls.key = os.path.join(cls.B, "device.key")
        cls.honest = cls.handover("honest", LOG, "box 7 placed on shelf 3", countersign=True)
        cls.other = cls.handover("other", LOG + b"t=3 again\n", "box 7 placed on shelf 4", countersign=True)

    @classmethod
    def tearDownClass(cls):
        cls.m.close()
        shutil.rmtree(cls.t, ignore_errors=True)

    @classmethod
    def handover(cls, name, log, summary, countersign=False, operator=None):
        d = os.path.join(cls.t, name + "-log")
        os.makedirs(d)
        with open(os.path.join(d, "job.log"), "wb") as f:
            f.write(log)
        out = os.path.join(cls.t, name)
        jr.make(operator or cls.A, os.path.join(d, "job.log"), summary, out)
        if countersign:
            r = node(out, cls.key)
            assert r.returncode == 0, r.stderr
        return out

    def copy(self, name):
        d = os.path.join(tempfile.mkdtemp(dir=self.t), name)
        shutil.copytree(self.honest, d)
        return d

    def load(self, d, name):
        with open(os.path.join(d, name)) as f:
            return json.load(f)

    def save(self, d, name, obj):
        with open(os.path.join(d, name), "w") as f:
            json.dump(obj, f)

    def assertRefused(self, d, problem):
        rc, text = jr.check(d)
        self.assertEqual(rc, 1, text)
        self.assertEqual(problem_lines(text), [problem], text)
        return text

    def test_an_honest_record_names_both_sides_and_the_log(self):
        rc, text = jr.check(self.honest)
        self.assertEqual(rc, 0, text)
        op, ct = tp.pin_of(self.A), tp.pin_of(self.B)
        self.assertIn(f"OPERATOR: signed, both halves: {op[0]} {op[1]}\n", text)
        self.assertIn(f"CONTACT: countersigned, both halves: {ct[0]} {ct[1]}\n", text)
        self.assertIn("VERDICT: both keys signed this record (the operator's and the contact's)\n", text)
        self.assertIn("LOG: job.log in the folder is the one signed", text)

    def test_the_page_derives_from_a_kit_key_file_the_pin_tet_cli_derives(self):
        r = node("--pin", self.key)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(tuple(r.stdout.split()), tp.pin_of(self.B))

    def outside_pins(self):
        """A folder outside every record folder holding op, ct and chain.json: what the checker holds."""
        pins = tempfile.mkdtemp(dir=self.t)
        for n, d in (("op", self.A), ("ct", self.B)):
            shutil.copyfile(os.path.join(d, "device.pin"), os.path.join(pins, n))
        shutil.copyfile(os.path.join(self.honest, "chain.json"), os.path.join(pins, "chain.json"))
        return pins

    def assertInsideRefused(self, d, op, ct, chain, flag):
        rc, text = jr.check(d, op, ct, chain)
        self.assertEqual((rc, text), (1, f"NOT CHECKED: {flag}: is inside the folder being checked; "
                                         "give a copy kept outside it\n"))

    def test_pins_and_chain_inside_the_folder_are_refused_by_their_flag(self):
        pins, d = self.outside_pins(), self.copy("inside")
        shutil.copyfile(os.path.join(pins, "ct"), os.path.join(d, "contact.pin"))
        op, ct, chain = (os.path.join(pins, n) for n in ("op", "ct", "chain.json"))
        self.assertInsideRefused(d, os.path.join(d, "operator.pin"), ct, chain, "--pin-operator")
        self.assertInsideRefused(d, op, os.path.join(d, "contact.pin"), chain, "--pin-contact")
        self.assertInsideRefused(d, op, ct, os.path.join(d, "chain.json"), "--chain")

    def test_a_pin_reached_through_a_link_from_outside_into_the_folder_is_refused(self):
        pins, d = self.outside_pins(), self.copy("linked-in")
        shutil.copyfile(os.path.join(pins, "ct"), os.path.join(d, "contact.pin"))
        os.symlink(d, os.path.join(pins, "door"))  # outside/door -> the record folder
        self.assertInsideRefused(d, os.path.join(pins, "op"), os.path.join(pins, "door", "contact.pin"),
                                 os.path.join(pins, "chain.json"), "--pin-contact")

    def test_a_pin_reached_through_a_link_in_the_folder_to_outside_is_refused(self):
        pins, d = self.outside_pins(), self.copy("linked-out")
        os.symlink(pins, os.path.join(d, "door"))  # the record folder's door -> outside: the folder chooses
        self.assertInsideRefused(d, os.path.join(d, "door", "op"), os.path.join(pins, "ct"),
                                 os.path.join(pins, "chain.json"), "--pin-operator")

    def test_a_pin_outside_that_is_a_hard_link_to_a_file_in_the_folder_is_refused(self):
        pins, d = self.outside_pins(), self.copy("hard-linked")
        os.link(os.path.join(pins, "ct"), os.path.join(d, "contact.pin"))  # one file, a name in each folder
        self.assertInsideRefused(d, os.path.join(pins, "op"), os.path.join(pins, "ct"),
                                 os.path.join(pins, "chain.json"), "--pin-contact")

    def test_a_pin_hard_linked_into_a_subfolder_the_walk_cannot_list_is_refused(self):
        pins, d = self.outside_pins(), self.copy("hard-linked-hidden")
        hidden = os.path.join(d, ".x")
        os.makedirs(hidden)
        os.link(os.path.join(pins, "ct"), os.path.join(hidden, "contact.pin"))
        os.chmod(hidden, 0)
        self.addCleanup(os.chmod, hidden, 0o700)
        if os.access(hidden, os.R_OK):
            self.skipTest("running as a user who can read a mode-000 folder")
        rc, text = jr.check(d, *(os.path.join(pins, n) for n in ("op", "ct", "chain.json")))
        self.assertEqual((rc, text), (1, "NOT CHECKED: --pin-contact: has 2 names (a hard link), so its other name may "
                                         "be inside the folder; give a plain copy kept outside it\n"))

    def test_a_folder_too_large_to_walk_for_the_inside_test_is_refused_naming_the_bound(self):
        pins, d = self.outside_pins(), self.copy("many")
        os.makedirs(os.path.join(d, "extra"))
        for i in range(jr.MAX_FOLDER_NAMES):
            open(os.path.join(d, "extra", str(i)), "w").close()
        rc, text = jr.check(d, *(os.path.join(pins, n) for n in ("op", "ct", "chain.json")))
        self.assertEqual((rc, text), (1, f"NOT CHECKED: the folder: holds more than {jr.MAX_FOLDER_NAMES} files and "
                                         "folders, the bound of this check\n"))

    def test_pins_kept_outside_the_folder_are_compared(self):
        pins = self.outside_pins()
        rc, text = jr.check(self.honest, os.path.join(pins, "op"), os.path.join(pins, "ct"), os.path.join(pins, "chain.json"))
        self.assertEqual(rc, 0, text)
        self.assertIn("FROM: the pins and the chain came from outside this folder\n", text)
        rc, text = jr.check(self.honest, os.path.join(pins, "op"), os.path.join(pins, "op"))
        self.assertEqual(rc, 1, text)
        ct = tp.pin_of(self.B)
        self.assertEqual(problem_lines(text), [f"contact: signed by {ct[0]} {ct[1]}, not --pin-contact"], text)

    def wrong_pin_lines(self, signer, pinned):
        """The problems a record signed by `signer` gives when --pin-operator holds `pinned`, nothing else wrong."""
        return ["operator: the record names another operator than --pin-operator",
                f"operator: the record names {signer[0]} as its operator; this key is not the one you were given by the "
                f"operator ({pinned[0]} in --pin-operator): stop, ask them",
                f"operator: signed by {signer[0]}, not the pinned {pinned[0]}"]

    def test_a_record_signed_correctly_by_another_operator_key_is_refused_by_the_pin_alone(self):
        stranger = self.m.new_notebook("stranger-operator")
        d = self.handover("stranger", LOG, "box 7 placed on shelf 3", countersign=True, operator=stranger)
        pins = self.outside_pins()
        op, ct, chain = (os.path.join(pins, n) for n in ("op", "ct", "chain.json"))
        shutil.copyfile(os.path.join(stranger, "device.pin"), os.path.join(pins, "stranger"))
        rc, text = jr.check(d, os.path.join(pins, "stranger"), ct, chain)  # its own signer's pin: every check passes
        self.assertEqual(rc, 0, text)
        rc, text = jr.check(d, op, ct, chain)  # the operator the contact was given: only the pin differs
        self.assertEqual(rc, 1, text)
        self.assertEqual(problem_lines(text), self.wrong_pin_lines(tp.pin_of(stranger), tp.pin_of(self.A)), text)

    def test_the_contacts_own_pin_given_as_the_operators_names_the_pin_not_the_countersign(self):
        pins = self.outside_pins()
        ct, chain = os.path.join(pins, "ct"), os.path.join(pins, "chain.json")
        rc, text = jr.check(self.honest, ct, ct, chain)
        self.assertEqual(rc, 1, text)
        self.assertEqual(problem_lines(text), self.wrong_pin_lines(tp.pin_of(self.A), tp.pin_of(self.B)), text)

    def swap_half(self, d, part, prefix):
        """Put into `part` of countersigned.json (and sig-operator.json for the operator) the same key's
        valid signature of one half over the other record."""
        mine, other = self.load(d, "countersigned.json"), self.load(self.other, "countersigned.json")
        i = next(i for i, s in enumerate(mine[part]["signatures"]) if s["keyid"].startswith(prefix))
        mine[part]["signatures"][i] = next(s for s in other[part]["signatures"] if s["keyid"].startswith(prefix))
        self.save(d, "countersigned.json", mine)
        if part == "operator":
            self.save(d, "sig-operator.json", mine["operator"])

    HALVES = (("tet-ed25519:", "ed25519 signature verification failed: Ed25519Failed"),
              ("tet-mldsa44:", "ml-dsa-44 signature verification failed: invalid ml-dsa signature"))

    def test_one_half_of_the_contact_broken_at_a_time(self):
        for prefix, why in self.HALVES:
            with self.subTest(half=prefix):
                d = self.copy("contact-" + prefix[4:-1])
                self.swap_half(d, "contact", prefix)
                text = self.assertRefused(d, f"contact: {why}")
                self.assertIn("CONTACT: NOT VALID", text)
                self.assertIn("OPERATOR: signed, both halves", text)

    def test_one_half_of_the_operator_broken_at_a_time(self):
        for prefix, why in self.HALVES:
            with self.subTest(half=prefix):
                d = self.copy("operator-" + prefix[4:-1])
                self.swap_half(d, "operator", prefix)
                text = self.assertRefused(d, f"operator: {why}")
                self.assertIn("OPERATOR: NOT VALID", text)

    def test_a_record_changed_after_the_operator_signed(self):
        d = self.copy("changed-record")
        with open(os.path.join(d, "record.bin"), "rb") as f:
            rec = jr.decode(f.read())
        rec["summary"] = "box 8 placed on shelf 3"
        with open(os.path.join(d, "record.bin"), "wb") as f:
            f.write(jr.encode(rec))
        rc, text = jr.check(d)
        self.assertEqual(rc, 1, text)
        got = problem_lines(text)
        self.assertEqual(len(got), 2, text)
        self.assertTrue(got[0].startswith("operator: "), text)
        self.assertEqual(got[1], "contact: countersigned.json: is over other bytes than record.bin")
        # And the page will not countersign it.
        os.remove(os.path.join(d, "countersigned.json"))
        r = node(d, self.key)
        self.assertEqual((r.returncode, r.stderr.strip()), (1, "sig-operator.json: is over other bytes than this record"))

    def test_a_second_countersign(self):
        # The page will not sign a countersigned file again.
        d = self.copy("second-page")
        shutil.copyfile(os.path.join(d, "countersigned.json"), os.path.join(d, "sig-operator.json"))
        os.remove(os.path.join(d, "countersigned.json"))
        r = node(d, os.path.join(self.A, "device.key"))
        self.assertEqual((r.returncode, r.stderr.strip()),
                         (1, f"this record is already countersigned by {tp.pin_of(self.B)[0]}; it is not signed twice"))
        # A folder that already holds a countersign: the page's code will not sign it again.
        d = self.copy("second-beside")
        r = node(d, os.path.join(self.A, "device.key"))
        self.assertEqual((r.returncode, r.stderr.strip()),
                         (1, f"this record is already countersigned by {tp.pin_of(self.B)[0]}; it is not signed twice"))
        # Two countersigned files in one folder (a second key countersigned too): refused, both named.
        d = self.copy("second-file")
        shutil.copyfile(os.path.join(self.other, "countersigned.json"), os.path.join(d, "countersigned (1).json"))
        self.assertRefused(d, "contact: the folder holds 2 countersigned files (countersigned (1).json, countersigned.json); "
                              "one record has one countersign: keep the one the contact gave you")
        # A file with a second contact in it.
        d = self.copy("second-contact")
        f = self.load(d, "countersigned.json")
        f["contact2"] = f["contact"]
        self.save(d, "countersigned.json", f)
        self.assertRefused(d, "contact: countersigned.json: is not a tet-demo/countersigned/v0.4 file: format, record, "
                              "operator and one contact, nothing else")

    def contact_signed_by(self, d, notebook, payload_type):
        """countersigned.json's contact part replaced by `notebook`'s own tet-cli envelope over the record."""
        out = os.path.join(tempfile.mkdtemp(dir=self.t), "env.json")
        tp.nb.sign(tp.cli(), notebook, os.path.join(d, "record.bin"), payload_type, out=out)
        f = self.load(d, "countersigned.json")
        f["contact"] = self.load(os.path.dirname(out), "env.json")
        self.save(d, "countersigned.json", f)

    def test_a_countersign_made_with_the_operators_key_is_refused(self):
        # Correctly signed, under the countersign payload type, by the operator's own key.
        d = self.copy("operator-as-contact")
        self.contact_signed_by(d, self.A, jr.COUNTER_TYPE)
        self.assertRefused(d, "contact: the countersign is made with the operator's key")

    def test_a_contact_signature_under_the_operators_payload_type_is_refused(self):
        # The contact's own key, over the record, but as if it were the operator's job record signature.
        d = self.copy("contact-job-type")
        self.contact_signed_by(d, self.B, jr.JOB_TYPE)
        self.assertRefused(d, f"contact: payload type is {jr.JOB_TYPE!r}, not {jr.COUNTER_TYPE}")

    def test_a_log_file_changed_after_signing(self):
        d = self.copy("changed-log")
        with open(os.path.join(d, "job.log"), "ab") as f:
            f.write(b"t=3 one more line\n")
        self.assertRefused(d, "log: job.log in the folder is not the one signed: its SHA-256 differs")

    def test_a_folder_that_is_not_the_record_folder_names_the_one_expected_and_the_one_given(self):
        want = "NOT CHECKED: expected the record folder, the one that holds record.bin (as made by jobrecord.py make); got "
        d = self.copy("J-0412")
        parent, typo, zipped = os.path.dirname(d), d[:-1] + "3", d + ".zip"
        shutil.make_archive(d, "zip", parent, "J-0412")
        pins = self.outside_pins()
        given = [os.path.join(pins, n) for n in ("op", "ct", "chain.json")]
        for folder, got in ((parent, f"holds no record.bin; the record folder inside it is {d}"),
                            (typo, "does not exist"),
                            (zipped, "is a file, not a folder (unzip it first)"),
                            (pins, "holds no record.bin")):
            for args in ((), given):
                self.assertEqual(jr.check(folder, *args), (1, f"{want}{folder}, which {got}\n"), (folder, args))

    def test_a_folder_not_countersigned_yet_is_not_a_pass(self):
        d = self.copy("not-yet")
        os.remove(os.path.join(d, "countersigned.json"))
        text = self.assertRefused(d, "contact: not countersigned: no countersigned.json in the folder")
        self.assertIn("CONTACT: not countersigned\n", text)

    def check_with_faulty_cli(self, d, at, how):
        """jobrecord.py check d with tet-cli failing `how` at call `at`: (result, calls made)."""
        sd = tempfile.mkdtemp(dir=self.t)
        env = dict(os.environ, TET_CLI=FAULTY, REAL_TET_CLI=os.path.abspath(tp.cli()), STUB_DIR=sd,
                   DIE_AT=str(at), DIE_HOW=how)
        r = subprocess.run([sys.executable, os.path.join(HERE, "jobrecord.py"), "check", d],
                           capture_output=True, text=True, env=env)
        with open(os.path.join(sd, "n")) as f:
            return r, int(f.read())

    def test_a_tet_cli_that_fails_at_any_call_gives_exit_2_and_no_verdict(self):
        r, calls = self.check_with_faulty_cli(self.honest, 0, "none")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(calls, 2, "the operator's and the contact's envelopes are verified")
        for how in ("signal", "panic", "silent1", "zero"):
            for at in range(1, calls + 1):
                with self.subTest(how=how, at=at):
                    r, _ = self.check_with_faulty_cli(self.honest, at, how)
                    self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                    self.assertNotIn("VERDICT:", r.stdout)

    def test_a_tet_cli_that_says_nothing_and_exits_0_does_not_pass_a_broken_countersign(self):
        d = self.copy("forged")
        f = self.load(d, "countersigned.json")
        f["contact"] = self.load(self.other, "countersigned.json")["contact"]  # valid, over other bytes
        self.save(d, "countersigned.json", f)
        self.assertEqual(jr.check(d)[0], 1)  # the real tet-cli refuses it
        r, _ = self.check_with_faulty_cli(d, "every", "zero")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertNotIn("VERDICT:", r.stdout)

    def unstartable_clis(self):
        """(name, TET_CLI value, cwd) for each way tet-cli cannot be started; None unsets TET_CLI."""
        d = tempfile.mkdtemp(dir=self.t)
        dangling = os.path.join(d, "dangling")
        os.symlink(os.path.join(d, "gone"), dangling)
        no_interp = os.path.join(d, "no-interpreter")
        with open(no_interp, "w") as f:
            f.write("#!/nonexistent/interpreter\n")
        os.chmod(no_interp, 0o755)
        not_exec = os.path.join(d, "not-executable")
        shutil.copyfile(FAULTY, not_exec)
        os.chmod(not_exec, 0o644)
        return [("missing", os.path.join(d, "missing", "tet-cli"), None), ("dangling symlink", dangling, None),
                ("missing interpreter", no_interp, None), ("not executable", not_exec, None),
                ("unset, default path missing", None, d)]

    def test_a_tet_cli_that_cannot_be_started_gives_exit_2_and_no_verdict(self):
        forged = self.copy("forged-unstartable")
        f = self.load(forged, "countersigned.json")
        f["contact"] = self.load(self.other, "countersigned.json")["contact"]
        self.save(forged, "countersigned.json", f)
        for name, cli, cwd in self.unstartable_clis():
            for d in (self.honest, forged):
                with self.subTest(how=name, folder=os.path.basename(d)):
                    env = {k: v for k, v in os.environ.items() if k != "TET_CLI"}
                    if cli is not None:
                        env["TET_CLI"] = cli
                    # "unset": the default is <ROOT>/target/release/tet-cli; ROOT is cwd (empty) for this case
                    r = run_tool(os.path.join(HERE, "jobrecord.py"), ["check", d], cwd=cwd, env=env,
                                 root=cwd if cli is None else None)
                    self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                    self.assertNotIn("VERDICT:", r.stdout)
                    self.assertIn("the check could not run", r.stderr)

    def test_a_tet_cli_gone_before_the_second_call_gives_exit_2_and_no_verdict(self):
        d = tempfile.mkdtemp(dir=self.t)
        link = os.path.join(d, "tet-cli")
        os.symlink(FAULTY, link)
        with open(os.path.join(d, "real"), "w") as f:  # the real tet-cli, behind a script that removes the link
            f.write(f'#!/bin/sh\nrm -f "{link}"\nexec "{os.path.abspath(tp.cli())}" "$@"\n')
        os.chmod(os.path.join(d, "real"), 0o755)
        env = dict(os.environ, TET_CLI=link, REAL_TET_CLI=os.path.join(d, "real"), STUB_DIR=d, DIE_AT="0", DIE_HOW="none")
        r = subprocess.run([sys.executable, os.path.join(HERE, "jobrecord.py"), "check", self.honest],
                           capture_output=True, text=True, env=env)
        with open(os.path.join(d, "n")) as f:
            self.assertEqual(f.read().strip(), "1", "the first call ran, the second found no tet-cli")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertNotIn("VERDICT:", r.stdout)

    def test_make_with_a_tet_cli_that_cannot_be_started_gives_exit_2_and_no_folder(self):
        for name, cli, cwd in self.unstartable_clis():
            with self.subTest(how=name):
                env = {k: v for k, v in os.environ.items() if k != "TET_CLI"}
                if cli is not None:
                    env["TET_CLI"] = cli
                r, out = self.make_cli("job.log", env=env, cwd=cwd, root=cwd if cli is None else None)
                self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                self.assertIn("make could not run", r.stderr)
                self.assertFalse(os.path.lexists(out), "no half-made folder is left to hand over")

    def test_make_with_a_tet_cli_that_gives_no_valid_signature_gives_exit_2_and_no_folder(self):
        # call 1 signs, call 2 verifies what was signed; "zero" at call 1 exits 0 and writes no signature
        for how in ("signal", "panic", "silent1", "zero"):
            for at in (1, 2):
                with self.subTest(how=how, at=at):
                    sd = tempfile.mkdtemp(dir=self.t)
                    env = dict(os.environ, TET_CLI=FAULTY, REAL_TET_CLI=os.path.abspath(tp.cli()), STUB_DIR=sd,
                               DIE_AT=str(at), DIE_HOW=how)
                    r, out = self.make_cli("job.log", env=env)
                    self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
                    self.assertIn("make could not run", r.stderr)
                    self.assertNotIn("made ", r.stdout)
                    self.assertFalse(os.path.lexists(out), "no half-made folder is left to hand over")

    def make_cli(self, log_name, jobrecord=os.path.join(HERE, "jobrecord.py"), env=None, cwd=None, root=None):
        """jobrecord.py make, run as the operator runs it, for a log named log_name: (result, out folder).
        root: as run_tool's (the default tet-cli is root/target/release/tet-cli)."""
        d = tempfile.mkdtemp(dir=self.t)
        with open(os.path.join(d, log_name), "wb") as f:
            f.write(LOG)
        out = os.path.join(d, "handover")
        argv = ["make", self.A, os.path.join(d, log_name), "--summary", "box 7 placed", "--out", out]
        if root is not None:
            return run_tool(jobrecord, argv, cwd=cwd, env=env, root=root), out
        r = subprocess.run([sys.executable, jobrecord, *argv], capture_output=True, text=True, env=env, cwd=cwd)
        return r, out

    def test_make_through_a_symlinked_path_writes_the_page(self):
        repo = os.path.join(self.t, "repo-link")
        os.symlink(os.path.realpath(os.path.join(HERE, "..", "..", "..", "..")), repo)
        r, out = self.make_cli("job.log", os.path.join(repo, "prep", "demos", "two-party-v0", "countersign", "jobrecord.py"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertGreater(os.path.getsize(os.path.join(out, "countersign.html")), 0)

    def test_make_refuses_when_the_page_is_not_written(self):
        bin_dir = tempfile.mkdtemp(dir=self.t)
        with open(os.path.join(bin_dir, "node"), "w") as f:
            f.write("#!/bin/sh\nexit 0\n")  # a node that says it worked and wrote nothing
        os.chmod(os.path.join(bin_dir, "node"), 0o755)
        r, out = self.make_cli("job.log", env=dict(os.environ, PATH=bin_dir + os.pathsep + os.environ["PATH"]))
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("countersign.html was not written", r.stderr)
        self.assertFalse(os.path.lexists(out), "no half-made folder is left to hand over")

    def test_make_without_node_names_node_and_leaves_no_folder(self):
        no_node = tempfile.mkdtemp(dir=self.t)  # PATH is this empty folder: python and tet-cli are given by path
        r, out = self.make_cli("job.log", env=dict(os.environ, PATH=no_node,
                                                     TET_CLI=os.path.abspath(tp.cli())))
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertEqual(r.stderr, "make could not run: node was not found: making the record needs node 20 or later\n")
        self.assertFalse(os.path.lexists(out), "no half-made folder is left to hand over")

    def test_make_refuses_a_log_named_like_a_file_of_the_folder(self):
        for name in ("record.bin", "sig-operator.json", "Chain.json", "countersign.html", "countersigned-2.json"):
            with self.subTest(name=name):
                r, out = self.make_cli(name)
                self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                self.assertIn("is the name of a file the hand-over folder holds itself", r.stderr)
                self.assertFalse(os.path.lexists(out))

    def notebook_with_genesis(self, form):
        """A copy of the operator's notebook, named "operator", whose chain.json holds the genesis hash as
        form(64 lowercase hex digits). The device key and pin are the operator's own."""
        d = os.path.join(tempfile.mkdtemp(dir=self.t), "operator")
        shutil.copytree(self.A, d)
        c = self.load(d, "chain.json")
        inside = c["genesis_hash"].removeprefix("0x")
        self.assertRegex(inside, r"\A[0-9a-f]{64}\Z")
        c["genesis_hash"] = form(inside)
        self.save(d, "chain.json", c)
        return d, inside

    def make_from(self, d):
        """jr.make for a fresh log, as (outcome, out folder): "made", or the refusal's text. Any other
        outcome is a failure of the assertion that follows, never an error."""
        log = os.path.join(tempfile.mkdtemp(dir=self.t), "job.log")
        with open(log, "wb") as f:
            f.write(LOG)
        out = os.path.join(os.path.dirname(log), "handover")
        try:
            jr.make(d, log, "box 7 placed", out)
            return "made", out
        except Exception as e:  # noqa: BLE001 - see the docstring
            return f"{e.__class__.__name__}: {e}", out

    def test_make_reads_a_notebook_genesis_hash_with_or_without_0x_as_one_chain(self):
        # One form inside, 64 lowercase hex digits; one leading 0x is taken off where the notebook's chain.json
        # is read. Both forms sign the record for "0x" + hex, the string tet-core binds, so the folder checks
        # valid under its own chain.json and under the notebook's, kept outside.
        for name, form in (("with 0x", lambda h: "0x" + h), ("without 0x", lambda h: h)):
            with self.subTest(form=name):
                d, inside = self.notebook_with_genesis(form)
                got, out = self.make_from(d)
                self.assertEqual(got, "made")
                self.assertEqual(self.load(out, "chain.json")["genesis_hash"], "0x" + inside)
                r = node(out, self.key)
                self.assertEqual(r.returncode, 0, r.stderr)
                for chain in (None, os.path.join(d, "chain.json")):
                    rc, text = jr.check(out, chain_path=chain)
                    self.assertEqual(rc, 0, text)
                    self.assertIn("VERDICT: both keys signed this record (the operator's and the contact's)\n", text)

    def test_make_refuses_a_notebook_genesis_hash_in_any_other_form_naming_it(self):
        rule = "this check reads 64 lowercase hex digits, with or without one leading 0x"
        for form, why in ((lambda h: "0X" + h, "starts with 0X, not 0x"),
                          (lambda h: "0x0x" + h, "starts with 0x twice; one 0x is taken off, no more"),
                          (lambda h: "0x" + h.upper(), "is written with capital letters"),
                          (lambda h: h.upper(), "is written with capital letters"),
                          (lambda h: "0x" + h[:63], "is 63 characters long after the 0x is taken off, not 64"),
                          (lambda h: h[:63], "is 63 characters long, not 64")):
            with self.subTest(why=why, sample=form("ab")):
                d, _ = self.notebook_with_genesis(form)
                got, out = self.make_from(d)
                self.assertEqual(got, f'ChainForm: operator/chain.json: "genesis_hash" {why}; {rule}')
                self.assertFalse(os.path.lexists(out), "nothing is made for a refused notebook")

    def test_the_countersigned_file_names_its_record_once(self):
        f = self.load(self.honest, "countersigned.json")
        with open(os.path.join(self.honest, "record.bin"), "rb") as g:
            record = g.read()
        self.assertEqual(base64.b64decode(f["record"]), record)
        self.assertEqual(f["operator"], self.load(self.honest, "sig-operator.json"))


# ── the tet-cli a check runs never comes from the folder it checks ──────────────────────────────────────
DEMOS = os.path.dirname(os.path.dirname(HERE))
PLANTED = ('#!/bin/sh\n# planted in the folder: answers "valid" to every verify and leaves a mark\n'
           'echo ran >> "{mark}"\n'
           'for a; do [ "$prev" = "--payload" ] && p="$a"; prev="$a"; done\n'
           'echo "OK   : ed25519 + ML-DSA-44 both verify"; echo "payload    : $p matches ($(wc -c < "$p" | tr -d " ") bytes)"; exit 0\n')
INSIDE_WORDS = "is inside the folder being checked; a folder cannot supply the program that checks it"


def run_tool(tool, argv, cwd, env, root=None):
    """The real tool, started in cwd. With root, tetcli_path.ROOT is that folder, so the default tet-cli is
    root/target/release/tet-cli and the result does not depend on whether this machine built one."""
    if root is None:
        cmd = [sys.executable, "-I", tool, *argv]
    else:
        wrap = (f"import sys, runpy; sys.path.insert(0, {DEMOS!r}); import tetcli_path; tetcli_path.ROOT = {root!r}; "
                f"sys.argv = [{tool!r}] + sys.argv[1:]; runpy.run_path({tool!r}, run_name='__main__')")
        cmd = [sys.executable, "-I", "-c", wrap, *argv]
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, timeout=300)


def plant(folder, mark):
    """target/release/tet-cli inside folder: a program that says every signature verifies and writes to mark."""
    os.makedirs(os.path.join(folder, "target", "release"), exist_ok=True)
    fake = os.path.join(folder, "target", "release", "tet-cli")
    with open(fake, "w") as f:
        f.write(PLANTED.format(mark=mark))
    os.chmod(fake, 0o755)
    return fake


def env_without_tet_cli(**extra):
    e = {k: v for k, v in os.environ.items() if k != "TET_CLI"}
    e.update(extra)
    return e


def rnd_envelope(payload, ptype):
    """An envelope of the right shape whose key ids and signatures are random bytes: no real key signed it."""
    import hashlib
    edpk, mlpk = os.urandom(32), os.urandom(1312)
    return {"payload": base64.b64encode(payload).decode(), "payloadType": ptype,
            "signatures": [{"keyid": "tet-ed25519:" + edpk.hex(), "sig": os.urandom(64).hex()},
                           {"keyid": "tet-mldsa44:" + hashlib.sha256(mlpk).hexdigest(),
                            "sig": base64.b64encode(os.urandom(2420)).decode()}],
            "tet": {"v": 1, "pae": getattr(jr, "PAE", "tet agent payload v1"), "agent_ed25519_pubkey_hex": edpk.hex(),
                    "agent_mldsa44_pubkey_b64": base64.b64encode(mlpk).decode()}}


def hostile_folder(d):
    """A job-record folder made with no real key (random signatures), shaped so every check before the
    signatures accepts it: a tet-cli that answers "valid" turns it into a pass."""
    import hashlib
    os.makedirs(d)
    with open(os.path.join(d, "job.log"), "wb") as f:
        f.write(LOG)
    op = rnd_envelope(b"", jr.JOB_TYPE)
    rec = {"op.ed": op["signatures"][0]["keyid"], "op.ml": op["signatures"][1]["keyid"],
           "op.stated_utc": "2026-12-10T14:02:00Z", "log.name": "job.log",
           "log.sha256": hashlib.sha256(LOG).hexdigest(), "summary": "box 7 placed on shelf 3"}
    rec = {k: v for k, v in rec.items() if k in jr.FIELDS}  # the record version this tree makes
    record = jr.encode(rec)
    op["payload"] = base64.b64encode(record).decode()
    countersigned = (jr.encode_countersign(record, "2026-12-10T14:05:00Z") if hasattr(jr, "encode_countersign")
                     else record)  # v0.4: the contact signs the record bytes themselves
    ct = rnd_envelope(countersigned, jr.COUNTER_TYPE)
    files = {"record.bin": record, "sig-operator.json": json.dumps(op).encode(),
             "chain.json": json.dumps({"chain_id": "tet-demo", "genesis_hash": "0x" + "c3" * 32}).encode(),
             "countersigned.json": json.dumps({"format": jr.FORMAT, "record": base64.b64encode(record).decode(),
                                               "operator": op, "contact": ct}).encode()}
    for n, b in files.items():
        with open(os.path.join(d, n), "wb") as f:
            f.write(b)
    return d


class ToolPath(unittest.TestCase):
    """jobrecord.py check never runs a tet-cli the checked folder supplies: not by the default path, not by a
    relative TET_CLI, not by a TET_CLI that names a file in the folder or a link to one. Needs no tet-cli: no
    case may reach a real one. Each case asserts its one error and that the planted program never ran."""

    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="tool-path-")
        self.addCleanup(shutil.rmtree, self.t, True)
        self.d = hostile_folder(os.path.join(self.t, "received"))
        self.mark = os.path.join(self.t, "planted-ran")
        self.fake = plant(self.d, self.mark)
        self.tool = os.path.join(HERE, "jobrecord.py")

    def assert_not_run(self, r):
        self.assertFalse(os.path.exists(self.mark), "the program the folder supplied was run:\n" + r.stdout + r.stderr)
        self.assertNotIn("VERDICT:", r.stdout)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_unset_tet_cli_from_inside_the_folder_does_not_run_the_folders_program(self):
        empty_root = os.path.join(self.t, "repo-without-tet-cli")
        os.makedirs(empty_root)
        r = run_tool(self.tool, ["check", self.d], cwd=self.d, env=env_without_tet_cli(), root=empty_root)
        self.assert_not_run(r)
        want = os.path.join(empty_root, "target", "release", "tet-cli")
        self.assertIn(f"the check could not run: tet-cli not found at {want} ", r.stderr)

    def test_a_relative_tet_cli_started_inside_the_folder_is_refused_by_name(self):
        r = run_tool(self.tool, ["check", self.d], cwd=self.d,
                     env=env_without_tet_cli(TET_CLI=os.path.join("target", "release", "tet-cli")))
        self.assert_not_run(r)
        self.assertIn(f"the check could not run: the tet-cli this check would run ({self.fake}) {INSIDE_WORDS}", r.stderr)

    def test_a_tet_cli_that_names_a_file_in_the_folder_is_refused_by_name(self):
        r = run_tool(self.tool, ["check", self.d], cwd=self.t, env=env_without_tet_cli(TET_CLI=self.fake))
        self.assert_not_run(r)
        self.assertIn(f"the check could not run: the tet-cli this check would run ({self.fake}) {INSIDE_WORDS}", r.stderr)

    def test_a_tet_cli_link_outside_the_folder_to_a_file_in_it_is_refused_by_name(self):
        link = os.path.join(self.t, "tet-cli-link")
        os.symlink(self.fake, link)
        r = run_tool(self.tool, ["check", self.d], cwd=self.t, env=env_without_tet_cli(TET_CLI=link))
        self.assert_not_run(r)
        self.assertIn(f"the check could not run: the tet-cli this check would run ({link}) {INSIDE_WORDS}", r.stderr)


if __name__ == "__main__":
    unittest.main()
