#!/usr/bin/env python3
"""Guard for the Sign in with TET prototype (signin.py), over HTTP, with the real tet-cli.

    python3 tools/sign-in/test_signin.py      (TET_CLI=path/to/tet-cli, else target/release/tet-cli)

A server for "example.test" on 127.0.0.1, a client key from `tet-cli keys generate`, then:
  valid       a signed answer to an open challenge          -> accepted, as the client's key
  replay      the same signed answer posted a second time   -> refused, "nonce: already used"
  domain (a)  a challenge of ours with its domain rewritten
              to "evil.test", then validly signed           -> refused, "domain:"
  domain (b)  a challenge issued by an evil.test server,
              signed and relayed to example.test            -> refused, "domain:"
  expired     answered after TTL more challenges were issued -> refused, "expired:"
Each refusal asserts the reason it is named for, never one of several. Every answer is validly signed
by the client's own key, so the signature check passes and the check under test is the one reached.

The replay case is the one only the used-nonce check can refuse: the challenge is ours, exact and
unexpired (asserted: seq <= expires_seq at the replay). The control test below runs the same replay
against a server with that check switched off and asserts it is ACCEPTED: nothing else (expiry, the
exact-challenge check) is standing in for it.

The key file (`key new --file`, `login --key-file`), each through the real command line:
  (a) a login from the file                        -> accepted, as exactly the key id `key new` printed
  (b) stdout and stderr of `key new` and of `login --key-file` hold neither the phrase nor any three
      consecutive words of it
  (c) a key file with mode 0644, and with each of 0640 0604 0700 0601 4600 2600 1600
                                                   -> refused for its mode, before the file is opened
  (d) a symbolic link to a good key file           -> refused as a link, before anything is opened
  (e) `key new` on an existing path                -> refused, the old bytes unchanged
The phrase each test uses is a throwaway made in the test's own temp folder. No assertion message
shows command output or a phrase: a failure says which check failed, not what the output was.

tet-cli is required: without it this fails, it does not skip.
"""

import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import signin  # noqa: E402

CLI = signin.tet_cli()
SIGNIN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "signin.py")


def new_key():
    out = subprocess.run([CLI, "keys", "generate", "--words", "12"], capture_output=True, text=True, check=True).stdout
    lines = [ln.strip() for ln in out.splitlines()]
    address = lines[lines.index("Public Address (ed25519 vk, hex):") + 1]
    phrase = lines[next(i for i, ln in enumerate(lines) if ln.startswith("Mnemonic")) + 2]
    assert re.fullmatch(r"[0-9a-f]{64}", address) and re.fullmatch(r"[a-z]+( [a-z]+){11}", phrase)
    return f"tet-ed25519:{address}", phrase


class Served:
    def __init__(self, state):
        self.state = state
        self.http = signin.make_http_server(state)
        self.url = f"http://127.0.0.1:{self.http.server_address[1]}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def challenge(self):
        code, ch = signin.http_json(self.url + "/challenge")
        assert code == 200, ch
        return ch

    def answer(self, env):
        return signin.http_json(self.url + "/signin", env)

    def close(self):
        self.http.shutdown()
        self.http.server_close()


class NoUsedCheck(signin.SignInServer):
    """The control: the used-nonce check switched off, everything else as shipped."""

    def already_used(self, nonce):
        return False


