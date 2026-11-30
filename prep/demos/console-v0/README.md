# The console, v0 (prototype, test keys only)

One page on your own computer. It makes your key, checks a machine's record, and checks a hand-over
folder. Every line it shows comes from a file on this computer and a tool run on it now: it makes no
record, no job and no machine of its own, and a step that is not built is shown as planned, with
nothing to press. A second page, the receiver's page, is for a customer who was given a hand-over folder. It does this by running the existing tools in this repository. It adds no cryptography of its own.

## Start it (one command)

From the top of the repository:

    TET_CLI=path/to/tet-cli python3 prep/demos/console-v0/console.py

It prints one address, for example `open http://127.0.0.1:8770/?t=...`. Open that whole address in a
browser on the same computer. The part after `?t=` is a new code each time you start the console. The
page needs it. Without it you only see a note telling you to open the printed address.

Stop it with Ctrl-C. Your key file stays.

Options: `--work FOLDER` (default `~/TET-console`), `--records FOLDER` (default `<work>/records`),
`--port N` (default 8770; 0 picks a free one), `--tet-cli PATH`.

## What is real

- **Step 1, your key.** **Make my key** runs `tools/sign-in/signin.py key new --file ~/TET-console/my.key`.
  That tool writes the key to a file only your user can read (mode 0600), never replaces a file that
  is already there, and prints only the key id. The console then signs in once with that file
  (`signin.py login --key-file`, against the tool's own test server on 127.0.0.1, started for that
  one sign-in). It shows the key id that sign-in accepted, as two groups of 4 (`35d9 da3d`), with a
  small drawn mark. The mark is drawn from the same id. It helps your eye. It is not a check.
- **The next day.** A second start opens on the key that is there, never on "Make my key". The page
  signs in once with it (`signin.py login --key-file`, as above) and names the last check made here,
  with **Open it again**. That note is `<work>/last.json`: the folder's names and the verdict, nothing
  else. If the key file was moved, the page says where it should be and that a new key would have a
  different id; if it is a link or other users can read it, the page says so and the sign-in tool
  refuses it. The console changes none of these.
