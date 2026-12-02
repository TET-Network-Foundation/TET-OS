#!/usr/bin/env python3
"""Sign in with TET: a local demo page. PROTOTYPE. The design is not reviewed and waits for review.
Test keys only, 127.0.0.1 only, no real accounts, not for production.

    python3 signin_demo.py --work <empty folder> [--port 8766]   (tet-cli: TET_CLI, else <repo>/target/release/tet-cli)

One page shows the whole exchange for one site, "example.test":
  1. the site issues a challenge (a fresh random nonce, the site's own name, a purpose, an expiry);
  2. the user's test key signs the challenge's exact bytes with `tet-cli agent sign` (both halves,
     Ed25519 and ML-DSA-44);
  3. the site checks the account's key pin, then `tet-cli agent verify` (both halves), then that the
     challenge is its own, for this site, not used before and not expired.
Then VALID or INVALID with the one reason, and a panel of what this shows and what it does not.

No new cryptography and no new signed format: the challenge, its canonical bytes and every check
after the key pin are the existing prototype's (tools/sign-in/signin.py, imported here unchanged), and
every signature and signature check is `tet-cli agent sign` / `verify`. What this file adds is the
account: a site-side pin of the two key ids a user enrolled with, checked half by half.

The membership variant ("one of an authorised set, without saying which") is PLANNED and not built.
"""

import argparse
import base64
import copy
import json
import os
import re
import subprocess
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(ROOT, "tools", "sign-in"))
import signin  # noqa: E402  (the challenge format and every check after the pin: the existing prototype)
sys.path.insert(0, os.path.dirname(HERE))
import local_server  # noqa: E402  (the one request rule every demo server uses)

SITE = "example.test"
OTHER_SITE = "evil.test"
ED = "tet-ed25519:"
ML = "tet-mldsa44:"
# The pin probe is signed under its own payload type, never the sign-in one, so making a pin never
# produces something a site would take as an answer.
PIN_PROBE_TYPE = "application/vnd.tet.signin-demo-pin-probe"
USERS = ("alice", "mallory")  # alice has an account at the site; mallory is another key holder

SHOWS = [
    "The key enrolled for this account signed this site's challenge, both halves (Ed25519 and ML-DSA-44).",
    "The challenge was issued by this site, names this site, had not been answered before, and had not expired.",
]
NOT_SHOWN = [
    "Who the person is. Anyone holding the key's 12 words can answer; the site learns a key, not a person.",
    "That the key was not copied. A copied key signs exactly as the original does.",
    "That the user meant to sign in to this site. The demo signs any challenge it is given; checking where a challenge came from is not built.",
    "Anything after a restart: the site keeps its challenges and used nonces in memory only.",
    "Expiry in clock time: a challenge expires after a number of further challenges, not after a number of seconds.",
    "Anything about the key model beyond this exchange. Whether a TET key suits a login at all is an open question for review.",
]
PLANNED = ("Membership sign-in (one of an authorised set, without saying which): PLANNED / 設計中. "
           "Not built; it needs a zero-knowledge construction that has not been chosen or reviewed.")

CASES = {
    "valid": "alice answers a fresh challenge",
    "replay": "the same signed answer is sent a second time",
    "expired": "alice answers after the challenge expired",
    "other-site": "alice's answer to evil.test's challenge is sent to example.test",
    "swap-ed": "the Ed25519 half is a valid half from another challenge",
    "swap-ml": "the ML-DSA-44 half is a valid half from another challenge",
    "other-key": "mallory, validly signed, answers as alice",
}


def tet_cli():
    return os.environ.get("TET_CLI") or os.path.join(ROOT, "target", "release", "tet-cli")


def run_cli(argv, env_extra=None):
    """tet-cli with the example chain. Output is returned, never echoed: `keys generate` prints the phrase."""
    return signin.run_cli(tet_cli(), argv, {**signin.EXAMPLE_CHAIN, **(env_extra or {})})


