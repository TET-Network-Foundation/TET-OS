#!/usr/bin/env bash
# Tests for scripts/run_guards.sh (CI's shell job): it stops at the first red guard and exits
# non-zero, never runs the guards after it, and exits 0 only when every guard ran green.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
unset TET_CLI   # a caller's TET_CLI would reach the runner in the throwaway repos; the cases set their own
# The run below that repeats this whole test is marked by its own argument, never by the environment:
# a RUN_GUARDS_TEST_INNER exported by the caller would otherwise skip that case without saying so.
unset RUN_GUARDS_TEST_INNER
inner=0; [ "${1:-}" = "--inner" ] && inner=1
# A red run keeps its step's log in the temp folder; this test's red runs keep theirs in $W, which goes.
OUTER_TMP="${TMPDIR:-/tmp}"
kept_outside() { find "$OUTER_TMP" -maxdepth 1 -name 'run_guards.red-step-*' 2>/dev/null | wc -l | tr -d ' '; }
kept_before=$(kept_outside)
W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
export TMPDIR="$W"
mkdir -p tet-network/ui/node_modules 2>/dev/null   # the runner refuses to start without it
# The number of cases this test must run. Each pass or flunk below is one case; a case that silently
# stops running (an `if` that is never entered) turns the count wrong and the test red. The run with
# --inner skips exactly one case: the one that starts it.
CASES=94
expected=$CASES; [ "$inner" = 1 ] && expected=$((CASES - 1))
failed=0; ran=0
pass() { echo "ok   $1"; ran=$((ran + 1)); }
flunk() { echo "FAIL $1"; [ -n "${2:-}" ] && echo "     $2"; failed=$((failed + 1)); ran=$((ran + 1)); }

# The runner refuses to run with untracked files, so the cases below run it in a throwaway repo
# holding a copy of it (a developer's own untracked files can't decide them), committed and clean.
R="$W/repo"; mkdir -p "$R/scripts" "$R/.github/workflows" "$R/tet-network/ui/node_modules"
cp scripts/run_guards.sh scripts/run_guards.py "$R/scripts/"
printf 'floor\t0\n' > "$R/scripts/run_guards.census"   # the throwaway repo's own census: nothing excluded
printf 'jobs:\n' > "$R/.github/workflows/ci.yml"
printf 'node_modules/\n*.ignored\ntarget/\n' > "$R/.gitignore"
(cd "$R" && git init -q && git add scripts/run_guards.sh scripts/run_guards.py scripts/run_guards.census .github/workflows/ci.yml .gitignore \
  && git -c user.name=t -c user.email=t@t.invalid commit -qm init) || { echo "FAIL could not set up the test repo"; exit 1; }
RUNNER="$R/scripts/run_guards.sh"

# A red guard in the middle: exit 1, and the guard after it is never run.
printf '.\ttrue\n.\tsh -c "echo FAIL boom; exit 3"\n.\ttouch %s/after-red\n' "$W" > "$W/list1"
TET_GUARDS_LIST="$W/list1" bash "$RUNNER" > "$W/o1" 2>&1; rc=$?
if [ "$rc" = 1 ] && grep -q "^RED " "$W/o1" && grep -q "STOPPED at the first red guard" "$W/o1"; then pass "a red guard: exit 1, named, stopped"; else flunk "a red guard: exit 1, named, stopped" "rc=$rc $(cat "$W/o1")"; fi
if [ ! -e "$W/after-red" ]; then pass "the guard after a red one is not run"; else flunk "the guard after a red one is not run"; fi

# A red step's whole log is kept and its path printed: the line naming the failure may be far from the tail.
printf '.\tprintf "ERROR: %%s\\n" test_named; seq -f L%%g 1 40; exit 1\n' > "$W/list-log"
TMPDIR="$W" TET_GUARDS_LIST="$W/list-log" bash "$RUNNER" > "$W/o-log" 2>&1; rc=$?
kept=$(sed -n "s/^run_guards: the red step's whole log ([0-9]* lines) is kept at //p" "$W/o-log")
if [ "$rc" = 1 ] && ! grep -q 'L1$' "$W/o-log" && [ -f "$kept" ] && grep -qx L1 "$kept" && grep -qx L40 "$kept"; then
  pass "a red step's whole log is kept, and the output says where"; else flunk "a red step's whole log is kept, and the output says where" "rc=$rc kept=$kept $(cat "$W/o-log")"; fi
if grep -qx '     ERROR: test_named' "$W/o-log"; then pass "a red step's unittest ERROR line is printed (it names the test)"; else flunk "a red step's unittest ERROR line is printed (it names the test)" "$(cat "$W/o-log")"; fi

# All green: exit 0, every guard run.
printf '.\ttrue\n.\ttouch %s/ran-1\n.\ttouch %s/ran-2\n' "$W" "$W" > "$W/list2"
TET_GUARDS_LIST="$W/list2" bash "$RUNNER" > "$W/o2" 2>&1; rc=$?
if [ "$rc" = 0 ] && [ -e "$W/ran-1" ] && [ -e "$W/ran-2" ] && grep -q "all 3 guards green" "$W/o2"; then pass "all green: exit 0, all run"; else flunk "all green: exit 0, all run" "rc=$rc $(cat "$W/o2")"; fi

# A loop over branches with `&&` stops at the red one (the way scripts must call it).
pushed=0
for list in "$W/list2" "$W/list1" "$W/list2"; do
  TET_GUARDS_LIST="$list" bash "$RUNNER" > /dev/null 2>&1 || break
  pushed=$((pushed + 1))
done
if [ "$pushed" = 1 ]; then pass "a loop stops at the first branch with a red guard"; else flunk "a loop stops at the first branch with a red guard" "pushed=$pushed"; fi

# Nothing to run is not green.
: > "$W/empty"
TET_GUARDS_LIST="$W/empty" bash "$RUNNER" > "$W/o3" 2>&1; rc=$?
if [ "$rc" = 2 ]; then pass "no guards found: exit 2, not 0"; else flunk "no guards found: exit 2, not 0" "rc=$rc"; fi

