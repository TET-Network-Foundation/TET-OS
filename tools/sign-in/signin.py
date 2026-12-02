#!/usr/bin/env python3
"""Sign in with TET, a local-only prototype. Design not reviewed; not for real logins.

    python3 tools/sign-in/signin.py serve  --domain example.test [--port 8765]
    TET_MNEMONIC='…12 words…' python3 tools/sign-in/signin.py login --server http://127.0.0.1:8765
    python3 tools/sign-in/signin.py key new --file ~/.tet/signin.key        (prints only the key id)
    python3 tools/sign-in/signin.py login --key-file ~/.tet/signin.key --server http://127.0.0.1:8765

The server issues a challenge {v, kind, domain, nonce, expires_seq}. The client signs its exact bytes
with `tet-cli agent sign` (payload type application/vnd.tet.signin-challenge+json) and posts the
envelope back. The server checks it with `tet-cli agent verify`, then, in this order:
  payload type → challenge JSON → domain → nonce issued here → the exact challenge issued
  → nonce not used before → not expired
and accepts each nonce once. No new cryptography: every signature and every signature check is tet-cli.

`expires_seq` counts challenges, not time: the server's seq goes up by one for every challenge it
issues, and a challenge is good while seq <= its expires_seq. Deterministic, so the tests need no clock.

Shows: this key answered this challenge for this domain. Does not show: who holds the key.
The server binds to 127.0.0.1 only and keeps everything in memory.
"""

import argparse
import base64
import hashlib
import http.server
import json
import os
import re
import secrets
import stat
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request

KIND = "tet_signin_challenge_v1"
PAYLOAD_TYPE = "application/vnd.tet.signin-challenge+json"
TTL = 8  # a challenge stays good for this many further challenges issued
# The agent envelope binds a chain. This one is plainly an example: no node runs it.
EXAMPLE_CHAIN = {
    "TET_CHAIN_ID": "tet-example-sign-in",
    "TET_GENESIS_HASH": hashlib.sha256(b"tet sign-in prototype").hexdigest(),
}


class Refused(Exception):
    pass


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def tet_cli(path=None):
    return path or os.environ.get("TET_CLI") or "target/release/tet-cli"


def run_cli(cli, argv, env_extra):
    env = dict(os.environ)
    env.pop("TET_MNEMONIC", None)
    env.update(env_extra)
    try:
        p = subprocess.run([cli] + argv, capture_output=True, text=True, env=env, timeout=120)
    except FileNotFoundError:
        raise SystemExit(f"tet-cli not found at {cli} (cargo build -p tet-cli --release, or set TET_CLI)")
    return p.returncode, p.stdout, p.stderr


def ed_keyid(env):
    ids = [s.get("keyid", "") for s in env.get("signatures", []) if str(s.get("keyid", "")).startswith("tet-ed25519:")]
    return ids[0] if len(ids) == 1 else None


# ── server ────────────────────────────────────────────────────────────────────────────────────


class SignInServer:
    """The state: a seq counter, the challenges issued (nonce -> exact bytes), the nonces used."""

    def __init__(self, domain, cli=None, chain=None, ttl=TTL):
        self.domain = domain
        self.cli = tet_cli(cli)
        self.chain = chain or EXAMPLE_CHAIN
        self.ttl = ttl
        self.seq = 0
        self.issued = {}
        self.used = set()
        self.lock = threading.Lock()

    def issue(self):
        with self.lock:
            self.seq += 1
            ch = {"v": 1, "kind": KIND, "domain": self.domain, "nonce": secrets.token_hex(32), "expires_seq": self.seq + self.ttl}
            self.issued[ch["nonce"]] = canonical(ch)
            return ch

    def already_used(self, nonce):
        return nonce in self.used

    def accept(self, env):
        """The signer's key id if the envelope answers an open challenge of ours; else raises Refused."""
        if not isinstance(env, dict) or env.get("payloadType") != PAYLOAD_TYPE:
            raise Refused(f"payload type: not {PAYLOAD_TYPE}")
        with tempfile.TemporaryDirectory() as d:
            sig = os.path.join(d, "response.sig.json")
            with open(sig, "w") as f:
                json.dump(env, f)
            rc, out, _ = run_cli(self.cli, ["agent", "verify", "--sig", sig], self.chain)
        if rc != 0:
            plain = re.sub(r"\x1b\[[0-9;]*m", "", out)
            why = next((ln.split(":", 1)[1].strip() for ln in plain.splitlines() if ln.startswith("FAIL")), "tet-cli agent verify refused it")
            raise Refused(f"signature: {why}")
        key = ed_keyid(env)
        if not key:
            raise Refused("signature: no single Ed25519 key id")
        try:
            body = base64.b64decode(env.get("payload", ""), validate=True)
            ch = json.loads(body)
        except ValueError:
            raise Refused("challenge: not JSON")
        if not isinstance(ch, dict) or ch.get("kind") != KIND or canonical(ch) != body:
            raise Refused(f"challenge: not a canonical {KIND}")
        if ch.get("domain") != self.domain:
            raise Refused(f"domain: the challenge is for {ch.get('domain')!r}, this is {self.domain!r}")
        nonce = ch.get("nonce")
        with self.lock:
            if nonce not in self.issued:
                raise Refused("nonce: not issued here")
            if self.issued[nonce] != body:
                raise Refused("challenge: not the one issued for this nonce")
            if self.already_used(nonce):
                raise Refused("nonce: already used")
            if self.seq > ch["expires_seq"]:
                raise Refused(f"expired: seq is {self.seq}, the challenge was good to {ch['expires_seq']}")
            self.used.add(nonce)
        return key


