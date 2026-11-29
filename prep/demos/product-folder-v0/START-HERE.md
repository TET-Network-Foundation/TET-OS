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
  both computers, which takes the Rust toolchain and some time.

## Before you begin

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

## One fault you should know of

The console's page (step 5 of `INSTALL.md`) shows the sentence "This shows that the two keys signed
exactly this record ..." under every answer, even when the record was refused. Read the answer above it.
This is not fixed in this version. If you give it the wrong folder, it says "This is not a hand-over
folder." without saying which folder it wanted: give it the folder that holds `record.bin`, as in step 5.
