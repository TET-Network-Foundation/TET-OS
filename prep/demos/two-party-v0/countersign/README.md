Simulation, design sketch: not a format

# A job record beside the job, countersigned by the site (v0.4)

Local only. Test keys on a made-up chain in the tests. Nothing here is sent anywhere, and nothing has
been used with a real machine or a real site yet.

Before the first step, once: the operator has a machine notebook bound to the chain, made with
`TET_CHAIN_ID=<chain id> TET_GENESIS_HASH=<64 lowercase hex, with or without one leading 0x> python3
../../../../tools/machine-notebook/notebook.py init --dir <notebook>`. Every command below runs from
this folder, needs `TET_CLI` set to a tet-cli binary, and node 20 or later for the page and the CLI.
A key file for the contact is any file of 12 words, for example another notebook's `device.key`.

Three steps, one folder:

1. **The operator** turns the log or report of a finished job into a signed record. The machine is not
   touched; only the file is read.

       python3 jobrecord.py make <operator's notebook> <log file> --summary "box 7 placed on shelf 3" --out <folder>

   The folder holds `record.bin`, `sig-operator.json`, `operator.pin`, `chain.json`, a copy of the log
   and `countersign.html`. make checks the operator's signature before it reports the folder made. It
   exits 2 when tet-cli is missing, cannot be started, or gives no signature that verifies; when it stops
   on an error, it removes the folder it was making. Give the operator's two key ids (`operator.pin`) to
   the site another way too, for example on paper.
2. **The site's contact** opens `countersign.html` from the folder in a browser. The page is built to
   work offline (no network address, a policy that allows no connection) and asks for no account. It shows what was agreed (the summary), the log the operator handed over (the log
   file and whether the copy in the folder is the one signed), and checks the operator's signature, each
   half on its own (Ed25519 and ML-DSA-44). The contact makes a key in the page, or loads a key file of
   12 words, and countersigns with both halves. A key made in the page can be saved as `device.key` and
   `device.pin`, in the formats `notebook.py init` writes; the operator takes that `device.pin` as
   `--pin-contact`. The page saves `countersigned.json`; the contact puts it
   back into the folder.
3. **Either side** checks the folder later with one command:

       python3 jobrecord.py check <folder> [--pin-operator P] [--pin-contact P] [--chain C]

   Exit 0 and `VERDICT: both keys signed this record (the operator's and the contact's)` only when
   both keys signed this exact record
   with both halves and the log in the folder is the one signed. The `OPERATOR:` and `CONTACT:` lines
   name both keys. A problem found is exit 1, each problem on its own line. When tet-cli gives no answer
   the check can read (it is missing, killed or crashes, or exits without its OK or FAIL line), the check
   prints no verdict and exits 2: that is a fault of this machine, not of the folder.
   A file given with `--pin-operator`, `--pin-contact` or `--chain` must lie outside the folder: one
   inside it, reached through a link into it or out of it, or a hard link to a file there, is refused
   by its flag, `NOT CHECKED`, exit 1, and so is a file given there that has more than one name. Only
   when all three are given and outside does `FROM:` say so.

A terminal works too: `node countersign_cli.mjs <folder> <key file>` runs the page's own code.

## Where the contact's key is kept between visits

The page offers a key file: after **Make a key** it offers `device.key` (the 12 words and a newline) and
`device.pin` (both key ids, one per line), and says that `device.key` is secret, leaves the page only as
the file the contact saves, and that a lost file is a lost key (a new key, and a new pin for the operator).
A copied file is a copied key. The browser saves it with the mode it gives downloads, so the terminal
tools (`notebook.py`) refuse it until it is `chmod 600`; the page itself does not mind. The other options
stay open for a later version: the browser's own storage (lost when cleared; file pages are not isolated
from each other in every browser), a passkey (needs a served origin), the 12 words on paper.

## Checking a finished record in the page

Section 4 of the page checks `countersigned.json` against the operator's pin and `chain.json` the contact
was given another way, and, if chosen, the contact's own `device.pin`. It gives `VALID` under the same
conditions as `jobrecord.py check`: both halves of both envelopes, the record's operator is the pinned one,
the contact is the pinned one and not the operator, and the log chosen is the one signed; `record.bin` and
`sig-operator.json`, if chosen, must be the copies the countersigned file holds. Otherwise `NOT VALID`
and each problem on its own line, or `NOT CHECKED` and why. Unlike the terminal check, the page cannot
see which folder a file came from, so it prints no `FROM:` line; it says so beside the file choosers.

## The record (netstrings, `<decimal length>:<bytes>,`)

    tag         tet-demo/job-record/v0.4
    op.ed       tet-ed25519:<64 lowercase hex>     the operator's two key ids
    op.ml       tet-mldsa44:<64 lowercase hex>
    log.name    the log file's name (letters, digits, . _ -; up to 100)
    log.sha256  64 lowercase hex
    summary     printable ASCII, 1 to 200 bytes, single spaces, none leading or trailing

No date, no place and no person's name is in it. The operator's envelope is a `tet-cli agent sign`
envelope over these bytes with payload type `application/vnd.tet.demo-job-record-v0.4`; the contact's,
over the same bytes, with `application/vnd.tet.demo-job-countersign-v0.4`, so one cannot stand in for
the other. `countersigned.json` is `{"format": "tet-demo/countersigned/v0.4", "record": <base64>,
"operator": <envelope>, "contact": <envelope>}` and nothing else. The chain is bound as tet-core binds
it: `0x` + the 64 digits of the genesis hash (see `../README.md`, v0.4).

## What a signature does not show

- that the work was done, or done well;
- that the log is complete or true: the operator chose what went into it;
- who holds a key, or that the two keys are held by two people: compare the key ids with ones you
  got another way;
- when anything was signed: the record holds no date;
- that the contact read the log.

## Tests

    node --test test_countersign.mjs                        # the built page's own scripts, in node
    TET_CLI=<tet-cli> python3 test_jobrecord.py            # end to end, both sides verified by tet-cli
    TET_CLI=<tet-cli> python3 controls_countersign.py      # each check taken out: its tests must fail

The page, screen included, has run in headless Chromium with every network request refused, and
countersigned there; no person has used it in a browser yet. Safari and Firefox have not been tried.

    TET_CLI=<tet-cli> PLAYWRIGHT_DIR=<node_modules/playwright> python3 test_site_in_browser.py

starts headless Chromium (`site_in_page.mjs`): the key made in the page is the one tet-cli derives from its
`device.key`, a record countersigned in the page checks VALID with `jobrecord.py check` and in the page,
one half of one side swapped is refused by both naming that half, and a wrong operator pin is refused in
the page. CI does not run it (no Playwright there); the other tests above run the page's scripts in node.
