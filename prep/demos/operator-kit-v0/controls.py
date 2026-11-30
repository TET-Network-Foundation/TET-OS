#!/usr/bin/env python3
"""Negative controls: break ONE check of kit.py at a time in a scratch copy and require its tests to FAIL.

    TET_CLI=/path/to/tet-cli python3 prep/demos/operator-kit-v0/controls.py [--part K/N]

With --part K/N only every N-th control from the K-th (1-based) runs, so N processes can share the list.

Exit 0 only if every control made each of its tests fail (and the unbroken copy passes them).
"""

import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.dirname(HERE))
import tetcli_path  # noqa: E402

# The line that turns the two-party check's findings into the hand-over's problems.
HANDOVER = '    problems = [f"handover: {x}" for x in problems] + [f"handover: {x}" for x in notes]\n'
# A limit line left out keeps its place: the operator-only lists pick DOES_NOT_SHOW lines by position, so removing
# one would crash the kit on import instead of leaving the line out of the report.
LEFT_OUT = '    "(left out)",\n'
TOSTR = '    problems, notes = [str(x) for x in problems], [str(x) for x in notes]\n'
ROBOT_PLACE = '        problems[at:at] = robot_place_problems(p, tp.decode(record), tp.sha(record), bodies)\n'

# (name, old text, new text, tests that must fail); old may be a list of (old, new) edits, new then None.
# Every test must FAIL by its own assertion: an ERROR (the test raising, or dying with the process) is not a
# failure of what it asserts, so a control whose test errors is reported as such and counts against the run.
CONTROLS = [
    ("chunk hash not compared",
     "elif sha(log[off:off + n]) != m.group(6) or off + n > len(log):", "elif False:",
     ["Kit.test_changed_byte_in_the_log_is_refused_for_its_chunk",
      "OperatorOnly.test_a_changed_byte_in_its_log_is_refused_for_its_chunk"]),
    ("bytes after the last chunk allowed",
     "elif expect_off != len(log):", "elif False:",
     ["Kit.test_bytes_added_after_the_last_chunk_are_refused"]),
    ("robot log signatures not checked",
     "        if lp:\n", "        if False:\n",
     ["Kit.test_one_swapped_half_of_a_chunk_signature_is_refused"]),
    # The hand-over check has three parts, each broken on its own: what the two logs hold for the record,
    # and each half of the signatures. A half's verify runs inside tet-cli; here the kit drops that half's
    # refusal, which is what a kit that skipped the half would report.
    # The two-party check's findings are turned into plain text (TOSTR) before HANDOVER, so a log conflict is
    # dropped there, while it still has its type; the robot's place is the kit's own check (robot_place_problems).
    ("hand-over: the customer log's record check dropped (signatures and the robot's place still checked)",
     TOSTR, TOSTR.replace("for x in problems]", "for x in problems if not isinstance(x, tp.LogConflict)]"),
     ["Kit.test_changed_handover_field_is_refused_by_both_signatures",
      "Kit.test_a_correctly_signed_handover_the_logs_do_not_hold_is_refused_by_the_log_record_check_alone"]),
    ("hand-over: the robot's place in its log not judged (signatures and the customer's log still checked)",
     ROBOT_PLACE, "        problems[at:at] = []\n",
     ["Kit.test_changed_handover_field_is_refused_by_both_signatures",
      "Kit.test_a_correctly_signed_handover_the_logs_do_not_hold_is_refused_by_the_log_record_check_alone",
      "Kit.test_handover_naming_a_robot_place_past_the_log_is_refused_for_that_place"]),
    ("hand-over: the robot's entry not required to cite the permit the record names for the robot",
     '    if rec["permit.party"] == p and entry.get("permit") != rec["permit.id"]:\n', "    if False:\n",
     ["Kit.test_a_correctly_signed_handover_naming_a_robot_permit_its_log_does_not_cite_is_refused_for_the_permit"]),
    ("hand-over: an Ed25519 half's refusal dropped (ML-DSA-44 and the logs still checked)",
     HANDOVER, HANDOVER.replace("for x in problems]",
                                "for x in problems if isinstance(x, tp.LogConflict) or 'ed25519' not in x.lower()]"),
     ["Kit.test_one_swapped_half_of_a_handover_signature_is_refused"]),
    ("hand-over: an ML-DSA-44 half's refusal dropped (Ed25519 and the logs still checked)",
     HANDOVER, HANDOVER.replace("for x in problems]",
                                "for x in problems if isinstance(x, tp.LogConflict) or 'ml-dsa' not in x.lower()]"),
     ["Kit.test_one_swapped_half_of_a_handover_signature_is_refused"]),
    ("agreed hash not opened",
     "    if not opens:\n", "    if False:\n",
     ["Kit.test_changed_document_does_not_open_the_agreed_hash"]),
    ("document not bound to this log",
     "    if document != want:\n", "    if False:\n",
     ["Kit.test_handover_signed_over_another_log_root_is_refused"]),
    ("document's job not compared with the log's",
     "    if job_of(document) != log_job:\n", "    if False:\n",
     ["Kit.test_handover_naming_another_job_than_the_log_is_refused"]),
    ("a job line between the start and end lines allowed",
     "    if len(mentions) > 2:\n", "    if False:\n",
     ["Kit.test_a_log_naming_two_jobs_is_refused", "Kit.test_a_near_miss_start_inside_the_job_is_refused",
      "Kit.test_a_numbered_job_mention_in_the_middle_of_a_line_is_refused",
      "Kit.test_job_in_log_takes_one_whole_line_start_and_end"]),
    ("start and end lines found anywhere in a line (search), not as the whole line",
     "    return rx.fullmatch(line)\n", "    return rx.search(line)\n",
     ["Kit.test_the_start_line_is_matched_as_a_whole_line", "Kit.test_near_miss_end_lines_are_refused"]),
    ("start and end lines matched from the line's start only (match), not to its end",
     "    return rx.fullmatch(line)\n", "    return rx.match(line)\n",
     ["Kit.test_near_miss_end_lines_are_refused"]),
    ("any exact start line taken, not the first job line",
     "    start = whole_line(JOB_START, first)\n",
     "    start = next((m for m in (whole_line(JOB_START, x) for _, x in mentions) if m), None)\n",
     ["Kit.test_near_miss_job_lines_around_another_job_are_refused"]),
    ("any exact end line taken, not the last job line",
     "    end = whole_line(JOB_END, last) if last_no != first_no else None\n",
     "    end = next((m for m in (whole_line(JOB_END, x) for _, x in mentions[1:]) if m), None)\n",
     ["Kit.test_a_near_miss_end_after_the_end_line_is_refused"]),
    ("an id after the word job not compared with the start line's",
     "        if other is not None:\n", "        if False:\n",
     ["Kit.test_an_outer_job_split_over_two_lines_around_another_job_is_refused",
      "Kit.test_a_start_line_whose_text_names_another_job_is_refused",
      "Kit.test_a_middle_line_naming_another_job_is_refused", "Kit.test_an_id_glued_to_the_word_job_is_seen",
      "Kit.test_every_word_job_is_judged_also_one_inside_the_id"]),
    ("each 'job <id>' consumed by the scan (no lookahead), so a 'job' inside an id is not judged",
     "        pos = w.end()\n", "        pos = k.start() + len(head)\n",
     ["Kit.test_every_word_job_is_judged_also_one_inside_the_id"]),
    ("a separator required between the word job and the id",
     "        head = ID_HEAD.match(line, k.start()).group(0)\n",
     "        head = ID_HEAD.match(line, k.start()).group(0) if k.start() > w.end() else sid\n",
     ["Kit.test_an_id_glued_to_the_word_job_is_seen"]),
    ("the end line's job not compared with the start line's",
     "    if end.group(1) != start.group(1):\n", "    if False:\n",
     ["Kit.test_job_in_log_takes_one_whole_line_start_and_end"]),
    ("one person holding both keys left out of the limits",
     "    \"that two parties took part: here one person made and held both sides' keys, the robot's and the \"\n"
     "    \"customer's, on one machine\",\n", LEFT_OUT,
     ["Kit.test_report_names_its_limits"]),
    ("made-up job, company and customer left out of the limits",
     "    \"that any of it is real: the job, the company and the customer are made up; there is no real customer\",\n",
     LEFT_OUT, ["Kit.test_report_names_its_limits"]),
    # The caps. A cap left out, or run after the job rules, lets a rule answer instead: the exact reason differs.
    ("the line cap left out",
     "        if too_long:\n", "        if False:\n",
     ["Kit.test_a_line_one_byte_over_the_cap_is_refused",
      "Kit.test_a_long_line_after_the_start_line_is_refused_for_the_cap"]),
    ("the line cap moved behind the job rules",
     [("        if too_long:\n", "        if False:\n"),
      ('        return ["handover: document.txt does not name this job.log and its signed chunks"]\n',
       '        return ["handover: document.txt does not name this job.log and its signed chunks"]\n'
       '    if long_line(log):\n        return [long_line(log)]\n')], None,
     ["Kit.test_a_line_one_byte_over_the_cap_is_refused",
      "Kit.test_a_long_line_after_the_start_line_is_refused_for_the_cap"]),
    ("the line cap one byte short (a line of exactly the cap refused)",
     "        if len(line) > MAX_LINE:\n", "        if len(line) >= MAX_LINE:\n",
     ["Kit.test_a_line_of_exactly_the_cap_is_valid"]),
    ("the record caps left out",
     "            if too_many:  # before any record is verified\n", "            if False:\n",
     ["Kit.test_a_log_with_more_records_than_the_cap_is_refused",
      "Kit.test_a_robot_log_one_record_over_its_cap_is_refused",
      "Kit.test_a_customer_log_one_record_over_its_cap_is_refused"]),
    ("the robot's record cap left out (the customer's still counted)",
     'too_many = too_many_records(pkg, "robot-log") or too_many_records(pkg, "customer-log")',
     'too_many = too_many_records(pkg, "customer-log")',
     ["Kit.test_a_robot_log_one_record_over_its_cap_is_refused"]),
    ("the customer's record cap left out (the robot's still counted)",
     'too_many = too_many_records(pkg, "robot-log") or too_many_records(pkg, "customer-log")',
     'too_many = too_many_records(pkg, "robot-log")',
     ["Kit.test_a_customer_log_one_record_over_its_cap_is_refused"]),
    ("one cap for both sides (the robot's number for the customer too)",
     '"customer-log": MAX_CUSTOMER_RECORDS}', '"customer-log": MAX_ROBOT_RECORDS}',
     ["Kit.test_a_customer_log_one_record_over_its_cap_is_refused"]),
    ("the record caps one short (a log of exactly its cap refused)",
     "    if n > cap:\n", "    if n >= cap:\n",
     ["Kit.test_each_side_at_exactly_its_cap_is_valid"]),
    ("each log verified twice (the robot's log for its chunks and again for the hand-over)",
     "        with each_log_verified_once(), files_held():\n", "        with contextlib.nullcontext(), files_held():\n",
     ["Kit.test_each_log_is_verified_once"]),
    ("the robot's log handed to the two-party check as an export too",
     '{1: os.path.join(pkg, "customer-log")}',
     '{0: os.path.join(pkg, "robot-log"), 1: os.path.join(pkg, "customer-log")}',
     ["Kit.test_each_log_is_verified_once"]),
    # The catch. Taken out, the reader's process ends with a traceback; the tests run kit.py in its own
    # process and assert on the report line, so they FAIL by their own assertion, not by error.
    ("the catch of a crash in a reading tool taken out",
     "    except Exception as e:  # noqa: BLE001 - fail closed on any crash in a reading tool, with a report\n"
     "        return [unreadable(pkg, step, e)], None\n", "",
     ["Kit.test_a_robot_record_of_nested_brackets_is_refused_with_a_report",
      "Kit.test_a_customer_record_of_nested_brackets_is_refused_with_a_report"]),
    ("the crashed file not named (only the part being checked)",
     '        for p in (held_file(frame), frame.f_locals.get("path")):\n', "        for p in ():\n",
     ["Kit.test_a_robot_record_of_nested_brackets_is_refused_with_a_report",
      "Kit.test_a_customer_record_of_nested_brackets_is_refused_with_a_report"]),
    ("a reason printed as it is (an unprintable key id ends the report with a traceback)",
     '    enc = getattr(stream or sys.stdout, "encoding", None) or "utf-8"\n', "    return s\n",
     ["Kit.test_a_reason_quoting_an_unprintable_key_id_is_printed_escaped",
      "Kit.test_a_reason_quoting_control_and_non_ascii_bytes_is_printed_escaped",
      "Kit.test_the_report_prints_on_an_ascii_stream_without_a_traceback"]),
    ("control characters printed as they are (the stream's encoding still escapes what it cannot write)",
     [('    s = "".join(c.encode("unicode_escape").decode("ascii") if unicodedata.category(c) in ESCAPED or\n'
       '                unicodedata.category(c)[0] == "C" else c for c in s)\n', "")], None,
     ["Kit.test_a_reason_quoting_control_and_non_ascii_bytes_is_printed_escaped"]),
    ("what the stream's encoding cannot write printed as it is (control characters still escaped)",
     '    return s.encode(enc, "backslashreplace").decode(enc)\n', "    return s\n",
     ["Kit.test_the_report_prints_on_an_ascii_stream_without_a_traceback"]),
    ("an envelope's crash named by its record, not by the envelope",
     "    return next(iter(held.values())) if len(held) == 1 else None\n", "    return None\n",
     ["Kit.test_a_robot_envelope_of_nested_brackets_is_refused_naming_the_envelope",
      "Kit.test_a_customer_envelope_of_nested_brackets_is_refused_naming_the_envelope"]),
    ("the part being checked not named when no file is held",
     '            step = "job.log" if alone else "handover"\n', '            step = "job.log" if alone else step\n',
     ["Kit.test_a_crash_where_no_file_is_held_names_the_part_being_checked"]),
    ("the caps left out of the limits",
     'is refused before it is read further, also when it is honest",\n', 'is read",\n',
     ["Kit.test_report_names_its_limits"]),
    ("the measured worst case left out of the limits",
     '    f"how long a check takes on another machine: with both record caps full and every reading citing a permit, "\n'
     '    f"the slowest whole check measured took {WORST_CASE_S} s on the machine this was built on (README, Limits)",\n',
     LEFT_OUT, ["Kit.test_report_names_its_limits"]),
    # Keys in their files, pins from outside the package. Each side's pin is broken on its own.
    ("check reads the robot's pin from inside the package",
     "            robot_pin, customer_pin = outside_pins(pkg, robot_pin, customer_pin)",
     "            robot_pin, customer_pin = (nb.PIN_RE.fullmatch(read(pkg, \"pins\", \"robot.pin\").decode()).groups(), outside_pins(pkg, robot_pin, customer_pin)[1])",
     ["Kit.test_a_package_resigned_with_another_robot_key_is_refused_against_the_outside_pin"]),
    ("check reads the customer's pin from inside the package",
     "            robot_pin, customer_pin = outside_pins(pkg, robot_pin, customer_pin)",
     "            robot_pin, customer_pin = (outside_pins(pkg, robot_pin, customer_pin)[0], nb.PIN_RE.fullmatch(read(pkg, \"pins\", \"customer.pin\").decode()).groups())",
     ["Kit.test_a_package_resigned_with_another_customer_key_is_refused_against_the_outside_pin"]),
    ("a missing outside pin taken from inside the package",
     [("    missing = [flag for flag, p in zip(flags, (robot_pin, customer_pin)) if not p]\n",
       "    robot_pin = robot_pin or os.path.join(pkg, 'pins', 'robot.pin')\n"
       "    customer_pin = customer_pin or os.path.join(pkg, 'pins', 'customer.pin')\n"
       "    missing = []\n"),
      ("        if nb.pin_is_inside(p, pkg):\n", "        if False:\n")], None,
     ["Kit.test_check_without_outside_pins_refuses_and_names_what_is_missing",
      "Kit.test_check_from_the_command_line_without_pins_refuses"]),
    ("a pin inside the package accepted",
     "        if nb.pin_is_inside(p, pkg):\n", "        if False:\n",
     ["Kit.test_a_pin_inside_the_package_is_refused"]),
    ("the key file's mode not checked before it is opened",
     "    if st.st_mode & 0o7177:  # anything but owner read/write, setuid/setgid/sticky included\n", "    if False:\n",
     ["Kit.test_a_customer_key_file_with_a_wider_mode_is_refused_before_it_is_opened",
      "Kit.test_a_robot_key_file_with_a_wider_mode_is_refused_before_it_is_opened"]),
    ("a key file that is a symbolic link not refused as one",
     "    if stat.S_ISLNK(st.st_mode):\n        raise Fail(f\"key file", "    if False:\n        raise Fail(f\"key file",
     ["Kit.test_a_customer_key_file_that_is_a_symbolic_link_is_refused_before_it_is_opened",
      "Kit.test_a_robot_key_file_that_is_a_symbolic_link_is_refused_before_it_is_opened"]),
    ("the robot's key file not checked",
     "    check_key_file(os.path.join(d, \"device.key\"))\n", "",
     ["Kit.test_a_robot_key_file_with_a_wider_mode_is_refused_before_it_is_opened",
      "Kit.test_a_robot_key_file_that_is_a_symbolic_link_is_refused_before_it_is_opened"]),
    ("the customer's key file not checked",
     "    check_key_file(customer_key)  # both key files are judged before anything is read or signed\n", "",
     ["Kit.test_a_customer_key_file_with_a_wider_mode_is_refused_before_it_is_opened",
      "Kit.test_a_customer_key_file_that_is_a_symbolic_link_is_refused_before_it_is_opened"]),
    ("the customer's phrase copied into make's scratch folder, not linked",
     "    os.symlink(os.path.abspath(key), os.path.join(d, \"device.key\"))\n",
     "    shutil.copy(key, os.path.join(d, \"device.key\"))\n",
     ["Kit.test_no_phrase_appears_in_any_output_log_or_temp_file_of_make_or_check"]),
    ("make prints the customer's phrase",
     "        customer = customer_folder(work, customer_key, robot) if customer_key is not None else None\n",
     "        customer = customer_folder(work, customer_key, robot) if customer_key is not None else None\n"
     "        print(open(customer_key).read()) if customer_key is not None else None\n",
     ["Kit.test_no_phrase_appears_in_any_output_log_or_temp_file_of_make_or_check"]),
    ("a robot folder that already holds records accepted",
     "    if seq != 0 or any(", "    if False and any(",
     ["Kit.test_a_robot_folder_that_already_holds_records_is_refused"]),
    ("the robot's key accepted as the customer's",
     "        if customer and tp.pin_of(customer) == tp.pin_of(robot):\n", "        if False:\n",
     ["Kit.test_the_robot_key_as_the_customer_key_is_refused"]),
    ("a folder of the package that cannot be listed skipped",
     "    for top, dirs, files in os.walk(pkg, onerror=unlistable):\n", "    for top, dirs, files in os.walk(pkg):\n",
     ["Kit.test_a_folder_in_the_package_the_check_cannot_list_is_refused"]),
    ("a pin with a second name accepted",
     "            if os.lstat(p).st_nlink != 1:", "            if False:",
     ["Kit.test_a_pin_with_a_second_name_is_refused"]),
    ("the package entry cap left out",
     "        if n > MAX_ENTRIES:\n", "        if False:\n",
     ["Kit.test_a_package_over_the_entry_cap_is_refused"]),
    ("the package entry cap one short (a package of exactly the cap refused)",
     "        if n > MAX_ENTRIES:\n", "        if n >= MAX_ENTRIES:\n",
     ["Kit.test_a_package_over_the_entry_cap_is_refused"]),
    # The signed summary names this package's job.
    ("the summary's job not compared with job.log's",
     "    if summary_id != log_job:\n", "    if False:\n",
     ["Kit.test_a_signed_summary_naming_another_job_than_the_log_is_refused"]),
    ("make signs the fixed summary of the made-up job, whatever the package's job",
     "        summary = summary_of(job)\n", '        summary = "inspection job J-0412 handed over"\n',
     ["Kit.test_an_honest_package_for_each_of_three_job_ids_is_valid_and_its_summary_names_its_id"]),
    ("a summary without the word job read on",
     "    if n == 0:\n", "    if False:\n",
     ["Kit.test_a_signed_summary_with_no_job_two_jobs_or_another_form_is_refused"]),
    ("a summary saying job twice read on",
     "    if n > 1:\n", "    if False:\n",
     ["Kit.test_a_signed_summary_with_no_job_two_jobs_or_another_form_is_refused"]),
    ("the summary's form searched for, not matched whole",
     "    m = SUMMARY_JOB.fullmatch(summary)\n", "    m = SUMMARY_JOB.search(summary)\n",
     ["Kit.test_a_signed_summary_with_no_job_two_jobs_or_another_form_is_refused"]),
    # chain.json, anchor.json and the size of job.log.
    ("chain.json judged by the notebook's reason alone",
     [('            cenv = chain_of(pkg, "robot-log")\n', '            cenv = nb.chain_env(os.path.join(pkg, "robot-log"))\n'),
      ('            if not alone and chain_of(pkg, "customer-log") != cenv:',
       '            if not alone and nb.chain_env(os.path.join(pkg, "customer-log")) != cenv:')], None,
     ["Kit.test_a_chain_json_that_is_not_a_chain_binding_is_refused_saying_so",
      "Kit.test_a_missing_chain_json_is_refused_as_missing"]),
    ("a missing chain.json not told apart from a bad one",
     '        raise Fail(f"{side}: chain.json is missing") from None\n', "        raise Fail(bad) from None\n",
     ["Kit.test_a_missing_chain_json_is_refused_as_missing"]),
    ("anchor.json read keeping the last value of a key named twice",
     "json.loads(raw, object_pairs_hook=no_duplicate_keys)", "json.loads(raw)",
     ["Kit.test_an_anchor_file_naming_a_key_twice_is_refused"]),
    ("the size cap one short (a job.log of exactly MAX_LOG refused)",
     "        if os.path.getsize(p) > cap:\n", "        if os.path.getsize(p) >= cap:\n",
     ["Kit.test_a_job_log_of_exactly_max_log_bytes_is_read"]),
    ("the size cap left out",
     "        if os.path.getsize(p) > cap:\n", "        if False:\n",
     ["Kit.test_a_job_log_one_byte_over_max_log_is_refused_for_its_size"]),
    ("an anchor claim accepted",
     "    if a != NOT_ANCHORED:\n", "    if False:\n",
     ["Kit.test_an_anchor_claim_is_refused_not_trusted"]),
    # What a log may hold: each rule broken on its own.
    ("robot log: a record after the hand-over allowed",
     "    if h != seqs[-1]:\n", "    if False:\n",
     ["Kit.test_a_signed_record_after_the_hand_over_in_the_robot_log_is_refused"]),
    ("robot log: a second hand-over allowed",
     "    if len(handovers) > 1:\n", "    if False:\n",
     ["Kit.test_a_second_hand_over_record_in_the_robot_log_is_refused"]),
    ("robot log: a record that is not a chunk allowed before the hand-over",
     "    if other is not None:\n        return (f\"robot log: record {other}", "    if False:\n        return (f\"robot log: record {other}",
     ["Kit.test_a_signed_record_between_the_chunks_in_the_robot_log_is_refused"]),
    ("robot log: what it holds not judged at all",
     "            if holds:\n", "            if False:\n",
     ["Kit.test_a_signed_record_after_the_hand_over_in_the_robot_log_is_refused",
      "Kit.test_a_second_hand_over_record_in_the_robot_log_is_refused",
      "Kit.test_a_signed_record_between_the_chunks_in_the_robot_log_is_refused"]),
    ("customer log: the cap back to 4 records",
     "MAX_CUSTOMER_RECORDS = 1\n", "MAX_CUSTOMER_RECORDS = 4\n",
     ["Kit.test_a_signed_record_after_the_hand_over_in_the_customer_log_is_refused",
      "Kit.test_a_signed_record_before_the_hand_over_in_the_customer_log_is_refused"]),
    # The chunks' times: each comparison broken on its own.
    ("times: t0 after t1 allowed",
     "    if t0 > t1:\n", "    if False:\n",
     ["Kit.test_a_chunk_signed_with_t0_after_t1_is_refused"]),
    ("times: chunks allowed to overlap or run backwards",
     "    if prev is not None and t0 <= prev[1]:\n", "    if False:\n",
     ["Kit.test_chunks_whose_times_overlap_are_refused", "Kit.test_a_log_whose_time_runs_backwards_is_refused"]),
    ("times: the lines' times not compared with the chunk's",
     "        if not t0 <= t <= t1:\n", "        if False:\n",
     ["Kit.test_chunks_signed_an_hour_off_the_log_lines_times_are_refused"]),
    ("times: a chunk may end inside a line",
     '    if not part.endswith(b"\\n"):\n', "    if False:\n",
     ["Kit.test_a_chunk_that_ends_inside_a_line_is_refused"]),
    # Fixed in v0i: the edit used to leave the refusal before it in place, so it changed nothing and could not fail.
    ("times: a line with no time taken as time 0",
     '        if not m:\n            return f"chunk {i}: line {first + k} of job.log does not start with its time in ms"\n'
     "        t = int(m.group(1))\n", "        t = int(m.group(1)) if m else 0\n",
     ["Kit.test_a_chunk_holding_a_line_with_no_time_is_refused"]),
    ("times: the comparison dropped (time_problem never asked)",
     "        elif why := time_problem(log, i, off, n, int(m.group(4)), int(m.group(5)), prev):\n",
     "        elif False:\n",
     ["Kit.test_a_chunk_signed_with_t0_after_t1_is_refused",
      "Kit.test_chunks_signed_an_hour_off_the_log_lines_times_are_refused",
      "Kit.test_chunks_whose_times_overlap_are_refused"]),
    # A refusal names the file at fault.
    ("an envelope's signatures not judged by type",
     "        if not isinstance(sigs, list) or not all(isinstance(x, dict) for x in sigs):\n", "        if False:\n",
     ["Kit.test_an_envelope_whose_signatures_are_not_objects_is_refused_naming_the_envelope"]),
    ("chain.json values not judged by type",
     "        if not isinstance(c[k], str) or not CHAIN_VALUE.fullmatch(c[k]):\n", "        if False:\n",
     ["Kit.test_a_chain_json_whose_values_are_not_printable_strings_is_refused_naming_chain_json"]),
    ("chain.json read keeping the last value of a key named twice",
     '"chain.json")), object_pairs_hook=no_duplicate_keys)', '"chain.json")))',
     ["Kit.test_a_chain_json_naming_a_key_twice_is_refused"]),
    ("chain.json nested too deeply not caught as a bad binding",
     "    except (OSError, nb.Unreadable, ValueError, RecursionError):\n",
     "    except (OSError, nb.Unreadable, ValueError):\n",
     ["Kit.test_a_deeply_nested_chain_json_is_refused_naming_chain_json"]),
    ("a missing log folder not named",
     '    if not os.path.lexists(d):\n        raise Fail(f"{side}: the folder is missing")\n', "",
     ["Kit.test_a_missing_log_folder_is_named_as_missing"]),
    # Printing: each separator on its own.
    ("printing: the newline let through",
     'unicodedata.category(c)[0] == "C" else c for c in s)', 'c != "\\n" and unicodedata.category(c)[0] == "C" else c for c in s)',
     ["Kit.test_text_quoted_from_a_package_cannot_print_a_line_of_its_own"]),
    ("printing: U+2028 and U+2029 let through",
     'ESCAPED = ("Zl", "Zp")', "ESCAPED = ()",
     ["Kit.test_text_quoted_from_a_package_cannot_print_a_line_of_its_own"]),
    # Every signed field is read: each part of the record form broken on its own.
    ("record form: a field make does not write allowed",
     '        if extra:\n            return (f"{where}: carries the field', '        if False:\n            return (f"{where}: carries the field',
     ["Kit.test_a_record_carrying_a_field_make_does_not_write_is_refused"]),
    ("record form: the customer's records not judged",
     "            if shape:\n", "            if False:\n",
     ["Kit.test_a_customer_record_carrying_a_field_make_does_not_write_is_refused"]),
    ("record form: a reading field make does not write allowed",
     '        if extra:\n            return (f"{where}: its reading carries', '        if False:\n            return (f"{where}: its reading carries',
     ["Kit.test_a_reading_carrying_a_field_make_does_not_write_is_refused"]),
    ("record form: a missing field allowed",
     '        if missing:\n            return f"{where}: has no', '        if False:\n            return f"{where}: has no',
     ["Kit.test_a_record_missing_a_field_is_refused"]),
    ("record form: any source allowed",
     '        if reading["source"] != "stdin-json":\n', "        if False:\n",
     ["Kit.test_a_reading_from_another_source_is_refused"]),
    ("record form: any clock_utc allowed",
     '        if not isinstance(rec["clock_utc"], str) or not CLOCK_UTC.fullmatch(rec["clock_utc"]):\n', "        if False:\n",
     ["Kit.test_a_clock_utc_in_another_form_is_refused"]),
    ("a permit in a log allowed",
     "    if names:\n", "    if False:\n",
     ["Kit.test_a_permit_in_a_log_is_refused"]),
    ("an INVALID report headed 'What this shows'",
     '"What a VALID would show (this package is INVALID, so it shows none of it):" if problems else',
     '"What this shows:" if problems else',
     ["Kit.test_an_invalid_report_does_not_say_what_this_shows"]),
    # Retired in v0i: "times: lines split at CR too" (part.split(b"\\n") -> part.splitlines()) guarded a test that
    # held a CR inside a line VALID. job.log's text rule now refuses every CR before the times are read, so how
    # the time reader splits lines can no longer change a verdict and that control could not fail. The CR case is
    # held by "the check does not judge job.log's text" below.
    ("chain.json: a field besides its two allowed",
     "    if extra:\n        raise Fail(f\"{side}: chain.json holds the field", "    if False:\n        raise Fail(f\"{side}: chain.json holds the field",
     ["Kit.test_a_chain_json_with_a_field_besides_its_two_is_refused"]),
    ("log folder: an envelope with no record allowed",
     '        if m.group(2) and f"{m.group(1)}.json" not in recs:\n', "        if False:\n",
     ["Kit.test_a_signed_envelope_with_no_record_beside_it_is_refused"]),
    ("log folder: files that are not the notebook's allowed",
     "            permits = next(filter(None, [log_files_problem(pkg, x) for x in sides] +\n",
     "            permits = next(filter(None, [] +\n",
     ["Kit.test_a_file_in_a_log_folder_that_is_not_the_notebooks_is_refused",
      "Kit.test_a_signed_envelope_with_no_record_beside_it_is_refused"]),
    ("record form: v and seq of any type that equals the number",
     '        if bad_type:\n', "        if False:\n",
     ["Kit.test_a_record_whose_v_or_seq_is_not_a_whole_number_is_refused"]),
    # v0i: a VALID names what it was checked for and takes what the reader agreed.
    ("a VALID prints nothing it was checked for",
     "    lines += facts_lines(facts) if facts and not problems else []\n", "    lines += []\n",
     ["Kit.test_a_valid_report_names_the_job_the_log_its_root_the_chunks_and_both_keys",
      "Kit.test_two_jobs_signed_by_the_same_keys_give_reports_that_differ_on_what_they_name"]),
    ("--expect-job not compared",
     '            if expect_job is not None and expect_job != found["job"]:\n', "            if False:\n",
     ["Kit.test_expect_job_and_expect_log_sha256_turn_another_package_into_invalid_naming_the_mismatch"]),
    ("--expect-log-sha256 not compared",
     '            if expect_log_sha256 is not None and expect_log_sha256.lower() != found["log_sha256"]:\n',
     "            if False:\n",
     ["Kit.test_expect_job_and_expect_log_sha256_turn_another_package_into_invalid_naming_the_mismatch"]),
    ("a mistyped expectation not judged",
     "    bad_expect = expect_problem(expect_job, expect_log_sha256)\n", "    bad_expect = None\n",
     ["Kit.test_a_mistyped_expectation_is_refused_before_the_package_is_read"]),
    ("make prints neither the job nor job.log's SHA-256",
     [('                print(shown(f"  job: {JOB}; job.log SHA-256: {log_sha}"))\n', ""),
      ('            print(shown(f"made {pkg}: {n} chunks signed, hand-over signed by both sides, not anchored"))\n'
       '            print(shown(f"  job: {JOB}; job.log SHA-256: {log_sha}"))\n',
       '            print(shown(f"made {pkg}: {n} chunks signed, hand-over signed by both sides, not anchored"))\n')], None,
     ["Kit.test_make_prints_the_job_and_the_log_sha256_to_hand_over"]),
    # v0i: job.log is lines of text, at make and at check.
    ("the check does not judge job.log's text",
     "            too_long = log_text_problem(log) or long_line(log)", "            too_long = long_line(log)",
     ["Kit.test_the_check_refuses_a_signed_log_with_a_separator_inside_a_line_naming_it",
      "Kit.test_a_cr_inside_a_line_is_refused_naming_the_cr"]),
    ("make applies none of the check's rules to job.log",
     "        why = make_log_problem(log)  # before anything is signed\n", "        why = None\n",
     ["Kit.test_make_refuses_a_log_with_a_separator_or_control_character_inside_a_line_naming_it",
      "Kit.test_make_refuses_crlf_and_cr_only_logs_naming_the_cr",
      "Kit.test_make_refuses_a_log_that_is_not_utf8",
      "Kit.test_make_refuses_a_line_with_no_time_naming_it_never_with_a_traceback",
      "Kit.test_make_refuses_a_log_with_no_final_newline_or_running_backwards",
      "Kit.test_make_refuses_a_log_over_any_cap_the_check_applies"]),
    ("job.log text: control characters (CR, FS, NEL, ...) allowed, only separators and format characters refused",
     'LOG_REFUSED_CATEGORIES = ("Cc", "Cf", "Cs", "Zl", "Zp")', 'LOG_REFUSED_CATEGORIES = ("Cf", "Cs", "Zl", "Zp")',
     ["Kit.test_make_refuses_a_log_with_a_separator_or_control_character_inside_a_line_naming_it",
      "Kit.test_the_check_refuses_a_signed_log_with_a_separator_inside_a_line_naming_it"]),
    ("job.log text: line and paragraph separators allowed (U+2028, U+2029)",
     'LOG_REFUSED_CATEGORIES = ("Cc", "Cf", "Cs", "Zl", "Zp")', 'LOG_REFUSED_CATEGORIES = ("Cc", "Cf", "Cs")',
     ["Kit.test_make_refuses_a_log_with_a_separator_or_control_character_inside_a_line_naming_it",
      "Kit.test_the_check_refuses_a_signed_log_with_a_separator_inside_a_line_naming_it"]),
    ("job.log text: format characters allowed (byte-order mark, direction override)",
     'LOG_REFUSED_CATEGORIES = ("Cc", "Cf", "Cs", "Zl", "Zp")', 'LOG_REFUSED_CATEGORIES = ("Cc", "Cs", "Zl", "Zp")',
     ["Kit.test_make_refuses_a_log_with_a_separator_or_control_character_inside_a_line_naming_it"]),
    ("job.log text: not required to be UTF-8",
     '        text = log.decode("utf-8")\n', '        text = log.decode("utf-8", "replace")\n',
     ["Kit.test_make_refuses_a_log_that_is_not_utf8"]),
    # v0i: links inside the package; one changed byte in a file the check reads.
    ("no entry of the package judged for links",
     "            link_problem(pkg, os.path.join(top, name))\n", "            pass\n",
     ["Kit.test_a_symbolic_link_anywhere_in_the_package_is_refused", "Kit.test_a_file_with_a_second_name_is_refused"]),
    ("hard links not refused (symbolic links still are)",
     "    if stat.S_ISREG(st.st_mode) and st.st_nlink != 1:\n", "    if False:\n",
     ["Kit.test_a_file_with_a_second_name_is_refused"]),
    ("random.hex read leniently",
     "        if not RANDOM_HEX.fullmatch(text):\n", "        if False:\n",
     ["Kit.test_one_changed_byte_in_random_hex_chain_txt_chain_json_or_anchor_json_is_refused"]),
    ("chain.txt read leniently",
     '    if nb.read_file(os.path.join(pkg, side, "chain.txt"), nb.MAX_CHAIN_TXT) != want:\n', "    if False:\n",
     ["Kit.test_one_changed_byte_in_random_hex_chain_txt_chain_json_or_anchor_json_is_refused"]),
    ("chain.json's layout not compared",
     '    if nb.read_file(os.path.join(d, "chain.json")) != (json.dumps(c) + "\\n").encode():\n', "    if False:\n",
     ["Kit.test_one_changed_byte_in_random_hex_chain_txt_chain_json_or_anchor_json_is_refused"]),
    ("anchor.json's layout not compared",
     "    if raw != ANCHOR_BYTES:\n", "    if False:\n",
     ["Kit.test_one_changed_byte_in_random_hex_chain_txt_chain_json_or_anchor_json_is_refused"]),
    # A package signed by the operator only (make without --customer-key): each of its own rules broken alone.
    ("operator-only: a --customer-pin for it taken and ignored",
     "    if alone and customer_pin:\n", "    if False:\n",
     ["OperatorOnly.test_a_customer_pin_for_it_is_refused"]),
    ("operator-only: no --robot-pin taken",
     "    if missing:\n        raise Fail(f\"pins: no", "    if False:\n        raise Fail(f\"pins: no",
     ["OperatorOnly.test_no_robot_pin_is_refused"]),
    ("operator-only: a robot log holding a record besides the chunks taken",
     "        if other is None:\n", "        if True:\n",
     ["Kit.test_a_package_stripped_of_its_customer_side_is_refused"]),
    ("operator-only: job.log's one-job rule skipped",
     '                problems = [] if log_job else [f"job.log does not name one job from its start to its end: {why}"]\n',
     "                problems = []\n",
     ["OperatorOnly.test_its_log_naming_two_jobs_is_refused"]),
    ("operator-only: its VALID worded as a two-sided package's",
     'verdict = "INVALID" if problems else ALONE_VERDICT if alone else "VALID"', 'verdict = "INVALID" if problems else "VALID"',
     ["OperatorOnly.test_its_check_says_it_is_signed_by_the_operator_only"]),
    # Each refusal below had no test that reached it; each is broken on its own.
    ('pins: a file that is not a pin read as one',
     '        if not m:\n            raise Fail(f"pins: {flag} {p} is not a pin file',
     '        if False:\n            raise Fail(f"pins: {flag} {p} is not a pin file',
     ['Kit.test_a_pin_file_that_is_not_a_pin_is_refused']),
    ('package: a missing file not named as missing',
     '        if os.path.islink(p) or not os.path.isfile(p):\n            raise Fail(f"package: {\'/\'.join(path)} is missing',
     '        if False:\n            raise Fail(f"package: {\'/\'.join(path)} is missing',
     ['Kit.test_a_missing_job_log_is_refused_as_missing']),
    ('package: a file that cannot be opened not refused naming it',
     '        raise Fail(f"package: {\'/\'.join(path)}: {e.strerror}")',
     '        raise',
     ['Kit.test_a_job_log_the_check_cannot_open_is_refused_naming_it']),
    ('package: an entry that cannot be looked at skipped',
     '        raise Fail(f"package: {where} cannot be read, so the check cannot tell what it is; refused") from None',
     '        return',
     ['Kit.test_an_entry_the_check_can_list_but_not_look_at_is_refused']),
    ("log side: a file in a log folder's place not refused as not a folder",
     '    if os.path.islink(d) or not os.path.isdir(d):\n        raise Fail(f"{side}: is not a folder")',
     '    if False:\n        raise Fail(f"{side}: is not a folder")',
     ['Kit.test_a_log_side_that_is_a_file_is_refused_as_not_a_folder']),
    ("chain: the two logs' chains not compared",
     'if not alone and chain_of(pkg, "customer-log") != cenv:',
     'if not alone and chain_of(pkg, "customer-log") is None:',
     ['Kit.test_two_logs_bound_to_different_chains_are_refused']),
    ("chain: the notebook's read of chain.json not compared with the check's",
     '    if env != {"TET_CHAIN_ID": c["chain_id"], "TET_GENESIS_HASH": c["genesis_hash"]}:',
     '    if False:',
     ['Kit.test_a_chain_json_that_changes_while_it_is_read_is_refused']),
    ('permits: a permits entry that cannot be listed passed',
     '        return f"{side}/permits: cannot be listed; refused"',
     '        return None',
     ['Kit.test_a_permits_entry_that_is_not_a_folder_is_refused']),
    ('record form: a reading that is not an object allowed',
     '        if not isinstance(reading, dict):\n            return f"{where}: its reading is not an object"',
     '        if False:\n            return f"{where}: its reading is not an object"',
     ['Kit.test_a_reading_that_is_not_an_object_is_refused']),
    ('record form: a reading missing a field allowed',
     '        if missing:\n            return f"{where}: its reading has no',
     '        if False:\n            return f"{where}: its reading has no',
     ['Kit.test_a_reading_missing_a_field_is_refused']),
    ("record form: a reading's unit or value that is not text allowed",
     '        if not all(isinstance(reading[k], str) for k in ("unit", "value")):',
     '        if False:',
     ['Kit.test_a_reading_whose_value_is_not_text_is_refused']),
    ("robot log: a two-sided package's robot log with no hand-over allowed",
     '    if not handovers:\n        return "robot log: holds no hand-over record',
     '    if False:\n        return "robot log: holds no hand-over record',
     ['Kit.test_a_two_sided_package_whose_robot_log_holds_no_hand_over_is_refused']),
    ('chunks: a chunk record that is not a chunk line allowed',
     '        if not m:\n            problems.append(f"chunk record {seq}: not a chunk line")',
     '        if False:\n            problems.append(f"chunk record {seq}: not a chunk line")',
     ['Kit.test_a_signed_chunk_record_that_is_not_a_chunk_line_is_refused']),
    ("chunks: the chunks' numbering not compared",
     '        if i != len(lines):',
     '        if False:',
     ['Kit.test_a_chunk_signed_twice_is_refused_as_the_next_one_missing']),
    ("chunks: a chunk's start not compared with the end of the one before",
     '        if off != expect_off:\n            problems.append(f"chunk {i}: starts at byte',
     '        if False:\n            problems.append(f"chunk {i}: starts at byte',
     ['Kit.test_a_chunk_that_starts_after_the_byte_the_one_before_ends_is_refused']),
    ('chunks: a robot log with no chunk allowed',
     '    if not lines:\n        problems.append("chunks: the robot\'s log holds no signed chunk")',
     '    if False:\n        problems.append("chunks: the robot\'s log holds no signed chunk")',
     ['Kit.test_a_robot_log_holding_the_hand_over_and_no_chunk_is_refused']),
    ('make: an empty job.log allowed',
     '    if not log:\n        return "job.log: empty"',
     '    if False:\n        return "job.log: empty"',
     ['Kit.test_make_refuses_an_empty_job_log']),
    ("a job.log that names no job allowed by the check",
     '    if not mentions:\n        return None, "no line names a job start"',
     '    if False:\n        return None, "no line names a job start"',
     ['Kit.test_a_signed_log_that_names_no_job_is_refused_for_naming_none']),
    ("make signs a job.log that names no job",
     "    if not any(mentions_a_job(line) for line in log.split(b\"\\n\")):\n",
     "    if False:\n",
     ['Kit.test_make_refuses_a_log_that_names_no_job']),
    ("make: its chunker's refusal of a line with no time dropped (a crash instead)",
     '            raise Fail(f"job.log: line {no} does not start with its time in ms")\n',
     '            pass\n',
     ['Kit.test_make_with_its_log_rules_off_still_refuses_a_line_with_no_time_and_never_with_a_traceback']),
]