def make_http_server(state, port=0):
    class Handler(http.server.BaseHTTPRequestHandler):
        def _send(self, code, obj):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/challenge":
                self._send(200, state.issue())
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):
            if self.path != "/signin":
                return self._send(404, {"error": "not found"})
            n = int(self.headers.get("Content-Length") or 0)
            if n > 64 * 1024:
                return self._send(413, {"refused": "too large"})
            try:
                env = json.loads(self.rfile.read(n))
                self._send(200, {"accepted": True, "key": state.accept(env)})
            except ValueError:
                self._send(400, {"refused": "not JSON"})
            except Refused as e:
                self._send(403, {"refused": str(e)})

        def log_message(self, *a):
            pass

    # Local only: never bound to anything but the loopback address.
    return http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)


# ── client ────────────────────────────────────────────────────────────────────────────────────


def sign_challenge(challenge, phrase, cli=None, chain=None):
    """The envelope tet-cli agent sign makes over the challenge's exact canonical bytes."""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "challenge.json")
        with open(path, "wb") as f:
            f.write(canonical(challenge))
        rc, _, err = run_cli(tet_cli(cli), ["agent", "sign", "--in", path, "--payload-type", PAYLOAD_TYPE], {**(chain or EXAMPLE_CHAIN), "TET_MNEMONIC": phrase})
        if rc != 0:
            raise SystemExit(f"signing failed: {err.strip()[-300:]}")
        with open(path + ".sig.json") as f:
            return json.load(f)


# ── the key file ──────────────────────────────────────────────────────────────────────────────
# The phrase kept in a file of its own, mode 0600, the way `notebook.py init` writes device.key, so
# a login needs it neither on the screen, nor in argv, nor in the shell's environment. Nothing about
# signing changes: the phrase still reaches the one `tet-cli agent sign` child as TET_MNEMONIC.

KEY_FILE_MAX = 1024  # a 24-word phrase is under 250 bytes
PHRASE = re.compile(r"[a-z]+(?: [a-z]+){11}|[a-z]+(?: [a-z]+){23}")


class KeyFileRefused(Exception):
    """A refusal about a key file. Its text names the file and never holds the file's contents."""


def generate_key(cli):
    """(key id, phrase) from `tet-cli keys generate`. The phrase is only ever held in memory here."""
    rc, out, _ = run_cli(cli, ["keys", "generate", "--words", "12"], {})
    if rc != 0:
        raise KeyFileRefused(f"tet-cli keys generate failed (exit {rc})")
    lines = [ln.strip() for ln in out.splitlines()]
    try:
        address = lines[lines.index("Public Address (ed25519 vk, hex):") + 1]
        # "Mnemonic (DO NOT SHARE):", then a warning line, then the phrase.
        phrase = lines[next(i for i, ln in enumerate(lines) if ln.startswith("Mnemonic")) + 2]
    except (ValueError, StopIteration, IndexError):
        raise KeyFileRefused("could not read tet-cli keys generate output (format changed?)") from None
    if not re.fullmatch(r"[0-9a-f]{64}", address) or not PHRASE.fullmatch(phrase):
        raise KeyFileRefused("could not read tet-cli keys generate output (format changed?)")
    return f"tet-ed25519:{address}", phrase


def signing_keyid(cli, phrase, chain=None):
    """The Ed25519 key id tet-cli signs with for this phrase (signs a throwaway payload)."""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "key-check")
        with open(path, "wb") as f:
            f.write(b"tet sign-in prototype: key check")
        rc, _, _ = run_cli(cli, ["agent", "sign", "--in", path, "--payload-type", "application/vnd.tet.signin-key-check"], {**(chain or EXAMPLE_CHAIN), "TET_MNEMONIC": phrase})
        if rc != 0:
            raise KeyFileRefused(f"tet-cli agent sign failed on the new key (exit {rc})")
        with open(path + ".sig.json") as f:
            return ed_keyid(json.load(f))


