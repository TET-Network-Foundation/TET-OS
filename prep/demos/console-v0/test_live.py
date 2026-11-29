"""The live check's server route (/api/live/check), on records made by the real tools: jobrecord.py make,
the countersign page's own code (countersign_cli.mjs) and tet-cli. The console is started as a user starts
it (console.py --notebook ...). Each arriving folder is checked by itself: no answer is an earlier one.

    TET_CLI=path/to/tet-cli python3 prep/demos/console-v0/test_live.py
"""

import base64
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_console_v0 as v0  # noqa: E402
import fixtures  # noqa: E402

LOG = b"0 job J-7 start: box 7\n1000 box 7 placed on shelf 3\n2000 job J-7 end\n"
CHANGED_LOG = "log: job.log in the folder is not the one signed: its SHA-256 differs"
HALVES = (("tet-ed25519:", "ed25519 signature verification failed: Ed25519Failed"),
          ("tet-mldsa44:", "ml-dsa-44 signature verification failed: invalid ml-dsa signature"))


def files_of(d):
    """What the page sends: every file of the folder but countersign.html, base64."""
    out = {}
    for n in sorted(os.listdir(d)):
        if n != "countersign.html":
            with open(os.path.join(d, n), "rb") as f:
                out[n] = base64.b64encode(f.read()).decode()
    return out


def flip(files, name, at=-2):
    b = bytearray(base64.b64decode(files[name]))
    b[at] ^= 1
    return dict(files, **{name: base64.b64encode(bytes(b)).decode()})


