**DRAFT, not for hand-over. Gates: two-party record v0.4g (93d5493b) passed its gate; this folder uses it with three changes to `jobrecord.py` made in this folder (below), which have not been gated. The console v1f (ecb7309c) passed its gate. The operator kit v0n (af733c08) did not pass its gate (no-go); v0p is being built.**

# Product folder v0: the record beside the job

One folder a firm could be given. An operator signs the log of a finished job; the site's contact
countersigns the record in a browser, offline; either side checks it later. Test keys, a made-up job, no
chain. A firm starts with `START-HERE.md`.

It joins three parts of this repository. It changes one of them, `jobrecord.py` of the two-party record, in three
places: in `check`, a wrong `--pin-operator` and a folder that is not the record folder each end in one plain line
that says what to do (see the table below); in `make`, a computer without node gets
`make could not run: node was not found: making the record needs node 20 or later` instead of an error name. The kit and the console are as at the commits named:

| Part | Where | What it does here |
|---|---|---|
| Operator kit v0n, af733c08 | `prep/demos/operator-kit-v0/` | signs the kit's sample job log in one-second chunks, the operator alone |
| Two-party record v0.4g, 93d5493b, countersign page, `jobrecord.py check` changed here | `prep/demos/two-party-v0/countersign/` | the operator's record of the log, the contact's page, the check |
| Console v1f, ecb7309c | `prep/demos/console-v0/` | its receiver's page checks the countersigned record against the pins kept outside it |

## Files

- `tet.sh`: what the operator types (`bash tet.sh start | record | check`). It starts `tet_operator.py` with
  Ctrl-C ignored until that file takes Ctrl-C over, so Ctrl-C in Python's own startup prints no traceback.
