#!/usr/bin/env python3
"""Negative controls for own_log.py: break ONE check at a time in a scratch copy and require its tests to FAIL
by their own assertion (an ERROR is not a failure of what a test asserts, and counts against the run).

    TET_CLI=/path/to/tet-cli python3 prep/demos/operator-kit-v0/own_controls.py

Exit 0 only if the unbroken copy passes every listed test and every control makes each of its tests fail.

Known gaps (no control): notebook.py verify's own verdict is not broken alone, because verify gives its reasons
as lines and those lines alone already make the check refuse; a chunk record naming other offsets than the
ones the file's size gives is refused, with no test of its own.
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

FLIPS = ["OwnLog.test_text_log_is_read_as_text_and_a_changed_byte_is_refused",
         "OwnLog.test_csv_log_is_read_as_csv_and_a_changed_byte_is_refused",
         "OwnLog.test_json_lines_log_is_read_as_json_lines_and_a_changed_byte_is_refused",
         "OwnLog.test_px4_ulog_is_read_as_ulog_and_a_changed_byte_is_refused",
         "OwnLog.test_mcap_is_signed_as_bytes_not_read_and_a_changed_byte_is_refused",
         "OwnLog.test_a_cut_ulog_is_still_signed_as_bytes_not_refused",
         "OwnLog.test_a_changed_byte_in_a_later_chunk_names_that_chunk_only"]

# (name, old text, new text, tests that must fail)
CONTROLS = [
    ("chunk hash not compared",
     "        elif sha(buf[off:off + n]) != m.group(4):\n", "        elif False:\n", FLIPS),
    ("file record's shape not compared with the shape the check reads",
     '("v", "bytes", "sha256", "chunks", "chunk_bytes", "shape", "read")', '("v", "bytes", "sha256", "chunks", "chunk_bytes")',
     ["OwnLog.test_a_signed_shape_the_file_does_not_read_as_is_refused"]),
    ("file record's size not compared",
     '("v", "bytes", "sha256", "chunks", "chunk_bytes", "shape", "read")', '("v", "sha256", "chunks", "chunk_bytes", "shape", "read")',
     ["OwnLog.test_bytes_added_after_the_signed_ones_are_refused"]),
    ("file size bound not applied before reading",
     "    if st.st_size > MAX_BYTES:\n", "    if False:\n",
     ["OwnLog.test_a_file_over_the_bound_gets_one_sentence_and_nothing_is_signed"]),
    ("file bound one byte under the printed one",
     "MAX_BYTES = CHUNK_BYTES * MAX_CHUNKS  #", "MAX_BYTES = CHUNK_BYTES * MAX_CHUNKS - 1  #",
     ["OwnLog.test_a_file_at_the_bound_is_signed_in_the_most_chunks"]),
    ("record count bound not applied",
     "        if len(held) > MAX_CHUNKS + 1:", "        if False:",
     ["OwnLog.test_more_records_than_the_bound_are_refused_before_any_is_verified"]),
    ("a folder gets no sentence of its own",
     "    if stat.S_ISDIR(st.st_mode):\n", "    if False:\n",
     ["OwnLog.test_a_folder_such_as_a_ros2_bag_gets_one_sentence_naming_the_file_to_give"]),
    ("a missing name is filled in instead of asked for",
     "        v = given.get(what)\n", '        v = given.get(what) or "unnamed"\n',
     ["OwnLog.test_each_name_missing_without_a_terminal_is_one_sentence_naming_its_flag"]),
    ("a ULog that does not read is refused instead of signed as bytes",
     "        except (ulog.ULogError, ValueError, IndexError, UnicodeDecodeError):\n            return \"bytes\", NOT_READ\n",
     "        except (ulog.ULogError, ValueError, IndexError, UnicodeDecodeError):\n            raise Fail(\"unsupported format\")\n",
     ["OwnLog.test_a_cut_ulog_is_still_signed_as_bytes_not_refused"]),
    ("a binary file is refused instead of signed as bytes",
     "    except UnicodeDecodeError:\n        return \"bytes\", NOT_READ\n",
     "    except UnicodeDecodeError:\n        raise Fail(\"unsupported format\")\n",
     ["OwnLog.test_mcap_is_signed_as_bytes_not_read_and_a_changed_byte_is_refused"]),
    ("a refused check prints the names as checked",
     '"checked:" if verdict == "VALID" else "what the package claims (not checked, not agreed):"', '"checked:"',
     ["OwnLog.test_a_refused_check_prints_names_as_claims_not_as_checked"]),
    ("verify's reasons not carried into the problems",
     '    problems += [f"record {s}: {w}".replace(copy, os.path.join(pkg, "robot-log")) for s, ws in sorted(by_seq.items()) for w in ws]\n', "",
     ["OwnLog.test_another_robots_pin_is_refused_by_verify"]),
    ("the file record's claimed fields printed unescaped",
     '    v = {k: kit.shown(str(head[k])) for k in', '    v = {k: str(head[k]) for k in',
     ["OwnLog.test_a_signed_shape_holding_a_control_character_prints_escaped"]),
    ("a refused check still prints what a VALID shows",
     '        print_limits("Shows:" if verdict == "VALID" else None)', '        print_limits("Shows:")',
     ["OwnLog.test_a_refused_check_prints_names_as_claims_not_as_checked"]),
    ("the file record's field types not checked",
     " or canonical(head) != records[head_seq] or not typed(head):", " or canonical(head) != records[head_seq]:",
     ["OwnLog.test_a_signed_file_record_with_a_name_that_is_not_text_is_one_line_not_a_traceback",
      "OwnLog.test_a_signed_file_record_with_a_size_that_is_not_a_whole_number_is_refused"]),
    ("a record nested too deep for the JSON reader not caught",
     "    except (ValueError, RecursionError):\n        pass\n", "    except ValueError:\n        pass\n",
     ["OwnLog.test_a_signed_file_record_nested_too_deep_is_one_line_not_a_traceback"]),
]


def run_tests(root, tests):
    r = subprocess.run([sys.executable, "-m", "unittest"] + [f"test_own_log.{x}" for x in tests],
                       cwd=os.path.join(root, "prep", "demos", "operator-kit-v0"), capture_output=True, text=True,
                       env={**tetcli_path.tool_env(), "PYTHONDONTWRITEBYTECODE": "1"})
    return r.returncode, r.stderr


def scratch_copy(t):
    root = os.path.join(t, "repo")
    d = os.path.join(root, "prep", "demos", "operator-kit-v0")
    os.makedirs(d)
    for n in ("kit.py", "own_log.py", "test_own_log.py"):
        shutil.copy(os.path.join(HERE, n), d)
    shutil.copytree(os.path.join(HERE, "fixtures"), os.path.join(d, "fixtures"))
    demos = os.path.dirname(d)
    shutil.copy(os.path.join(REPO, "prep", "demos", "tetcli_path.py"), demos)
    for n in ("two-party-v0", "robot-sim"):
        os.symlink(os.path.join(REPO, "prep", "demos", n), os.path.join(demos, n))
    os.symlink(os.path.join(REPO, "tools"), os.path.join(root, "tools"))
    return root


def main():
    bad = 0
    with tempfile.TemporaryDirectory(prefix="own-log-controls-") as t:
        root = scratch_copy(t)
        rc, err = run_tests(root, sorted({x for c in CONTROLS for x in c[3]}))
        if rc != 0:
            print("unbroken copy does not pass the controlled tests:\n" + err[-2000:])
            return 2
        path = os.path.join(root, "prep", "demos", "operator-kit-v0", "own_log.py")
        with open(path) as f:
            clean = f.read()
        # two controls can change the file by the same number of bytes in the same second; a cached
        # bytecode file would then run the previous control's code, so none is kept
        shutil.rmtree(os.path.join(os.path.dirname(path), "__pycache__"), ignore_errors=True)
        for name, old, new, tests in CONTROLS:
            if clean.count(old) != 1:
                print(f"CONTROL BROKEN  {name}: the text to change is found {clean.count(old)} times, not once")
                bad += 1
                continue
            with open(path, "w") as f:
                f.write(clean.replace(old, new))
            still, errors = [], []
            for x in tests:
                rc, err = run_tests(root, [x])
                if rc == 0:
                    still.append(x)
                elif "ERROR:" in err or "FAIL:" not in err:
                    errors.append(x)
            verdict = ("fails as it must" if not still and not errors else
                       " ".join(([f"STILL PASSES {', '.join(still)}"] if still else []) +
                                ([f"ERRORS {', '.join(errors)}"] if errors else [])))
            print(f"{verdict}  {name}  ({', '.join(tests)})", flush=True)
            bad += 1 if still or errors else 0
        with open(path, "w") as f:
            f.write(clean)
    print(f"{len(CONTROLS) - bad} of {len(CONTROLS)} controls fail as they must")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
