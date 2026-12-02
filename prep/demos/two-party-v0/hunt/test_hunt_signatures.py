#!/usr/bin/env python3
"""An export is checked under the chain the record is checked under, never under its own chain.json.
Real notebook.py and tet-cli, nothing mocked; every fixture is made in a temporary folder.

    TET_CLI=/path/to/tet-cli python3 -m unittest prep/demos/two-party-v0/hunt/test_hunt_signatures.py
"""

import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import twoparty as tp  # noqa: E402

nb = tp.nb
CHAIN = {"TET_CHAIN_ID": "tet-two-party-signature-cases",
         "TET_GENESIS_HASH": "0x" + hashlib.sha256(b"two-party signature cases").hexdigest()}
AGREED = tp.agreed_of(b"a made-up document", bytes(32))


def notebook(*argv, stdin=None):
    r = subprocess.run([sys.executable, tp.NOTEBOOK, "--tet-cli", tp.cli()] + list(argv), input=stdin,
                       capture_output=True, text=True, env={**os.environ, **CHAIN})
    if r.returncode != 0:
        raise AssertionError(f"notebook.py {argv[0]}: {r.stderr.strip()[-300:]}")
    return r.stdout


@unittest.skipUnless(os.path.isfile(tp.cli()), "set TET_CLI to a tet-cli binary")
class ChainOfAnExport(unittest.TestCase):
    def setUp(self):
        saved = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(saved)))
        os.environ.update(CHAIN)
        self.t = tempfile.mkdtemp(prefix="two-party-signature-cases-")
        self.addCleanup(shutil.rmtree, self.t)
        self.scratch = os.path.join(self.t, "scratch")
        os.makedirs(self.scratch)
        self.A, self.B = self.new_notebook("A"), self.new_notebook("B")
        self.cenv = nb.chain_env(self.A)

    def new_notebook(self, n):
        d = os.path.join(self.t, n)
        notebook("init", "--dir", d)
        notebook("record", "--dir", d, "--source", "stdin-json", stdin='{"value": "start", "unit": "note"}')
        return d

    def raw(self, d, record):
        """The key holder's own signature over any bytes, with tet-cli directly."""
        p = os.path.join(self.scratch, "raw-" + tp.sha(record)[:16] + "-" + tp.pin_of(d)[0][12:20])
        with open(p, "wb") as f:
            f.write(record)
        nb.sign(tp.cli(), d, p, tp.PAYLOAD_TYPE, out=p + ".sig.json")
        with open(p + ".sig.json", "rb") as f:
            return f.read()

    def test_export_signed_for_another_chain_than_the_record_is_a_conflict(self):
        other = {"chain_id": "another-chain", "genesis_hash": hashlib.sha256(b"another chain").hexdigest()}
        self.assert_conflict_with(other)

    def test_export_of_the_same_chain_id_with_another_genesis_names_both_genesis_hashes(self):
        """Only the genesis hash differs, so the refusal must name it: chain_id alone reads the same twice."""
        self.assert_conflict_with({"chain_id": CHAIN["TET_CHAIN_ID"],
                                   "genesis_hash": hashlib.sha256(b"another genesis").hexdigest()})

    def assert_conflict_with(self, other):
        rec = tp.make(self.A, self.B, AGREED, "box 1 handed over")
        r = tp.decode(rec)
        sigs = {tp.party_of(r, tp.pin_of(d)): self.raw(d, rec) for d in (self.A, self.B)}
        tp.append(self.A, rec, sigs, tp.pin_of(self.B))
        tp.append(self.B, rec, sigs, tp.pin_of(self.A))
        with open(os.path.join(self.A, "chain.json"), "w") as f:
            json.dump(other, f)
        for p in sorted(glob.glob(os.path.join(self.A, "records", "*.json"))):
            nb.sign(tp.cli(), self.A, p, nb.PAYLOAD_TYPE)  # A's whole log re-signed for the other chain
        exports = {}
        for i, d in enumerate((self.A, self.B)):
            exports[i] = os.path.join(self.t, f"export-{i}")
            notebook("export", "--dir", d, "--out", exports[i])
        problems, _ = tp.check(rec, sigs, [tp.pin_of(self.A), tp.pin_of(self.B)], self.cenv, exports)
        pa = tp.party_of(r, tp.pin_of(self.A))
        # The one reason: A's export names another chain. Every entry in it is validly signed for that
        # chain, so no other check refuses it first.
        self.assertEqual(problems, [f"{pa}: log: export-0/chain.json: names chain {other['chain_id']!r}, genesis "
                                    f"0x{other['genesis_hash']}, not '{CHAIN['TET_CHAIN_ID']}', genesis "
                                    f"{CHAIN['TET_GENESIS_HASH']}, the chain the record is checked under"])
        self.assertIsInstance(problems[0], tp.LogConflict)


if __name__ == "__main__":
    unittest.main()
