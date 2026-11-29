#!/usr/bin/env bash
# Fetch the risc0-circuit-recursion zkr archive from the vendor's current host, check it against the
# pinned sha256, and print its absolute path. CI exports that path as RECURSION_SRC_PATH, which the
# crate's build script copies instead of downloading (it re-checks the same hash).
#
#   echo "RECURSION_SRC_PATH=$(bash scripts/ci/fetch_risc0_zkr.sh)" >> "$GITHUB_ENV"
#
# Why: the build script of risc0-circuit-recursion 4.0.5 downloads from an S3 bucket the vendor has
# retired (HTTP 403), so every uncached build of the prover failed. The same file is served under the
# same name from artifacts.risczero.net. The crate is not bumped: 4.1.0 changes the control roots.
#
# The pin must equal SHA256_HASH in the locked crate's build.rs; tools/risc0-zkr/test_zkr_pin.py
# checks that, so a crate bump cannot leave this pin stale.
#
# Env: RISC0_ZKR_CACHE (default ~/.cache/risc0-zkr), RISC0_ZKR_URL (default: the vendor URL; a
# file:// URL is how the test exercises the refusal offline). Output: the path on stdout, nothing else.
# Exit 1 on a download failure or a hash mismatch; nothing unverified is ever left at the path.
set -euo pipefail

RISC0_ZKR_SHA256=744b999f0a35b3c86753311c7efb2a0054be21727095cf105af6ee7d3f4d8849
url="${RISC0_ZKR_URL:-https://artifacts.risczero.net/zkr/${RISC0_ZKR_SHA256}.zip}"
cache="${RISC0_ZKR_CACHE:-$HOME/.cache/risc0-zkr}"

sha256() {
  if command -v sha256sum >/dev/null; then sha256sum "$1" | cut -d' ' -f1; else shasum -a 256 "$1" | cut -d' ' -f1; fi
}

mkdir -p "$cache"
cache="$(cd "$cache" && pwd)" # the build script runs in the crate's directory, so the path must be absolute
dest="$cache/${RISC0_ZKR_SHA256}.zip"

if [ -f "$dest" ] && [ "$(sha256 "$dest")" = "$RISC0_ZKR_SHA256" ]; then
  echo "$dest"
  exit 0
fi
rm -f "$dest"

tmp="$(mktemp "$cache/.partial.XXXXXX")"
trap 'rm -f "$tmp"' EXIT
echo "fetch_risc0_zkr: downloading $url" >&2
curl --fail --silent --show-error --location --retry 3 --retry-delay 5 -o "$tmp" "$url"
got="$(sha256 "$tmp")"
if [ "$got" != "$RISC0_ZKR_SHA256" ]; then
  echo "fetch_risc0_zkr: REFUSED: sha256 $got does not match the pinned $RISC0_ZKR_SHA256" >&2
  exit 1
fi
mv "$tmp" "$dest"
echo "$dest"
