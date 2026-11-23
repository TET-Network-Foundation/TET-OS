#!/usr/bin/env python3
"""Tests for the Door 3 world. Simulation: no robot moved.

    TET_CLI=... python3 prep/demos/sim-worlds/test_simworlds.py

Fixture, Permit and Page need a tet-cli build and no MuJoCo; they read the committed log in
fixtures/door3-seed7, which MuJoCo wrote (simrun.py), with its sha256 pinned below. Simulator needs
MuJoCo and is skipped where it is not installed, with that reason (CI does not install it).
Signs for a made-up chain with test keys; contacts nothing.
"""

import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import build  # noqa: E402
import simsign  # noqa: E402
import permit as door_permit  # noqa: E402

FIXTURE = build.FIXTURE
LOG = os.path.join(FIXTURE, "sim.jsonl")
MODEL = os.path.join(HERE, "worlds", "door3.xml")
# The sha256 of the committed log, written by simrun.py --world door3 --seed 7 under MuJoCo.
PINNED_LOG_SHA256 = "9512002d13f4de6e119ae193940476503b9890ba99af102d3a742667351bf572"

try:
    import mujoco  # noqa: F401
    HAVE_MUJOCO = True
except ImportError:
    HAVE_MUJOCO = False


def read_log():
    with open(LOG, "rb") as f:
        buf = f.read()
    lines = [json.loads(x) for x in buf.decode("utf-8").splitlines()]
    return buf, lines[0], lines[1:]


class Fixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="sim-worlds-test-")
        cls.out = build.build(FIXTURE, cls.tmp)
        cls.cases = cls.out["cases"]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def test_committed_log_is_the_pinned_one(self):
        with open(LOG, "rb") as f:
            self.assertEqual(hashlib.sha256(f.read()).hexdigest(), PINNED_LOG_SHA256)

    def test_header_names_model_hash_time_step_seed_and_mujoco_version(self):
        _, head, _ = read_log()
        with open(MODEL, "rb") as f:
            self.assertEqual(head["model_sha256"], hashlib.sha256(f.read()).hexdigest())
        self.assertEqual(head["kind"], "header")
        self.assertEqual(head["timestep"], 0.002)
        self.assertEqual(head["seed"], 7)
        self.assertRegex(head["mujoco"], r"^[0-9]+\.[0-9]+\.[0-9]+")

    def test_rows_hold_every_logged_field(self):
        _, head, rows = read_log()
        for row in rows:
            self.assertEqual(set(row) - {"event"}, {"t", "r2", "joints", "contacts", "parcel"})
            self.assertEqual(set(row["joints"]), {"wheel_l", "wheel_r", "tray", "door3_hinge"})
            self.assertEqual(len(row["r2"]), 4)
            self.assertEqual(len(row["parcel"]), 7)
        step = 1.0 / head["rate_hz"]
        regular = [r for r in rows if "event" not in r]
        gaps = {round(b["t"] - a["t"], 3) for a, b in zip(regular, regular[1:])}
        self.assertEqual(gaps, {round(step, 3)})

    def test_honest_log_checks_valid_in_every_chunk(self):
        res = self.cases["honest"]
        self.assertEqual(res["verdict"], "VALID", res["file"])
        self.assertEqual([c["status"] for c in res["chunks"]], ["checked"] * self.out["chunks_signed"])
        self.assertGreater(self.out["chunks_signed"], 10)
        self.assertTrue(all(r["checked"] for r in res["rows"]))

    def damaged_chunk(self, case):
        res = self.cases[case]
        k = res["damaged_chunk"]
        self.assertEqual(res["verdict"], "INVALID")
        return res, {c["i"]: c for c in res["chunks"]}, k

    def test_changed_sample_is_refused_at_its_chunk_for_its_hash(self):
        res, by_i, k = self.damaged_chunk("change")
        self.assertEqual(by_i[k]["reasons"], ["sha256: the file's bytes in this range are not the signed ones"])
        self.assertEqual([c["i"] for c in res["chunks"] if c["status"] != "checked"], [k])

    def test_dropped_chunk_is_refused_from_its_place_on(self):
        res, by_i, k = self.damaged_chunk("drop")
        self.assertIn("sha256: the file's bytes in this range are not the signed ones", by_i[k]["reasons"])
        self.assertTrue(all(c["status"] == "checked" for c in res["chunks"] if c["i"] < k))
        self.assertTrue(any(w.startswith("bytes: the file ends at") for w in by_i[max(by_i)]["reasons"]))

    def test_swapped_chunks_are_both_refused_for_their_hash(self):
        res, by_i, k = self.damaged_chunk("swap")
        for i in (k, k + 1):
            self.assertEqual(by_i[i]["reasons"], ["sha256: the file's bytes in this range are not the signed ones"])
        self.assertEqual([c["i"] for c in res["chunks"] if c["status"] != "checked"], [k, k + 1])

    def test_no_row_of_a_refused_chunk_is_marked_checked(self):
        for case in ("change", "drop", "swap"):
            res = self.cases[case]
            bad = {c["i"] for c in res["chunks"] if c["status"] != "checked"}
            marked = [r for r in res["rows"] if r["chunk"] in bad and r["checked"]]
            self.assertEqual(marked, [], case)

    def test_a_changed_header_leaves_no_row_marked_checked(self):
        buf, _, _ = read_log()
        parts = simsign.chunks(buf)
        rows = [{"i": i, "off": off, "len": n, "status": "refused" if i == 0 else "checked"}
                for i, (off, n, _, _) in enumerate(parts)]
        self.assertFalse(any(r["checked"] for r in simsign.replay_rows(buf, rows)))

    def test_episode_door_opens_once_and_stays_shut_on_the_second_request(self):
        _, _, rows = read_log()
        events = [(r["t"], r["event"]) for r in rows if "event" in r]
        asks = [e for e in events if e[1].startswith("ask ")]
        self.assertEqual([e[1] for e in asks], ["ask 1: door 3 opens", "ask 2: door 3 stays closed, request refused"])
        door = [(r["t"], r["joints"]["door3_hinge"][0]) for r in rows]
        self.assertLess(max(a for t, a in door if t <= asks[0][0]), 0.02)
        self.assertGreater(max(a for t, a in door if asks[0][0] < t < asks[1][0]), 1.4)
        self.assertLess(max(a for t, a in door if t >= asks[1][0]), 0.05)

    def test_parcel_ends_on_the_floor_of_room_3_and_r2_back_in_the_hallway(self):
        _, _, rows = read_log()
        x, y, z = rows[-1]["parcel"][:3]
        self.assertTrue(7.5 < x < 10.5 and 1.1 < y < 4.1, (x, y))
        self.assertLess(z, 0.1)
        self.assertLess(rows[-1]["r2"][1], 0.9)


