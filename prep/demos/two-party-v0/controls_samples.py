#!/usr/bin/env python3
"""Negative controls for test_samples.py. Each control changes one line of samples.py (or the test's
input) in a scratch copy, and every test it names must then FAIL. A control whose tests still pass is
reported, and the script exits 1.

    TET_CLI=/path/to/tet-cli python3 prep/demos/two-party-v0/controls_samples.py
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.normpath(os.path.join(HERE, "..", "..", "..", "tools"))

# (what the control does, file, old text, new text, tests that must fail)
CONTROLS = [
    ("samples.py reports a tet-cli that cannot be started as a refusal, exit 1", "samples.py",
     "        sys.exit(2)\n    except Exception as e:", "        sys.exit(1)\n    except Exception as e:",
     ["test_a_tet_cli_that_cannot_be_started_gives_exit_2_and_no_verdict"]),
    # A tet-cli that gives no readable answer, one way of reading it back in at a time.
    ("a tool fault read as an answer: any tet-cli result is taken", "twoparty.py",
     '    raise ToolFault(f"tet-cli agent verify gave no readable answer (exit {rc}); nothing was judged")\n', "    return rc, out\n",
     ["test_a_tet_cli_that_fails_at_any_call_gives_exit_2_and_no_verdict",
      "test_a_tet_cli_that_says_nothing_and_exits_0_does_not_pass_a_broken_half"]),
    ("a tool fault read as an answer: notebook.check_chain keeps the lax verifier", "twoparty.py",
     "nb.verify_bytes = verify_bytes\n", "",
     ["test_a_tet_cli_that_fails_at_any_call_gives_exit_2_and_no_verdict"]),
    ("(a) made honest: the Ed25519 half is not swapped", "samples.py",
     "sigs_a[pa] = swap_half(sigs_a[pa], other_sig, nb.ED)", "pass",
     ["test_a_ed25519_half_of_another_record_is_refused_for_that_half"]),
    ("(b) made honest: the ML-DSA-44 half is not swapped", "samples.py",
     "sigs_b[pa] = swap_half(sigs_b[pa], other_sig, nb.ML)", "pass",
     ["test_b_ml_dsa_half_of_another_record_is_refused_for_that_half"]),
    ("(c) made honest: the summary is not changed", "samples.py",
     'r["summary"] = "sample: box 6 handed over"', "pass",
     ["test_c_summary_changed_after_signing_is_refused_by_both_signatures"]),
    ("(d) made honest: the second record cites no permit", "samples.py",
     'permit=(dA, pid))\n        tp.append(dB, rec, sigs, tp.pin_of(dA))\n        seq = hand_entry(dA, rec, permit=pid)',
     'permit=None)\n        tp.append(dB, rec, sigs, tp.pin_of(dA))\n        seq = hand_entry(dA, rec, permit=None)',
     ["test_d_second_use_of_a_permit_is_a_log_conflict_at_the_permit_holder"]),
    ("(e) made honest: the record number is not moved past the next one", "samples.py",
     'r[p + ".seq"] = str(int(r[p + ".seq"]) + 1)', "pass",
     ["test_e_record_number_past_the_next_one_is_a_log_conflict_at_that_side"]),
    ("(f) made honest: the record names two keys", "samples.py",
     'r[("b" if mine == "a" else "a") + "." + k] = r[mine + "." + k]', "pass",
     ["test_f_one_key_for_both_parties_is_refused_as_a_record"]),
    ("check prints a wrong verdict (its first problem dropped)", "samples.py",
     "tp.report(problems, notes)", "tp.report(problems[1:], notes)",
     ["test_check_all_matches_every_folder"]),
    ("a device.key is copied into every sample folder", "samples.py",
     'o.write(what + "\\n" + "\\n".join(expected) + "\\n")',
     'o.write(what + "\\n" + "\\n".join(expected) + "\\n")\n        shutil.copyfile(os.path.join(self.A, "device.key"), os.path.join(f, "device.key"))',
     ["test_no_private_key_anywhere_in_the_set"]),
    ("a device.key is copied in under the name of a record", "samples.py",
     'o.write(what + "\\n" + "\\n".join(expected) + "\\n")',
     'o.write(what + "\\n" + "\\n".join(expected) + "\\n")\n        if exports[0]:\n            shutil.copyfile(os.path.join(self.A, "device.key"), os.path.join(f, "export-1", "records", "99.json"))',
     ["test_no_private_key_anywhere_in_the_set"]),
    # The sample clock: the machine's clock put back, one way at a time.
    ("machine clock back: notebook.py runs as it is, not through sample_clock.py", "samples.py",
     'tp.NOTEBOOK = tp.NOTEBOOK, os.path.join(HERE, "sample_clock.py")', "tp.NOTEBOOK = tp.NOTEBOOK, tp.NOTEBOOK",
     ["test_every_record_carries_the_sample_time_and_not_the_clock_at_make_time",
      "test_nothing_of_the_machine_that_made_it_is_in_the_set"]),
    ("machine clock back: sample_clock.py leaves notebook.py's clock as it is", "sample_clock.py",
     "nb.dt = fixed_clock_module()", "pass",
     ["test_every_record_carries_the_sample_time_and_not_the_clock_at_make_time",
      "test_nothing_of_the_machine_that_made_it_is_in_the_set"]),
    ("machine clock back in the entries samples.py writes by hand", "samples.py",
     '"clock_utc": sample_clock.SAMPLE_CLOCK_UTC}',
     '"clock_utc": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")}',
     ["test_every_record_carries_the_sample_time_and_not_the_clock_at_make_time",
      "test_nothing_of_the_machine_that_made_it_is_in_the_set"]),
    ("the files keep the time they were written at", "samples.py",
     "    set_times(out)\n", "",
     ["test_nothing_of_the_machine_that_made_it_is_in_the_set"]),
    # The checks themselves, switched off one at a time in the scratch copy of twoparty.py.
    ("twoparty: tet-cli agent verify's refusal is ignored", "twoparty.py",
     "    if rc != 0:\n        return f\"signature: {nb.refusal(out)}\"", "    pass",
     ["test_a_ed25519_half_of_another_record_is_refused_for_that_half",
      "test_b_ml_dsa_half_of_another_record_is_refused_for_that_half",
      "test_c_summary_changed_after_signing_is_refused_by_both_signatures"]),
    ("twoparty: the exports are not checked", "twoparty.py",
     "problems += log_problems(p, rec, h, exports[i], pins[i], chain_env)", "pass",
     ["test_d_second_use_of_a_permit_is_a_log_conflict_at_the_permit_holder",
      "test_e_record_number_past_the_next_one_is_a_log_conflict_at_that_side"]),
    # Where a pin came from: the place test and the FROM line, one at a time.
    ("the place test before v0.4f: resolved path, and inodes of the folder's top-level files only", "samples.py",
     "    return not tp.given_inside(path, folder, flag)\n",
     "    real, root = os.path.realpath(path), os.path.realpath(folder)\n"
     "    if os.path.commonpath([real, root]) == root:\n        return False\n"
     "    try:\n        st = os.stat(path)\n    except OSError:\n        return True\n"
     "    for n in (\"record.bin\", \"sig-a.json\", \"sig-b.json\", \"pin-1.txt\", \"pin-2.txt\", \"chain.json\", \"WHAT.txt\"):\n"
     "        try:\n            e = os.lstat(os.path.join(folder, n))\n        except OSError:\n            continue\n"
     "        if (e.st_dev, e.st_ino) == (st.st_dev, st.st_ino):\n            return False\n    return True\n",
     ['test_a_pin_through_an_absolute_symlink_the_folder_holds_is_from_the_folder', 'test_a_pin_through_a_relative_symlink_the_folder_holds_is_from_the_folder', 'test_a_pin_hard_linked_into_a_subfolder_of_the_folder_is_from_the_folder']),
    ("FROM follows the flags given, not where the file is", "samples.py",
     "            self.outside.append(out)\n", "            self.outside.append(bool(given))\n",
     ['test_a_pin_through_an_absolute_symlink_the_folder_holds_is_from_the_folder', 'test_a_pin_through_a_relative_symlink_the_folder_holds_is_from_the_folder', 'test_a_pin_hard_linked_into_a_subfolder_of_the_folder_is_from_the_folder']),
    ("every file given is called inside the folder", "samples.py",
     "    return not tp.given_inside(path, folder, flag)\n", "    return False\n",
     ["test_the_same_pins_kept_outside_are_from_outside"]),
    # One place test for both tools (v0.4g): bypass it in one tool and that tool answers differently again.
    ("samples.py bypasses the shared place test and asks notebook.pin_is_inside alone", "samples.py",
     "    return not tp.given_inside(path, folder, flag)\n", "    return not nb.pin_is_inside(path, folder)\n",
     ["test_both_tools_refuse_a_pin_hard_linked_into_a_subfolder_the_walk_cannot_list_in_one_sentence",
      "test_both_tools_refuse_a_folder_past_the_walks_bound_in_one_sentence"]),
    ("the job record check bypasses the shared place test and asks notebook.pin_is_inside alone", "countersign/jobrecord.py",
     "            if tp.given_inside(path, folder, flag):\n", "            if nb.pin_is_inside(path, folder):\n",
     ["test_both_tools_refuse_a_pin_hard_linked_into_a_subfolder_the_walk_cannot_list_in_one_sentence",
      "test_both_tools_refuse_a_folder_past_the_walks_bound_in_one_sentence"]),
    ("samples.py calls a file whose place cannot be told outside the folder", "samples.py",
     "            self.outside.append(None)\n            self.unread.append(tp.NotChecked(str(e)))\n            return None\n",
     "            out = True\n",
     ["test_both_tools_refuse_a_pin_hard_linked_into_a_subfolder_the_walk_cannot_list_in_one_sentence",
      "test_both_tools_refuse_a_folder_past_the_walks_bound_in_one_sentence"]),
    # Side a at pin-1.txt (v0.4g). With the order removed, each make puts a at pin-1 with chance 1/2, so
    # the five-set guard passes with chance 1/32; the control runs it up to 4 times (all four pass: 2^-20).
    ("the sample maker does not put side a at pin-1.txt", "samples.py",
     "        self.A, self.B = sorted((self.new_notebook(\"A\"), self.new_notebook(\"B\")), key=lambda d: tp.pin_of(d)[0])\n",
     "        self.A, self.B = self.new_notebook(\"A\"), self.new_notebook(\"B\")\n",
     ["test_broken_d_and_e_name_side_a_in_five_fresh_sets"], 4),
    ("twoparty: two different Ed25519 keys in key-id order are not required", "twoparty.py",
     'if not rec["a.ed"] < rec["b.ed"]:', "if False:",
     ["test_f_one_key_for_both_parties_is_refused_as_a_record"]),
]


def last_line(err, name):
    """How the named test ended: 'FAIL' or 'ERROR' and the last line of its report in unittest's stderr
    (the assertion's message, or the exception that ended it), or None when it did not fail."""
    m = re.search(rf"^(FAIL|ERROR): {re.escape(name)} .*?\n(.*?)(?=^={{20,}}$|^-{{20,}}\nRan |\Z)", err, re.M | re.S)
    if not m:
        return None
    lines = [ln for ln in m.group(2).splitlines() if ln.strip() and not ln.startswith("-" * 20)]
    return m.group(1), (lines[-1].strip() if lines else "")


def ending(err, name, rc):
    """One line saying how the named test ended, for the control report."""
    end = last_line(err, name)
    if end:
        return f"{end[0]}: {end[1]}"
    if rc == 0:
        return "passed"
    tail = [ln for ln in err.split("\n----------------------------------------------------------------------\nRan ")[0].splitlines() if ln.strip()]
    return "did not reach its assertion: " + (tail[-1].strip() if tail else "no output")


def copy_tree(t):
    d = os.path.join(t, "prep", "demos", "two-party-v0")
    os.makedirs(d)
    for n in ("twoparty.py", "samples.py", "sample_clock.py", "test_samples.py", "faulty_tet_cli.sh"):
        shutil.copy(os.path.join(HERE, n), d)
    os.makedirs(os.path.join(d, "countersign"))  # test_samples asks the job record check the same place questions
    shutil.copy(os.path.join(HERE, "countersign", "jobrecord.py"), os.path.join(d, "countersign"))
    os.symlink(TOOLS, os.path.join(t, "tools"))
    return d


def main():
    bad = 0
    for what, fname, old, new, tests, *bound in CONTROLS:
        tries = bound[0] if bound else 1  # a control whose bug shows only in some runs gets a bound of tries
        t = tempfile.mkdtemp(prefix="two-party-samples-control-")
        try:
            d = copy_tree(t)
            path = os.path.join(d, fname)
            with open(path, encoding="utf-8") as f:
                text = f.read()
            if text.count(old) != 1:
                print(f"CONTROL BROKEN: {what}: the text to change is found {text.count(old)} times, not once")
                bad += 1
                continue
            with open(path, "w", encoding="utf-8") as f:
                f.write(text.replace(old, new))
            for test in tests:
                cls = "SideOrder" if test.startswith("test_broken_d_and_e_name_side_a") else "Samples"
                for n in range(1, tries + 1):
                    r = subprocess.run([sys.executable, "-m", "unittest", f"test_samples.{cls}.{test}"], cwd=d,
                                       capture_output=True, text=True)
                    # An assertion failure in the named test, not an error while making the set.
                    ok = r.returncode != 0 and f"FAIL: {test} " in r.stderr and "ERROR: " not in r.stderr
                    if ok:
                        break
                bad += not ok
                print(f"{'FAILS as it must' if ok else 'DOES NOT FAIL AS IT MUST'}: {what}: {test}"
                      + (f" (try {n} of a bound of {tries})" if tries > 1 else ""))
                print(f"    {ending(r.stderr, test, r.returncode)}")
                if not ok:
                    print(r.stderr[-1500:])
        finally:
            shutil.rmtree(t)
    print(f"{len(CONTROLS)} controls, {bad} not failing as they must")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
