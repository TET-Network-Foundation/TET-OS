#!/usr/bin/env bash
# Run every guard CI runs, in CI's order, and stop at the first red one.
#
#   bash scripts/run_guards.sh            # from anywhere; checks the repository this script is in
#   bash scripts/run_guards.sh && git push
#
# What is run: every step with a `run:` in every workflow under .github/workflows that runs on a
# push or a pull request, read with a YAML parser (scripts/run_guards.py), however the step is
# spelled. A step is run here, or it is named in scripts/run_guards.census as excluded with its
# reason and printed by name on every run. Nothing is left out without a word: a step that cannot
# run here as written (it installs, builds or reaches the network, or uses a CI expression) and is
# not excluded by name stops the run (exit 2), and so does a census below the floor in that file.
# Each step runs as CI runs it: bash -eo pipefail, its working-directory, its env, stdin closed.
#
# What is checked is the commit: a run with a tracked change (staged or not, or hidden by
# skip-worktree / assume-unchanged) or an untracked file (also one hidden by .git/info/exclude, a
# global ignore file or an untracked .gitignore) is not run: exit 2. Commit first, then run.
#
# TET_CLI: a step whose env sets TET_CLI (as ci.yml's rust job does) gets the tet-cli path relative
# to the repository root (absolute where CI gives an absolute one); that binary must exist and be
# newer than the last commit that changed a path reaching its build, else exit 2. Those paths, for
# tet-cli and each crate it uses by path: Cargo.toml and src/ (the whole folder for a crate with a
# build.rs), every file a non-test .rs file there includes, and the workspace's Cargo.toml,
# Cargo.lock, .cargo/ and rust-toolchain(.toml); not, say, a script under tet-cli/ or a README
# (tet_cli_sources in scripts/run_guards.py).
# Default target/release/tet-cli; a caller's TET_CLI (absolute, or relative to where it was started)
# is turned into that form; a binary outside the repository is exit 2.
#
# A green step that prints that it skipped part of itself (`skip …`, unittest's `skipped=`) is exit 2,
# unless that skip is named in scripts/run_guards.census with its reason. A command not found
# (exit 127) is exit 2.
#
# A red step's whole log is kept in the system temp folder, and the run prints where.
#
# Exit codes: 0 every step not excluded by name ran green · 1 a guard is red (it stops there: the
# guards after it are NOT run) · 2 the guards couldn't be run as CI runs them (see above; also no
# node_modules, no ci.yml, no python3 or PyYAML). Never 0 unless all ran green.
#
# Not judged: a step's `if:` (all run, as on a commit that changes code), `continue-on-error`, what an
# action (`uses:`) does, and whether tet-cli is a debug or a release build.
#
# CLAUDE.md: "A push never happens while any guard is red." A loop over branches runs this per branch
# and stops at the first non-zero exit.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CI="$ROOT/.github/workflows/ci.yml"
UI="$ROOT/tet-network/ui"
[ -f "$CI" ] || { echo "run_guards: no $CI" >&2; exit 2; }
[ -d "$UI/node_modules" ] || { echo "run_guards: $UI/node_modules is missing; run npm ci --ignore-scripts there first" >&2; exit 2; }

# The commit is what is pushed, so the commit is what is checked: a run whose tree differs from it is
# not run. Guards that scan the repository read `git ls-files`, so an untracked file is not checked
# at all: on 2026-11-12 four new guards each reported "all green" while their own file was
# untracked. A tracked change is the other half: a red commit with a fix only in the tree ran green.
# A caller's GIT_DIR and friends would point git at another repository; they are dropped.
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_COMMON_DIR
g() { git -C "$ROOT" -c core.excludesFile=/dev/null "$@"; }
top=$(g rev-parse --show-toplevel 2>/dev/null) || { echo "run_guards: $ROOT is not a git checkout git can read; cannot tell what the commit holds" >&2; exit 2; }
[ "$(cd "$top" && pwd -P)" = "$(cd "$ROOT" && pwd -P)" ] || { echo "run_guards: $ROOT is inside another checkout ($top)" >&2; exit 2; }
changed=$(g status --porcelain=v1 --untracked-files=no --ignore-submodules=none) || { echo "run_guards: git status failed" >&2; exit 2; }
flagged=$(g ls-files -v | grep -E '^([a-z]|S) ' | cut -c3-) || [ $? = 1 ] || { echo "run_guards: git ls-files failed" >&2; exit 2; }
if [ -n "$changed$flagged" ]; then
  echo "run_guards: the working tree differs from the commit; the guards would check files that are not in it:" >&2
  { [ -z "$changed" ] || printf '%s\n' "$changed"; [ -z "$flagged" ] || printf '%s  (marked skip-worktree or assume-unchanged)\n' "$flagged"; } | head -20 | sed 's/^/  /' >&2
  echo "run_guards: commit or stash first" >&2
  exit 2
