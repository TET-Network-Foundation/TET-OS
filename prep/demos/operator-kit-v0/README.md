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
   Without `--customer-key`, make skips this step: the package is signed by the robot's key only and holds
   no customer-log, no handover and no customer.pin. Its check takes `--robot-pin` alone, says
   `VALID: signed by the operator only (the robot's key, from --robot-pin); no countersign in this package` and names no
   customer key; it refuses a `--customer-pin`, and refuses a robot log holding anything but the chunks (a
   two-sided package with its customer side removed is refused while its hand-over record is still in the robot
   log; cut down to its chunks, it checks VALID as the operator's alone, so "no countersign in this package" does
   not mean the customer never countersigned). The customer's key enters later, when the customer
   countersigns a record of `job.log`; that countersign is made and checked outside this kit.
   PLANNED (設計中), not built: a mark in each signed chunk that a countersign is expected, so that a package cut
   down to its chunks would be refused. It changes the signed format, so it is not in this version.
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

       export TET_CHAIN_ID=kit-demo TET_GENESIS_HASH=0x$(printf '%064d' 0)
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

`make` prints the job id and the SHA-256 of `job.log`; hand both to the customer with the package.
`check` prints `VALID` or `INVALID`, a line per problem, a `CHAIN:` line, and then two lists:
what this shows and what it does not show. A `VALID` also prints, under `FOR:`, what it was checked for:
the job id, the SHA-256 of `job.log`, the log root, the chunk count and both pinned key ids. Without
`--expect-job` and `--expect-log-sha256` the check compares none of these with what you agreed, and says so:
a package of another job signed by the same two keys checks VALID too. With them, a package naming another
job or another `job.log` is INVALID and the mismatch is named:

    python3 prep/demos/operator-kit-v0/kit.py check /tmp/kit/pkg \
        --robot-pin /tmp/kit/pins/robot.pin --customer-pin /tmp/kit/pins/customer.pin \
        --expect-job J-0412 --expect-log-sha256 <the SHA-256 make printed>
 Try changing one byte of `/tmp/kit/pkg/job.log` and run
`check` again: it names the chunk. In one command (it flips one bit of byte 100, then checks):

    python3 -c "p='/tmp/kit/pkg/job.log'; b=bytearray(open(p,'rb').read()); b[100]^=1; open(p,'wb').write(b)" &&
    python3 prep/demos/operator-kit-v0/kit.py check /tmp/kit/pkg \
        --robot-pin /tmp/kit/pins/robot.pin --customer-pin /tmp/kit/pins/customer.pin

Run `check` with no pins and it refuses and says which are missing.

A robot folder takes one job: `make` writes the job's records into it, and refuses a folder that
already holds records. For a second job, `init` a new robot folder.

## The watcher

    python3 prep/demos/operator-kit-v0/watch.py <logs folder> --notebook <operator notebook> --outbox <folder>

