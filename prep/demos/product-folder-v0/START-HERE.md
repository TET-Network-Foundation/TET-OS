# Start here

**Draft, for a first try with us beside you.** Test keys only. Do not use it for a real job yet.

## What this folder does

Two people sign the record of one finished job:

- the **operator**, who ran the job, makes a record from the job's log file and signs it;
- the site's **contact** countersigns that record in a web browser, offline;
- the operator then checks that both keys signed exactly that record and that log.

The operator types three commands: `start` (once), `record`, `check`. The contact opens one page.
`INSTALL.md` has the steps, and what the screen shows after each one.

## What it does not show

- That the work was done, done well, or that the log is complete or true.
- When anything was signed. The record holds no date.
- Who holds each key. You swap your public key files (`device.pin`) by hand and compare them by eye.
- That the contact read the log.
- Nothing is put on a chain. Anchoring is planned; it is not built.

## What it needs

- **Operator:** a Mac with Apple silicon (M1 or later), Python 3 (it comes with Apple's Command Line
  Tools), and node 20 or later. tet-cli comes ready-made in this folder. It is not signed by Apple, so macOS stops it
  the first time: `FIRST-RUN-ON-A-MAC.md` shows what you will see and what to click.
- **Contact:** a web browser. Nothing to install, no account, no internet.

To see what a Mac has, open Terminal in this folder (`INSTALL.md` item 1) and type
`bash prep/demos/product-folder-v0/check-my-computer.sh`. It changes nothing.

## Nothing leaves your computers

No server of ours, no account, no telemetry. Files go between you by email or USB stick, by hand.
Everything the operator makes is in one folder, `~/record`. To stop, delete `~/record` and this folder:
that removes all of it, the key too.

## Limits of this version

- Mac with Apple silicon only. Intel Macs, Windows and Linux have not been tried.
- tet-cli is not notarised by Apple.
- The contact's page has run only in headless Chromium under a test. Safari, Firefox and a person
  clicking through it have not been tried.
- Nobody outside the team has timed a first run yet.
- Ctrl-C pressed within about 15 ms of Return lands in Python's own startup, before this tool runs, and
  may print Python's traceback instead of one NOT DONE line. Nothing has been made by then.
- A log over 64 MiB is refused. Its file name may hold only letters, digits, dot, dash and underscore;
  the job, robot and site names only plain letters, digits and single spaces (no accents, no other scripts).
- The whole log goes to the contact, inside the record folder. Send only a log they may read.
- The contact's page saves `device.key` as an ordinary download, in the browser's downloads folder,
  readable like any other file there. Move it to a folder of your own and keep it there.
