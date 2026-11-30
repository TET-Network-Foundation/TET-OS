# A ready-made tet-cli (planned, draft v0)

This folder is for a ready-made `tet-cli`, so that a firm does not have to build it from source.
Nothing here is released or published yet. The binaries are made by the workflow
`.github/workflows/prebuilt-tet-cli.yml`, which someone starts by hand; it keeps them as artifacts of
that run, and that workflow has not been run yet.

Building from source stays possible: `cargo build -p tet-cli --release --locked`.

## Check the file before you run it

You get two things from the same place: the file (`tet-cli-macos-arm64` for Apple silicon, or
`tet-cli-macos-x86_64` for an Intel Mac) and its published SHA-256 (a line of 64 characters, or a
file ending in `.sha256`). In Terminal, in the folder that holds both:

    bash check-download.sh tet-cli-macos-arm64 tet-cli-macos-arm64.sha256

It prints `OK: ...` when the file matches, and one sentence starting `NOT OK:` when it does not, or
when it could not check. Do not run the file after a `NOT OK`. The check reads the file and never
runs it. It does not need the internet.

A match shows only that you have the file whose SHA-256 was published. It does not show who built it,
or that the program does what it says. That depends on where you got the SHA-256 from: take it from a
different place than the file if you can (for example the cover note, if the file came by USB).

## What it does not do yet, and what you will see

**Not signed or notarised by Apple.** The binaries carry no Apple Developer ID, and Apple has not
checked them. If the file came through a web browser, macOS marks it, and the first time you run it
macOS stops it. On macOS 15 and later the window says Apple could not verify that "tet-cli" is free of malware,
with the buttons **Done** and **Move to Trash**. Click **Done**. Then, only if `check-download.sh`
printed `OK`: open System Settings, Privacy & Security, scroll to the line about "tet-cli", click
**Open Anyway**, and run it again. macOS asks once more; choose **Open Anyway**. These words and steps come
from Apple's behaviour as described for macOS 15; nobody has watched them happen with this file, and
older versions word it differently. A file copied from
a USB stick or with `cp` is usually not marked, and then no window appears. Whether to get an Apple
Developer ID for this is a decision that has not been made.

**The run's artifact is a zip.** GitHub hands the artifact over as a zip file, and unzipping it can
drop the permission to run it. If Terminal says `permission denied`, run `chmod +x tet-cli-macos-arm64`
once. Downloading an artifact needs a GitHub sign-in to this repository. How a firm would get the file
without one (with the product folder, or published elsewhere) is not decided.

**A rebuild may not give the same bytes.** Measured on 2026-11-30: two release builds of the same
commit on one Apple-silicon Mac (Rust 1.94.1, `--locked`, from the same folder, into two different
`target` folders) gave the same SHA-256, byte for byte. That is one machine only. The binary holds the
paths of the folders it was built from (the source folder and Cargo's download folder in the
builder's home), so a build on another computer, or in another folder, will most likely give
different bytes, and the SHA-256 of your own build will then not match the published one. This was not
measured across machines. So the workflow does not rely on the bytes: it checks what the binary does
(next section).

**Only macOS.** Windows and Linux binaries are not made. The Intel build is made on an Apple-silicon
machine and checked there under Rosetta, not on an Intel Mac. Neither build has been run on a firm's
computer.

## What the workflow checks

For each binary, before it is kept: it was built with Rust 1.94.1 and `--locked` (the build stops if
`Cargo.lock` would change); it signs the repository's test payloads with the same bytes as the
agent SDK, verifies them, and refuses a payload from another chain and a payload with a byte added
(`tet-cli/scripts/agent_cli_interop.sh`); and `check-download.sh` accepts it against the SHA-256 the
run printed. The SHA-256 is written in the run's summary, beside the commit and the Rust version.

## Files

- `check-download.sh`: the check above.
- `check-download.test.sh`: its tests (a changed byte, a missing or malformed SHA-256, a missing or
  empty file are each refused with their own sentence). CI runs them.