# The real list is read from the workflows and is not empty. It is the runner's own plan
# (run_guards.py --plan: the census, then "plan<TAB>folder<TAB>step" for every step it would run), so
# this test can't drift from it.
listed=$(python3 scripts/run_guards.py "$PWD" target/release/tet-cli --plan | sed -n 's/^plan	//p')
named=$(python3 scripts/run_guards.py "$PWD" target/release/tet-cli --plan | sed -n 's/^excluded	//p')   # excluded by name, printed on every run
[ -n "$listed" ] || flunk "the runner's plan for the real workflows could be read" "$(python3 scripts/run_guards.py "$PWD" target/release/tet-cli --plan 2>&1 | tail -n 5)"
n=$(grep -c '^tet-network/ui' <<<"$listed")
if [ "$n" -gt 0 ]; then pass "ci.yml's ui job has $n guard steps for the runner"; else flunk "ci.yml's ui job has guard steps for the runner"; fi

# Every `node … scripts/<name>.mjs` step of the ui job reaches the runner, whatever its name: a
# guard named with a hyphen (verify-genesis-hash.mjs) was once silently left out locally.
missing=$(awk '/^  [A-Za-z0-9_-]+:[[:space:]]*$/ { job = $1; sub(":", "", job) } job == "ui" && /^[[:space:]]+run: node .*scripts\/[^ \/]+\.mjs/ { sub(/^[[:space:]]+run: /, ""); print }' .github/workflows/ci.yml \
  | while IFS= read -r step; do grep -qxF "tet-network/ui	$step" <<<"$listed" || echo "$step"; done)
if [ -z "$missing" ]; then pass "every ui-job guard step reaches the runner"; else flunk "every ui-job guard step reaches the runner" "left out: $missing"; fi

# The rust job's Python guard is picked up too (the machine notebook), and run from the root.
nb=$(grep -cxF ".	python3 tools/machine-notebook/test_notebook.py" <<<"$listed")
if [ "$nb" = 1 ]; then pass "ci.yml's rust job lists the machine notebook guard for the runner"; else flunk "ci.yml's rust job lists the machine notebook guard for the runner" "found $nb"; fi

# The rust job's node example step (the agent permit example) reaches the runner, from the root.
if grep -qxF ".	node tet-agent-sdk/examples/agent_permit_once.mjs" <<<"$listed"; then pass "the agent permit example reaches the runner, from the root"; else flunk "the agent permit example reaches the runner, from the root"; fi

# Untracked files: a guard that scans `git ls-files` (as try_privacy_guard does) cannot see a file
# that isn't committed, so the runner must not report green while one exists (2026-11-12).
SCAN="sh -c '! git ls-files -z | xargs -0 grep -l untraceable'"
printf '.\t%s\n.\ttouch %s/scan-ran\n' "$SCAN" "$W" > "$W/list-scan"
TET_GUARDS_LIST="$W/list-scan" bash "$RUNNER" > "$W/o5" 2>&1; rc=$?
if [ "$rc" = 0 ]; then pass "a clean repo: the scanning guard runs green"; else flunk "a clean repo: the scanning guard runs green" "rc=$rc $(cat "$W/o5")"; fi
rm -f "$W/scan-ran"
printf 'Messages are untraceable.\n' > "$R/page.html"
# The trap itself: run alone, the scanning guard is green although page.html holds the phrase.
if (cd "$R" && sh -c '! git ls-files -z | xargs -0 grep -l untraceable') > /dev/null 2>&1; then pass "control: the scan alone misses the untracked file (the false green)"; else flunk "control: the scan alone misses the untracked file (the false green)"; fi
TET_GUARDS_LIST="$W/list-scan" bash "$RUNNER" > "$W/o6" 2>&1; rc=$?
if [ "$rc" = 2 ] && grep -q "untracked files not scanned: page.html" "$W/o6" && grep -q "commit or stash first" "$W/o6"; then pass "an untracked file with a banned phrase: exit 2, named"; else flunk "an untracked file with a banned phrase: exit 2, named" "rc=$rc $(cat "$W/o6")"; fi
if [ ! -e "$W/scan-ran" ]; then pass "with untracked files no guard is run"; else flunk "with untracked files no guard is run"; fi
(cd "$R" && git add page.html && git -c user.name=t -c user.email=t@t.invalid commit -qm page)
TET_GUARDS_LIST="$W/list-scan" bash "$RUNNER" > "$W/o7" 2>&1; rc=$?
if [ "$rc" = 1 ] && grep -q "^RED " "$W/o7"; then pass "the same file committed: the scanning guard goes red"; else flunk "the same file committed: the scanning guard goes red" "rc=$rc $(cat "$W/o7")"; fi
(cd "$R" && git rm -q page.html && git -c user.name=t -c user.email=t@t.invalid commit -qm rm)
printf 'Messages are untraceable.\n' > "$R/notes.ignored"
TET_GUARDS_LIST="$W/list2" bash "$RUNNER" > "$W/o8" 2>&1; rc=$?
if [ "$rc" = 0 ]; then pass "an ignored file does not stop the run"; else flunk "an ignored file does not stop the run" "rc=$rc $(cat "$W/o8")"; fi

# Every single-line python3 or node step of ci.yml's rust, ui and wasm jobs reaches the runner,
# whatever folder it lives in.
# grep reads its whole input (no -q): under this file's pipefail, `grep -q` stopped at the first match
# and `cut` could then die of SIGPIPE (141), turning a listed step into a false "left out".
gaps=$(awk '/^  [A-Za-z0-9_-]+:[[:space:]]*$/ { job = $1; sub(":", "", job) } (job == "rust" || job == "ui" || job == "wasm") && /^[[:space:]]+run: (python3|node) / { sub(/^[[:space:]]+run: /, ""); sub(/[[:space:]]+$/, ""); print }' .github/workflows/ci.yml \
  | while IFS= read -r step; do printf '%s\n%s\n' "$listed" "$named" | cut -f2- | grep -xF -- "$step" > /dev/null || echo "$step"; done)
if [ -z "$gaps" ]; then pass "every single-line rust/ui/wasm step of ci.yml reaches the runner, or is excluded by name"; else flunk "every single-line rust/ui/wasm step of ci.yml reaches the runner, or is excluded by name" "left out: $gaps"; fi

