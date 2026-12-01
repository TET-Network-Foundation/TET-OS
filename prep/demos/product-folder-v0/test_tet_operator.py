#!/usr/bin/env python3
"""tet_operator.py on the real path: the real tet-cli (TET_CLI, else the built one), a real PX4 log from the
fixtures, and the countersign done by the page's own code (countersign_cli.mjs, node). Each refusal has
its own case that asserts its own sentence.

    TET_CLI=<tet-cli> python3 -m unittest test_tet_operator
"""

import atexit
import contextlib
import io
import os
import pathlib
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import tet_operator as op  # noqa: E402

TOOL = os.path.join(HERE, "tet_operator.py")
LAUNCHER = os.path.join(HERE, "tet.sh")  # what the person types
LOG = os.path.join(HERE, "..", "robot-sim", "px4", "fixtures", "px4-sitl-excerpt.ulg")
CS_CLI = os.path.join(HERE, "..", "two-party-v0", "countersign", "countersign_cli.mjs")
NAMES = ["--job", "WO-17", "--robot", "drone-2", "--site", "Plant B"]


# A run that forgets --home (or a broken tool that ignores it) writes here, never into the real home.
SAFE_HOME = tempfile.mkdtemp(prefix="operator-home-")
atexit.register(shutil.rmtree, SAFE_HOME, True)


def run(*argv):
    return subprocess.run([sys.executable, TOOL, *argv], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                          env={**op.kit.tetcli_path.tool_env(), "HOME": SAFE_HOME}, timeout=300)


