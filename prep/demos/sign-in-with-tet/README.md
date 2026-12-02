# Sign in with TET: a local demo page

**Prototype. The design is not reviewed and waits for review. Test keys only, `127.0.0.1` only, no
real accounts, not for production.** The design note is
[`prep/design/SIGN-IN-WITH-TET-v0.md`](../../design/SIGN-IN-WITH-TET-v0.md).

```sh
cargo build -p tet-cli --release            # or set TET_CLI=path/to/tet-cli
python3 prep/demos/sign-in-with-tet/signin_demo.py --work "$(mktemp -d)"
```

Then open the address it prints. It makes two new test keys in the work folder (`alice`, who has an
account at the site `example.test`, and `mallory`, who has a key but no account there) and contacts
nothing.

## What it adds, and what it reuses

No new cryptography and no new signed format. The challenge, its canonical bytes and every check after
the account's key pin are the existing prototype's (`tools/sign-in/signin.py`, imported unchanged), and
every signature and signature check is `tet-cli agent sign` / `verify` (Ed25519 and ML-DSA-44). This
demo adds the account: the site keeps the two key ids each user enrolled with, and checks each half's
key id against its own pin before anything else.

## The page

Pick an exchange; the page shows the challenge (the exact bytes signed), the signed response
(signatures shortened), and the site's verdict with its one reason.

| exchange | verdict |
|---|---|
| alice answers a fresh challenge | VALID |
| the same signed answer, a second time | INVALID, `nonce: already used` |
| alice answers after the challenge expired | INVALID, `expired:` |
| alice's answer to evil.test's challenge, sent to example.test | INVALID, `domain:` |
| the Ed25519 half is a valid half from another challenge | INVALID, `signature: ed25519 …` |
| the ML-DSA-44 half is a valid half from another challenge | INVALID, `signature: ml-dsa-44 …` |
| mallory, validly signed, answers as alice | INVALID, `key: the Ed25519 half …` |

## Tests

`test_signin_demo.py` (also in CI) runs each exchange with the real tet-cli and asserts the one reason
it is named for, plus the expiry boundary, and a mixed answer (alice's Ed25519 half with mallory's
ML-DSA-44 half) refused by the ML-DSA-44 pin. `controls.sh` takes each check out of a scratch copy in
turn and confirms that its tests fail.

## What it shows

- The key enrolled for this account signed this site's challenge, both halves.
- The challenge was issued by this site, names this site, had not been answered before, and had not
  expired.

## What it does not show

- Who the person is. Anyone holding the key's 12 words can answer.
- That the key was not copied.
- That the user meant to sign in to this site: the demo signs any challenge it is given.
- Anything after a restart: the site keeps its state in memory.
- Expiry in clock time: a challenge expires after a number of further challenges.

Membership sign-in (one of an authorised set, without saying which) is **PLANNED / 設計中** and not
built.
