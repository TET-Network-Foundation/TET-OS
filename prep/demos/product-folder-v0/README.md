**DRAFT, not for hand-over: two of its three parts (the two-party record with its countersign page, and the console) are still under review, and the console step below does not work yet.**

# Product folder v0: the record beside the job

One folder a firm could be given. An operator signs the log of a finished job; the site's contact
countersigns the record in a browser, offline; either side checks it later. Test keys, a made-up job, no
chain. Start with `INSTALL.md`.

It joins three parts of this repository and changes none of them:

| Part | Where | What it does here |
|---|---|---|
| Operator kit v0 | `prep/demos/operator-kit-v0/` | signs the kit's sample job log in one-second chunks |
| Two-party record v0.4, countersign page | `prep/demos/two-party-v0/countersign/` | the operator's record of the log, the contact's page, the check |
| Console v0 | `prep/demos/console-v0/` | asked about the record; it does not read this record yet |

## Files

- `INSTALL.md`: the steps for the operator and the contact, with what the screen shows after each.
- `run_e2e.py`: the whole run on the kit's sample log, with the real tools at every step, then the same
  run with one thing wrong at a time. Exit 0 only if every step did what it says.
- `countersign_in_page.mjs`: the contact's step in `countersign.html` itself, in a headless browser that
  refuses every network request. `run_e2e.py` uses it when `PLAYWRIGHT_DIR` names a Playwright already
  on the computer; otherwise it runs the page's own code in node (`countersign_cli.mjs`) and says so.

## Run it

    TET_CLI=$PWD/target/release/tet-cli [PLAYWRIGHT_DIR=.../node_modules/playwright] \
      python3 prep/demos/product-folder-v0/run_e2e.py <a new folder>

Today it prints 11 lines `ok` and one `FAIL`, and exits 1:

    FAIL console lists the record as countersigned: the console answered 409 {"error": "not-handover", ...}

The three wrong cases, each refused for its own reason and no other:

| Wrong | Refused by | Reason printed |
|---|---|---|
| a line of `job.log` changed after signing | `jobrecord.py check` | `log: job.log in the folder is not the one signed: its SHA-256 differs` |
| countersigned by another key | `jobrecord.py check --pin-contact` | `contact: signed by <that key>, not --pin-contact` |
| the record sent to be countersigned twice | the page (or `countersign_cli.mjs`) | `this record is already countersigned by <key>; it is not signed twice` |

Negative controls: `PF_CONTROL=log`, `key` or `twice` leaves the wrong thing out of that one case, and
that case must then print `FAIL`. Each does.

## Where the parts do not fit together yet

1. **The kit's own tests fail with the two-party v0.4 code beside them.** v0.4 refuses a notebook whose
   genesis hash is not written `0x` + 64 hex. The kit's tests and its `INSTALL.md` make notebooks without
   the `0x`; `test_kit.py` stops in its first `make`. With `0x` the kit works, which is why this folder's
   `INSTALL.md` writes it. So the kit's `INSTALL.md` and this one give different `export` lines (no `0x`,
   chain `kit-demo`; `0x`, chain `product-folder-demo`). `notebook.py init` takes the hash either way, and
   only the two-party code refuses the form without `0x`.
2. **Two records of one job.** The kit's package and the countersigned record are different formats. The
   kit's hand-over needs a second key on the operator's computer (`--customer-key`); the countersigned
   record does not. This folder runs both, and only the countersigned record goes to the site.
3. **The console does not read a countersigned record.** On its receiver's page it answers 409
   `not-handover`: it reads only hand-overs of two robot logs and a `registry/`.
4. **The page says it has not been tried in a browser.** `countersign_in_page.mjs` ran it in headless
   Chromium (Playwright 1.63.0) and it countersigned with no network request. No person has used it in a
   browser yet.

## What a firm would meet that does not work yet, or works only by hand (most serious first)

1. The console cannot show the record, so there is no screen that lists records and whether they are
   countersigned.
2. `tet-cli` has to be built from source with the Rust toolchain on both computers. No ready-made copy.
3. The kit signs only its own made-up log. It cannot take a real machine's log.
4. The kit's tests are red beside the two-party v0.4 code (misfit 1); the two parts cannot ship together
   until one of them changes.
5. The folder, the pins and `countersigned.json` travel by hand (USB, email). Nothing sends them.
6. Pins travel by hand, and the contact compares the operator's key ids on the page by eye. Nothing checks that a pin came from its owner.
7. Where the contact's key is kept between visits is not decided. A key made in the page is gone when the
   page is closed.
8. Two key folders per job on the operator's side (the robot's and the kit's second key), from misfit 2.
9. Everything is typed in a terminal, from the repository folder, with two `export` lines in every new
    terminal.
10. Nothing is anchored on a chain.

## What the record does not show

That the work was done, or that the log is complete or true; when anything was signed; who holds each
key; that the contact read the log. See `INSTALL.md`.
