# Operator kit v0 (simulation, design sketch)

**Before you run it.**

- The job is made up. No robot moved, and no company is named or meant.
- **Nothing is anchored on a chain in this version.** The chain step ("existed before block N") is
  planned, not built: no `tet-cli` command and no node route mines a stamp for a given hash today
  (see "The chain step" below). The package says so, and the checker refuses a package that claims
  an anchor.
- Test keys only. `kit make` creates two fresh keys and throws them away when it finishes.
- The check shows that these bytes were signed by these keys. It does not show that the job
  happened, or that any line of the log is true.
- A sketch, not a format. Nothing here is final.

## What it is

An inspection robot writes a job log. The kit does three things with it:

1. **Signs the log in chunks.** The log is cut into runs of whole lines, one per second of log time,
   and the robot's key signs one record per chunk (Ed25519 and ML-DSA-44, through `tet-cli agent sign`
   and the machine notebook, as the simulated-drone films do).
2. **Makes a hand-over record.** The robot's side and the customer's side both sign one record
   (the two-party sketch in `../two-party-v0`). Its agreed hash opens to a short document naming the
   job, the log's SHA-256 and the log root: a hash over every signed chunk line.
3. **Writes one folder** that anyone can check with no key, no account and no server.

## Five minutes

From the repository root, with `tet-cli` built (`target/release/tet-cli`, or set `TET_CLI`):

    python3 prep/demos/operator-kit-v0/kit.py make /tmp/kit-pkg
    python3 prep/demos/operator-kit-v0/kit.py check /tmp/kit-pkg

`check` prints `VALID` or `INVALID`, a line per problem, a `CHAIN:` line, and then two lists:
what this shows and what it does not show. Try changing one byte of `/tmp/kit-pkg/job.log` and run
`check` again: it names the chunk.

## What is in the package

| Path | What |
|---|---|
| `job.log` | the robot's log, exactly as written |
| `robot-log/` | the robot's notebook export: one signed record per chunk, then the hand-over |
| `customer-log/` | the customer side's notebook export: the hand-over |
| `pins/robot.pin`, `pins/customer.pin` | each side's two key ids |
| `handover/record.bin`, `sig.a.json`, `sig.b.json` | the two-party record and both signatures |
| `handover/document.txt`, `random.hex` | what the record's agreed hash opens to |
| `anchor/anchor.json` | `{"status": "not-anchored"}` in this version |

The pins travel inside the package here, for the demo. A real checker would get each pin from its
side, not from the package.

## What the check refuses, each for its own reason

All through the real notebook and `tet-cli`; nothing is mocked (`test_kit.py`):

| Change | Refused as |
|---|---|
| one byte of `job.log` | `chunk N: the bytes in job.log differ from the signed hash` |
| bytes added after the last chunk | `chunks: job.log has N bytes after the last signed chunk` |
| one half of a chunk signature swapped for a valid one over another chunk (each half on its own) | `robot log: record N: ...` naming that half |
| one half of a hand-over signature swapped the same way | `handover: <side>: signature: ...` naming that half |
| a hand-over field changed | both signatures refused, and both logs show a different record |
| `document.txt` changed | `handover: the agreed hash does not open to document.txt with random.hex` |
| both sides sign a hand-over naming another log root | `handover: document.txt does not name this job.log and its signed chunks` |
| `anchor.json` claims a block | `anchor: this version reads no chain proof, so an anchor claim is refused` |

A log of a job that never happened, signed the same way, checks `VALID`. That is a test too: the
check judges bytes and keys, never the world.

`controls.py` breaks each of the kit's own checks in turn, in a scratch copy, and requires the tests
for it to fail (7 of 7 do). Which key half fails inside `tet-cli agent verify` is tet-cli's own check;
it is not switched off here.

## The chain step (planned)

The plan is to stamp the hand-over record's hash on a **local test chain** (its own chain id and
genesis, never a public node) and have `check` read the block and the inclusion from the package.
What is missing, checked against this repository's main (c05fd42):

- no `tet-cli` command signs and submits a `TxV1::FileFee` (or a `SponsorFeeRequestV1`) for a given
  hash; today only browser code builds that transaction (`tools/machine-notebook/README.md`,
  "Anchoring: not possible from the notebook yet");
- the existing anchor check (`notebook.py verify --node`) asks a running node over HTTP
  (`/sigs/search`, `/explorer/tx/<hash>`); there is no offline inclusion proof that a package could
  carry and a checker could verify with no node.

Both are changes to `tet-cli` or the node, so they are the maintainer's call and are not in this demo.

## What it does not show

The check prints its full list. In short: that the job happened; when anything happened (a log
time is what the robot wrote); anything about a chain (nothing is anchored); who holds either key,
or that the two sides are different organisations; that the robot's side did not sign a second,
different log with the same key; where the pins came from. The keys are test keys, and this is a
sketch, not a format.
