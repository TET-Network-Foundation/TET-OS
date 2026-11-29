#!/usr/bin/env bash
# Negative controls for test_signin_demo.py. For each control, a scratch copy of the demo and of the
# prototype it imports (tools/sign-in/signin.py) with ONE check taken out (one exact line replaced; the
# line must be found exactly once), then the tests named for that check. Each must FAIL on its
# assertion. Exits 0 only if every control failed as it must, 1 if any passed or failed for another
# reason, 2 if tet-cli is missing.
#
#   TET_CLI=path/to/tet-cli bash prep/demos/sign-in-with-tet/controls.sh
#
# Not covered here: a tet-cli that stops checking one signature half. That check lives in tet-core and
# has its own per-half tests there; the swap control below shows the swap cases are refused because of
# the swapped half, not because of the pin, the nonce or the expiry.
set -u
here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../../.." && pwd)"
export TET_CLI="${TET_CLI:-$repo/target/release/tet-cli}"
[ -x "$TET_CLI" ] || { echo "tet-cli not found: set TET_CLI"; exit 2; }
scratch="$(mktemp -d "${TMPDIR:-/tmp}/signin-demo-controls.XXXXXX")"
trap 'rm -rf "$scratch"' EXIT
export PYTHONDONTWRITEBYTECODE=1

bad=0
# name | file (relative to the copy's root) | exact line | replacement | tests that must fail
while IFS='|' read -r name file old new tests; do
  [ -z "$name" ] && continue
  root="$scratch/$name"
  mkdir -p "$root/prep/demos/sign-in-with-tet" "$root/tools/sign-in"
  cp "$here"/signin_demo.py "$here"/page.html "$here"/test_signin_demo.py "$root/prep/demos/sign-in-with-tet/"
  cp "$repo"/prep/demos/local_server.py "$root/prep/demos/"
  cp "$repo"/tools/sign-in/signin.py "$root/tools/sign-in/"
  if ! python3 - "$root/$file" "$old" "$new" <<'PY'
import sys
p, old, new = sys.argv[1], sys.argv[2], sys.argv[3]
lines = open(p).read().split("\n")
hits = [i for i, ln in enumerate(lines) if ln == old]
if len(hits) != 1:
    sys.exit(f"expected the line once, found it {len(hits)} times: {old.strip()}")
lines[hits[0]] = new
open(p, "w").write("\n".join(lines))
PY
  then echo "control $name: could not apply"; bad=1; continue; fi
  for t in $tests; do
    out="$scratch/$name.$t.out"
    if python3 "$root/prep/demos/sign-in-with-tet/test_signin_demo.py" "SignInDemo.$t" >"$out" 2>&1; then
      echo "control $name: $t PASSED with the check removed (vacuous)"; bad=1
    elif grep -q "^FAIL: $t " "$out" && ! grep -q "^ERROR: " "$out"; then
      echo "control $name: $t FAILS as it must: $(grep -m1 '^AssertionError' "$out" | cut -c1-150)"
    else
      echo "control $name: $t failed, but not on its assertion:"; tail -5 "$out"; bad=1
    fi
  done
done <<'EOF'
replay|tools/sign-in/signin.py|            if self.already_used(nonce):|            if False:|test_replay
expired|tools/sign-in/signin.py|            if self.seq > ch["expires_seq"]:|            if False:|test_expired test_expiry_boundary
domain|tools/sign-in/signin.py|        if ch.get("domain") != self.domain:|        if False:|test_other_site
pin-ed|prep/demos/sign-in-with-tet/signin_demo.py|            raise signin.Refused("key: the Ed25519 half is not this account's key")  # control:pin-ed|            pass|test_other_key
pin-ml|prep/demos/sign-in-with-tet/signin_demo.py|            raise signin.Refused("key: the ML-DSA-44 half is not this account's key")  # control:pin-ml|            pass|test_mixed_key
swap|prep/demos/sign-in-with-tet/signin_demo.py|    return out  # control:swap|    return copy.deepcopy(env)|test_swap_ed test_swap_ml test_swap_cases_change_exactly_one_half
EOF
exit $bad
