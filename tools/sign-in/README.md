# Sign in with TET: a local-only prototype

**Status: prototype. The design has not been reviewed. Not for real logins.** It runs on
`127.0.0.1` only, keeps its state in memory, and is bound to an example chain id no node runs. The
design it is a small piece of is `docs/plans/SIGN_IN_WITH_TET.md` (on `main`; design only, for
review).

## What it does

1. A tiny server issues a challenge:
   `{"v":1,"kind":"tet_signin_challenge_v1","domain":"example.test","nonce":"<32 random bytes, hex>","expires_seq":N}`
2. The client signs the challenge's exact bytes with `tet-cli agent sign`, payload type
   `application/vnd.tet.signin-challenge+json`, and posts the envelope back.
3. The server checks the envelope with `tet-cli agent verify` (both halves, Ed25519 and ML-DSA-44),
   then, in this order: the payload type; that the payload is a canonical challenge; that its
   domain is the server's own; that the nonce was issued here; that the challenge is byte for byte
   the one issued; that the nonce has not been used; that it has not expired. Then it marks the
   nonce used and answers with the signer's key id.

No new cryptography: every signature and every signature check is `tet-cli agent sign` / `verify`.

`expires_seq` counts challenges, not time. The server's seq goes up by one for every challenge it
issues, and a challenge is good while seq <= its `expires_seq` (8 more challenges by default).

```sh
cargo build -p tet-cli --release            # or set TET_CLI=path/to/tet-cli
python3 tools/sign-in/signin.py serve --domain example.test --port 8765
TET_MNEMONIC='…12 words…' python3 tools/sign-in/signin.py login --server http://127.0.0.1:8765
python3 tools/sign-in/test_signin.py        # the guard, also run in CI
```

## The key file

So that a sign-in on one laptop needs the words neither on the screen nor in the shell:

```sh
python3 tools/sign-in/signin.py key new --file ~/.tet/signin.key       # prints only the key id
python3 tools/sign-in/signin.py login --key-file ~/.tet/signin.key --server http://127.0.0.1:8765
```

`key new` makes a key with `tet-cli keys generate`, checks that tet-cli signs with the key id it
printed, writes the 12 words to the file with mode 0600 (as `notebook.py init` writes
`device.key`) and prints only the key id. It never replaces a file that is already there.

`login --key-file` refuses, before it opens the file, a symbolic link, anything that is not a plain
file, a file of another user, and a file whose mode allows anything more than 0600 (`chmod 600` it).
Then it reads at most 1024 bytes and refuses anything but a 12- or 24-word phrase. A refusal names
the file and never shows what is in it.

Which way is for what: the key file is for your own laptop, where you sign in again and again.
`TET_MNEMONIC` is for a one-off, or a script that already holds the words some other way. Giving
both is refused, so it is always clear which key signed. The challenge, the signatures and the
server's checks are the same either way.

### Shows

- `key new` and `login --key-file` print neither the words nor any three of them in a row.
- A key file whose mode allows more than 0600 (setuid, setgid and sticky bits included), or a
  link to a key file, is refused before it is opened.

### Does not show

- A file on disk is only as safe as the disk and your account. Anyone who can log in as you, or
  read the disk, can read the words. There is no hardware key and no passphrase on the file yet.
- The words still reach tet-cli: for each signature, the one tet-cli it starts gets them in its
  own environment, as with `TET_MNEMONIC`.
- Only the file itself is checked, not the folders above it: a folder that is a link, or that
  others can write to, is followed. A second hard link to the file is not refused.
- The server side is a prototype with test keys and an example chain.

## Tests (`test_signin.py`, real tet-cli, over HTTP)

| case | expected |
|---|---|
| a signed answer to an open challenge | accepted, as the client's key |
| the same signed answer posted again | refused: `nonce: already used` |
| our challenge with its domain rewritten to `evil.test`, validly signed | refused: `domain:` |
| a challenge from an `evil.test` server, signed and relayed here | refused: `domain:` |
| answered after the challenge expired | refused: `expired:` |
| control: the replay against a server with the used-nonce check off | **accepted** |
| a login with `--key-file` from `key new` | accepted, as exactly the key id `key new` printed |
| what `key new` and `login --key-file` print, on stdout and stderr | never the words, nor any three in a row |
| a key file with mode 0644, or 0640, 0604, 0700, 0601, 4600, 2600, 1600 | refused for its mode, before the file is opened |
| `key new` into a folder that does not exist | refused, with the reason |
| a symbolic link to a good key file | refused as a link, before anything is opened |
| `key new` on a path that exists | refused; the old file unchanged |
| `TET_MNEMONIC` without a key file | accepted, as before |
| both `--key-file` and `TET_MNEMONIC` | refused |

Every answer is validly signed by the client's own key, so the signature check passes and the
check each case is named for is the one reached. Each refusal asserts its own reason.

The replay is refused only by the used-nonce check: the challenge is ours, exact and still open
(asserted at the replay). The control test keeps that true: with the check off, the same replay is
accepted, so nothing else is standing in for it.

The domain check is not the only thing between a wrong-domain answer and acceptance: with it
removed, the two domain cases are still refused, by "not the one issued for this nonce" and "nonce:
not issued here". The tests pin the domain reason, so they fail when the domain check goes, but the
refusal itself would not.

## What it shows

In the everyday words the `/signin` page uses: a "question" is the server's challenge, "the site" is
the server's domain, and "a key" is the signer's key id. The page shows these lines word for word,
and `tet-network/ui/scripts/signin_demo_guard.mjs` compares them.

- **This key answered this site's question**, once, before it expired.

## What it does not show

- **Who holds the key.** Anyone with the 12 words can answer. The site learns a key, not a person.
- That you meant to sign in to this site: the prototype signs any question it is given. The full
  design would check where the question came from and show the site's name first; neither is built.
- Anything after a restart: the server keeps its questions in memory only.

## Not in the prototype (from the design)

Per-site keys (the prototype signs with the key it is given), a dedicated `tet signin v1` signing
domain (it uses the agent envelope with its own payload type), origins with scheme and port (it uses
a bare domain), challenges tied to a browser session, the anonymous membership mode, and the
request cooldown. Each needs review, and some need new signing code, which this prototype does not add.
