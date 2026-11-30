"""check-my-computer.sh, with each thing it looks for hidden in turn.

Every command the script runs is a stub in a folder of the test's own, and PATH is that folder alone (or that
folder then /usr/bin, for Apple's own python3), so nothing on this computer is found by accident and nothing
is uninstalled. Each case compares the script's whole output, line by line, and its exit code.

    python3 prep/demos/product-folder-v0/test_check_my_computer.py
"""
import os
import shutil
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "check-my-computer.sh")
NEED_GB = 4  # the measured build (INSTALL.md item 3); a change to the script's figure must change this too
GB_KB = 1024 * 1024

HEAD = "Checking this computer for the product folder. Nothing is changed or installed."
REPO = "there: the right folder, the one that holds prep and tools (this window is in it)"
CLT = "there: Apple's Command Line Tools (Python 3 comes with them)"
PY = "there: Python 3"
NO_CLI = ("missing: tet-cli, not built yet: build it as INSTALL.md item 3 says, once the Rust toolchain and the "
          "free disk space below say there, with the internet on")
RUST = "there: the Rust toolchain (cargo and rustc)"
DISK = f"there: free disk space for the build: 100 GB free, {NEED_GB} GB needed"
NET = ("not checked: the internet. The build downloads the Rust toolchain and the parts of tet-cli; "
       "this command does not go online.")
NODE = "there: node 20 or later (the operator's computer only)"
BROWSER = ("not checked: a web browser (the contact's computer). The countersign page has run only in "
           "Chromium, under a test.")
NONE_MISSING = "Nothing is missing."
NO_CLT = ("missing: Apple's Command Line Tools (Python 3 comes with them): type  xcode-select --install  and "
          "click Install in the window that opens")
NO_PY = "missing: Python 3: it comes with Apple's Command Line Tools (the line above)"
NO_RUST = ("missing: the Rust toolchain (cargo and rustc): open https://rustup.rs in a browser, paste the one "
           "line it shows into Terminal and press Return, then open a new terminal")
NO_NODE = ("missing: node 20 or later (the operator's computer only; the contact needs it only to countersign "
           "in a terminal): get the LTS installer from https://nodejs.org")


def missing(n):
    return f"Missing: {n}. Each missing line above says how to get it."


# A computer with everything but tet-cli: what a firm has once it followed INSTALL.md up to the build.
BASE = [HEAD, REPO, CLT, PY, NO_CLI, RUST, DISK, NET, NODE, BROWSER, missing(1)]

STUBS = {
    "xcode-select": "#!/bin/sh\necho /Library/Developer/CommandLineTools\n",
    "python3": "#!/bin/sh\necho 'Python 3.14.4'\n",
    "cargo": "#!/bin/sh\necho 'cargo 1.94.1'\n",
    "rustc": "#!/bin/sh\necho 'rustc 1.94.1'\n",
    "node": "#!/bin/sh\necho v24.13.0\n",
    "uname": "#!/bin/sh\necho arm64\n",  # this test's machine, whatever runs it
    # df -k .: a header, then the disk with 100 GB available (the fourth field).
    "df": "#!/bin/sh\necho 'Filesystem 1024-blocks Used Available Capacity Mounted on'\n"
          f"echo '/dev/disk3s5 482344960 400000000 {100 * GB_KB} 80% /System/Volumes/Data'\n",
}


