#!/bin/bash
# Makes the one zip a firm is given: only what start / record / check, the countersign page and the
# docs need, in the repository's own layout (the tools find each other by relative path), so it runs
# from any folder with nothing exported. No tests, no .git, nothing else of the repository.
#
#   bash prep/demos/product-folder-v0/make_firm_folder.sh <out folder>
#
# Needs the ready-made tet-cli-macos-<arch> and its SHA256SUMS beside tet_operator.py (not committed; build_tet_cli.sh makes both);
# the binary is checked against SHA256SUMS with tet-cli/prebuilt/check-download.sh before it goes in.
# Prints the zip's path, size and SHA-256. Exit 0 when written, 1 when refused.
set -euo pipefail

out="${1:-}"
[ -n "$out" ] || { echo "usage: make_firm_folder.sh <out folder>" >&2; exit 1; }
mkdir -p "$out" && out="$(cd "$out" && pwd -P)"
ROOT="$(cd "$(dirname "$0")/../../.." && pwd -P)"
PF=prep/demos/product-folder-v0
BIN="tet-cli-macos-$(uname -m)"
NAME=tet-record-v0
ZIP="$out/$NAME-macos-$(uname -m).zip"

# Every file, by name. A file the tools need and this list lacks shows up when the zip is walked.
FILES=(
  LICENSE-APACHE LICENSE-MIT
  "$PF/tet.sh" "$PF/tet_operator.py" "$PF/run_e2e.py" "$PF/check-my-computer.sh" "$PF/$BIN" "$PF/SHA256SUMS"
  prep/demos/tetcli_path.py
  prep/demos/operator-kit-v0/kit.py prep/demos/operator-kit-v0/own_log.py
  prep/demos/robot-sim/px4/ulog.py prep/demos/robot-sim/px4/ulogsign.py
  prep/demos/two-party-v0/twoparty.py
  prep/demos/two-party-v0/countersign/jobrecord.py prep/demos/two-party-v0/countersign/build_page.mjs
  prep/demos/two-party-v0/countersign/page.html prep/demos/two-party-v0/countersign/countersign.js
  tools/machine-notebook/notebook.py
  tet-agent-sdk/vendor/tet_pqc_wasm.js tet-agent-sdk/vendor/tet_pqc_wasm_bg.wasm
  tet-core/src/wallet_client_bundled.js
)
DOCS=(START-HERE.md INSTALL.md FIRST-RUN-ON-A-MAC.md)  # at the top of the zip, where a person looks first

cd "$ROOT"
bash tet-cli/prebuilt/check-download.sh "$PF/$BIN" "$PF/SHA256SUMS" >/dev/null || exit 1
[ ! -e "$ZIP" ] || { echo "$ZIP exists already: give a new out folder, or move it away." >&2; exit 1; }
stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
for f in "${FILES[@]}"; do
  mkdir -p "$stage/$NAME/$(dirname "$f")"
  cp -p "$f" "$stage/$NAME/$f"
done
for f in "${DOCS[@]}"; do cp -p "$PF/$f" "$stage/$NAME/$f"; done
cp -p tet-cli/prebuilt/check-download.sh "$stage/$NAME/$PF/check-download.sh"  # beside the binary it checks
chmod 755 "$stage/$NAME/$PF/$BIN"
# One fixed time for every entry, in UTC: the zip shows neither the day it was built nor the builder's time zone.
find "$stage/$NAME" -exec env TZ=UTC0 touch -h -t 202601010000 {} +
rm -f "$ZIP.part"  # zip adds to an archive that exists: a part left by a failed run must not end up inside
(cd "$stage" && TZ=UTC0 zip -qrX "$ZIP.part" "$NAME")
# A file handed to a firm names neither the person nor the machine that built it (build_tet_cli.sh remaps the paths).
python3 "$PF/check_zip_names_nobody.py" "$ZIP.part" >&2 || { rm -f "$ZIP.part"; echo "refused: the zip names its builder; nothing written." >&2; exit 1; }
mv "$ZIP.part" "$ZIP"
echo "$ZIP"
echo "size: $(stat -f %z "$ZIP") bytes"
echo "sha256: $(shasum -a 256 "$ZIP" | awk '{print $1}')"
