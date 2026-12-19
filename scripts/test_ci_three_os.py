"""The firm's zip path runs in CI on macOS, Linux and Windows, and nothing is left out of Windows silently.

Reads .github/workflows/ci.yml (job `firm-zip`) and checks:
  - the matrix is exactly macos-latest, ubuntu-latest, windows-latest, fail-fast off, one check name per OS;
  - the job has no job-level `if:` (a skipped job reports "skipped", not a pass) and no continue-on-error;
  - the tet-cli build and test steps are scheduled on all three systems (they carry the gate only), and every
    product-folder and robot-sim test listed below has a step;
  - Windows, and only Windows, builds and tests tet-cli with --no-default-features (no `zk` feature: the
    `methods` build script does not link there), macOS and Linux build it as before with nothing added,
    and the two step names carry the leg's note, so the Windows check's steps say what was built;
  - a step with an OS condition only ever drops Windows, and the set of such step names is exactly the
    NOT_ON_WINDOWS list that the job's first step prints, with no OS condition on that step.
Run by workflow-lint.yml, which installs PyYAML. Known gap: it reads the file, it does not run it; what
fails on a real runner shows only in the first real run on each system.
"""
import os
import sys
import unittest

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CI = os.path.join(ROOT, ".github", "workflows", "ci.yml")
OSES = {"macos-latest", "ubuntu-latest", "windows-latest"}
TESTS = [
    "prep/demos/product-folder-v0/test_tet_operator.py",
    "prep/demos/product-folder-v0/test_check_my_computer.py",
    "prep/demos/product-folder-v0/test_check_zip_names_nobody.py",
    "prep/demos/product-folder-v0/test_order_confirm.py",  # only once it is in the tree
    "prep/demos/robot-sim/px4/test_px4.py",
    "prep/demos/robot-sim/encounter/test_encounter.py",
]
# The leg's flags: nothing on macOS and Linux, --no-default-features on Windows (the matrix says which).
CLI_BUILD = "cargo build -p tet-cli ${{ matrix.cli_features }}"
CLI_TEST = "cargo test -p tet-cli ${{ matrix.cli_features }}"
NOT_WINDOWS = "runner.os != 'Windows'"
GATE = "needs.gate.outputs.code == 'true'"
# Exactly these two conditions; a substring test would let `... && false` through.
WORK_IFS = {GATE, f"{GATE} && {NOT_WINDOWS}"}


class ThreeOs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(CI, encoding="utf-8") as f:
            cls.job = yaml.safe_load(f)["jobs"]["firm-zip"]
        cls.steps = cls.job["steps"]

    def test_matrix_names_all_three_systems(self):
        st = self.job["strategy"]
        self.assertEqual(set(st["matrix"]["os"]), OSES, "the matrix must name macOS, Linux and Windows")
        self.assertIs(st["fail-fast"], False)
        self.assertEqual(self.job["runs-on"], "${{ matrix.os }}")
        self.assertIn("${{ matrix.os }}", self.job["name"], "one check name per OS")

    def test_job_always_starts_and_never_hides_a_failure(self):
        self.assertNotIn("if", self.job)
        self.assertNotIn("continue-on-error", self.job)
        for s in self.steps:
            self.assertNotIn("continue-on-error", s, s.get("name"))

    def test_tet_cli_is_built_and_tested(self):
        runs = [s.get("run", "") for s in self.steps]
        self.assertIn(CLI_BUILD, runs)
        self.assertIn(CLI_TEST, runs)
        # With every python test off Windows, these two are what the Windows leg runs: never an OS condition.
        for s in self.steps:
            if s.get("run") in (CLI_BUILD, CLI_TEST):
                self.assertEqual(s.get("if"), GATE, f"{s.get('name')}: must run on all three systems")

    def test_only_windows_builds_tet_cli_without_zk_and_its_step_names_say_so(self):
        legs = {e["os"]: e for e in self.job["strategy"]["matrix"]["include"]}
        self.assertEqual(set(legs), OSES, "one include entry per system, so no leg's flags are undefined")
        self.assertEqual(legs["windows-latest"]["cli_features"], "--no-default-features")
        self.assertIn("--no-default-features", legs["windows-latest"]["cli_note"])
        self.assertIn("no zk", legs["windows-latest"]["cli_note"])
        for unchanged in ("macos-latest", "ubuntu-latest"):
            self.assertEqual(legs[unchanged]["cli_features"], "", f"{unchanged} builds tet-cli with its default features")
            self.assertEqual(legs[unchanged]["cli_note"], "", f"{unchanged}: step names as before")
        # The two steps, and only they, take the leg's flags; each name ends with the leg's note.
        with_flags = [s for s in self.steps if "matrix.cli_features" in s.get("run", "")]
        self.assertEqual(sorted(s["run"] for s in with_flags), sorted([CLI_BUILD, CLI_TEST]))
        for s in with_flags:
            self.assertTrue(s["name"].endswith("${{ matrix.cli_note }}"), s["name"])
        # No step turns the features off any other way, on any leg.
        for s in self.steps:
            self.assertNotIn("--no-default-features", s.get("run", ""), s.get("name"))

    def test_each_product_folder_test_runs_on_all_three_or_is_listed(self):
        listed = {l.strip() for l in self.job["env"]["NOT_ON_WINDOWS"].splitlines() if l.strip()}
        for t in TESTS:
            if not os.path.exists(os.path.join(ROOT, t)):
                continue
            mine = [s for s in self.steps if t in s.get("run", "")]
            self.assertEqual(len(mine), 1, f"{t}: expected one step, found {len(mine)}")
            cond = mine[0].get("if", "")
            self.assertIn(cond, WORK_IFS, f"{t}: condition {cond!r} is not the gate, or the gate and the Windows exclusion")
            if NOT_WINDOWS in cond:
                self.assertIn(mine[0]["name"], listed, f"{t} skips Windows but is not on NOT_ON_WINDOWS")
            else:
                self.assertNotIn("runner.os", cond, f"{t}: an OS condition other than the Windows exclusion")

    def test_the_printed_list_is_exactly_the_excluded_steps(self):
        listed = {l.strip() for l in self.job["env"]["NOT_ON_WINDOWS"].splitlines() if l.strip()}
        excluded = set()
        for s in self.steps:
            cond = s.get("if", "")
            if "runner.os" in cond or "matrix.os" in cond:
                self.assertIn(NOT_WINDOWS, cond, f"{s.get('name')}: only Windows may be excluded")
                excluded.add(s["name"])
        self.assertEqual(excluded, listed)
        printer = self.steps[0]
        self.assertNotIn("if", printer, "the list is printed on every system, before anything can stop the job")
        self.assertIn("$NOT_ON_WINDOWS", printer["run"])


if __name__ == "__main__":
    sys.exit(0 if unittest.main(exit=False).result.wasSuccessful() else 1)
