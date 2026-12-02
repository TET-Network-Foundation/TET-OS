Simulation, design sketch: not a format

# One record two parties both sign, kept in both notebooks

Local only, throwaway. No machine, organisation or deal took part; nothing is sent anywhere. Test keys
on a made-up chain. The design it sketches is under outside review and may change completely.

Two machine notebooks (`tools/machine-notebook/notebook.py`), each with its own key, agree on a thing
named by a SHA-256 and a short summary. Both sign the same bytes with `tet-cli agent sign` (Ed25519 and
ML-DSA-44). Each appends the record to its own notebook at the record number written into those bytes,
after the record those bytes name, or refuses. A third party with the bytes, both signatures, both pins
and the exports checks it with no key.

The pre-image is netstrings in a fixed order: the tag `tet-demo/two-party-record/v0.1`, each party's two
key ids, the record number it will write at and the hash of its record before that, the agreed hash, a
summary (printable ASCII, U+0020 to U+007E, single spaces, none leading or trailing, at most 200
bytes; refused otherwise, never changed), and an optional one-time permit (which party holds it, its id). No time, place or name.

Changes in v0.1:

- the two parties must name two different ML-DSA-44 keys, as they already had to name two different
  Ed25519 keys; otherwise one party could reuse the other's ML-DSA-44 half as its own;
- the agreed hash is `agreed_of(document, random value)`: SHA-256 over netstrings of the tag
  `tet-demo/two-party-agreed/v0.1`, a fresh 32-byte random value and the document. The value stays beside
  the document, never in the record;
- a side signs only a record that names the counterparty it pinned and the agreed hash it computed;
- the check prints two verdict lines, `SIGNATURES:` and `LOGS:`. A log conflict is not a bad signature,
  and the line says the cause is not shown.

