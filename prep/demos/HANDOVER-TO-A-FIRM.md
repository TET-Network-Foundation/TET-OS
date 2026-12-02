# Handing the product folder to a firm (draft)

**Not yet to be sent.** The folder is still a draft: test keys, a made-up job, and two things in it have
not passed a gate: the operator kit (v0n), and the three changes this folder makes to `jobrecord.py`
(`prep/demos/product-folder-v0/README.md`, line 1). This page says what a hand-over would be once it is ready.

## What to send

The whole repository, as one folder, at the commit named in the cover note. Not only
`prep/demos/product-folder-v0`: its steps run tools from four other folders of the repository
(`tools/machine-notebook`, `prep/demos/operator-kit-v0`, `prep/demos/two-party-v0`,
`prep/demos/console-v0`), and `tet-cli` is built from the repository's Rust sources.

Size, measured with `git archive` on the commit that added this page: 1295 files, 89.6 MB as a tar, 73.3 MB as a tar.gz.
A `target` folder from a build is not part of it; leave it out.

The firm reads three files, in this order:

1. `prep/demos/product-folder-v0/START-HERE.md`: what the folder does and does not do.
2. `prep/demos/product-folder-v0/INSTALL.md`: what each computer needs, then the steps, each with
   what the screen shows when it worked.
3. `INSTALL.md` step 4 again (the same file, a second time), only if a check prints
   `VERDICT: problems found` or `NOT CHECKED:`.

`README.md` and `run_e2e.py` in that folder are for whoever looks after the folder, not for the firm.

## What the firm needs on its computers

Two computers, one for the operator and one for the site's contact.

**The site's side**: the contact countersigns in a web browser, and
that step needs nothing else. The countersign page has run only in headless Chromium under a test,
never by a person; Safari and Firefox have not been tried. But today the contact also makes a key once
and checks the record afterwards, and those need everything the operator's side needs except node,
`tet-cli` included.
A browser-only way for the contact's key and check is in the page too (v0, draft, not gated): the
page makes the key and saves `device.key` and `device.pin`, and checks a finished record. It has run
only in headless Chromium under a test; Safari and Firefox have not been tried, and the steps below
still give the terminal way.

**The operator's side**, and today the contact's for its key and checks:

- a Mac with the app Terminal (the steps have been run on a Mac only; Linux and Windows not tried);
- Python 3 (nothing installed with `pip`); on a Mac it comes with Apple's Command Line Tools;
- one build of `tet-cli` from source, which needs Apple's Command Line Tools (a C compiler and linker),
  the Rust toolchain from rustup.rs (1.4 GB), the internet during the build, and 4 GB of free disk.
  This needs someone who can install a programming toolchain;
- node 20 or later (the operator only).

`INSTALL.md` gives, for each, how to see whether it is there and how to get it, and
`prep/demos/product-folder-v0/check-my-computer.sh` looks for all of them at once and changes nothing.

## How long the first run takes, measured here

- The steps of `INSTALL.md` from item 1 to step 5, typed by a script on one Mac with `tet-cli` already
  built, both sides on the same computer: 12 and 16 seconds (two runs). This leaves out the build, carrying the files by
  email or USB, and the browser (the contact countersigned with the terminal way INSTALL gives).
- The whole run of `run_e2e.py`, with the page in headless Chromium: 28 seconds (the run whose log is kept).
- Building `tet-cli` into an empty `target` folder: 5 minutes 14 seconds, one run, on an 8-core Apple
  silicon Mac with rustc 1.94.1, its parts already downloaded, while other work ran on the same Mac. It
  left 1.5 GB. Not measured: installing the Command Line Tools and the Rust toolchain, and the downloads
  (62 MB of parts, plus the toolchain).

Measured on macOS 26.3.1, Python 3.14.4, node v24.13.0.

## What we do not claim

- That the work was done, done well, or that the log is complete or true. Only that these bytes
  were signed by these keys.
- When anything was signed. The record holds no date.
- Who holds each key. Pins travel by hand and are compared by eye.
- That the contact read the log.
- That anything is sent, anchored or on a chain. Nothing is.
- That it signs a real machine's log. It signs only the kit's made-up sample job.
- That a person who is not an engineer has done the steps. The walks so far were typed by the people
  who wrote the folder.
- That the build of `tet-cli` works on the firm's computer, or how long it takes there. It has been
  built only on Macs that already had the Command Line Tools (this one has Xcode).