class SignIn(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.path.exists(CLI):
            raise AssertionError(f"tet-cli not found at {CLI}: cargo build -p tet-cli --release, or set TET_CLI")
        cls.keyid, cls.phrase = new_key()

    def setUp(self):
        self.site = Served(signin.SignInServer("example.test", CLI))

    def tearDown(self):
        self.site.close()

    def sign(self, ch):
        return signin.sign_challenge(ch, self.phrase, CLI)

    def test_valid_answer_is_accepted(self):
        code, res = self.site.answer(self.sign(self.site.challenge()))
        self.assertEqual((code, res), (200, {"accepted": True, "key": self.keyid}))

    def replay(self, site):
        ch = site.challenge()
        env = self.sign(ch)
        first = site.answer(env)
        self.assertEqual(first, (200, {"accepted": True, "key": self.keyid}))
        # Expiry cannot be what refuses the replay: the challenge is still open.
        self.assertLessEqual(site.state.seq, ch["expires_seq"])
        return site.answer(env)

    def test_replayed_nonce_is_refused(self):
        self.assertEqual(self.replay(self.site), (403, {"refused": "nonce: already used"}))

    def test_control_replay_is_accepted_without_the_used_check(self):
        site = Served(NoUsedCheck("example.test", CLI))
        try:
            self.assertEqual(self.replay(site), (200, {"accepted": True, "key": self.keyid}))
        finally:
            site.close()

    def test_challenge_rewritten_to_another_domain_is_refused(self):
        ch = self.site.challenge()
        ch["domain"] = "evil.test"
        code, res = self.site.answer(self.sign(ch))  # validly signed by the client's own key
        self.assertEqual(code, 403)
        self.assertTrue(res["refused"].startswith("domain:"), res)

    def test_challenge_from_another_site_relayed_here_is_refused(self):
        evil = Served(signin.SignInServer("evil.test", CLI))
        try:
            code, res = self.site.answer(self.sign(evil.challenge()))
        finally:
            evil.close()
        self.assertEqual(code, 403)
        self.assertTrue(res["refused"].startswith("domain:"), res)

    def test_expired_challenge_is_refused(self):
        ch = self.site.challenge()
        for _ in range(signin.TTL):
            self.site.challenge()
        self.assertEqual(self.site.state.seq, ch["expires_seq"])  # still good here, one more ends it
        self.site.challenge()
        code, res = self.site.answer(self.sign(ch))
        self.assertEqual(code, 403)
        self.assertTrue(res["refused"].startswith("expired:"), res)


def cli(*argv, env_phrase=None):
    """Run signin.py as a user would; (exit code, stdout, stderr). TET_MNEMONIC is unset unless given."""
    env = {k: v for k, v in os.environ.items() if k != "TET_MNEMONIC"}
    if env_phrase is not None:
        env["TET_MNEMONIC"] = env_phrase
    p = subprocess.run([sys.executable, SIGNIN, "--tet-cli", CLI, *argv], capture_output=True, text=True, env=env, timeout=300)
    return p.returncode, p.stdout, p.stderr


def holds_phrase(text, phrase):
    """True if `text` holds the phrase, or any three consecutive words of it, in any spacing or case."""
    words = phrase.split()
    triples = {tuple(words[i : i + 3]) for i in range(len(words) - 2)}
    seen = re.findall(r"[a-z]+", text.lower())
    return phrase in text or any(tuple(seen[i : i + 3]) in triples for i in range(len(seen) - 2))


class KeyFile(unittest.TestCase):
    """`key new --file` and `login --key-file`. Every phrase here is a throwaway in self.dir."""

    @classmethod
    def setUpClass(cls):
        if not os.path.exists(CLI):
            raise AssertionError(f"tet-cli not found at {CLI}: cargo build -p tet-cli --release, or set TET_CLI")

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="signin-keyfile-")
        os.chmod(self.dir, 0o700)
        self.site = Served(signin.SignInServer("example.test", CLI))

    def tearDown(self):
        self.site.close()
        shutil.rmtree(self.dir)

    def key_new(self, name="owner.key"):
        path = os.path.join(self.dir, name)
        rc, out, err = cli("key", "new", "--file", path)
        self.assertEqual(rc, 0, "key new failed")
        return path, out, err

    def phrase_in(self, path):
        with open(path) as f:
            return f.read().strip()

    def login(self, path):
        rc, out, err = cli("login", "--server", self.site.url, "--key-file", path)
        lines = out.strip().splitlines()
        return rc, out, err, (json.loads(lines[-1]) if lines and lines[-1].startswith("{") else None)

    def test_a_login_from_the_key_file_is_that_key(self):
        path, out, _ = self.key_new()
        printed = out.strip()
        # assertTrue, not assertRegex: a failure must not echo what key new printed.
        self.assertTrue(re.fullmatch(r"tet-ed25519:[0-9a-f]{64}", printed), "key new printed something other than one key id")
        self.assertEqual(stat.S_IMODE(os.lstat(path).st_mode), 0o600)
        rc, _, _, res = self.login(path)
        self.assertEqual((rc, res), (0, {"accepted": True, "key": printed}))

    def test_b_no_output_holds_the_phrase(self):
        path, out_new, err_new = self.key_new()
        phrase = self.phrase_in(path)
        self.assertTrue(signin.PHRASE.fullmatch(phrase), "the key file does not hold a phrase")
        self.assertTrue(holds_phrase(phrase, phrase))  # the detector itself works
        self.assertFalse(holds_phrase(out_new, phrase), "stdout of key new holds the phrase or 3 words of it")
        self.assertFalse(holds_phrase(err_new, phrase), "stderr of key new holds the phrase or 3 words of it")
        rc, out_in, err_in, res = self.login(path)
        self.assertEqual(rc, 0, "login --key-file failed")
        self.assertFalse(holds_phrase(out_in, phrase), "stdout of login --key-file holds the phrase or 3 words of it")
        self.assertFalse(holds_phrase(err_in, phrase), "stderr of login --key-file holds the phrase or 3 words of it")

    def opens_recorded(self, path):
        """Call read_key_file(path) with os.open watched; (refusal text or None, paths opened)."""
        opened, real = [], os.open
        def watched(p, *a, **k):
            opened.append(os.fspath(p))
            return real(p, *a, **k)
        signin.os.open = watched
        try:
            signin.read_key_file(path)
            return None, opened
        except signin.KeyFileRefused as e:
            return str(e), opened
        finally:
            signin.os.open = real

    def test_c_a_key_file_with_mode_0644_is_refused_before_it_is_read(self):
        path, _, _ = self.key_new()
        os.chmod(path, 0o644)
        why, opened = self.opens_recorded(path)
        self.assertEqual(why, f"key file {path}: mode 0644 is wider than 0600; chmod 600 it")
        self.assertEqual(opened, [], "the key file was opened before the mode was checked")
        rc, out, err = cli("login", "--server", self.site.url, "--key-file", path)
        self.assertEqual((rc, out, err), (2, "", f"refused: key file {path}: mode 0644 is wider than 0600; chmod 600 it\n"))
        self.assertEqual(self.site.state.seq, 0, "a challenge was fetched before the key file was refused")

    def test_c_every_mode_wider_than_0600_is_refused_before_it_is_read(self):
        path, _, _ = self.key_new()
        for mode in (0o640, 0o604, 0o700, 0o601, 0o4600, 0o2600, 0o1600):
            with self.subTest(mode=f"{mode:04o}"):
                os.chmod(path, mode)
                self.assertEqual(stat.S_IMODE(os.lstat(path).st_mode), mode, "this system did not set the mode")
                why, opened = self.opens_recorded(path)
                self.assertEqual(why, f"key file {path}: mode {mode:04o} is wider than 0600; chmod 600 it")
                self.assertEqual(opened, [], "the key file was opened before the mode was checked")

    def test_key_new_into_a_missing_folder_is_refused_with_a_reason(self):
        path = os.path.join(self.dir, "no-such-folder", "owner.key")
        rc, out, err = cli("key", "new", "--file", path)
        self.assertEqual((rc, out, err), (2, "", f"refused: key file {path}: cannot be created (No such file or directory)\n"))

    def test_d_a_symbolic_link_to_a_good_key_file_is_refused(self):
        target, _, _ = self.key_new()
        link = os.path.join(self.dir, "link.key")
        os.symlink(target, link)
        why, opened = self.opens_recorded(link)
        self.assertEqual(why, f"key file {link}: is a symbolic link; give the file itself")
        self.assertEqual(opened, [], "something was opened before the link was refused")
        rc, out, err = cli("login", "--server", self.site.url, "--key-file", link)
        self.assertEqual((rc, out, err), (2, "", f"refused: key file {link}: is a symbolic link; give the file itself\n"))

    def test_e_key_new_on_an_existing_path_refuses_and_keeps_the_old_bytes(self):
        path, _, _ = self.key_new()
        with open(path, "rb") as f:
            before = f.read()
        rc, out, err = cli("key", "new", "--file", path)
        with open(path, "rb") as f:
            after = f.read()
        self.assertTrue(after == before, "key new changed an existing key file")
        self.assertEqual((rc, out, err), (2, "", f"refused: key file {path}: exists; refusing to replace it\n"))
        self.assertEqual(stat.S_IMODE(os.lstat(path).st_mode), 0o600)

    def test_the_environment_variable_way_still_signs_in(self):
        keyid, phrase = new_key()
        rc, out, _ = cli("login", "--server", self.site.url, env_phrase=phrase)
        self.assertEqual((rc, json.loads(out.strip().splitlines()[-1])), (0, {"accepted": True, "key": keyid}))

    def test_key_file_and_environment_together_are_refused(self):
        path, _, _ = self.key_new()
        _, phrase = new_key()
        rc, out, err = cli("login", "--server", self.site.url, "--key-file", path, env_phrase=phrase)
        self.assertEqual((rc, out, err), (1, "", "both --key-file and TET_MNEMONIC are set; use one\n"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
