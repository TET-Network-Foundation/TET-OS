#!/usr/bin/env python3
"""The site's contact's whole part in the real countersign page, in headless Chromium with every network
request refused, held against the terminal tools on the real path (tet-cli signs and verifies):

- a key made in the page (device.key, device.pin) is the key tet-cli derives from that device.key, and
  its pin is read by notebook.py and accepted by jobrecord.py check as --pin-contact;
- a record countersigned in the page with that key checks VALID with jobrecord.py check and in the page;
- one half of one side at a time swapped for the same key's valid signature over another record: both
  refuse, each naming that half;
- a wrong operator pin is refused in the page, naming the record's operator.

    TET_CLI=<tet-cli> PLAYWRIGHT_DIR=<node_modules/playwright> python3 test_site_in_browser.py

Needs node and a Playwright with its Chromium; not run by CI, which has no Playwright. The page's logic
is also tested in node by test_countersign.mjs, which CI runs.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, os.path.join(ROOT, "tools", "machine-notebook"))
import jobrecord as jr  # noqa: E402
import notebook as nb  # noqa: E402
import samples  # noqa: E402
import twoparty as tp  # noqa: E402

SITE_JS = os.path.join(HERE, "site_in_page.mjs")
COUNTERSIGN_JS = os.path.join(ROOT, "prep", "demos", "product-folder-v0", "countersign_in_page.mjs")
LOG = b"t=0 start job J-7\nt=1 box 7 placed on shelf 3\nt=2 end job J-7\n"
# What tet-cli agent verify says for each half (as test_jobrecord.py), and what the page says.
HALVES = (("tet-ed25519:", "Ed25519", "ed25519 signature verification failed: Ed25519Failed"),
          ("tet-mldsa44:", "ML-DSA-44", "ml-dsa-44 signature verification failed: invalid ml-dsa signature"))


def node(*argv):
    return subprocess.run(["node", *argv], capture_output=True, text=True, timeout=180)


def page_problems(out):
    """The problem lines the page lists: indented, and not the Shows / Does not show items."""
    return [ln[2:] for ln in out.splitlines() if ln.startswith("  ") and not ln.startswith("  - ")]


def terminal_problems(text):
    lines = text.splitlines()
    i = next(i for i, x in enumerate(lines) if x.startswith("VERDICT: "))
    return [ln[2:] for ln in lines[i + 1:] if ln.startswith("  ") and not ln.startswith("  - ")]


@unittest.skipUnless(os.path.isfile(tp.cli()) and os.access(tp.cli(), os.X_OK) and shutil.which("node")
                     and os.environ.get("PLAYWRIGHT_DIR"), "set TET_CLI and PLAYWRIGHT_DIR, and put node on PATH")
class SiteInBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.mkdtemp(prefix="site-in-browser-test-")
        cls.m = samples.Maker(os.path.join(cls.t, "samples"))
        cls.A = cls.m.A  # the operator's notebook
        # what the contact keeps outside any hand-over folder: the operator's pin and chain, its own key
        cls.kept = os.path.join(cls.t, "kept")
        os.makedirs(cls.kept)
        cls.op_pin = os.path.join(cls.kept, "operator.pin")
        cls.chain = os.path.join(cls.kept, "chain.json")
        shutil.copy(os.path.join(cls.A, "device.pin"), cls.op_pin)
        shutil.copy(os.path.join(cls.A, "chain.json"), cls.chain)
        cls.page = os.path.join(cls.t, "countersign.html")
        r = node(os.path.join(HERE, "build_page.mjs"), cls.page)
        assert r.returncode == 0, r.stderr
        cls.keydir = os.path.join(cls.t, "contact-key")
        os.makedirs(cls.keydir, mode=0o700)
        r = node(SITE_JS, "makekey", cls.page, cls.keydir)
        assert r.returncode == 0, r.stdout + r.stderr
        cls.ct_key, cls.ct_pin = os.path.join(cls.keydir, "device.key"), os.path.join(cls.keydir, "device.pin")
        cls.honest = cls.handover("honest", LOG, "box 7 placed on shelf 3")
        cls.other = cls.handover("other", LOG + b"t=3 again\n", "box 7 placed on shelf 4")

    @classmethod
    def tearDownClass(cls):
        cls.m.close()
        shutil.rmtree(cls.t, ignore_errors=True)

    @classmethod
    def handover(cls, name, log, summary):
        d = os.path.join(cls.t, name + "-log")
        os.makedirs(d)
        with open(os.path.join(d, "job.log"), "wb") as f:
            f.write(log)
        out = os.path.join(cls.t, name)
        jr.make(cls.A, os.path.join(d, "job.log"), summary, out)
        r = node(COUNTERSIGN_JS, out, cls.ct_key)  # in the page, with the key the page made
        assert r.returncode == 0, r.stdout + r.stderr
        return out

    def copy(self, name):
        d = os.path.join(tempfile.mkdtemp(dir=self.t), name)
        shutil.copytree(self.honest, d)
        return d

    def in_page(self, folder, op_pin=None):
        return node(SITE_JS, "check", self.page, folder, op_pin or self.op_pin, self.chain, self.ct_pin)

    def in_terminal(self, folder):
        return jr.check(folder, self.op_pin, self.ct_pin, self.chain)

    def test_a_key_made_in_the_page_is_the_key_the_tools_derive_from_its_device_key(self):
        with open(self.ct_key) as f:
            self.assertRegex(f.read(), r"\A[a-z]+( [a-z]+){11}\n\Z")
        pin = nb.read_pin(self.ct_pin)
        # tet-cli, given the saved device.key, signs with exactly the two keys the page's device.pin names
        self.assertEqual(tuple(nb.derive_pin(tp.cli(), self.keydir_with_chain())), pin)
        self.assertNotEqual(pin, nb.read_pin(self.op_pin))

    def keydir_with_chain(self):
        d = os.path.join(tempfile.mkdtemp(dir=self.t), "k")
        os.makedirs(d, mode=0o700)
        shutil.copy(self.ct_key, os.path.join(d, "device.key"))
        os.chmod(os.path.join(d, "device.key"), 0o600)
        shutil.copy(self.chain, os.path.join(d, "chain.json"))
        return d

    def test_countersigned_in_the_page_checks_valid_in_the_terminal_and_in_the_page(self):
        rc, text = self.in_terminal(self.honest)
        self.assertEqual(rc, 0, text)
        self.assertIn("FROM: the pins and the chain came from outside this folder", text)
        self.assertIn("VERDICT: both keys signed this record (the operator's and the contact's)", text)
        r = self.in_page(self.honest)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        lines = r.stdout.splitlines()
        self.assertEqual(lines[0], "VALID: both keys signed this record (the operator's and the contact's).")
        with open(self.ct_pin) as f:
            ct = f.read().split()
        with open(self.op_pin) as f:
            op = f.read().split()
        self.assertIn(f"OPERATOR: signed, both halves: {op[0]} {op[1]}", lines)
        self.assertIn(f"CONTACT: signed, both halves: {ct[0]} {ct[1]}", lines)
        self.assertEqual(page_problems(r.stdout), [])
        self.assertIn("Shows:", lines)

    def swap_half(self, d, part, prefix):
        """Put into `part` the same key's valid signature of one half over the other record."""
        with open(os.path.join(d, "countersigned.json")) as f:
            mine = json.load(f)
        with open(os.path.join(self.other, "countersigned.json")) as f:
            other = json.load(f)
        i = next(i for i, s in enumerate(mine[part]["signatures"]) if s["keyid"].startswith(prefix))
        mine[part]["signatures"][i] = next(s for s in other[part]["signatures"] if s["keyid"].startswith(prefix))
        with open(os.path.join(d, "countersigned.json"), "w") as f:
            json.dump(mine, f)
        if part == "operator":
            with open(os.path.join(d, "sig-operator.json"), "w") as f:
                json.dump(mine["operator"], f)

    def test_one_half_of_one_side_swapped_is_refused_by_both_naming_that_half(self):
        for part in ("operator", "contact"):
            for prefix, name, cli_why in HALVES:
                with self.subTest(part=part, half=name):
                    d = self.copy(f"{part}-{prefix[4:-1]}")
                    self.swap_half(d, part, prefix)
                    rc, text = self.in_terminal(d)
                    self.assertEqual(rc, 1, text)
                    self.assertEqual(terminal_problems(text), [f"{part}: {cli_why}"], text)
                    r = self.in_page(d)
                    self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                    self.assertEqual(r.stdout.splitlines()[0], "NOT VALID: problems found.")
                    self.assertEqual(page_problems(r.stdout), [f"{part}: {name} half: the {name} signature does not verify"], r.stdout)
                    self.assertIn("What a pass would show:", r.stdout.splitlines())
                    self.assertNotIn("Shows:", r.stdout.splitlines())

    def test_a_wrong_operator_pin_is_refused_in_the_page(self):
        r = self.in_page(self.honest, op_pin=self.ct_pin)  # the contact's own pin given as the operator's
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual(r.stdout.splitlines()[0], "NOT VALID: problems found.")
        op = nb.read_pin(self.op_pin)[0]
        ct = nb.read_pin(self.ct_pin)[0]
        self.assertEqual(page_problems(r.stdout),
                         [f"operator: the record names {op} as its operator; this key is not the one in the operator's pin you chose ({ct}): stop, ask them"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
