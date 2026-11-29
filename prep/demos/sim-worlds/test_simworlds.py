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
        # the log is signed as committed; then one byte of its header is changed (the seed, 7 -> 8) and
        # the copy is checked with the same records and pin
        buf, _, _ = read_log()
        head_end = buf.index(b"\n")
        at = buf.index(b'"seed": 7', 0, head_end) + len(b'"seed": ')
        work = tempfile.mkdtemp(prefix="sim-worlds-header-")
        try:
            os.environ.update(door_permit.CHAIN)
            dev = os.path.join(work, "dev")
            self.assertEqual(simsign.us.notebook(["init", "--dir", dev])[0], 0)
            pin = os.path.join(work, "dev.pin")
            shutil.copy(os.path.join(dev, "device.pin"), pin)
            logp = os.path.join(work, "sim.jsonl")
            with open(logp, "wb") as f:
                f.write(buf)
            simsign.cmd_sign(__import__("argparse").Namespace(log=logp, dir=dev, seconds=1.0))
            copy = os.path.join(work, "copy.jsonl")
            with open(copy, "wb") as f:
                f.write(buf[:at] + b"8" + buf[at + 1:])
            res = simsign.check(copy, dev, pin)
        finally:
            shutil.rmtree(work)
        self.assertEqual([c["i"] for c in res["chunks"] if c["status"] != "checked"], [0])
        self.assertFalse(any(r["checked"] for r in res["rows"]))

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


def run_copy(tmp, damage=None):
    """A copy of the committed run folder with one damage made to its record material, and what the
    page would show about the permit from it (build.permit_view, the same call build.build makes)."""
    run = os.path.join(tmp, "run")
    shutil.rmtree(run, ignore_errors=True)
    shutil.copytree(FIXTURE, run)
    if damage:
        damage(os.path.join(run, "record"))
    with open(os.path.join(run, "permit.json"), encoding="utf-8") as f:
        return build.permit_view(run, json.load(f))["record_check"]


def fixture_record():
    """The committed record's bytes and its decoded fields, and the letters the record gives R-2 and
    the door controller (found by matching each pin file against the record's key ids)."""
    with open(os.path.join(FIXTURE, "record", "accepted.record.bin"), "rb") as f:
        b = f.read()
    rec = build.tp.decode(b)
    with open(os.path.join(FIXTURE, "record", "R.pin"), encoding="utf-8") as f:
        m = build.nb.PIN_RE.fullmatch(f.read())
    r = build.tp.party_of(rec, (m.group(1), m.group(2)))
    return b, rec, r, ("b" if r == "a" else "a")


def edit_labels(run):
    """permit.json's request and names changed to say something else: none of it is covered."""
    p = os.path.join(run, "permit.json")
    with open(p, encoding="utf-8") as f:
        permit = json.load(f)
    permit["request"] = "open every door, any number of times"
    permit["names"] = {"R": "a label the run made up for R", "D": "a label the run made up for D"}
    with open(p, "w", encoding="utf-8") as f:
        json.dump(permit, f)


def other_record_half(side, i):
    """Replace one half (0 Ed25519, 1 ML-DSA-44) of SIDE's signature on the accepted record by the same
    key's half over the refused second record. That half is a valid signature, by the pinned key, over
    other bytes; the other half is left as it was, so only a check of this half can refuse it."""
    def damage(box):
        with open(os.path.join(box, f"accepted.sig.{side}.json"), encoding="utf-8") as f:
            env = json.load(f)
        with open(os.path.join(box, f"refused.sig.{side}.json"), "rb") as f:
            other_bytes = f.read()
        with open(os.path.join(box, "refused.record.bin"), "rb") as f:
            other_record = f.read()
        other = json.loads(other_bytes)
        assert env["signatures"][i]["keyid"] == other["signatures"][i]["keyid"]
        assert env["signatures"][i]["sig"] != other["signatures"][i]["sig"]
        # the borrowed envelope is a good signature over its own record, so its halves are valid ones
        assert build.tp.signature_problem(other_record, other_bytes, (env["signatures"][0]["keyid"], env["signatures"][1]["keyid"]),
                                          build.nb.chain_env(os.path.join(box, "export-D"))) is None
        env["signatures"][i] = other["signatures"][i]
        with open(os.path.join(box, f"accepted.sig.{side}.json"), "w", encoding="utf-8") as f:
            json.dump(env, f, indent=2)
    return damage


