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
trap 'rm -rf "$scratch"' EXIT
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
pin-operator|prep/demos/console-v0/console.py|            rc, out, err = self.run([JOBRECORD, "check", path, "--pin-operator", self.notebook[0], "--chain", self.notebook[1]],|            rc, out, err = self.run([JOBRECORD, "check", path, "--chain", self.notebook[1]],|JobRecords.test_a_record_signed_by_another_firms_key_is_refused_for_its_operator JobRecords.test_filing_moves_only_countersigned_records_and_keeps_every_byte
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
sheet-words|prep/demos/console-v0/console.py|                f"<p class=sheet-say>{e(SHEET_SAY)}</p>"|                f"<p class=sheet-say>{e(SHEET_SAY)}</p>{open(os.path.join(os.path.dirname(self.notebook[0]), 'device.key')).read()}"|JobRecords.test_the_key_sheet_holds_the_pin_lines_the_date_and_the_sentence_and_no_words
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
CONTROLS
echo "controls: $n"
exit $bad
