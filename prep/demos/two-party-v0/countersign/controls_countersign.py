#!/usr/bin/env python3
"""Negative controls for the countersign page and the job record check (v0.4). Each control takes ONE
check out of a scratch copy, and every test it names must then FAIL by its assertion. The unbroken copy
must pass every named test first. Nothing in the repository is changed.

    TET_CLI=/path/to/tet-cli python3 prep/demos/two-party-v0/countersign/controls_countersign.py

Exit 0 only if every control made each of its tests fail.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
DEMO = os.path.dirname(HERE)
ROOT = os.path.normpath(os.path.join(DEMO, "..", "..", ".."))
JS = "countersign.js"
PY = "jobrecord.py"

# (what the control does, file, old text (found once), new text, tests that must fail).
# Tests ending in .mjs-test are node test names; the others are test_jobrecord.JobRecord methods.
CONTROLS = [
    ("the Ed25519 half is not verified", JS,
     "      half.ed.ok = await subtle.verify({ name: \"Ed25519\" }, key, sig, msg);",
     "      half.ed.ok = true;",
     ["the operator's Ed25519 half alone broken: shown not valid, the other half valid, nothing signed",
      "the contact's Ed25519 half alone broken in a countersigned file: that half not valid, the rest valid"]),
    ("the ML-DSA-44 half is not verified", JS,
     "      half.ml.ok = pqc.verify(env.tet.agent_mldsa44_pubkey_b64, ml[0].sig, msg) === true;",
     "      half.ml.ok = true;",
     ["the operator's ML-DSA-44 half alone broken: shown not valid, the other half valid, nothing signed",
      "the contact's ML-DSA-44 half alone broken in a countersigned file: that half not valid, the rest valid"]),
    ("an envelope's own copy of the record is not compared with the record", JS,
     "  if (!equalBytes(b64dec(env.payload, `${what}: payload`), record)) throw new Refused(`${what}: is over other bytes than this record`);\n",
     "",
     ["a record changed after the operator signed is refused, whether or not the envelope's copy was changed too",
      "test_a_record_changed_after_the_operator_signed"]),
    ("the page signs a file that is already countersigned", JS,
     "  if (env && env.format === FORMAT) throw new Refused(",
     "  if (false) throw new Refused(",
     ["a second countersign: the page will not sign a countersigned file, and a file with two contacts is refused",
      "test_a_second_countersign"]),
    ("the page signs again beside a countersigned file", JS,
     "  if (already.length) {", "  if (false) {",
     ["a second countersign: the page will not sign a countersigned file, and a file with two contacts is refused",
      "test_a_second_countersign"]),
    ("the page reads a countersigned file with fields beyond one contact", JS,
     ' || Object.keys(f).sort().join() !== "contact,format,operator,record"', "",
     ["a second countersign: the page will not sign a countersigned file, and a file with two contacts is refused"]),
    ("the operator's key ids are not compared with the record's", JS,
     "  if (operator.ed.ok && operator.ed.keyid !== rec[\"op.ed\"])",
     "  if (false)",
     ["an operator envelope made by another key than the record names: each half named, nothing signed"]),
    ("the page countersigns with the operator's own key", JS,
     '  if (key.pin[0] === h.rec["op.ed"] || key.pin[1] === h.rec["op.ml"]) throw', "  if (false) throw",
     ["the operator's key cannot countersign its own record"]),
    ("two countersigned files in one folder are not refused", PY,
     "    elif len(names) > 1:\n", "    elif False:\n",
     ["test_a_second_countersign"]),
    ("a countersign made with the operator's key is not refused", PY,
     "    if ct_pin[0] == op_pin[0] or ct_pin[1] == op_pin[1]:\n", "    if False:\n",
     ["test_a_countersign_made_with_the_operators_key_is_refused"]),
    ("a countersign is compared with the operator pin given, not the key the record names", PY,
     '(rec["op.ed"], rec["op.ml"]))  # the key the record names, not the pin given', "op_pin)",
     ["test_the_contacts_own_pin_given_as_the_operators_names_the_pin_not_the_countersign"]),
    ("a wrong operator pin is not named in plain words", PY,
     "        problems.append(f\"operator: the record names {rec['op.ed']} as its operator; this key is not the one you were given \"\n"
     "                        f\"by the operator ({op_pin[0]} in --pin-operator): stop, ask them\")\n", "",
     ["test_a_record_signed_correctly_by_another_operator_key_is_refused_by_the_pin_alone",
      "test_the_contacts_own_pin_given_as_the_operators_names_the_pin_not_the_countersign"]),
    ("a folder without record.bin is not named as the wrong folder", PY,
     "    wrong = not_a_record_folder(folder)\n", "    wrong = None\n",
     ["test_a_folder_that_is_not_the_record_folder_names_the_one_expected_and_the_one_given"]),
    ("the payload type of an envelope is not compared", PY,
     "    if env.get(\"payloadType\") != payload_type:\n", "    if False:\n",
     ["test_a_contact_signature_under_the_operators_payload_type_is_refused"]),
    ("the countersigned file's record is not compared with record.bin", PY,
     "    if inner != record:\n", "    if inner is None:\n",
     ["test_a_record_changed_after_the_operator_signed"]),
    ("the log's SHA-256 is not compared", PY,
     '        if got != rec["log.sha256"]:\n', "        if False:\n",
     ["test_a_log_file_changed_after_signing"]),
    ("--pin-contact is not compared", PY,
     "    if ct_pin_given and ct_pin != tuple(ct_pin_given):\n", "    if False:\n",
     ["test_pins_kept_outside_the_folder_are_compared"]),
    ("a folder with no countersign passes", PY,
     '        problems.append("contact: not countersigned: no countersigned.json in the folder")\n', "        pass\n",
     ["test_a_folder_not_countersigned_yet_is_not_a_pass"]),
    # The place test for --pin-operator, --pin-contact and --chain (v0.4e), one way of weakening it at a time.
    ("a pin or chain inside the folder is not refused", PY,
     "            if tp.given_inside(path, folder, flag):\n", "            if False:\n",
     ["test_pins_and_chain_inside_the_folder_are_refused_by_their_flag",
      "test_a_pin_reached_through_a_link_from_outside_into_the_folder_is_refused",
      "test_a_pin_reached_through_a_link_in_the_folder_to_outside_is_refused",
      "test_a_pin_outside_that_is_a_hard_link_to_a_file_in_the_folder_is_refused"]),
    ("the place test compares resolved paths only", "../twoparty.py",
     "    if nb.pin_is_inside(path, folder):\n",
     "    if os.path.commonpath([os.path.realpath(path), os.path.realpath(folder)]) == os.path.realpath(folder):\n",
     ["test_a_pin_reached_through_a_link_in_the_folder_to_outside_is_refused",
      "test_a_pin_outside_that_is_a_hard_link_to_a_file_in_the_folder_is_refused"]),
    ("the place test compares the paths as written", "../twoparty.py",
     "    if nb.pin_is_inside(path, folder):\n",
     "    if os.path.commonpath([os.path.abspath(path), os.path.abspath(folder)]) == os.path.abspath(folder):\n",
     ["test_a_pin_reached_through_a_link_from_outside_into_the_folder_is_refused"]),
    ("a file with more than one name is not refused", "../twoparty.py",
     "    if links > 1:\n", "    if False:\n",
     ["test_a_pin_hard_linked_into_a_subfolder_the_walk_cannot_list_is_refused"]),
    ("the folder is walked without a bound", "../twoparty.py",
     "        if n > MAX_FOLDER_NAMES:\n", "        if False:\n",
     ["test_a_folder_too_large_to_walk_for_the_inside_test_is_refused_naming_the_bound"]),
    # A tet-cli that gives no readable answer: exit 2 and no verdict, each part taken out alone.
    ("any tet-cli result is taken as an answer", "../twoparty.py",
     '    raise ToolFault(f"tet-cli agent verify gave no readable answer (exit {rc}); nothing was judged")\n', "    return rc, out\n", ["test_a_tet_cli_that_fails_at_any_call_gives_exit_2_and_no_verdict", "test_a_tet_cli_that_says_nothing_and_exits_0_does_not_pass_a_broken_countersign"]),
    ("exit 0 is taken as valid without the OK line", "../twoparty.py",
     "    if rc == 0 and any(VERIFY_OK", "    if rc == 0 or any(VERIFY_OK", ["test_a_tet_cli_that_fails_at_any_call_gives_exit_2_and_no_verdict", "test_a_tet_cli_that_says_nothing_and_exits_0_does_not_pass_a_broken_countersign"]),
    ("a tet-cli that dies or exits 1 silently is taken as a refusal", "../twoparty.py",
     "    if rc == 1 and (any(", "    if rc != 0 or (any(", ["test_a_tet_cli_that_fails_at_any_call_gives_exit_2_and_no_verdict"]),
    ("check reports a tool fault as a refusal, exit 1", PY,
     "    except tp.ToolFault as e:", "    except ZeroDivisionError as e:", ["test_a_tet_cli_that_fails_at_any_call_gives_exit_2_and_no_verdict", "test_a_tet_cli_that_says_nothing_and_exits_0_does_not_pass_a_broken_countersign"]),
    # A tet-cli that cannot be started: exit 2 and no verdict, for check and for make.
    ("a tet-cli that cannot be started is reported as a refusal, exit 1", "../twoparty.py",
     "nb.run_cli = run_cli\n", "\n",
     ["test_a_tet_cli_that_cannot_be_started_gives_exit_2_and_no_verdict",
      "test_a_tet_cli_gone_before_the_second_call_gives_exit_2_and_no_verdict",
      "test_make_with_a_tet_cli_that_cannot_be_started_gives_exit_2_and_no_folder"]),
    ("the runner passes notebook's plain Fail through", "../twoparty.py",
     '        raise ToolFault(f"{e}; nothing was judged") from e\n', "        raise\n",
     ["test_a_tet_cli_that_cannot_be_started_gives_exit_2_and_no_verdict",
      "test_a_tet_cli_gone_before_the_second_call_gives_exit_2_and_no_verdict",
      "test_make_with_a_tet_cli_that_cannot_be_started_gives_exit_2_and_no_folder"]),
    ("make reports a tet-cli that fails to sign as a refusal, exit 1", PY,
     "        raise tp.ToolFault(f\"tet-cli agent sign gave no signature (signing failed",
     "        raise Refused(f\"tet-cli agent sign gave no signature (signing failed",
     ["test_make_with_a_tet_cli_that_gives_no_valid_signature_gives_exit_2_and_no_folder"]),
    ("make takes tet-cli's exit 0 as a signature", PY,
     "    if why:\n        raise tp.ToolFault(f\"tet-cli agent sign gave no valid signature", "    if False:\n        raise tp.ToolFault(f\"tet-cli agent sign gave no valid signature",
     ["test_make_with_a_tet_cli_that_gives_no_valid_signature_gives_exit_2_and_no_folder"]),
    # make reads a notebook's genesis hash at the one entry: each form accepted or refused for its own reason.
    ("make requires the 0x in a notebook's genesis hash (the v0.4c rule)", PY,
     "    env = tp.notebook_chain(d)\n", "    env = tp.notebook_signing_chain(d)\n",
     ["test_make_reads_a_notebook_genesis_hash_with_or_without_0x_as_one_chain"]),
    ("make signs with the notebook's chain.json as written", PY,
     '{**env, "TET_MNEMONIC": nb.read_phrase(d)}', '{**nb.chain_env(d), "TET_MNEMONIC": nb.read_phrase(d)}',
     ["test_make_reads_a_notebook_genesis_hash_with_or_without_0x_as_one_chain"]),
    # Only for the test's own notebook copy ("operator"): setUpClass makes its folders from a 0x notebook, so
    # breaking every make would end the suite in setUpClass errors, never in this test's assertion.
    ("make does not take the 0x off the notebook's genesis hash", PY,
     "    env = tp.notebook_chain(d)\n",
     '    env = tp.notebook_chain(d)\n    if os.path.basename(d) == "operator":\n'
     '        env = tp.tet_cli_chain(env["TET_CHAIN_ID"], nb.chain_env(d)["TET_GENESIS_HASH"])\n',
     ["test_make_reads_a_notebook_genesis_hash_with_or_without_0x_as_one_chain"]),
    ("0X is not named", "../twoparty.py",
     '    if h[:2] == "0X":\n        return "starts with 0X, not 0x"\n', "",
     ["test_make_refuses_a_notebook_genesis_hash_in_any_other_form_naming_it"]),
    ("0x is taken off more than once", "../twoparty.py",
     '    h = g[2:] if g.startswith("0x") else g\n', '    h = g\n    while h.startswith("0x"):\n        h = h[2:]\n',
     ["test_make_refuses_a_notebook_genesis_hash_in_any_other_form_naming_it"]),
    ("capitals are read as lowercase", "../twoparty.py",
     "    if HEX64.fullmatch(h):\n        return None\n", "    if HEX64.fullmatch(h.lower()):\n        return None\n",
     ["test_make_refuses_a_notebook_genesis_hash_in_any_other_form_naming_it"]),
    ("a hash of the wrong length is not named by its length", "../twoparty.py",
     "    if len(h) != 64:\n", "    if False:\n",
     ["test_make_refuses_a_notebook_genesis_hash_in_any_other_form_naming_it"]),
    # make and the countersign page.
    ("build_page.mjs compares its path without resolving a symlink", "build_page.mjs",
     "process.argv[1] && realpathSync(process.argv[1]) === fileURLToPath(import.meta.url)",
     "process.argv[1] === fileURLToPath(import.meta.url)", ["test_make_through_a_symlinked_path_writes_the_page"]),
    ("make does not look for the page it built", PY,
     "    if r.returncode != 0 or not os.path.isfile(page) or os.path.getsize(page) == 0:\n", "    if r.returncode != 0:\n",
     ["test_make_refuses_when_the_page_is_not_written"]),
    ("make leaves a half-made folder behind", PY,
     "        shutil.rmtree(out)  #", "        pass  #", ["test_make_refuses_when_the_page_is_not_written"]),
    ("make takes a log named like a file of the folder", PY,
     'if rec["log.name"].lower() in OWN_FILES or COUNTERSIGNED.fullmatch(rec["log.name"]):', "if False:",
     ["test_make_refuses_a_log_named_like_a_file_of_the_folder"]),
    ("make compares the log name with the folder's files by case", PY,
     'if rec["log.name"].lower() in OWN_FILES', 'if rec["log.name"] in OWN_FILES',
     ["test_make_refuses_a_log_named_like_a_file_of_the_folder"]),
]


def scratch(t):
    """A copy of the demo at the same depth, with the repository's other parts linked, not copied."""
    d = os.path.join(t, "prep", "demos", "two-party-v0")
    os.makedirs(d)
    for n in ("twoparty.py", "samples.py", "sample_clock.py", "faulty_tet_cli.sh"):
        shutil.copy(os.path.join(DEMO, n), d)
    shutil.copytree(HERE, os.path.join(d, "countersign"), ignore=shutil.ignore_patterns("__pycache__"))
    for n in ("tools", "tet-agent-sdk", "tet-core"):
        os.symlink(os.path.join(ROOT, n), os.path.join(t, n))
    return os.path.join(d, "countersign")


