# How a hash becomes "existed before block N" in this repository

A read-only survey, written for the operator kit (`prep/demos/operator-kit-v0`), whose chain step is
planned and not built. No code was changed for this note, no node was started, and no transaction was
sent. Checked against this branch's base, c05fd42 (the merge of PR #286; local `main` and `origin/main` as
last fetched are older and do not contain it), and the `tet-cli` binary built from this
repository on 2026-11-22.

**The honest limit, for every path below:** no public TET node runs today. Any anchor made now is on
a **local test chain**: its own chain id and genesis, on the machine that made it. It shows "this hash
was in block N of that local chain", which is worth what the person running that chain is worth.

## The one mechanism that exists: a mined `FileFee` whose `file_id` is the record's stamp

There is exactly one way a hash gets into a block here, and every path below ends in it.

- `TxV1::FileFee { from_wallet, storage_wallet, file_id, fee_micro }` (`tet-core/src/protocol.rs`).
  It carries no free-form hash field. A stamp puts the hash into `file_id`:
  `stamp_file_id(record)` in `tet-core/src/sigs.rs` is the **first 16 bytes** of the record's
  SHA-256, written as a UUID. So the block holds 128 bits of the hash, not all 256.
- It is **appliable**: `apply_consensus_block_batch` (`tet-core/src/ledger.rs`) has a `FileFee` arm,
  which moves the fee (`FILE_FEE_MICRO` = 1,000 µTET, `tet-core/src/fees.rs`: 25% treasury, 50% the
  storage wallet, 25% burned) and sets the per-transaction applied marker. It is not one of the
  variants that fall to the catch-all `unsupported tx in consensus block`.
- The check that turns a mined fee into an anchor is `check_anchor(record, row)` in
  `tet-core/src/sigs.rs`: the transaction row must be canonical, have a block height above 0, be a
  `FileFee`, and carry exactly `stamp_file_id(record)`. It returns the transaction hash and the block
  height. It reads the row from the node's transaction index; there is no inclusion proof that a file
  could carry and a checker could verify without a node.

For reference, every `TxV1` variant and whether a block can carry it:

| Variant | Carries an opaque hash? | Arm in `apply_consensus_block_batch`? |
|---|---|---|
| `SignerLink` | no | no (refused by `/tx/submit`: "use /signer/link") |
| `FoundingMemberEnroll` | no | no |
| `Transfer` | no | yes |
| `GenesisBridge` | no | **no**, and `/tx/submit` refuses it (see CLAUDE.md) |
| `InitialAirdrop` | no | yes |
| `FileFee` | **128 bits of one, in `file_id`** | yes |
| `WorkerRegister` | no | yes |
| `EnterpriseInference` | a prompt SHA-256, bound to an inference job | yes |
| `VerifyZkProof` | no | yes |

`EnterpriseInference` is not a stamp: it pays for and routes an inference job. Using it to carry an
unrelated hash would be misuse, so it is not an option here. No new variant is proposed.

## Path 1: `tet-cli`

```
tet-cli keys {generate, dummy}
tet-cli node status
tet-cli tx send            # a signed Transfer
tet-cli faucet claim       # the one-time InitialAirdrop
tet-cli zk ...
tet-cli admin ...
tet-cli agent {sign, verify}
```

