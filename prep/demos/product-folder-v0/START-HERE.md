# Start here

**DRAFT, not for hand-over.** Test keys and a made-up job only. Do not use it for a real job.

## What this folder is

A way for two people to sign the record of one finished job:

- the **operator**, who ran the job, signs its log;
- the site's **contact**, who receives the record, countersigns it in a web browser, with no network;
- either of them can check later that both keys signed exactly that record and that log.

## What it does not do

- It does not show that the work was done, done well, or that the log is complete or true.
- It does not show when anything was signed. The record holds no date.
- It does not show who holds each key. The two people swap their public key files (`device.pin`) by hand
  and compare them by eye.
- It does not show that the contact read the log.
- It does not send anything. The folder and the files go by email or USB stick, by hand.
- It does not sign a real machine's log. It signs only the made-up sample job that comes with it.
- It does not put anything on a chain. Anchoring is planned; it is not built.
- It does not come ready to run. One program, `tet-cli`, has to be built from this repository before anything else, on
  both computers. The build needs Apple's Command Line Tools, the Rust toolchain, the internet and 4 GB of
  free disk; it took about five minutes here, with its parts already downloaded. `INSTALL.md` lists each of them.

## Before you begin

**The site's contact** countersigns in a web browser, and that step needs nothing else. Today the contact
also makes a key once and checks the record afterwards, and those need the same as the operator's computer,
`tet-cli` included.
A browser-only way for the contact's key and check is in the page too (v0, draft, not gated): the
page makes the key and saves `device.key` and `device.pin`, and checks a finished record. It has run
only in headless Chromium under a test; Safari and Firefox have not been tried, and the steps below
still give the terminal way.

**To see what a computer has:** in Terminal, in the repository folder (`INSTALL.md` item 1), type
`bash prep/demos/product-folder-v0/check-my-computer.sh`. It prints one line for each thing needed,
`there:` or `missing:` and how to get it, and changes nothing.

Each person needs a Mac with the app **Terminal**, this repository as one folder on it, and someone who
can type the commands in `INSTALL.md` exactly as they are written. The steps have been run on a Mac only;
Linux and Windows have not been tried. The repository comes as one folder from whoever gave you this
page: the folder that holds the folders `prep` and `tools`, not the one holding this page. Put it
anywhere in your home folder, and keep it whole; the first step of `INSTALL.md` checks that you are in it. `INSTALL.md` begins with the words it uses
(terminal, key, pin, `~`).

## What to read, in order

1. This page.
2. `INSTALL.md`: what each computer needs, then the steps, each with what the screen shows when it worked.
   The operator and the contact each do their own part; the page says whose part each step is.
3. If something prints `VERDICT: problems found` or `NOT CHECKED:`, `INSTALL.md` step 4 says what the
   usual lines mean.

`README.md` and `run_e2e.py` are for whoever looks after the folder; a firm does not need them.

## If the console names no folder

The console's page (step 5 of `INSTALL.md`) does not yet name the folder it wanted. If the page says "This
is not a hand-over folder.", or the console stops at once with a line starting `--receive: give a folder`,
the folder you typed after `--receive` is the wrong one or is not there. Type it again with the folder that
holds `record.bin`, as in step 5.