def run(c, tests):
    """{test name: "pass" | "fail" | "error"} for the tests named."""
    got = {}
    node = [x for x in tests if not x.startswith("test_")]
    py = [x for x in tests if x.startswith("test_")]
    if node:
        r = subprocess.run(["node", "--test", "--test-reporter=tap", os.path.join(c, "test_countersign.mjs")],
                           capture_output=True, text=True, timeout=600)
        for x in node:
            if re.search(rf"^ok \d+ - {re.escape(x)}$", r.stdout, re.M):
                got[x] = "pass"
            elif re.search(rf"^not ok \d+ - {re.escape(x)}$", r.stdout, re.M):
                got[x] = "fail"
            else:
                got[x] = "error"
    if py:
        r = subprocess.run([sys.executable, "-m", "unittest", "-v"] + [f"test_jobrecord.JobRecord.{x}" for x in py],
                           cwd=c, capture_output=True, text=True, timeout=1200)
        for x in py:
            if re.search(rf"^FAIL: {re.escape(x)} ", r.stderr, re.M):
                got[x] = "fail"
            elif re.search(rf"^ERROR: {re.escape(x)} ", r.stderr, re.M):
                got[x] = "error"
            elif re.search(rf"^{re.escape(x)} .*\.\.\. ok$", r.stderr, re.M):
                got[x] = "pass"
            else:
                got[x] = "error"
    return got


