#!/bin/bash
# Check my computer: looks for each thing INSTALL.md says a computer needs and prints, one line each,
# what is there and what is missing, with the one command or click that gets it. It changes nothing,
# installs nothing and does not go online. Run it from the folder that holds prep and tools:
#   bash prep/demos/product-folder-v0/check-my-computer.sh
# Exit 0 when nothing is missing, 1 when something is.
# Known gaps: it does not check the internet connection or that a browser is there (said in its output),
# and a tet-cli it finds is taken as built if the file can be run; it is not started.

# Measured on 2026-11-30 (INSTALL.md item 3): a build from nothing left a target folder of 1.5 GB (5 min 14 s);
# the Rust toolchain from rustup takes 1.4 GB. With the downloaded parts (62 MB as downloaded, 0.29 GB unpacked), the free space asked for is their sum, 3.2 GB, rounded up.
NEED_GB=4

missing=0
there() { echo "there: $1"; }
lack() { echo "missing: $1"; missing=$((missing + 1)); }

echo "Checking this computer for the product folder. Nothing is changed or installed."

if [ -f tools/machine-notebook/notebook.py ]; then
  there "the right folder, the one that holds prep and tools (this window is in it)"
else
  lack "the right folder, the one that holds prep and tools: this window is in $PWD; do INSTALL.md item 1 first, then run this again"
fi

# Apple's Command Line Tools: Apple's python3 is one of them, and a build of tet-cli links and compiles with them. `xcode-select -p` only prints where they are; it never opens the install dialog.
clt=0
if command -v xcode-select >/dev/null 2>&1 && xcode-select -p >/dev/null 2>&1; then
  clt=1
  there "Apple's Command Line Tools (Python 3 comes with them)"
else
  lack "Apple's Command Line Tools (Python 3 comes with them): type  xcode-select --install  and click Install in the window that opens"
fi

# Python 3. Apple's /usr/bin/python3 is part of the Command Line Tools: without them, running it opens the
# install dialog, so it is not run then.
py=$(command -v python3 2>/dev/null)
if [ -z "$py" ]; then
  lack "Python 3: it comes with Apple's Command Line Tools (the line above)"
elif [ "$py" = /usr/bin/python3 ] && [ "$clt" = 0 ]; then
  lack "Python 3: it comes with Apple's Command Line Tools (the line above)"
elif [[ "$(python3 --version 2>&1)" =~ ^Python\ 3\. ]]; then
  there "Python 3"
else
  lack "Python 3: python3 --version does not print Python 3; install Apple's Command Line Tools (xcode-select --install)"
fi

# tet-cli, in tet_operator.py's order (TET_CLI, the ready-made one, the built one): once it is there,
# the Rust toolchain, the disk space and the internet for the build are no
# longer needed.
cli=""
ready="prep/demos/product-folder-v0/tet-cli-macos-$(uname -m 2>/dev/null)"  # the name tet_operator.py looks for
if [ -n "$TET_CLI" ] && [ -f "$TET_CLI" ] && [ -x "$TET_CLI" ]; then
  cli="$TET_CLI"
  there "tet-cli, built, at $TET_CLI"
elif [ -f "$ready" ] && [ -x "$ready" ]; then
  cli="$PWD/$ready"
  there "tet-cli, ready-made, at $cli (check it once with check-download.sh, INSTALL.md item 3)"
elif [ -f target/release/tet-cli ] && [ -x target/release/tet-cli ]; then
  cli="$PWD/target/release/tet-cli"
  there "tet-cli, built, at $cli (tet_operator.py finds it; nothing to export)"
else
  lack "tet-cli, not built yet: build it as INSTALL.md item 3 says, once the Rust toolchain and the free disk space below say there, with the internet on"
fi

if [ -n "$cli" ]; then
  echo "not needed: the Rust toolchain, $NEED_GB GB of free disk and the internet (tet-cli is already built)"
else
  if command -v cargo >/dev/null 2>&1 && command -v rustc >/dev/null 2>&1; then
    there "the Rust toolchain (cargo and rustc)"
  else
    lack "the Rust toolchain (cargo and rustc): open https://rustup.rs in a browser, paste the one line it shows into Terminal and press Return, then open a new terminal"
  fi
  free_kb=""
  { read -r _; read -r _ _ _ free_kb _; } < <(df -k . 2>/dev/null)
  if [[ "$free_kb" =~ ^[0-9]+$ ]] && [ $((10#$free_kb)) -ge $((NEED_GB * 1024 * 1024)) ]; then
    there "free disk space for the build: $((10#$free_kb / 1024 / 1024)) GB free, $NEED_GB GB needed"
  elif [[ "$free_kb" =~ ^[0-9]+$ ]]; then
    lack "free disk space for the build: $((10#$free_kb / 1024 / 1024)) GB free, $NEED_GB GB needed; free some space on this disk"
  else
    lack "free disk space for the build: could not read it (df -k . gave no number); $NEED_GB GB needed"
  fi
  echo "not checked: the internet. The build downloads the Rust toolchain and the parts of tet-cli; this command does not go online."
fi

if command -v node >/dev/null 2>&1 && [[ "$(node --version 2>&1)" =~ ^v([0-9]+)\. ]] && [ $((10#${BASH_REMATCH[1]})) -ge 20 ]; then
  there "node 20 or later (the operator's computer only)"
else
  lack "node 20 or later (the operator's computer only; the contact needs it only to countersign in a terminal): get the LTS installer from https://nodejs.org"
fi

echo "not checked: a web browser (the contact's computer). The countersign page has run only in Chromium, under a test."

if [ "$missing" = 0 ]; then
  echo "Nothing is missing."
  exit 0
fi
echo "Missing: $missing. Each missing line above says how to get it."
exit 1
