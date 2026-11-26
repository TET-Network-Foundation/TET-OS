# Operator kit v0 (simulation, design sketch)

**Before you run it.**

- The job is made up. No robot moved, and no company is named or meant. There is no real customer.
- One person made and held both sides' keys here, the robot's and the customer's, on one machine.
  The check cannot tell that two parties took part.
- **Nothing is anchored on a chain in this version.** The chain step ("existed before block N") is
  PLANNED (設計中), not built: no `tet-cli` command signs the stamp transaction a node would mine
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
3. **Writes one folder** that anyone can check offline with `tet-cli` built: no key, no account and
   no server, but the check runs `tet-cli agent verify`, so it needs `tet-cli`.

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
| both sides sign a hand-over whose document names another job than `job.log` | `handover: document.txt names job J-9999, but job.log is job J-0412` |
| `job.log` starts a second job before the first ends (signed by the robot) | `handover: job.log does not name one job from its start to its end: line N mentions a job start or end between ...` |
| the first line that mentions a job is not its start line in the exact form (a space before the colon, text before it) | `... from its start to its end: line N, the first line that mentions a job, is not a start line ...` |
| the last such line is not its end line in the exact form (a trailing space, tab or CR, text after `end`) | `... from its start to its end: line N, the last line that mentions a job, is not an end line ...` |
| any line where the word `job` is followed by another id than the start and end lines' (`0 job J-0412` on its own line, `start: switched to job J-0413 start`, `now doing job J-0413`) | `... from its start to its end: line N names job J-0413, another job than the one its start line 1 and end line M name` |
| a line of `job.log` is longer than 1024 bytes (`MAX_LINE`), also an honest one; checked before any job rule reads the log | `job.log: line N is L bytes, over the cap of 1024 bytes for one line; a longer line is refused, also an honest one` |
| a side's log holds more than 600 records (`MAX_RECORDS`), also an honest one; counted before any record is verified | `robot-log: more than 600 records, over the cap the check verifies in one log; ...` (or `customer-log:`) |
| `anchor.json` claims a block | `anchor: this version reads no chain proof, so an anchor claim is refused` |

A log of a job that never happened, signed the same way, checks `VALID`. That is a test too: the
check judges bytes and keys, never the world.

`controls.py` breaks each of the kit's own checks in turn, in a scratch copy, and requires the tests
for it to fail (26 of 26 do). Which key half fails inside `tet-cli agent verify` is tet-cli's own check;
it is not switched off here. Two controls make the kit drop one half's refusal (Ed25519, then ML-DSA-44),
and one makes it drop the logs' record check, so each breaks one thing; the one-half-at-a-time tests are
the swapped-half tests above, and the half check itself is tet-cli's.

## The chain step: PLANNED (設計中), not built

The plan is to stamp the hand-over record's hash on a **local test chain** (its own chain id and
genesis, never a public node; no public TET node runs today). Nothing in this version does it, and
nothing pretends to. Exactly what it will need (survey: `prep/design/CHAIN-ANCHOR-OPTIONS.md`,
checked against this branch's base c05fd42):

- **a running local TET node** (`TET-Core` from this repository, its own chain id), and a test wallet
  on it holding at least the 1,000 µTET file fee;
- **a signed `TxV1::FileFee`** whose `file_id` is `stamp_file_id(<hand-over record>)` (the first 16
  bytes of its SHA-256, as a UUID), **posted to `POST /tx/submit`** (or `POST /files/fee`, the same
  handler) and **mined**: `GET /explorer/tx/<hash>` gives the block height. `FileFee` has an arm in
  `apply_consensus_block_batch`, so a block carrying it is applied, not refused. No new transaction
  variant and no new signed format;
- **a signer outside the browser.** No `tet-cli` command builds or signs a `FileFee` today; only browser
  code does (`tet-network/ui/app/lib/files.ts`). That is a `tet-cli` change, the maintainer's call;
- **a way to check it.** The existing anchor check (`check_anchor` in `tet-core/src/sigs.rs`, used by
  `notebook.py verify --node`) asks a node over HTTP. There is no offline inclusion proof, so an
  offline `check` could only say "checked against node X" or "not checked".

Until then the package says `not-anchored`, the `CHAIN:` line says PLANNED and names these needs, and
the checker refuses any package that claims an anchor.

## What it does not show

The check prints its full list. In short: that the job happened; when anything happened (a log
time is what the robot wrote); anything about a chain (nothing is anchored); who holds either key,
or that the two sides are different organisations; that the robot's side did not sign a second,
different log with the same key; where the pins came from.

Two job rules judge `job.log`. A line "mentions a job" when it holds the words `job` and `start` or
`end` in any case and spacing; the first such line must be the exact start line, the last the exact
end line, and no other line may be one. And wherever the word `job` (any case) is followed on the same
line by an id-shaped token, that token must be the start line's id; the token may follow `job` with no
space (`jobJ-0413`), and every `job` is judged, also one inside the id. This fails closed: an honest log
that names a second job, writes `job` before any other word (`the job site`), or writes `jobs`, is refused
too, and so is a start line whose id begins with `-`.

Not seen by either rule, so not judged (each example was checked: the package checks VALID although
that line names another job than the hand-over does):

- a look-alike letter from another alphabet: `0 jоb J-0412 start: ...` with a Cyrillic `о`;
- a word split by another character, `0 j-ob J-0412 start: ...`, or over two lines when no id follows
  the word job on its line: `0 job` / `1 J-0412 start: ...`;
- another noun than job, or an id with no word `job` right before it: `0 task J-0412 start: ...`,
  `5 switched to J-0413`, or a lone CR that starts a new log line inside one line;
- `begin` or `finish` instead of `start` and `end` where no `job <id>` is written: `0 J-0412 begin` /
  `16700 J-0412 finish` (written as `job J-0412 begin`, the id rule refuses it).

Two caps bound what the check reads, and both fail closed. A line of `job.log` over 1024 bytes is refused,
never cut or skipped, before any job rule runs, also when it is honest; the made-up job's longest line is 58
bytes (59 with its newline), and a longer event should be split into lines. A side's log of more than 600 records (a ten-minute
job at one chunk a second) is refused before any record is verified, because each record costs one
`tet-cli agent verify`. `job.log` itself is at most 1 MiB. On the machine this was built on, the longest
check the caps still allow, a 1 MiB `job.log` whose lines are all exactly 1024 bytes, took at most 1.5 s
(three hostile shapes, three runs each, every signature valid); the job rules read each line once. The record
cap is the slow one: a robot log of exactly 600 records checked VALID in 156 s, nearly all of it one
`tet-cli agent verify` per record. That is not the worst the caps allow: the cap is per side, so the
customer's log may hold 600 records too, the robot's log is verified twice (once for its chunks, once for
the hand-over), and a record that cites a permit costs a second verify. The slowest package the caps
allow was not measured; from these parts it is several times 156 s.

The keys are test keys, and this is a sketch, not a format.
