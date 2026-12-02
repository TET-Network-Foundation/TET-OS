#!/usr/bin/env python3
"""Guard for the Sign in with TET demo (signin_demo.py), with the real tet-cli. Prototype; test keys.

    TET_CLI=path/to/tet-cli python3 prep/demos/sign-in-with-tet/test_signin_demo.py

Two new test keys: alice (enrolled at example.test) and mallory (no account there). Each case is one
exchange, and each refusal asserts the one reason it is named for, never one of several:
  valid        alice answers a fresh challenge                      -> VALID
  replay       the same signed answer, a second time                -> "nonce: already used"
  expired      answered after ttl further challenges were issued    -> "expired:"
  other-site   alice's valid answer to evil.test's challenge        -> "domain:"
  swap-ed      Ed25519 half: a valid half by alice over another challenge of this site
                                                                    -> "signature: ed25519 ..."
  swap-ml      ML-DSA-44 half, the same way                         -> "signature: ml-dsa-44 ..."
  other-key    mallory's valid answer, sent as alice                 -> "key: the Ed25519 half"
  mixed-key    alice's Ed25519 half with mallory's ML-DSA-44 half    -> "key: the ML-DSA-44 half"
In the swap cases exactly one half is wrong: the other is alice's own over the very bytes sent, and
the key pin matches (same key ids), so only the signature check of the swapped half can refuse.
Each answer is signed by a key whose pin the site holds, except where the case is about the pin.

Negative controls: controls.sh (each check removed in a scratch copy; each named test must FAIL).
tet-cli is required: without it this fails, it does not skip.
"""

import copy
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import signin_demo as sd  # noqa: E402

signin = sd.signin


class SignInDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="signin-demo-test.")
        cls.demo = sd.Demo(os.path.join(cls.tmp, "w"))
        cls.demo.init()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def refused(self, case, reason):
        r = self.demo.run(case)
        self.assertEqual(r["verdict"], "INVALID", f"{case}: accepted: {r}")
        self.assertTrue(r["reason"].startswith(reason), f"{case}: refused for another reason: {r['reason']}")
        return r

    def test_valid(self):
        r = self.demo.run("valid")
        self.assertEqual((r["verdict"], r["reason"]), ("VALID", "signed in as alice"), r)

    def test_replay(self):
        site = self.demo.site
        ch = site.issue()
        env = sd.sign(ch, self.demo.key("alice"))
        self.assertEqual(site.sign_in("alice", env), "alice")
        # Still open at the replay: ours, exact, unexpired, so only the used-nonce check can refuse it.
        self.assertLessEqual(site.seq, ch["expires_seq"])
        with self.assertRaises(signin.Refused) as cm:
            site.sign_in("alice", env)
        self.assertTrue(str(cm.exception).startswith("nonce: already used"), str(cm.exception))
        self.refused("replay", "nonce: already used")

    def test_expired(self):
        self.refused("expired", "expired:")

    def test_expiry_boundary(self):
        # After exactly ttl further challenges the challenge is still good; one more ends it.
        site, k = self.demo.site, self.demo.key("alice")
        for extra, good in ((site.ttl, True), (site.ttl + 1, False)):
            env = sd.sign(site.issue(), k)
            for _ in range(extra):
                site.issue()
            if good:
                self.assertEqual(site.sign_in("alice", env), "alice")
            else:
                with self.assertRaises(signin.Refused) as cm:
                    site.sign_in("alice", env)
                self.assertTrue(str(cm.exception).startswith("expired:"), str(cm.exception))

    def test_other_site(self):
        r = self.refused("other-site", "domain:")
        self.assertIn('"domain":"evil.test"', r["challenge"])

    def test_swap_ed(self):
        self.refused("swap-ed", "signature: ed25519 signature verification failed")

    def test_swap_ml(self):
        self.refused("swap-ml", "signature: ml-dsa-44 signature verification failed")

    def test_swap_cases_change_exactly_one_half(self):
        site, k = self.demo.site, self.demo.key("alice")
        env = sd.sign(site.issue(), k)
        donor = sd.sign(site.issue(), k)
        for prefix in (sd.ED, sd.ML):
            out = sd.with_half(env, donor, prefix)
            changed = [a["keyid"][:12] for a, b in zip(env["signatures"], out["signatures"]) if a != b]
            self.assertEqual(changed, [prefix], f"{prefix}: changed {changed}")
            self.assertEqual(sd.half_keyids(out), sd.half_keyids(env))
            with self.assertRaises(signin.Refused):
                site.sign_in("alice", out)

    def test_other_key(self):
        self.refused("other-key", "key: the Ed25519 half is not this account's key")

    def test_mixed_key(self):
        site = self.demo.site
        ch = site.issue()
        a = sd.sign(ch, self.demo.key("alice"))
        m = sd.sign(ch, self.demo.key("mallory"))
        mixed = sd.with_half(a, m, sd.ML)
        mixed["tet"] = copy.deepcopy(a["tet"])
        mixed["tet"]["agent_mldsa44_pubkey_b64"] = m["tet"]["agent_mldsa44_pubkey_b64"]
        self.assertEqual(sd.half_keyids(mixed)[0], self.demo.pins["alice"][0])
        with self.assertRaises(signin.Refused) as cm:
            site.sign_in("alice", mixed)
        self.assertTrue(str(cm.exception).startswith("key: the ML-DSA-44 half is not this account's key"), str(cm.exception))

    def test_no_account(self):
        site = self.demo.site
        env = sd.sign(site.issue(), self.demo.key("mallory"))
        with self.assertRaises(signin.Refused) as cm:
            site.sign_in("mallory", env)
        self.assertEqual(str(cm.exception), "account: no such account here")

    def test_keys_are_private_files(self):
        for u in sd.USERS:
            self.assertEqual(os.stat(self.demo.key(u)).st_mode & 0o077, 0, u)


if __name__ == "__main__":
    unittest.main(verbosity=2)