Changes in v0.2 (the record bytes are the same as in v0.1; only the signer's side changed):

- `sign()` reserves the record number it signs at, for that one record, in the notebook folder. Until the
  record is appended or `abort()` writes an abort entry there, `sign()` and `append()` refuse any other
  record at that number. On v0.1 an honest side that signed two deals at one number was shown as the side
  with a conflict; a test runs that case on v0.1's code and the refusal on v0.2's. The reservation binds
  this sketch's own calls, not the key: see "Does not show";
- `sign()` takes the summary and the permit (none, or which side holds it and its id) this side was given,
  and refuses a record that names another, so a counterparty cannot make it spend its own one-time permit;
- `append()` checks after writing that the entry landed at the number the record names. Another write in
  between is found and refused, not prevented.

Changes in v0.3 (the record bytes and every signature are the same as in v0.2; only the checker changed):

- every file handed to the check is read through one function, `read_input()`. It looks at the file
  first (lstat), so a symlink, FIFO, device, socket or folder is refused by name and never opened; then it
  holds the file to a stated size, strict UTF-8 and JSON (no key twice, no NaN, nesting at most 16 deep)
  and the exact types its kind needs (`true` is not `1`, `2.0` is not `2`). Whatever the input, the check
  ends with a problem line naming the file, never a traceback, and never prints a path of the checking
  machine. Every printed line goes through one escape: a character outside printable ASCII is written as
  `\xNN`, `\uNNNN` or `\UNNNNNNNN`;
- an export is read whole, within the bounds below, into a private copy, and only that copy is walked;
- an export is checked under the chain the record is checked under; an export whose `chain.json` names
  another chain is a log conflict;
- an export entry may cite a permit only if the record names that party's permit;
- the summary rule is printable ASCII (it was NFC, no control or format characters, no other spaces).
  The old rule asked the checker's Unicode tables, so the same signed bytes got exit 0 on one Python and
  exit 1 on another (Unicode 16 moved a combining mark; Unicode 14 made a code point a format character).
  Printable ASCII is the one repertoire whose every property is the same in every Unicode version and
  every language a checker may be written in. A summary outside it is refused, and the refusal names
  the first byte that is not allowed and its offset; the agreed document, named by its hash, can be in
  any language. Printable ASCII only is a stated limit of v0.3: a summary in any other script cannot be
  signed (see "Open questions");
- `check` prints two lines before the verdict: `FROM`, where the pins and the chain came from, and
  `CHAIN`, the chain everything is checked under. `--pin-1`, `--pin-2` and `--chain` take them from
  files kept outside the folder. A file given that is in the folder, or reached through it (a symlink
  the folder holds, a hard link into it), is refused by the place test the job record check uses, and
  `FROM` then says it came from the folder. Both tools call that one test (`twoparty.given_inside`), so
  they give the same answer; a file with a second name, or a folder past the test's bound of 512
  names, is refused by both with the same sentence, and `FROM` says where it came from cannot be told;
- the verdict says what was done. `LOGS: not checked` only when the logs were not walked; after a bad
  signature the exports are still walked and the line says `LOGS: not judged, the signatures are not
  valid; ...`. Bytes that are not a v0 record print `RECORD: not a v0 record`, and `SIGNATURES:` then
  says what the two envelopes are over those bytes;
- an `export-1` or `export-2` that is a file, not a folder, is a log conflict, not a missing export;
- a genesis hash was read in one form only, 64 lowercase hex digits without `0x`; any other form was
  refused. v0.4 changes this (below): a record made on a chain written as tet-core writes it, `0x` in
  front, could not be checked at all under the v0.3 rule;
- a JSON integer may have up to 4300 digits, the bound at which Python 3.11 and later (and so
  `notebook.py verify` there) already refuse to read one; a longer one is refused on every Python.

Changes in v0.4 (the record bytes are the same; the chain form and a new job record with a countersign
page):

- **One form for a genesis hash inside the check: 64 lowercase hex digits, no `0x`.** Where the value
  comes in (the folder's `chain.json`, `--chain`, each export's `chain.json`, a notebook's `chain.json`
  read by `make`, `sign` and `append`), one leading `0x` is taken off, once. Anything else (`0X`, `0x`
  twice, capital letters, another length, a character that is not hex) is refused, and the problem line
  names the field and the form. Nothing is changed later. So `0x<hex>` and `<hex>` name one chain.
- tet-cli is always given the genesis hash as `0x` + the 64 digits, the string tet-core derives
  (`genesis_hash_for`) and binds into every signed pre-image. The `CHAIN:` line prints it that way, as
  `GET /chain` does.
- `make`, `sign` and `append` refuse a notebook whose `chain.json` does not write the hash `0x` + 64
  lowercase hex: `notebook.py` signs with that file as written, so such a notebook's entries would be
  bound to a string tet-core does not derive. Initialise a notebook with the hash as `GET /chain` gives it.
  Folders made by v0.3 from a hash without `0x` are signed for that other string and now read invalid.
- `countersign/`: a job record one operator signs and the site's contact countersigns in a browser,
  offline, with no account. See `countersign/README.md`.

Changes in v0.4d:

- `countersign/jobrecord.py make` reads the operator notebook's `chain.json` at the one entry, so a
  genesis hash with or without one leading `0x` is taken, and any other form is refused by name. It signs
  the record itself with tet-cli under `0x` + the 64 digits, not through `notebook.py`, so a notebook
  written without `0x` gives a record that checks valid. `make`, `sign` and `append` above still refuse
  such a notebook, because there `notebook.py` signs the notebook's own entries with the file as written.

## Run the tests

```sh
RISC0_SKIP_BUILD=1 cargo build -p tet-cli --release
TET_CLI=$PWD/target/release/tet-cli python3 -m unittest prep/demos/two-party-v0/test_twoparty.py
TET_CLI=$PWD/target/release/tet-cli python3 prep/demos/two-party-v0/controls.py
```

`test_twoparty.py`: 54 tests through the real notebook.py and tet-cli. Each refusal test asserts the
exact list of problems. `controls.py`: 35 controls; each removes one check in a scratch copy, and every
test it lists must then fail on its own.
`Reservation.test_on_v01_two_deals_at_one_position_frame_the_honest_side` runs the two-deals case on v0.1's
code, loaded from commit 1d3186a0. A clone of the public repository does not hold that commit, so there this one test is skipped and prints why, and 53 run.

## Sample records for an exchange

A set of sample records that someone else can check with one command, and the expected result for each.

```sh
RISC0_SKIP_BUILD=1 cargo build -p tet-cli --release
export TET_CLI=$PWD/target/release/tet-cli
python3 prep/demos/two-party-v0/samples.py make samples-out        # writes a new folder
python3 prep/demos/two-party-v0/samples.py check samples-out/honest-1
python3 prep/demos/two-party-v0/samples.py check-all samples-out
```

`make` writes nine folders: `honest-1`, `honest-2-permit` (it cites a one-time permit) and `honest-3`, and
six broken ones, each changed in one way: `broken-a-ed25519-half` and `broken-b-ml-dsa-half` (one side's
half of that kind replaced by the same key's valid half over another record, one kind at a time),
`broken-c-summary-changed` (after both signed), `broken-d-permit-used-twice` (a second record citing a
permit the side's export already shows used), `broken-e-number-skipped` (the record names a number past
the next one in that side's export) and `broken-f-one-key-both-parties`.

A folder holds the record's bytes (`record.bin`), both signatures (`sig-a.json`, `sig-b.json`), both
pins (`pin-1.txt`, `pin-2.txt`), the chain the signatures are bound to (`chain.json`), each side's
notebook export (`export-1/`, `export-2/`; `broken-c-summary-changed` has none, so that its result is
the signatures alone) and `WHAT.txt`: one line on what was done to it, then the exact lines `check` must
print from its `SIGNATURES:` line to "Shows:". No folder holds a private key.

`check` prints a `FROM` line and a `CHAIN` line, then what `twoparty.check()` finds, through
`twoparty.report()`, and exits 0 only when there is no problem (1 when there is one; 2 when it could not
run: without tet-cli, or when tet-cli gives no answer the check can read, such as
being killed, crashing, or exiting without its OK or FAIL line; then no verdict is printed). `check-all` prints one line per folder (name, expected verdict
lines, the verdict lines got, MATCH or DIFFERS) and exits 1 on any DIFFERS. It compares the lines from
`SIGNATURES:` to "Shows:" with lines 2 on of `WHAT.txt`. It opens only folders directly in the set,
never a symlink, and reads `WHAT.txt` through `read_input()` like every other file.

### Pins from outside

Taken from the folder, the pins and the chain id are the folder's own word: whoever made the folder
chose them, and the first line says so (`FROM: the pins and the chain id came from this folder, so the
folder vouches for itself`). A checker who holds the parties' pins and the chain from elsewhere gives
those:

```sh
python3 prep/demos/two-party-v0/samples.py check samples-out/honest-1 \
    --pin-1 /kept/elsewhere/pin-1.txt --pin-2 /kept/elsewhere/pin-2.txt --chain /kept/elsewhere/chain.json
```

A file given this way must not be in the folder checked (by its resolved path, or as a link to one of
the folder's files); then `FROM` names which came from outside. The pin given as `--pin-1` takes the
place of `pin-1.txt`, and so on.

The keys, hashes and permit ids are new in every run. Which side is `a` is not: the side whose
Ed25519 key id sorts lower is `a`, and `make` always puts that side at `pin-1.txt` and `export-1/` and
makes it the side changed in broken samples a, b, d and e, so `broken-d-permit-used-twice` and
`broken-e-number-skipped` name `a` in every run. The folder names, the first line of each `WHAT.txt`
and the two verdict lines are the same in every run; the lines after them carry the record numbers,
permit ids and byte counts of that run.

**The time in a sample is not real.** The record itself (`record.bin`) carries no time. The notebook
entries in `export-1/` and `export-2/` do: every `records/<n>.json` has a `clock_utc` field, which a
real notebook fills from its device clock. In a sample set it is always `1970-01-01T00:00:00Z`, the
Unix epoch, for every entry in every run: `make` runs the real `notebook.py` through `sample_clock.py`,
which fixes its clock there, and writes the same value into the entries it writes by hand. No clock of
the machine that made the set is read for it. Every file and folder of the set also gets that time as
its modification time, so a copy of the set does not carry the time it was made either.

Samples (a) and (b) borrow one half from the same key's signature over another record, made with
tet-cli directly. Samples (d), (e) and (f) are made by a side acting outside this sketch's `sign()` and
`append()`, which would refuse them: (d) and (e) write their own notebook entry, (e) and (f) sign with
tet-cli directly. A side with its own key can always do that; the check is what finds it.

`check` also exits 0 when an export is missing and nothing else is wrong; the `LOGS:` line then says
which side gave no export.

### Bounds

Every loop the input drives has a bound, and a problem line names the bound when it is hit:

| what | bound |
|---|---|
| `record.bin` | 4096 bytes (the longest v0 record is under 1.2 kB) |
| `sig-a.json`, `sig-b.json`, every envelope in an export | 65536 bytes |
| `pin-1.txt`, `pin-2.txt` | 256 bytes |
| `chain.json` | 4096 bytes |
| `WHAT.txt` | 16384 bytes |
| one export entry or permit | 65536 bytes |
| JSON nesting, in any file | 16 levels |
| entries in one export | 54 (the operator kit's cap on a robot log) |
| entries citing a permit, in one export | 4 |
| permit files in one export | 4 |
| names in one export's `records/` folder | 178 |
| `chain.txt` | 65 bytes per entry, 3510 bytes (54 lines) |
| sample folders `check-all` reads | 16 |
| digits of one JSON integer | 4300 (a fraction or exponent is bounded by its file's size) |

The check runs tet-cli once per signature: two for the record, then, for each export, one per entry and
one per permit citation. At the bounds that is 2 + 2 x (54 + 4) = 118 runs, and that count is the bound
the tests hold the check to: they count the tet-cli runs, which do not change with the load of the
machine, and do not time it. The time is measured, not asserted. `bounds.py` builds that worst case (two
exports of 54 entries, 4 of them citing a permit) and prints the time one check took, the load average
and the number of tet-cli runs. The aim was one check in under 30 s on a quiet machine; at the bound of
54 entries it is not met yet: on the Mac this was written on, with other jobs running (load average
about 7), bounds.py's 118 runs took 34.7 s. It was not measured with nothing else running. The figures
before the bound was raised, at 20 entries and 50 runs: 23.8 s at a load average of 13 to 16, 60 s near
50; one tet-cli run took 0.5 to 0.6 s then and 0.18 s when the Mac was quieter. `check-all` runs one
check per folder, so its bound is 16 times that of one check (1888 tet-cli runs). `check-all` over the
nine samples took 63 s to 105 s here at load averages of 30 to 50, measured at the old bound.

## Check it without this tool

What an independent checker needs to reach the same verdict lines, from the files alone.

1. **tet-cli and the chain.** `tet-cli agent verify --sig <envelope> --payload <file>` needs the chain
   in its environment: `TET_CHAIN_ID` set to `chain_id` and `TET_GENESIS_HASH` to `genesis_hash` from
   `chain.json` (an object with exactly those two string keys: `chain_id` 1 to 128 printable ASCII
   characters without spaces; `genesis_hash` 64 lowercase hex digits, with or without one leading `0x`;
   any other form is refused, even where tet-cli would take it). Give tet-cli the genesis hash as
   `0x` followed by the 64 digits, whichever way `chain.json` writes it: that is the string tet-core binds
   into every signature. Without them it stops (exit 101), and under another chain it refuses every envelope.
   tet-cli checks each half against the public key the envelope carries, and that the key id it names
   is that key's; it prints `FAIL: <reason>` and exits non-zero when it refuses. It does not need the
   network for `verify`.
2. **Pins.** A pin file is two lines, each ending in LF (the last LF may be left out):
   `tet-ed25519:<64 lowercase hex>` and `tet-mldsa44:<64 lowercase hex>`. Nothing else, no CR.
3. **The record.** `record.bin` is netstrings, `<decimal length>:<bytes>,`, no leading zero in a length:
   the tag `tet-demo/two-party-record/v0.1`, then `a.ed`, `a.ml`, `a.seq`, `a.prev`, `b.ed`, `b.ml`,
   `b.seq`, `b.prev`, `agreed`, `summary`, `permit.party`, `permit.id`, all UTF-8, nothing after. Key ids
   as in a pin; `seq` a decimal number from 1, no leading zero, at most 18 digits; `prev` and `agreed`
   64 lowercase hex; `a.ed` sorts before `b.ed` (byte order), and `a.ml` differs from `b.ml`; the
   summary as above; `permit.party` and `permit.id` both empty, or `a`/`b` and 32 lowercase hex. Bytes
   that break any of this are not a v0 record (`RECORD: not a v0 record`).
4. **Which side is which.** Party `a` is the one whose Ed25519 key id sorts lower; `sig-a.json` is its
   envelope. Each pin must be one party's two key ids, and the two pins two different parties.
5. **A signature is valid** when tet-cli accepts the envelope over the exact bytes of `record.bin`, its
   `payloadType` is `application/vnd.tet.demo-two-party-v0.1`, and the envelope's `signatures` list holds
   exactly one `tet-ed25519:` key id and exactly one `tet-mldsa44:` key id, equal to that party's pin.
6. **An export** (`export-1/` for the party of `pin-1.txt`, `export-2/` for `pin-2.txt`) holds
   `chain.json` (the same chain as the record's), `chain.txt` (one line per entry: the SHA-256 of the
   entry's bytes, 64 lowercase hex and LF), `records/<n>.json` and `records/<n>.json.sig.json` for
   n = 1, 2, ... (no gap, no leading zero), and `permits/<id>.json` with `permits/<id>.json.sig.json`.
   `records/<n>.hash.sig.json` (a stamp) may be there and is not read; a file named `.DS_Store` is
   ignored anywhere in an export; any other name is refused, at the top of the export as well.
   Every entry is walked, also those after the record's number, and `chain.txt` has exactly one line per
   entry.
   An entry is canonical JSON: keys sorted, no spaces, `,` and `:` as separators, only ASCII (others
   written `\uXXXX`), as Python's `json.dumps(obj, sort_keys=True, separators=(",", ":"),
   ensure_ascii=True)` writes it. A JSON integer has at most 4300 digits, no key is in an object twice,
   nesting is at most 16 levels. The fields checked: `v` the integer 1, `kind` `tet_machine_log_v1`,
   `seq` the integer n, `prev` the SHA-256 of entry n-1's bytes (64 zeros for entry 1), and `permit`, a
   string, when it cites one. notebook.py also writes `reading` and `clock_utc`; the check does not
   require them (except `reading` in the record's own entry, step 7), and other keys are allowed. Each entry's envelope is the party's own (both halves, its pin), with
   `payloadType` `application/vnd.tet.machine-log+json`, over the entry's exact bytes.
7. **The record in the log.** Entry `<party>.seq` exists, its `prev` is `<party>.prev`, and its
   `reading` is an object whose `value` is `two-party <SHA-256 of record.bin>` (lowercase hex) and whose
   `unit` is `two-party-v0.1`.
   If the record names this party's permit, the entry's `permit` is `permit.id`; otherwise the entry has
   no `permit`.
8. **A permit cited** is `permits/<id>.json`: canonical JSON with exactly the keys `kind`
   (`tet_machine_permit_v1`), `permit_id` (the same id), `action` (1 to 64 of `A-Z a-z 0-9 . _ -`) and
   `expires_seq` (an integer), signed
   by the same party (`payloadType` `application/vnd.tet.machine-permit+json`); the citing entry's `seq`
   is at most `expires_seq`, and no earlier entry of that export cites the same id.
9. **The verdict lines.** `SIGNATURES: valid` when 5 holds for both sides, `invalid` when it does not
   for one, `not checked` when `record.bin`, a pin or `chain.json` could not be read. `LOGS:` is
   `conflict at <letters> (cause not shown)` when 6 to 8 fail for an export given; `as promised` when
   both exports were given and hold; `as promised where an export was given; no export for <letters>`;
   `not judged, the signatures are not valid; ...` when the signatures are not valid (the rest says what
   the exports showed); `not checked: ...` when the logs were not walked, with the reason;
   `not checked at <letters>: the export's chain.json is not in the one form this check reads` when an
   export's genesis hash is written another way (nothing in that export was walked). A log
   conflict is shown even when a signature is also invalid. `SIGNATURES: not checked` also when the
   record does not name the two pins given. Letters are joined with `, `. A third line,
   `RECORD: not a v0 record`, comes when 3 fails. The indented lines after the verdict give the reasons
   in this tool's words; another checker may word them differently, and only the verdict lines are the
   result.

What the samples do not show: the content is made up, the keys are throwaway test keys on a made-up
chain, and the layout of a folder is a sketch, not a format.

`test_samples.py` makes one set and asserts each folder's exact problem list. `controls_samples.py`
makes each broken sample honest again, one at a time, and the test for it must then fail; it also makes
`check` print a wrong verdict and puts a device key into a sample, and the tests for those must fail.
Three more switch off a check inside `twoparty.py` (tet-cli's refusal, the export check, the two-keys
rule) and the tests of the samples that rest on it must fail. Four put the machine's clock back, one
way at a time (`notebook.py` run directly, `sample_clock.py` leaving the clock alone, the hand-written
entries reading the clock, the file times left as written), and the tests that the set carries only the
sample time and nothing of the machine that made it (no user name, home path, host name, temporary
folder, date after 1970, or number near the time it was made) must fail.

## Shows

- that both pinned keys signed exactly this record, each with both halves
- which two keys the record names, that they are the two pins given, and that the parties name two different keys of each kind
- with a party's export: that this export holds the record at the named number, after the named record
- with a cited permit and that party's export: that this export cites the permit once, from that record
- that both signatures and every entry of an export given are bound to the one chain the check names (its id and genesis hash)

## Does not show

- that what was agreed is true, or what the agreed document says (only its hash is here)
- that either side still holds the agreed document and its random value, or that anyone received them; without the value nobody can open the agreed hash in a dispute
- that the random value was fresh: nothing enforces it, and one document and value used for two deals link their records
- when anything happened: the record shows order inside each log, never a date
- who signed before the other, that either side received the other's signature, or that both logged it at about the same time
- which person or organisation holds a key, that a key was not copied, or that a person and not software decided to sign
- with one signature: only that one key signed; it is not a deal, and it does not show that the other side saw it
- without a party's export: that it kept its copy
- that a party keeps only one log: its key holder can copy the folder and write another record at the same number
- who caused two records at one number: there is no fair exchange, so a side that held back its signature can complete an old record later
- that a key signed only one record per number: the reservation binds this sketch's sign() and append(), not the key; a signature made with another tool, an ordinary notebook entry or a copied folder can still take the number
- that a log was not cut back or rewritten after the last position a counterparty holds; before it, only if the counterparty brings its record
- that anyone but the device allowed anything: the permit is signed by the same key that cites it, and its terms are not in the record
- that a permit was not used in another notebook: once is once per notebook
- privacy of the rest of the log: an export holds the whole log, and the same two key ids link every record of one pair
- that the summary looks like what it says: it is printable ASCII, so nothing in it is invisible, but it can still mislead
- that the summary holds no name: the tool cannot tell
- anything against a quantum forger for a checker whose pins came over a channel such a forger can fake
- with pins or a chain taken from the folder checked: that they are the parties' keys or the chain they meant; the folder vouches for itself
- anything about an export longer than the bounds of this check (entries, permit citations, permits, bytes): it is refused, not read
- that the format is final: this is a design sketch in review

The per-half signature check is tet-cli's. The tests break each half alone, with a valid half by the
same key over another record; the control for them can only remove the call to tet-cli.

## Open questions

- The summary rule. Printable ASCII is the v0.3 rule because it does not depend on any Unicode table.
  A summary in another script needs a rule that does not either: a fixed, written list of the code
  points that are refused, the same for every checker in every language. That waits for the outside
  reader's result.
