# The record beside the job: install and use (draft)

**DRAFT, not for hand-over.** Not every part this folder joins has passed its gate at the commit used here
(`README.md` names them). Test keys only. The job is made up (job `J-0412`, a tank inspection that never happened). Nothing is put on a chain.

This page is for two people: the **operator**, who ran the job, and the site's **contact**, who receives
the record of it. Each works on their own computer. Do the steps in order. After each command, this page
shows what the screen prints when it worked.

## What each computer needs

**Words used here.** A *terminal* is the Mac app **Terminal**, where you type a command and press Return.
The *repository* is the folder you were given that holds the folders `prep` and `tools`; this page
is in the folder `prep/demos/product-folder-v0` inside it. `~` means your home folder (on a Mac,
`/Users/<your name>`), so `~/record` is a folder called `record` in it. A *key* is a pair of files made
for you: `device.key` is secret and never leaves your computer; `device.pin` (the *pin*) holds your public
key ids, like a name tag, and is not secret. A line ending in `\` goes on to the next line: copy and paste
the whole command, all its lines, then press Return. A command that prints nothing has worked unless it
says otherwise. If a command prints something this page does not show, stop and ask whoever gave you the
folder.

**The site's side first.** The contact countersigns in a **web browser** (item 6), and that step needs
nothing else: no network, no program to install. But today the contact also makes a key once, and checks
the record afterwards (steps 4 and 5), and those take the same things as the operator's computer:
items 1 to 4 below, `tet-cli` included.
A browser-only way for the contact's key and check is in the page too (v0, draft, not gated): the
page makes the key and saves `device.key` and `device.pin`, and checks a finished record. It has run
only in headless Chromium under a test; Safari and Firefox have not been tried, and the steps below
still give the terminal way.

**The operator's side** needs items 1 to 5. Today that includes **one build of `tet-cli` from source**
(item 3), which needs Apple's Command Line Tools, the Rust toolchain, the internet and disk space. No
ready-made copy comes with this folder.

**To see what your computer has**, do item 1, then type this line. It looks for each thing below and
prints one line for each, `there:` or `missing:` and how to get it. It changes nothing, installs nothing
and does not go online:

    bash prep/demos/product-folder-v0/check-my-computer.sh

The last line is `Nothing is missing.` when nothing is.

Both computers:

1. **This repository**, as one folder. Open Terminal, type `cd` and a space, drag the repository folder onto
   the Terminal window, and press Return. Then type this line, which checks where the window is:

       test -f tools/machine-notebook/notebook.py && echo "right folder" || echo "wrong folder: be in the repository, the folder that holds prep and tools (this window is in $PWD)"

   It must print `right folder`. If it prints `wrong folder`, do this item again with the folder that
   holds `prep` and `tools`, not the one holding this page. Every command below is typed in that window.
   If you open a new window or tab, do this again there, and type the two `export` lines of items 3 and 4
   again too.
2. **Python 3.** It comes with Apple's Command Line Tools (item 3a). Type `python3 --version`. It must
   print `Python 3.` and a number. If instead a window opens asking to install the command line developer
   tools, those are item 3a: click **Install** there. Nothing is installed with `pip`.
3. **`tet-cli`**, the program that makes and checks signatures. It is built from this repository, once,
   in the repository folder. The build needs four things first:

   a. **Apple's Command Line Tools**: a C compiler and linker (a part of `tet-cli` is written in C).
      To see: `xcode-select -p` prints a folder when they are there, and an error when not. To get them:
      type `xcode-select --install` and click **Install** in the window that opens (a full Xcode from the
      App Store also has them). Their size and install time were not measured here: this Mac had Xcode.
   b. **The Rust toolchain.** To see: `cargo --version` prints `cargo 1.` and a number. To get it: open
      https://rustup.rs in a browser, copy the one line it shows, paste it into Terminal, press Return,
      accept the default, then open a new terminal (and do item 1 again there). It takes 1.4 GB on disk
      (measured here, the stable toolchain).
   c. **The internet**, during the build only: it downloads the Rust toolchain (b) and about 600 parts of
      `tet-cli` (62 MB as downloaded, 0.3 GB unpacked, measured here). Everything after the build works with no network.
   d. **Free disk space: 4 GB.** The build left a `target` folder of 1.5 GB here; with the toolchain and
      the downloaded parts that is 3.2 GB, so 4 GB, rounded up. To see: `df -h .` shows it under `Avail`.

   Then build:

       RISC0_SKIP_BUILD=1 cargo build -p tet-cli --release

   It prints `Compiling` lines for a long time; that is normal. It ends with a line starting `Finished`.
   **Measured here: 5 minutes 14 seconds** from nothing, on a Mac with an Apple M-series chip and 8 cores, its
   parts already downloaded, while other work ran on the same Mac; a slower computer or connection takes
   longer. A later build is quicker. This step needs someone who can install a programming toolchain; if
   that is not you, ask for help with this one step. Then, in every terminal you open:

       export TET_CLI="$PWD/target/release/tet-cli"

   It prints nothing. It only works when the window is in the repository folder (item 1).

4. **The chain name both sides use.** In every terminal you open, also type this line. A new terminal
   window or tab forgets both `export` lines, so type them again there (it is the same on
   both computers; nothing is sent anywhere):

       export TET_CHAIN_ID=product-folder-demo TET_GENESIS_HASH=0x$(printf '%064d' 0)

The operator's computer also needs:

5. **node 20 or later.** Type `node --version`. It must print `v20` or a higher number. To get it: the
   installer marked LTS on https://nodejs.org (open the downloaded file and click through it), then open a
   new terminal. The operator's tool uses it to build the page the contact opens.

The contact's computer also needs:

6. **A web browser.** The page works with no network. It has been run only in Chromium (the engine of
   Chrome and Edge), under a test; Safari and Firefox have not been tried. (node 20, as in
   item 5, only if you countersign in a terminal instead of the browser.)

## The operator: once

Make your own key. It goes in a folder only you can read:

    python3 tools/machine-notebook/notebook.py init --dir ~/record/operator-key

The screen shows one line, `tet-ed25519:` and 64 letters and digits: your key's public id.

Give the contact two files from that folder, `~/record/operator-key/device.pin` (your two public key
ids) and `~/record/operator-key/chain.json`, by a way you both trust (on a USB stick, in person, by email followed by reading the two lines aloud to each other on the phone, or
printed on paper and typed in). Neither holds a
secret. `cat ~/record/operator-key/device.pin` shows the pin's two lines, the ones to read aloud. **Never give anyone `device.key`**: whoever has it can sign as you.

## The contact: once

Make your own key the same way, on your computer:

    python3 tools/machine-notebook/notebook.py init --dir ~/record/contact-key

The screen shows one line, `tet-ed25519:` and 64 letters and digits.

Keep the two files the operator gave you in a folder of their own:

    mkdir -p ~/record/pins

and copy them there. The `device.pin` in your Downloads folder is the operator's; yours stays in
`~/record/contact-key`. If you saved them in your Downloads folder, the commands are:

    cp ~/Downloads/device.pin ~/record/pins/operator.pin
    cp ~/Downloads/chain.json ~/record/pins/chain.json

If your Downloads folder already held a `device.pin`, the browser saves the new one as `device (1).pin`.
Then type that name, in quotes, instead: `cp ~/Downloads/"device (1).pin" ~/record/pins/operator.pin`.
`ls ~/Downloads` shows the names it used.

Give the operator your `~/record/contact-key/device.pin` the same way. The operator keeps it as
`~/record/contact.pin` (from the Downloads folder: `cp ~/Downloads/device.pin ~/record/contact.pin`; if it was saved as
`device (1).pin`, type `cp ~/Downloads/"device (1).pin" ~/record/contact.pin`).
**Never give anyone `device.key`.**

## For each job

### 1. The operator signs the job log

The kit signs its sample job log in one-second pieces, with a key of its own for the job. You sign
alone here; the contact countersigns later, in step 3:

    python3 tools/machine-notebook/notebook.py init --dir ~/record/robot-J-0412
    python3 prep/demos/operator-kit-v0/kit.py make ~/record/pkg-J-0412 --robot-dir ~/record/robot-J-0412

`init` shows one `tet-ed25519:` line. `make` shows three lines:

    made /Users/you/record/pkg-J-0412: 17 chunks signed by the robot's key only, no hand-over, not anchored
      job: J-0412; job.log SHA-256: <64 letters and digits>
      the customer's key enters when the customer countersigns a record of job.log; check this package with --robot-pin alone, ...

(The kit says "customer"; on this page that is the site's contact.)

The job log is now the file `~/record/pkg-J-0412/job.log`. The folder `~/record/pkg-J-0412` stays with
you. The job id and SHA-256 that `make` prints are for checking that folder with `kit.py check`; the
contact does not need them, because the record in step 2 names the log's SHA-256 itself. You do not need
to run `kit.py check` for the steps on this page.

### 2. The operator makes the record for the site

    python3 prep/demos/two-party-v0/countersign/jobrecord.py make ~/record/operator-key \
        ~/record/pkg-J-0412/job.log --summary "job J-0412 tank inspection" --out ~/record/out/J-0412

The screen shows one line:

    made /Users/you/record/out/J-0412: give the folder to the site's contact; they open countersign.html

`make` never writes over a folder. If it shows `make could not run: FileExistsError`, a record for this
job is already in `~/record/out/J-0412`. To make it again (for example to fix the summary), first move
the old one out of the way, then run `make` again:

    mv ~/record/out/J-0412 ~/record/old-J-0412

If the contact already has the old folder, tell them not to use it; they countersign the new one. The
contact moves the old one out of the way before unzipping the new one:
`mv ~/record/from-operator/J-0412 ~/record/old-from-operator-J-0412`.

Send the whole folder `~/record/out/J-0412` to the contact. To send it as a zip file by email, make the
zip file, then attach `~/record/J-0412.zip` to the email (`~` is your home folder; on a Mac,
`/Users/<your name>`):

    cd ~/record/out && zip -r ~/record/J-0412.zip J-0412 && cd -

It prints `adding:` lines and then a folder name; that is normal.

### 3. The contact countersigns, in the browser, offline

First save the email's attachment to your Downloads folder. Put the folder you received at
`~/record/from-operator/J-0412`. If the zip file is in your Downloads folder
(Safari opens a downloaded zip by itself: then move the folder `~/Downloads/J-0412` there with
`mkdir -p ~/record/from-operator && mv ~/Downloads/J-0412 ~/record/from-operator/` instead):

    mkdir -p ~/record/from-operator && unzip ~/Downloads/J-0412.zip -d ~/record/from-operator

It prints `inflating:` lines; that is normal.

Countersign **once**, either in the
browser (below) or in a terminal (after it), not both. Then:

1. Open the file `countersign.html` in that folder in your browser (double-click it, or drag it onto a
   browser window).
2. Under **1. Open the files you were given**, press the file button and choose **every file in the folder** (select all). The page names the files
it needs; the other files in the folder do no harm.
   The page shows `Files read.`, what was agreed (`job J-0412 tank inspection`), the log, the operator's
   two key ids, and `valid` beside each half of the operator's signature (Ed25519 and ML-DSA-44).
   **Compare the two key ids with the ones in `~/record/pins/operator.pin`.** They must be the same.
3. Under **2. Your key**, at **Or load a key file**, choose `~/record/contact-key/device.key`. This file holds your key as 12 words;
   the page reads them and keeps nothing. The page shows `Key loaded.` and your two key ids. Do not use
   **Make a key** here: the operator already has the pin of the key you made in step 4, not of a new one. (On a Mac, the folder starting `~` is your home folder. If the file chooser hides it,
   press Cmd+Shift+G and type `~/record/contact-key`.)
4. Under **3. Countersign**, press **Countersign this record with both halves of my key**. The page shows
   `Countersigned. Save the file below.`
5. Press **Save countersigned.json**. Move the saved file into `~/record/from-operator/J-0412`. The check reads
   any file whose name starts `countersigned` and ends `.json`, so a name your browser changed, such as
   `countersigned (1).json`, still works; keep only one such file in the folder: the one you just saved
   (`ls -t ~/Downloads` lists the newest first).

Or, without a browser, the same code runs in a terminal (it needs node 20 or later):

    node prep/demos/two-party-v0/countersign/countersign_cli.mjs ~/record/from-operator/J-0412 \
        ~/record/contact-key/device.key

It prints nothing when it worked and writes `countersigned.json` into the folder itself (the browser
saves it to Downloads instead). To see that it is there: `ls ~/record/from-operator/J-0412` lists
`countersigned.json`.

Send `~/record/from-operator/J-0412/countersigned.json` back to the operator (attach it to an email, or
on a USB stick).

### 4. Both sides check

The contact:

    python3 prep/demos/two-party-v0/countersign/jobrecord.py check ~/record/from-operator/J-0412 \
        --pin-operator ~/record/pins/operator.pin --pin-contact ~/record/contact-key/device.pin \
        --chain ~/record/pins/chain.json

The operator puts the returned `countersigned.json` into `~/record/out/J-0412` (from the Downloads
folder: `cp ~/Downloads/countersigned.json ~/record/out/J-0412/`; if the browser saved it as
`countersigned (1).json`, type `cp ~/Downloads/"countersigned (1).json" ~/record/out/J-0412/`, which the
check reads just the same; `ls -t ~/Downloads` lists the newest first: take the newest `countersigned`
file, an older one is from another visit), and runs:

    python3 prep/demos/two-party-v0/countersign/jobrecord.py check ~/record/out/J-0412 \
        --pin-operator ~/record/operator-key/device.pin --pin-contact ~/record/contact.pin \
        --chain ~/record/operator-key/chain.json

Find the line starting `VERDICT:`. When it worked, the screen shows, among other lines:

    OPERATOR: signed, both halves: tet-ed25519:... tet-mldsa44:...
    CONTACT: countersigned, both halves: tet-ed25519:... tet-mldsa44:...
    LOG: job.log in the folder is the one signed (SHA-256 ...)
    VERDICT: both keys signed this record (the operator's and the contact's)

When it did not, the line is `VERDICT: problems found`, and each line under it names one problem. The
usual ones:

- `log: job.log in the folder is not the one signed: its SHA-256 differs`: the log was changed after the
  operator signed it.
- `contact: signed by tet-ed25519:... tet-mldsa44:..., not --pin-contact`: someone other than the contact
  countersigned.
- `contact: not countersigned: no countersigned.json in the folder`: the saved file is missing or has
  another name.
- `operator: the record names tet-ed25519:... as its operator; this key is not the one you were given by
  the operator (tet-ed25519:... in --pin-operator): stop, ask them`: the record's operator is not the one
  in the pin you gave. Either the pin is the wrong one (for example your own `device.pin` instead of
  `~/record/pins/operator.pin`) or someone else made the record. Check that you gave the right file; if
  you did, do not use the record, and ask the operator, by the way you got their pin.

If the top line is `NOT CHECKED:`, nothing was checked. If it reads `NOT CHECKED: expected the record
folder, the one that holds record.bin ...; got <folder>, which ...`, the folder you gave is not the record
folder: it names the folder you gave and what is wrong with it (it does not exist, it is the zip file,
or it holds no `record.bin`), and, when the record folder is one level inside it, names that one. Give
the folder that holds `record.bin`: for the contact `~/record/from-operator/J-0412`, for the operator
`~/record/out/J-0412`. The other usual one is
`NOT CHECKED: --pin-operator: is inside the folder being checked; give a copy kept outside it`: a pin or
`chain.json` you gave is in the record folder itself, so the folder would be vouching for itself. Give the
copy in `~/record/pins` (the contact) or `~/record/operator-key` (the operator), as in the commands above.
A line `FROM: the pins and the chain came from outside this folder` means all three files you gave were
outside it.

Opening the page a second time on a folder that already holds `countersigned.json` shows
`this record is already countersigned by ...; it is not signed twice`, and nothing is signed.

### 5. The console (the contact)

The console's receiver's page shows the same check as a web page on your own computer:

    python3 prep/demos/console-v0/console.py --receive ~/record/from-operator/J-0412 \
        --pin-operator ~/record/pins/operator.pin --pin-contact ~/record/contact-key/device.pin \
        --chain ~/record/pins/chain.json

It prints a line `open http://127.0.0.1:` and more. Copy the whole address, from `http` to the end of the
line, everything after the `?` too, and open it in your browser. When
it worked, the page shows "Both keys signed this record: the operator's and the site contact's."
If the console stops at once with
`... must be kept outside the folder it checks`, a pin or `chain.json` you gave is inside the record
folder; give the copies in `~/record/pins`. If the page says "This is not a hand-over folder.", the
folder you gave is not the record folder (the console does not yet say which one it wanted): give the one
that holds `record.bin`, `~/record/from-operator/J-0412`. If it stops at once with `--receive: give a
folder`, the folder you typed is not there: check its name against `ls ~/record/from-operator`. The
terminal stays busy while the console runs; when you are done, click the Terminal window and press Ctrl+C (hold the Control key and press C) to stop
the console. To type other commands while it runs, open a new window and do item 1 again there.

## What the record does not show

- That the work was done, or done well, or that the log is complete or true. Only that these bytes were
  signed by these keys.
- When anything was signed. The record holds no date.
- Who holds each key. That is why each side gets the other's `device.pin` another way, and compares.
- That the contact read the log.
- Anything on a chain. Nothing is anchored in this version; anchoring is planned, not built.