class Permit(unittest.TestCase):
    def test_second_request_with_the_same_permit_is_refused_by_the_door_notebook(self):
        work = tempfile.mkdtemp(prefix="sim-worlds-permit-")
        try:
            p = door_permit.Door3Permit(os.path.join(work, "p"))
            self.assertTrue(p.ask())
            self.assertFalse(p.ask())
            self.assertRegex(p.asks[1]["refusal"], r"permit: [0-9a-f]+ was already used by record [0-9]+$")
            self.assertEqual(p.asks[1]["signed_by"], ["D", "R"])
            chk = p.outside_check()
            self.assertEqual(chk["verdict"], ["SIGNATURES: valid", "LOGS: as promised"])
            self.assertEqual(chk["cited"], 1)
        finally:
            shutil.rmtree(work)


class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(os.path.join(HERE, "page.html"), encoding="utf-8") as f:
            cls.html = f.read()
        with open(os.path.join(HERE, "README.md"), encoding="utf-8") as f:
            cls.readme = f.read()

    def test_banner_is_on_screen_outside_every_section(self):
        m = re.search(r'<p id="banner" role="status">simulation: no robot moved', self.html)
        self.assertIsNotNone(m)
        self.assertLess(m.start(), self.html.index("<main>"))
        self.assertIn("position:sticky", self.html)

    def test_page_says_test_keys_and_simulator_numbers(self):
        self.assertIn('<p id="test-keys">The keys are test keys, made and kept in software, in this simulation. '
                      'No real device holds them.</p>', self.html)
        self.assertIn("<li>The numbers are a simulator's; they say nothing about a real machine.", self.html)

    def test_page_reads_only_its_own_folder_and_the_vendored_library(self):
        for url in re.findall(r'(?:src|href)="([^"]+)"|fetch\("([^"]+)"\)|from "([^"]+)"', self.html):
            u = next(x for x in url if x)
            self.assertFalse(re.match(r"[a-z]+:|//", u), u)
        self.assertNotRegex(self.html, r"https?://")

    def test_page_and_readme_keep_the_wording_rules(self):
        for text in (self.html, self.readme):
            self.assertIsNone(re.search(r"\b20[0-9]{2}-[0-9]{2}-[0-9]{2}\b|\b[0-2]?[0-9]:[0-5][0-9]\b", text))
            for word in ("Tesla", "Optimus", "Boston Dynamics", "Unitree", "Figure AI", "safety function is",
                         "real robot moved", "guarantee"):
                self.assertNotIn(word, text)

    def test_page_draws_only_rows_marked_checked(self):
        self.assertIn("if (!r || !r.checked || !r.row", self.html)
        # one definition and one call, and the call is reached only past the checked test above
        self.assertEqual(len(re.findall(r"\bpose\(", self.html)), 2)
        self.assertLess(self.html.index("if (!r || !r.checked || !r.row"), self.html.index("if (row) pose(row);"))


