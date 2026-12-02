#!/usr/bin/env python3
"""Negative controls for the checker's v0.3 fixes (the tests in hunt/). Each control takes ONE fix out
of a scratch copy, and every test it names must then FAIL by its assertion; a test that ends in ERROR
has not failed as it must. The unbroken copy must pass every named test first.

    TET_CLI=/path/to/tet-cli python3 prep/demos/two-party-v0/controls_checker.py [check ...]

Exit 0 only if every control made each of its tests fail.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.normpath(os.path.join(HERE, "..", "..", "..", "tools"))
FILES = ("twoparty.py", "samples.py", "sample_clock.py", "README.md", "test_twoparty.py")

I = "test_hunt_inputs.HandedOverInputs."
L = "test_hunt_logs.Logs."
F = "test_hunt_format."
S = "test_hunt_samples.SampleSet."
W = "test_hunt_words.Words."
C = "test_hunt_signatures.ChainOfAnExport."

# (check, what the control does, file, old text, new text, tests that must fail). old must be found once,
# except in README.md, where every occurrence is replaced.
CONTROLS = [
    ("reading", "an entry's reading is used without checking that it is an object", "twoparty.py",
     '    if not isinstance(reading, dict) or reading.get("value") != f"two-party {h}" or reading.get("unit") != UNIT:',
     '    if reading.get("value") != f"two-party {h}" or reading.get("unit") != UNIT:',
     [L + "test_reading_that_is_a_list_is_a_log_conflict_not_a_crash",
      L + "test_reading_that_is_a_string_is_a_log_conflict_not_a_crash",
      F + "ExportEntries.test_an_entry_whose_reading_is_not_an_object_is_a_log_conflict_not_a_traceback",
      I + "test_export_entry_signed_by_its_own_key_with_a_reading_that_is_a_list_is_a_log_conflict"]),
    ("inputs", "a missing file is not named as missing", "twoparty.py",
     '    except FileNotFoundError:\n        raise Refused(f"{shown}: missing")\n    except OSError as e:\n        raise Refused(f"{shown}: cannot be looked at ({e.strerror})")\n    if not stat.S_ISREG',
     '    except OSError as e:\n        raise Refused(f"{shown}: cannot be looked at ({e.strerror})")\n    if not stat.S_ISREG',
     [I + "test_missing_record_bin_is_a_problem_line_not_a_traceback",
      I + "test_missing_pin_is_a_problem_line_not_a_traceback",
      I + "test_missing_chain_json_is_a_problem_line_not_a_traceback",
      I + "test_export_without_chain_json_is_a_log_conflict_not_a_traceback",
      L + "test_export_without_chain_json_is_a_log_conflict_not_a_crash"]),
    ("inputs", "a folder that cannot be listed stops the check", "twoparty.py",
     '    except OSError as e:\n        raise Refused(f"{shown}: cannot be listed ({e.strerror})")\n',
     '    except FileNotFoundError:\n        raise\n',
     [I + "test_export_folder_that_cannot_be_listed_is_a_log_conflict_not_a_traceback"]),
    ("folder", "check-all skips a sample folder it cannot look into", "samples.py",
     '                out.append((n, f"cannot be looked into ({e.strerror})"))\n                continue\n',
     '                continue\n',
     [I + "test_check_all_names_a_sample_folder_it_cannot_look_into"]),
    ("types", "a JSON integer of any length is read", "twoparty.py",
     '        if len(digits) > MAX_INT_DIGITS:', "        if False:",
     [I + "test_an_integer_of_4301_digits_in_an_export_file_gets_one_verdict_on_every_python"]),
    ("types", "the integer bound counts characters, at 64", "twoparty.py",
     '        if len(digits) > MAX_INT_DIGITS:', "        if len(digits) > 64:",
     [I + "test_an_integer_of_4300_digits_in_an_export_file_is_read"]),
    ("chain", "the genesis hash read in any of four forms (0x or not, any case)", "twoparty.py",
     "    if HEX64.fullmatch(h):\n        return None\n", '    if re.fullmatch(r"(0x)?[0-9a-fA-F]{64}", h):\n        return None\n',
     [I + "test_a_genesis_hash_is_read_with_one_0x_taken_off_and_any_other_form_refused_naming_it",
      I + "test_a_chain_json_in_capitals_is_refused_by_its_form_not_counted_a_log_conflict"]),
    ("chain", "a genesis hash with 0x twice refused without its own reason", "twoparty.py",
     '    if g != h and h[:2] in ("0x", "0X"):\n        return "starts with 0x twice; one 0x is taken off, no more"\n', "",
     [I + "test_a_genesis_hash_is_read_with_one_0x_taken_off_and_any_other_form_refused_naming_it",
      I + "test_an_export_chain_json_with_0x_twice_is_refused_naming_the_form"]),
    ("chain", "an export whose genesis hash is in another form is called a log conflict", "twoparty.py",
     '    except ChainForm as e:\n        return [ExportNotRead(f"{p}: log: {e}")]\n', "",
     [I + "test_an_export_chain_json_in_capitals_is_not_checked_and_not_called_a_conflict",
      I + "test_an_export_chain_json_with_0x_twice_is_refused_naming_the_form"]),
    # The next two change only the check's door for chain.json (read_input), not make/sign/append, so the
    # samples are still made on a 0x chain and only the check meets the old rule.
    ("chain", "the check refuses a genesis hash with 0x (the v0.3 rule)", "twoparty.py",
     '    "chain": (MAX_CHAIN_JSON, parse_chain),\n',
     """    "chain": (MAX_CHAIN_JSON, lambda b, shown: parse_chain(b.replace(b'"0x', b'"0x0x'), shown)),\n""",
     [I + "test_a_record_made_on_a_chain_written_as_tet_core_writes_it_checks_valid"]),
    ("chain", "0x taken off more than once", "twoparty.py",
     '    h = g[2:] if g.startswith("0x") else g\n', '    h = g\n    while h.startswith("0x"):\n        h = h[2:]\n',
     [I + "test_a_genesis_hash_is_read_with_one_0x_taken_off_and_any_other_form_refused_naming_it",
      I + "test_an_export_chain_json_with_0x_twice_is_refused_naming_the_form"]),
    ("chain", "the check gives tet-cli the genesis hash without the 0x tet-core binds", "twoparty.py",
     '    "chain": (MAX_CHAIN_JSON, parse_chain),\n',
     """    "chain": (MAX_CHAIN_JSON, lambda b, shown: {**parse_chain(b, shown), "TET_GENESIS_HASH": json.loads(b)["genesis_hash"].removeprefix("0x")}),\n""",
     [I + "test_a_record_made_on_a_chain_written_as_tet_core_writes_it_checks_valid",
      I + "test_a_genesis_hash_with_or_without_0x_names_one_chain"]),
    ("chain", "a notebook signed for whatever form its chain.json holds", "twoparty.py",
     '    if json.loads(b)["genesis_hash"] != env["TET_GENESIS_HASH"]:\n', "    if False:\n",
     [I + "test_a_notebook_whose_genesis_hash_is_written_without_0x_is_not_signed_for"]),
    ("types", "an integer read with int(), which the machine's integer setting can refuse", "twoparty.py",
     "        v = 0\n        for i in range(0, len(digits), 600):", "        return int(s)\n        for i in range(0, len(digits), 600):",
     [I + "test_an_integer_gets_one_verdict_whatever_the_python_integer_setting"]),
    ("pins-from", "a signature counted invalid when the record does not name the pins", "twoparty.py",
     "    if unread or mismatch:\n", "    if unread:\n",
     [W + "test_a_pin_given_from_outside_is_the_one_checked_against"]),
    ("inputs", "chain.json's values are not type-checked", "twoparty.py",
     '    if not is_type(c["chain_id"], str) or not re.fullmatch(',
     '    if not re.fullmatch(',
     [I + "test_chain_json_with_a_number_for_chain_id_is_a_problem_line_not_a_traceback",
      L + "test_export_chain_json_with_a_number_is_a_log_conflict_not_a_crash"]),
    ("envelope", "an envelope's fields are not type-checked", "twoparty.py",
     '    if not isinstance(obj, dict):\n        return "is not a JSON object"\n    for k in ("payload", "payloadType"):',
     '    return None\n    for k in ("payload", "payloadType"):',
     [I + "test_export_envelope_whose_signatures_is_a_string_is_a_log_conflict_not_a_traceback",
      I + "test_export_envelope_whose_signatures_are_numbers_is_a_log_conflict_not_a_traceback"]),
    ("lstat", "a file is opened before it is looked at (no lstat check)", "twoparty.py",
     '    if not stat.S_ISREG(st.st_mode):\n        raise Refused(f"{shown}: is {file_kind_name(st.st_mode)}, not a file; not opened")\n',
     '',
     [I + "test_fifo_in_place_of_record_bin_does_not_hang",
      I + "test_fifo_in_place_of_sig_json_does_not_hang",
      I + "test_fifo_in_place_of_pin_does_not_hang",
      I + "test_record_bin_that_is_a_folder_is_a_problem_line_not_a_traceback",
      I + "test_sig_json_that_is_a_folder_is_a_problem_line_not_a_traceback",
      I + "test_symlink_in_place_of_record_bin_is_refused_by_name_and_not_followed",
      I + "test_symlink_in_place_of_a_pin_is_refused_by_name_and_not_followed",
      I + "test_socket_in_place_of_a_pin_is_refused_by_name"]),
    ("export-bound", "no bound on the names listed in an export folder", "twoparty.py",
     "MAX_NAMES = 3 * MAX_ENTRIES + 2 * MAX_PERMITS + 8", "MAX_NAMES = 10 ** 6",
     [L + "test_check_of_an_export_padded_with_copies_is_bounded",
      I + "test_export_padded_past_the_name_bound_is_refused_by_its_name_count_before_its_entries_are_verified"]),
    ("export-bound", "no bound on the entries in an export", "twoparty.py",
     "                if entries > MAX_ENTRIES:", "                if False:",
     [L + "test_an_export_with_more_entries_than_the_bound_is_refused_by_its_entry_count"]),
    ("export-bound", "every entry verified twice (the run count doubles at the bounds)", "twoparty.py",
     "        problems, _, _, bodies = nb.check_chain(copy.name, cli(), tuple(pin))\n",
     "        nb.check_chain(copy.name, cli(), tuple(pin))\n        problems, _, _, bodies = nb.check_chain(copy.name, cli(), tuple(pin))\n",
     [L + "test_a_check_at_every_bound_runs_tet_cli_at_most_most_runs_times",
      L + "test_check_of_an_export_padded_with_copies_is_bounded"]),
    ("record-size", "record.bin read without its size bound", "twoparty.py",
     '    "record": (MAX_RECORD, lambda b, shown: b),', '    "record": (1 << 40, lambda b, shown: b),',
     [F + "RecordSize.test_a_record_far_longer_than_any_v0_record_is_refused_without_parsing_it",
      I + "test_record_bin_of_30_MiB_of_empty_netstrings_is_refused_by_its_size_before_any_tet_cli_run"]),
    ("folder", "check-all reads WHAT.txt with a plain open (follows a symlink)", "samples.py",
     'expected = tp.read_input(os.path.join(d, n, "WHAT.txt"), "WHAT.txt", "text").splitlines()[1:]',
     'expected = open(os.path.join(d, n, "WHAT.txt"), encoding="utf-8").read().splitlines()[1:]',
     [I + "test_check_all_does_not_print_a_file_outside_the_folder_through_a_symlinked_WHAT_txt"]),
    ("folder", "check-all opens a sample folder that is a symlink", "samples.py",
     "        if stat.S_ISLNK(st.st_mode):\n            out.append((n, \"is a symlink, not a folder; not opened\"))\n        elif stat.S_ISDIR(st.st_mode)",
     "        if stat.S_ISDIR(os.stat(os.path.join(d, n)).st_mode)",
     [I + "test_check_all_does_not_open_a_sample_folder_that_is_a_symlink"]),
    ("folder", "printed lines are not escaped", "twoparty.py",
     '    out = []\n    for c in str(s):', '    return str(s)\n    out = []\n    for c in str(s):',
     [I + "test_check_all_prints_what_a_WHAT_txt_holds_only_escaped"]),
    ("no-stop", "a file that cannot be read stops the check instead of being a problem line", "samples.py",
     "        except tp.Refused as e:\n            self.unread.append(tp.NotChecked(str(e)))\n            return None",
     "        except tp.Refused as e:\n            raise",
     [I + "test_check_all_reports_every_folder_when_one_folder_cannot_be_read",
      I + "test_missing_pin_is_a_problem_line_not_a_traceback"]),
    ("no-stop", "WHAT.txt is decoded without refusing bytes that are not UTF-8", "twoparty.py",
     '        return b.decode("utf-8")\n    except UnicodeDecodeError:\n        raise Refused(f"{shown}: is not UTF-8")\n\n\nENTRY_TYPES',
     '        return b.decode("utf-8", "replace")\n    except UnicodeDecodeError:\n        raise Refused(f"{shown}: is not UTF-8")\n\n\nENTRY_TYPES',
     [I + "test_check_all_with_a_WHAT_txt_that_is_not_UTF_8_reports_that_folder_not_a_traceback"]),
    ("nesting", "no bound on JSON nesting", "twoparty.py",
     "    depth, in_str, esc = 0, False, False", "    return None",
     [I + "test_deeply_nested_export_envelope_is_a_log_conflict_on_the_system_python",
      I + "test_deeply_nested_signature_is_refused_on_this_python"]),
    ("chain", "an export's chain.json is not compared with the record's chain", "twoparty.py",
     "    if cenv != chain_env:", "    if False:",
     [L + "test_export_signed_under_another_chain_is_not_as_promised",
      C + "test_export_signed_for_another_chain_than_the_record_is_a_conflict"]),
    ("summary", "the summary judged by the checker's Unicode tables, as in v0.2", "twoparty.py",
     "        if not 0x20 <= byte <= 0x7E:",
     '        if __import__("unicodedata").normalize("NFC", s) != s or any(__import__("unicodedata").category(c) in ("Cc", "Cf", "Zl", "Zp") for c in s):',
     [F + "SummaryAcrossUnicodeVersions.test_one_signed_record_gets_one_exit_code_on_every_unicode_version_installed",
      F + "SummaryAcrossUnicodeVersions.test_a_summary_holding_a_code_point_unassigned_in_this_checker_is_refused"]),
    ("types", "an entry's fields are not type-checked exactly", "twoparty.py",
     "        if not is_type(e.get(k), t):", "        if False:",
     [F + "ExportEntries.test_an_entry_with_v_true_and_a_float_seq_is_not_as_promised",
      F + "ExportEntries.test_an_entry_with_a_float_seq_alone_is_not_as_promised"]),
    ("permit", "an entry may cite a permit the record does not name", "twoparty.py",
     '    if rec["permit.party"] != p and "permit" in entry:', "    if False:",
     [L + "test_entry_spending_a_permit_the_record_does_not_name_is_a_conflict"]),
    ("logs-words", '"LOGS: not checked" printed after the exports were checked', "twoparty.py",
     '        second = "LOGS: not judged, the signatures are not valid; " + "; ".join(parts)',
     '        second = "LOGS: not checked"',
     [W + "test_logs_line_does_not_say_not_checked_when_the_exports_were_checked"]),
    ("pins-from", "the FROM line does not say the folder vouches for itself", "samples.py",
     "        if not any(self.outside):\n            return FROM_FOLDER\n", "",
     [W + "test_a_sample_folder_check_says_its_pins_came_from_the_folder"]),
    ("pins-from", "a pin given from outside is ignored", "samples.py",
     'self.pins.append(self.get(folder, f"pin-{i}.txt", "pin", given, f"--pin-{i}"))',
     'self.pins.append(self.get(folder, f"pin-{i}.txt", "pin", None, f"--pin-{i}"))',
     [W + "test_a_pin_given_from_outside_is_the_one_checked_against"]),
    ("pins-from", "a file given from inside the folder is taken as outside", "samples.py",
     "    real, root = os.path.realpath(path), os.path.realpath(folder)\n", "    return True\n",
     [W + "test_a_pin_given_from_inside_the_folder_is_refused"]),
    ("record-words", "a format refusal counted as an invalid signature", "twoparty.py",
     "        problems = [RecordRefusal(str(e))]\n", "        return [str(e)], []\n",
     [S + "test_one_key_both_parties_sample_does_not_say_valid_signatures_are_invalid"]),
    ("export-file", "an export that is a file is taken as no export", "samples.py",
     "                        if os.path.lexists(os.path.join(folder, n))}",
     "                        if os.path.isdir(os.path.join(folder, n))}",
     [I + "test_export_1_that_is_a_file_is_a_problem_not_a_missing_export"]),
    ("readme", "the README does not say how to bind tet-cli to chain.json", "README.md",
     "TET_CHAIN_ID", "THE_CHAIN",
     [S + "test_readme_tells_a_verifier_how_to_bind_tet_cli_to_chain_json"]),
    ("readme", "the README does not describe a pin file or an export", "README.md",
     "tet-ed25519:", "the Ed25519 key id",
     [S + "test_readme_describes_pin_files_and_export_layout_for_an_independent_checker"]),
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


def scratch(t):
    d = os.path.join(t, "prep", "demos", "two-party-v0")
    os.makedirs(os.path.join(d, "hunt"))
    for n in FILES:
        shutil.copy(os.path.join(HERE, n), d)
    for n in os.listdir(os.path.join(HERE, "hunt")):
        if n.endswith(".py"):
            shutil.copy(os.path.join(HERE, "hunt", n), os.path.join(d, "hunt"))
    os.symlink(TOOLS, os.path.join(t, "tools"))
    return d


def run(d, tests):
    r = subprocess.run([sys.executable, "-m", "unittest"] + tests, cwd=os.path.join(d, "hunt"),
                       capture_output=True, text=True)
    return r.returncode, r.stderr


def one(c):
    fix, what, fname, old, new, tests = c
    t = tempfile.mkdtemp(prefix="two-party-checker-control-")
    try:
        d = scratch(t)
        path = os.path.join(d, fname)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        n = text.count(old)
        if n == 0 or (n != 1 and fname != "README.md"):
            return [f"CONTROL BROKEN  {fix}: {what}: the text to change is found {n} times"]
        with open(path, "w", encoding="utf-8") as f:
            f.write(text.replace(old, new))
        rc, err = run(d, tests)
        lines = []
        for test in tests:
            name = test.rsplit(".", 1)[1]
            failed = re.search(rf"^FAIL: {re.escape(name)} ", err, re.M) is not None
            errored = re.search(rf"^ERROR: {re.escape(name)} ", err, re.M) is not None
            ok = failed and not errored
            lines.append(f"{'fails as it must' if ok else 'DOES NOT FAIL AS IT MUST'}  {fix}: {what}: {name}")
            lines.append(f"    {ending(err, name, rc)}")
            if not ok:
                lines.append(err[-1500:])
        return lines
    finally:
        shutil.rmtree(t)


def main(argv):
    chosen = [c for c in CONTROLS if not argv or c[0] in argv]
    t = tempfile.mkdtemp(prefix="two-party-checker-control-")
    try:
        all_tests = sorted({x for c in chosen for x in c[5]})
        rc, err = run(scratch(t), all_tests)
        if rc != 0:
            print("the unbroken copy does not pass the controlled tests:\n" + err[-3000:])
            return 2
    finally:
        shutil.rmtree(t)
    with ThreadPoolExecutor(3) as ex:
        results = list(ex.map(one, chosen))
    bad = 0
    for lines in results:
        for ln in lines:
            print(ln)
            bad += ln.startswith(("DOES NOT", "CONTROL BROKEN"))
    print(f"{len(chosen)} controls, {sum(len(c[5]) for c in chosen)} test runs, {bad} not failing as they must")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