(`tet-cli --help` and each subcommand's `--help`, run on 2026-11-24.) There is **no** stamp, anchor or
generic submit command, and nothing that builds a `FileFee`.

- Against a local node: `tet-cli --node-url http://127.0.0.1:<port> node status` and `faucet claim`
  would reach one. None of them can stamp.
- Limit: stamping from the command line needs a new `tet-cli` subcommand that signs a `TxV1::FileFee`
  with the signer the node already verifies. That is a `tet-cli` change, not a new format.

## Path 2: the node's REST `POST /tx/submit`

`post_tx_submit_impl` (`tet-core/src/rest/handlers/ledger.rs`) verifies the envelope, then routes by
variant. A `FileFee` goes to the same handler as `POST /files/fee` (`post_files_fee`,
`tet-core/src/rest/handlers/files.rs`), which checks: the envelope verifies; the variant is `FileFee`;
`fee_micro` equals `FILE_FEE_MICRO`; `file_id` is a UUID; `from_wallet` is 64 hex and equals the
signer; `storage_wallet` is set; the sender has the funds; and mempool admission. It does not require
the file to have been uploaded first.

```
POST /tx/submit     (or POST /files/fee)   body: a hybrid-signed TxV1::FileFee envelope
GET  /explorer/tx/<hash>                    is it mined, at what height
```

- Against a local node: possible in principle with a funded test wallet (for example after
  `tet-cli faucet claim` on that chain), **not tried in this run**. Docker is not running here, and
  the documented way to start a dev node is
  `docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d --build tet-core`
  (`tools/machine-notebook/README.md`, "Tested against a local node", 2026-11-07, chain id
  `tet-local-dev`). A `TET-Core` binary from 2026-11-22 is in this worktree's `target/release`;
  starting it bare, without compose, was not tried.
- Limit: something has to build and sign the envelope. Today only browser code does
  (`tet-network/ui/app/lib/files.ts`, `buildFileFeeEnvelopeV1()`).

A sponsored variant also exists: `POST /demo/files/sponsor-fee` takes a `SponsorFeeRequestV1`
signed by the file's sender (`tet-core/src/demo_sponsor.rs`). It only covers files uploaded through
that node and only where a sponsor is configured, so it adds an upload step and a sponsor; it does not
remove the need for a signer.

## Path 3: the machine notebook's `publish` (`tools/machine-notebook`)

```
notebook.py publish --dir <dir> --seq <n> --node <url>
notebook.py verify  --dir <dir> --pin <pin> --node <url>
```

`publish` sends one record's hash to the node's public registry, `POST /sigs/publish`: the notebook
signs the record's hash and a consent over that envelope's SHA-256 (`tet sig publish v1`), both with
`tet-cli agent sign`. This **registers** the hash on that node; it does **not** put it in a block.
The notebook's own README reports `stamp: record 2: published, not anchored` after a publish against
a local node, and its section "Anchoring: not possible from the notebook yet" says why. `verify --node`
reads `/sigs/search` and, where the node holds an `anchor_tx`, re-checks it with `/explorer/tx/<hash>`.

- Against a local node: done on 2026-11-07 (that README), publish only. It worked; it anchors nothing.
- Limit: a node's registry is that node's database, not consensus. It is not "existed before block N".

## Path 4: the /try page's "lab notes" and "mark as genuine"

The "lab notes" entry on /try (`tet-network/ui/app/try/HowPanel.tsx`) promises "one signature and a
block". The stamping code under it is `anchorRecord()` in `tet-network/ui/app/lib/hash_stamp.ts`,
called from `GenuinePanel.tsx`:

1. upload the record, encrypted to its signer (`POST /files/upload`);
2. get its `FileFee` submitted (`settleFileFee()` in `files_fee.ts`, which has a `"self"` mode, a
   signed `TxV1::FileFee` to `POST /files/fee`, and a `"demo-sponsor"` mode, a `SponsorFeeRequestV1`
   to `POST /demo/files/sponsor-fee`; `anchorRecord()` calls only `"demo-sponsor"` and stops unless
   the fee comes back sponsored, so the /try path today needs a node with a sponsor configured);
3. wait until that transaction is mined (`checkStamp()`);
4. give the node the full hash and the transaction (`publishAnchor()` in `proof_code.ts`,
   `POST /sigs/publish` with `anchor_tx`), so `check_anchor` can tie the 128-bit `file_id` back to
   the full record.

- Against a local node: this is the complete path, but it runs in a browser with the browser wallet's
  keys. Pointing the UI at a local node was not tried in this run.
- Limit: it is the only code that makes a real stamp, and it is not callable from a script or the kit.

## What an anchored operator-kit package would need, exactly

1. A running local TET node (its own chain id and genesis), and a test wallet on it holding at least
   1,000 µTET plus whatever admission needs.
2. A signed `TxV1::FileFee` whose `file_id` is `stamp_file_id(<the hand-over record bytes>)`, posted
   to `POST /tx/submit` (or `/files/fee`), and mined: `GET /explorer/tx/<hash>` shows a block height.
3. The package then carries the transaction hash and the block height. Today a checker can confirm
   them only by asking a node (`check_anchor` over the node's index); the offline `kit check` would
   have to say "checked against node X" or "not checked", never more.

## Recommendation for operator kit v0b

1. Anchor through the one appliable path that exists: a `TxV1::FileFee` carrying
   `stamp_file_id(hand-over record)`, on a local test chain, and say "local test chain" on every line
   that mentions it. No new variant and no new signed format.
2. The missing piece is a signer outside the browser: a `tet-cli` subcommand that builds and signs
   that existing `FileFee` envelope (and, separately, `POST /sigs/publish` with `anchor_tx` so the
   full 256-bit hash is tied to the 128-bit `file_id`); that is a `tet-cli` change and the owner's call.
3. Until an offline inclusion proof exists, `kit check` reports the anchor as "checked against
   node <url> at <time>" or "not checked", and keeps refusing an anchor claim it cannot check.