class RecordCheckedAtBuild(unittest.TestCase):
    """The permit panel shows only what the two-party check, run by build.py on the run folder's
    record material, says now. Each damage below must be refused for its own reason."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="sim-worlds-record-")
        with open(os.path.join(FIXTURE, "record", "accepted.record.bin"), "rb") as f:
            rec = build.tp.decode(f.read())
        with open(os.path.join(FIXTURE, "record", "R.pin"), encoding="utf-8") as f:
            m = build.nb.PIN_RE.fullmatch(f.read())
        cls.r = build.tp.party_of(rec, (m.group(1), m.group(2)))   # R-2's letter in the record
        cls.d = "b" if cls.r == "a" else "a"

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def test_the_committed_record_checks_valid_at_build_time(self):
        rc = run_copy(self.tmp)
        self.assertEqual((rc["ran"], rc["verdict"], rc["problems"], rc["notes"]),
                         (True, ["SIGNATURES: valid", "LOGS: as promised"], [], []))
        self.assertEqual(sorted(rc["seals"]), ["D", "R"])
        self.assertEqual(rc["cited"], 1)

    def test_with_a_refused_signature_the_permit_is_not_counted_from_the_export(self):
        # the exports are all there and intact; only the signature check refuses, so only build.py's
        # "not problems" guard can keep the count off the page
        rc = run_copy(self.tmp, other_record_half("R", 1))
        self.assertEqual(rc["verdict"][0], "SIGNATURES: invalid")
        self.assertTrue(all(os.path.isdir(os.path.join(FIXTURE, "record", "export-" + n)) for n in ("D", "R")))
        self.assertNotIn("cited", rc)
        self.assertNotIn("d_seq", rc)

    def test_ed25519_half_of_r2_over_another_record_is_refused(self):
        rc = run_copy(self.tmp, other_record_half("R", 0))
        self.assertEqual(rc["verdict"], ["SIGNATURES: invalid", "LOGS: not checked"])
        self.assertEqual(rc["problems"], [f"{self.r}: signature: ed25519 signature verification failed: Ed25519Failed"])
        self.assertNotIn("R", rc["seals"])

    def test_ml_dsa_44_half_of_r2_over_another_record_is_refused(self):
        rc = run_copy(self.tmp, other_record_half("R", 1))
        self.assertEqual(rc["verdict"], ["SIGNATURES: invalid", "LOGS: not checked"])
        self.assertEqual(rc["problems"], [f"{self.r}: signature: ml-dsa-44 signature verification failed: invalid ml-dsa signature"])
        self.assertNotIn("R", rc["seals"])

    def test_ed25519_half_of_the_door_over_another_record_is_refused(self):
        rc = run_copy(self.tmp, other_record_half("D", 0))
        self.assertEqual(rc["problems"], [f"{self.d}: signature: ed25519 signature verification failed: Ed25519Failed"])
        self.assertNotIn("D", rc["seals"])

    def test_ml_dsa_44_half_of_the_door_over_another_record_is_refused(self):
        rc = run_copy(self.tmp, other_record_half("D", 1))
        self.assertEqual(rc["problems"], [f"{self.d}: signature: ml-dsa-44 signature verification failed: invalid ml-dsa signature"])
        self.assertNotIn("D", rc["seals"])

    def test_one_changed_record_byte_is_refused_by_both_signatures_and_both_logs(self):
        def damage(box):
            p = os.path.join(box, "accepted.record.bin")
            with open(p, "rb") as f:
                b = f.read()
            i = b.index(b",16:open door 3 once") - 1   # last hex digit of the agreed hash, before ",16:"
            assert b[i:i + 1] in b"0123456789abcdef", b[i - 4:i + 4]
            with open(p, "wb") as f:
                f.write(b[:i] + (b"0" if b[i:i + 1] != b"0" else b"1") + b[i + 1:])
        rc = run_copy(self.tmp, damage)
        self.assertEqual(rc["verdict"], ["SIGNATURES: invalid", f"LOGS: conflict at a, b (cause not shown)"])
        self.assertEqual(rc["problems"], [
            f"{p}: signature: record is not the 626 bytes this envelope signed" for p in (self.d, self.r)] + [
            f"{p}: record 2 is not this record" for p in (self.d, self.r)])
        self.assertEqual(rc["seals"], {})

    def test_a_missing_export_is_named_on_the_logs_line(self):
        rc = run_copy(self.tmp, lambda box: shutil.rmtree(os.path.join(box, "export-R")))
        self.assertEqual(rc["verdict"], ["SIGNATURES: valid", f"LOGS: as promised where an export was given; no export for {self.r}"])
        self.assertEqual(rc["notes"], [f"{self.r}: no export, so nothing here shows that {self.r} kept this record"])
        self.assertEqual(rc["problems"], [])

    def test_missing_record_material_reads_not_checked_here(self):
        rc = run_copy(self.tmp, lambda box: os.remove(os.path.join(box, "accepted.sig.D.json")))
        self.assertEqual(rc, {"ran": False, "said": "not checked here: the run folder has no record/accepted.sig.D.json"})

    def test_the_run_folder_holds_no_private_key(self):
        names = []
        for root, _, files in os.walk(FIXTURE):
            for n in files:
                names.append(os.path.relpath(os.path.join(root, n), FIXTURE))
                with open(os.path.join(root, n), "rb") as f:
                    body = f.read()
                self.assertNotIn(b"PRIVATE KEY", body, n)
                self.assertNotIn(b"TET_MNEMONIC", body, n)
        self.assertEqual([n for n in names if os.path.basename(n) in ("device.key", "device.head", "device.keyid")], [])
        self.assertIn(os.path.join("record", "export-D", "chain.json"), names)


class RecordBoxIsTheSignedRecord(unittest.TestCase):
    """What the page shows inside the record check's box (record_check["covered"]) is read from the
    decoded record bytes, and nothing a file name or permit.json says reaches it."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="sim-worlds-box-")
        cls.bytes, cls.rec, cls.r, cls.d = fixture_record()
        cls.honest = run_copy(cls.tmp)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def test_every_value_in_the_box_is_a_field_of_the_decoded_record(self):
        c = self.honest["covered"]
        self.assertEqual(sorted(c), ["parties", "permit", "record_sha256", "summary"])
        self.assertEqual(c["record_sha256"], hashlib.sha256(self.bytes).hexdigest())
        self.assertEqual(c["summary"], self.rec["summary"])
        self.assertEqual(c["permit"], {"party": self.rec["permit.party"], "id": self.rec["permit.id"]})
        self.assertEqual(sorted(c["parties"]), ["a", "b"])
        for p in ("a", "b"):
            self.assertEqual({k: c["parties"][p][k] for k in ("ed", "ml", "seq")},
                             {k: self.rec[f"{p}.{k}"] for k in ("ed", "ml", "seq")})
            self.assertEqual([s["keyid"] for s in c["parties"][p]["signature"]], [self.rec[p + ".ed"], self.rec[p + ".ml"]])

    def test_editing_the_signed_summary_flips_the_verdict(self):
        def damage(box):
            p = os.path.join(box, "accepted.record.bin")
            with open(p, "rb") as f:
                b = f.read()
            assert b.count(b",16:open door 3 once,") == 1
            with open(p, "wb") as f:
                f.write(b.replace(b",16:open door 3 once,", b",16:open door 4 once,"))
        rc = run_copy(self.tmp, damage)
        self.assertEqual(rc["verdict"][0], "SIGNATURES: invalid")
        self.assertEqual(rc["covered"]["summary"], "open door 4 once")
        self.assertEqual(rc["seals"], {})
        self.assertTrue(all(c["parties"][p]["signature"].startswith("refused: ") for c in [rc["covered"]] for p in ("a", "b")))

    def test_editing_the_runs_labels_changes_nothing_the_check_returns(self):
        run = os.path.join(self.tmp, "labels")
        shutil.rmtree(run, ignore_errors=True)
        shutil.copytree(FIXTURE, run)
        edit_labels(run)
        with open(os.path.join(run, "permit.json"), encoding="utf-8") as f:
            view = build.permit_view(run, json.load(f))
        self.assertEqual(view["record_check"], self.honest)
        self.assertNotIn("request", view["permit"])

    def test_swapped_pin_file_names_leave_the_box_and_the_permit_count_as_they_were(self):
        def swap(box):
            for a, b in (("D.pin", "R.pin"), ("accepted.sig.D.json", "accepted.sig.R.json"), ("export-D", "export-R")):
                os.rename(os.path.join(box, a), os.path.join(box, "tmp"))
                os.rename(os.path.join(box, b), os.path.join(box, a))
                os.rename(os.path.join(box, "tmp"), os.path.join(box, b))
        rc = run_copy(self.tmp, swap)
        self.assertEqual(rc["verdict"], ["SIGNATURES: valid", "LOGS: as promised"])
        self.assertEqual(rc["covered"], self.honest["covered"])
        self.assertEqual(rc["parties"], {"D": self.r, "R": self.d})
        self.assertEqual((rc["cited"], rc["d_seq"]), (1, self.honest["d_seq"]))