def main():
    t = tempfile.mkdtemp(prefix="countersign-control-")
    try:
        all_tests = sorted({x for c in CONTROLS for x in c[4]})
        got = run(scratch(os.path.join(t, "clean")), all_tests)
        if set(got.values()) != {"pass"}:
            print("the unbroken copy does not pass the controlled tests:", {k: v for k, v in got.items() if v != "pass"})
            return 2
        bad = 0
        for i, (what, fname, old, new, tests) in enumerate(CONTROLS):
            c = scratch(os.path.join(t, str(i)))
            path = os.path.join(c, fname)
            with open(path, encoding="utf-8") as f:
                text = f.read()
            if text.count(old) != 1:
                print(f"CONTROL BROKEN  {what}: the text to change is found {text.count(old)} times")
                bad += 1
                continue
            with open(path, "w", encoding="utf-8") as f:
                f.write(text.replace(old, new))
            for x, v in run(c, tests).items():
                ok = v == "fail"
                bad += not ok
                print(f"{'fails as it must' if ok else 'DOES NOT FAIL AS IT MUST (' + v + ')'}  {what}: {x}")
        print(f"{len(CONTROLS)} controls, {sum(len(c[4]) for c in CONTROLS)} test runs, {bad} not failing as they must")
        return 1 if bad else 0
    finally:
        shutil.rmtree(t)


if __name__ == "__main__":
    sys.exit(main())
