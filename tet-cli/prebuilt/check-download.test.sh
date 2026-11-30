#!/usr/bin/env bash
# Tests for check-download.sh. Each refusal case asserts exit 1 AND the one sentence it is named for,
# so a case cannot pass because an earlier, unrelated check refused first.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
CHECK="$HERE/check-download.sh"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

pass=0
expect() { # expect <name> <want exit> <want text> -- args...
  local name="$1" want_rc="$2" want_text="$3"; shift 4
  local out rc=0
  out="$(bash "$CHECK" "$@" 2>&1)" || rc=$?
  if [ "$rc" -ne "$want_rc" ]; then
    echo "FAIL $name: exit $rc, wanted $want_rc. Output: $out" >&2; exit 1
  fi
  case "$out" in
    *"$want_text"*) ;;
    *) echo "FAIL $name: output lacks \"$want_text\". Output: $out" >&2; exit 1 ;;
  esac
  pass=$((pass + 1)); echo "ok   $name"
}

bin="$WORK/tet-cli-macos-arm64"
head -c 4096 /dev/urandom > "$bin"
sum="$(shasum -a 256 "$bin" | awk '{print $1}')"
printf '%s  %s\n%s  %s\n' "$sum" "tet-cli-macos-arm64" \
  "0000000000000000000000000000000000000000000000000000000000000000" "tet-cli-macos-x86_64" > "$WORK/SHA256SUMS"

expect "matching file and sum is accepted"          0 "OK: tet-cli-macos-arm64 matches" -- "$bin" "$sum"
expect "upper-case sum is accepted"                 0 "OK: tet-cli-macos-arm64 matches" -- "$bin" "$(printf '%s' "$sum" | tr 'a-f' 'A-F')"
expect "sums file line for this name is used"       0 "OK: tet-cli-macos-arm64 matches" -- "$bin" "$WORK/SHA256SUMS"
tr -d '\r' < "$WORK/SHA256SUMS" | sed 's/$/\r/' > "$WORK/SHA256SUMS.crlf"
expect "a sums file with CRLF line endings is read"   0 "OK: tet-cli-macos-arm64 matches" -- "$bin" "$WORK/SHA256SUMS.crlf"

# One changed byte in the middle of the file, same length.
mkdir "$WORK/c"; cp "$bin" "$WORK/c/tet-cli-macos-arm64"
printf '\x00' | dd of="$WORK/c/tet-cli-macos-arm64" bs=1 seek=2048 conv=notrunc 2>/dev/null
[ "$(shasum -a 256 "$WORK/c/tet-cli-macos-arm64" | awk '{print $1}')" != "$sum" ] \
  || printf '\x01' | dd of="$WORK/c/tet-cli-macos-arm64" bs=1 seek=2048 conv=notrunc 2>/dev/null
expect "a changed byte is refused (sum given)"      1 "does not match the published SHA-256: do not run it" -- "$WORK/c/tet-cli-macos-arm64" "$sum"
expect "a changed byte is refused (sums file)"      1 "does not match the SHA-256 in $WORK/SHA256SUMS: do not run it" -- "$WORK/c/tet-cli-macos-arm64" "$WORK/SHA256SUMS"

expect "a missing sum is refused"                   1 "No published SHA-256 was given" -- "$bin"
expect "an empty sum is refused"                    1 "No published SHA-256 was given" -- "$bin" ""
cp "$bin" "$WORK/tet-cli-other"
expect "a sums file without this name is refused"   1 "has no SHA-256 for tet-cli-other" -- "$WORK/tet-cli-other" "$WORK/SHA256SUMS"
printf '%s  tet-cli-macos-arm64\n%s  tet-cli-macos-arm64\n' "$sum" "$sum" > "$WORK/DUP"
expect "two lines for one name are refused"         1 "more than one SHA-256 for tet-cli-macos-arm64" -- "$bin" "$WORK/DUP"
expect "a short sum is refused"                     1 "not 64 hexadecimal characters" -- "$bin" "${sum:0:63}"
expect "a sum that is a prefix match is refused"    1 "not 64 hexadecimal characters" -- "$bin" "${sum}0"
expect "a missing file is refused"                  1 "There is no file at" -- "$WORK/nope" "$sum"
: > "$WORK/empty"
expect "an empty file is refused"                   1 "is empty: the download did not finish" -- "$WORK/empty" "$sum"

[ "$pass" -eq 14 ] || { echo "ran $pass of 14 cases" >&2; exit 1; }
echo "ok: $pass cases"
