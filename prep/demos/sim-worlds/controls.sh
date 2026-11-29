#!/usr/bin/env bash
# Negative controls for test_simworlds.py, as in ../home-permit/controls.sh. Each control copies the
# files the tests run (notebook.py, the two-party sketch, the PX4 signer and vendored three.js,
# tetcli_path.py, this folder) into a scratch tree with the repo's layout, breaks ONE check there by
# replacing one exact line, and runs the one test named for that check. Each must FAIL by its own
# assertion: the output must hold "FAIL: <that test>" and no "ERROR:" line. An error (a crash, a
# failure in setUpClass) or any other non-zero exit is not a failed control.
# The pin's control is not a line: it changes one byte of the committed log and runs the pin test.
# The stored-verdict controls put back what e96bae6c did: the record check's result taken as stored by
# the run (SIGNATURES: valid, LOGS: as promised, cited 1) instead of the check run by build.py.
# The label controls put back, one at a time, what 02eb1e60 showed inside the record check's box
# without the check covering it (a run label, a file-name role), and take out the pins line and the
# verdicts' scope. The judged-list controls put back the "second use" wording the check never computed,
# take out the guard that counts the permit only under valid signatures, and call an invalid record's
# summary signed. The 1g controls put back the page's old sentence that every panel number comes from
# the log chunks (English, then Japanese), take the pins line's id from under the record box's link,
# and write a synonym of a second use into the judged list. The PageInBrowser controls need a playwright-core (PLAYWRIGHT_CORE, as for the tests); without one
# they are reported "not run" and the script exits 3.
# Exit 0 only if every control ran, made its test fail that way, and every replaced line was found
# once; 1 if one did not; 2 if tet-cli is missing; 3 if every control that ran failed as it must but
# the browser controls could not run.
#
#   PLAYWRIGHT_CORE=path/to/playwright-core TET_CLI=path/to/tet-cli bash prep/demos/sim-worlds/controls.sh
#
# Not covered here: the door's gate in simrun.py (the actuator gets its target only after the notebook
# wrote the record) runs only under MuJoCo; its test is Simulator, skipped where MuJoCo is absent.
set -u
here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../../.." && pwd)"
scratch="$(mktemp -d "${TMPDIR:-/tmp}/sim-worlds-controls.XXXXXX")"
trap 'rm -rf "$scratch"' EXIT
export TET_CLI="${TET_CLI:-$repo/target/release/tet-cli}"
case "$TET_CLI" in /*) ;; *) TET_CLI="$PWD/$TET_CLI" ;; esac
[ -x "$TET_CLI" ] || { echo "tet-cli not found: set TET_CLI"; exit 2; }

# name | file (repo-relative) | exact line to replace | replacement | test
controls=(
  'permit-reuse|tools/machine-notebook/notebook.py|            raise Fail(f"not recorded: {why}")|            pass|Permit.test_second_request_with_the_same_permit_is_refused_by_the_door_notebook'
  'chunk-hash|prep/demos/sim-worlds/simsign.py|        elif hashlib.sha256(buf[off:off + n]).hexdigest() != h:|        elif False:|Fixture.test_changed_sample_is_refused_at_its_chunk_for_its_hash'
  'swap-hash|prep/demos/sim-worlds/simsign.py|        elif hashlib.sha256(buf[off:off + n]).hexdigest() != h:|        elif False:|Fixture.test_swapped_chunks_are_both_refused_for_their_hash'
  'header|prep/demos/sim-worlds/simsign.py|    head_ok = trusted(owner(0)) and isinstance(lines[0][2], dict) and lines[0][2].get("kind") == "header"  # control:header|    head_ok = True|Fixture.test_a_changed_header_leaves_no_row_marked_checked'
  'rows-checked|prep/demos/sim-worlds/simsign.py|        out.append({"chunk": r["i"] if r else None, "checked": head_ok and trusted(r), "row": obj})|        out.append({"chunk": r["i"] if r else None, "checked": head_ok, "row": obj})|Fixture.test_no_row_of_a_refused_chunk_is_marked_checked'
  'banner|prep/demos/sim-worlds/page.html|<p id="banner" role="status">Simulation: no robot moved. <span class="ja">シミュレーション: ロボットは動いていません</span></p>|<p id="banner" role="status"></p>|Page.test_banner_is_on_screen_outside_every_section'
  'test-keys|prep/demos/sim-worlds/page.html|    <p id="test-keys">The keys are test keys, made and kept in software, in this simulation. No real device holds them.</p>|    <p id="test-keys">The keys are real.</p>|Page.test_page_says_test_keys_and_simulator_numbers'
  'page-checked|prep/demos/sim-worlds/page.html|  if (!r \|\| !r.checked \|\| !r.row \|\| r.row.kind === "header") {|  if (!r \|\| !r.row \|\| r.row.kind === "header") {|Page.test_page_draws_only_rows_marked_checked'
  'wording|prep/demos/sim-worlds/page.html|  <h1>Door 3: a delivery robot, a door controller, one one-time permit <span class="ja">配達ロボットとドアの制御機、一回だけの許可</span></h1>|  <h1>Door 3: an Optimus robot</h1>|Page.test_page_and_readme_keep_the_wording_rules'
  'views-differ|prep/demos/sim-worlds/page.html|  if (VIEWS[name]) { camera.position.set(...VIEWS[name].pos); controls.target.set(...VIEWS[name].target); }|  if (VIEWS[name]) { camera.position.set(...VIEWS.close.pos); controls.target.set(...VIEWS.close.target); }|PageInBrowser.test_three_camera_views_differ_from_each_other'
  'console-error|prep/demos/sim-worlds/page.html|setView("close");|setView("close"); console.error("control: console-error");|PageInBrowser.test_page_writes_no_console_error'
  'stored-verdict-1|prep/demos/sim-worlds/build.py|            "record_check": check_record(run_dir)}  # control:record-check|            "record_check": {"ran": True, "problems": [], "notes": [], "verdict": ["SIGNATURES: valid", "LOGS: as promised"], "cited": 1, "seals": {"D": [], "R": []}, "refused": {}}}  # the verdict the run stored at e96bae6c|RecordCheckedAtBuild.test_ed25519_half_of_r2_over_another_record_is_refused'
  'stored-verdict-2|prep/demos/sim-worlds/build.py|            "record_check": check_record(run_dir)}  # control:record-check|            "record_check": {"ran": True, "problems": [], "notes": [], "verdict": ["SIGNATURES: valid", "LOGS: as promised"], "cited": 1, "seals": {"D": [], "R": []}, "refused": {}}}  # the verdict the run stored at e96bae6c|RecordCheckedAtBuild.test_ml_dsa_44_half_of_r2_over_another_record_is_refused'
  'stored-verdict-3|prep/demos/sim-worlds/build.py|            "record_check": check_record(run_dir)}  # control:record-check|            "record_check": {"ran": True, "problems": [], "notes": [], "verdict": ["SIGNATURES: valid", "LOGS: as promised"], "cited": 1, "seals": {"D": [], "R": []}, "refused": {}}}  # the verdict the run stored at e96bae6c|RecordCheckedAtBuild.test_ed25519_half_of_the_door_over_another_record_is_refused'
  'stored-verdict-4|prep/demos/sim-worlds/build.py|            "record_check": check_record(run_dir)}  # control:record-check|            "record_check": {"ran": True, "problems": [], "notes": [], "verdict": ["SIGNATURES: valid", "LOGS: as promised"], "cited": 1, "seals": {"D": [], "R": []}, "refused": {}}}  # the verdict the run stored at e96bae6c|RecordCheckedAtBuild.test_ml_dsa_44_half_of_the_door_over_another_record_is_refused'
  'stored-verdict-5|prep/demos/sim-worlds/build.py|            "record_check": check_record(run_dir)}  # control:record-check|            "record_check": {"ran": True, "problems": [], "notes": [], "verdict": ["SIGNATURES: valid", "LOGS: as promised"], "cited": 1, "seals": {"D": [], "R": []}, "refused": {}}}  # the verdict the run stored at e96bae6c|RecordCheckedAtBuild.test_one_changed_record_byte_is_refused_by_both_signatures_and_both_logs'
  'stored-verdict-6|prep/demos/sim-worlds/build.py|            "record_check": check_record(run_dir)}  # control:record-check|            "record_check": {"ran": True, "problems": [], "notes": [], "verdict": ["SIGNATURES: valid", "LOGS: as promised"], "cited": 1, "seals": {"D": [], "R": []}, "refused": {}}}  # the verdict the run stored at e96bae6c|RecordCheckedAtBuild.test_a_missing_export_is_named_on_the_logs_line'
  'stored-verdict-7|prep/demos/sim-worlds/build.py|            "record_check": check_record(run_dir)}  # control:record-check|            "record_check": {"ran": True, "problems": [], "notes": [], "verdict": ["SIGNATURES: valid", "LOGS: as promised"], "cited": 1, "seals": {"D": [], "R": []}, "refused": {}}}  # the verdict the run stored at e96bae6c|RecordCheckedAtBuild.test_missing_record_material_reads_not_checked_here'
  'stored-verdict-browser|prep/demos/sim-worlds/build.py|            "record_check": check_record(run_dir)}  # control:record-check|            "record_check": {"ran": True, "problems": [], "notes": [], "verdict": ["SIGNATURES: valid", "LOGS: as promised"], "cited": 1, "seals": {"D": [], "R": []}, "refused": {}}}  # the verdict the run stored at e96bae6c|PageInBrowserRecordRefused.test_a_borrowed_ml_dsa_44_half_is_shown_refused'
  'page-checked-browser|prep/demos/sim-worlds/page.html|  if (!r \|\| !r.checked \|\| !r.row \|\| r.row.kind === "header") {|  if (!r \|\| !r.row \|\| r.row.kind === "header") {|PageInBrowser.test_a_damaged_log_shows_its_refused_rows_as_not_shown'
  'uncovered-label-in-box|prep/demos/sim-worlds/page.html|      [`summary, ${from}`, C.summary],|      [`summary, ${from}`, C.summary], ["R-2", data.permit.names.R],|Page.test_the_record_box_is_filled_only_from_the_record_check'
  'uncovered-label-in-box-browser|prep/demos/sim-worlds/page.html|      [`summary, ${from}`, C.summary],|      [`summary, ${from}`, C.summary], ["R-2", data.permit.names.R],|PageInBrowser.test_every_row_in_the_record_box_is_the_check_or_a_field_of_the_decoded_record'
  'file-role-in-box|prep/demos/sim-worlds/page.html|      ["party a'\''s signature, two seals", seals("a")],|      ["R-2'\''s signature, two seals", seals("a")],|Page.test_the_record_box_is_filled_only_from_the_record_check'
  'labels-into-box-browser|prep/demos/sim-worlds/page.html|  table("permit", box.rows);|  table("permit", box.rows.concat(outsideRows(P, data.record_check)));|PageInBrowserRecordRefused.test_labels_the_run_made_up_stay_outside_the_box_and_change_nothing_in_it'
  'pins-line|prep/demos/sim-worlds/page.html|      <li id="pins-self-supplied">Whose keys these are. The pins both checks use are supplied with this demo, next to what they check: the record'\''s two pins sit beside its signatures, and the log'\''s pin is made in the same build that signs the log. The page trusts the keys it was given. Anyone can make new keys, a new record and new pins, and this page would read "valid". It does not show who holds the keys. <span class="ja">これが誰の鍵か。両方の確認が使うピンは、確認する対象と一緒にこのデモが用意したものです。ページは与えられた鍵を信頼します。誰でも新しい鍵、新しい記録、新しいピンを作れば、このページは「有効」と表示します。誰が鍵を持っているかは示しません。</span></li>||Page.test_page_says_the_pins_are_supplied_with_the_demo'
  'log-verdict-scope|prep/demos/sim-worlds/page.html|    `. Covers only: the log notebook'\''s signatures over these ${res.chunks.length} chunks'\'' bytes, each chunk'\''s sha256, and their order in the file. / ログのチャンクの署名、各チャンクの sha256、順序だけ。`;|    "";|PageInBrowser.test_the_pins_line_and_the_log_verdicts_scope_are_on_the_page'
  'summary-not-from-record|prep/demos/sim-worlds/build.py|    return {"record_sha256": tp.sha(record), "summary": rec["summary"],|    return {"record_sha256": tp.sha(record), "summary": "open door 3 once",|RecordBoxIsTheSignedRecord.test_editing_the_signed_summary_flips_the_verdict'
  'holder-by-file-name|prep/demos/sim-worlds/build.py|    holder = next((i for i, n in enumerate(ORDER) if rec and party[n] and party[n] == rec["permit.party"]), None)|    holder = 0  # the door'\''s pin file, by name|RecordBoxIsTheSignedRecord.test_swapped_pin_file_names_leave_the_box_and_the_permit_count_as_they_were'
  'judged-use-without-export|prep/demos/sim-worlds/page.html|  const use = RC.cited !== undefined;|  const use = true;|PageInBrowserRecordRefused.test_without_exports_the_permits_use_is_neither_shown_nor_named_as_judged'
  'judged-second-use|prep/demos/sim-worlds/page.html|    (use ? `, and how many entries of the holder'\''s export, as given with the record, cite the permit (${RC.cited})` : "") +|    (use ? ", and a second use of the permit inside the log of the party the record names as its holder" : "") +|Page.test_the_judged_list_and_readme_name_only_the_permit_count_the_check_makes'
  'judged-second-use-browser|prep/demos/sim-worlds/page.html|    (use ? `, and how many entries of the holder'\''s export, as given with the record, cite the permit (${RC.cited})` : "") +|    (use ? ", and a second use of the permit inside the log of the party the record names as its holder" : "") +|PageInBrowserRecordRefused.test_without_exports_the_permits_use_is_neither_shown_nor_named_as_judged'
  'readme-second-use|prep/demos/sim-worlds/README.md|  export, as given, cite the permit: checked again by `build.py` each time the page is built, on|  export, a second use of the permit: checked again by `build.py` each time the page is built, on|Page.test_the_judged_list_and_readme_name_only_the_permit_count_the_check_makes'
  'count-without-valid-signatures|prep/demos/sim-worlds/build.py|    if not problems and holder in exports:|    if holder in exports:|RecordCheckedAtBuild.test_with_a_refused_signature_the_permit_is_not_counted_from_the_export'
  'box-signed-when-refused|prep/demos/sim-worlds/page.html|  const signed = RC.verdict[0] === "SIGNATURES: valid";  // control:box-signed|  const signed = true;|PageInBrowserRecordRefused.test_an_invalid_record_is_not_called_signed_in_the_box'
  'judged-signed-when-refused|prep/demos/sim-worlds/page.html|  const signed = RC.verdict[0] === "SIGNATURES: valid";  // control:judged-signed|  const signed = true;|PageInBrowserRecordRefused.test_an_invalid_record_is_not_called_signed_in_the_judged_item'
  'panel-source-en|prep/demos/sim-worlds/page.html|    <p id="panel-source">The motion is computed by the MuJoCo physics simulator: positions, joint angles, actuator forces and contacts are its own output, written to its log. That log is signed in chunks by a machine notebook and checked offline. The view'\''s motion (R-2, its wheels and tray, door 3 and the parcel) and the simulator'\''s numbers in the replay panel (time, position, heading, speeds, angles, forces, contacts and the last event) come only from chunks that passed that check. The shapes of the hallway, R-2, the door and the parcel, and where they sit before they move, come from the run'\''s geoms.json, which no check on this page covers. The panel'\''s chunk rows (which chunk, its record in the log, its sha256 and its verdict) are that check'\''s own result. The permit row'\''s state comes from the events in those checked chunks, but the record number it names comes from the check of the permit'\''s record, not from the log. The permit table comes from that separate check of the permit'\''s record, also made when this page was built.</p>|    <p id="panel-source">The motion is computed by the MuJoCo physics simulator: positions, joint angles, actuator forces and contacts are its own output, written to its log. That log is signed in chunks by a machine notebook and checked offline. The view and every number in the replay panel come only from chunks that passed that check. The permit table comes from a separate check of the permit'\''s record, also made when this page was built.</p>|Page.test_the_panel_source_sentence_names_the_record_check_for_the_permit_row'
  'panel-source-ja|prep/demos/sim-worlds/page.html|    <p class="ja" id="panel-source-ja">動きは物理シミュレータ MuJoCo が計算したものです。位置、関節の角度、アクチュエータの力、接触は、シミュレータ自身の出力で、そのログに書かれます。ログはマシンノートがチャンクごとに署名し、オフラインで確かめます。表示の動き(R-2、その車輪とトレイ、ドア 3、荷物)と、再生パネルのシミュレータの数字(時刻、位置、向き、速度、角度、力、接触、最後のイベント)は、その確認を通ったチャンクだけから来ています。廊下、R-2、ドア、荷物の形と、動く前の位置は、実行が書いた geoms.json から来ていて、このページのどの確認の対象でもありません。パネルのチャンクの行(どのチャンクか、ログの中の記録、sha256、判定)は、その確認自身の結果です。許可の行の状態は確認を通ったチャンクのイベントから来ていますが、その行が示す記録番号は、ログからではなく、許可の記録の確認から来ています。許可の表は、このページを作ったときに行った、許可の記録の別の確認から来ています。</p>|    <p class="ja" id="panel-source-ja">動きは物理シミュレータ MuJoCo が計算したものです。位置、関節の角度、アクチュエータの力、接触は、シミュレータ自身の出力で、そのログに書かれます。ログはマシンノートがチャンクごとに署名し、オフラインで確かめます。表示と再生パネルの数字は、すべてその確認を通ったチャンクだけから来ています。許可の表は、このページを作ったときに行った、許可の記録の別の確認から来ています。</p>|Page.test_the_panel_source_sentence_names_the_record_check_for_the_permit_row'
  'pins-pointer-target|prep/demos/sim-worlds/page.html|      <li id="pins-self-supplied">Whose keys these are. The pins both checks use are supplied with this demo, next to what they check: the record'\''s two pins sit beside its signatures, and the log'\''s pin is made in the same build that signs the log. The page trusts the keys it was given. Anyone can make new keys, a new record and new pins, and this page would read "valid". It does not show who holds the keys. <span class="ja">これが誰の鍵か。両方の確認が使うピンは、確認する対象と一緒にこのデモが用意したものです。ページは与えられた鍵を信頼します。誰でも新しい鍵、新しい記録、新しいピンを作れば、このページは「有効」と表示します。誰が鍵を持っているかは示しません。</span></li>|      <li>Whose keys these are. The pins both checks use are supplied with this demo, next to what they check: the record'\''s two pins sit beside its signatures, and the log'\''s pin is made in the same build that signs the log. The page trusts the keys it was given. Anyone can make new keys, a new record and new pins, and this page would read "valid". It does not show who holds the keys. <span class="ja">これが誰の鍵か。両方の確認が使うピンは、確認する対象と一緒にこのデモが用意したものです。ページは与えられた鍵を信頼します。誰でも新しい鍵、新しい記録、新しいピンを作れば、このページは「有効」と表示します。誰が鍵を持っているかは示しません。</span></li>|Page.test_the_record_box_points_to_the_pins_line'
  'judged-synonym|prep/demos/sim-worlds/page.html|      <li>Whether each chunk of the simulator'\''s log was signed by the test key made for this build, whose pin is set aside before anything is checked, and whether a chunk'\''s bytes are the signed ones, in the order of the log. The page does not name that key; the key and its pin are not kept after the build. <span class="ja">ログの各チャンクが、このページを作るときに作ったテスト鍵(確認の前にピンを取り分けた鍵)で署名されたか、チャンクのバイトが署名されたものか。ページはその鍵を示しません。鍵とピンは、ページを作ったあと残しません。</span></li>|      <li>Whether each chunk of the simulator'\''s log was signed by the test key made for this build, whose pin is set aside before anything is checked, and whether a chunk'\''s bytes are the signed ones, in the order of the log. The page does not name that key; the key and its pin are not kept after the build. The permit is not used twice. <span class="ja">ログの各チャンクが、このページを作るときに作ったテスト鍵(確認の前にピンを取り分けた鍵)で署名されたか、チャンクのバイトが署名されたものか。ページはその鍵を示しません。鍵とピンは、ページを作ったあと残しません。</span></li>|Page.test_the_judged_list_and_readme_name_only_the_permit_count_the_check_makes'
)

bad=0
n=0
notrun=0
total=$(( ${#controls[@]} + 1 ))
have_browser=0
[ -n "${PLAYWRIGHT_CORE:-}" ] && [ -d "$PLAYWRIGHT_CORE" ] && command -v node >/dev/null && have_browser=1

copy_tree() {
  local tree="$1"
  mkdir -p "$tree/tools" "$tree/prep/demos/robot-sim/px4"
  cp -R "$repo/tools/machine-notebook" "$tree/tools/"
  cp "$repo/prep/demos/tetcli_path.py" "$tree/prep/demos/"
  cp -R "$repo/prep/demos/two-party-v0" "$repo/prep/demos/sim-worlds" "$tree/prep/demos/"
  cp "$repo"/prep/demos/robot-sim/px4/*.py "$tree/prep/demos/robot-sim/px4/"
  # the page imports the vendored three.js; only the browser tests read it
  cp -R "$repo/prep/demos/robot-sim/px4/vendor" "$tree/prep/demos/robot-sim/px4/"
  rm -rf "$tree/prep/demos/sim-worlds/out" "$tree/prep/demos/sim-worlds/__pycache__"
}

# judge NAME TEST TREE: run the one test in the broken tree; it must FAIL by its own assertion.
judge() {
  local name="$1" test="$2" tree="$3" rc fail_line
  python3 "$tree/prep/demos/sim-worlds/test_simworlds.py" "$test" >"$tree/out.log" 2>&1
  rc=$?
  fail_line="$(grep -E "^FAIL: ${test##*.} " "$tree/out.log" | head -1)"
  if [ $rc -eq 0 ]; then
    echo "control $name: $test PASSED with the check broken"; bad=1
  elif grep -qE '^ERROR:' "$tree/out.log" || [ -z "$fail_line" ]; then
    echo "control $name: $test did not fail by its assertion (exit $rc; $(grep -E '^(ERROR|FAIL):' "$tree/out.log" | head -1 | cut -c1-80))"
    bad=1
  else
    echo "control $name: fails by its assertion, as it must: $fail_line"
    n=$((n + 1))
  fi
}

# The pin: one byte of the committed log changed (a digit of the first row's time), nothing else.
tree="$scratch/pin"
copy_tree "$tree"
python3 -c '
import sys
p = sys.argv[1]
buf = bytearray(open(p, "rb").read())
row = buf.index(b"\n") + 1                  # start of the first row after the header
at = buf.index(b"\"t\":", row) + 4          # first digit of that row time
assert chr(buf[at]).isdigit(), buf[at - 5:at + 5]
buf[at] = ord("1") if buf[at] != ord("1") else ord("2")
open(p, "wb").write(buf)
' "$tree/prep/demos/sim-worlds/fixtures/door3-seed7/sim.jsonl" || { echo "control pin: could not change the byte"; bad=1; }
judge pin Fixture.test_committed_log_is_the_pinned_one "$tree"

for c in "${controls[@]}"; do
  c="${c//\\|/$'\x1f'}"
  IFS='|' read -r name file old new test <<<"$c"
  old="${old//$'\x1f'/|}"; new="${new//$'\x1f'/|}"
  if [[ "${test%%.*}" == PageInBrowser* ]] && [ $have_browser -eq 0 ]; then
    echo "control $name: not run (PLAYWRIGHT_CORE does not name a playwright-core folder, or node is missing)"
    notrun=$((notrun + 1)); continue
  fi
  tree="$scratch/$name"
  copy_tree "$tree"
  python3 - "$tree/$file" "$old" "$new" <<'PY'
import sys
p, old, new = sys.argv[1], sys.argv[2], sys.argv[3]
lines = open(p, encoding="utf-8").read().split("\n")
n = lines.count(old)
if n != 1:
    sys.exit(f"expected the line once, found it {n} times")
lines[lines.index(old)] = new
open(p, "w", encoding="utf-8").write("\n".join(lines))
PY
  if [ $? -ne 0 ]; then echo "control $name: line not found once in $file"; bad=1; continue; fi
  judge "$name" "$test" "$tree"
done
echo "controls failed by their assertion: $n of $total; not run: $notrun"
[ $bad -ne 0 ] && exit 1
[ $notrun -ne 0 ] && exit 3
exit 0