class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(os.path.join(HERE, "page.html"), encoding="utf-8") as f:
            cls.html = f.read()
        with open(os.path.join(HERE, "README.md"), encoding="utf-8") as f:
            cls.readme = f.read()

    def test_banner_is_on_screen_outside_every_section(self):
        m = re.search(r'<p id="banner" role="status">Simulation: no robot moved\. ', self.html)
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

    def test_the_record_box_is_filled_only_from_the_record_check(self):
        src = self.html
        body = src[src.index("function recordBox(RC) {"):]
        body = body[:body.index("\nfunction ", 1)]
        self.assertEqual(re.findall(r"\bP\.|\bdata\.|\.names\b|\.request\b|R-2|door controller|\.pin\b", body), [])
        self.assertEqual(re.findall(r'table\("permit",[^)]*\)', src), ['table("permit", box.rows)'])
        self.assertEqual(src.count("recordBox("), 2)  # its definition and the one call in show()

    def test_the_judged_list_and_readme_name_only_the_permit_count_the_check_makes(self):
        # build.py counts the entries of the holder's export, as given, that cite the permit; it never
        # sees a second use or the refused request, so neither may be named as judged
        src = self.html
        fn = src[src.index("function judged(RC) {"):]
        fn = fn[:fn.index("\nfunction ", 1)]
        ul = re.search(r'<ul id="judged">(.*?)</ul>', src, re.S).group(1)
        rd = self.readme[self.readme.index("## What the check judges"):self.readme.index("## What it does not judge")]
        for where, text in (("judged()", fn), ('<ul id="judged">', ul), ("README", rd)):
            # the synonyms of a second use, in both languages the page writes; English compared lower-cased
            for words in ("second use", "second request", "2回目", "used once", "used only once",
                          "used twice", "second time", "more than once", "reused", "re-used",
                          "2回", "二回", "2度", "二度", "複数回", "再使用", "再利用"):
                self.assertNotIn(words, text.lower(), where)
        self.assertIn("cite the permit (${RC.cited})", fn)
        self.assertIn("as given, cite the permit", rd.replace("\n  ", " "))
        nj = re.search(r'<ul id="not-judged">(.*?)</ul>', src, re.S).group(1)
        li = re.search(r'<li id="second-use-not-seen">(.*?)</li>', nj, re.S)
        self.assertIsNotNone(li)
        self.assertIn("a second use would not be seen", li.group(1))

    def test_page_says_the_pins_are_supplied_with_the_demo(self):
        m = re.search(r'<ul id="not-judged">(.*?)</ul>', self.html, re.S)
        li = re.search(r'<li id="pins-self-supplied">(.*?)</li>', m.group(1), re.S)
        self.assertIsNotNone(li)
        for words in ("supplied with this demo", "The page trusts the keys it was given",
                      'this page would read "valid"', "It does not show who holds the keys"):
            self.assertIn(words, li.group(1))

    def test_the_panel_source_sentence_names_the_record_check_for_the_permit_row(self):
        # the permit row shows d_seq from the check of the record (build.py), not a number from a log
        # chunk, so the page may not say that every panel number comes from the chunks
        en = re.search(r'<p id="panel-source">(.*?)</p>', self.html, re.S)
        ja = re.search(r'<p class="ja" id="panel-source-ja">(.*?)</p>', self.html, re.S)
        self.assertIsNotNone(en)
        self.assertIsNotNone(ja)
        self.assertIn("the simulator's numbers in the replay panel", en.group(1))
        self.assertIn("The panel's chunk rows (which chunk, its record in the log, its sha256 and its verdict) "
                      "are that check's own result.", en.group(1))
        self.assertIn("the record number it names comes from the check of the permit's record, not from the log",
                      en.group(1))
        self.assertIn("パネルのチャンクの行(どのチャンクか、ログの中の記録、sha256、判定)は、その確認自身の結果です。",
                      ja.group(1))
        self.assertIn("その行が示す記録番号は、ログからではなく、許可の記録の確認から来ています。", ja.group(1))
        self.assertIn("the permit row's record number comes from the check of the permit's record",
                      self.readme.replace("\n  ", " "))
        for text in (self.html, self.readme.replace("\n  ", " ")):
            for words in ("every number in the replay panel", "数字は、すべて"):
                self.assertNotIn(words, text)

    def test_the_record_box_points_to_the_pins_line(self):
        src = self.html
        m = re.search(r'<p id="record-pins-pointer">(.*?)</p>', src, re.S)
        self.assertIsNotNone(m)
        # right under the record box, before the labels the check does not cover
        self.assertLess(src.index('<div id="record-box"'), m.start())
        self.assertLess(m.start(), src.index("<h3>Not covered by the record check"))
        links = re.findall(r'<a href="#([^"]+)">', m.group(1))
        self.assertEqual(links, ["pins-self-supplied", "pins-self-supplied"])  # English, then Japanese
        self.assertIn('<span class="ja"><a href="#pins-self-supplied">', m.group(1))
        self.assertEqual(len(re.findall(r'\bid="pins-self-supplied"', src)), 1)
        self.assertRegex(src, r'<li id="pins-self-supplied">Whose keys these are\.')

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

    def test_panel_has_its_15_rows_and_the_permit_its_7(self):
        self.assertEqual(self.seen["panel_rows"], 15)
        self.assertEqual(self.seen["permit_rows"], 7)

    def test_permit_table_shows_the_record_check_made_in_this_build(self):
        t = dict(self.seen["permit_table"])
        self.assertEqual(t["check of the record, made when this page was built"], "SIGNATURES: valid; LOGS: as promised")
        self.assertEqual(t["what that check found"], "nothing")
        self.assertTrue(self.seen["judged_record"])

    def test_every_row_in_the_record_box_is_the_check_or_a_field_of_the_decoded_record(self):
        b, rec, _, _ = fixture_record()
        t = dict(self.seen["permit_table"])
        self.assertEqual(sorted(t), sorted([
            "check of the record, made when this page was built", "what that check found",
            "summary, from the signed bytes", "permit, from the signed bytes",
            "party a's signature, two seals", "party b's signature, two seals",
            "permit cited in its holder's export"]))
        self.assertEqual(t["summary, from the signed bytes"], rec["summary"])
        self.assertEqual(t["permit, from the signed bytes"], f"{rec['permit.id']}, held by party {rec['permit.party']}")
        for p in ("a", "b"):
            self.assertEqual([x.split(" ")[0] for x in t[f"party {p}'s signature, two seals"].split("\n")], ["tet-ed25519", "tet-mldsa44"])
        box = self.seen["record_box"]
        self.assertIn(hashlib.sha256(b).hexdigest(), box["scope"])
        self.assertTrue(box["scope"].startswith("The record check covers exactly this: the two signatures given with the record, each over these record bytes"), box["scope"])
        for label in ("R-2", "door controller", "D.pin", "R.pin", "delivery robot"):
            self.assertNotIn(label, box["text"])
        self.assertIn(f'signed summary reads "{rec["summary"]}"', self.seen["judged_record_text"])

    def test_the_pins_line_and_the_log_verdicts_scope_are_on_the_page(self):
        self.assertIn("supplied with this demo", self.seen["pins_line"] or "")
        self.assertRegex(self.seen["verdict_honest"], r"^VALID / 有効\. Covers only: the log notebook's signatures over these \d+ chunks' bytes, each chunk's sha256, and their order in the file\.")

    def test_a_damaged_log_shows_its_refused_rows_as_not_shown(self):
        for case in ("change", "drop", "swap"):
            seen = self.seen["damaged"][case]
            self.assertTrue(seen["verdict"].startswith("INVALID / 無効"), (case, seen))
            self.assertEqual(seen["state"], "INVALID: not shown", (case, seen))
            self.assertTrue(seen["hidden"].startswith(f"Not shown: this row is in chunk {seen['chunk']}, which reads INVALID"), (case, seen))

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
        self.assertTrue((self.seen["banner"] or "").startswith("Simulation: no robot moved. "), self.seen["banner"])