class CheckMyComputer(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="check-my-computer-")
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(os.path.join(self.repo, "tools", "machine-notebook"))
        open(os.path.join(self.repo, "tools", "machine-notebook", "notebook.py"), "w").close()
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def stubs(self, hide=(), **over):
        for name, body in {**STUBS, **over}.items():
            if name in hide:
                continue
            p = os.path.join(self.bin, name)
            with open(p, "w") as f:
                f.write(body)
            os.chmod(p, 0o755)

    def built_cli(self, where):
        os.makedirs(os.path.dirname(where), exist_ok=True)
        with open(where, "w") as f:
            f.write("#!/bin/sh\nexit 0\n")
        os.chmod(where, 0o755)

    def run_script(self, cwd=None, path=None, tet_cli=None):
        env = {"PATH": path or self.bin, "HOME": self.tmp}
        if tet_cli is not None:
            env["TET_CLI"] = tet_cli
        r = subprocess.run(["/bin/bash", SCRIPT], cwd=cwd or self.repo, env=env, capture_output=True, text=True)
        return r.returncode, r.stdout.splitlines(), r.stderr

    def expect(self, got, lines, code):
        rc, out, err = got
        self.assertEqual(out, lines)
        self.assertEqual(err, "")
        self.assertEqual(rc, code)

    def test_everything_but_tet_cli_names_only_tet_cli(self):
        self.stubs()
        self.expect(self.run_script(), BASE, 1)

    def test_tet_cli_from_TET_CLI_needs_nothing_more(self):
        self.stubs()
        cli = os.path.join(self.tmp, "elsewhere", "tet-cli")
        self.built_cli(cli)
        self.expect(self.run_script(tet_cli=cli), [
            HEAD, REPO, CLT, PY, f"there: tet-cli, built, at {cli}",
            f"not needed: the Rust toolchain, {NEED_GB} GB of free disk and the internet (tet-cli is already built)",
            NODE, BROWSER, NONE_MISSING], 0)

    def test_ready_made_tet_cli_beside_the_tool_is_found_before_a_built_one(self):
        self.stubs()
        self.built_cli(os.path.join(self.repo, "target", "release", "tet-cli"))
        self.built_cli(os.path.join(self.repo, "prep", "demos", "product-folder-v0", "tet-cli-macos-arm64"))
        rc, out, _ = self.run_script()
        real = os.path.realpath(self.repo)
        self.assertIn(out[4], [f"there: tet-cli, ready-made, at {d}/prep/demos/product-folder-v0/tet-cli-macos-arm64 "
                               f"(check it once with check-download.sh, INSTALL.md item 3)" for d in (self.repo, real)])
        self.assertEqual(out[-1], NONE_MISSING)
        self.assertEqual(rc, 0)

    def test_tet_cli_in_target_release_is_found_and_nothing_to_export_named(self):
        self.stubs()
        self.built_cli(os.path.join(self.repo, "target", "release", "tet-cli"))
        rc, out, _ = self.run_script()
        real = os.path.realpath(self.repo)  # $PWD of the script is the physical path on a Mac's /var -> /private/var
        self.assertIn(out[4], [f"there: tet-cli, built, at {d}/target/release/tet-cli (tet_operator.py finds it; "
                               f"nothing to export)" for d in (self.repo, real)])
        self.assertEqual(out[5], f"not needed: the Rust toolchain, {NEED_GB} GB of free disk and the internet "
                                 "(tet-cli is already built)")
        self.assertEqual(out[-1], NONE_MISSING)
        self.assertEqual(rc, 0)

    def test_a_TET_CLI_that_is_not_there_is_not_taken(self):
        self.stubs()
        self.expect(self.run_script(tet_cli=os.path.join(self.tmp, "no-such", "tet-cli")), BASE, 1)

    def test_outside_the_repository_names_the_folder_and_item_1(self):
        self.stubs()
        elsewhere = os.path.join(self.tmp, "elsewhere")
        os.makedirs(elsewhere)
        rc, out, err = self.run_script(cwd=elsewhere)
        self.assertEqual(len(out), len(BASE))
        self.assertRegex(out[1], r"^missing: the right folder, the one that holds prep and tools: this window is in (/private)?"
                         + elsewhere.replace("/private", "") + "; do INSTALL.md item 1 first, then run this again$")
        self.assertEqual(out[:1] + out[2:], [HEAD] + BASE[2:-1] + [missing(2)])
        self.assertEqual(rc, 1)

    def test_no_command_line_tools(self):
        self.stubs(**{"xcode-select": "#!/bin/sh\necho 'xcode-select: error: unable to get active developer directory' >&2\nexit 2\n"})
        self.expect(self.run_script(), [HEAD, REPO, NO_CLT, PY] + BASE[4:-1] + [missing(2)], 1)

    def test_no_xcode_select_at_all(self):
        self.stubs(hide=("xcode-select",))
        self.expect(self.run_script(), [HEAD, REPO, NO_CLT, PY] + BASE[4:-1] + [missing(2)], 1)

    @unittest.skipUnless(os.path.exists("/usr/bin/python3"), "no /usr/bin/python3 on this computer")
    def test_apples_python3_is_not_run_without_the_command_line_tools(self):
        # PATH reaches /usr/bin/python3 (on a stock Mac, running it opens the install dialog); the stub
        # xcode-select in front of /usr/bin says there are no Command Line Tools.
        self.stubs(hide=("python3",), **{"xcode-select": "#!/bin/sh\nexit 2\n"})
        self.expect(self.run_script(path=self.bin + ":/usr/bin"),
                    [HEAD, REPO, NO_CLT, NO_PY] + BASE[4:-1] + [missing(3)], 1)

    def test_no_python3(self):
        self.stubs(hide=("python3",))
        self.expect(self.run_script(), [HEAD, REPO, CLT, NO_PY] + BASE[4:-1] + [missing(2)], 1)

    def test_a_python3_that_is_python_2(self):
        self.stubs(python3="#!/bin/sh\necho 'Python 2.7.18' >&2\n")
        self.expect(self.run_script(), [HEAD, REPO, CLT,
                    "missing: Python 3: python3 --version does not print Python 3; install Apple's Command Line "
                    "Tools (xcode-select --install)"] + BASE[4:-1] + [missing(2)], 1)

    def test_no_cargo(self):
        self.stubs(hide=("cargo",))
        self.expect(self.run_script(), BASE[:5] + [NO_RUST] + BASE[6:-1] + [missing(2)], 1)

    def test_no_rustc(self):
        self.stubs(hide=("rustc",))
        self.expect(self.run_script(), BASE[:5] + [NO_RUST] + BASE[6:-1] + [missing(2)], 1)

    def test_too_little_disk(self):
        self.stubs(df="#!/bin/sh\necho 'Filesystem 1024-blocks Used Available Capacity Mounted on'\n"
                      f"echo '/dev/disk3s5 482344960 400000000 {NEED_GB * GB_KB - 1} 99% /'\n")
        self.expect(self.run_script(), BASE[:6] + [
            f"missing: free disk space for the build: {NEED_GB - 1} GB free, {NEED_GB} GB needed; "
            "free some space on this disk"] + BASE[7:-1] + [missing(2)], 1)

    def test_just_enough_disk(self):
        self.stubs(df="#!/bin/sh\necho 'Filesystem 1024-blocks Used Available Capacity Mounted on'\n"
                      f"echo '/dev/disk3s5 482344960 400000000 {NEED_GB * GB_KB} 99% /'\n")
        self.expect(self.run_script(), BASE[:6] + [
            f"there: free disk space for the build: {NEED_GB} GB free, {NEED_GB} GB needed"] + BASE[7:], 1)

    def test_a_free_space_with_a_leading_zero_is_read_as_decimal(self):
        self.stubs(df="#!/bin/sh\necho 'Filesystem 1024-blocks Used Available Capacity Mounted on'\n"
                      f"echo '/dev/disk3s5 482344960 400000000 0{100 * GB_KB} 80% /'\n")
        self.expect(self.run_script(), BASE, 1)

    def test_no_df(self):
        self.stubs(hide=("df",))
        self.expect(self.run_script(), BASE[:6] + [
            f"missing: free disk space for the build: could not read it (df -k . gave no number); "
            f"{NEED_GB} GB needed"] + BASE[7:-1] + [missing(2)], 1)

    def test_no_node(self):
        self.stubs(hide=("node",))
        self.expect(self.run_script(), BASE[:8] + [NO_NODE, BROWSER, missing(2)], 1)

    def test_node_18_is_too_old(self):
        self.stubs(node="#!/bin/sh\necho v18.19.0\n")
        self.expect(self.run_script(), BASE[:8] + [NO_NODE, BROWSER, missing(2)], 1)

    def test_nothing_at_all(self):
        self.stubs(hide=tuple(STUBS))
        elsewhere = os.path.join(self.tmp, "elsewhere")
        os.makedirs(elsewhere)
        rc, out, _ = self.run_script(cwd=elsewhere)
        self.assertEqual(out[0], HEAD)
        self.assertTrue(out[1].startswith("missing: the right folder, the one that holds prep and tools: "))
        self.assertEqual(out[2:], [NO_CLT, NO_PY, NO_CLI, NO_RUST,
                         f"missing: free disk space for the build: could not read it (df -k . gave no number); "
                         f"{NEED_GB} GB needed", NET, NO_NODE, BROWSER, missing(7)])
        self.assertEqual(rc, 1)

    def test_it_writes_nothing(self):
        self.stubs()
        before = sorted(os.path.join(d, f) for d, _, fs in os.walk(self.tmp) for f in fs)
        self.run_script()
        after = sorted(os.path.join(d, f) for d, _, fs in os.walk(self.tmp) for f in fs)
        self.assertEqual(after, before)


if __name__ == "__main__":
    unittest.main()
