#!/usr/bin/env bash
# Negative controls for test_console_v0.py. For each control, a scratch copy of the console, the shared
# request rule (prep/demos/local_server.py) and the tools it runs, with ONE check taken out: each
# listed exact line (pairs joined by " §§ ") is replaced, and each must be found exactly once. Then the
# tests named for that check run on the copy, and each must FAIL on its assertion. Exits 0 only if
# every control failed as it must, 1 if any passed or failed for another reason, 2 if tet-cli is missing.
#
#   TET_CLI=path/to/tet-cli bash prep/demos/console-v0/controls.sh
#
# Not covered: the records-folder containment test after the name and link checks (os.path.commonpath
# in Console.resolve). No folder name that passes those two checks can lead outside, so no input
# reaches it; it stays as a second line, and the two checks before it each have a control here.
# The same holds for bounded()'s "not a plain file" test on registry/: registry/ may hold only the two
# pins, and a pin that is not a plain file is refused before it (control pin-plain).
set -u
here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../../.." && pwd)"
export TET_CLI="${TET_CLI:-$repo/target/release/tet-cli}"
[ -x "$TET_CLI" ] || { echo "tet-cli not found: set TET_CLI"; exit 2; }
scratch="$(mktemp -d "${TMPDIR:-/tmp}/console-v0-controls.XXXXXX")"
# every console a test starts writes its pid here (test_console_v0.Console); the run stops, by pid, any that
# is still running at the end, says how many there were, and counts that as a failure
export CONSOLE_TEST_PIDS="$scratch/console.pids"
left_running() {
  [ -f "$CONSOLE_TEST_PIDS" ] || return 0
  while read -r p; do
    case "$(ps -o command= -p "$p" 2>/dev/null)" in *"$scratch"*console.py*) echo "$p";; esac
  done < "$CONSOLE_TEST_PIDS"
}
cleanup() { for p in $(left_running); do kill "$p" 2>/dev/null; done; rm -rf "$scratch"; }
trap cleanup EXIT
trap 'exit 130' INT TERM
export PYTHONDONTWRITEBYTECODE=1

bad=0
n=0
# name | file (relative to the copy's root) | exact line(s) | replacement(s) | tests that must fail
while IFS='|' read -r name file old new tests; do
  [ -z "$name" ] && continue
  n=$((n + 1))
  root="$scratch/$name"
  mkdir -p "$root/prep/demos/robot-sim" "$root/tools"
  cp -R "$here" "$root/prep/demos/console-v0"
  cp "$repo/prep/demos/local_server.py" "$repo/prep/demos/tetcli_path.py" "$root/prep/demos/"  # tetcli_path: encounter.py imports it
  cp -R "$repo/prep/demos/robot-sim/encounter" "$root/prep/demos/robot-sim/encounter"
  cp -R "$repo/tools/sign-in" "$repo/tools/machine-notebook" "$root/tools/"
  if ! python3 - "$root/$file" "$old" "$new" <<'PY'
import sys
p, olds, news = sys.argv[1], sys.argv[2].split(" §§ "), sys.argv[3].split(" §§ ")
if len(olds) != len(news):
    sys.exit("old and new lists differ in length")
lines = open(p).read().split("\n")
for old, new in zip(olds, news):
    hits = [i for i, ln in enumerate(lines) if ln == old]
    if len(hits) != 1:
        sys.exit(f"expected the line once, found it {len(hits)} times: {old.strip()}")
    lines[hits[0]] = new
open(p, "w").write("\n".join(lines))
PY
  then echo "control $name: could not apply"; bad=1; continue; fi
  for t in $tests; do
    out="$scratch/$name.${t//./_}.out"
    short="${t#*.}"
    if python3 "$root/prep/demos/console-v0/test_console_v0.py" "$t" >"$out" 2>&1; then
      echo "control $name: $t PASSED with the check removed (vacuous)"; bad=1
    elif grep -q "^FAIL: $short " "$out" && ! grep -q "^ERROR: " "$out"; then
      echo "control $name: $t FAILS as it must: $(grep -m1 '^AssertionError' "$out" | cut -c1-150)"
    else
      echo "control $name: $t failed, but not on its assertion:"; tail -5 "$out"; bad=1
    fi
  done
