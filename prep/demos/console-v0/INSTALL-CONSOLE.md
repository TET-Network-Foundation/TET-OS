# The console for your office: job records

This page is for the person in the office who keeps the job records. You do not need to be an engineer.
Steps 1, 2 and 4 under "What you need" are done once (someone who set up the kit for you can do them).
Step 3 is typed in every Terminal window you open. After that, each day, you open Terminal in the top
folder, type the two lines of step 3, and start the console.

The console runs on your own computer. It listens only on this computer (127.0.0.1), needs no account
and no internet, and loads nothing from any other place.

## What you need (once)

Every command on this page is typed in one Terminal window, in the top folder of the repository copy
(step 1): the folder that holds `README.md`, `Cargo.toml` and the folders `prep` and `tools`. To go there,
type `cd ` (with a space), drag that folder onto the Terminal window, and press Return. Keep that window
open for every step below; if you open another one, go to the folder and type the two lines of step 3
again.

1. **This folder of programs** (a copy of the TET repository) on the computer, with `python3` on it. A Mac
   has it: type `python3 --version`; it must print `Python 3.` and a number.
2. **tet-cli**, the program that makes and checks signatures. If whoever set up your kit gave you one,
   note where it is. Otherwise it is built once from this folder with the Rust toolchain (from
   rustup.rs): `RISC0_SKIP_BUILD=1 cargo build -p tet-cli --release`. That takes a few minutes and ends
   with a line starting `Finished`; tet-cli is then `target/release/tet-cli` in this folder.
3. **Two lines in every Terminal window you open** (a new window or tab forgets them; type them again).
   The chain line must be the same one the site uses; if your kit came with one, use that one. If you
   have none yet, use it as written here:

       export TET_CLI="$PWD/target/release/tet-cli"
       export TET_CHAIN_ID=product-folder-demo TET_GENESIS_HASH=0x$(printf '%064d' 0)

   If your tet-cli is somewhere else, put its path after `TET_CLI=` instead.
4. **Your notebook folder**: your firm's own key. If your kit has made one, use that folder. If not, make
   it once:

       python3 tools/machine-notebook/notebook.py init --dir ~/record/operator-key

   The screen shows one line, `tet-ed25519:` and 64 letters and digits: your key's public id. The console
   reads only two files in that folder, `device.pin` (your two key ids, which are public) and
   `chain.json`. It never opens `device.key`, which is your private key. **Never give anyone
   `device.key`**: whoever has it can sign as you.

## A record to see (if you have none yet)

A record is made from a job's log with one command. To try the console with a log of your own:

    mkdir -p ~/TET-console/records
    printf 't=0 start job J-0412\nt=1 box 7 placed on shelf 3\n' > ~/record-J-0412.log
    python3 prep/demos/two-party-v0/countersign/jobrecord.py make ~/record/operator-key \
        ~/record-J-0412.log --summary "job J-0412 box 7 placed" --out ~/TET-console/records/J-0412

The screen shows one line starting `made`. The folder `~/TET-console/records/J-0412` is now one row in
the console, **Signed by us only: waiting for the site**, until the site's `countersigned.json` is in it.
(`~` is your home folder; on a Mac, `/Users/<your name>`.)

## Start it (every day, one command)

Open Terminal, go to the top of this folder, and type (with your own paths):

    python3 prep/demos/console-v0/console.py --notebook ~/record/operator-key

(with your own notebook folder after `--notebook`, if it is not `~/record/operator-key`).

It prints one line starting `open http://127.0.0.1:8770/?t=`. Open that whole address in a browser on
the same computer, then click **Job records** at the top. To stop the console, press Ctrl-C in Terminal.

Put the record folders the kit made (`jobrecord.py make ... --out <folder>`) into
`~/TET-console/records/` (the console makes that folder the first time it starts). When the site sends back `countersigned.json`, put it into that job's folder.

## The list

Every job record folder is one row, oldest first. The state in each row comes from the record checker
(`jobrecord.py check`), run on this computer when the page loads, against **your** two key ids. The
console does not read a record itself.

| State | What it means | What to do |
|---|---|---|
| **Countersigned by the site** | Your key and the site's key both signed this record, and the log in the folder is the one signed. | Nothing. You can file it. |
| **Signed by us only: waiting for the site** | Your key signed it. There is no `countersigned.json` in the folder yet. | Send the folder to the site's contact again, or ask them for `countersigned.json` and put it in the folder. |
| **Refused** | The checker found a problem. Its own words are in the **Why** column (for example: the log was changed after signing, or the record was signed by a key that is not yours). | Do not hand this folder to anyone as proof. Find the original folder the kit made. If you cannot tell why, ask whoever set up the kit, and show them the **Why** text. |
| **Cannot be read** | The checker could not read the record (a file is missing or damaged), or it could not run at all (for example, tet-cli is missing). The reason is in **Why**. | If the reason names a file, the folder is damaged: find the original. If it says the check could not run, the problem is on this computer, not in the folder: check the tet-cli path in your start command. |

Tick **Not yet countersigned** to see only the records waiting for the site. The number next to it is
how many there are. Press **Look again** after you add or change folders.

The **Date** column is the date this computer gives the record file. The record itself holds no date, so
this date is not signed and not checked.

The list shows at most 200 records at a time (the oldest ones) and says so when there are more.

## Filing

**File the countersigned records** moves each countersigned record that is not filed yet into

    records/filed/site-<the first 16 characters of the site's key>/<year-month>/<the folder's name>

