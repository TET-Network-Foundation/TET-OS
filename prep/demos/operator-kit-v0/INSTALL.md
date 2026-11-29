# Operator kit: install and use (for a firm with no engineer)

This page is for the person who runs the robot's jobs and the person at the site who receives them.
It tells you what to get, the three commands, what each one prints when it works and when it does not,
and what the record does NOT show. The longer story is in `README.md` next to this file.

**Read this first.**

- This is a sketch, not a product you can rely on yet. Keys are test keys.
- **In this version the kit signs only its own made-up job log** (job `J-0412`, a tank inspection that
  never happened). It cannot take your robot's log yet. Use it to learn the steps and to see what a
  record and its check look like, not to record a real job.
- The site's side does not countersign in a browser in this version. `make` signs both sides on the
  operator's machine, so the site's key file has to be on that machine.
- Nothing is put on a chain. The record says so itself.

## What to get

1. **This repository**, as one folder. The kit uses four parts of it, and they must stay where they are:
   `prep/demos/operator-kit-v0/` (this kit), `prep/demos/two-party-v0/`, `prep/demos/tetcli_path.py`
   and `tools/machine-notebook/`.
2. **Python 3**, which macOS and most Linux systems already have. Type `python3 --version` in a terminal;
   if it prints a version, you have it. Nothing needs to be installed with `pip`.
3. **`tet-cli`**, the program that makes and checks the signatures. No ready-made copy comes with the kit:
   it is built from this repository, which needs the Rust toolchain (from rustup.rs) and one command,
   run in the repository folder:

       RISC0_SKIP_BUILD=1 cargo build -p tet-cli --release

   It takes a few minutes. Then tell the kit where it is, in every terminal you use:

       export TET_CLI="$PWD/target/release/tet-cli"

Run every command below from the repository folder.

## Once: the site's key

The site makes its key once (the robot gets a new one for each job, in step 1). The command makes a key, keeps it in a file only you can read, and prints
the key's public id:

    export TET_CHAIN_ID=kit-demo TET_GENESIS_HASH=$(printf '%064d' 0)
    python3 tools/machine-notebook/notebook.py init --dir ~/kit/customer-keys

Each side hands the other its **pin**: the file `device.pin` in its folder. A pin is public (two key ids,
no secret). Keep the pins you receive in a folder of their own, not inside any package:

    mkdir -p ~/kit/pins
    cp ~/kit/customer-keys/device.pin ~/kit/pins/customer.pin

Never send `device.key`. Anyone who has it can sign as you.

## The three commands, for each job

**1. A fresh robot folder for the job.** One folder holds one job:

    python3 tools/machine-notebook/notebook.py init --dir ~/kit/robot-J-0412
    cp ~/kit/robot-J-0412/device.pin ~/kit/pins/robot.pin

Works: it prints one line, `tet-ed25519:` and 64 letters and digits (the robot key's public id).
Does not work: `error: .../device.key exists; refusing to replace a device key` means that folder was made already; pick a new name.

**2. Make the record** (the operator):

    python3 prep/demos/operator-kit-v0/kit.py make ~/kit/pkg-J-0412 \
        --robot-dir ~/kit/robot-J-0412 --customer-key ~/kit/customer-keys/device.key

Works: it prints

    made /Users/you/kit/pkg-J-0412: 17 chunks signed, hand-over signed by both sides, not anchored
      job: J-0412; job.log SHA-256: <64 letters and digits>
      give these two to the customer with the package; they check it with --expect-job J-0412 --expect-log-sha256 <the same 64>

Send the folder `pkg-J-0412` to the site, and send the job id and the SHA-256 by a second way (an email,
a message, a printed sheet), so the site can check that the folder is the job they agreed.

Does not work: it prints one line starting `make:` and makes nothing. The usual ones:
- `robot folder ...: already holds records` — that folder was used for a job already; do step 1 again
  with a new folder name.
- `key file ...: mode 0644 is wider than 0600; chmod 600 it` — the key file can be read by others; run
  the `chmod 600` it names.
- `... exists; make writes a new folder` — pick a new package name.
- `job.log: line N ...; make signs nothing the check would refuse` — the log breaks a rule the check
  applies (see below); nothing was signed.

**3. Check the record** (the site, or anyone, later):

    python3 prep/demos/operator-kit-v0/kit.py check ~/kit/pkg-J-0412 \
        --robot-pin ~/kit/pins/robot.pin --customer-pin ~/kit/pins/customer.pin \
        --expect-job J-0412 --expect-log-sha256 <the 64 you were sent>

Works: the first line is `VALID`. Under `FOR:` it lists what it checked the folder for: the job, the
SHA-256 of `job.log`, the log root, the number of chunks, and both key ids from the pins you gave. With
both `--expect-` options, the job and SHA-256 lines end in `(matches ...)`. Then a `CHAIN: not anchored`
line, and two lists: what this shows and what it does not show. It ends with exit code 0.

Does not work: the first line is `INVALID`, each line under it names one problem, and the exit code is 1.
The usual ones:
- `expected job J-0412 (--expect-job), but this package is job J-0413` — the folder is a record of
  another job. Do not accept it as this one.
- `chunk N: the bytes in job.log differ from the signed hash` — the log was changed after it was signed.
- `robot log: record 1: key: signed by tet-ed25519:..., not this device's ...` — the pins do not match the
  keys that signed (or `--robot-pin` and `--customer-pin` were swapped).
- `pins: no --robot-pin and no --customer-pin given` — give both pins, from your own folder, never from
  inside the package.
- `job.log: line N holds U+000D CR (carriage return) ...` — the log holds a character the check refuses
  (Windows line ends, a hidden control character). The check refuses it even if it is honest.

Read the verdict from the first line only. An INVALID report also holds the words "What a VALID would
show", so searching the report for the word VALID finds it in an INVALID one too.

## What the record does NOT show

- **That the job happened**, or that any line of the log is true. Only that these bytes were signed by
  these keys.
- **When** anything happened. The times are the robot's own clock and the signing machine's clock.
- **That this is the job you agreed**, unless you give `--expect-job` and `--expect-log-sha256`. Without
  them, compare the `FOR:` lines with your own record yourself: a record of another job signed by the same
  two keys also says `VALID`.
- **That it is the only record of the job.** The same two keys can sign a second, different hand-over of
  the same job, and it would also say `VALID`.
- **Who holds the keys**, or that the site is a different company from the operator. In this version
  one machine signs both sides.
- **That the pins are right.** The check trusts the pin files you give it. Get each pin from its owner,
  by a way you trust.
- **Anything on a chain.** Nothing is anchored in this version.
- That two records of one job are the same bytes: every `make` signs again with a new random value.
- That a long honest log will pass: a line over 1024 bytes, a log over 1 MiB, or more than 53 chunks is
  refused.
