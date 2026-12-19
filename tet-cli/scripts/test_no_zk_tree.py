#!/usr/bin/env python3
"""tet-cli built with --no-default-features has no RISC Zero crate and no `methods` crate in its tree.

Run from the repository root: python3 tet-cli/scripts/test_no_zk_tree.py

Why: the `methods` build script does not link on windows-latest (it pulls risc0-build, and through
it risc0-zkvm-platform), so the Windows CI leg builds tet-cli without the `zk` feature. One
dependency that reaches `methods` or a risc0 crate outside the feature brings the failure back, and
only on Windows, where it is seen last.

It lists the tree with `cargo tree --locked` (normal, build and dev edges; the lock file is not
changed) for each release target, for the Windows target, and once for `--target all`, and checks:

  1. no package named `methods` and none whose name starts with `risc0` is in the no-zk tree;
  2. the listing is a real one: tet-cli and tet-core are in it. An empty or failed listing has no
     RISC Zero crate in it either, so it fails the test rather than passing it;
  3. the control, on every run: the same detector on the default tree (the `zk` feature on) finds
     `methods`, `risc0-build` and `risc0-zkvm`. A detector that cannot see them proves nothing in 1.

Known limits: names only, so a renamed copy of a RISC Zero crate is not seen; it reads the tree, it
does not build, so whether what is left builds and links on Windows is shown only by the Windows
runner. Cargo has to be able to read every crate in Cargo.lock; offline that needs them in the
local cache.
"""
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TARGETS = [
    "x86_64-pc-windows-msvc",
    "x86_64-unknown-linux-gnu",
    "aarch64-apple-darwin",
    "x86_64-apple-darwin",
    "all",
]
MUST_BE_IN_DEFAULT = {"methods", "risc0-build", "risc0-zkvm"}


def is_zk_crate(name: str) -> bool:
    return name == "methods" or name.startswith("risc0")


def tree(target: str, no_default_features: bool) -> set:
    """Package names in tet-cli's dependency tree for one target."""
    cmd = ["cargo", "tree", "--locked", "-p", "tet-cli", "--prefix", "none", "--target", target]
    if no_default_features:
        cmd.append("--no-default-features")
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if r.returncode != 0:
        raise AssertionError(f"{' '.join(cmd)} failed ({r.returncode}):\n{r.stderr[-2000:]}")
    names = set()
    for line in r.stdout.splitlines():
        line = line.strip()
        if not line or line.startswith("["):  # "[build-dependencies]" / "[dev-dependencies]" headers
            continue
        names.add(line.split()[0])
    return names


class NoZkTree(unittest.TestCase):
    def test_no_zk_tree_has_no_risc0_and_no_methods(self):
        for target in TARGETS:
            with self.subTest(target=target):
                names = tree(target, no_default_features=True)
                # A real listing, not an empty one.
                self.assertIn("tet-cli", names)
                self.assertIn("tet-core", names)
                self.assertGreater(len(names), 100, "the listing is too short to be tet-cli's tree")
                found = sorted(n for n in names if is_zk_crate(n))
                self.assertEqual(found, [], f"--no-default-features still pulls these on {target}")

    def test_control_the_default_tree_has_them(self):
        for target in TARGETS:
            with self.subTest(target=target):
                names = tree(target, no_default_features=False)
                found = {n for n in names if is_zk_crate(n)}
                missing = MUST_BE_IN_DEFAULT - found
                self.assertEqual(
                    missing, set(), f"the detector does not find these in the default tree on {target}"
                )


if __name__ == "__main__":
    sys.exit(0 if unittest.main(exit=False).result.wasSuccessful() else 1)