It watches one folder for `*.log` files that the operator's own software writes, and makes for each finished
log the job record `jobrecord.py make` makes (signed by the notebook's key, both halves; no new format), in
`<outbox>/<the log's SHA-256 in hex>-<name>/`. A log is finished when its last line is a whole
`<ms> job <id> end` line and it has not changed since the previous pass. A log that is a link or has more than one name
(a hard link) is not signed. The folder is opened once at start (not through a link) and read only through
that handle: if it is moved, removed or replaced later, each pass says so and reads nothing. A file system error
ends the pass with one line, not the watcher. The watcher trusts only what it wrote: it keeps a list of the
records it made (SHA-256 and log name, and the outbox they are for), signed with the notebook's key, in
`<outbox>.watcher-list.json` beside the outbox. A log whose SHA-256 is on that list is never signed again, also
after a restart. An outbox entry that is not on the list is named on a line as not made by this watcher and is
never counted as signed; a log whose SHA-256 names such an entry waits until it is moved out. A list that changed
since the watcher wrote it, or whose signature does not check at start, is named on a line, and the watcher signs
nothing more until a person looks and restarts it. The list's freshness is not checked yet. A stop after a record is moved into the outbox and before the list is
written leaves that record off the list: the first pass after the next start names it, and that log waits until it
is moved out. The
console's live check does not read the list; it trusts only the signatures and the pinned keys. The outbox is opened once at start too: moved
or replaced later, a pass says so and signs nothing. Each record is made in a private folder the watcher creates for
it in the outbox, `.part-<random>` (mode 0700, opened once and held by its handle; the record folder inside it is
made and opened the same way). A folder swapped in between the make and the open that is not empty or not mode 0700 is let go untouched; an empty mode-0700 folder of the same user swapped in there cannot be told apart from the private one, so it is used and removed after the move. The two
signing tools take paths, so they work in a temporary folder of their own; only the files a record holds are read
back from it and written into the private folder through its handle. They are then read back through the handle,
and the record is moved only when it holds exactly those files and bytes and its signature checks. The move is one
step from the private folder's handle to the outbox's handle that fails when the record's name exists: macOS
`renameatx_np` with `RENAME_EXCL`, or Linux `renameat2` with `RENAME_NOREPLACE`, called through `ctypes`, because
Python's `os` has no such call. The watcher does not start without one. An entry put under the record's name
first is not replaced: it is named on a line, the record is cleared from its private folder, and the log waits
until the entry is moved out. After the move the private folder is removed by its name, once its inode is checked
against the handle. No call removes a folder by its handle, so an empty folder swapped in between those two steps
could be removed; nothing else could. Every outbox entry not on the list, a `.part-` name included, is foreign: put
there before start, during a pass, or left by a stop during signing, it is named on a line and never renamed,
signed, counted or removed. A log whose record name, or whose working name of earlier versions
(`.part-<SHA-256>-<name>`), such an entry holds waits until a person moves it out. A private folder left by a stop
is named the same way and never reused; the log is signed again in a new one. An entry named by the SHA-256 that
is not a whole record is named on a line, and so is an entry whose name differs from a listed record's only in the
character after the SHA-256. Not defended: another program running as the same user, which can swap in its own empty
private folder before it is opened, can enter the private folder, and can read the notebook's key anyway. A signing tool
(tet-cli, 120 s) or page builder (node, 60 s) that gives no answer in time is stopped with a line, and the log is
tried again on the next pass. At most `--max-per-pass` files (default 50) are
opened in one pass; the bound is printed at start, and a pass that stops short says how many it left. It prints
one line per record. It does not reach into a robot. Tests: `test_watch.py`.

## Your own log, not our sample

`own_log.py` signs ONE finished-job log file your own software wrote, byte for byte as it is. Nothing
is added to the file, and nothing is taken from it to name the job: the job's, the robot's and the
site's names are what you type (three flags, or three questions when you run it in a terminal).

    python3 own_log.py sign  <your log file> <new package folder> --robot-dir <robot folder> \
        --job "<job name>" --robot "<robot name>" --site "<site name>"
    python3 own_log.py check <package folder> --robot-pin <copy of the robot's pin, kept outside it>

Which shapes it reads, as tried on the samples in this repository (`test_own_log.py`):

| Your file | What the record says |
|---|---|
| text, one line per event (UTF-8) | read as text: the number of lines |
| CSV (every row the same number of fields, two or more) | read as CSV: rows and fields |
| JSON lines (every line one JSON object) | read as JSON lines: the number of lines |
| PX4 ULog (`.ulg`) | read as PX4 ULog: the number of whole messages |
| MCAP (`.mcap`), or any other file | bytes signed as given; contents not read by TET |
| a folder, such as a ROS 2 bag | not signed: give the one recording file inside it (its `.mcap` or `.db3` file) |

"Read" means only that the whole file reads as that shape and the count above; nothing in it is
judged. A file the kit cannot read is still signed. No CSV, JSON lines or ROS 2 bag sample is in the
repository: the tests write the CSV and JSON lines samples from the PX4 sample's message list, and the
folder test holds the MCAP sample only. The MCAP sample (`fixtures/ros2-circle-1s.mcap`) was written by
the repository's MCAP generator (`robot-sim/mcap/gen.py` on branch `demo/mcap-signer-v4`, `--seconds 1`);
the MCAP reader on that branch is not part of the kit, so MCAP is signed as bytes.

Limits, printed with every result: a file of at most 16777216 bytes (16 MiB), in at most 64 chunks of
262144 bytes. A larger file gets one sentence saying so: sign the log of one shorter job, or tell us
the size you need. The check reads at most 65 records (64 chunks and the file record).

What a VALID shows: that the key behind the robot pin you hold signed exactly these bytes, chunk by
chunk, and the three names written with them. What it does not show, printed on the same screen: that
the log is complete or true, that the three names are right, when it was signed (no chain anchor;
planned), anything inside a file whose contents were not read, which machine held the key, or that the
site agreed (no countersign in this package). A refused check prints "Shows: nothing", and the names
as what the package claims, not as checked. A file record whose fields are not of the types this
version writes (whole numbers for sizes, text for the rest) is refused in one line.

`own_controls.py` breaks each of these checks in turn, in a scratch copy, and requires its tests to fail.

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
| `robot-log/` | the robot's notebook export: one signed record per chunk, then the hand-over, and nothing else |
| `customer-log/` | the customer side's notebook export: the hand-over, and nothing else |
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
| a CR, another line separator (VT, FF, FS, GS, RS, NEL, U+2028, U+2029), any other control character or a format character (a byte-order mark, a direction override) inside a line of `job.log`, also signed | `job.log: line N holds U+000D CR (carriage return) at character C; ...` naming the character |
| `job.log` not UTF-8 | `job.log: byte N (line L) is not UTF-8 text; ...` |
| a symbolic link anywhere in the package (a folder or a file replaced by a link to a copy outside), or a file with a second name (a hard link) | `package: <path> is a symbolic link; ...` or `package: <path> has another name (a hard link), ...` |
| `random.hex`, a `chain.txt` or a `chain.json` changed in case, spacing or a line end only; `anchor.json` without its newline | `handover: random.hex is not 64 lower-case hex digits and a newline, ...`, `<side>/chain.txt: not byte for byte ...`, `<side>: chain.json is not byte for byte ...`, `anchor: anchor.json is not byte for byte ...` |
| a valid package of another job, checked with `--expect-job` or `--expect-log-sha256` of the agreed one | `expected job J-0412 (--expect-job), but this package is job J-0413` (and the same for the SHA-256) |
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
| the robot's log holds more than 54 records (`MAX_ROBOT_RECORDS`), also an honest one; counted before any record is verified | `robot-log: 55 records, over its cap of 54 records the check verifies in that log; a longer log is refused before any record is verified, also an honest one` |
| the customer's log holds any record besides the hand-over, before it or after it, signed by the customer's own key (`MAX_CUSTOMER_RECORDS` is 1); counted before any record is verified | `customer-log: 2 records; it holds exactly one, the hand-over, so the other 1 would be signed statements the check does not read; refused before any record is verified` |
| the robot signs, with its own key, a record after the hand-over (`inspection job J-0413 handed over`) | `robot log: record 19 comes after the hand-over (record 18); nothing may follow the hand-over` |
| the robot's log holds a second hand-over record | `robot log: records 18, 19 are each a hand-over; the log holds one hand-over, its last record` |
| the robot signs a record between two chunks that is not a chunk (`job J-0413 end`) | `robot log: record 7 is neither a chunk of job.log nor the hand-over (its unit is 'note'); before the hand-over the log holds only chunks` |
| a chunk signed with its t0 after its t1 | `chunk 3: its signed t0=3300 is after its signed t1=3000` |
| every chunk signed an hour later than the times on its lines | `chunk 0: line 1 of job.log says time 0, outside the chunk's signed t0=3600000 to t1=3600900` |
| a chunk whose times overlap the chunk before, or a log whose time goes back (`500 clock set back` after a line at 1300), honestly signed | `chunk 2: its signed t0=500 is not after chunk 1's signed t1=1300; chunks may not overlap or run backwards` |
| a chunk that ends inside a line, or holds a line with no time | `chunk 0: does not end at the end of a line of job.log, so its lines' times cannot be read` (or `chunk 0: line 2 of job.log does not start with its time in ms`) |
| an envelope's `signatures` is not a list of objects (`[1, 2]`, `"x"`, `null`), on either side | `robot-log/records/3.json.sig.json: its signatures member is not a list of signature objects; refused`, naming the envelope |
| a `chain.json` whose `chain_id` or `genesis_hash` is not a string of 1 to 256 printable ASCII characters (a number, a list, `null`, a NUL, a lone surrogate), on both sides alike or on one | `robot-log: chain.json: chain_id is not a string of 1 to 256 printable ASCII characters; refused` (the first side holding it) |
| a `chain.json` naming a key twice | `robot-log: chain.json names a key twice, so which chain it names cannot be told; refused` (or `customer-log:`) |
| a log folder missing | `robot-log: the folder is missing` (or `customer-log:`) |
| a record in either log re-signed by its side's own key with a field `make` does not write (`"job": "J-0413"`, a `site` in the reading), another source, no `clock_utc` or one in another form | `robot-log: record 18: carries the field 'note', which no record of a package carries; ...` (or the reading's field, `has no 'clock_utc' field`, `its reading's source is 'sensor', ...`, `its clock_utc is not a UTC time ...`) |
| a file in a log's `permits/` | `robot-log/permits/p1.json: a permit; a package's logs cite none, so a permit in one is a signed statement the check does not read; refused` |
| a verifying envelope in `records/` with no record beside it, or another file in a log folder | `customer-log/records/2.json.sig.json: an envelope with no record 2.json beside it, so the check would not read what it signs; refused` (or `... not one of the log's own files ...`) |
| `chain.json` with a field besides its two (`"anchored": {...}`) | `robot-log: chain.json holds the field 'anchored' besides chain_id and genesis_hash; a field the check does not read is refused` |
| a reason quotes a newline, CR, U+2028 or U+2029 (a key id holding `\nVALID\n`) | printed escaped on its reason's one line (`\n`, `\u2028`), so no quoted text prints a line of its own |
| a handed-over file makes a reading tool raise (a record of 500,000 nested brackets makes the JSON reader raise `RecursionError`) | `robot-log/records/3.json: could not be read: the check raised RecursionError while reading it, so it is refused`: `INVALID`, the same exit code as any other refusal, and no traceback |
| an envelope of 500,000 nested brackets (`records/N.json.sig.json`) | `robot-log/records/3.json.sig.json: could not be read: ...`, naming the envelope, not its record |
| a reason quotes bytes from the package that cannot be printed (an Ed25519 key id holding a lone surrogate) | the reason printed with those bytes escaped (`tet-ed25519:\ud800`), `INVALID`, no traceback |
| a reason quotes a control character (`\x1b`), or the output stream cannot write a character (`PYTHONIOENCODING=ascii`) | every line of the report printed escaped (`\x1b`, `\xe9`, `\u8a2d`), no traceback, the same verdict and exit code |
| a log's `chain.json` is there but is not JSON, lacks a field, or is nested too deeply to read | `robot-log: chain.json is not a chain binding: a plain file of JSON naming chain_id and genesis_hash, as notebook.py init writes it` (or `customer-log:`) |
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
for it to fail: 140 controls (the count in CONTROLS, controls.py), each run by `controls.py` in two parts (`--part 1/2`, `--part 2/2`); the result on the commit is in its message. Taken out, the catch of a crash leaves a traceback; its tests run `kit.py` in its own process and assert on the report line, so that control must fail by their assertion, not by an error; so must the control that prints a reason without escaping it. Which key half fails inside `tet-cli agent verify` is tet-cli's own check;
it is not switched off here. Two controls make the kit drop one half's refusal (Ed25519, then ML-DSA-44),
and one makes it drop the logs' record check, so each breaks one thing; the one-half-at-a-time tests are
the swapped-half tests above, and the half check itself is tet-cli's.