- `tet_operator.py`: the operator's one command, with nothing to export. `start` finds tet-cli (TET_CLI if
  set, else a ready-made `tet-cli-macos-<arch>` beside it, else the one built in this repository; it says which),
  makes the operator's key folder in `~/record` if there is none, and prints the pin to give the site. `record <log>`
  asks for the job, robot and site (or takes `--job`, `--robot`, `--site`), makes the record the site countersigns
  (`jobrecord.py make`), and says which folder to send; `--own-log <robot folder>` also writes the chunked own-log
  package (`own_log.py sign`). `check <folder> --contact-pin <file>` runs `jobrecord.py check` against the
  operator's own pin and chain and the contact's pin (refused without it). A `device.key` saved by the browser page
  (a key file, one name, the user's own) is set to mode 600 through its one open, and the tool says so.
  `test_tet_operator.py` runs it on a real PX4 log with the real tet-cli.
- `make_firm_folder.sh <out folder>`: the one zip a firm is given, `tet-record-v0-macos-<arch>.zip`: the files
  `tet_operator.py`, the countersign page and the docs need, in this repository's layout, with the ready-made
  tet-cli and its `SHA256SUMS` (both made by hand beside `tet_operator.py`, not committed; the binary is checked
  against the sums before it goes in) and `check-download.sh` beside them. No tests, no `.git`. It prints the zip's
  size and SHA-256. START-HERE, INSTALL and FIRST-RUN-ON-A-MAC go to the top of the zip.
- `FIRST-RUN-ON-A-MAC.md`: what macOS shows when it stops the unsigned tet-cli, and how to allow it.
- `START-HERE.md`: what the zip is and is not, for a reader who is not an engineer, and where to go next.
- `INSTALL.md`: start / record / check and the contact's page, with what the screen shows after each, paths as
  in the zip.
- `run_e2e.py`: the whole run on the kit's sample log, with the real tools at every step, then the same
  run with one thing wrong at a time. Exit 0 only if every step did what it says.
- `check-my-computer.sh`: looks for each thing `INSTALL.md` says a computer needs and prints `there:` or
  `missing:` for each, with how to get it. Changes nothing, installs nothing, does not go online.
  `test_check_my_computer.py` runs it with each thing hidden in turn (stubs on a PATH of the test's own).
- `countersign_in_page.mjs`: the contact's step in `countersign.html` itself, in a headless browser that
  refuses every network request. `run_e2e.py` uses it when `PLAYWRIGHT_DIR` names a Playwright already
  on the computer; otherwise it runs the page's own code in node (`countersign_cli.mjs`) and says so.

## Run it

    TET_CLI=$PWD/target/release/tet-cli [PLAYWRIGHT_DIR=.../node_modules/playwright] \
      python3 prep/demos/product-folder-v0/run_e2e.py <a new folder>

Today it prints 18 lines `ok`, then `every step did what it says`, and exits 0.

The seven wrong cases, each refused for its own reason and no other:

| Wrong | Refused by | Reason printed |
|---|---|---|
| a line of `job.log` changed after signing | `jobrecord.py check` | `log: job.log in the folder is not the one signed: its SHA-256 differs` |
| countersigned by another key | `jobrecord.py check --pin-contact` | `contact: signed by <that key>, not --pin-contact` |
| the record sent to be countersigned twice | the page (or `countersign_cli.mjs`) | `this record is already countersigned by <key>; it is not signed twice` |
| `INSTALL.md`'s folder check run in the folder of this page | the check line of INSTALL item 1 | `wrong folder: be in the repository, the folder that holds prep and tools (this window is in <folder>)` |
| the check given the folder above the record folder | `jobrecord.py check` | `NOT CHECKED: expected the record folder, the one that holds record.bin (as made by jobrecord.py make); got <folder>, which holds no record.bin; the record folder inside it is <folder>/J-0412` |
| the contact's own pin given as `--pin-operator` | `jobrecord.py check` | `operator: the record names <id> as its operator; this key is not the one you were given by the operator (<id> in --pin-operator): stop, ask them`, beside the two operator lines it printed before; no line about the countersign |
| the operator's pin given from inside the record folder | `jobrecord.py check`, and the console before it starts | `NOT CHECKED: --pin-operator: is inside the folder being checked; give a copy kept outside it`; the console: `<path>: a pin or chain file given with --receive must be kept outside the folder it checks` |

Negative controls: `PF_CONTROL=log`, `key`, `twice`, `folder`, `recordfolder` or `ownpin` leaves the wrong
thing out of that one case, and `PF_CONTROL=pins` starts the console without the pins kept outside the
folder; that one step must then print `FAIL`, and the other 17 `ok`. `PF_CONTROL=inside` gives the operator's
pin from outside the folder in that case; its two steps must then print `FAIL`, and the other 16 `ok`. Each does.

**Where the pins come from.** The check's `FROM:` line says `the pins and the chain came from outside this
folder` only when all three files were given and none of them is inside the folder (by its real path, a
link, or a hard link). A pin or chain file inside the folder is refused before anything is checked, with
the message in the table above; the console will not start with one.

## Where the parts do not fit together yet

1. **Two records of one job.** The kit's package and the countersigned record are different formats. The
   operator signs the kit's package alone and keeps it; only the countersigned record goes to the site.
2. **Two `export` lines.** The kit's `INSTALL.md` uses chain `kit-demo` and this folder's uses
   `product-folder-demo`. Both write the genesis hash `0x` + 64 hex, as a TET node gives it.
3. **The kit's own tests beside two-party v0.4f: 128 of 128 passed** (1868 s) with kit v0m, at the folder's
   v0c commit 867b68b5; they have not been re-run with kit v0n, two-party v0.4g and the changed `jobrecord.py check`. v0.4e
   raised the two-party bound to the kit's cap of 54 records in a robot log, and kit v0m reads each log's
   chain once. The two kit tests that failed beside v0.4d now pass.
4. **The page has run in a browser only under a test.** `countersign_in_page.mjs` ran it in headless
   Chromium (Playwright 1.63.0) and it countersigned with no network request. No person has used it in a
   browser yet.

## What a firm would meet that does not work yet, or works only by hand (the most serious at the top)

1. `tet-cli` has to be built from source on both computers: Apple's Command Line Tools, the Rust toolchain,
   the internet and 4 GB of disk (5 min 14 s here, parts already downloaded). No ready-made copy.
2. The kit signs only its own made-up log. It cannot take a real machine's log.
3. The folder, the pins and `countersigned.json` travel by hand (USB, email). Nothing sends them.
4. Pins travel by hand, and the contact compares the operator's key ids on the page by eye. Nothing checks that a pin came from its owner.
5. Where the contact's key is kept between visits is not decided. A key made in the page is gone when the
   page is closed.
6. Everything is typed in a terminal, from the repository folder, with two `export` lines in every new
   terminal.
7. Nothing is anchored on a chain. Anchoring is planned; it is not built.

## What the record does not show

That the work was done, or that the log is complete or true; when anything was signed; who holds each
key; that the contact read the log. See `INSTALL.md`.