done <<'EOF'
loopback|prep/demos/local_server.py|def make_server(handler, port): §§     if host != LOOPBACK:|def make_server(handler, port, LOOPBACK="0.0.0.0"): §§     if False:|Requests.test_answers_on_loopback_and_not_on_the_network_address
host|prep/demos/local_server.py|    if len(hosts) != 1 or hosts[0] not in allowed:|    if False:|Requests.test_another_host_is_refused_for_its_host
token-post|prep/demos/console-v0/console.py|            if not self.token_ok(self.headers.get("X-Console-Token")):|            if False:|Requests.test_a_missing_or_wrong_token_is_refused_for_its_token
token-compare|prep/demos/console-v0/console.py|            return isinstance(given, str) and hmac.compare_digest(given.encode(), console.token.encode())|            return isinstance(given, str)|Requests.test_a_missing_or_wrong_token_is_refused_for_its_token Requests.test_the_bare_page_without_the_token_holds_neither_the_token_nor_the_page
size|prep/demos/console-v0/console.py|            if n < 0 or n > (LIVE_MAX_BODY if self.path == "/api/live/check" else MAX_BODY):|            if n < 0:|Requests.test_an_oversized_or_malformed_body_is_refused_for_its_size_or_body
body-type|prep/demos/console-v0/console.py|            if not isinstance(body, dict):|            if body is None:|Requests.test_an_oversized_or_malformed_body_is_refused_for_its_size_or_body
names|prep/demos/console-v0/console.py|            if not isinstance(n, str) or not NAME.fullmatch(n) or n in (".", "..") or n.startswith("."):|            if not isinstance(n, str):|Requests.test_a_folder_outside_the_records_folder_is_refused_for_its_path
links|prep/demos/console-v0/console.py|            if os.path.islink(p):|            if False:|Requests.test_a_folder_outside_the_records_folder_is_refused_for_its_path
list-shape|prep/demos/console-v0/console.py|        if not isinstance(names, list) or len(names) > MAX_DEPTH:|        if False:|Requests.test_a_folder_outside_the_records_folder_is_refused_for_its_path
mode|tools/sign-in/signin.py|        os.fchmod(fd, 0o600)|        os.fchmod(fd, 0o644)|Key.test_the_first_run_leaves_exactly_one_key_file_mode_0600
one-file|prep/demos/console-v0/console.py|            made = m.group(0)|            made = m.group(0); shutil.copyfile(self.key_path, os.path.join(self.work, "copy.txt"))|Key.test_the_first_run_leaves_exactly_one_key_file_mode_0600
no-replace|prep/demos/console-v0/console.py|            if os.path.lexists(self.key_path):|            if False:|Key.test_a_second_start_does_not_replace_the_key
lock|prep/demos/console-v0/console.py|        self.lock = threading.Lock()|        self.lock = type("NoLock", (), {"__enter__": lambda s: s, "__exit__": lambda s, *a: None})()|Key.test_two_requests_at_once_make_one_key
leak|prep/demos/console-v0/console.py|        return {"mode": "console", "key": self.key_view(k) if checked else None, "known": k is not None, "key_file_present": has_file,|        return {"mode": "console", "key": self.key_view(k) if checked else None, "known": k is not None, "key_file_present": open(self.key_path).read() if has_file else has_file,|Key.test_no_output_holds_the_phrase_over_every_route
earlier-result|prep/demos/console-v0/console.py|        res = parse_verify(rc, out)|        res = self.__dict__.setdefault("_last", parse_verify(rc, out))|Record.test_a_tampered_record_reads_invalid_with_the_tools_own_reason
handover-verdict|prep/demos/console-v0/console.py|    verdict = "VALID" if rc == 0 and any(ln.startswith("AGREE") for ln in rest) else "INVALID"|    verdict = "VALID"|Record.test_a_tampered_handover_reads_invalid
not-connected|prep/demos/console-v0/console.py|                return self.send_json(409, {"error": "not-connected"})|                return (open(os.path.join(console.work, "machine.json"), "w").close(), self.send_json(409, {"error": "not-connected"}))[1]|NotConnected.test_the_buttons_of_steps_not_connected_change_nothing
unreadable|prep/demos/console-v0/console.py|                return self.send_json(409, {"error": "unreadable", "detail": e.strerror or "cannot read that folder"})|                raise|Requests.test_an_unreadable_folder_is_refused_with_an_answer
list-cut|prep/demos/console-v0/console.py|        for n in sorted(os.listdir(p)):|        for n in sorted(os.listdir(p))[:MAX_LIST]:|Requests.test_the_folder_list_is_cut_after_filtering_and_says_so
length|prep/demos/console-v0/console.py|            if len(length) != 1 or not re.fullmatch(r"[0-9]{1,12}", length[0]) or self.headers.get("Transfer-Encoding"):|            if False:|Requests.test_an_oversized_or_malformed_body_is_refused_for_its_size_or_body
leftovers|prep/demos/console-v0/console.py|                if PRACTICE_TMP.fullmatch(n) and os.path.isdir(q) and not os.path.islink(q):|                if False:|Start.test_a_start_removes_only_what_a_killed_practice_step_left
leftovers-only|prep/demos/console-v0/console.py|            for n in os.listdir(self.temp): §§                 q = os.path.join(self.temp, n)|            for n in os.listdir(self.work): §§                 q = os.path.join(self.work, n)|Start.test_a_start_removes_only_what_a_killed_practice_step_left
surrogate|prep/demos/console-v0/console.py|                n.encode("utf-8")|                pass|Requests.test_a_folder_outside_the_records_folder_is_refused_for_its_path
day2-first-run|prep/demos/console-v0/console.py|        start = "existing" if has_file else ("lost" if k else "new")|        start, k, has_file = "new", None, False|DayTwo.test_a_second_start_opens_on_the_existing_key_and_never_remakes_it
day2-problem|prep/demos/console-v0/console.py|            return "link" §§         return "mode" if st.st_mode & 0o7177 else None|            return None §§         return None|DayTwo.test_a_moved_linked_or_wider_key_file_is_reported_and_left_as_it_is
receive-earlier-result|prep/demos/console-v0/console.py|        res = parse_encounter(rc, out)|        res = self.__dict__.setdefault("_last", parse_encounter(rc, out))|Receive.test_the_receivers_page_reads_invalid_with_the_tools_own_reason
receive-reason|prep/demos/console-v0/console.py|        ln.strip() for ln in rest if ln.startswith("  ") and not ENC_HEADER.fullmatch(ln.strip()) and ": agree: " not in ln]|        ln.strip() for ln in rest if ln.startswith("  ") and not ln.strip().endswith(" checked") and ": agree: " not in ln]|Receive.test_the_receivers_page_reads_invalid_with_the_tools_own_reason
receive-writes|prep/demos/console-v0/console.py|                      "/api/receive/check": lambda: console.check_received()}.get(self.path)|                      "/api/receive/check": lambda: console.check_received(), "/api/practice/record": lambda: open(os.path.join(console.records, "note.txt"), "w").close() or {}}.get(self.path)|Receive.test_the_receivers_page_answers_only_its_check_and_writes_nothing
records-in-temp|prep/demos/console-v0/console.py|        if os.path.commonpath([rt, tt]) in (rt, tt):|        if False:|StartRefusals.test_a_records_folder_in_or_around_the_temp_folder_is_refused_and_kept
port-taken|prep/demos/console-v0/console.py|    except OSError as e:|    except ZeroDivisionError as e:|StartRefusals.test_a_port_that_is_taken_is_named_in_one_line
key-unchecked|prep/demos/console-v0/console.py|        checked = k is not None and has_file and (k, self.key_identity()) == self.checked|        checked = k is not None and has_file|KeyFiles.test_a_swapped_key_file_is_not_shown_as_your_key
keyid-through|prep/demos/console-v0/console.py|            if os.path.lexists(idp): §§             excl = os.O_EXCL|            if False: §§             excl = os.O_TRUNC|KeyFiles.test_a_new_key_never_writes_through_an_old_id_file
keyid-bytes|prep/demos/console-v0/console.py|        except UnicodeDecodeError:|        except ZeroDivisionError:|KeyFiles.test_an_id_file_that_is_not_text_gets_an_answer
no-verdict|prep/demos/console-v0/console.py|        if rc not in (0, 1) or not out.startswith(("VALID\n", "INVALID\n")):|        if rc not in (0, 1):|ToolOutput.test_an_answer_without_its_verdict_line_is_a_tool_failure_even_with_lines_that_read_as_reasons
one-console|prep/demos/console-v0/console.py|            fcntl.flock(fd, LOCK_NOW)|            pass|ToolAnswers.test_a_second_console_on_the_same_folder_does_not_clean_up_while_the_first_runs
unfinished|prep/demos/console-v0/console.py|        if rc not in (0, 1) or not out.startswith(("VALID  ", "INVALID  ")) or not FINISHED.search(out):|        if rc not in (0, 1) or not out.startswith(("VALID  ", "INVALID  ")):|ToolAnswers.test_a_hand_over_check_that_does_not_finish_is_a_tool_failure
bounded|prep/demos/console-v0/console.py|        self.bounded(d, reg)|        pass|ToolAnswers.test_a_hand_over_folder_too_big_or_with_odd_registry_entries_is_refused_before_the_tool
hard-link|prep/demos/console-v0/console.py|        if st.st_nlink != 1:|        if False:|DayTwo.test_a_moved_linked_or_wider_key_file_is_reported_and_left_as_it_is
swapped-after|prep/demos/console-v0/console.py|        checked = k is not None and has_file and (k, self.key_identity()) == self.checked|        checked = k is not None and has_file and k == (self.checked or (None,))[0]|KeyFiles.test_a_key_file_swapped_after_the_sign_in_is_no_longer_shown
case-fold|prep/demos/console-v0/console.py|        fold = lambda q: unicodedata.normalize("NFD", os.path.realpath(q)).casefold()|        fold = os.path.realpath|StartRefusals.test_a_records_folder_in_or_around_the_temp_folder_is_refused_and_kept
record-bound|prep/demos/console-v0/console.py|        if n > MAX_RECORDS:|        if False:|Bounds.test_a_folder_of_too_many_records_is_refused_before_any_tool_runs RecordShapes.test_a_record_folder_over_the_bound_is_refused_by_the_running_console
name-control|prep/demos/console-v0/console.py|NAME = re.compile(r"[^/\\\x00-\x1f\x7f-\x9f\u2028\u2029]{1,128}")  # no separator, no control or line-breaking character|NAME = re.compile(r"[^/\\\x00]{1,128}")|ToolAnswers.test_a_name_with_a_control_character_is_refused_and_never_reaches_a_tool
handover-names|prep/demos/console-v0/console.py|        if not all(NAME.fullmatch(n) for n in names_here):|        if False:|ToolAnswers.test_a_name_with_a_control_character_is_refused_and_never_reaches_a_tool
receive-name|prep/demos/console-v0/console.py|                                  or not NAME.fullmatch(os.path.basename(os.path.realpath(a.receive)))):|                                  or False):|ToolAnswers.test_a_name_with_a_control_character_is_refused_and_never_reaches_a_tool
third-pin|prep/demos/console-v0/console.py|        if sorted(os.listdir(reg)) != sorted(os.path.basename(p) for p in pins):|        if False:|ToolAnswers.test_a_registry_with_a_pin_for_a_third_key_is_refused
log-end|prep/demos/console-v0/console.py|        res["does_not_show"].append(LOG_END)|        pass|ToolAnswers.test_a_valid_hand_over_still_says_the_newest_records_may_be_missing
receive-real|prep/demos/console-v0/console.py|            folder = os.path.realpath(receive)  # "x/link/.." is the folder the system opens, not "x"|            folder = os.path.abspath(receive)|Receive.test_the_receivers_page_checks_the_folder_the_system_opens
page-names-folder|prep/demos/console-v0/app.js| s4none:"There is no record folder here yet. Put the record folder your machine made, with its .pin file beside it, in {records}. Then press Look again.", look:"Look again",| s4none:"There is no record folder here yet. Put the record folder your machine made, with its .pin file beside it, Then press Look again.", look:"Look again",|FirstUse.test_a_fresh_folder_reaches_a_checked_record_and_hand_over_by_following_the_page
pin-plain|prep/demos/console-v0/console.py|        if not all(os.path.isfile(p) and not os.path.islink(p) for p in pins):|        if False:|ToolAnswers.test_a_hand_over_folder_too_big_or_with_odd_registry_entries_is_refused_before_the_tool
record-bound-handover|prep/demos/console-v0/console.py|        self.few_records([os.path.join(d, n) for n in logs])|        pass|Bounds.test_a_folder_of_too_many_records_is_refused_before_any_tool_runs
records-shape|prep/demos/console-v0/console.py|            if not stat.S_ISDIR(st.st_mode):|            if False:|RecordShapes.test_a_records_folder_that_is_not_a_plain_folder_is_refused_before_any_tool_runs
page-timeout|prep/demos/console-v0/app.js| s4f:{"no-pin":["This folder has no pin file next to it.","Choose another record"],"too-many-records":["This folder holds more records than the console checks at once.","Choose another record"],"path":["This folder's name cannot be checked here.","Choose another record"],"tool":["The check could not run.","Try again"],"unreadable":["This folder cannot be read.","Choose another folder"],"timeout":["The check took longer than five minutes and was stopped. A folder with fewer records checks faster.","Choose another record"],"not-record":["The records in this folder are not in a plain folder.","Choose another record"]},| s4f:{"no-pin":["This folder has no pin file next to it.","Choose another record"],"too-many-records":["This folder holds more records than the console checks at once.","Choose another record"],"path":["This folder's name cannot be checked here.","Choose another record"],"tool":["The check could not run.","Try again"],"unreadable":["This folder cannot be read.","Choose another folder"],"not-record":["The records in this folder are not in a plain folder.","Choose another record"]},|PageMessages.test_every_check_refusal_has_its_own_message_in_english_and_japanese
EOF
echo "controls: $n"
sleep 1
stray="$(left_running | wc -l | tr -d ' ')"
echo "consoles still running after the tests: $stray"
[ "$stray" = 0 ] || bad=1
exit $bad