def key_new(path, cli=None):
    """Make a key, write its phrase to `path` (mode 0600, never over an existing path); its key id."""
    cli = tet_cli(cli)
    if os.path.lexists(path):
        raise KeyFileRefused(f"key file {path}: exists; refusing to replace it")
    keyid, phrase = generate_key(cli)
    if signing_keyid(cli, phrase) != keyid:
        raise KeyFileRefused("tet-cli signs with another key than keys generate printed")
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError:
        raise KeyFileRefused(f"key file {path}: appeared while the key was being made; not replaced") from None
    except OSError as e:
        raise KeyFileRefused(f"key file {path}: cannot be created ({e.strerror})") from None
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(phrase + "\n")
            f.flush()
            os.fsync(f.fileno())
    except BaseException:
        os.unlink(path)
        raise
    return keyid


def read_key_file(path):
    """The phrase in `path`. Refused, before the file is opened, if it is a symbolic link, not a regular
    file, not the caller's own, or has any mode bit outside 0600 (setuid, setgid, sticky included); refused after if its bytes are not a
    12- or 24-word phrase. No refusal text holds the file's contents."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        raise KeyFileRefused(f"key file {path}: not found") from None
    if stat.S_ISLNK(st.st_mode):
        raise KeyFileRefused(f"key file {path}: is a symbolic link; give the file itself")
    if not stat.S_ISREG(st.st_mode):
        raise KeyFileRefused(f"key file {path}: not a regular file")
    if st.st_mode & 0o7177:  # anything but owner read/write, setuid/setgid/sticky included
        raise KeyFileRefused(f"key file {path}: mode {stat.S_IMODE(st.st_mode):04o} is wider than 0600; chmod 600 it")
    if st.st_uid != os.getuid():
        raise KeyFileRefused(f"key file {path}: owned by another user")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        raise KeyFileRefused(f"key file {path}: changed while being opened; not read") from None
    try:
        now = os.fstat(fd)
        if (now.st_dev, now.st_ino) != (st.st_dev, st.st_ino) or not stat.S_ISREG(now.st_mode) or now.st_mode & 0o7177:
            raise KeyFileRefused(f"key file {path}: changed while being opened; not read")
        data = os.read(fd, KEY_FILE_MAX + 1)
    finally:
        os.close(fd)
    if len(data) > KEY_FILE_MAX:
        raise KeyFileRefused(f"key file {path}: larger than {KEY_FILE_MAX} bytes; not a key file")
    try:
        phrase = data.decode("ascii").strip()
    except UnicodeDecodeError:
        raise KeyFileRefused(f"key file {path}: not a 12- or 24-word phrase") from None
    if not PHRASE.fullmatch(phrase):
        raise KeyFileRefused(f"key file {path}: not a 12- or 24-word phrase")
    return phrase


def http_json(url, data=None):
    req = urllib.request.Request(url, data=None if data is None else json.dumps(data).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        with e:
            return e.code, json.load(e)


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--tet-cli", help="path to tet-cli (else env TET_CLI, else target/release/tet-cli)")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="run the challenge server on 127.0.0.1")
    s.add_argument("--domain", required=True)
    s.add_argument("--port", type=int, default=8765)
    c = sub.add_parser("login", help="fetch a challenge, sign it (--key-file, or TET_MNEMONIC), post it back")
    c.add_argument("--server", default="http://127.0.0.1:8765")
    c.add_argument("--key-file", help="a file holding the phrase, mode 0600 (made by `key new`)")
    k = sub.add_parser("key", help="key files")
    ksub = k.add_subparsers(dest="key_cmd", required=True)
    kn = ksub.add_parser("new", help="make a key, write its phrase to --file (mode 0600), print only its key id")
    kn.add_argument("--file", required=True)
    a = p.parse_args()
    try:
        run(a)
    except KeyFileRefused as e:
        print(f"refused: {e}", file=sys.stderr)
        sys.exit(2)


def run(a):
    if a.cmd == "key":
        print(key_new(a.file, a.tet_cli))
    elif a.cmd == "serve":
        srv = make_http_server(SignInServer(a.domain, a.tet_cli), a.port)
        print(f"prototype, not for real logins: {a.domain} on http://127.0.0.1:{srv.server_address[1]}", flush=True)
        srv.serve_forever()
    else:
        from_env = os.environ.get("TET_MNEMONIC", "").strip()
        if a.key_file and from_env:
            raise SystemExit("both --key-file and TET_MNEMONIC are set; use one")
        phrase = read_key_file(a.key_file) if a.key_file else from_env
        if not phrase:
            raise SystemExit("give --key-file, or set TET_MNEMONIC to the words of the key to sign in with")
        _, ch = http_json(a.server + "/challenge")
        print(f"challenge for {ch.get('domain')!r}, nonce {ch.get('nonce', '')[:16]}…")
        code, res = http_json(a.server + "/signin", sign_challenge(ch, phrase, a.tet_cli))
        print(json.dumps(res))
        sys.exit(0 if code == 200 else 1)


if __name__ == "__main__":
    main()
