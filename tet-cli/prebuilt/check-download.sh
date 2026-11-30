#!/usr/bin/env bash
# Checks a downloaded tet-cli against a SHA-256 before it is run for the first time: the published one, or the
# one a SHA256SUMS file gives (which, when it came with the download, shows only that the download arrived whole).
# It reads the file and never runs it. Exit 0: the file matches. Exit 1: refused, with one sentence.
#
# Usage:
#   check-download.sh <downloaded file> <published SHA-256, 64 hex characters>
#   check-download.sh <downloaded file> <SHA256SUMS file from the same build>
set -uo pipefail

refuse() { echo "NOT OK: $1" >&2; exit 1; }

file="${1:-}"
published="${2:-}"

[ -n "$file" ] || refuse "No file was named: run it as  check-download.sh <downloaded file> <published SHA-256>."
[ -f "$file" ] || refuse "There is no file at $file: check the path, or download it again."
[ -s "$file" ] || refuse "The file $file is empty: the download did not finish; download it again."

name="$(basename "$file")"
src="the published SHA-256"
if [ -z "$published" ]; then
  refuse "No published SHA-256 was given, so $name was not checked: get the SHA-256 from the same page as the download and run this again. Do not run $name until then."
elif [ -f "$published" ]; then
  # A SHA256SUMS line is "<64 hex>  <name>" ("*<name>" in binary mode; CRLF endings allowed). Exactly one line must name this file.
  matches="$(awk -v n="$name" '{ sub(/\r$/, ""); f=$2; sub(/^\*/, "", f); if (f == n) print $1 }' "$published")"
  count="$(printf '%s' "$matches" | grep -c . || true)"
  [ "$count" -ge 1 ] || refuse "The file $published has no SHA-256 for $name, so it was not checked: make sure the sums file comes from the same build as the download. Do not run $name until then."
  [ "$count" -eq 1 ] || refuse "The file $published gives more than one SHA-256 for $name, so it was not checked: ask whoever gave you the download for the right one. Do not run $name until then."
  src="the SHA-256 in $published"
  published="$matches"
fi

published="$(printf '%s' "$published" | tr 'A-F' 'a-f')"
printf '%s' "$published" | grep -Eq '^[0-9a-f]{64}$' \
  || refuse "The published SHA-256 is not 64 hexadecimal characters, so $name was not checked: copy it again in full from the download page."

if command -v shasum >/dev/null 2>&1; then
  actual="$(shasum -a 256 "$file" | awk '{print $1}')"
elif command -v sha256sum >/dev/null 2>&1; then
  actual="$(sha256sum "$file" | awk '{print $1}')"
else
  refuse "This computer has neither shasum nor sha256sum, so $name was not checked: ask whoever looks after this computer."
fi
printf '%s' "$actual" | grep -Eq '^[0-9a-f]{64}$' \
  || refuse "Computing the SHA-256 of $name failed, so it was not checked: ask whoever looks after this computer."

[ "$actual" = "$published" ] \
  || refuse "$name does not match $src: do not run it. Download it again; if it still does not match, tell whoever gave you the link."

echo "OK: $name matches $src: $actual."
if [ "$src" = "the published SHA-256" ]; then
  echo "This shows only that the file is the one whose SHA-256 was published. It does not show who built it, or that the program does what it says."
else
  echo "A sums file that came with the download shows only that the download arrived whole: compare $actual with the SHA-256 published another way (by message, not inside the download). It does not show who built it, or that the program does what it says."
fi
