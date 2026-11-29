**DRAFT, not for hand-over. Gates: two-party record v0.4e (cec432b2) passed its gate; this folder uses v0.4f (83eee43c), which contains it and has not been gated. The operator kit v0m (5b9437d6) has not been gated. The console v1d (2cfc636b) did not pass its gate: its receiver's page draws the line "This shows that the two keys signed exactly this record ..." under every state, also under a refused or unchecked record (`app.js:195`). That fault is open here; it is being fixed in the console, not in this folder.**

# Product folder v0: the record beside the job

One folder a firm could be given. An operator signs the log of a finished job; the site's contact
countersigns the record in a browser, offline; either side checks it later. Test keys, a made-up job, no
chain. A firm starts with `START-HERE.md`.

It joins three parts of this repository and changes none of them:

| Part | Where | What it does here |
|---|---|---|
| Operator kit v0m, 5b9437d6 | `prep/demos/operator-kit-v0/` | signs the kit's sample job log in one-second chunks, the operator alone |
| Two-party record v0.4f, 83eee43c, countersign page | `prep/demos/two-party-v0/countersign/` | the operator's record of the log, the contact's page, the check |
| Console v1d, 2cfc636b | `prep/demos/console-v0/` | its receiver's page checks the countersigned record against the pins kept outside it |

## Files

- `START-HERE.md`: what the folder is and is not, for a reader who is not an engineer, and where to go next.
- `INSTALL.md`: the steps for the operator and the contact, with what the screen shows after each.
- `run_e2e.py`: the whole run on the kit's sample log, with the real tools at every step, then the same
  run with one thing wrong at a time. Exit 0 only if every step did what it says.
- `countersign_in_page.mjs`: the contact's step in `countersign.html` itself, in a headless browser that
  refuses every network request. `run_e2e.py` uses it when `PLAYWRIGHT_DIR` names a Playwright already
  on the computer; otherwise it runs the page's own code in node (`countersign_cli.mjs`) and says so.

## Run it

    TET_CLI=$PWD/target/release/tet-cli [PLAYWRIGHT_DIR=.../node_modules/playwright] \
      python3 prep/demos/product-folder-v0/run_e2e.py <a new folder>

Today it prints 14 lines `ok`, then `every step did what it says`, and exits 0.

The four wrong cases, each refused for its own reason and no other:

| Wrong | Refused by | Reason printed |
|---|---|---|
| a line of `job.log` changed after signing | `jobrecord.py check` | `log: job.log in the folder is not the one signed: its SHA-256 differs` |
| countersigned by another key | `jobrecord.py check --pin-contact` | `contact: signed by <that key>, not --pin-contact` |
| the record sent to be countersigned twice | the page (or `countersign_cli.mjs`) | `this record is already countersigned by <key>; it is not signed twice` |
| the operator's pin given from inside the record folder | `jobrecord.py check`, and the console before it starts | `NOT CHECKED: --pin-operator: is inside the folder being checked; give a copy kept outside it`; the console: `<path>: a pin or chain file given with --receive must be kept outside the folder it checks` |

Negative controls: `PF_CONTROL=log`, `key` or `twice` leaves the wrong thing out of that one case, and
`PF_CONTROL=pins` starts the console without the pins kept outside the folder; that one step must then
print `FAIL`, and the other 13 `ok`. `PF_CONTROL=inside` gives the operator's pin from outside the folder in the
last case; its two steps must then print `FAIL`, and the other 12 `ok`. Each does.

**Where the pins come from.** The check's `FROM:` line says `the pins and the chain came from outside this
folder` only when all three files were given and none of them is inside the folder (by its real path, a
link, or a hard link). A pin or chain file inside the folder is refused before anything is checked, with
the message in the table above; the console will not start with one.

## Where the parts do not fit together yet

1. **Two records of one job.** The kit's package and the countersigned record are different formats. The
   operator signs the kit's package alone and keeps it; only the countersigned record goes to the site.
2. **Two `export` lines.** The kit's `INSTALL.md` uses chain `kit-demo` and this folder's uses
   `product-folder-demo`. Both write the genesis hash `0x` + 64 hex, as a TET node gives it.
3. **The kit's own tests beside two-party v0.4f: 128 of 128 pass** (1868 s, on this folder's tip). v0.4e
   raised the two-party bound to the kit's cap of 54 records in a robot log, and kit v0m reads each log's
   chain once. The two kit tests that failed beside v0.4d now pass.
4. **The page has run in a browser only under a test.** `countersign_in_page.mjs` ran it in headless
   Chromium (Playwright 1.63.0) and it countersigned with no network request. No person has used it in a
   browser yet.

## What a firm would meet that does not work yet, or works only by hand (the most serious at the top)

1. `tet-cli` has to be built from source with the Rust toolchain on both computers. No ready-made copy.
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