- Each record is checked again at the moment it is filed. Only records the checker reads as
  countersigned move. Records in any other state stay where they are.
- A move does not change any file. The console reads each file to take the SHA-256 of every file before and after
  and prints the result. You will see a line such as
  `moved job-12 -> filed/site-2ed86b9a8eabdec1/2026-11/job-12 (7 files, every SHA-256 the same)`.
  The same line appears in the Terminal window.
- If a folder of the same name is already filed there, nothing is moved, and the page says so.
- Nothing is moved through a link, into another record folder, or out of the records folder: if any folder
  on the way (`filed`, the site folder, the month folder) is a link, a file or a record, that record stays
  where it is and the page names the folder. A record folder holding anything but plain files and folders
  (for example a link to a device), or a folder that cannot be read, stays too. If one of your record
  folders is itself named `filed` (in any capitals), nothing can be filed until you rename it; the page
  says so for every record. One press checks at most 200 records.
- After each press the page lists every record it saw: `moved ...` for each one filed, `left <folder>: <why>`
  for each one that stays (for a refused or unreadable record, the reason the list shows: the checker's,
  or the console's own when the check could not run or the folder's name cannot be passed on; for one waiting
  for the site, its state, for example `left J-0412: Signed by us only: waiting for the site`), and `not reached: <n> more records` when there
  were more than one press checks. It says "Nothing to file" only when there is no record outside `filed/`.
- Filing is a convenience of this computer, not part of the record. "Site" is the site contact's key, not
  the site's name: the record holds no place. Each contact's key gets its own folder.
- You can give a site key a label of your own: in the list, under a countersigned record's site key,
  click **Give a label**. From then on that site's records are filed in `records/filed/<your label>/...`.
  The label is kept only on this computer (`labels.json` in your console folder). It is not signed and
  it is never shown in place of the key: the row shows "Site key (signed)" and "Your own label (not
  signed)" on separate lines. Two keys cannot have the same label. A label may not be `filed` or start
  with `site-`, and may not hold `/`, `\` or `:`. Records filed before you gave or changed a label stay
  where they are. If `labels.json` cannot be read, nothing is filed and nothing is written over it. A label's folder holds a small file, `.site-key`, naming the key it was made for; a record of another
  key is never filed into it.
- "Month" is the date this computer gives `countersigned.json` (a copy or a restore can change it).
  It is not signed.

## The key sheet

Click **Key sheet** at the top. You get one page to print (File, Print in your browser) and hand to each
site. It shows your two key ids, exactly as the tools write them, the date the page was made, and this
sentence for the site:

> On the countersign page, under "Who signed it first", you see two key ids. Compare them with the two
> lines on this sheet, every character. If any character differs, do not countersign; call us on a
> number you already have.

The sheet holds public key ids only: no private key, no words, nothing that can sign.

To print your firm's name on the sheet, type it in the box at the bottom of the list page before you
click **Key sheet**. It is printed below the key ids as "Name as written by the holder of this key". It
is not signed, and nothing checks it. The sheet comes in the language the list page is in.

## The site's check, from one folder

The site can check a record on its own computer, without the list. That computer needs steps 1 to 3
of "What you need" first (the copy of the repository, tet-cli, and the two lines of step 3, typed in
that Terminal window); step 4 is not needed, because the site's check uses no notebook. Then, in the
top folder:

    python3 prep/demos/console-v0/console.py --receive <the record folder> \
        --pin-operator <your device.pin> --pin-contact <their own device.pin> --chain <your chain.json>

**Their own device.pin** is a text file of two lines, the site key's two ids (`tet-ed25519:...`, then
`tet-mldsa44:...`). A site that countersigned in the browser page has no such file yet, and makes it
one of two ways, outside the record folder:

- **If it loaded a 12-word key file in the page**, from that file (this needs `node`; a Mac does not
  have it until it is installed from nodejs.org):

      node prep/demos/two-party-v0/countersign/countersign_cli.mjs --pin <their key file> > ~/site-device.pin

- **If it made the key in the page**, from the page, before it is closed: a key made there is for that
  visit only and is gone when the page closes. After the key is made the page shows "Your key ids: ...
  and ...". Type the two ids into a text file, `~/site-device.pin`, the `tet-ed25519:` one on the first
  line and the `tet-mldsa44:` one on the second. Do not copy them out of `countersigned.json`: that file
  is part of what is checked, so its ids are not a pin from outside.

Then give `~/site-device.pin` as `--pin-contact`.

Give the site your `device.pin` and `chain.json` some other way than inside the record folder (on the
key sheet, by email, on a USB stick). The page then shows "Both keys signed this record", "Signed by
the operator only", or the checker's reason. The three go together, and none of them may be inside the record folder. Without them the check still runs, but on the
keys inside the folder. Where the keys came from is shown in the checker's own words, as its `FROM:` line
printed it; the console adds no judgement of its own.

## What the console does not show

- That the work was done, or that the log is complete or true.
- Who holds a key: a key id is a number. That it belongs to the site's contact is something you know
  because you gave them the folder and they gave it back.
- When anything was signed: the record holds no date.

## Not done yet

- The job records page, the key sheet and the receiver's page are in English and Japanese. The
  checker's own lines (the reasons, and the checker's full answer) stay in English.
- The console runs from a copy of the repository with tet-cli; there is no installer.