- **A reload** returns to the step and the folder the tab was on (kept in the tab's own storage).
- **Step 4, see the record.** Put the record folder your machine made (`notebook.py export`) in the
  records folder, with its pin file beside it as `<folder>.pin`; the page names the records folder when
  it is empty, and **Look again** lists it. Pick the folder. The console runs
  `tools/machine-notebook/notebook.py verify` on it, with the pin file kept next to the folder
  (`<folder>.pin`). You see VALID or INVALID, the tool's reason, and the tool's own lists of what the
  check shows and what it does not show. The tool prints its list either way; under INVALID the page heads
  it "A pass would show", never "Shows".
- **Step 5, hand it over.** Pick a hand-over folder: the logs of two robots that worked one job (the
  tool names them `aircraft-A` and `aircraft-B`) and `registry/` with a pin for each. The console runs `prep/demos/robot-sim/encounter/encounter.py check` on
  both logs. You see VALID or INVALID, the reason, and the tool's own Shows / Does not show line. To that
  list the console adds one line of notebook.py's: that each log may be missing its newest records,
  because the hand-over tool's own line does not say so.

## Job records (v1): the list, the filing, the key sheet

Start with `--notebook <your notebook folder>` and click **Job records**. For a person who is not an
engineer, see `INSTALL-CONSOLE.md`. Every row's state is `prep/demos/two-party-v0/countersign/jobrecord.py
check <folder> --pin-operator <notebook>/device.pin --chain <notebook>/chain.json`, so a folder never
vouches for the key it is checked against: countersigned (exit 0), signed by us only (exit 1 and the
only problem is that there is no countersigned.json), refused (any other exit 1, with the checker's own
lines), cannot be read (NOT CHECKED, no verdict, exit 2, or too slow). The record's summary is called "What was agreed" only on
a row the checker called countersigned; on every other row it is "What this file claims". **File the countersigned records**
checks each record again and renames only countersigned ones to `filed/site-<16 hex of the contact's
Ed25519 key>/<YYYY-MM of countersigned.json's file date>/<name>`, comparing every file's SHA-256 before and
after; it never replaces a folder already there. **Key sheet** (`/keysheet`) is one printable page with
`device.pin`'s two lines, the date it was made and the sentence a site reads to compare; with `?name=` it
also prints the firm's name as typed, below the key ids and marked as not signed; with `?lang=ja` it is
in Japanese. The console never opens `device.key`. A contact key may get the firm's own label
(`POST /api/labels/set`, kept in `<work>/labels.json`, never signed): its records are then filed under
the label instead of `site-<hex>`, and the row keeps the signed key and the label apart. Labels are
unique (folded for case), may not be `filed` or start with `site-`, and hold no `/`, `\` or `:`. At most 200 records are checked per list, oldest first; the answer names the bound and
the total.

## The live check (v0)

Start with `--notebook` as for job records and open `/live?t=...` (the printed address, with `/live` in place
of `/`). **Choose the inbox folder** opens the browser's folder picker (Chromium-based browsers have the one it
needs); nothing leaves the computer, and there is no account. Every two seconds the page reads each record
folder in the inbox (at most 50, and at most 16 files and 6 MiB each; it says so when it stops short) and,
whenever a folder's bytes differ from the ones last checked, sends them to `POST /api/live/check`. The console
writes them to a new scratch folder, runs `jobrecord.py check` on that alone against the notebook's pin and
chain, and removes it. A row shows each side's two signature halves as the checker judged them: VALID (only on a row the checker called countersigned; on any other row a side whose halves
hold says "signature holds"), the checker's exact reason, or "waiting for countersign" where only the operator signed. The operator is pinned by the notebook. The site's contact is pinned per site: start with
`--live-pin LABEL=FILE` (one per label, the site's two key ids as `device.pin` holds them, kept outside any record
folder) and choose the site on the page, which lists each pin by its short form. A row says VALID only when the
countersign was made with the key pinned for the chosen site; another key, even with valid signatures, is refused
with "signed by <key>, not the key pinned for <label>". With no site chosen, or no pin given, no row says VALID: it
says the signatures match but the site's key is not pinned. Pins are read once, at start; if a pin file changes
afterwards, every check for that label is refused with "the pin file for <label> changed after the console
started" until the console is started again. Choosing another site checks every folder again. An answer is shown only
for the bytes it was asked about. Records are checked as they arrive.

What it does not do: it does not reach into a robot. It reads the record folders that the watcher
(`../operator-kit-v0/watch.py`) makes from log files the operator's own software writes. Fleet software
writing the record itself is planned (step 3), not built.

Tests: `test_live.py` (the route, real records), `live_browser_check.mjs` (end to end: the watcher's output
dropped into the page's inbox; needs a Playwright already on the computer). Controls: `controls_live.sh`.

## The receiver's page

    TET_CLI=path/to/tet-cli python3 prep/demos/console-v0/console.py --receive path/to/the-folder

For the customer who was given a hand-over folder or a job-record folder. The page has one control,
**Check this folder**.

A folder that holds `record.bin` is a job record. It is checked with `jobrecord.py check`, against
`--pin-operator`, `--pin-contact` and `--chain` when they are given at start (all three together; the
console refuses to start if any of them is inside the folder). The answer is the checker's state (countersigned, signed by the operator only, refused with the
checker's reasons, cannot be read), its full output, and its `FROM:` line as the checker printed it:
where the keys came from is the checker's statement, and the console adds none of its own. Without those
three files the checker uses the keys inside the folder.

Any other folder is a hand-over. The page runs `encounter.py check` on that folder and shows VALID or INVALID with the tool's reason. Shows / Does
not show are one tap down. Under the result, always: the folder does not yet show who made it, because
the keys it is checked against travel inside it.

VALID covers only the signed records in the folder. Any other file in it is not checked, and VALID does
not show that the job was done. The page says so under the result.

In this mode the console makes no folder and writes no file of its own. The check tool reads each log
from a private copy in the system's temp folder and removes it afterwards; so that copy stays small, a
folder of more than 20000 entries or 64 MiB, or with anything in `registry/` but small plain files, is
refused before the tool runs. The console answers only its state and that one check; every other request
gets 404 "receive-only". The folder itself may not be a link, and every path rule below applies inside it.
A check the tool did not finish (no closing AGREE or MISMATCH line) is reported as "the check could not
run", never as INVALID.

## What is not connected yet

- **Step 2, add a machine**, and **step 3, give a job.** The step list and the key screen show them
  tagged "planned, not connected yet", with what each will do and what stands in for it today. They
  cannot be opened and have nothing to press. Pairing by code and jobs signed by both sides are being
  built separately. Their routes answer 409 "not-connected" and change nothing.
- **A guided backup**, Check my backup, Retire a key: planned. The button says "planned, not connected
  yet" before it is pressed. Today the key screen says what is true: this file is the key, and a copy you
  keep somewhere safe is the only way back.
- **Making the hand-over folder from your own record**: planned. Today step 5 checks a folder.
- The short id uses the Ed25519 half of your key only. The tool also makes an ML-DSA-44 half; its id
  is not shown here yet.
- A hand-over folder carries the pins it is checked against. So the check does not yet show who made it.

## Where your key lives

`~/TET-console/my.key` (or `<work>/my.key`), mode 0600. Next to it, `my.keyid` holds the key id
(public). If you lose the key file, nobody can make it again. The console keeps no copy. Anyone who
copies the file can sign as you.

## What the console never does

- It never opens your key file. Only the sign-in tool reads it, when it signs.
- It never shows, prints, logs or sends the words in the key file.
- It never makes a second key over the first one. A second start uses the key that is there.
- It never answers a request from another computer. It listens on 127.0.0.1 only.
- It never answers a page from another site. It refuses another Host name, and any request without
  this start's code.
- It never opens a folder outside the records folder. It refuses `..`, hidden names, symbolic links and
  any name with a control character in it (a hand-over folder with such a name inside is refused too).
- It never checks a hand-over whose `registry/` holds anything but the two logs' pins.
- `--receive` takes the folder as the system opens it (`x/link/..` is the folder above the link's
  target), and refuses a folder whose name holds a control character.
- It never fetches anything from the internet. The page loads nothing from another host.
- It never says a record is true. A check shows which key signed each part, and that each part is
  what that key signed. Whoever holds the key could have signed a different version. The check does
  not show who held the key, or when anything happened.
- It never removes anything of yours. When it starts, it removes only the temp folders a stopped
  practice step of console v0b left in `<work>/.console-temp` (each held a throwaway key). The only
  files it writes are `my.keyid` and `last.json` in `<work>`.
- It never starts with a records folder that is, holds or sits inside `<work>/.console-temp`, and it
  says so in one line. A port that is taken is named in one line too.
- It never starts a check on too many records: a record folder, or the two logs of a hand-over
  together, holding more than 1000 records is refused before any tool runs, and the refusal names the
  count and the bound (the state answer gives the bound as `limits.records`). A `records/` that is not
  a plain folder is refused too, before any tool runs.
- A check under that bound can still run out of time: the console waits 300 s for a tool, and 1000
  records took about 200 s on the computer it was tested on, so a slower computer can pass the limit.
  Then the tool is stopped and the page says the check took too long, in English and Japanese.
- It never runs two clean-ups at once: one console per folder holds `<work>/.console-temp/.lock`, and a
  second console on the same folder does not clean up.
- It never shows an id as your key before a sign-in with the key file worked in this start, or after
  the file was swapped. A key file with a second name (a hard link) is named as a link.
- It never tightens a folder you already had: if you give `--work` an existing folder, its own
  permissions stay; the key file in it is still readable only by you.

## Checks

    TET_CLI=path/to/tet-cli python3 prep/demos/console-v0/test_console_v0.py
    TET_CLI=path/to/tet-cli bash prep/demos/console-v0/controls.sh
    PLAYWRIGHT_DIR=/path/to/node_modules/playwright TET_CLI=path/to/tet-cli \
      node prep/demos/console-v0/browser_check.mjs OUT_DIR

    TET_CLI=path/to/tet-cli python3 prep/demos/console-v0/test_console_v1.py      # job records
    TET_CLI=path/to/tet-cli bash prep/demos/console-v0/controls_v1.sh
    PLAYWRIGHT_DIR=... TET_CLI=... node prep/demos/console-v0/office_browser_check.mjs OUT_DIR

The first (and test_console_v1.py) is in CI. One of its tests, `FirstUse`, goes from a fresh folder to a checked record and a
checked hand-over by the steps the page names, with the machine's folders made by `fixtures.py` (the
real tools and a throwaway key; tests only). The second takes each check out, one at a time, and shows
that its test then fails. The third needs a Playwright that is already on your computer. It follows the
same path in a browser at phone and desktop width, light and dark (and in Japanese), checks that steps 2
and 3 are tagged planned with nothing to press, and saves one picture per built step.
