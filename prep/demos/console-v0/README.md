# The console, v0 (prototype, test keys only)

One page on your own computer. It makes your key, checks a machine's record, and checks a hand-over
folder. It does this by running the existing tools in this repository. It adds no cryptography of its own.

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
- **Step 4, see the record.** Pick a machine's record folder. The console runs
  `tools/machine-notebook/notebook.py verify` on it, with the pin file kept next to the folder
  (`<folder>.pin`). You see VALID or INVALID, the tool's reason, and the tool's own lists of what the
  check shows and what it does not show.
- **Step 5, hand it over.** Pick a hand-over folder: two logs (`aircraft-A`, `aircraft-B`) and
  `registry/` with a pin for each. The console runs `prep/demos/robot-sim/encounter/encounter.py check` on
  both logs. You see VALID or INVALID, the reason, and the tool's own Shows / Does not show line.
- **Practice folders.** If the records folder is empty, step 4 offers **Make a practice record**. A
  simulated machine makes a throwaway key and writes three readings with `notebook.py`. The console
  keeps an export without the machine's key, plus its pin. Step 5 offers **Make a practice hand-over**:
  two simulated drones meet (`encounter.py run`; no flight happened). The console copies their two
  logs and the pins, without the drones' keys.

## What is not connected yet

- **Step 2, add a machine**, and **step 3, give a job.** Their buttons say "Not connected yet: this
  step is being built." They send nothing, sign nothing and save nothing. Pairing by code and jobs
  signed by both sides are being built separately. They will be connected when they are finished.
- **Save a backup**, Check my backup, Retire a key: planned. The button says it is not connected yet.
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