class Operator(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="operator-test-")
        self.addCleanup(shutil.rmtree, self.tmp)
        self.home = os.path.join(self.tmp, "h")
        self.key = os.path.join(self.home, "operator-key")

    def started(self):
        r = run("start", "--home", self.home)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def contact_key(self):
        d = os.path.join(self.tmp, "contact")
        subprocess.run([sys.executable, op.tp.NOTEBOOK, "--tet-cli", op.kit.tetcli_path.tet_cli(), "init", "--dir", d],
                       check=True, capture_output=True, env={**os.environ, **op.CHAIN})
        return os.path.join(d, "device.key"), os.path.join(d, "device.pin")

    def third_pin(self):
        d = os.path.join(self.tmp, "third")
        subprocess.run([sys.executable, op.tp.NOTEBOOK, "--tet-cli", op.kit.tetcli_path.tet_cli(), "init", "--dir", d],
                       check=True, capture_output=True, env={**os.environ, **op.CHAIN})
        return os.path.join(d, "device.pin")

    def recorded_and_countersigned(self, log=LOG, name="send"):
        out = os.path.join(self.tmp, name)
        r = run("record", log, *NAMES, "--out", out, "--home", self.home)
        self.assertEqual(r.returncode, 0, r.stdout)
        ckey, cpin = self.contact_key() if not os.path.isdir(os.path.join(self.tmp, "contact")) else (
            os.path.join(self.tmp, "contact", "device.key"), os.path.join(self.tmp, "contact", "device.pin"))
        subprocess.run(["node", CS_CLI, out, ckey], check=True, capture_output=True)
        return out, cpin

    def test_the_whole_walk_ends_valid_with_what_it_does_not_show(self):
        r = self.started()
        self.assertIn("tet-cli: the one TET_CLI names", r.stdout)
        with open(os.path.join(self.key, "device.pin")) as f:
            self.assertIn(f.read(), r.stdout)
        out = os.path.join(self.tmp, "send")
        r = run("record", LOG, *NAMES, "--out", out, "--home", self.home)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn(f"Send the whole folder {out} to the site's contact", r.stdout)
        ckey, cpin = self.contact_key()
        subprocess.run(["node", CS_CLI, out, ckey], check=True, capture_output=True)
        r = run("check", out, "--contact-pin", cpin, "--home", self.home)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("FROM: the pins and the chain came from outside this folder", r.stdout)
        self.assertIn("VERDICT: both keys signed this record (the operator's and the contact's)", r.stdout)
        self.assertIn("RECORD: job WO-17, robot drone-2, site Plant B", r.stdout)
        self.assertIn("Does not show:", r.stdout)

    def test_a_countersign_by_another_contact_is_refused(self):
        self.started()
        out = os.path.join(self.tmp, "send")
        self.assertEqual(run("record", LOG, *NAMES, "--out", out, "--home", self.home).returncode, 0)
        ckey, _ = self.contact_key()
        subprocess.run(["node", CS_CLI, out, ckey], check=True, capture_output=True)
        other = os.path.join(self.tmp, "other.pin")
        shutil.copy(self.third_pin(), other)  # a pin, but not the contact's (and not the operator's own)
        r = run("check", out, "--contact-pin", other, "--home", self.home)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn(f"the countersign was made with another key than the pin in {other}: ask the contact", r.stdout)
        self.assertNotIn("--pin-contact", r.stdout)

    def test_own_log_option_writes_a_package_own_log_checks_valid(self):
        self.started()
        robot = os.path.join(self.tmp, "robot")
        op.kit.notebook(["init", "--dir", robot])
        out = os.path.join(self.tmp, "send")
        r = run("record", LOG, *NAMES, "--out", out, "--own-log", robot, "--home", self.home)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn(f"also made {out}.own-log", r.stdout)
        self.assertTrue(os.path.isfile(os.path.join(out + ".own-log", "own.log")), "no own-log package was written")
        verdict, problems, head = op.own_log.check(out + ".own-log", os.path.join(robot, "device.pin"))
        self.assertEqual((verdict, problems, head["job"]), ("VALID", [], "WO-17"))

    def test_a_key_saved_by_the_page_is_set_to_600_and_said(self):
        self.started()
        k = os.path.join(self.key, "device.key")
        os.chmod(k, 0o644)  # the mode a browser gives a download
        os.remove(os.path.join(self.key, "chain.json"))  # the page saves device.key and device.pin only
        r = run("start", "--home", self.home)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(stat.S_IMODE(os.stat(k).st_mode), 0o600)
        self.assertIn("had mode 0644 (a browser saves a download that way); it is now 600, readable by you only.", r.stdout)
        self.assertIn("had no chain.json; wrote the product folder's chain there.", r.stdout)

    def test_a_linked_key_is_refused_and_its_target_left_alone(self):
        self.started()
        k = os.path.join(self.key, "device.key")
        real = os.path.join(self.tmp, "real.key")
        shutil.move(k, real)
        os.chmod(real, 0o644)
        os.symlink(real, k)
        r = run("start", "--home", self.home)
        self.assertEqual(r.returncode, 2)
        self.assertIn("is not a plain file of your own (a link, a folder, or another user's): put your own device.key there", r.stdout)
        self.assertEqual(stat.S_IMODE(os.stat(real).st_mode), 0o644)

    def test_a_file_that_is_no_key_keeps_its_mode(self):
        self.started()
        k = os.path.join(self.key, "device.key")
        os.remove(k)
        with open(k, "w") as f:  # one name only, so only the content check can leave it alone
            f.write("echo not a key\n")
        os.chmod(k, 0o755)
        r = run("start", "--home", self.home)
        self.assertEqual(r.returncode, 2)
        self.assertEqual(stat.S_IMODE(os.stat(k).st_mode), 0o755)

    def test_a_phrase_with_more_after_it_keeps_its_mode(self):
        self.started()
        k = os.path.join(self.key, "device.key")
        with open(k) as f:
            phrase = f.read().strip()
        os.remove(k)
        with open(k, "w") as f:  # the phrase, spaces to the cap, then a script: only the size bound refuses it
            f.write(phrase.ljust(op.kit.KEY_FILE_MAX + 1) + "\n#!/bin/sh\necho more\n")
        os.chmod(k, 0o755)
        r = run("start", "--home", self.home)
        self.assertEqual(r.returncode, 2)
        self.assertEqual(stat.S_IMODE(os.stat(k).st_mode), 0o755)

    @unittest.skipUnless(shutil.which("chflags"), "chflags (macOS) locks a file's mode; Linux CI has no user-level equivalent")
    def test_a_locked_key_is_refused_in_one_sentence(self):
        self.started()
        k = os.path.join(self.key, "device.key")
        os.chmod(k, 0o644)
        subprocess.run(["chflags", "uchg", k], check=True)  # macOS: the mode cannot be changed now
        self.addCleanup(subprocess.run, ["chflags", "nouchg", k])
        r = run("start", "--home", self.home)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn(f"your key file {k} can be read by others: type chmod 600 {k}", r.stdout)

    def test_a_key_with_a_second_name_keeps_its_mode(self):
        self.started()
        k = os.path.join(self.key, "device.key")
        os.chmod(k, 0o644)
        os.link(k, os.path.join(self.tmp, "second-name"))
        r = run("start", "--home", self.home)
        self.assertEqual(r.returncode, 2)
        self.assertEqual(stat.S_IMODE(os.stat(k).st_mode), 0o644)

    def test_check_without_the_contacts_pin_is_refused(self):
        self.started()
        out = os.path.join(self.tmp, "send")
        self.assertEqual(run("record", LOG, *NAMES, "--out", out, "--home", self.home).returncode, 0)
        ckey, _ = self.contact_key()
        subprocess.run(["node", CS_CLI, out, ckey], check=True, capture_output=True)
        r = run("check", out, "--home", self.home)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn("give --contact-pin <the device.pin the contact gave you>", r.stdout)
        self.assertNotIn("VERDICT", r.stdout)

    def test_a_key_that_cannot_be_made_is_said(self):
        env = {**os.environ, "TET_CLI": "/usr/bin/false", "HOME": SAFE_HOME}
        r = subprocess.run([sys.executable, TOOL, "start", "--home", self.home], capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, env=env, timeout=60)
        self.assertEqual(r.returncode, 2)
        self.assertIn("NOT DONE: the key could not be made", r.stdout)

    def test_start_after_a_key_that_could_not_be_made_makes_the_key(self):
        # macOS stops an unsigned tet-cli the first time; once allowed, the same start must go on
        env = {**os.environ, "TET_CLI": "/usr/bin/false", "HOME": SAFE_HOME}
        r = subprocess.run([sys.executable, TOOL, "start", "--home", self.home], capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, env=env, timeout=60)
        self.assertIn("NOT DONE: the key could not be made", r.stdout)
        self.assertTrue(os.path.isfile(os.path.join(self.home, "problem.txt")))
        r = self.started()
        self.assertIn(f"made your key in {self.key}", r.stdout)
        self.assertFalse(os.path.lexists(os.path.join(self.home, "problem.txt")), "the failed run's words outlived a good run")

    def test_help_prints_each_command(self):
        for flag in ("--help", "-h"):
            r = run("record", flag)
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertEqual([ln.split()[2] for ln in r.stdout.splitlines()[:3]], ["start", "record", "check"])
            self.assertIn("check <record folder> --contact-pin <their device.pin>", r.stdout)

    def test_a_quoted_tilde_path_is_taken_as_the_home_folder(self):
        home = os.path.join(SAFE_HOME, "tilde-home")
        self.addCleanup(shutil.rmtree, home, True)
        r = run("start", "--home", "~/tilde-home")  # as typed in quotes: the shell leaves the ~ to the tool
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertTrue(os.path.isfile(os.path.join(home, "operator-key", "device.pin")))

    def test_start_with_a_path_is_refused(self):
        r = run("start", self.tmp, "--home", self.home)
        self.assertEqual(r.returncode, 2)
        self.assertIn("start takes nothing after it.", r.stdout)

    def test_check_with_two_folders_is_refused(self):
        r = run("check", self.tmp, self.tmp, "--home", self.home)
        self.assertEqual(r.returncode, 2)
        self.assertIn("check takes one folder: check <record folder>.", r.stdout)

    def test_a_pin_of_another_key_is_refused(self):
        self.started()
        _, cpin = self.contact_key()
        shutil.copy(cpin, os.path.join(self.key, "device.pin"))
        r = run("start", "--home", self.home)
        self.assertEqual(r.returncode, 2)
        self.assertIn("device.pin does not name the key in device.key", r.stdout)

    def test_record_before_start_is_refused(self):
        r = run("record", LOG, *NAMES, "--home", self.home)
        self.assertEqual(r.returncode, 2)
        self.assertIn(f"NOT DONE: there is no operator key in {self.home}: if you moved that folder, add --home <where it is now>", r.stdout)
        self.assertIn(f"if you have no key yet, run {op.ME} start.", r.stdout)

    def test_check_before_start_is_refused(self):
        r = run("check", self.tmp, "--home", self.home)
        self.assertEqual(r.returncode, 2)
        self.assertIn(f"if you have no key yet, run {op.ME} start.", r.stdout)

    def test_record_into_a_folder_that_exists_is_refused(self):
        self.started()
        r = run("record", LOG, *NAMES, "--out", self.tmp, "--home", self.home)
        self.assertEqual(r.returncode, 2)
        self.assertIn("exists already: give --out <new folder>", r.stdout)

    def test_a_log_that_is_not_a_file_is_refused(self):
        self.started()
        r = run("record", self.tmp, *NAMES, "--home", self.home)
        self.assertEqual(r.returncode, 2)
        self.assertIn("is not a file: give the finished-job log file itself", r.stdout)

    def test_a_missing_name_is_refused_when_nobody_can_answer(self):
        self.started()
        r = run("record", LOG, "--job", "WO-17", "--robot", "drone-2", "--home", self.home)
        self.assertEqual(r.returncode, 2)
        self.assertIn('the site name is not given; add --site "<name>"', r.stdout)

    def test_no_verb_is_refused_with_the_three(self):
        r = run()
        self.assertEqual(r.returncode, 2)
        self.assertIn("NOT DONE: say what to do:", r.stdout)
        self.assertIn("record <log file>", r.stdout)

    def test_an_unknown_flag_is_refused_with_the_ones_taken(self):
        r = run("check", self.tmp, "--pin-contact", "x", "--home", self.home)
        self.assertEqual(r.returncode, 2)
        self.assertIn("--pin-contact is not something check takes; it takes --contact-pin, --home.", r.stdout)

    def test_a_flag_without_its_value_is_refused(self):
        r = run("record", LOG, "--job")
        self.assertEqual(r.returncode, 2)
        self.assertIn("--job takes one value, once", r.stdout)

    def test_two_logs_are_refused(self):
        r = run("record", LOG, LOG, "--home", self.home)
        self.assertEqual(r.returncode, 2)
        self.assertIn("record takes one log file", r.stdout)

    def test_an_empty_log_is_refused_and_no_record_is_made(self):
        self.started()
        empty = os.path.join(self.tmp, "job-0.ulg")
        open(empty, "w").close()
        out = os.path.join(self.tmp, "send")
        r = run("record", empty, *NAMES, "--out", out, "--home", self.home)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn(f"NOT DONE: {empty} is empty (0 bytes), so a record of it would say nothing about the job: give the log "
                      "of a finished job", r.stdout)
        self.assertFalse(os.path.lexists(out), "a record of an empty log was made")

    def test_a_log_name_with_a_space_says_which_names_are_taken(self):
        self.started()
        spaced = os.path.join(self.tmp, "job 12.ulg")
        shutil.copy(LOG, spaced)
        r = run("record", spaced, *NAMES, "--out", os.path.join(self.tmp, "send"), "--home", self.home)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn("the log's file name job 12.ulg holds a character this tool does not take (it takes letters, digits, "
                      "dot, dash and underscore; no spaces): copy the log under a name like job-12.ulg", r.stdout)
        self.assertNotIn("log.name", r.stdout)
        with open(os.path.join(self.home, op.PROBLEM)) as f:
            self.assertIn("log.name is not a plain file name", f.read())

    def test_a_missing_contact_pin_file_is_said_in_this_tools_words(self):
        self.started()
        out, _ = self.recorded_and_countersigned()
        gone = os.path.join(self.tmp, "gone.pin")
        r = run("check", out, "--contact-pin", gone, "--home", self.home)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn(f"NOT DONE: {gone} was not found: give the device.pin file the contact sent you, with --contact-pin <file>.",
                      r.stdout)
        self.assertNotIn("--pin-contact", r.stdout)

    def test_a_contact_pin_that_is_no_pin_is_said_in_this_tools_words(self):
        self.started()
        out, _ = self.recorded_and_countersigned()
        junk = os.path.join(self.tmp, "junk.pin")
        with open(junk, "w") as f:
            f.write("hello\n")
        r = run("check", out, "--contact-pin", junk, "--home", self.home)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn(f"NOT DONE: {junk} is not a pin file (two lines, tet-ed25519:... and tet-mldsa44:...): ask the contact "
                      "to send their device.pin again", r.stdout)
        self.assertNotIn("--pin-contact", r.stdout)

    def test_the_operators_own_pin_given_as_the_contacts_is_refused(self):
        self.started()
        out, _ = self.recorded_and_countersigned()
        mine = os.path.join(self.tmp, "mine.pin")
        shutil.copy(os.path.join(self.key, "device.pin"), mine)
        r = run("check", out, "--contact-pin", mine, "--home", self.home)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn(f"NOT DONE: {mine} is your own pin, not the contact's: give the device.pin the contact sent you.", r.stdout)
        self.assertNotIn("VERDICT", r.stdout)

    def test_a_countersign_from_another_job_is_said_in_this_tools_words(self):
        self.started()
        out, cpin = self.recorded_and_countersigned()
        other_log = os.path.join(self.tmp, "job-2.ulg")
        with open(LOG, "rb") as a, open(other_log, "wb") as b:
            b.write(a.read() + b"x")
        other, _ = self.recorded_and_countersigned(other_log, "send2")
        shutil.copy(os.path.join(other, "countersigned.json"), os.path.join(out, "countersigned.json"))
        r = run("check", out, "--contact-pin", cpin, "--home", self.home)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("  the countersigned file was made for another record, not this one: put it into the folder it was made "
                      "from, or ask the contact to countersign this one.", r.stdout)
        self.assertIn("VERDICT: problems found", r.stdout)
        self.assertNotIn("record.bin", r.stdout)

    def test_a_key_folder_without_its_key_does_not_send_start_back_to_start(self):
        self.started()
        os.remove(os.path.join(self.key, "device.key"))
        r = run("start", "--home", self.home)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn(f"NOT DONE: {self.key} holds no device.key: put your device.key back into it, or move {self.key} away "
                      f"and run {op.ME} start for a new key.", r.stdout)

    def test_a_linked_device_pin_is_refused_by_start_as_check_would(self):
        self.started()
        pin = os.path.join(self.key, "device.pin")
        real = os.path.join(self.tmp, "real.pin")
        shutil.move(pin, real)
        os.symlink(real, pin)
        r = run("start", "--home", self.home)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn("device.pin does not name the key in device.key: save the device.pin made with that key beside it "
                      "(the file itself, not a link)", r.stdout)

    def test_an_own_log_that_fails_after_the_record_says_the_record_is_ready(self):
        self.started()
        robot = os.path.join(self.tmp, "robot")
        op.kit.notebook(["init", "--dir", robot])
        out = os.path.join(self.tmp, "send")
        os.makedirs(out + ".own-log")
        r = run("record", LOG, *NAMES, "--out", out, "--own-log", robot, "--home", self.home)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn(f"NOT DONE: the record {out} is made and ready to send; the own-log package was not, because "
                      f"{out}.own-log exists already", r.stdout)
        self.assertTrue(os.path.isfile(os.path.join(out, "record.bin")))

    def test_tet_clis_own_words_go_to_the_problem_file_not_the_screen(self):
        env = {**os.environ, "TET_CLI": "/usr/bin/false", "HOME": SAFE_HOME}
        r = subprocess.run([sys.executable, TOOL, "start", "--home", self.home], capture_output=True, text=True,
                           stdin=subprocess.DEVNULL, env=env, timeout=60)
        self.assertEqual(r.returncode, 2)
        self.assertIn("FIRST-RUN-ON-A-MAC.md says what to click", r.stdout)
        with open(os.path.join(self.home, op.PROBLEM)) as f:
            raw = f.read().strip()
        self.assertTrue(raw, "the lower tool's words were not kept")
        self.assertNotIn(raw.splitlines()[-1], r.stdout)

    def test_record_says_the_check_command_with_the_contacts_pin(self):
        self.started()
        out = os.path.join(self.tmp, "send")
        r = run("record", LOG, *NAMES, "--out", out, "--home", self.home)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn(f"check {out} --contact-pin <their device.pin>", r.stdout)

    def test_a_flag_given_twice_is_refused(self):
        r = run("record", LOG, "--job", "a", "--job", "b", "--home", self.home)
        self.assertEqual(r.returncode, 2)
        self.assertIn("NOT DONE: --job takes one value, once: type it again with one.", r.stdout)

    def test_the_three_questions_are_asked(self):
        self.started()
        out = os.path.join(self.tmp, "send")
        answers = iter(["WO-18", "arm-1", "Plant C"])
        with contextlib.redirect_stdout(io.StringIO()):
            rc = op.main(["record", LOG, "--out", out, "--home", self.home], ask=lambda q: next(answers))
        self.assertEqual(rc, 0)
        self.assertEqual(op.jobrecord.decode(pathlib.Path(out, "record.bin").read_bytes())["summary"],
                         "job WO-18, robot arm-1, site Plant C")