def browser_skip_reason():
    """Why the page cannot be opened here, or None. Installs nothing; CI has no browser for it."""
    pw = os.environ.get("PLAYWRIGHT_CORE")
    if not pw or not os.path.isdir(pw):
        return "PLAYWRIGHT_CORE does not name a playwright-core folder here (CI does not set it)"
    if not shutil.which("node"):
        return "node is not on PATH"
    if not os.path.exists(os.path.join(PAGE_RUN, "sim.jsonl")):
        return "no simulator log to build the page from (set SIM_WORLDS_RUN to a simrun.py output)"
    return None


# The run the page is built from: the committed fixture, or a simrun.py output named by SIM_WORLDS_RUN.
PAGE_RUN = os.environ.get("SIM_WORLDS_RUN") or FIXTURE


class PageInBrowser(unittest.TestCase):
    """Opens page.html in a headless Chromium (page_check.mjs), served on 127.0.0.1 only."""

    @classmethod
    def setUpClass(cls):
        why = browser_skip_reason()
        if why:
            raise unittest.SkipTest(why)
        cls.tmp = tempfile.mkdtemp(prefix="sim-worlds-page-test-")
        build.build(PAGE_RUN, cls.tmp)
        import subprocess
        p = subprocess.run(["node", os.path.join(HERE, "page_check.mjs"), os.path.join(cls.tmp, "door3.json")],
                           capture_output=True, text=True, timeout=180)
        if p.returncode != 0:
            raise AssertionError(f"page_check.mjs exited {p.returncode}: {p.stderr.strip()[-400:]}")
        cls.seen = json.loads(p.stdout.strip().splitlines()[-1])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def test_page_loads_without_a_script_error(self):
        self.assertEqual(self.seen["page_errors"], [])

    def test_page_writes_no_console_error(self):
        self.assertEqual(self.seen["console_errors"], [])

    def test_panel_has_its_15_rows_and_the_permit_its_6(self):
        self.assertEqual(self.seen["panel_rows"], 15)
        self.assertEqual(self.seen["permit_rows"], 6)

    def test_view_is_drawn_not_blank(self):
        v = self.seen["views"]["start"]
        self.assertGreater(v["share"], 0.2, v)
        self.assertGreaterEqual(v["colours"], 8, v)

    def test_no_request_leaves_127_0_0_1(self):
        self.assertEqual(self.seen["outside_requests"], [])

    def test_three_camera_views_each_draw_and_are_pressed_from_the_keyboard(self):
        views = {k: v for k, v in self.seen["views"].items() if k != "start"}
        self.assertEqual(sorted(views), ["close", "door", "follow"])
        for name, v in views.items():
            self.assertEqual(v["pressed"], "true", name)
            self.assertGreater(v["drawn"]["share"], 0.2, (name, v))
            self.assertGreaterEqual(v["drawn"]["colours"], 8, (name, v))

    def test_three_camera_views_differ_from_each_other(self):
        # mean brightness difference over the 8 x 8 grid page_check.mjs takes of each view
        views = {k: v["drawn"]["grid"] for k, v in self.seen["views"].items() if k != "start"}
        names = sorted(views)
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                diff = sum(abs(x - y) for x, y in zip(views[a], views[b])) / len(views[a])
                self.assertGreater(diff, 8, (a, b, diff))

    def test_last_event_stays_on_screen_until_the_next(self):
        # opened at t = 20 s: no row there carries an event; the door opened at about 17.6 s
        self.assertRegex(self.seen["event_shown"] or "", r"^1[0-9]\.[0-9]{2} s: ask 1: door 3 opens$")

    def test_banner_is_on_screen(self):
        self.assertTrue((self.seen["banner"] or "").startswith("simulation: no robot moved"), self.seen["banner"])


@unittest.skipUnless(HAVE_MUJOCO, "MuJoCo is not installed here (CI does not install it); the run needs the simulator")
class Simulator(unittest.TestCase):
    def test_a_run_with_seed_7_writes_the_committed_log_bit_for_bit(self):
        import simrun
        out = tempfile.mkdtemp(prefix="sim-worlds-run-")
        try:
            simrun.main(["--world", "door3", "--seed", "7", "--out", out])
            with open(os.path.join(out, "sim.jsonl"), "rb") as a, open(LOG, "rb") as b:
                self.assertEqual(hashlib.sha256(a.read()).hexdigest(), hashlib.sha256(b.read()).hexdigest())
        finally:
            shutil.rmtree(out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
