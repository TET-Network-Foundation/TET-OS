"""Every build of risc0-zkvm-platform in tet-cli's tree carries `export-syscalls`, so tet-cli links on Windows.

The crate's host `sys_alloc_words` calls `sys_alloc_aligned`, which it defines on a host only with
`export-syscalls`. GNU ld and ld64 drop the unreferenced caller; MSVC's linker reports LNK2019 first. The
binaries get the feature through risc0-zkvm; the `methods` build script, whose features resolve
separately, did not, and on windows-latest it failed to link. methods/Cargo.toml now names it.

Reads `cargo tree` (both the normal and the build-script graph, one line per build of the crate) on the
system it runs on, so on the Windows leg it reads Windows' own resolution. Known gap: it checks the
feature, not the link; the link itself is shown only by the build step that follows on windows-latest.
"""
import os
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CMD = ["cargo", "tree", "--locked", "-p", "tet-cli", "-e", "normal,build",
       "-i", "risc0-zkvm-platform", "-f", "{p} [{f}]"]


def builds_of_platform_crate():
    out = subprocess.run(CMD, cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [l.strip() for l in out.splitlines() if l.startswith("risc0-zkvm-platform ")]


class PlatformFeatures(unittest.TestCase):
    def test_every_build_has_export_syscalls(self):
        builds = builds_of_platform_crate()
        # Two today: the binaries' (through risc0-zkvm) and the methods build script's.
        self.assertGreaterEqual(len(builds), 2, builds)
        missing = [b for b in builds if "export-syscalls" not in b.split("[", 1)[1]]
        self.assertEqual(missing, [], "a build of risc0-zkvm-platform without export-syscalls "
                         "does not link with MSVC (LNK2019 sys_alloc_aligned)")


if __name__ == "__main__":
    unittest.main()