class FindTetCli(unittest.TestCase):
    """Which tet-cli is used, in-process, with the places it looks pointed at a scratch folder."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="operator-cli-")
        self.addCleanup(shutil.rmtree, self.tmp)
        saved = (op.READY_MADE, op.kit.tetcli_path.ROOT, os.environ.get("TET_CLI"))
        self.built = op.kit.tetcli_path.tet_cli()
        os.environ.pop("TET_CLI", None)
        op.READY_MADE = os.path.join(self.tmp, "tet-cli-macos-arm64")
        op.kit.tetcli_path.ROOT = self.tmp

        def restore():
            op.READY_MADE, op.kit.tetcli_path.ROOT = saved[0], saved[1]
            os.environ.pop("TET_CLI", None)
            if saved[2] is not None:
                os.environ["TET_CLI"] = saved[2]
        self.addCleanup(restore)

    def test_none_found_is_refused_with_where_to_put_it(self):
        with self.assertRaises(op.Stop) as e:
            op.find_tet_cli()
        self.assertIn("tet-cli was not found", str(e.exception))
        self.assertIn("beside tet_operator.py", str(e.exception))

    def test_the_ready_made_one_beside_the_tool_is_used_and_named(self):
        os.symlink(self.built, op.READY_MADE)
        os.makedirs(os.path.join(self.tmp, "target", "release"))
        os.symlink(self.built, os.path.join(self.tmp, "target", "release", "tet-cli"))
        self.assertEqual(op.find_tet_cli(), (op.READY_MADE, "the ready-made one beside this tool"))
        self.assertEqual(os.environ["TET_CLI"], op.READY_MADE)

    def test_the_built_one_is_used_and_named_when_no_ready_made_one_is_there(self):
        os.makedirs(os.path.join(self.tmp, "target", "release"))
        b = os.path.join(self.tmp, "target", "release", "tet-cli")
        os.symlink(self.built, b)
        self.assertEqual(op.find_tet_cli(), (b, "the one built in this repository"))

    def test_a_ready_made_one_that_may_not_run_is_refused_with_chmod(self):
        shutil.copy(self.built, op.READY_MADE)
        os.chmod(op.READY_MADE, 0o644)  # what unzipping the run's artifact can leave
        with self.assertRaises(op.Stop) as e:
            op.find_tet_cli()
        self.assertIn(f"type chmod +x {op.READY_MADE} once", str(e.exception))


# One real text of the lower tools for every row of tet_operator.SAID, in the row's order: the walk below
# feeds each one through said() and wants that row's sentence back, in this tool's words.
SAMPLES = [
    ("key", "key file /k/device.key: mode 0644 is wider than 0600; chmod 600 it"),
    ("key", "key file /k/device.key: is a symbolic link; give the file itself"),
    ("key", "key file /k/device.key: not a 12- or 24-word phrase"),
    ("key", 'operator-key/chain.json: "chain_id" is not 1 to 128 printable ASCII characters'),
    ("names", 'the site name is not given; add --site "<name>" (the kit never takes it from the file)'),
    ("names", "the job name must be 1 to 64 printable characters, with no space at either end"),
    ("record", "record: log.name is not a plain file name"),
    ("record", "log: record.bin is the name of a file the hand-over folder holds itself; rename the log"),
    ("record", "big.ulg: is over 64 MiB, the bound of this sketch"),
    ("record", "record: summary has a leading, trailing or double space"),
    ("record", "node was not found: making the record needs node 20 or later"),
    ("own-log", "/x/send.own-log exists; sign writes a new folder"),
    ("pin", "the contact's pin: missing"),
    ("pin", "the contact's pin: is not a pin file: two lines, tet-ed25519:<64 hex> and tet-mldsa44:<64 hex>"),
    ("pin", "--contact-pin: has 2 names (a hard link), so its other name may be inside the folder; give a plain copy kept outside it"),
    ("pin", "the folder: holds more than 4096 files and folders, the bound of this check"),
    ("check", "NOT CHECKED: expected the record folder, the one that holds record.bin (as made by jobrecord.py make); got /x, which does not exist"),
    ("check", "NOT CHECKED: record.bin: is a symlink, not a file; not opened"),
    ("check", "contact: not countersigned: no countersigned.json in the folder"),
    ("check", "contact: the folder holds 2 countersigned files (a.json, b.json); one record has one countersign"),
    ("check", "contact: countersigned.json: is over other bytes than record.bin"),
    ("check", "contact: countersigned.json: is not a tet-demo/countersigned/v0.4 file: format, record, operator and one contact, nothing else"),
    ("check", "contact: signed by tet-ed25519:aa tet-mldsa44:bb, not --pin-contact"),
    ("check", "contact: the countersign is made with the operator's key"),
    ("check", "operator: the record names another operator than --pin-operator"),
    ("check", "log: job.ulg in the folder is not the one signed: its SHA-256 differs"),
    ("check", "log: job.ulg could not be read from the folder (FileNotFoundError)"),
]
OTHER_TOOLS = ("--pin-", "jobrecord", "notebook", "kit.py", "sign writes", "log.name", "the bound of this", "Traceback")
CTX = {"key": "/k/device.key", "d": "/k", "name": "job 12.ulg", "out": "/x/send", "cpin": "/p.pin", "folder": "/x",
       "home": "/h", "problem": "/h/problem.txt"}


class Messages(unittest.TestCase):
    def test_every_row_is_walked_and_said_in_this_tools_words(self):
        self.assertEqual(len(SAMPLES), len(op.SAID), "a row of SAID has no sample here, or a sample has no row")
        for (step, raw), row in zip(SAMPLES, op.SAID):
            with self.subTest(raw=raw):
                self.assertEqual(step, row[0])
                got = op.said(step, raw, **CTX)
                m = re.search(row[1], raw)
                self.assertEqual(got, row[2].format(*m.groups(), **CTX), "another row, or the fallback, answered")
                self.assertFalse([w for w in OTHER_TOOLS if w in got], got)
                self.assertTrue(got.endswith("."), got)

    def test_every_fallback_names_the_problem_file_and_none_repeats_the_text(self):
        raw = "a text no row knows, --pin-operator jobrecord.py make"
        for step in op.FALLBACK:
            with self.subTest(step=step):
                got = op.said(step, raw, **CTX)
                self.assertIn("/h/problem.txt", got)
                self.assertNotIn(raw, got)
                self.assertFalse([w for w in OTHER_TOOLS if w in got], got)


    def test_any_other_fault_below_reaches_the_file_and_not_the_screen(self):
        home = tempfile.mkdtemp(prefix="operator-fault-")
        self.addCleanup(shutil.rmtree, home)
        real = op.start
        op.start = lambda h: (_ for _ in ()).throw(RuntimeError("boom --pin-operator"))
        self.addCleanup(setattr, op, "start", real)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = op.main(["start", "--home", home])
        self.assertEqual(rc, 2)
        self.assertIn(f"NOT DONE: the tool stopped on something it has no plain words for yet; nothing was sent anywhere; "
                      f"its own words are in {home}/problem.txt: send us that file.", out.getvalue())
        self.assertNotIn("boom", out.getvalue())
        with open(os.path.join(home, op.PROBLEM)) as f:
            self.assertIn("RuntimeError: boom --pin-operator", f.read())


    def test_a_home_that_cannot_be_written_is_said_not_a_traceback(self):
        tmp = tempfile.mkdtemp(prefix="operator-fault-")
        self.addCleanup(shutil.rmtree, tmp)
        home = os.path.join(tmp, "a-file")
        open(home, "w").close()
        real = op.start
        op.start = lambda h: (_ for _ in ()).throw(RuntimeError("boom"))
        self.addCleanup(setattr, op, "start", real)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = op.main(["start", "--home", home])
        self.assertEqual(rc, 2)
        self.assertIn(f"NOT DONE: {home}/problem.txt could not be written: give --home a folder of your own", out.getvalue())


STOPPED = "\nNOT DONE: stopped before the end; nothing half-made was left. Run the same command again to do it.\n"


class Stopped(unittest.TestCase):
    """Ctrl-C (KeyboardInterrupt) or Ctrl-D (EOFError) at the worst moment of each verb: one quiet line, and
    nothing half-made on disk."""
    setUp, started, contact_key, recorded_and_countersigned = (
        Operator.setUp, Operator.started, Operator.contact_key, Operator.recorded_and_countersigned)

    def main(self, argv, ask=None):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = op.main(argv, ask=ask)
        self.assertEqual((rc, out.getvalue()[-len(STOPPED):]), (130, STOPPED))  # what the step said before it stays
        self.assertEqual(out.getvalue().count("NOT DONE"), 1, out.getvalue())

    def stop_inside(self, obj, name, when=lambda *a: True, before=None):
        """obj.name raises KeyboardInterrupt on a call `when` picks, after `before(*args)` (part of the real
        thing); every other call is the real one."""
        real = getattr(obj, name)

        def stopped(*a, **k):
            if not when(*a):
                return real(*a, **k)
            if before:
                before(*a, **k)
            raise KeyboardInterrupt
        setattr(obj, name, stopped)
        self.addCleanup(setattr, obj, name, real)

    def test_ctrl_c_and_ctrl_d_at_a_question_leave_no_record(self):
        self.started()
        out = os.path.join(self.tmp, "send")
        for stop in (KeyboardInterrupt, EOFError):
            with self.subTest(stop=stop):
                self.main(["record", LOG, "--out", out, "--home", self.home], ask=lambda q: (_ for _ in ()).throw(stop()))
                self.assertFalse(os.path.lexists(out))

    def test_ctrl_c_while_the_record_is_signed_leaves_no_record(self):
        self.started()
        out = os.path.join(self.tmp, "send")
        # stopped after the page and record.bin are written, as tet-cli signs the record: the worst moment
        self.stop_inside(op.nb, "run_cli", when=lambda cli, argv, env: argv[:2] == ["agent", "sign"] and
                         os.path.dirname(argv[argv.index("--out") + 1]) == out)
        self.main(["record", LOG, *NAMES, "--out", out, "--home", self.home])
        self.assertFalse(os.path.lexists(out))

    def test_ctrl_c_while_the_key_is_made_leaves_no_key_and_start_makes_it_after(self):
        def key_only(argv, **k):  # init has written device.key, not yet device.pin
            part = argv[argv.index("--dir") + 1]
            os.makedirs(part)
            with open(os.path.join(part, "device.key"), "w") as f:
                f.write(" ".join(["abandon"] * 11 + ["about"]) + "\n")
        real = subprocess.run
        self.stop_inside(subprocess, "run", when=lambda argv: "init" in argv, before=key_only)  # not the --version probe
        self.main(["start", "--home", self.home])
        self.assertEqual(os.listdir(self.home), [])
        subprocess.run = real
        r = self.started()
        self.assertIn(f"made your key in {self.key}", r.stdout)

    def test_ctrl_c_while_chain_json_is_written_leaves_no_empty_chain_json(self):
        self.started()
        os.remove(os.path.join(self.key, "chain.json"))  # a key folder holding only what the page saved
        self.stop_inside(op.json, "dump", before=lambda obj, f: f.write("{"))  # stopped half-way through the write
        self.main(["record", LOG, *NAMES, "--out", os.path.join(self.tmp, "send"), "--home", self.home])
        self.assertFalse(os.path.lexists(os.path.join(self.key, "chain.json")))

    def test_ctrl_c_while_the_own_log_package_is_written_leaves_the_record_and_no_package(self):
        self.started()
        robot = os.path.join(self.tmp, "robot")
        subprocess.run([sys.executable, op.tp.NOTEBOOK, "--tet-cli", op.kit.tetcli_path.tet_cli(), "init", "--dir", robot],
                       check=True, capture_output=True, env={**os.environ, **op.CHAIN})
        out = os.path.join(self.tmp, "send")
        self.stop_inside(op.kit, "notebook", when=lambda argv, *a: argv[0] == "export")
        self.main(["record", LOG, *NAMES, "--out", out, "--own-log", robot, "--home", self.home])
        self.assertTrue(os.path.isfile(os.path.join(out, "sig-operator.json")))
        self.assertFalse(os.path.lexists(out + ".own-log"))

    def test_ctrl_c_during_check_is_one_line(self):
        self.started()
        out, cpin = self.recorded_and_countersigned()
        self.stop_inside(op.jobrecord, "check")
        self.main(["check", out, "--contact-pin", cpin, "--home", self.home])


class Pins(unittest.TestCase):
    setUp, started, contact_key, recorded_and_countersigned = (
        Operator.setUp, Operator.started, Operator.contact_key, Operator.recorded_and_countersigned)

    def test_a_contact_pin_copied_through_windows_or_mail_is_taken(self):
        self.started()
        out, cpin = self.recorded_and_countersigned()
        with open(cpin) as f:
            lf = f.read()
        for name, text in (("crlf", lf.replace("\n", "\r\n")), ("bom", "﻿" + lf.replace("\n", "\r\n")),
                           ("spaces", lf.replace("\n", " \n") + "\n\n")):
            with self.subTest(name=name):
                p = os.path.join(self.tmp, name + ".pin")
                with open(p, "w", encoding="utf-8", newline="") as f:
                    f.write(text)
                r = run("check", out, "--contact-pin", p, "--home", self.home)
                self.assertEqual(r.returncode, 0, r.stdout)
                self.assertIn("VERDICT: both keys signed", r.stdout)

    def test_an_operator_signature_by_another_key_is_the_home_sentence_once(self):
        self.assertEqual(op.said("check", "operator: signed by tet-ed25519:aa, not the pinned tet-ed25519:bb", **CTX),
                         op.said("check", "operator: the record names another operator than --pin-operator", **CTX))
        self.assertEqual(op.said("check", "operator: its ML-DSA-44 half is signed by tet-mldsa44:aa, not the pinned "
                                          "tet-mldsa44:bb", **CTX),
                         op.said("check", "operator: the record names another operator than --pin-operator", **CTX))

    def test_a_countersign_with_no_key_in_it_says_so_not_question_marks(self):
        self.started()
        out, cpin = self.recorded_and_countersigned()
        with open(os.path.join(out, "countersigned.json"), "w") as f:
            f.write("{}")
        r = run("check", out, "--contact-pin", cpin, "--home", self.home)
        self.assertIn("CONTACT: NOT VALID: no key could be read from the countersigned file", r.stdout)
        self.assertNotIn("? ?", r.stdout)

    def test_a_log_you_cannot_read_is_said(self):
        self.started()
        log = os.path.join(self.tmp, "locked.ulg")
        shutil.copy(LOG, log)
        os.chmod(log, 0)
        self.addCleanup(os.chmod, log, 0o600)
        r = run("record", log, *NAMES, "--out", os.path.join(self.tmp, "send"), "--home", self.home)
        self.assertIn(f"NOT DONE: {log} cannot be read by you: copy it somewhere", r.stdout)



class StoppedEarly(unittest.TestCase):
    """Ctrl-C typed in a real terminal (a pty: SIGINT to the whole process group) at fixed moments from the start
    of each verb, the imports included: one quiet line or the verb's own end, never a traceback."""
    setUp, started, contact_key, recorded_and_countersigned = (
        Operator.setUp, Operator.started, Operator.contact_key, Operator.recorded_and_countersigned)
    MOMENTS = (0.0, 0.02, 0.05, 0.1, 0.5)
    RUNS = int(os.environ.get("CTRL_C_RUNS", "2"))  # 20 by hand before a release; 2 keeps CI short

    def typed_ctrl_c(self, argv, after):
        import pty
        import time
        import signal
        env = {**op.kit.tetcli_path.tool_env(), "HOME": SAFE_HOME}
        # The command as typed: bash tet.sh. Ctrl-C is blocked across the fork, so a ^C typed before the exec cannot
        # reach this test's own Python in the child (its at-fork callbacks); the child then does what a shell does
        # before an exec: Ctrl-C back to default, unblocked.
        blocked = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGINT})
        pid, fd = pty.fork()
        if pid == 0:
            signal.signal(signal.SIGINT, signal.SIG_DFL)
            signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGINT})
            os.execve("/bin/bash", ["/bin/bash", LAUNCHER, *argv], env)
        signal.pthread_sigmask(signal.SIG_SETMASK, blocked)
        time.sleep(after)
        os.write(fd, b"\x03")
        out = b""
        while True:
            try:
                chunk = os.read(fd, 4096)
            except OSError:  # the child closed the terminal
                break
            if not chunk:
                break
            out += chunk
        _, st = os.waitpid(pid, 0)
        os.close(fd)
        return os.waitstatus_to_exitcode(st), out.decode("utf-8", "replace")

    def test_ctrl_c_in_the_first_half_second_of_each_verb_prints_no_traceback(self):
        self.started()
        folder, cpin = self.recorded_and_countersigned()
        verbs = {"start": ["start"], "record": ["record", LOG, *NAMES], "check": ["check", folder, "--contact-pin", cpin]}
        n = 0
        for verb, argv in verbs.items():
            for after in self.MOMENTS:
                for i in range(self.RUNS):
                    n += 1
                    extra = ["--out", os.path.join(self.tmp, f"r{n}")] if verb == "record" else []
                    rc, out = self.typed_ctrl_c([*argv, *extra, "--home", self.home], after)
                    with self.subTest(verb=verb, after=after, run=i):
                        self.assertNotIn("Traceback", out)
                        self.assertNotIn("KeyboardInterrupt", out)
                        if rc == 130:
                            self.assertEqual(out.count("NOT DONE"), 1, out)
                            self.assertIn(STOPPED.strip(), out)