def run_tests(root, tests):
    r = subprocess.run([sys.executable, "-m", "unittest"] + [f"test_kit.{x}" for x in tests],
                       cwd=os.path.join(root, "prep", "demos", "operator-kit-v0"), capture_output=True, text=True,
                       env=tetcli_path.tool_env())
    return r.returncode, r.stderr


def scratch_copy(t):
    root = os.path.join(t, "repo")
    d = os.path.join(root, "prep", "demos", "operator-kit-v0")
    os.makedirs(d)
    for n in ("kit.py", "test_kit.py"):
        shutil.copy(os.path.join(HERE, n), d)
    shutil.copy(os.path.join(REPO, "prep", "demos", "tetcli_path.py"), os.path.dirname(d))
    os.symlink(os.path.join(REPO, "prep", "demos", "two-party-v0"), os.path.join(os.path.dirname(d), "two-party-v0"))
    os.symlink(os.path.join(REPO, "tools"), os.path.join(root, "tools"))
    return root


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    controls = CONTROLS
    if argv:
        if len(argv) != 2 or argv[0] != "--part":
            print(__doc__.split("\n\n")[1]); return 2
        k, n = (int(x) for x in argv[1].split("/"))
        controls = CONTROLS[k - 1::n]
    bad = 0
    with tempfile.TemporaryDirectory(prefix="operator-kit-controls-") as t:
        root = scratch_copy(t)
        all_tests = sorted({x for c in controls for x in c[3]})
        rc, err = run_tests(root, all_tests)
        if rc != 0:
            print("unbroken copy does not pass the controlled tests:\n" + err[-2000:])
            return 2
        path = os.path.join(root, "prep", "demos", "operator-kit-v0", "kit.py")
        with open(path) as f:
            clean = f.read()
        for name, old, new, tests in controls:
            edits = old if isinstance(old, list) else [(old, new)]  # a list: several edits, all made together
            broken = next(((o, clean.count(o)) for o, _ in edits if clean.count(o) != 1), None)
            if broken:
                print(f"CONTROL BROKEN  {name}: the text to change is found {broken[1]} times, not once")
                bad += 1
                continue
            changed = clean
            for o, n in edits:
                changed = changed.replace(o, n)
            with open(path, "w") as f:
                f.write(changed)
            # every listed test on its own: one of them failing does not count for the others
            still, errors = [], []
            for x in tests:
                rc, err = run_tests(root, [x])
                if rc == 0:
                    still.append(x)
                elif "ERROR:" in err or "FAIL:" not in err:
                    errors.append(x)  # raised, or never ran (the module failed to load): not its assertion failing
            verdict = ("fails as it must" if not still and not errors else
                       " ".join(([f"STILL PASSES {', '.join(still)}"] if still else []) +
                                ([f"ERRORS (not a failure of its assertion) {', '.join(errors)}"] if errors else [])))
            print(f"{verdict}  {name}  ({', '.join(tests)})")
            bad += 1 if still or errors else 0
        with open(path, "w") as f:
            f.write(clean)
    print(f"{len(controls) - bad} of {len(controls)} controls fail as they must")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