class PageInBrowserRecordRefused(unittest.TestCase):
    """The page built from a run folder whose R-2 signature has its ML-DSA-44 half taken from another
    record, from one with no record material, and from one whose permit.json labels were edited (with
    the unedited run beside it): the permit table says what the check said, and only that."""

    @classmethod
    def setUpClass(cls):
        why = browser_skip_reason()
        if why:
            raise unittest.SkipTest(why)
        import subprocess
        cls.tmp = tempfile.mkdtemp(prefix="sim-worlds-page-record-")
        cls.seen = {}
        for name, damage in (("half", other_record_half("R", 1)),
                             ("none", lambda box: shutil.rmtree(box)),
                             ("honest", lambda box: None),
                             ("labels", lambda box: edit_labels(os.path.dirname(box))),
                             ("noexport", lambda box: [shutil.rmtree(os.path.join(box, "export-" + n)) for n in ("D", "R")])):
            run = os.path.join(cls.tmp, name)
            shutil.copytree(FIXTURE, run)
            damage(os.path.join(run, "record"))
            build.build(run, os.path.join(cls.tmp, name + "-out"))
            p = subprocess.run(["node", os.path.join(HERE, "page_check.mjs"), os.path.join(cls.tmp, name + "-out", "door3.json")],
                               capture_output=True, text=True, timeout=180)
            if p.returncode != 0:
                raise AssertionError(f"page_check.mjs exited {p.returncode}: {p.stderr.strip()[-400:]}")
            cls.seen[name] = json.loads(p.stdout.strip().splitlines()[-1])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def test_a_borrowed_ml_dsa_44_half_is_shown_refused(self):
        # the rows are named by the letter the signed record gives each party, not by file name
        _, _, r, d = fixture_record()
        t = dict(self.seen["half"]["permit_table"])
        self.assertEqual(self.seen["half"]["page_errors"], [])
        self.assertEqual(t.get("check of the record, made when this page was built"), "SIGNATURES: invalid; LOGS: not checked")
        self.assertRegex(t.get(f"party {r}'s signature, two seals") or "", r"^refused: [ab]: signature: ml-dsa-44 signature verification failed: invalid ml-dsa signature$")
        self.assertTrue((t.get(f"party {d}'s signature, two seals") or "").startswith("tet-ed25519 "))

    def test_without_exports_the_permits_use_is_neither_shown_nor_named_as_judged(self):
        seen = self.seen["noexport"]
        t = dict(seen["permit_table"])
        self.assertEqual(t.get("permit cited in its holder's export"), "not checked here")
        self.assertTrue((seen["judged_record_text"] or "").startswith("Both signatures on the record"), seen["judged_record_text"])
        self.assertNotIn("second use", seen["judged_record_text"])
        self.assertNotIn("cite the permit", seen["judged_record_text"])
        honest = self.seen["honest"]["judged_record_text"]
        self.assertIn(", and how many entries of the holder's export, as given with the record, cite the permit (1)", honest)
        self.assertNotIn("second use", honest)

    def test_an_invalid_record_is_not_called_signed_in_the_box(self):
        box, t = self.seen["half"]["record_box"], dict(self.seen["half"]["permit_table"])
        self.assertEqual(t.get("check of the record, made when this page was built"), "SIGNATURES: invalid; LOGS: not checked")
        self.assertNotIn("signed bytes", box["scope"] + box["text"] + "".join(t))
        self.assertIn("summary, from the record bytes, whose signatures the check refused", t)
        self.assertIn("signed bytes", self.seen["honest"]["record_box"]["scope"])

    def test_an_invalid_record_is_not_called_signed_in_the_judged_item(self):
        text = self.seen["half"]["judged_record_text"] or ""
        self.assertTrue(text.startswith("Both signatures on the record whose bytes give the summary"), text)
        self.assertNotIn("signed summary", text)
        self.assertIn("(the check refused these signatures)", text)

    def test_labels_the_run_made_up_stay_outside_the_box_and_change_nothing_in_it(self):
        honest, edited = self.seen["honest"], self.seen["labels"]
        self.assertEqual(edited["record_box"], honest["record_box"])
        for words in ("open every door", "a label the run made up"):
            self.assertNotIn(words, edited["record_box"]["text"])
        self.assertEqual(sorted(v for _, v in edited["permit_outside"] if v.startswith("a label")),
                         ["a label the run made up for D", "a label the run made up for R"])

    def test_no_record_material_reads_not_checked_here_and_judges_no_record(self):
        t = dict(self.seen["none"]["permit_table"])
        self.assertTrue(t["check of the record"].startswith("not checked here: the run folder has no record/"), t)
        self.assertNotIn("check of the record, made when this page was built", t)
        self.assertFalse(self.seen["none"]["judged_record"])
        self.assertEqual(self.seen["none"]["page_errors"], [])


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
