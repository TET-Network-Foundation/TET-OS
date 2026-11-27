# Operator kit v0 (simulation, design sketch)

**Before you run it.**

- The job is made up. No robot moved, and no company is named or meant. There is no real customer.
- One person made and held both sides' keys here, the robot's and the customer's, on one machine.
  The check cannot tell that two parties took part.
- **Nothing is anchored on a chain in this version.** The chain step ("existed before block N") is
  PLANNED (設計中), not built: no `tet-cli` command signs the stamp transaction a node would mine
  (see "The chain step" below). The package says so, and the checker refuses a package that claims
  an anchor.
- Test keys only. Each key lives in a file of its own on this machine: the robot's in its device
  folder, the customer's in a key file. `kit make` reads them from there and writes no copy of either.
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

From the repository root, with `tet-cli` built (`target/release/tet-cli`, or set `TET_CLI`). To build it:

    RISC0_SKIP_BUILD=1 cargo build -p tet-cli --release

`RISC0_SKIP_BUILD=1` skips the zk guest, which the kit does not use. With the crates already downloaded,
six builds into an empty `target/` took between 2 min 43 s and 4 min 17 s on an Apple M3 Mac
(2026-11-19, `tools/machine-notebook/README.md`); the first download of the crates is not timed. Not
timed again for the kit.

1. Make the two keys. Each `init` makes a new key, keeps it in a file only you can read (mode 0600),
   and prints only its key id. `init` needs a chain name and hash; the ones below are for the demo, and any will do.

       export TET_CHAIN_ID=kit-demo TET_GENESIS_HASH=$(printf '%064d' 0)
       python3 tools/machine-notebook/notebook.py init --dir /tmp/kit/robot
       python3 tools/machine-notebook/notebook.py init --dir /tmp/kit/customer-keys

   `/tmp/kit/robot` is the robot's device folder. The customer's key file is
   `/tmp/kit/customer-keys/device.key`.

2. Hand over the pins. A pin is a key's two public ids, not the key. Each side gives the checker
   its own pin, kept apart from any package:

       mkdir /tmp/kit/pins
       cp /tmp/kit/robot/device.pin /tmp/kit/pins/robot.pin
       cp /tmp/kit/customer-keys/device.pin /tmp/kit/pins/customer.pin

3. Make the package and check it:

       python3 prep/demos/operator-kit-v0/kit.py make /tmp/kit/pkg \
           --robot-dir /tmp/kit/robot --customer-key /tmp/kit/customer-keys/device.key
       python3 prep/demos/operator-kit-v0/kit.py check /tmp/kit/pkg \
           --robot-pin /tmp/kit/pins/robot.pin --customer-pin /tmp/kit/pins/customer.pin

`check` prints `VALID` or `INVALID`, a line per problem, a `CHAIN:` line, and then two lists:
what this shows and what it does not show. Try changing one byte of `/tmp/kit/pkg/job.log` and run
`check` again: it names the chunk. In one command (it flips one bit of byte 100, then checks):

    python3 -c "p='/tmp/kit/pkg/job.log'; b=bytearray(open(p,'rb').read()); b[100]^=1; open(p,'wb').write(b)" &&
    python3 prep/demos/operator-kit-v0/kit.py check /tmp/kit/pkg \
        --robot-pin /tmp/kit/pins/robot.pin --customer-pin /tmp/kit/pins/customer.pin

Run `check` with no pins and it refuses and says which are missing.

A robot folder takes one job: `make` writes the job's records into it, and refuses a folder that
already holds records. For a second job, `init` a new robot folder.

## Where each key lives, and who can read it

| Key | Where it lives after `make` | Who can read it |
|---|---|---|
| the robot's key | `device.key` in the robot's folder, where `init` wrote it | the user who made it (mode 0600), and anyone who can read that user's files (an administrator, a backup) |
| the customer's key | the customer's key file, where it was | the same |
| copies of either | none: `make` writes no copy. For the hand-over, its scratch folder holds a link to the customer's key file, not the key, and the folder is removed when `make` ends | |
| the pins | the files each side handed over, and `pins/` inside the package | anyone: a pin is public. `check` never reads the copy inside the package |

Before reading a key file, `make` refuses it if it is a symbolic link, not a plain file, not yours, or
readable or writable by anyone but you (any mode bit outside 0600). These are the sign-in prototype's
key file rules, with its refusal texts. Only the file itself is checked, and only when `make` starts:
a folder above it that is a link, or that others can write to, is not checked, and the machine notebook
opens the robot's key file again, by its path, for every record it signs. A file swapped in between
would not be seen. A key file you cannot read at all (mode 0000) is refused with the text "changed
while being opened", which names the wrong cause.

The phrase reaches `tet-cli agent sign` through that child process's environment, as in the machine
notebook. Whoever can read a key file can sign as that side; the check cannot tell.

## What is in the package

