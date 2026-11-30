#!/usr/bin/env bash
# Negative controls for test_console_v1.py (the job records: list, filing, key sheet). For each control, a
# scratch copy of the console, the shared request rule, the record checker (prep/demos/two-party-v0) and
# the tools, with ONE check taken out: each listed exact line (pairs joined by " §§ ") is replaced, and
# each must be found exactly once. Then the tests named for that check run on the copy, and each must
# FAIL on its assertion. Exits 0 only if every control failed as it must, 1 if any passed or failed for
# another reason, 2 if tet-cli is missing.
#
#   TET_CLI=path/to/tet-cli bash prep/demos/console-v0/controls_v1.sh
#
# Not covered: a filed folder whose files change between the check and the rename or the second hash, or
# a folder made at the destination in between (a program running as this user); the case fold of "filed"
# (on a volume that ignores case the record-folder check refuses first, and on one that does not, a
# folder named Filed is a different folder); the checker's own checks (controls_countersign.py judges them).
set -u
here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../../.." && pwd)"
export TET_CLI="${TET_CLI:-$repo/target/release/tet-cli}"
[ -x "$TET_CLI" ] || { echo "tet-cli not found: set TET_CLI"; exit 2; }
scratch="$(mktemp -d "${TMPDIR:-/tmp}/console-v1-controls.XXXXXX")"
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
  cp -R "$repo/prep/demos/two-party-v0" "$root/prep/demos/two-party-v0"  # jobrecord.py check, the countersign code
  mkdir -p "$root/tet-agent-sdk/vendor" "$root/tet-core/src"  # what the countersign page is built from
  cp "$repo/tet-agent-sdk/vendor/tet_pqc_wasm.js" "$repo/tet-agent-sdk/vendor/tet_pqc_wasm_bg.wasm" "$root/tet-agent-sdk/vendor/"
  cp "$repo/tet-core/src/wallet_client_bundled.js" "$root/tet-core/src/"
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
    if python3 "$root/prep/demos/console-v0/test_console_v1.py" "$t" >"$out" 2>&1; then
      echo "control $name: $t PASSED with the check removed (vacuous)"; bad=1
    elif grep -q "^FAIL: $short " "$out" && ! grep -q "^ERROR: " "$out"; then
      echo "control $name: $t FAILS as it must: $(grep -m1 '^AssertionError' "$out" | cut -c1-150)"
    else
      echo "control $name: $t failed, but not on its assertion:"; tail -5 "$out"; bad=1
    fi
  done