def new_test_key(path):
    """A new 12-word test key written to path (mode 0600, never replaced, never printed)."""
    rc, out, _ = run_cli(["keys", "generate", "--words", "12"])
    if rc != 0:
        raise SystemExit(f"tet-cli keys generate failed (exit {rc})")
    lines = [ln.strip() for ln in out.splitlines()]
    try:
        phrase = lines[next(i for i, ln in enumerate(lines) if ln.startswith("Mnemonic")) + 2]
    except (StopIteration, IndexError):
        phrase = ""
    if not re.fullmatch(r"[a-z]+( [a-z]+){11}", phrase):
        raise SystemExit("could not read tet-cli keys generate output (format changed?)")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(phrase + "\n")


def read_phrase(path):
    with open(path) as f:
        return f.read().strip()


def half_keyids(env):
    """(Ed25519 key id, ML-DSA-44 key id) named by an envelope's signatures; None for a half that is
    missing or named twice."""
    sigs = env.get("signatures") if isinstance(env, dict) else None
    ids = [str(s.get("keyid", "")) for s in sigs if isinstance(s, dict)] if isinstance(sigs, list) else []

    def one(prefix):
        hits = [k for k in ids if k.startswith(prefix)]
        return hits[0] if len(hits) == 1 else None

    return one(ED), one(ML)


def pin_of(key_path):
    """The two key ids of the key in key_path: sign an empty probe (its own payload type) and read them."""
    with tempfile.TemporaryDirectory() as t:
        p = os.path.join(t, "probe")
        open(p, "wb").close()
        rc, _, err = run_cli(["agent", "sign", "--in", p, "--payload-type", PIN_PROBE_TYPE],
                             {"TET_MNEMONIC": read_phrase(key_path)})
        if rc != 0:
            raise SystemExit(f"signing failed: {err.strip()[-300:]}")
        with open(p + ".sig.json") as f:
            pin = half_keyids(json.load(f))
    if None in pin:
        raise SystemExit("could not read both key ids from tet-cli agent sign (format changed?)")
    return pin


def sign(challenge, key_path):
    """The user's side: tet-cli agent sign over the challenge's exact canonical bytes."""
    return signin.sign_challenge(challenge, read_phrase(key_path), tet_cli())


def with_half(env, donor, prefix):
    """env with its one signature of this half replaced by donor's: a valid half, over other bytes."""
    out = copy.deepcopy(env)
    out["signatures"] = [next(s for s in donor["signatures"] if s["keyid"].startswith(prefix))
                         if s["keyid"].startswith(prefix) else s for s in out["signatures"]]
    return out  # control:swap


class Site(signin.SignInServer):
    """A site with accounts. Each account is the pin (both key ids) its user enrolled with. The site
    stores: the pins (its trust anchor), the challenges it issued (nonce -> exact bytes) and the
    nonces used. Everything after the pin check is the existing prototype's accept()."""

    def __init__(self, domain=SITE, accounts=None, **kw):
        super().__init__(domain, tet_cli(), **kw)
        self.accounts = dict(accounts or {})

    def sign_in(self, account, env):
        """The account's name when env is a valid answer by that account's key; else raises Refused."""
        pin = self.accounts.get(account)
        if pin is None:
            raise signin.Refused("account: no such account here")
        got = half_keyids(env)
        # One reason per half, so each half has exactly one line that can refuse it.
        if got[0] != pin[0]:
            raise signin.Refused("key: the Ed25519 half is not this account's key")  # control:pin-ed
        if got[1] != pin[1]:
            raise signin.Refused("key: the ML-DSA-44 half is not this account's key")  # control:pin-ml
        self.accept(env)
        return account


