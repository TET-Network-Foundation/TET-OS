# The console, v0 (prototype, test keys only)

One page on your own computer. It makes your key, checks a machine's record, and checks a hand-over
folder. A second page, the receiver's page, is for a customer who was given a hand-over folder. It does this by running the existing tools in this repository. It adds no cryptography of its own.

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
- **Step 4, see the record.** Pick a machine's record folder. The console runs
  `tools/machine-notebook/notebook.py verify` on it, with the pin file kept next to the folder
  (`<folder>.pin`). You see VALID or INVALID, the tool's reason, and the tool's own lists of what the
  check shows and what it does not show.
- **Step 5, hand it over.** Pick a hand-over folder: the logs of two robots that worked one job (the
  tool names them `aircraft-A` and `aircraft-B`) and `registry/` with a pin for each. The console runs `prep/demos/robot-sim/encounter/encounter.py check` on
  both logs. You see VALID or INVALID, the reason, and the tool's own Shows / Does not show line.
- **Practice folders.** If the records folder is empty, step 4 offers **Make a practice record**. A
  simulated machine makes a throwaway key and writes three readings with `notebook.py`. The console
  keeps an export without the machine's key, plus its pin. Step 5 offers **Make a practice hand-over**:
  two simulated machines meet on one job (`encounter.py run`; no real job happened). The console copies their two
  logs and the pins, without the machines' keys.

## The receiver's page

    TET_CLI=path/to/tet-cli python3 prep/demos/console-v0/console.py --receive path/to/the-folder

For the customer who was given a hand-over folder. The page has one control, **Check this folder**. It
runs `encounter.py check` on that folder and shows VALID or INVALID with the tool's reason. Shows / Does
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

- **Step 2, add a machine**, and **step 3, give a job.** Before any press they say "Practice: ... is
  planned, not connected yet", and their buttons are labelled "(planned)". They send nothing, sign nothing and save nothing. Pairing by code and jobs
  signed by both sides are being built separately. They will be connected when they are finished.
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
- It never opens a folder outside the records folder. It refuses `..`, hidden names and symbolic links.
- It never fetches anything from the internet. The page loads nothing from another host.
- It never says a record is true. A check shows which key signed each part, and that each part is
  what that key signed. Whoever holds the key could have signed a different version. The check does
  not show who held the key, or when anything happened.
- It never removes anything of yours. It makes one folder of its own, `<work>/.console-temp`, for
  practice steps; when it starts, it removes only the temp folders a stopped practice step left there.
  The only other files it writes are `my.keyid` and `last.json` in `<work>`, and the practice folders.
- It never starts with a records folder that is, holds or sits inside `<work>/.console-temp`, and it
  says so in one line. A port that is taken is named in one line too.
- It never leaves a check to time out on size: a record folder, or the two logs of a hand-over
  together, holding more than 1000 records is refused before any tool runs, and the refusal names the
  count and the bound (the state answer gives the bound as `limits.records`).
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

The first is in CI. The second takes each check out, one at a time, and shows that its test then
fails. The third needs a Playwright that is already on your computer. It clicks through all five
steps at phone and desktop width, light and dark (and in Japanese), and saves one picture per step.