| Path | What |
|---|---|
| `job.log` | the robot's log, exactly as written |
| `robot-log/` | the robot's notebook export: one signed record per chunk, then the hand-over |
| `customer-log/` | the customer side's notebook export: the hand-over |
| `pins/robot.pin`, `pins/customer.pin` | each side's two key ids, as `make` found them; `check` does not read them |
| `handover/record.bin`, `sig.a.json`, `sig.b.json` | the two-party record and both signatures |
| `handover/document.txt`, `random.hex` | what the record's agreed hash opens to |
| `anchor/anchor.json` | `{"status": "not-anchored"}` in this version |

`check` takes each side's pin from the file it is given with `--robot-pin` and `--customer-pin`, which
must lie outside the package. Whoever made a package chose the pins in it, so a package signed with other
keys carries pins that agree with it; only pins from outside can refuse it.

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
| both sides sign a hand-over whose summary names another job than `job.log` and `document.txt` (summary J-0412, log and document J-0413) | `handover: the summary both sides signed in record.bin names job J-0412, but job.log and document.txt name job J-0413` |
| both sides sign a summary with no word job, with job twice, or in another form | `handover: the summary both sides signed in record.bin, '<summary>', names no job` (or `says job 2 times, so it names more than one job; ...`, or `is not in the exact form 'inspection job <id> handed over'`) |
| `job.log` starts a second job before the first ends (signed by the robot) | `handover: job.log does not name one job from its start to its end: line N mentions a job start or end between ...` |
| the first line that mentions a job is not its start line in the exact form (a space before the colon, text before it) | `... from its start to its end: line N, the first line that mentions a job, is not a start line ...` |
| the last such line is not its end line in the exact form (a trailing space, tab or CR, text after `end`) | `... from its start to its end: line N, the last line that mentions a job, is not an end line ...` |
| any line where the word `job` is followed by another id than the start and end lines' (`0 job J-0412` on its own line, `start: switched to job J-0413 start`, `now doing job J-0413`) | `... from its start to its end: line N names job J-0413, another job than the one its start line 1 and end line M name` |
| a line of `job.log` is longer than 1024 bytes (`MAX_LINE`), also an honest one; checked before any job rule reads the log | `job.log: line N is L bytes, over the cap of 1024 bytes for one line; a longer line is refused, also an honest one` |
| the robot's log holds more than 54 records (`MAX_ROBOT_RECORDS`), or the customer's more than 4 (`MAX_CUSTOMER_RECORDS`), also an honest one; counted before any record is verified | `robot-log: 55 records, over its cap of 54 records the check verifies in that log; a longer log is refused before any record is verified, also an honest one` (or `customer-log:`, with its count and cap) |
| a handed-over file makes a reading tool raise (a record of 500,000 nested brackets makes the JSON reader raise `RecursionError`) | `robot-log/records/3.json: could not be read: the check raised RecursionError while reading it, so it is refused`: `INVALID`, the same exit code as any other refusal, and no traceback |
| an envelope of 500,000 nested brackets (`records/N.json.sig.json`) | `robot-log/records/3.json.sig.json: could not be read: ...`, naming the envelope, not its record |
| a reason quotes bytes from the package that cannot be printed (an Ed25519 key id holding a lone surrogate) | the reason printed with those bytes escaped (`tet-ed25519:\ud800`), `INVALID`, no traceback |
| a reason quotes a control character (`\x1b`), or the output stream cannot write a character (`PYTHONIOENCODING=ascii`) | every line of the report printed escaped (`\x1b`, `\xe9`, `\u8a2d`), no traceback, the same verdict and exit code |
| a log's `chain.json` is there but is not JSON, or lacks a field | `robot-log: chain.json is not a chain binding: a plain file of JSON naming chain_id and genesis_hash, as notebook.py init writes it` (or `customer-log:`) |
| a log has no `chain.json` | `robot-log: chain.json is missing` (or `customer-log:`) |
| `anchor/anchor.json` names a key twice (`{"status": "anchored", "status": "not-anchored"}`) | `anchor: anchor.json names a key twice, so what it says cannot be told; refused` |
| `job.log` over 1 MiB (`MAX_LOG`, 1,048,576 bytes); a `job.log` of exactly 1 MiB is read | `package: job.log is over 1048576 bytes` |
| the whole package made and signed with another robot key, its `pins/` naming that key | against the robot's pin from outside, every robot record: `robot log: record N: key: signed by <other key>, not this device's <pinned key>` |
| the same with another customer key | against the customer's pin from outside: `handover: record: does not name the pinned party <pinned key>` |
| `check` given no pin, or one | `pins: no --robot-pin and no --customer-pin given; ...` (or the one missing) |
| a pin file with a second name (a hard link), wherever that name is | `pins: --robot-pin <path> has another name (a hard link); give a copy of the pin` |
| a folder in the package the check cannot list (`chmod 000`) | `package: x cannot be listed, so the check cannot tell what it holds; refused` |
| more than 512 files and folders in the package (`MAX_ENTRIES`), also an honest one; counted before anything else is read | `package: more than 512 files and folders, over the cap the check reads; refused before anything in it is read, also an honest one` |
| a pin given from inside the package | `pins: --robot-pin <path> is inside the package being checked; give a copy kept outside it` |
| a key file with any mode bit outside 0600 (0644, 0640, 0604, 0700, 0601, 4600, 2600, 1600), the robot's or the customer's | `make`: `key file <path>: mode 0644 is wider than 0600; chmod 600 it`, before the file is opened, and nothing is signed |
| a key file that is a symbolic link | `make`: `key file <path>: is a symbolic link; give the file itself`, before it is opened |
| a robot folder that already holds records | `make`: `robot folder <path>: already holds records; ...` |
| the robot's key given as the customer's | `make`: `the customer's key file holds the robot's key; each side signs with its own key` |
| `anchor.json` claims a block | `anchor: this version reads no chain proof, so an anchor claim is refused` |

A log of a job that never happened, signed the same way, checks `VALID`. That is a test too: the
check judges bytes and keys, never the world.

`controls.py` breaks each of the kit's own checks in turn, in a scratch copy, and requires the tests
for it to fail (52 of 52 do). Taken out, the catch of a crash leaves a traceback; its tests run `kit.py` in its own process and assert on the report line, so that control must fail by their assertion, not by an error; so must the control that prints a reason without escaping it. Which key half fails inside `tet-cli agent verify` is tet-cli's own check;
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
different log with the same key; that the pins handed to it are the right ones (it trusts the pin
files it is given; here one person made both).

No phrase and no key appears in what `make` or `check` print, in the package, in the robot's records,
or in the temp folder they were given: a test runs both with a temp folder of its own and searches all
of these, and `make`'s scratch folder just before it is removed, for either phrase and for any three of
its words in a row. Temp files elsewhere, and what `tet-cli` keeps in memory, are not searched.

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

An id that holds the word job, such as `J-job-1`, is refused, also in an honest log: the word job
inside the id is followed by `1`, which is not the start line's id, so the reason reads
`line 1 names job 1, another job than the one its start line 1 and end line 2 name`. That is the id rule
judging every word job, as it must; a separate refusal of every id that holds the word job would answer
before the other job rules and leave their tests nothing to check.

### The summary's job

The summary is the sentence both sides sign and a reader sees first. `make` builds it from the package's
job id, `inspection job <id> handed over`, so no job text is fixed. `check` reads the id back out of the
text by one strict rule, because the record has no field of its own for the job, and this version does not
change the signed format: the word job (any case, also inside a longer word) appears exactly once, and the
whole summary is `inspection job <id> handed over`, the id 1 to 32 letters, digits or hyphens as in the
start line of `job.log`. That id must be the one `job.log` and `document.txt` name. A summary written
another way, also an honest one (`tank T-3: job J-0412 done`), is refused.

### Limits

Four caps bound what the check reads, and all fail closed: the files and folders of the package (512), the
size of `job.log` (1 MiB), the length of one of its lines (1024 bytes), and the records of each side's log
(54 and 4). More than 512 files and folders are refused before anything in the package is read, also an
honest package. A line of `job.log` over 1024 bytes is refused,
never cut or skipped, before any job rule runs, also when it is honest; the made-up job's longest line is 58
bytes (59 with its newline), and a longer event should be split into lines. `job.log` itself is at most
1 MiB; on the machine this was built on, the slowest `job.log` the caps allow (all lines exactly 1024 bytes)
took at most 1.5 s, and the job rules read each line once.

The record caps are per side, because the two logs honestly hold very different numbers: the robot's log of
the made-up job holds 18 records (17 chunks and the hand-over), and its cap of 54 is a job three times as
long; the customer's log holds one record, the hand-over, and its cap of 4 leaves room for a few more
hand-overs. A log over its cap is refused before any record is verified, also an honest one, and the reason
names the side, the count and the cap. Each record costs one `tet-cli agent verify`, two if it cites a
permit. Each log is verified once: the robot's log is read for its chunks and again by the two-party check
for the hand-over's place in it, and the second read reuses the result of the one before, since both judge the same
signatures, key, chain and permits.

**Measured worst case: 18.1 s** for the whole check, on the machine this was built on: the slowest of
every run below. Every shape fills both caps: the robot's log at 54 records, every reading citing its own
valid permit, so the robot's log passes and the check goes on to the customer's; the customer's log at 4
records, its readings citing permits too. Short readings: 14.6, 16.2, 15.3 s, and again while the test
suite and the controls ran on the same machine: 18.1, 17.4, 17.5 s. Readings of 700 kB: 16.0, 16.3,
14.4 s. Readings of 700 kB and a 16 MiB `chain.txt` on the customer's side: 13.8, 13.8, 13.7 s (that
package is refused for its `chain.txt`, but only after every customer record was verified). Both caps
full without permits took 7.5 s at most, the honest sample 2.4 s. The count of `tet-cli` calls is what the
caps bound: at most 2 per record and 2 for the hand-over's signatures, 118 in all; the size of an envelope
or a payload did not change the time of one call.
Another machine, or a busy one, takes longer; the bound is in records, not seconds.

The keys are test keys, and this is a sketch, not a format.