# Every run step of the real ci.yml that reads a matrix value is excluded by name (so the green line
# counts it), never run with a guessed value.
mx=$(python3 -c 'import yaml
for j in (yaml.safe_load(open(".github/workflows/ci.yml")).get("jobs") or {}).values():
    for s in j.get("steps") or []:
        r = str(s.get("run", "")).strip()
        if "matrix." in r: print(r if "\n" not in r else s.get("name"))')
mgaps=$(while IFS= read -r step; do [ -z "$step" ] || cut -f2- <<<"$named" | grep -qxF -- "$step" || echo "$step"; done <<<"$mx")
if [ -n "$listed" ] && [ -n "$mx" ] && [ -z "$mgaps" ]; then pass "every matrix step of ci.yml is excluded by name ($(grep -c . <<<"$mx") found)"; else flunk "every matrix step of ci.yml is excluded by name" "left out: ${mgaps:-the plan could not be read, or no matrix step found}"; fi

# In a repo whose ci.yml has a demo step under prep/demos, the runner (reading ci.yml, no list
# override) runs that step.
mkdir -p "$R/prep/demos/x"
printf 'open(%s, "w").close()\n' "'$W/demo-ran'" > "$R/prep/demos/x/test_x.py"
printf 'jobs:\n  rust:\n    steps:\n      - name: a demo\n        run: python3 prep/demos/x/test_x.py\n' > "$R/.github/workflows/ci.yml"
(cd "$R" && git add prep/demos/x/test_x.py .github/workflows/ci.yml && git -c user.name=t -c user.email=t@t.invalid commit -qm demo)
bash "$RUNNER" > "$W/o9" 2>&1; rc=$?
if [ "$rc" = 0 ] && [ -e "$W/demo-ran" ] && grep -q "^ok   python3 prep/demos/x/test_x.py" "$W/o9"; then pass "a prep/demos step in ci.yml is run"; else flunk "a prep/demos step in ci.yml is run" "rc=$rc $(cat "$W/o9")"; fi

# A step in a folder the old parser did not take (it named such a step and stopped) is now run.
rm -f "$W/demo-ran"
mkdir -p "$R/elsewhere"; printf 'open(%s, "w").close()\n' "'$W/elsewhere-ran'" > "$R/elsewhere/check.py"
printf '      - name: elsewhere\n        run: python3 elsewhere/check.py\n' >> "$R/.github/workflows/ci.yml"
(cd "$R" && git add elsewhere/check.py .github/workflows/ci.yml && git -c user.name=t -c user.email=t@t.invalid commit -qm elsewhere)
bash "$RUNNER" > "$W/o10" 2>&1; rc=$?
if [ "$rc" = 0 ] && [ -e "$W/elsewhere-ran" ] && [ -e "$W/demo-ran" ] && grep -qF "ok   python3 elsewhere/check.py" "$W/o10"; then pass "a ci.yml step in any folder is run, named"; else flunk "a ci.yml step in any folder is run, named" "rc=$rc $(cat "$W/o10")"; fi

# A step is run however it is written: the workflows are read with a YAML parser, so spacing, tabs,
# quotes, flow maps, folded or literal blocks, anchors and odd job names all reach the run. Each case
# writes a ci.yml with one plain guard (so the list is never empty) and the guard under test, which
# leaves a mark when it runs.
printf 'open(%s, "w").close()\n' "'$W/form-ran'" > "$R/prep/demos/x/test_x.py"
printf 'pass\n' > "$R/prep/demos/x/test_plain.py"
form() {  # name, rust job header, step lines (printf %b), expected: run | stop
  rm -f "$W/form-ran"
  { printf 'jobs:\n%b\n    steps:\n      - name: plain\n        run: python3 prep/demos/x/test_plain.py\n' "$2"; printf '%b\n' "$3"; } > "$R/.github/workflows/ci.yml"
  (cd "$R" && git add prep/demos/x/test_x.py prep/demos/x/test_plain.py .github/workflows/ci.yml && git -c user.name=t -c user.email=t@t.invalid commit -qm "$1")
  bash "$RUNNER" > "$W/o-$1" 2>&1; rc=$?
  if [ "$4" = run ]; then
    if [ "$rc" = 0 ] && [ -e "$W/form-ran" ]; then pass "$1: the step is run"; else flunk "$1: the step is run" "rc=$rc $(cat "$W/o-$1")"; fi
  else
    # refuse: a file the YAML parser refuses is not read at all, so the run stops loudly
    if [ "$rc" = 2 ] && grep -q "does not parse" "$W/o-$1" && [ ! -e "$W/form-ran" ]; then pass "$1: the workflow does not parse: exit 2, nothing run"; else flunk "$1: the workflow does not parse: exit 2, nothing run" "rc=$rc $(cat "$W/o-$1")"; fi
  fi
}
mkdir -p "$W/stub"; printf '#!/bin/sh\nexec python3 "$@"\n' > "$W/stub/python3.12"; chmod +x "$W/stub/python3.12"
PATH_BEFORE_FORMS="$PATH"; PATH="$W/stub:$PATH"   # a python3.12 for the python-version case where none is installed
form dash-run        '  rust:'                '      - run: python3 prep/demos/x/test_x.py'                    run
form header-comment  '  rust:  # build, test' '      - name: a demo\n        run: python3 prep/demos/x/test_x.py' run
form two-spaces      '  rust:'                '      - name: a demo\n        run:  python3 prep/demos/x/test_x.py' run
form tab             '  rust:'                '      - name: a demo\n        run: python3\tprep/demos/x/test_x.py' refuse
form quoted          '  rust:'                '      - name: a demo\n        run: "python3 prep/demos/x/test_x.py"' run
form quoted-job      '  "rust":'              '      - name: a demo\n        run: python3 prep/demos/x/test_x.py' run
form space-job       '  rust :'               '      - name: a demo\n        run: python3 prep/demos/x/test_x.py' run
form flow-map        '  rust:'                '      - { name: a demo, run: python3 prep/demos/x/test_x.py }' run
form quoted-key      '  rust:'                '      - name: a demo\n        "run": python3 prep/demos/x/test_x.py' run
form python-version  '  rust:'                '      - name: a demo\n        run: python3.12 prep/demos/x/test_x.py' run
form folded          '  rust:'                '      - name: a demo\n        run: >-\n          python3\n          prep/demos/x/test_x.py' run
form literal-block   '  rust:'                '      - name: a demo\n        run: |\n          set -e\n          python3 prep/demos/x/test_x.py' run
form next-line       '  rust:'                '      - name: a demo\n        run:\n          python3 prep/demos/x/test_x.py' run
form dotted-name     '  rust:'                '      - name: a.demo v1.2\n        run: python3 prep/demos/x/test_x.py' run
form env-prefix      '  rust:'                '      - name: a demo\n        run: FOO=1 nice python3 prep/demos/x/test_x.py' run
form anchor-alias    '  rust:'                '      - name: a demo\n        run: &a python3 prep/demos/x/test_x.py\n      - name: again\n        run: *a' run
form other-job       '  rust:\n    steps:\n      - run: python3 prep/demos/x/test_plain.py\n  docker:' '      - name: a demo\n        run: python3 prep/demos/x/test_x.py' run
form job-comment     '  rust:\n    steps:\n      - run: python3 prep/demos/x/test_plain.py\n  "shell" :  # comment' '      - run: "python3 prep/demos/x/test_x.py"' run
PATH="$PATH_BEFORE_FORMS"

# --- The census: every run step of every push workflow is run, or named as excluded; else exit 2 ---
# commit the throwaway repo's workflows (and anything given) as they are now
commit() { local m="$1"; shift; (cd "$R" && git add -A .github scripts "$@" && git -c user.name=t -c user.email=t@t.invalid commit -qm "$m" --allow-empty) > /dev/null; }
census() { printf 'floor\t%s\n' "$1" > "$R/scripts/run_guards.census"; shift; [ $# = 0 ] || printf '%s\n' "$@" >> "$R/scripts/run_guards.census"; }
wf() { printf '%b\n' "$2" > "$R/.github/workflows/$1"; }
case_rc() {  # name, expected exit, a fixed string the output must hold, [file that must NOT exist]
  bash "$RUNNER" > "$W/oc" 2>&1; rc=$?
  if [ "$rc" = "$2" ] && grep -qF -- "$3" "$W/oc" && { [ -z "${4:-}" ] || [ ! -e "$4" ]; }; then pass "$1"; else flunk "$1" "rc=$rc $(tail -n 12 "$W/oc")"; fi
}
rm -f "$R/.github/workflows/"*; rm -f "$W/mark"
census 0
wf ci.yml 'on: push\njobs:\n  rust:\n    steps:\n      - run: python3 prep/demos/x/test_plain.py\n  shell:\n    steps:\n      - name: a shell-job guard\n        run: sh -c "echo FAIL shell job; exit 1"'
commit shelljob
case_rc "census: a red step in a job the runner never read before (shell) is run: exit 1" 1 "RED  sh -c \"echo FAIL shell job; exit 1\""
wf ci.yml 'on: push\njobs:\n  rust:\n    steps:\n      - name: a block\n        run: |\n          set -euo pipefail\n          echo FAIL block\n          false\n          touch '"$W"'/mark'
commit block
case_rc "census: a red multi-line block is run as bash -e: exit 1, named" 1 "RED  a block  (exit 1)" "$W/mark"
wf ci.yml 'on: push\njobs:\n  rust:\n    steps:\n      - run: python3 prep/demos/x/test_plain.py'
wf lint.yml 'on: [pull_request, push]\njobs:\n  lint:\n    steps:\n      - run: sh -c "echo FAIL other workflow; exit 1"'
wf nightly.yml 'on:\n  schedule:\n    - cron: "0 3 * * *"\njobs:\n  n:\n    steps:\n      - run: sh -c "exit 1"'
commit second
case_rc "census: a red step in a second push workflow is run: exit 1; a scheduled-only workflow is not counted" 1 "push workflows, 2 run steps"
rm -f "$R/.github/workflows/lint.yml" "$R/.github/workflows/nightly.yml"
wf ci.yml 'on: push\njobs:\n  rust:\n    steps:\n      - run: python3 prep/demos/x/test_plain.py\n      - name: needs CI\n        run: touch '"$W"'/mark'
census 2 "$(printf 'exclude\tci.yml\trust\tneeds CI\tfor this test')"
commit excluded
case_rc "census: an excluded step is not run and is named with its reason" 0 "excl ci.yml:rust: needs CI  (for this test)" "$W/mark"
if grep -qF "1 excluded by name above" "$W/oc"; then pass "census: the green line counts the excluded step"; else flunk "census: the green line counts the excluded step" "$(tail -n 3 "$W/oc")"; fi
census 3 "$(printf 'exclude\tci.yml\trust\tneeds CI\tfor this test')"
commit floor
case_rc "census: fewer run steps than the floor: exit 2, nothing run" 2 "fewer than the floor of 3" "$W/mark"
census 2 "$(printf 'exclude\tci.yml\trust\tneeds CI\tfor this test')" "$(printf 'exclude\tci.yml\trust\tgone\tstale')"
commit stale
case_rc "census: an exclusion that names no step: exit 2" 2 "which is not a run step of a push workflow" "$W/mark"
census 0
wf ci.yml 'on: push\njobs:\n  ui:\n    steps:\n      - run: touch '"$W"'/mark\n      - name: install\n        run: |\n          # npm ci in a comment is not a command\n          cd . && npm ci --ignore-scripts'
commit unsafe
case_rc "census: a step that would install and is not excluded: exit 2, named, nothing run" 2 "ci.yml:ui: install: it would install, build or reach the network" "$W/mark"
# shellcheck disable=SC2016  # the step text is written as CI would see it; the step expands it
wf ci.yml 'on: push\njobs:\n  ui:\n    steps:\n      - name: expr\n        run: echo ${{ github.sha }}'
commit expr
case_rc "census: a CI expression the run cannot evaluate: exit 2, named" 2 "ci.yml:ui: expr: it uses a CI expression"
# A step of a matrix job (one run per OS) is never guessed: unnamed it stops the run; named it is
# excluded, printed with its reason and counted; a misspelled name stops the run too.
# shellcheck disable=SC2016  # the step text is written as CI would see it
wf ci.yml 'on: push\njobs:\n  rust:\n    steps:\n      - run: python3 prep/demos/x/test_plain.py\n  fz:\n    strategy:\n      matrix:\n        os: [macos-latest, windows-latest]\n        include:\n          - os: macos-latest\n            py: python3\n    runs-on: ${{ matrix.os }}\n    steps:\n      - name: per os\n        run: ${{ matrix.py }} -c 0; touch '"$W"'/mark'
commit matrix
case_rc "census: a matrix step not named in the census: exit 2, named, nothing run" 2 "ci.yml:fz: per os: it uses a CI expression" "$W/mark"
census 2 "$(printf 'exclude\tci.yml\tfz\tper os\tCI only: one run per OS')"
commit matrixok
case_rc "census: a matrix step named in the census is not run, and is named with its reason" 0 "excl ci.yml:fz: per os  (CI only: one run per OS)" "$W/mark"
if grep -qF "1 excluded by name above" "$W/oc"; then pass "census: the green line counts the excluded matrix step"; else flunk "census: the green line counts the excluded matrix step" "$(tail -n 3 "$W/oc")"; fi
census 2 "$(printf 'exclude\tci.yml\tfz\tper  os\tCI only: one run per OS')"
commit matrixtypo
case_rc "census: a misspelled matrix step name: exit 2, the line named, nothing run" 2 "names ci.yml:fz: 'per  os', which is not a run step" "$W/mark"
census 0

# --- A step that skips part of itself, or whose tool is missing, is never green ---
# shellcheck disable=SC2016  # the step text is written as CI would see it; the step expands it
wf ci.yml 'on: push\njobs:\n  rust:\n    steps:\n      - name: needs a variable\n        run: |\n          if [ -z "${NOT_SET_HERE:-}" ]; then echo "skip R0 the real check (NOT_SET_HERE is not set)"; exit 0; fi\n          echo FAIL ran; exit 1'
commit skipvar
case_rc "a green step that skips for a missing variable: exit 2, not 0" 2 "SKIP needs a variable"
census 0 "$(printf 'skip-ok\tci.yml\trust\tneeds a variable\t^skip R0 \tcovered elsewhere, for this test')"
commit skipok
case_rc "a skip named in the census: green, and the skip is printed with its reason" 0 "skip named in the census: skip R0 the real check (NOT_SET_HERE is not set)  (covered elsewhere, for this test)"
# A skip-ok line that ends in "only on <system>" excuses the skip on that system only. The system is
# faked both ways (platform.system() replaced before the runner starts), so these cases mean the same
# on the Mac and on Linux CI.
mkdir -p "$W/as-Linux" "$W/as-Darwin"
# The fake shadows the interpreter's own sitecustomize (Homebrew's is what adds its site-packages, and
# with it PyYAML), so after faking the system it runs the next sitecustomize on sys.path, as if it were
# not there. Only these cases put it on PYTHONPATH; the runner itself is not changed.
for os_name in Linux Darwin; do
  cat > "$W/as-$os_name/sitecustomize.py" <<EOF_FAKE
import platform
platform.system = lambda: "$os_name"
import importlib.machinery, importlib.util, os, sys
_here = os.path.dirname(os.path.abspath(__file__))
_rest = [p for p in sys.path if os.path.abspath(p or os.curdir) != _here]
_spec = importlib.machinery.PathFinder.find_spec("sitecustomize", _rest)
if _spec is not None and _spec.loader is not None:
    _spec.loader.exec_module(importlib.util.module_from_spec(_spec))
EOF_FAKE
done
census 0 "$(printf 'skip-ok\tci.yml\trust\tneeds a variable\t^skip R0 \tcovered elsewhere, for this test\tonly on Linux')"
commit skipoklinux
PYTHONPATH="$W/as-Linux" case_rc "a Linux-only skip line, run as Linux: green, the skip printed with its reason and its condition" 0 "skip named in the census: skip R0 the real check (NOT_SET_HERE is not set)  (covered elsewhere, for this test; only on Linux)"
PYTHONPATH="$W/as-Darwin" case_rc "the same Linux-only skip line, run as Darwin: the skip is not excused, exit 2" 2 "SKIP needs a variable"
census 0 "$(printf 'skip-ok\tci.yml\trust\tneeds a variable\t^skip R0 \tcovered elsewhere, for this test\tonly on macOS')"
commit skipokbados
case_rc "a skip line whose condition is not a system platform.system() names: exit 2, the line named" 2 "line 2: its last field 'only on macOS' is not"
# The real census: lines A (two-party sketch) and B (product folder, chflags) excuse their step's skip
# on Linux, and never on the Mac. Read from the runner's own plan, which lists each excused skip.
B_STEP="python3 prep/demos/product-folder-v0/test_tet_operator.py"; A_STEP="python3 prep/demos/two-party-v0/test_twoparty.py"
plan_linux=$(PYTHONPATH="$W/as-Linux" python3 scripts/run_guards.py "$PWD" target/release/tet-cli --plan | sed -n 's/^skip-ok	//p')
plan_darwin=$(PYTHONPATH="$W/as-Darwin" python3 scripts/run_guards.py "$PWD" target/release/tet-cli --plan | sed -n 's/^skip-ok	//p')
if printf '%s\n' "$plan_linux" | grep -F -- "$B_STEP	" > /dev/null && printf '%s\n' "$plan_linux" | grep -F -- "$A_STEP	" > /dev/null; then pass "the real census excuses the product-folder and two-party skips on Linux"; else flunk "the real census excuses the product-folder and two-party skips on Linux" "$plan_linux"; fi
if ! printf '%s\n' "$plan_darwin" | grep -F -- "$B_STEP	" > /dev/null; then pass "the real census never excuses the product-folder (chflags) skip on Darwin"; else flunk "the real census never excuses the product-folder (chflags) skip on Darwin" "$plan_darwin"; fi
if ! printf '%s\n' "$plan_darwin" | grep -F -- "$A_STEP	" > /dev/null; then pass "the real census never excuses the two-party sketch skip on Darwin"; else flunk "the real census never excuses the two-party sketch skip on Darwin" "$plan_darwin"; fi
# The same cases with a python whose own sitecustomize adds the folder that holds PyYAML, as Homebrew's
# python does (its sitecustomize, in the standard library's folder, adds /opt/homebrew/lib/pythonX.Y/
# site-packages). The fake above sits first on PYTHONPATH and must not hide that one: if it did, PyYAML
# would vanish and every case would stop at "python3 has no PyYAML" (exit 2) instead of reaching the
# census. Here "python3" is a wrapper that plays Homebrew: a venv without the system's or the user's
# packages, with a folder holding its own sitecustomize.py placed on sys.path after the caller's
# PYTHONPATH (where Homebrew's sits), so PyYAML is reachable only through that sitecustomize.
HB="$W/homebrew-like"; HB_SITE="$W/homebrew-like-site"; HB_SC="$W/homebrew-like-sitecustomize"
mkdir -p "$HB/bin" "$HB_SITE" "$HB_SC"
yaml_dir=$(python3 -c 'import os, yaml; print(os.path.dirname(yaml.__file__))' 2>/dev/null)
hb_made=0
if [ -n "$yaml_dir" ] && python3 -m venv --without-pip "$HB/venv" > /dev/null 2>&1 && cp -R "$yaml_dir" "$HB_SITE/yaml"; then
  printf 'import sys\nsys.path.append(%s)\n' "'$HB_SITE'" > "$HB_SC/sitecustomize.py"
  # shellcheck disable=SC2016  # $PYTHONPATH and $@ belong to the wrapper's own shell, not this one
  printf '#!/bin/sh\nPYTHONPATH="${PYTHONPATH:+$PYTHONPATH:}%s" exec "%s" "$@"\n' "$HB_SC" "$HB/venv/bin/python3" > "$HB/bin/python3"
  chmod +x "$HB/bin/python3" && hb_made=1
fi
hb_yaml=$([ "$hb_made" = 1 ] && "$HB/bin/python3" -c 'import yaml; print(yaml.__file__)' 2>&1)
if [ "$hb_made" = 1 ] && [ "${hb_yaml#"$HB_SITE"/}" != "$hb_yaml" ]; then pass "the Homebrew-like python finds PyYAML only through its own sitecustomize"; else flunk "the Homebrew-like python finds PyYAML only through its own sitecustomize" "made=$hb_made yaml_dir=$yaml_dir yaml=$hb_yaml"; fi
census 0 "$(printf 'skip-ok\tci.yml\trust\tneeds a variable\t^skip R0 \tcovered elsewhere, for this test\tonly on Linux')"
commit skipoklinux2
PATH="$HB/bin:$PATH" PYTHONPATH="$W/as-Linux" case_rc "with a Homebrew-like python: the Linux-only skip line, run as Linux, is green" 0 "skip named in the census: skip R0 the real check (NOT_SET_HERE is not set)  (covered elsewhere, for this test; only on Linux)"
PATH="$HB/bin:$PATH" PYTHONPATH="$W/as-Darwin" case_rc "with a Homebrew-like python: the same line, run as Darwin, stops at the skip (exit 2), not at PyYAML" 2 "SKIP needs a variable"
# Each plan must run (exit 0, a header line) before what it lacks can mean anything: a plan that
# died at PyYAML lists no excused skip, and "never excuses on Darwin" would then pass by itself.
hb_plan_l=$(PYTHONPATH="$W/as-Linux" "$HB/bin/python3" scripts/run_guards.py "$PWD" target/release/tet-cli --plan 2>&1); hb_rc_l=$?
hb_plan_d=$(PYTHONPATH="$W/as-Darwin" "$HB/bin/python3" scripts/run_guards.py "$PWD" target/release/tet-cli --plan 2>&1); hb_rc_d=$?
hb_ok_l=$(printf '%s\n' "$hb_plan_l" | sed -n 's/^skip-ok	//p'); hb_ok_d=$(printf '%s\n' "$hb_plan_d" | sed -n 's/^skip-ok	//p')
if [ "$hb_rc_l" = 0 ] && printf '%s\n' "$hb_ok_l" | grep -F -- "$B_STEP	" > /dev/null && printf '%s\n' "$hb_ok_l" | grep -F -- "$A_STEP	" > /dev/null; then pass "with a Homebrew-like python: the real census excuses both skips on Linux"; else flunk "with a Homebrew-like python: the real census excuses both skips on Linux" "rc=$hb_rc_l $(printf '%s\n' "$hb_plan_l" | tail -n 3)"; fi
if [ "$hb_rc_d" = 0 ] && printf '%s\n' "$hb_plan_d" | grep -v '^skip-ok	' > /dev/null && ! printf '%s\n' "$hb_ok_d" | grep -F -e "$B_STEP	" -e "$A_STEP	" > /dev/null; then pass "with a Homebrew-like python: the plan runs as Darwin and excuses neither skip"; else flunk "with a Homebrew-like python: the plan runs as Darwin and excuses neither skip" "rc=$hb_rc_d $(printf '%s\n' "$hb_plan_d" | tail -n 3)"; fi
census 0
printf 'import unittest\nclass T(unittest.TestCase):\n    @unittest.skipUnless(False, "no tool")\n    def test_a(self): pass\nunittest.main()\n' > "$R/prep/demos/x/test_skipunless.py"
wf ci.yml 'on: push\njobs:\n  rust:\n    steps:\n      - run: python3 prep/demos/x/test_skipunless.py'
commit skipunittest prep/demos/x/test_skipunless.py
case_rc "a unittest file whose test is skipped: exit 2, not 0" 2 "SKIP python3 prep/demos/x/test_skipunless.py"
wf ci.yml 'on: push\njobs:\n  shell:\n    steps:\n      - run: no-such-tool-for-run-guards --check && touch '"$W"'/mark'
commit notool
case_rc "a step whose tool is missing (exit 127): exit 2, not 1 or 0" 2 "a command was not found (exit 127)" "$W/mark"
printf '.\tcat > /dev/null\n.\tsh -c "echo FAIL after stdin; exit 4"\n' > "$W/list-stdin"
wf ci.yml 'on: push\njobs: {}'
commit stdin
TET_GUARDS_LIST="$W/list-stdin" bash "$RUNNER" > "$W/oc" 2>&1; rc=$?
if [ "$rc" = 1 ] && grep -qF 'RED  sh -c "echo FAIL after stdin; exit 4"' "$W/oc"; then pass "a guard that reads stdin cannot eat the guards after it"; else flunk "a guard that reads stdin cannot eat the guards after it" "rc=$rc $(tail -n 5 "$W/oc")"; fi
# The case above passes whatever the runner does when this test's own stdin is already closed (as
# it is under CI and most harnesses), so here the runner is handed stdin that carries a line: a
# guard must still see none.
# shellcheck disable=SC2016  # $x belongs to the listed guard's shell, not this one
printf '.\tif read -r x; then echo "FAIL the guard read stdin: $x"; exit 5; fi\n.\tsh -c "echo FAIL after stdin; exit 4"\n' > "$W/list-stdin-open"
printf 'a line on the runner'"'"'s stdin\n' | TET_GUARDS_LIST="$W/list-stdin-open" bash "$RUNNER" > "$W/oc" 2>&1; rc=$?
if [ "$rc" = 1 ] && grep -qF 'RED  sh -c "echo FAIL after stdin; exit 4"' "$W/oc" && grep -qF 'ok   if read -r x' "$W/oc"; then pass "a guard gets no stdin, even when the runner has some"; else flunk "a guard gets no stdin, even when the runner has some" "rc=$rc $(tail -n 5 "$W/oc")"; fi

# --- The commit is checked, not the tree: a red commit with a fix only in the tree is exit 2 ---
printf 'raise SystemExit("FAIL red at the commit")\n' > "$R/prep/demos/x/test_red.py"
wf ci.yml 'on: push\njobs:\n  rust:\n    steps:\n      - run: python3 prep/demos/x/test_red.py'
commit redcommit prep/demos/x/test_red.py
case_rc "control: the red commit is red" 1 "RED  python3 prep/demos/x/test_red.py"
fixed() { printf 'pass\n' > "$R/prep/demos/x/test_red.py"; }
restore() { (cd "$R" || exit; git update-index --no-skip-worktree prep/demos/x/test_red.py; git update-index --no-assume-unchanged prep/demos/x/test_red.py; git reset -q --hard; rm -f .git/info/exclude sub/.gitignore sub/test_hidden.py; rmdir sub 2>/dev/null); true; }
fixed; case_rc "a fix only in the tree (not staged): exit 2" 2 "the working tree differs from the commit"; restore
fixed; (cd "$R" && git add prep/demos/x/test_red.py); case_rc "a fix only in the index (staged, not committed): exit 2" 2 "the working tree differs from the commit"; restore
fixed; (cd "$R" && git update-index --skip-worktree prep/demos/x/test_red.py); case_rc "a fix hidden by skip-worktree: exit 2" 2 "marked skip-worktree or assume-unchanged"; restore
fixed; (cd "$R" && git update-index --assume-unchanged prep/demos/x/test_red.py); case_rc "a fix hidden by assume-unchanged: exit 2" 2 "marked skip-worktree or assume-unchanged"; restore
wf ci.yml 'on: push\njobs:\n  rust:\n    steps:\n      - run: python3 prep/demos/x/test_plain.py\n      - run: python3 sub/test_hidden.py'
commit hiddenstep
mkdir -p "$R/sub"; printf 'pass\n' > "$R/sub/test_hidden.py"; printf 'sub/test_hidden.py\n' > "$R/.git/info/exclude"
case_rc "a guard file hidden by .git/info/exclude (CI has no such file): exit 2" 2 "untracked files not scanned: sub/test_hidden.py"; restore
mkdir -p "$R/sub"; printf 'pass\n' > "$R/sub/test_hidden.py"; printf '*\n' > "$R/sub/.gitignore"
case_rc "a guard file hidden by an untracked .gitignore that hides itself: exit 2" 2 "untracked files not scanned: sub/.gitignore"; restore
(cd "$R" && git rm -q sub/test_hidden.py 2>/dev/null); wf ci.yml 'on: push\njobs:\n  rust:\n    steps:\n      - run: python3 prep/demos/x/test_plain.py'
fixed; commit fixedcommit prep/demos/x/test_red.py
case_rc "control: the same fix committed: green" 0 "all 1 guards green"

# --- tet-cli must be newer than the last commit that touched its sources ---
mkdir -p "$R/tet-cli/src" "$R/core/src" "$R/target/release"
printf '[package]\nname = "tet-cli"\n[dependencies]\ncore = { path = "../core" }\n' > "$R/tet-cli/Cargo.toml"
printf '[package]\nname = "core"\n' > "$R/core/Cargo.toml"; printf '// v1\n' > "$R/core/src/lib.rs"
: > "$R/Cargo.lock"; printf '[workspace]\n' > "$R/Cargo.toml"
printf '#!/bin/sh\necho tet-cli\n' > "$R/target/release/tet-cli"; chmod +x "$R/target/release/tet-cli"
# shellcheck disable=SC2016  # the step text is written as CI would see it; the step expands it
wf ci.yml 'on: push\njobs:\n  rust:\n    steps:\n      - name: uses tet-cli\n        env:\n          TET_CLI: target/debug/tet-cli\n        run: |\n          "$TET_CLI" > /dev/null\n          touch '"$W"'/mark'
commit clisources tet-cli core Cargo.lock Cargo.toml
touch -t 200101010000 "$R/target/release/tet-cli"
case_rc "a tet-cli older than the last commit that touched its sources: exit 2, nothing run" 2 "was built before commit" "$W/mark"
touch "$R/target/release/tet-cli"
case_rc "control: a tet-cli built after that commit: the step runs with it" 0 "ok   uses tet-cli"
sleep 1; printf '// v2\n' > "$R/core/src/lib.rs"; commit coredep core   # built (touched above) before this commit, after every other
case_rc "a commit to a crate tet-cli uses by path makes the old tet-cli stale: exit 2" 2 "was built before commit"
rm -f "$R/target/release/tet-cli"
case_rc "no tet-cli for a step that needs one: exit 2, not a red step" 2 "does not exist; build tet-cli"
# Only a change that reaches tet-cli's build makes it stale. Each case: build (touch), wait, commit one
# change, run. Not stale: a script under tet-cli/, a crate's README, a file only a `#[cfg(test)] mod`
# file includes. Stale: a file src/ includes from outside the crate, any file of a crate with a build.rs.
built() { printf '#!/bin/sh\necho tet-cli\n' > "$R/target/release/tet-cli"; chmod +x "$R/target/release/tet-cli"; sleep 1; }
mkdir -p "$R/tet-cli/scripts" "$R/assets" "$R/gen/guest"
printf '#[cfg(test)]\nmod tests;\nconst P: &str = include_str!(\n    "../../assets/page.js");\n' > "$R/core/src/lib.rs"
printf 'const R: &str = include_str!("../../README.md");\n' > "$R/core/src/tests.rs"
printf '[package]\nname = "tet-cli"\n[dependencies]\ncore = { path = "../core" }\ngen = { path = "../gen" }\n' > "$R/tet-cli/Cargo.toml"
printf '[package]\nname = "gen"\n' > "$R/gen/Cargo.toml"; printf 'fn main() {}\n' > "$R/gen/build.rs"; printf 'g1\n' > "$R/gen/guest/data.txt"
printf 'p1\n' > "$R/assets/page.js"; printf 'r1\n' > "$R/README.md"; printf 'echo 1\n' > "$R/tet-cli/scripts/x.sh"; printf 'c1\n' > "$R/core/README.md"
commit cliinputs tet-cli core gen assets README.md
built; printf 'echo 2\n' > "$R/tet-cli/scripts/x.sh"; printf 'c2\n' > "$R/core/README.md"; commit cliscript tet-cli core
case_rc "a commit to a script under tet-cli/ and a crate's README only: tet-cli is not stale, the step runs" 0 "ok   uses tet-cli"
built; printf 'r2\n' > "$R/README.md"; commit clitestinc README.md
case_rc "a commit to a file only a #[cfg(test)] mod file includes: tet-cli is not stale" 0 "ok   uses tet-cli"
built; printf 'p2\n' > "$R/assets/page.js"; commit cliinclude assets
case_rc "a commit to a file src/ includes from outside its crate makes tet-cli stale: exit 2" 2 "was built before commit"
built; printf 'g2\n' > "$R/gen/guest/data.txt"; commit cligen gen
case_rc "a commit to any file of a crate with a build.rs makes tet-cli stale: exit 2" 2 "was built before commit"
printf 'const P: &str = include_str!(concat!("a", ".js"));\n' > "$R/core/src/lib.rs"; commit clinonlit core; sleep 1; built
case_rc "an include_str! whose file is not a plain string: exit 2, its file named" 2 "core/src/lib.rs has an include_str!"
printf '#[cfg(test)]\nmod tests;\n' > "$R/core/src/lib.rs"; printf 'pub mod tests;\n' > "$R/core/src/main.rs"; commit clibothmod core
built; printf 'r3\n' > "$R/README.md"; commit clibothinc README.md
case_rc "a file declared #[cfg(test)] in one place and plainly in another counts: its include makes tet-cli stale" 2 "was built before commit"
rm -rf "$R/tet-cli" "$R/core" "$R/gen" "$R/assets" "$R/README.md" "$R/target" "$R/Cargo.lock" "$R/Cargo.toml"; (cd "$R" && git add -A tet-cli core gen assets README.md Cargo.lock Cargo.toml && git -c user.name=t -c user.email=t@t.invalid commit -qm rmcli)

# TET_CLI reaches every step in the form CI hands it: to a step run from the root, relative to the
# repository root, whether the caller gives an absolute path, a path relative to where it stands, or
# none; to a step run from tet-network/ui, not at all. A binary outside the
# repository stops the run (exit 2) and no step is run.
printf 'jobs:\n' > "$R/.github/workflows/ci.yml"   # no ci.yml step of its own: only the list runs
(cd "$R" && git add .github/workflows/ci.yml && git -c user.name=t -c user.email=t@t.invalid commit -qm cli)
# shellcheck disable=SC2016  # $TET_CLI is expanded by the step, not here
printf '.\tprintf %%s "$TET_CLI" > %s/cli-seen\n' "$W" > "$W/list-cli"
# shellcheck disable=SC2016  # expanded by the step
printf 'tet-network/ui\tprintf %%s "${TET_CLI-unset}" > %s/cli-seen\n' "$W" > "$W/list-cli-ui"
cli_case() {  # name, expected TET_CLI in the step, command...
  local name="$1" want="$2"; shift 2
  rm -f "$W/cli-seen"
  "$@" > "$W/o-cli" 2>&1; rc=$?
  seen=$(cat "$W/cli-seen" 2>/dev/null)
  if [ "$rc" = 0 ] && [ "$seen" = "$want" ]; then pass "$name: a step receives TET_CLI=$want"; else flunk "$name: a step receives TET_CLI=$want" "rc=$rc seen=$seen $(cat "$W/o-cli")"; fi
}
cli_case "an absolute TET_CLI" target/debug/tet-cli env TET_GUARDS_LIST="$W/list-cli" TET_CLI="$R/target/debug/tet-cli" bash "$RUNNER"
# shellcheck disable=SC2016  # expanded by sh -c
cli_case "a TET_CLI relative to the caller" target/debug/tet-cli sh -c 'cd "$1/scripts" && TET_GUARDS_LIST="$2" TET_CLI=../target/debug/tet-cli bash "$3"' x "$R" "$W/list-cli" "$RUNNER"
cli_case "no TET_CLI" target/release/tet-cli env -u TET_CLI TET_GUARDS_LIST="$W/list-cli" bash "$RUNNER"
cli_case "a step run from tet-network/ui (ci.yml's ui job sets none)" unset env TET_GUARDS_LIST="$W/list-cli-ui" TET_CLI="$R/target/debug/tet-cli" bash "$RUNNER"
rm -f "$W/cli-seen"
TET_GUARDS_LIST="$W/list-cli" TET_CLI="$W/elsewhere/tet-cli" bash "$RUNNER" > "$W/o-cli" 2>&1; rc=$?
if [ "$rc" = 2 ] && grep -q "TET_CLI names a file outside the repository" "$W/o-cli" && [ ! -e "$W/cli-seen" ]; then pass "a TET_CLI outside the repository: exit 2, nothing run"; else flunk "a TET_CLI outside the repository: exit 2, nothing run" "rc=$rc $(cat "$W/o-cli")"; fi

# The result does not depend on the caller's TET_CLI: this whole test, run again with one in its
# environment (the form a developer exports for the demo steps), passes as it does without one.
if [ "$inner" = 0 ]; then
  TET_CLI=target/debug/tet-cli bash scripts/run_guards.test.sh --inner > "$W/o-inner" 2>&1; rc=$?
  if [ "$rc" = 0 ] && [ "$(tail -n 1 "$W/o-inner")" = "all passed" ] && ! grep -q '^FAIL' "$W/o-inner"; then pass "the whole test passes with a TET_CLI in the caller's environment"; else flunk "the whole test passes with a TET_CLI in the caller's environment" "rc=$rc $(grep '^FAIL' "$W/o-inner" | head -n 3)"; fi
fi

if [ "$(kept_outside)" = "$kept_before" ]; then pass "the test's red runs leave no kept log in the caller's temp folder"; else flunk "the test's red runs leave no kept log in the caller's temp folder" "$kept_before before, $(kept_outside) after, in $OUTER_TMP"; fi

if [ "$ran" -ne "$expected" ]; then echo "expected $expected cases, ran $ran"; exit 1; fi
if [ "$failed" -eq 0 ]; then echo "all passed"; exit 0; else echo "$failed FAILED"; exit 1; fi