fi
# Untracked: only the committed .gitignore files decide what is ignored, not .git/info/exclude or a
# global ignore file; and an untracked .gitignore (which can hide itself) counts as untracked.
untracked=$(g ls-files --others --exclude-per-directory=.gitignore) || { echo "run_guards: git ls-files failed" >&2; exit 2; }
hidden=$(g ls-files --others --ignored --directory --exclude-per-directory=.gitignore) || { echo "run_guards: git ls-files failed" >&2; exit 2; }
hidden=$(printf '%s\n' "$hidden" | grep -E '(^|/)\.gitignore$' || true)
untracked=$(printf '%s\n%s\n' "$untracked" "$hidden" | sed '/^$/d')
if [ -n "$untracked" ]; then
  n=$(printf '%s\n' "$untracked" | wc -l | tr -d ' ')
  list=$(printf '%s\n' "$untracked" | head -20 | tr '\n' ' ')
  [ "$n" -gt 20 ] && list="$list(and $((n - 20)) more)"
  echo "run_guards: untracked files not scanned: $list; commit or stash first" >&2
  exit 2
fi
# The Python guards must not leave __pycache__ behind, which would stop the next run.
export PYTHONDONTWRITEBYTECODE=1

# tet-cli, in the form CI hands it: to a step whose env sets TET_CLI (ci.yml's rust job:
# `TET_CLI: target/debug/tet-cli`), a path relative to the repository root, or absolute where CI's
# value is absolute; to other steps, none. (A TET_GUARDS_LIST line run from the root gets the relative
# form, one run from another folder none.) A step that starts a subprocess in another folder must
# make that path absolute itself; the relative form is handed so that this is tested. TET_CLI from
# the caller (absolute, or relative to the folder this was started in) or the default
# target/release/tet-cli is turned into that form. A binary outside the repository has no such form:
# the run stops (exit 2) rather than hand the steps another one.
cli="${TET_CLI:-$ROOT/target/release/tet-cli}"
case "$cli" in /*) ;; *) cli="$PWD/$cli" ;; esac
if cli_dir=$(cd "$(dirname "$cli")" 2>/dev/null && pwd -P); then
  cli="$cli_dir/$(basename "$cli")"
else  # its folder does not exist: take out `.` and `..` by the text
  norm="" IFS_OLD="$IFS"; IFS=/; set -f
  for part in $cli; do
    case "$part" in ''|.) ;; ..) norm="${norm%/*}" ;; *) norm="$norm/$part" ;; esac
  done
  IFS="$IFS_OLD"; set +f; cli="${norm:-/}"
fi
root_p=$(cd "$ROOT" && pwd -P)
case "$cli" in
  "$root_p"/*) TET_CLI="${cli#"$root_p"/}" ;;
  "$ROOT"/*) TET_CLI="${cli#"$ROOT"/}" ;;
  *) echo "run_guards: TET_CLI names a file outside the repository; CI hands a path relative to the repository root, so build tet-cli inside it (target/release or target/debug)" >&2; exit 2 ;;
esac
cli_rel="$TET_CLI"
unset TET_CLI

# The census and the run (scripts/run_guards.py). `TET_GUARDS_LIST` (tests only): a file of
# "dir<TAB>command" lines run instead of the workflows' steps; the census is still checked, and the
# run says so.
command -v python3 > /dev/null || { echo "run_guards: python3 is missing; it reads the workflows" >&2; exit 2; }
exec python3 "$ROOT/scripts/run_guards.py" "$ROOT" "$cli_rel"
