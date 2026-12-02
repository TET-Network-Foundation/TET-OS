#!/bin/bash
# Builds the ready-made tet-cli-macos-<arch> that make_firm_folder.sh puts in the zip, and its SHA256SUMS.
#
#   bash prep/demos/product-folder-v0/build_tet_cli.sh
#
# The compiler writes source paths into the binary (panic locations, dependency paths). Here they would
# hold the builder's home folder, so the login name of whoever built it would ship to every firm. Each
# folder a path can come from is remapped to a neutral name (the repository, Cargo's home, rustup's
# home) and symbols are stripped; check_zip_names_nobody.py then proves no such path is left.
# Remapping changes only those path strings, not what the program does.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../../.." && pwd -P)"
PF="$ROOT/prep/demos/product-folder-v0"
BIN="tet-cli-macos-$(uname -m)"
CARGO_DIR="$(cd "${CARGO_HOME:-$HOME/.cargo}" && pwd -P)"
RUSTUP_DIR="$(cd "${RUSTUP_HOME:-$HOME/.rustup}" && pwd -P)"

cd "$ROOT"
RUSTFLAGS="--remap-path-prefix=$ROOT=/tet --remap-path-prefix=$CARGO_DIR=/cargo --remap-path-prefix=$RUSTUP_DIR=/rustup -C strip=symbols" \
  cargo build -p tet-cli --release --locked
cp target/release/tet-cli "$PF/$BIN"
(cd "$PF" && shasum -a 256 "$BIN" > SHA256SUMS)
cat "$PF/SHA256SUMS"
