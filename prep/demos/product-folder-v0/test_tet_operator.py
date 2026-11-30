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
        shutil.copy(os.path.join(self.key, "device.pin"), other)  # a pin, but not the contact's
        r = run("check", out, "--contact-pin", other, "--home", self.home)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("not --pin-contact", r.stdout)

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
        self.assertIn("is a symbolic link; give the file itself", r.stdout)
        self.assertIn("Nothing was sent anywhere. Fix that one thing and run the same command again.", r.stdout)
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
        self.assertIn("is wider than 0600; chmod 600 it", r.stdout)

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
        r = self.started()
        self.assertIn(f"made your key in {self.key}", r.stdout)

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
        self.assertIn("NOT DONE: there is no operator key in", r.stdout)
        self.assertIn("tet_operator.py start first.", r.stdout)

    def test_check_before_start_is_refused(self):
        r = run("check", self.tmp, "--home", self.home)
        self.assertEqual(r.returncode, 2)
        self.assertIn("tet_operator.py start first.", r.stdout)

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


if __name__ == "__main__":
    unittest.main()
