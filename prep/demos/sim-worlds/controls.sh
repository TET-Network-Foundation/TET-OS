#!/usr/bin/env bash
# Negative controls for test_simworlds.py, as in ../home-permit/controls.sh. Each control copies the
# files the tests run (notebook.py, the two-party sketch, the PX4 signer, tetcli_path.py, this folder)
# into a scratch tree with the repo's layout, breaks ONE check there by replacing one exact line, and
# runs the one test named for that check. Each must FAIL by its own assertion: the output must hold
# "FAIL: <that test>" and no "ERROR:" line. An error (a crash, a failure in setUpClass) or any other
# non-zero exit is not a failed control.
# Exit 0 only if every control made its test fail that way and every replaced line was found once;
# 1 otherwise; 2 if tet-cli is missing.
#
#   TET_CLI=path/to/tet-cli bash prep/demos/sim-worlds/controls.sh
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
  'banner|prep/demos/sim-worlds/page.html|<p id="banner" role="status">simulation: no robot moved <span class="ja">シミュレーション: ロボットは動いていません</span></p>|<p id="banner" role="status"></p>|Page.test_banner_is_on_screen_outside_every_section'
  'test-keys|prep/demos/sim-worlds/page.html|    <p id="test-keys">The keys are test keys, made and kept in software, in this simulation. No real device holds them.</p>|    <p id="test-keys">The keys are real.</p>|Page.test_page_says_test_keys_and_simulator_numbers'
  'page-checked|prep/demos/sim-worlds/page.html|  if (!r \|\| !r.checked \|\| !r.row \|\| r.row.kind === "header") {|  if (!r \|\| !r.row \|\| r.row.kind === "header") {|Page.test_page_draws_only_rows_marked_checked'
  'wording|prep/demos/sim-worlds/page.html|  <h1>Door 3: a delivery robot, a door controller, one one-time permit <span class="ja">配達ロボットとドアの制御機、一回だけの許可</span></h1>|  <h1>Door 3: an Optimus robot</h1>|Page.test_page_and_readme_keep_the_wording_rules'
)

bad=0
n=0
for c in "${controls[@]}"; do
  c="${c//\\|/$'\x1f'}"
  IFS='|' read -r name file old new test <<<"$c"
  old="${old//$'\x1f'/|}"; new="${new//$'\x1f'/|}"
  tree="$scratch/$name"
  mkdir -p "$tree/tools" "$tree/prep/demos/robot-sim/px4"
  cp -R "$repo/tools/machine-notebook" "$tree/tools/"
  cp "$repo/prep/demos/tetcli_path.py" "$tree/prep/demos/"
  cp -R "$repo/prep/demos/two-party-v0" "$repo/prep/demos/sim-worlds" "$tree/prep/demos/"
  cp "$repo"/prep/demos/robot-sim/px4/*.py "$tree/prep/demos/robot-sim/px4/"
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
done
echo "controls failed by their assertion: $n of ${#controls[@]}"
exit $bad
