# Sign in with TET, v0: what the prototype does, for review

**Status: prototype. The design is unreviewed and waits for the cryptography review. Test keys only,
local only (`127.0.0.1`), no real accounts, not production.** Nothing here is a commitment to a
format. The fuller plan is [`docs/plans/SIGN_IN_WITH_TET.md`](../../docs/plans/SIGN_IN_WITH_TET.md);
this note says exactly what the running prototype does, where it falls short of that plan, and what
needs an answer before anything is built further.

Code: `tools/sign-in/signin.py` (the challenge and its checks, already on `main`) and
`prep/demos/sign-in-with-tet/` (the demo page, which adds an account's key pin). No new cryptography,
no new transaction variant, no new signed format: every signature is `tet-cli agent sign` and every
signature check is `tet-cli agent verify`, Ed25519 and ML-DSA-44 both.

## 1. The exchange

1. The site issues a challenge: a fresh random nonce, the site's own name, a kind string and an
   expiry.
2. The user's key signs the challenge's exact bytes with `tet-cli agent sign` (both halves).
3. The site checks, in this order, and refuses with the earliest reason that applies:
   1. **account**: the account exists here;
   2. **key**: the envelope's Ed25519 key id equals the account's pinned Ed25519 key id; then the
      ML-DSA-44 key id equals the pinned ML-DSA-44 key id (one reason per half);
   3. **payload type**: `application/vnd.tet.signin-challenge+json`;
   4. **signature**: `tet-cli agent verify` (each key id names the key that signed, and both halves
      verify over the signed bytes);
   5. **challenge**: the payload is a canonical challenge of this kind;
   6. **domain**: its `domain` is this site's own;
   7. **nonce**: issued here; then the payload is byte for byte the challenge issued for that nonce;
      then not used before;
   8. **expired**: the site's counter is still at or below the challenge's `expires_seq`.

   Only then is the nonce marked used.

## 2. The challenge and its canonical bytes

```json
{"domain":"example.test","expires_seq":9,"kind":"tet_signin_challenge_v1","nonce":"<64 hex>","v":1}
```

- `nonce`: 32 bytes from the operating system's random source, lowercase hex.
- `kind`: `tet_signin_challenge_v1`. It is the purpose string; there is no separate `purpose` field.
- `domain`: a bare host name (the audience). Not an origin: no scheme, no port.
- `expires_seq`: the site's challenge counter plus 8. The counter goes up by one for each challenge
  the site issues; a challenge is good while counter <= `expires_seq`. **Expiry counts challenges, not
  seconds** (deterministic for tests; not what a real site would want).
- Canonical bytes: JSON with keys sorted, no spaces (`,` and `:` separators), ASCII only
  (`json.dumps(sort_keys=True, separators=(",", ":"), ensure_ascii=True)`). The site refuses a payload
  that does not re-serialise to the same bytes.

The bytes actually signed are not the challenge alone: `tet-cli agent sign` signs the existing agent
pre-image (encoding `tet agent payload v1`), which binds, length-prefixed, the chain id, the genesis
hash, the payload type and the payload. The prototype uses an example chain id that no node runs.

## 3. What binds an answer to one use at one site

- **Replay**: the site keeps every nonce it has accepted, and refuses a second answer for it.
- **Expiry**: an answer after `expires_seq` is refused, so an unanswered challenge cannot be held
  back and used later.
- **Audience**: the signed challenge names the site. An answer to another site's challenge is
  refused on `domain` even when it is validly signed by the right key (tested). The site also refuses
  a nonce it did not issue and a challenge that is not byte for byte the one it issued.
- **Halves**: one valid half from another challenge, with the other half correct, is refused for
  that half, each half in turn (tested).
- **Key**: the site holds both key ids for the account and checks each half against its own pin. A
  verifier must pin both key ids, and check each half against its own.

What the binding does not stop: a site that relays another site's real challenge to the user and
asks them to sign it. The signed challenge names the real site, so the answer is valid there. Only
the signer showing the domain and checking where the request came from can stop that, and the
prototype signs whatever it is given.

## 4. What a verifier must store

- **Trust anchor**: per account, the two key ids enrolled (`tet-ed25519:<hex>`,
  `tet-mldsa44:<sha256 hex of the public key>`). Enrolment (how the site learns them, while signed in
  some other way) is not built.
- **Issued challenges**: nonce -> exact bytes, until they expire.
- **Used nonces**: until they expire. After that the expiry check refuses them anyway.
- **The chain id and genesis hash** it verifies against (from its own configuration, never from the
  envelope).

The prototype keeps all of this in memory, never prunes expired entries, and puts no cap on the
number of outstanding challenges. A real verifier needs both a bound and a way to see it.

## 5. Where v0 falls short of the plan

| plan (`docs/plans/SIGN_IN_WITH_TET.md`) | v0 prototype |
|---|---|
| full origin (scheme, host, port) | bare domain |
| expiry in time | expiry in counted challenges |
| `purpose` field | `kind` only |
| own signing domain `tet signin v1` | the agent pre-image, with its own payload type |
| per-site keys derived from the words | the one key it is given |
| signer checks where the request came from and shows the site | signs any challenge |
| anonymous membership mode | **PLANNED / 設計中**, not built |

## 6. Open questions for review

1. **Membership sign-in** ("one of an authorised set, without saying which"): which construction,
   and does it fit the post-quantum rule (no pairing-based wrap)? Nothing is built.
2. **The binding and canonicalisation**: is sorted-key JSON with a re-serialisation check enough, or
   should the challenge be a length-prefixed field list like the agent pre-image? Is a payload type
   inside the shared agent pre-image enough separation from other agent signatures, or does sign-in
   need its own domain (as the plan says)?
3. **The key model**: does one long-lived key (12 words, copyable, no revocation in v0) fit a login
   at all? Per-site keys, revocation and recovery are open.
4. **Expiry**: clock time (whose clock, what skew) instead of counted challenges.
5. **Relay**: what the signer must show and check so that a relayed challenge is refused before it is
   signed.

## Not claimed

That this is secure, reviewed, or ready for any real account; anything about who holds a key; that
a key was not copied.