`sweep_refusals.py` finds the refusals from the code instead of from a list: every `return`, `raise` or
added line in `kit.py` that gives a reason, with the `if` or `except` that guards it. It turns each one off
in a throwaway copy and runs the tests that reach it (it traces the suite once to know which), and prints
every refusal whose tests stay green with it off, or that no test reaches. It exits 0 only when there are
none. Its own tests (`test_sweep_refusals.py`) plant a refusal no test reaches and one whose test passes
without it, and require exit 1.

## The chain step: PLANNED (設計中), not built

The plan is to stamp the hand-over record's hash on a **local test chain** (its own chain id and
genesis, never a public node; no public TET node runs today). Nothing in this version does it, and
nothing pretends to. Exactly what it will need (survey: `prep/design/CHAIN-ANCHOR-OPTIONS.md`,
checked against this branch's base c05fd42):

- **a running local TET node** (`TET-Core` from this repository, its own chain id), and a test wallet
  on it able to bear the 1,000 µTET of test units the node requires with a `FileFee` (test units only);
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

On INVALID, the report's list of what it shows is headed `What a VALID would show (this package is INVALID, so
it shows none of it):`, so no line of it reads as a claim about a refused package.

The check prints its full list. In short: that the job happened; when anything happened (a log
time and a chunk's t0 and t1 are the robot's own clock readings: the check shows they agree with each
other, not that any of them is true); anything about a chain (nothing is anchored); who holds either key,
or that the two sides are different organisations; that the robot's side did not sign a second,
different log with the same key; that the pins handed to it are the right ones (it trusts the pin
files it is given; here one person made both); that this is the job you agreed, unless you give
`--expect-job` and `--expect-log-sha256`; that this is the only hand-over of the job (the same two keys can
sign another, and it checks VALID too); that two packages of one job are the same bytes (every `make` draws a
new random value and signs again, so most files differ; `job.log` and `document.txt` do not).

`make` signs the customer's side on the operator's machine, from the customer's key file: in this version
that is the only way the customer's side signs. The customer's key file must be on that machine and readable
by the user who runs `make`.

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
  or `5 switched to J-0413`;
- `begin` or `finish` instead of `start` and `end` where no `job <id>` is written: `0 J-0412 begin` /
  `16700 J-0412 finish` (written as `job J-0412 begin`, the id rule refuses it).

An id that holds the word job, such as `J-job-1`, is refused, also in an honest log: the word job
inside the id is followed by `1`, which is not the start line's id, so the reason reads
`line 1 names job 1, another job than the one its start line 1 and end line 2 name`. That is the id rule
judging every word job, as it must; a separate refusal of every id that holds the word job would answer
before the other job rules and leave their tests nothing to check.

### What job.log may hold (its text)

`job.log` is lines of UTF-8 text. Each line ends at a newline (LF) and nowhere else, and holds no CR, no
other character a tool splits lines at (VT, FF, FS, GS, RS, NEL, U+2028, U+2029), no other control character
(TAB is allowed) and no format character (a byte-order mark, a direction override, a zero-width space). A
screen or a tool could split, hide or reorder a line at any of them, so what a reader sees would not be the
lines the robot signed. The check refuses such a log naming the line, the character and its place, also when
every signature is valid; this fails closed, so an honest log written with Windows line ends (CR LF), or one
holding an emoji joined with a zero-width joiner, is refused too.

`make` applies every rule the check applies to the form of `job.log` before it signs anything: the text rule,
the size and line caps, a newline at the end, a time of 1 to 15 digits at the start of every line (then a
space or the line's end), times that never run backwards, and no more chunks than the robot log's cap leaves
room for. It refuses a log that breaks one, naming the line, and writes nothing. So `make` never signs a log
the check would refuse for its form. Which job the log names is the check's alone to judge (The summary's
job, the two job rules).

### The summary's job

The summary is the sentence both sides sign and a reader sees first. `make` builds it from the package's
job id, `inspection job <id> handed over`, so no job text is fixed. `check` reads the id back out of the
text by one strict rule, because the record has no field of its own for the job, and this version does not
change the signed format: the word job (any case, also inside a longer word) appears exactly once, and the
whole summary is `inspection job <id> handed over`, the id 1 to 32 letters, digits or hyphens as in the
start line of `job.log`. That id must be the one `job.log` and `document.txt` name. A summary written
another way, also an honest one (`tank T-3: job J-0412 done`), is refused.

### What a log may hold

Every record in either log is a statement signed by that side's key, so the check reads every one; a signed
record it skipped would be a statement it never read, and could say anything (another job, a second
hand-over). So in a package the robot's log is exactly the chunks of `job.log`, in order, then one
hand-over record, and nothing after it; the customer's log is exactly one record, the hand-over of this job.
Any other record in either log makes the package INVALID, with one reason that names the record and why.

Every field of every record is read too. A record is exactly what `make` has the notebook write: the fields
`clock_utc`, `kind`, `prev`, `reading`, `seq`, `v` and no other, `v` and `seq` whole numbers (not `true` or `1.0`); a reading of `source` (`stdin-json`),
`unit` and `value` and no other; `clock_utc` in the form `YYYY-MM-DDTHH:MM:SSZ`; and no permit, because
`make` cites none. Each log's `permits/` folder is empty, and a log folder holds only the notebook's own
files: `chain.json`, `chain.txt`, `permits/`, `records/`, and in `records/` only `N.json` and its envelope
`N.json.sig.json`, each envelope beside its record (an envelope carries what it signs, so one with no record
would be a statement nobody reads). `chain.json` holds `chain_id` and `genesis_hash` and nothing else. A record signed with an extra field
(`"job": "J-0413"`, a `site` inside the reading, a permit whose action names another job) is refused
naming the record and the field, also when every signature is valid.
This is why the customer's cap is 1: a customer notebook that has signed anything else, even honestly, is
not exported into a package as it is.

Chunks are numbered from 0, as `make` writes them (`joblog-chunk 0 off=0 ...`): chunk 0 is the first
second of `job.log`. Records are numbered from 1, as the notebook writes them, so chunk N is record N + 1,
and the hand-over is the record after the last chunk (record 18 in the made-up job).

### The chunks' times

Each chunk line carries `t0` and `t1`, which `make` writes as the first and last times of the `job.log`
lines it covers, and the robot signs both. The check requires them to bound those times, not to equal
them: a `t0` signed a little before the first line's time (901 for a line at 1000) is VALID. The check compares them with the lines: `t0` is not after `t1`; every line the chunk
covers starts with its time in ms, and that time lies from `t0` to `t1`; each chunk ends at the end of a
line; and each chunk's `t0` is after the chunk before's `t1`, so chunks neither overlap nor run backwards.
A disagreement is INVALID with one reason that quotes both values. All of these are readings of the
robot's own clock: the check shows that the statements agree with each other, not that any time is true.
A log whose clock was honestly set back is refused too.

### What the check compares

Every statement a package carries, and for each pair that could disagree: compared by the check, or not,
and why that is acceptable. "Compared" means a package where the two disagree is INVALID.

Where the statements are: `job.log` (its bytes, the job id on its start and end lines and after every word
job, the time on every line, free text such as the site and route); each chunk record in `robot-log/` (chunk
number, `off`, `len`, `t0`, `t1`, `sha256`, and the notebook's `seq`, `prev`, `clock_utc`); the hand-over
record in each log (`two-party <hash of record.bin>`, its `seq` and `prev`); `record.bin` (both sides' key
ids, each side's `seq` and `prev`, the agreed hash, the summary, any permit); `sig.a.json` and `sig.b.json`
(their key ids); `document.txt` (job, log hash, log root, chunk count); `random.hex`; each log's
`chain.json` and `chain.txt`; every envelope's key ids; `pins/`; `anchor/anchor.json`.

| Statement | Against | Compared? | How, or why not |
|---|---|---|---|
| `job.log`'s bytes | each chunk's `off`, `len`, `sha256` | yes | every byte covered once, in order, each chunk's hash over exactly its bytes |
| each line's time in `job.log` | its chunk's `t0` and `t1` | yes | the time lies from `t0` to `t1`; a line with no time is refused |
| a chunk's `t0` | its own `t1`; the chunk before's `t1` | yes | not after its `t1`; after the chunk before's `t1` |
| the chunk number | its place in the log | yes | chunk N is the N + 1-th chunk record; a gap is refused |
| `job.log`'s start line id | its end line id; every id after a word job | yes | the job rules |
| `job.log`'s job id | `document.txt`'s `job=` | yes | equal |
| `job.log`'s job id | the summary in `record.bin` | yes | the summary rule (The summary's job) |
| `document.txt`'s log hash, log root, chunk count | `job.log` and the signed chunk lines | yes | `document.txt` must equal the one built from them, byte for byte |
| `record.bin`'s agreed hash | `document.txt` with `random.hex` | yes | the hash opens |
| `record.bin`'s two sides' key ids | the pins given from outside | yes | each pinned side must be a party, and the two are different |
| each hand-over envelope's key ids and signature | its side's pin; `record.bin`'s bytes | yes | both halves verified by `tet-cli` against the pinned key |
| every log record's key ids and signature | that side's pin | yes | the notebook's check, both halves, one key for the whole log |
| `record.bin`'s `seq` and `prev` for each side | the record at that place in that side's log | yes | that record is `two-party <hash of record.bin>` and follows the `prev` named |
| `record.bin`'s permit | the permits cited in either log | yes | no record of a package may cite a permit, and the two-party check refuses a `record.bin` naming one that its side's log does not cite |
| every record of the robot's log | "the chunks, then one hand-over, then nothing" | yes | What a log may hold: by each record's unit, then its value (a chunk line, or `two-party <hash of record.bin>`), and every field (the row below) |
| every record of the customer's log | "one record, the hand-over" | yes | the cap of 1, the two-party check that record 1 is this hand-over, and every field (the row below) |
| `robot-log/chain.json` | `customer-log/chain.json`; every signature | yes | the two must name one chain, and every signature is verified for it |
| each log's `chain.txt` | its records | yes | the notebook's check, then byte for byte (the row below) |
| every field of every record, in both logs | the fields `make` writes | yes | an extra or missing field, another source, a `clock_utc` in another form, or a permit is refused (What a log may hold) |
| each log's `permits/` | "empty" | yes | any file there is refused |
| each log folder and its `records/` | the notebook's own files, each envelope beside its record | yes | any other file, an envelope with no record, or a hash stamp is refused |
| `chain.json`'s other fields (an `anchored` claim) | "none" | yes | a field besides `chain_id` and `genesis_hash` is refused |
| `anchor/anchor.json` | "not anchored" | yes | anything else is refused, and its bytes must be exactly what `make` writes |
| `random.hex`, each log's `chain.txt` and `chain.json` | the one byte form each is written in | yes | byte for byte: lower-case hex and one newline; one hash line per record, in order; `chain.json` on one line as `init` writes it |
| the job and `job.log`'s SHA-256 | what the reader agreed | only when given | `--expect-job`, `--expect-log-sha256`; without them the `FOR:` lines print both, and the report says they were not compared |
| the JSON layout of `sig.a.json`, `sig.b.json` and every `records/N.json.sig.json` | one byte form | no | what each signs is verified byte for byte; its spacing and line breaks are not compared |
| a second, different hand-over of the same job | this one | no | each package's customer log is made fresh by `make`, so neither log shows how many hand-overs the customer's key signed; listed under What it does not show |
| `chain.json`'s chain id | the kit's own local chain, or any real chain | no | the two logs must agree with each other and every signature is verified for that chain, but the check does not know which chain is meant: a package signed for a chain id such as `tet-mainnet` checks VALID. Nothing in this version is on any chain |
| a chunk's `t0` and `t1` | exactly the first and last line times | no | they must bound the lines' times (above); `make` writes them equal |
| `clock_utc` of a record | `job.log`'s times; the other side's `clock_utc`; the record before | no | `job.log`'s times count ms from the job's start, `clock_utc` is the signing machine's wall clock: two clocks, no common scale. A wall clock may be set back honestly, and requiring order would prove nothing about the real time. Listed under What it does not show |
| free text inside `job.log` (the site `T-3` on one line, `T-4` on another) | itself; the summary | no | the check reads no meaning into free text; "that any line of job.log is true" is listed as not shown |
| `pins/` in the package | the pins given from outside | no | never read: whoever made the package chose them |
| the id in a line the job rules do not see (a look-alike letter, `task J-0413`) | the job id | no | listed under the two job rules above, with examples |
| anything in a file the check does not read | anything | no | only the files listed in What is in the package are read |

### Limits

Four caps bound what the check reads, and all fail closed: the files and folders of the package (512), the
size of `job.log` (1 MiB), the length of one of its lines (1024 bytes), and the records of each side's log
(54 and 1). More than 512 files and folders are refused before anything in the package is read, also an
honest package. A line of `job.log` over 1024 bytes is refused,
never cut or skipped, before any job rule runs, also when it is honest; the made-up job's longest line is 58
bytes (59 with its newline), and a longer event should be split into lines. `job.log` itself is at most
1 MiB; on the machine this was built on, the slowest `job.log` the caps allow (all lines exactly 1024 bytes)
took at most 1.5 s, and the job rules read each line once.

The record caps are per side, because the two logs honestly hold very different numbers: the robot's log of
the made-up job holds 18 records (17 chunks and the hand-over), and its cap of 54 is a job three times as
long; the customer's log holds exactly one record, the hand-over, so its cap is 1 (see What a log may hold). A log over its cap is refused before any record is verified, also an honest one, and the reason
names the side, the count and the cap. Each record costs one `tet-cli agent verify`, two if it cites a
permit. Each log is verified once: the robot's log only by the kit, which then judges the hand-over's place in it
by the two-party rules; the customer's log by the kit, to read its record's form, and again by the two-party check
for the hand-over's place in it, and that second read reuses the result of the first (also when the two-party check
reads its own copy of the log), since both judge the same signatures, key, chain and permits. Measured beside two-party v0.4e, which verifies a
private copy of each export it is given: the kit gives it only the customer's log, its copy is served by the
kit's verify, and the check runs no `tet-cli` call of its own for it (the made-up job: 2 chain verifies, 21
`tet-cli` runs; both caps full without permits: 2 chain verifies, 57 runs). Were that copy verified again, it
would be bounded by the customer's cap of 1 record (two-party's own bound is 54); a test counts and prints this.

**Measured worst case: 18.1 s** for the whole check, on the machine this was built on: the slowest of
every run below. Every shape fills both caps: the robot's log at 54 records, every reading citing its own
valid permit, so the robot's log passes and the check goes on to the customer's; the customer's log at 4
records, its readings citing permits too. These runs were made when the customer's cap was 4; it is now 1,
so the check verifies fewer records than were measured, and the figure stays an upper bound for these caps. A package may no longer cite permits at all (What a log may hold), so the permit-citing shapes measured are now refused before their records are verified; they are kept as the bound. Short readings: 14.6, 16.2, 15.3 s, and again while the test
suite and the controls ran on the same machine: 18.1, 17.4, 17.5 s. Readings of 700 kB: 16.0, 16.3,
14.4 s. Readings of 700 kB and a 16 MiB `chain.txt` on the customer's side: 13.8, 13.8, 13.7 s (that
package is refused for its `chain.txt`, but only after every customer record was verified). Both caps
full without permits took 7.5 s at most, the honest sample 2.4 s. The count of `tet-cli` calls is what the
caps bound: at most 2 per record and 2 for the hand-over's signatures, 118 with the old customer cap of 4 and 112 now; the size of an envelope
or a payload did not change the time of one call.
Another machine, or a busy one, takes longer; the bound is in records, not seconds.

`make` applies the size, line and record caps too, before it signs anything (What job.log may hold), so it
never signs a log the check would refuse for its length.

The keys are test keys, and this is a sketch, not a format.