@unittest.skipUnless(os.path.isfile(v0.TET_CLI) and shutil.which("node"), "set TET_CLI and put node on PATH")
class LiveCheck(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.mkdtemp(prefix="console-live-test-")
        cls.firm = fixtures.notebook_for_jobs(os.path.join(cls.t, "firm"))
        cls.site = fixtures.notebook_for_jobs(os.path.join(cls.t, "site"))
        key = os.path.join(cls.site, "device.key")
        cls.cs = files_of(fixtures.job_record(os.path.join(cls.t, "cs"), cls.firm, LOG, "box 7 placed on shelf 3", key))
        cls.other = files_of(fixtures.job_record(os.path.join(cls.t, "other"), cls.firm, LOG + b"3000 again\n", "box 7 placed on shelf 4", key))
        cls.ours = files_of(fixtures.job_record(os.path.join(cls.t, "ours"), cls.firm, LOG, "box 8 placed on shelf 4"))
        stranger = fixtures.notebook_for_jobs(os.path.join(cls.t, "stranger"))
        pins = os.path.join(cls.t, "pins")  # kept outside every record folder, as a user keeps them
        os.makedirs(pins)
        for label, nb in (("site", cls.site), ("spare", cls.site), ("other", stranger)):
            shutil.copyfile(os.path.join(nb, "device.pin"), os.path.join(pins, label + ".pin"))
        cls.pins = pins
        with open(os.path.join(cls.site, "device.pin")) as f:
            cls.site_pin = f.read().split()
        work = os.path.join(cls.t, "work")
        os.makedirs(os.path.join(work, "records"))
        cls.c = v0.Console(work, ("--notebook", cls.firm, *[x for label in ("site", "spare", "other")
                                  for x in ("--live-pin", f"{label}={os.path.join(pins, label + '.pin')}")]))

    @classmethod
    def tearDownClass(cls):
        cls.c.stop()
        shutil.rmtree(cls.t, ignore_errors=True)

    def live(self, files, label="site", status=200):
        got, j, data = self.c.request("POST", "/api/live/check", json.dumps({"files": files, "label": label}).encode())
        self.assertEqual(got, status, data)
        return j

    def test_a_countersigned_record_is_valid_on_both_sides(self):
        j = self.live(self.cs)
        self.assertEqual(j["state"], "countersigned", j)
        self.assertEqual(j["sides"]["operator"]["state"], "valid", j)
        self.assertEqual(j["sides"]["contact"]["state"], "valid", j)
        h = self.site_pin[0].split(":")[1]
        self.assertEqual(j["sides"]["contact"]["why"], ["Ed25519 and ML-DSA-44: both halves checked",
                         f"countersigned by the key pinned for site ({h[:4]} {h[4:8]})"], j)

    def test_a_correct_countersign_by_another_key_is_refused_by_the_pin_alone(self):
        # self.cs is countersigned, both halves valid, by the site's key; "other" pins a stranger's key, so only
        # the pin can refuse it. The same bytes were VALID just before: no earlier answer is reused.
        self.assertEqual(self.live(self.cs)["state"], "countersigned")
        j = self.live(self.cs, "other")
        self.assertEqual(j["state"], "refused", j)
        why = f"contact: signed by {self.site_pin[0]} {self.site_pin[1]}, not the key pinned for other"
        self.assertEqual(j["reasons"], [why], j)
        self.assertEqual(j["sides"]["contact"], {"state": "refused", "why": [why]}, j)
        self.assertEqual(j["sides"]["operator"]["state"], "valid", j)

    def test_without_a_pin_no_row_is_valid_and_the_words_say_why(self):
        j = self.live(self.cs, None)
        self.assertEqual(j["state"], "unpinned", j)
        h = self.site_pin[0].split(":")[1]
        self.assertEqual(j["sides"]["contact"], {"state": "unpinned", "why": [
            "the signatures match the record, but the site contact's key is not pinned, so this does not show "
            f"that the site you expect countersigned (it was key {h[:4]} {h[4:8]})"]}, j)
        self.assertEqual(j["sides"]["operator"]["state"], "valid", j)
        j = self.live(self.cs, "nobody", status=400)
        self.assertEqual((j["error"], j["detail"]), ("label", "no pin was given at start for that label"), j)

    def test_a_pin_file_changed_after_start_is_refused_not_used(self):
        path = os.path.join(self.pins, "spare.pin")
        self.assertEqual(self.live(self.cs, "spare")["state"], "countersigned")
        shutil.copyfile(os.path.join(self.pins, "other.pin"), path + ".new")
        os.replace(path + ".new", path)
        try:
            j = self.live(self.cs, "spare", status=409)
            self.assertEqual((j["error"], j["detail"]), ("pin-changed", "the pin file for spare changed after the console "
                             "started (or cannot be read); it is not used: start the console again to check against the new pin"), j)
        finally:
            shutil.copyfile(os.path.join(self.pins, "site.pin"), path)
        self.assertEqual(self.live(self.cs, "spare")["state"], "countersigned")
        status, j, _ = self.c.request("POST", "/api/live/pins", b"{}")
        self.assertEqual((status, [(p["label"], p["ed"]) for p in j["pins"]]), (200, [("site", self.site_pin[0]),
                         ("spare", self.site_pin[0]), ("other", j["pins"][2]["ed"])]), j)

    def test_an_operator_signature_that_cannot_be_read_is_refused_on_the_operator_side(self):
        files = dict(self.cs)
        del files["sig-operator.json"]
        j = self.live(files)
        self.assertEqual(j["state"], "refused", j)
        self.assertEqual(j["sides"]["operator"]["state"], "refused", j)
        self.assertEqual(j["sides"]["operator"]["why"], j["reasons"], j)
        self.assertTrue(j["reasons"][0].startswith("sig-operator.json: "), j)

    def test_a_record_only_the_operator_signed_is_waiting_for_countersign(self):
        j = self.live(self.ours)
        self.assertEqual(j["state"], "ours-only", j)
        self.assertEqual(j["sides"]["operator"]["state"], "valid", j)
        self.assertEqual(j["sides"]["contact"], {"state": "waiting", "why": ["waiting for countersign"]}, j)

    def test_one_byte_changed_after_arrival_is_refused_then_the_honest_bytes_are_valid_again(self):
        self.assertEqual(self.live(self.cs)["state"], "countersigned")
        j = self.live(flip(self.cs, "job.log"))
        self.assertEqual(j["state"], "refused", j)
        self.assertEqual(j["reasons"], [CHANGED_LOG], j)
        j = self.live(flip(self.cs, "record.bin"))
        self.assertEqual(j["state"], "refused", j)
        self.assertEqual(j["sides"]["operator"]["state"], "refused", j)
        self.assertEqual(j["sides"]["contact"]["why"], ["contact: countersigned.json: is over other bytes than record.bin"], j)
        self.assertEqual(self.live(self.cs)["state"], "countersigned", "each check is of the bytes sent, nothing else")

    def swapped(self, part, prefix):
        """The honest folder with one half of `part` replaced by the same key's valid signature over the other record."""
        mine, other = json.loads(base64.b64decode(self.cs["countersigned.json"])), json.loads(base64.b64decode(self.other["countersigned.json"]))
        i = next(i for i, s in enumerate(mine[part]["signatures"]) if s["keyid"].startswith(prefix))
        mine[part]["signatures"][i] = next(s for s in other[part]["signatures"] if s["keyid"].startswith(prefix))
        self.assertNotEqual(json.loads(base64.b64decode(self.cs["countersigned.json"]))[part], mine[part])
        out = dict(self.cs, **{"countersigned.json": base64.b64encode(json.dumps(mine).encode()).decode()})
        if part == "operator":
            out["sig-operator.json"] = base64.b64encode(json.dumps(mine["operator"]).encode()).decode()
        return out

    def test_one_half_of_the_operator_broken_at_a_time(self):
        for prefix, why in HALVES:
            with self.subTest(half=prefix):
                j = self.live(self.swapped("operator", prefix))
                self.assertEqual(j["state"], "refused", j)
                self.assertEqual(j["reasons"], [f"operator: {why}"], j)
                self.assertEqual(j["sides"]["operator"], {"state": "refused", "why": [f"operator: {why}"]}, j)
                self.assertEqual(j["sides"]["contact"]["state"], "valid", j)

    def test_one_half_of_the_contact_broken_at_a_time(self):
        for prefix, why in HALVES:
            with self.subTest(half=prefix):
                j = self.live(self.swapped("contact", prefix))
                self.assertEqual(j["state"], "refused", j)
                self.assertEqual(j["reasons"], [f"contact: {why}"], j)
                self.assertEqual(j["sides"]["contact"], {"state": "refused", "why": [f"contact: {why}"]}, j)
                self.assertEqual(j["sides"]["operator"]["state"], "valid", j)

    def test_the_bounds_are_named(self):
        many = {f"f{i}": "" for i in range(17)}
        status, j, _ = self.c.request("POST", "/api/live/check", json.dumps({"files": many}).encode())
        self.assertEqual((status, j["error"]), (413, "too-many-files"), j)
        self.assertEqual(j["detail"], "the folder holds 17 files; at most 16 are read")

    def test_two_names_that_differ_only_in_capitals_get_a_plain_sentence(self):
        # a whole, VALID record plus one more name that folds onto one of its own: every earlier check passes
        status, j, _ = self.c.request("POST", "/api/live/check", json.dumps(
            {"files": dict(self.cs, **{"RECORD.BIN": self.cs["record.bin"]}), "label": "site"}).encode())
        self.assertEqual((status, j["error"]), (400, "same-name"), j)
        self.assertEqual(j["detail"], "the folder holds two files whose names differ only in capital letters (RECORD.BIN "
                         "and record.bin); this computer cannot keep both, so the folder is not checked. Ask the sender "
                         "for the folder again")


if __name__ == "__main__":
    unittest.main()