done <<'CONTROLS'
pin-operator|prep/demos/console-v0/console.py|            pins = self.receive_pins if self.receive is not None else ["--pin-operator", self.notebook[0], "--chain", self.notebook[1]]|            pins = self.receive_pins if self.receive is not None else ["--chain", self.notebook[1]]|JobRecords.test_a_record_signed_by_another_firms_key_is_refused_for_its_operator JobRecords.test_filing_moves_only_countersigned_records_and_keeps_every_byte
ours-exact|prep/demos/console-v0/console.py|    if rc == 1 and problems == [NOT_COUNTERSIGNED] and operator_ok:|    if rc == 1 and NOT_COUNTERSIGNED in problems and operator_ok:|JobRecords.test_not_countersigned_with_a_changed_log_is_refused_not_waiting
countersigned-exact|prep/demos/console-v0/console.py|    if rc == 0 and not problems and lines[verdict] == "VERDICT: both keys signed this record (the operator's and the contact's)" and contact:|    if contact:|JobRecords.test_each_state_is_the_checkers_own JobRecords.test_filing_moves_only_countersigned_records_and_keeps_every_byte
not-checked|prep/demos/console-v0/console.py|        return {"state": "unreadable", "reasons": [lines[0][len("NOT CHECKED: "):]], "summary": None}|        return {"state": "refused", "reasons": [lines[0][len("NOT CHECKED: "):]], "summary": None}|JobRecords.test_each_state_is_the_checkers_own
no-verdict|prep/demos/console-v0/console.py|        return {"state": "unreadable", "reasons": [(err.strip().splitlines() or ["the check gave no verdict"])[-1][:300]],|        return {"state": "refused", "reasons": [(err.strip().splitlines() or ["the check gave no verdict"])[-1][:300]],|JobRecords.test_a_check_that_cannot_run_is_cannot_be_read
waiting-count|prep/demos/console-v0/console.py|        waiting = [r for r in rows if r["state"] == "ours-only"]|        waiting = [r for r in rows if r["state"] != "countersigned"]|JobRecords.test_not_countersigned_with_a_changed_log_is_refused_not_waiting
oldest-first|prep/demos/console-v0/console.py|        found.sort(key=lambda f: (when(f), f[0]))|        found.sort(key=lambda f: f[0])|JobRecords.test_the_list_is_oldest_first_and_counts_the_records_waiting JobRecords.test_the_list_names_its_bound_and_keeps_the_oldest
bound|prep/demos/console-v0/console.py|        rows = [self.check_job(n, p) for n, p in found[:MAX_JOBS]]|        rows = [self.check_job(n, p) for n, p in found]|JobRecords.test_the_list_names_its_bound_and_keeps_the_oldest
recheck|prep/demos/console-v0/console.py|        rows = [self.check_job(n, p) for n, p in found[:MAX_JOBS]] §§                 row = self.check_job(names, path)|        rows = [self.check_job(n, p) for n, p in found[:MAX_JOBS]]; self.listed = {tuple(r["path"]): r for r in rows} §§                 row = getattr(self, "listed", {}).get(tuple(names)) or self.check_job(names, path)|JobRecords.test_filing_checks_each_record_again_and_leaves_one_changed_since_the_list
no-replace|prep/demos/console-v0/console.py|                    if why is None and os.path.lexists(dest):|                    if False:|JobRecords.test_filing_never_replaces_a_folder_already_filed
bytes|prep/demos/console-v0/console.py|                        os.rename(path, dest)|                        os.rename(path, dest); open(os.path.join(dest, "job.log"), "ab").write(b"x")|JobRecords.test_filing_moves_only_countersigned_records_and_keeps_every_byte
bytes-claim|prep/demos/console-v0/console.py|                        os.rename(path, dest) §§                     after = tree_sha256(dest)|                        os.rename(path, dest); open(os.path.join(dest, "job.log"), "ab").write(b"x") §§                     after = before|JobRecords.test_filing_moves_only_countersigned_records_and_keeps_every_byte
month|prep/demos/console-v0/console.py|                    month = time.strftime("%Y-%m", time.localtime(os.lstat(os.path.join(path, cs[0])).st_mtime))|                    month = time.strftime("%Y-%m", time.localtime(os.lstat(os.path.join(path, "record.bin")).st_mtime))|JobRecords.test_filing_moves_only_countersigned_records_and_keeps_every_byte
sheet-date|prep/demos/console-v0/console.py|        made = time.strftime("%Y-%m-%d")|        made = "2000-01-01"|JobRecords.test_the_key_sheet_holds_the_pin_lines_the_date_and_the_sentence_and_no_words
sheet-words|prep/demos/console-v0/console.py|                f"<p class=sheet-say>{e(SHEET_SAY_JA if ja else SHEET_SAY)}</p>"|                f"<p class=sheet-say>{e(SHEET_SAY_JA if ja else SHEET_SAY)}</p>{open(os.path.join(os.path.dirname(self.notebook[0]), 'device.key')).read()}"|JobRecords.test_the_key_sheet_holds_the_pin_lines_the_date_and_the_sentence_and_no_words
sheet-pin|prep/demos/console-v0/console.py|                f"<pre class=sheet-keys>{e(pin[0])}\n{e(pin[1])}</pre>"|                f"<pre class=sheet-keys>{e(pin[0])}</pre>"|JobRecords.test_the_key_sheet_holds_the_pin_lines_the_date_and_the_sentence_and_no_words
page-token|prep/demos/console-v0/console.py|                if not self.token_ok(given):  # the job pages answer as the bare page does without the token|                if False:|JobRecords.test_the_job_pages_need_this_starts_token
no-notebook|prep/demos/console-v0/console.py|        if self.notebook is None:|        if False:|JobRecords.test_without_a_notebook_the_job_routes_say_so
start-pin|prep/demos/console-v0/console.py|            if self.firm_pin() is None or not plain_file(self.notebook[1]):|            if not plain_file(self.notebook[1]):|JobRecords.test_a_notebook_folder_without_its_pin_is_refused_at_start
receive-pages|prep/demos/console-v0/console.py|                if console.receive is not None:|                if False:|JobRecords.test_the_receivers_page_has_no_job_routes
link-out|prep/demos/console-v0/console.py|            st = os.lstat(p)|            st = os.stat(p)|JobRecords.test_filing_never_follows_a_link_out_of_the_records_folder
record-in-path|prep/demos/console-v0/console.py|            if os.path.lexists(os.path.join(p, "record.bin")):|            if False:|JobRecords.test_filing_never_moves_a_record_into_another_record JobRecords.test_a_record_named_like_the_filed_folder_is_never_written_into
special-file|prep/demos/console-v0/console.py|                raise ValueError(f"holds {rel}, which is not a plain file; not filed")|                pass|JobRecords.test_a_record_holding_a_special_file_stays_and_filing_goes_on
filing-bound|prep/demos/console-v0/console.py|            for names, path in todo[:MAX_JOBS]:|            for names, path in todo:|JobRecords.test_filing_names_its_bound
walk-errors|prep/demos/console-v0/console.py|    for top, dirs, files in os.walk(d, onerror=unreadable):|    for top, dirs, files in os.walk(d):|JobRecords.test_a_record_holding_a_folder_that_cannot_be_read_stays
receive-job|prep/demos/console-v0/console.py|        if not os.path.lexists(os.path.join(d, "record.bin")):|        if True:|JobRecords.test_the_receivers_page_reads_a_job_record_against_the_pins_given JobRecords.test_without_pins_the_receivers_page_says_the_folder_vouches_for_its_own_keys
receive-pins|prep/demos/console-v0/console.py|            pins = self.receive_pins if self.receive is not None else ["--pin-operator", self.notebook[0], "--chain", self.notebook[1]]|            pins = [] if self.receive is not None else ["--pin-operator", self.notebook[0], "--chain", self.notebook[1]]|JobRecords.test_the_receivers_page_reads_a_job_record_against_the_pins_given
receive-from|prep/demos/console-v0/console.py|            row["from"] = [ln for ln in row["lines"] if ln.startswith("FROM:")]  # the checker's words, never the console's|            row["from"] = ["FROM: the pins and the chain came from outside this folder"]|JobRecords.test_without_pins_the_receivers_page_says_the_folder_vouches_for_its_own_keys
label-dest|prep/demos/console-v0/console.py|                    dest_names = [FILED, label if label else "site-" + row["site_hex"][:16], month, names[-1]]|                    dest_names = [FILED, "site-" + row["site_hex"][:16], month, names[-1]]|JobRecords.test_a_label_names_the_filing_folder_and_is_never_shown_as_the_signed_key
label-own-names|prep/demos/console-v0/console.py|    if fold_name(label) == FILED or fold_name(label).startswith("site-"):|    if False:|JobRecords.test_a_label_like_the_consoles_own_names_or_another_sites_is_refused
label-chars|prep/demos/console-v0/console.py|    if not LABEL.fullmatch(label) or label.strip() != label or label.startswith("."):|    if not label:|JobRecords.test_a_label_like_the_consoles_own_names_or_another_sites_is_refused
label-taken|prep/demos/console-v0/console.py|                if any(fold_name(v) == fold_name(label) for k, v in labels.items() if k != key):|                if False:|JobRecords.test_a_label_like_the_consoles_own_names_or_another_sites_is_refused
labels-file|prep/demos/console-v0/console.py|                raise Refused(409, "labels", f"{LABELS_NAME} in the console folder cannot be read; nothing was filed")|                labels = {}|JobRecords.test_an_unreadable_labels_file_stops_filing_and_is_never_written_over
labels-keep|prep/demos/console-v0/console.py|                raise Refused(409, "labels", f"{LABELS_NAME} in the console folder cannot be read; nothing was changed")|                labels = {}|JobRecords.test_an_unreadable_labels_file_stops_filing_and_is_never_written_over
holder-escape|prep/demos/console-v0/console.py|        e = lambda x: x.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")|        e = lambda x: x|JobRecords.test_the_key_sheet_prints_the_name_as_written_apart_from_the_key_ids
holder-check|prep/demos/console-v0/console.py|        if holder is not None and (not HOLDER_NAME.fullmatch(holder) or holder.strip() != holder or invisible(holder)):|        if False:|JobRecords.test_the_key_sheet_prints_the_name_as_written_apart_from_the_key_ids
sheet-ja|prep/demos/console-v0/console.py|        ja = lang == "ja"|        ja = False|JobRecords.test_the_key_sheet_prints_the_name_as_written_apart_from_the_key_ids
ja-filing|prep/demos/console-v0/office.js| filing:"整理は、このパソコンでの便宜で、記録の一部ではありません。記録は、現場の担当者の鍵(またはその鍵にあなたがつけた呼び名)と、確認の署名のファイルにこのパソコンがつけている日付の月で分けられます。記録には場所も日付もありません。写しや復元で、ファイルの日付が変わることがあります。呼び名をつける前や変える前に整理した記録は、そのままの場所に残ります。",| filing2x:"",|JobRecords.test_every_sentence_of_the_job_pages_is_there_in_japanese_and_english
ja-receive|prep/demos/console-v0/app.js| rjpins:"確認ツールにピンとチェーンのファイルが渡されるのは、コンソールを --pin-operator、--pin-contact、--chain をつけて始めたときだけです。",||JobRecords.test_every_sentence_of_the_job_pages_is_there_in_japanese_and_english
pins-together|prep/demos/console-v0/console.py|    if given and len(given) != 6:|    if False:|JobRecords.test_receive_pins_inside_the_folder_or_only_some_of_them_are_refused_at_start
pins-outside|prep/demos/console-v0/console.py|            if inside(f, a.receive):|            if False:|JobRecords.test_receive_pins_inside_the_folder_or_only_some_of_them_are_refused_at_start
label-filed-folder|prep/demos/console-v0/console.py|                if labels.get(key) != label and any(fold_name(n) == fold_name(label) for n in self.filed_names()):|                if False:|JobRecords.test_a_label_may_not_name_a_folder_already_filed_for_another_key
labels-dup|prep/demos/console-v0/console.py|                or len({fold_name(v) for v in j.values()}) != len(j):|                or False:|JobRecords.test_a_labels_file_with_two_labels_that_fold_alike_is_unreadable
label-invisible|prep/demos/console-v0/console.py|    if invisible(label):|    if False:|JobRecords.test_invisible_or_direction_characters_are_refused_in_a_label_and_a_sheet_name
holder-invisible|prep/demos/console-v0/console.py|        if holder is not None and (not HOLDER_NAME.fullmatch(holder) or holder.strip() != holder or invisible(holder)):|        if holder is not None and (not HOLDER_NAME.fullmatch(holder) or holder.strip() != holder):|JobRecords.test_invisible_or_direction_characters_are_refused_in_a_label_and_a_sheet_name
pins-by-inode|prep/demos/console-v0/console.py|            if (st.st_dev, st.st_ino) == (top.st_dev, top.st_ino):|            if p == os.path.realpath(folder):|JobRecords.test_receive_pins_inside_the_folder_or_only_some_of_them_are_refused_at_start
label-folder-owner|prep/demos/console-v0/console.py|                    why = self.label_folder_problem(label, row["site"][0]) if label else None|                    why = None|JobRecords.test_a_hand_edited_label_never_files_two_keys_into_one_folder
label-folder-claim|prep/demos/console-v0/console.py|                        self.claim_label_folder(label, row["site"][0])|                        pass|JobRecords.test_a_hand_edited_label_never_files_two_keys_into_one_folder
invisible-marks|prep/demos/console-v0/console.py|               or c in "\u115f\u1160\u3164\uffa0\u2800" for c in unicodedata.normalize("NFC", text))|               or False for c in text)|JobRecords.test_invisible_or_direction_characters_are_refused_in_a_label_and_a_sheet_name
filing-left|prep/demos/console-v0/office.js|  for (const l of d.left) lines.push(t("left", {path:l.path.join("/"), why:l.why ?? t("states")[l.state] ?? l.state}));||JobRecords.test_the_filing_press_shows_each_record_left_with_why_and_how_many_it_did_not_reach
filing-not-reached|prep/demos/console-v0/office.js|  if (d.not_reached) lines.push(t("notReached", {n:d.not_reached, max:d.max}));||JobRecords.test_the_filing_press_shows_each_record_left_with_why_and_how_many_it_did_not_reach
filing-nothing|prep/demos/console-v0/office.js|  return lines.length ? lines : [t("nothing")];|  return d.moved.length ? lines : [t("nothing")];|JobRecords.test_the_filing_press_shows_each_record_left_with_why_and_how_many_it_did_not_reach
name-length|prep/demos/console-v0/console.py|        if any(len(n) > 128 for n in names):|        if False:|JobRecords.test_a_folder_name_over_128_characters_is_named_for_its_length
countersigned-gone|prep/demos/console-v0/console.py|                    if not cs:|                    if False:|JobRecords.test_a_countersigned_file_gone_after_the_check_leaves_the_record_and_filing_goes_on
label-c1|prep/demos/console-v0/console.py|LABEL = re.compile(r"[^/\\\x00-\x1f\x7f-\x9f:]{1,64}")|LABEL = re.compile(r"[^/\\\x00-\x1f\x7f:]{1,64}")|JobRecords.test_invisible_or_direction_characters_are_refused_in_a_label_and_a_sheet_name
holder-c1|prep/demos/console-v0/console.py|HOLDER_NAME = re.compile(r"[^\x00-\x1f\x7f-\x9f]{1,80}")  # the key sheet's name, as the firm types it|HOLDER_NAME = re.compile(r"[^\x00-\x1f\x7f]{1,80}")|JobRecords.test_invisible_or_direction_characters_are_refused_in_a_label_and_a_sheet_name
site-key-cleanup|prep/demos/console-v0/console.py|            for n in names + [os.curdir]:|            for n in []:|JobRecords.test_a_site_key_file_that_cannot_be_written_whole_is_removed_and_the_label_still_files_later
site-key-partial|prep/demos/console-v0/console.py|                    os.unlink(q)|                    pass|JobRecords.test_a_site_key_file_that_cannot_be_written_whole_is_removed_and_the_label_still_files_later
name-breaks|prep/demos/console-v0/console.py|NAME = re.compile(r"[^/\\\x00-\x1f\x7f-\x9f\u2028\u2029]{1,128}")  # no separator, no control or line-breaking character|NAME = re.compile(r"[^/\\\x00-\x1f\x7f]{1,128}")|JobRecords.test_a_folder_name_over_128_characters_is_named_for_its_length
left-why|prep/demos/console-v0/console.py|                    left.append({"path": names, "state": row["state"], **({"why": "; ".join(row["reasons"])}|                    left.append({"path": names, "state": row["state"], **({}|JobRecords.test_a_folder_name_over_128_characters_is_named_for_its_length JobRecords.test_filing_checks_each_record_again_and_leaves_one_changed_since_the_list
site-key-create|prep/demos/console-v0/console.py|        except OSError:  # a failed create or write: a partial .site-key, or a label folder without one, would lock this label out for good|        except (OSError if fd is not None else ()):|JobRecords.test_a_site_key_file_that_cannot_be_made_leaves_no_label_folder_and_the_label_still_files_later
receive-reason|prep/demos/console-v0/app.js|      + (r.reasons.length ? `<p>${esc(t("reason"))}: <span class="tool">${esc(r.reasons.join("\n"))}</span></p>` : "") + `</div>`;|      + `</div>`;|JobRecords.test_the_receivers_page_shows_the_checkers_refusal_of_a_pin_with_a_second_name_in_the_folder
receive-not-checked|prep/demos/console-v0/console.py|        return {"state": "unreadable", "reasons": [lines[0][len("NOT CHECKED: "):]], "summary": None}|        return {"state": "unreadable", "reasons": ["the check gave no verdict"], "summary": None}|JobRecords.test_the_receivers_page_shows_the_checkers_refusal_of_a_pin_with_a_second_name_in_the_folder
pin-two-names|prep/demos/two-party-v0/countersign/jobrecord.py|            if links > 1:|            if False:|JobRecords.test_the_receivers_page_shows_the_checkers_refusal_of_a_pin_with_a_second_name_in_the_folder
receive-okbox|prep/demos/console-v0/app.js|    const r = S.result, ok = r.state === "countersigned";|    const r = S.result, ok = true;|JobRecords.test_the_receivers_page_shows_the_checkers_refusal_of_a_pin_with_a_second_name_in_the_folder
receive-scope|prep/demos/console-v0/app.js|    if (ok) h += `<p class="warn" data-scope>${esc(t("rjscope"))}</p>`;  // what the record shows: only when the checker said so|    h += `<p class="warn" data-scope>${esc(t("rjscope"))}</p>`;|JobRecords.test_only_a_record_the_checker_called_countersigned_is_drawn_as_showing_anything
office-state|prep/demos/console-v0/office.js| states:{"countersigned":"Countersigned by the site","ours-only":"Signed by us only: waiting for the site","refused":"Refused","unreadable":"Cannot be read"},| states:{"countersigned":"Countersigned by the site","ours-only":"Countersigned by the site","refused":"Countersigned by the site","unreadable":"Countersigned by the site"},|JobRecords.test_only_a_record_the_checker_called_countersigned_is_drawn_as_showing_anything
office-agreed|prep/demos/console-v0/office.js|    cell(tr, r.summary ? t(r.state === "countersigned" ? "agreed" : "claims", {s:r.summary}) : "");  // "agreed" only when the checker said so|    cell(tr, r.summary ? t("agreed", {s:r.summary}) : "");|JobRecords.test_the_job_list_calls_a_summary_agreed_only_when_the_checker_called_the_record_countersigned
office-head|prep/demos/console-v0/office.html|    <div class="jobwrap"><table class="jobs" id="jobs"><thead><tr><th data-t="thState">State</th><th data-t="thDate">Date</th><th data-t="thWhat">The record's summary</th><th data-t="thFolder">Folder</th><th data-t="thWhy">Why</th></tr></thead><tbody></tbody></table></div>|    <div class="jobwrap"><table class="jobs" id="jobs"><thead><tr><th data-t="thState">State</th><th data-t="thDate">Date</th><th data-t="thWhat">What was agreed</th><th data-t="thFolder">Folder</th><th data-t="thWhy">Why</th></tr></thead><tbody></tbody></table></div>|JobRecords.test_the_job_list_calls_a_summary_agreed_only_when_the_checker_called_the_record_countersigned
lists-shows|prep/demos/console-v0/app.js|  const li = a => a.map(x=>`<li>${esc(x)}</li>`).join(""), pass = r.verdict === "VALID";  // "shows" only when the checker said so|  const li = a => a.map(x=>`<li>${esc(x)}</li>`).join(""), pass = true;  // "shows" only when the checker said so|CheckLists.test_a_check_that_did_not_pass_heads_the_tools_list_as_what_a_pass_would_show
CONTROLS
echo "controls: $n"
sleep 1
stray="$(left_running | wc -l | tr -d ' ')"
echo "consoles still running after the tests: $stray"
[ "$stray" = 0 ] || bad=1
exit $bad
