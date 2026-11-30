#!/usr/bin/env bash
# Negative controls for the live check and the watcher. Each control breaks one thing in the code (or, for
# the half swaps, in the test's own tampering), runs the guard named for it, and must see it FAIL. The file
# is restored from git after each control. Run from a clean tree of the branch:
#
#   TET_CLI=path/to/tet-cli PLAYWRIGHT_DIR=path/to/node_modules/playwright bash prep/demos/console-v0/controls_live.sh
#
# Exit 0 only if every control made its guard fail and the tree is clean again.
set -u
cd "$(git rev-parse --show-toplevel)" || exit 2
[ -z "$(git status --porcelain -- prep/demos/console-v0 prep/demos/operator-kit-v0 prep/demos/two-party-v0/countersign)" ] || { echo "tree not clean"; exit 2; }
K=prep/demos/operator-kit-v0/watch.py
C=prep/demos/console-v0/console.py
J=prep/demos/console-v0/live.js
TW="python3 -I prep/demos/operator-kit-v0/test_watch.py"
JR=prep/demos/two-party-v0/countersign/jobrecord.py
TL="python3 -I prep/demos/console-v0/test_live.py"
TB="node prep/demos/console-v0/live_browser_check.mjs"
bad=0 n=0
control() {  # name file perl-expression test-command
  local name=$1 file=$2 expr=$3 cmd=$4
  n=$((n + 1))
  cp "$file" "$file.orig"
  perl -0pi -e "$expr" "$file"
  if cmp -s "$file" "$file.orig"; then
    echo "CONTROL DID NOT APPLY: $name"; bad=$((bad + 1))
  elif $cmd >"/tmp/controls_live.$$.log" 2>&1; then
    echo "PASSED WITH THE BUG (guard is vacuous): $name"; bad=$((bad + 1))
  elif grep -qE 'SyntaxError|IndentationError|NameError|ReferenceError' "/tmp/controls_live.$$.log" ||
       ! grep -qE '^(FAIL|ERROR)[: ]' "/tmp/controls_live.$$.log"; then
    # a control that only breaks the code's syntax, or names no failing check, proves nothing
    echo "CONTROL CRASHED, NO ASSERTION FAILED: $name"; sed -n '1,5p' "/tmp/controls_live.$$.log"; bad=$((bad + 1))
  else
    echo "fails as it must: $name ($(grep -cE '^(FAIL|ERROR)[: ]' "/tmp/controls_live.$$.log") failing; $(grep -m1 -E '^(FAIL|ERROR)[: ]' "/tmp/controls_live.$$.log"))"
  fi
  rm -f "$file.orig" "/tmp/controls_live.$$.log"
  git checkout -q -- "$file"
}
control "watcher: signs a log again (no once check)" $K 's/if self\.signed\(digest, name\):/if False:/' "$TW"
control "watcher: rule 1 off (no end line needed)" $K 's/return b\.endswith\(b"\\n"\) and END_LINE[^\n]*/return True/' "$TW"
control "watcher: rule 2 off (signs on first sight)" $K 's/if before != ident:/if False:/' "$TW"
control "watcher: scan bound off" $K 's/todo, rest = order\[:self\.max\], /todo, rest = order, /' "$TW"
control "watcher: truncation said silently" $K 's/if rest:\n\s+self\.out\([^\n]*\n/if rest:\n            pass\n/' "$TW"
control "watcher: bound not printed at start" $K 's/ \(effective bound \{self\.max\}\)//' "$TW"
control "server: a cached answer per file set" $C 's/(        scratch = tempfile\.mkdtemp\(prefix="live-check-"\))/        if sorted(files) in getattr(self, "seen_live", []): return self.live_cache\n$1/; s/(        return dict\(row, sides=live_sides\(row, row\.pop\("lines", \[\]\), label\)\))/        self.seen_live = getattr(self, "seen_live", []) + [sorted(files)]; self.live_cache = dict(row, sides=live_sides(row, row.get("lines", []), label))\n$1/' "$TL"
control "server: operator problems not shown on its side" $C 's/(\(who == "operator" and not p\.startswith\(\("contact: ", "log: "\)\)\)\]\n)/$1        if who == "operator": mine = []\n/' "$TL"
control "server: contact problems not shown on its side" $C 's/(\(who == "operator" and not p\.startswith\(\("contact: ", "log: "\)\)\)\]\n)/$1        if who == "contact": mine = [p for p in mine if "not countersigned" in p]\n/' "$TL"
control "test: the Ed25519 half swap does nothing" prep/demos/console-v0/test_live.py 's/mine\[part\]\["signatures"\]\[i\] = next\(s for s in other\[part\]\["signatures"\] if s\["keyid"\]\.startswith\(prefix\)\)/mine[part]["signatures"][i] = mine[part]["signatures"][i] if prefix == "tet-ed25519:" else next(s for s in other[part]["signatures"] if s["keyid"].startswith(prefix))/' "$TL"
control "test: the ML-DSA-44 half swap does nothing" prep/demos/console-v0/test_live.py 's/mine\[part\]\["signatures"\]\[i\] = next\(s for s in other\[part\]\["signatures"\] if s\["keyid"\]\.startswith\(prefix\)\)/mine[part]["signatures"][i] = mine[part]["signatures"][i] if prefix == "tet-mldsa44:" else next(s for s in other[part]["signatures"] if s["keyid"].startswith(prefix))/' "$TL"
control "watcher: opens through a link (no O_NOFOLLOW, no re-check)" $K 's/ \| os\.O_NOFOLLOW \| os\.O_NONBLOCK, dir_fd/ | os.O_NONBLOCK, dir_fd/; s/if not stat\.S_ISREG\(fst\.st_mode\)[^\n]*:/if False:/' "$TW"
control "watcher: no re-check of what was opened" $K 's/if not stat\.S_ISREG\(fst\.st_mode\)[^\n]*:/if False:/' "$TW"
control "server: an unprefixed operator reason kept off its side" $C 's/ or\n\s+\(who == "operator" and not p\.startswith\(\("contact: ", "log: "\)\)\)\]/]/' "$TL"
control "server: the pinned label not named on a valid row" $C 's/\(\[f"countersigned by the key pinned for \{label\} \(\{pin_short\(\(m\.group\(1\), .{2}\)\)\}\)"\] if who == "contact" else \[\]\)/[]/' "$TL"
control "server: the pin is not passed to the checker" $C 's/row = self\.check_job\(\["record"\], d, keep_lines=True, extra=extra\)/row = self.check_job(["record"], d, keep_lines=True)/' "$TL"
control "server: an earlier answer for the same files reused whatever the pin" $C 's/(        scratch = tempfile\.mkdtemp\(prefix="live-check-"\))/        if sorted(files) in getattr(self, "seen_live", []): return self.live_cache\n$1/; s/(        return dict\(row, sides=live_sides\(row, row\.pop\("lines", \[\]\), label\)\))/        self.seen_live = getattr(self, "seen_live", []) + [sorted(files)]; self.live_cache = dict(row, sides=live_sides(row, row.get("lines", []), label))\n$1/' "$TL LiveCheck.test_a_correct_countersign_by_another_key_is_refused_by_the_pin_alone"
control "server: a row with no pin keeps the VALID state" $C 's/        elif row\["state"\] == "countersigned":\n            row\["state"\] = "unpinned"\n//' "$TL LiveCheck.test_without_a_pin_no_row_is_valid_and_the_words_say_why"
control "server: the contact side is VALID with no pin" $C 's/if ok is not None and who == "contact" and label is None:/if False:/' "$TL LiveCheck.test_without_a_pin_no_row_is_valid_and_the_words_say_why"
control "server: a changed pin file is picked up silently" $C 's/if read_pin\(path\) != pin:/pin = read_pin(path) or pin\n            if False:/' "$TL LiveCheck.test_a_pin_file_changed_after_start_is_refused_not_used"
control "watcher: no check that the folder is still the one opened" $K 's/if now is None or \(now\.st_dev, now\.st_ino\) != \(held\.st_dev, held\.st_ino\):/if False:/; s/except FileNotFoundError:\n            now = held = None/except FileNotFoundError:\n            raise/' "$TW"
control "watcher: the folder read by its path, not by the handle opened at start" $K 's/if now is None or \(now\.st_dev, now\.st_ino\) != \(held\.st_dev, held\.st_ino\):/if False:/; s/os\.scandir\(self\.dir\)/os.scandir(self.folder)/; s/os\.lstat\(name, dir_fd=self\.dir\)/os.lstat(os.path.join(self.folder, name))/; s/os\.open\(name, (os\.O_RDONLY[^,]*), dir_fd=self\.dir\)/os.open(os.path.join(self.folder, name), $1)/' "$TW Watch.test_the_watched_folder_replaced_by_a_link_is_not_read"
control "watcher: a file system error ends the watcher" $K 's/        try:\n            return self\.scan\(\)\n        except OSError as e:\n[^\n]*\n            return 0\n/        return self.scan()\n/' "$TW"
control "watcher: a signing timeout ends the watcher" $K 's/            except subprocess\.TimeoutExpired:[^\n]*\n[^\n]*\n                return 0\n//' "$TW Watch.test_a_signing_tool_that_times_out_ends_with_a_line_and_the_log_is_signed_later"
control "watcher: a really slow tet-cli ends the watcher" $K 's/            except subprocess\.TimeoutExpired:[^\n]*\n[^\n]*\n                return 0\n//' "$TW Watch.test_a_really_slow_tet_cli_is_stopped_with_a_line_and_the_log_is_signed_later"
control "jobrecord: the page builder has no timeout" $JR 's/,\n\s*timeout=BUILD_TIMEOUT\)/)/' "$TW Watch.test_a_page_builder_that_hangs_is_stopped_with_a_line_and_the_log_is_signed_later"
control "watcher: the outbox not checked against the one opened at start" $K 's/if \(now\.st_dev, now\.st_ino\) != \(held\.st_dev, held\.st_ino\):\n(\s*self\.out\(f"pass: \{self\.outbox\})/if False:\n$1/' "$TW Watch.test_an_outbox_moved_away_and_replaced_signs_nothing_and_says_so"
MOVE_ASIDE='s/(        self\.open_list\(out\)\n)/$1        for n in os.listdir(self.obox):\n            if n.startswith(PART): os.rename(n, "stopped-" + n, src_dir_fd=self.obox, dst_dir_fd=self.obox)\n/'
control "watcher: a working-name entry left by a stop is moved aside at start" $K "$MOVE_ASIDE" "$TW Watch.test_a_stop_while_signing_is_named_at_the_next_start_and_the_log_is_signed_exactly_once"
control "watcher: a working-name entry planted before start is moved aside" $K "$MOVE_ASIDE" "$TW Watch.test_a_working_name_entry_planted_before_start_is_named_and_never_touched"
control "watcher: after a stop the log is signed twice (no once check)" $K 's/if self\.signed\(digest, name\):/if False:/' "$TW Watch.test_a_stop_while_signing_is_named_at_the_next_start_and_the_log_is_signed_exactly_once"
control "watcher: an entry that is not a whole record stops a log silently" $K 's/(                if not n\.startswith\(PART\) and not self\.whole\(n\):\n)[^\n]*\n[^\n]*\n/$1                    pass\n/' "$TW Watch.test_an_entry_named_by_the_digest_that_is_not_a_whole_record_is_named_on_a_line"
control "server: names that differ only in capitals are not caught" $C 's/            if fold_name\(n\) in seen:/            if False:/' "$TL LiveCheck.test_two_names_that_differ_only_in_capitals_get_a_plain_sentence"
control "watcher: a second watcher may share the outbox" $K 's/            fcntl\.flock\(self\.obox, fcntl\.LOCK_EX \| fcntl\.LOCK_NB\)/            pass/' "$TW Watch.test_a_second_watcher_on_the_same_outbox_is_refused_at_start"
control "watcher: a name not taken is skipped with no line" $K 's/                self\.tell_once\(n, "a log name/                (lambda *a: None)(n, "a log name/' "$TW Watch.test_a_log_under_a_name_not_taken_or_a_link_gets_one_line_each"
control "watcher: a link is skipped with no line" $K 's/            self\.tell_once\(name, "is a link/            (lambda *a: None)(name, "is a link/' "$TW Watch.test_a_log_under_a_name_not_taken_or_a_link_gets_one_line_each"
control "watcher: the line for a skipped name is given every pass" $K 's/        if name not in self\.told:/        if True:/' "$TW Watch.test_a_log_under_a_name_not_taken_or_a_link_gets_one_line_each"
control "watcher: a working-name entry is not named" $K 's/self\.tell_once\(n, "has the name of a record being made/(lambda *a: None)(n, "has the name/' "$TW Watch.test_a_half_made_folder_with_a_name_too_long_to_move_is_named_and_the_watcher_starts"
control "watcher: a working-name entry planted during a pass is not named" $K 's/self\.tell_once\(n, "has the name of a record being made/(lambda *a: None)(n, "has the name/' "$TW Watch.test_working_name_entries_planted_during_a_pass_are_named_and_never_touched"
control "watcher: a log's working name in the outbox is not looked for" $K 's/n\.startswith\(\(digest \+ "-", PART \+ digest \+ "-"\)\)/n.startswith(digest + "-")/' "$TW Watch.test_working_name_entries_planted_during_a_pass_are_named_and_never_touched"
control "watcher: a log's working name planted before start is not looked for" $K 's/n\.startswith\(\(digest \+ "-", PART \+ digest \+ "-"\)\)/n.startswith(digest + "-")/' "$TW Watch.test_a_working_name_entry_planted_before_start_is_named_and_never_touched"
control "watcher: a record's name planted during signing is renamed over" $K 's/move_no_replace\(s\.fd, "r", self\.obox, final\)/os.rename("r", final, src_dir_fd=s.fd, dst_dir_fd=self.obox)/' "$TW Watch.test_an_entry_planted_under_the_records_name_during_signing_is_not_replaced"
control "watcher: a record's name planted just before the move is renamed over" $K 's/move_no_replace\(s\.fd, "r", self\.obox, final\)/os.rename("r", final, src_dir_fd=s.fd, dst_dir_fd=self.obox)/' "$TW Watch.test_an_entry_planted_under_the_records_name_just_before_the_move_is_not_replaced"
control "watcher: the record is written by its path, not through the private folder's handle (before signing)" $K 's/fd = os\.open\(f, (os\.O_WRONLY[^,]*), 0o644, dir_fd=s\.rec\)/fd = os.open(os.path.join(self.outbox, s.name, "r", f), $1, 0o644)/' "$TW Watch.test_the_private_folder_swapped_for_a_link_before_signing_gets_nothing_written_through_the_link"
control "watcher: the record is written by its path, not through the private folder's handle (during signing)" $K 's/fd = os\.open\(f, (os\.O_WRONLY[^,]*), 0o644, dir_fd=s\.rec\)/fd = os.open(os.path.join(self.outbox, s.name, "r", f), $1, 0o644)/' "$TW Watch.test_the_private_folder_swapped_during_signing_and_a_file_planted_where_the_tools_write_stay_out"
control "watcher: everything the tools left is copied into the record" $K 's/for f in sorted\(jr\.OWN_FILES\) \+ \[name\]\}/for f in os.listdir(src)}/' "$TW Watch.test_the_private_folder_swapped_during_signing_and_a_file_planted_where_the_tools_write_stay_out"
control "watcher: the private folder is cleared by its name, not checked against the handle" $K 's/                if \(now\.st_dev, now\.st_ino\) != \(held\.st_dev, held\.st_ino\):\n\s*raise OSError\(0, "its name in the outbox[^\n]*\n//; s/os\.rmdir\(s\.name, dir_fd=self\.obox\)/shutil.rmtree(os.path.join(self.outbox, s.name))/' "$TW Watch.test_a_failure_after_the_private_folder_was_swapped_removes_nothing_of_a_persons"
control "watcher: the record inside the private folder is not checked before the move" $K 's/if \(now\.st_dev, now\.st_ino\) != \(held\.st_dev, held\.st_ino\):\n(\s*)raise OSError\(0, "the record was replaced/if False:\n$1raise OSError(0, "the record was replaced/' "$TW Watch.test_the_record_swapped_inside_its_private_folder_before_the_move_is_not_moved"
control "watcher: a folder swapped in before it is opened is used as the private folder" $K 's/ or stat\.S_IMODE\(st\.st_mode\) != 0o700 or os\.listdir\(fd\):/ and False:/' "$TW Watch.test_a_folder_swapped_in_between_making_and_opening_the_private_folder_is_let_go_untouched"
control "watcher: a folder of another mode swapped in before it is opened is used (mode check alone off)" $K 's/ or stat\.S_IMODE\(st\.st_mode\) != 0o700//' "$TW Watch.test_a_folder_swapped_in_between_making_and_opening_the_private_folder_is_let_go_untouched"
control "watcher: a non-empty folder swapped in before it is opened is used (emptiness check alone off)" $K 's/ or os\.listdir\(fd\):/:/' "$TW Watch.test_a_non_empty_0700_folder_swapped_in_before_the_private_folder_is_opened_is_let_go_untouched"
# The known-limit test pins the README's "Not defended" line; these two show each of its assertions can fail.
control "watcher: known limit pin: every private folder refused (the signed count)" $K 's/ or os\.listdir\(fd\):/ or not os.listdir(fd) or os.listdir(fd):/' "$TW Watch.test_known_limit_an_empty_0700_folder_of_the_same_user_swapped_in_before_open_is_used"
control "watcher: known limit pin: the private folder not removed after the move" $K 's/os\.rmdir\(s\.name, dir_fd=self\.obox\)/None/' "$TW Watch.test_known_limit_an_empty_0700_folder_of_the_same_user_swapped_in_before_open_is_used"
control "watcher: what was signed is not read back through the handle" $K 's/why = \("holds other files or bytes than the ones written" if got != wrote else/why = (None if True else/' "$TW Watch.test_a_record_changed_in_its_private_folder_after_it_was_written_is_not_moved"
control "watcher: an outbox entry matching a listed record but for its separator is not named" $K 's/elif n not in mine:/elif (n[:64], n[65:]) not in self.listed:/' "$TW Watch.test_an_entry_that_differs_from_a_listed_record_only_in_its_separator_is_named"
control "watcher: a whole record not on its list counts as done, with no line (planted)" $K 's/                else:\n                    self\.out\(f"not signed: \{name\}: the outbox holds \{n!r\}, which this watcher did not make[^\n]*\n[^\n]*\n//' "$TW Watch.test_a_planted_folder_with_a_valid_looking_name_and_every_file_is_not_counted_as_signed"
control "watcher: a whole record not on its list counts as done, with no line (real copy)" $K 's/                else:\n                    self\.out\(f"not signed: \{name\}: the outbox holds \{n!r\}, which this watcher did not make[^\n]*\n[^\n]*\n//' "$TW Watch.test_a_real_record_copied_in_under_its_own_name_is_not_counted_as_signed"
control "watcher: an outbox entry not on the list is not named" $K 's/elif n not in mine:/elif not self.whole(n):/' "$TW Watch.test_a_planted_folder_with_a_valid_looking_name_and_every_file_is_not_counted_as_signed"
control "watcher: the list is not compared each pass" $K 's/            if now != self\.held:\n/            if False:\n/' "$TW Watch.test_the_list_changed_by_one_byte_is_said_and_signing_stops_until_a_person_looks"
control "watcher: the list's signature is not checked at start" $K 's/jr\.envelope_problem\(payload, b, LIST_TYPE, jr\.tp\.pin_of\(self\.notebook\),\n\s+jr\.tp\.notebook_chain\(self\.notebook\), "the list"\) or //' "$TW Watch.test_the_list_changed_by_one_byte_is_said_and_signing_stops_until_a_person_looks"
control "watcher: signing goes on after the list changed" $K 's/        if self\.halt is not None:\n            return 0\n//' "$TW Watch.test_the_list_changed_by_one_byte_is_said_and_signing_stops_until_a_person_looks"
control "watcher: the list is not the once memory" $K 's/        if any\(d == digest for d, _ in self\.listed\):\n            return True\n//' "$TW Watch.test_a_log_on_the_list_is_not_signed_again_after_its_record_is_moved_out"
control "watcher: the list read before its signature, no recursion caught" $K 's/            why = jr\.envelope_problem\(payload, b, LIST_TYPE, jr\.tp\.pin_of\(self\.notebook\),\n\s+jr\.tp\.notebook_chain\(self\.notebook\), "the list"\) or list_problem\(payload, self\.where\)/            why = list_problem(payload, self.where) or jr.envelope_problem(payload, b, LIST_TYPE, jr.tp.pin_of(self.notebook), jr.tp.notebook_chain(self.notebook), "the list")/; s/, TypeError, RecursionError\) as e:/, TypeError) as e:/' "$TW Watch.test_a_list_nested_too_deep_is_refused_at_start_not_a_crash"
control "watcher: a pass goes on signing after the bound stopped it" $K 's/            if self\.halt is not None:  # stopped during this pass[^\n]*\n                break\n//' "$TW Watch.test_signing_stops_inside_the_pass_that_reaches_the_bound"
control "watcher: an outbox name that is not text printed raw" $K 's/self\.out\(f"not signed: \{name!r\}: \{why\}"\)/self.out(f"not signed: {name}: {why}")/' "$TW Watch.test_an_outbox_name_that_is_not_text_is_printed_escaped_where_the_disk_refuses_such_names"
control "watcher: a list not written is not tried again once the bound stops signing" $K 's/        if self\.dirty and self\.halt != CHANGED:[^\n]*\n            self\.dirty = not self\.write_list\(\)\n        if self\.halt is not None:\n            return 0\n/        if self.halt is not None:\n            return 0\n        if self.dirty:\n            self.dirty = not self.write_list()\n/' "$TW Watch.test_a_list_not_written_when_the_bound_stops_signing_is_written_on_the_next_pass"
control "watcher: a restart at the bound signs again" $K 's/        if len\(self\.listed\) >= MAX_RECORDS:  # a restart[^\n]*\n[^\n]*\n//' "$TW Watch.test_a_list_not_written_when_the_bound_stops_signing_is_written_on_the_next_pass"
control "watcher: hard links not refused" $K 's/if st\.st_nlink != 1:/if False:/; s/ or fst\.st_nlink != 1//' "$TW"
control "watcher: the default bound is not the one the README names" $K 's/^DEFAULT_MAX = 50$/DEFAULT_MAX = 51/m' "$TW Watch.test_the_bounds_the_readme_names_are_the_ones_used"
if [ -n "${PLAYWRIGHT_DIR:-}" ]; then
  control "page: a folder is checked once, never again when it changes" $J 's/if \(r\.checked !== read\.fp\) await check/if (r.checked === null) await check/' "$TB"
  control "page: an answer for older bytes is shown" $J 's/  r\.checked = read\.fp;\n/  r.checked = read.fp; r.fp = read.fp;\n/; s/if \(r\.fp !== read\.fp\) return;[^\n]*\n//; s/if \(r\.checked !== read\.fp\) await check\(name, r, read\);/if (r.checked !== read.fp) await check(name, r, r.checked ? r.last : (r.last = read));/' "$TB"
  control "page: the chosen site is not sent" $J 's/, label: \$\("site"\)\.value \|\| null//' "$TB"
  control "page: choosing another site does not check again" $J 's/\$\("site"\)\.addEventListener\("change", \(\) => \{ if \(inbox\) watch\(inbox\); \}\);//' "$TB"
  control "page: the end-to-end row ignores the server's state" $J 's/cell\(r\.tr, 1, STATE\[ans\.state\] \|\| "cannot be read", "state-" \+ ans\.state\);/cell(r.tr, 1, "VALID", "state-countersigned");/' "$TB"
  control "page: a side's halves are called VALID on a row that is not countersigned" $J 's/\(row === "countersigned" \? "VALID: " : "signature holds: "\)/"VALID: "/' "$TB"
else
  echo "PLAYWRIGHT_DIR not set: the six page controls did not run"; bad=$((bad + 1))
fi
[ -z "$(git status --porcelain -- prep/demos/console-v0 prep/demos/operator-kit-v0 prep/demos/two-party-v0/countersign)" ] || { echo "tree not clean after the controls"; bad=$((bad + 1)); }
echo "$n controls, $bad wrong"
[ "$bad" -eq 0 ]
