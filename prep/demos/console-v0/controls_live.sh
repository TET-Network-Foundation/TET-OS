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
[ -z "$(git status --porcelain -- prep/demos/console-v0 prep/demos/operator-kit-v0)" ] || { echo "tree not clean"; exit 2; }
K=prep/demos/operator-kit-v0/watch.py
C=prep/demos/console-v0/console.py
J=prep/demos/console-v0/live.js
TW="python3 -I prep/demos/operator-kit-v0/test_watch.py"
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
control "watcher: signs a log again (no once check)" $K 's/if self\.signed\(digest\):/if False:/' "$TW"
control "watcher: rule 1 off (no end line needed)" $K 's/return b\.endswith\(b"\\n"\) and END_LINE[^\n]*/return True/' "$TW"
control "watcher: rule 2 off (signs on first sight)" $K 's/if before != ident:/if False:/' "$TW"
control "watcher: scan bound off" $K 's/todo, rest = order\[:self\.max\], /todo, rest = order, /' "$TW"
control "watcher: truncation said silently" $K 's/if rest:\n\s+self\.out\([^\n]*\n/if rest:\n            pass\n/' "$TW"
control "watcher: bound not printed at start" $K 's/ \(effective bound \{self\.max\}\)//' "$TW"
control "server: a cached answer per file set" $C 's/(        scratch = tempfile\.mkdtemp\(prefix="live-check-"\))/        if sorted(files) in getattr(self, "seen_live", []): return self.live_cache\n$1/; s/(        return dict\(row, sides=live_sides\(row, row\.pop\("lines", \[\]\)\)\))/        self.seen_live = getattr(self, "seen_live", []) + [sorted(files)]; self.live_cache = dict(row, sides=live_sides(row, row.get("lines", [])))\n$1/' "$TL"
control "server: operator problems not shown on its side" $C 's/(\(who == "operator" and not p\.startswith\(\("contact: ", "log: "\)\)\)\]\n)/$1        if who == "operator": mine = []\n/' "$TL"
control "server: contact problems not shown on its side" $C 's/(\(who == "operator" and not p\.startswith\(\("contact: ", "log: "\)\)\)\]\n)/$1        if who == "contact": mine = [p for p in mine if "not countersigned" in p]\n/' "$TL"
control "test: the Ed25519 half swap does nothing" prep/demos/console-v0/test_live.py 's/mine\[part\]\["signatures"\]\[i\] = next\(s for s in other\[part\]\["signatures"\] if s\["keyid"\]\.startswith\(prefix\)\)/mine[part]["signatures"][i] = mine[part]["signatures"][i] if prefix == "tet-ed25519:" else next(s for s in other[part]["signatures"] if s["keyid"].startswith(prefix))/' "$TL"
control "test: the ML-DSA-44 half swap does nothing" prep/demos/console-v0/test_live.py 's/mine\[part\]\["signatures"\]\[i\] = next\(s for s in other\[part\]\["signatures"\] if s\["keyid"\]\.startswith\(prefix\)\)/mine[part]["signatures"][i] = mine[part]["signatures"][i] if prefix == "tet-mldsa44:" else next(s for s in other[part]["signatures"] if s["keyid"].startswith(prefix))/' "$TL"
control "watcher: opens through a link (no O_NOFOLLOW, no re-check)" $K 's/ \| os\.O_NOFOLLOW//; s/if not stat\.S_ISREG\(fst\.st_mode\)[^\n]*:/if False:/' "$TW"
control "watcher: no re-check of what was opened" $K 's/if not stat\.S_ISREG\(fst\.st_mode\)[^\n]*:/if False:/' "$TW"
control "server: an unprefixed operator reason kept off its side" $C 's/ or\n\s+\(who == "operator" and not p\.startswith\(\("contact: ", "log: "\)\)\)\]/]/' "$TL"
control "server: the contact's key not named on a valid row" $C 's/\(\[f"signed by \{ok\}; compare it with the key the site gave you"\] if who == "contact" else \[\]\)/[]/' "$TL"
control "watcher: hard links not refused" $K 's/if st\.st_nlink != 1:/if False:/; s/ or fst\.st_nlink != 1//' "$TW"
if [ -n "${PLAYWRIGHT_DIR:-}" ]; then
  control "page: a folder is checked once, never again when it changes" $J 's/if \(r\.checked !== read\.fp\) await check/if (r.checked === null) await check/' "$TB"
  control "page: an answer for older bytes is shown" $J 's/  r\.checked = read\.fp;\n/  r.checked = read.fp; r.fp = read.fp;\n/; s/if \(r\.fp !== read\.fp\) return;[^\n]*\n//; s/if \(r\.checked !== read\.fp\) await check\(name, r, read\);/if (r.checked !== read.fp) await check(name, r, r.checked ? r.last : (r.last = read));/' "$TB"
  control "page: the end-to-end row ignores the server's state" $J 's/cell\(r\.tr, 1, STATE\[ans\.state\] \|\| "cannot be read", "state-" \+ ans\.state\);/cell(r.tr, 1, "VALID", "state-countersigned");/' "$TB"
else
  echo "PLAYWRIGHT_DIR not set: the three page controls did not run"; bad=$((bad + 1))
fi
[ -z "$(git status --porcelain -- prep/demos/console-v0 prep/demos/operator-kit-v0)" ] || { echo "tree not clean after the controls"; bad=$((bad + 1)); }
echo "$n controls, $bad wrong"
[ "$bad" -eq 0 ]
