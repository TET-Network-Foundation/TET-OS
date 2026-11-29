"""Checks on a freshly made sample set: a format refusal is not called an invalid signature, and what the
README tells an outside verifier. Needs TET_CLI (a built tet-cli); no network."""

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TP = os.path.normpath(os.path.join(HERE, ".."))
SAMPLES_PY = os.path.join(TP, "samples.py")
README = os.path.join(TP, "README.md")


def run(argv, env=None, **kw):
    e = dict(os.environ)
    e.update(env or {})
    return subprocess.run(argv, capture_output=True, text=True, env=e, **kw)


class SampleSet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.environ.get("TET_CLI"):
            raise unittest.SkipTest("TET_CLI is not set")
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = os.path.join(cls.tmp.name, "set")
        r = run([sys.executable, "-I", SAMPLES_PY, "make", cls.out])
        if r.returncode != 0:
            raise RuntimeError("make failed: " + r.stdout + r.stderr)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def chain_env(self):
        c = json.load(open(os.path.join(self.out, "honest-1", "chain.json")))
        return {"TET_CHAIN_ID": c["chain_id"], "TET_GENESIS_HASH": c["genesis_hash"]}

    def verify(self, env_obj, payload):
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "p")
            open(p, "wb").write(payload)
            open(p + ".sig.json", "w").write(json.dumps(env_obj))
            return run([os.environ["TET_CLI"], "agent", "verify", "--sig", p + ".sig.json", "--payload", p],
                       self.chain_env()).returncode

    def env_of(self, folder, side):
        return json.load(open(os.path.join(self.out, folder, f"sig-{side}.json")))

    def record_of(self, folder):
        return open(os.path.join(self.out, folder, "record.bin"), "rb").read()

    def test_one_key_both_parties_sample_does_not_say_valid_signatures_are_invalid(self):
        # tet-cli accepts both envelopes over record.bin, so a SIGNATURES line that says "invalid"
        # names the wrong thing: the record's two parties are the problem, not the signatures.
        folder = "broken-f-one-key-both-parties"
        rec = self.record_of(folder)
        for side in "ab":
            self.assertEqual(self.verify(self.env_of(folder, side), rec), 0)
        r = run([sys.executable, "-I", SAMPLES_PY, "check", os.path.join(self.out, folder)])
        lines = r.stdout.splitlines()
        # The verdict lines follow FROM and CHAIN.
        self.assertEqual(lines[2:5], ["SIGNATURES: valid", "LOGS: not checked: the record is not a v0 record",
                                      "RECORD: not a v0 record"])
        self.assertEqual(r.returncode, 1)

    def test_readme_tells_a_verifier_how_to_bind_tet_cli_to_chain_json(self):
        # Without TET_CHAIN_ID and TET_GENESIS_HASH, `tet-cli agent verify` panics (exit 101) on a sample.
        r = run([os.environ["TET_CLI"], "agent", "verify", "--sig",
                 os.path.join(self.out, "honest-1", "sig-a.json"), "--payload",
                 os.path.join(self.out, "honest-1", "record.bin")],
                {"TET_CHAIN_ID": "", "TET_GENESIS_HASH": ""})
        self.assertNotEqual(r.returncode, 0)  # the reader's first try fails...
        text = open(README).read()
        self.assertIn("TET_CHAIN_ID", text)  # ...so the README has to say what to set
        self.assertIn("TET_GENESIS_HASH", text)

    def test_readme_describes_pin_files_and_export_layout_for_an_independent_checker(self):
        text = open(README).read()
        self.assertIn("tet-ed25519:", text)  # what a pin file holds
        self.assertIn("chain.txt", text)  # what an export holds that a verifier must walk


if __name__ == "__main__":
    unittest.main()