class Demo:
    """The work folder holds two test keys (keys/<user>.key, mode 0600) and nothing else."""

    def __init__(self, work):
        self.work = os.path.abspath(work)
        self.keys = os.path.join(self.work, "keys")
        self.lock = threading.Lock()
        self.pins = {}
        self.site = None
        self.other = None

    def init(self):
        if os.path.exists(self.work) and os.listdir(self.work):
            raise SystemExit(f"{self.work} is not empty; give an empty folder")
        os.makedirs(self.keys, mode=0o700, exist_ok=True)
        for u in USERS:
            new_test_key(self.key(u))
            self.pins[u] = pin_of(self.key(u))
        # alice enrolled at example.test; mallory has a key but no account there.
        self.site = Site(SITE, {"alice": self.pins["alice"]})
        self.other = Site(OTHER_SITE, {"alice": self.pins["alice"]})

    def key(self, user):
        return os.path.join(self.keys, f"{user}.key")

    def run(self, case):
        """One exchange. Returns what the page shows: challenge, response, verdict and reason."""
        if case not in CASES:
            raise ValueError("no such case")
        with self.lock:
            site, alice = self.site, self.key("alice")
            ch = site.issue()
            env = sign(ch, alice)
            if case == "replay":
                site.sign_in("alice", env)
            elif case == "expired":
                # Good while seq <= expires_seq (= its seq + ttl), so ttl + 1 further challenges end it.
                for _ in range(site.ttl + 1):
                    site.issue()
            elif case == "other-site":
                ch = self.other.issue()
                env = sign(ch, alice)
            elif case in ("swap-ed", "swap-ml"):
                donor = sign(site.issue(), alice)
                env = with_half(env, donor, ED if case == "swap-ed" else ML)
            elif case == "other-key":
                env = sign(ch, self.key("mallory"))
            try:
                site.sign_in("alice", env)
                verdict, reason = "VALID", "signed in as alice"
            except signin.Refused as e:
                verdict, reason = "INVALID", str(e)
            return {"case": case, "title": CASES[case], "site": site.domain,
                    "challenge": base64.b64decode(env["payload"]).decode(),
                    "response": shorten(env), "verdict": verdict, "reason": reason}


def shorten(env):
    """The envelope as the page shows it: signatures and the ML-DSA public key cut to 32 characters."""
    out = copy.deepcopy(env)
    for s in out.get("signatures", []):
        s["sig"] = s["sig"][:32] + "…"
    out["tet"]["agent_mldsa44_pubkey_b64"] = out["tet"]["agent_mldsa44_pubkey_b64"][:32] + "…"
    return out


class Handler(local_server.Handler):
    STATE_PATHS = ("/api/try",)
    demo = None

    def send_body(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, code, obj):
        self.send_body(code, json.dumps(obj).encode(), "application/json")

    def do_GET(self):
        if self.path == "/":
            with open(os.path.join(HERE, "page.html"), "rb") as f:
                self.send_body(200, f.read(), "text/html; charset=utf-8")
        elif self.path == "/api/state":
            self.send_json(200, {"site": SITE, "cases": CASES, "shows": SHOWS, "not_shown": NOT_SHOWN,
                                 "planned": PLANNED, "pins": {u: list(p) for u, p in self.demo.pins.items()}})
        else:
            self.send_json(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/api/try":
            return self.send_json(404, {"error": "not found"})
        n = int(self.headers.get("Content-Length") or 0)
        if n > 4096:
            return self.send_json(413, {"error": "too large"})
        try:
            case = json.loads(self.rfile.read(n) or b"{}").get("case")
            self.send_json(200, self.demo.run(case))
        except (ValueError, AttributeError):
            self.send_json(400, {"error": "no such case"})


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--work", required=True, help="an empty folder for the two test keys")
    p.add_argument("--port", type=int, default=8766)
    a = p.parse_args()
    demo = Demo(a.work)
    demo.init()
    Handler.demo = demo
    local_server.serve(Handler, a.port, "  (prototype; test keys; not for real logins)")


if __name__ == "__main__":
    main()