class SilentTetCli(unittest.TestCase):
    setUp = Operator.setUp

    def test_a_tet_cli_that_does_not_answer_is_said_within_the_probe(self):
        import time
        quiet = os.path.join(self.tmp, "tet-cli")
        with open(quiet, "w") as f:
            f.write("#!/bin/sh\nsleep 30\n")  # as macOS holds a downloaded tet-cli on its first run
        os.chmod(quiet, 0o755)
        saved = os.environ.get("TET_CLI"), op.PROBE_S
        os.environ["TET_CLI"], op.PROBE_S = quiet, 1

        def restore():
            os.environ["TET_CLI"], op.PROBE_S = saved
        self.addCleanup(restore)
        out = io.StringIO()
        began = time.monotonic()
        with contextlib.redirect_stdout(out):
            rc = op.main(["start", "--home", self.home])
        self.assertLess(time.monotonic() - began, 10)
        self.assertEqual(rc, 2)
        lines = out.getvalue().splitlines()
        self.assertEqual(lines[0], "Checking that tet-cli runs. The first time, macOS may hold it for some seconds, or stop it "
                                   "and show a window about it: FIRST-RUN-ON-A-MAC.md says what to do.")
        self.assertEqual(lines[1], "NOT DONE: tet-cli did not answer (macOS may be holding or blocking it the first time it "
                                   "runs): FIRST-RUN-ON-A-MAC.md says what to click; then run the same command again.")
        self.assertFalse(os.path.lexists(self.key))


if __name__ == "__main__":
    unittest.main()
