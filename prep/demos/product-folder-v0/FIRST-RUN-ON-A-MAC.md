# The first run on a Mac

tet-cli (the file `tet-cli-macos-arm64` in `prep/demos/product-folder-v0`) is not signed or notarised by
Apple. When the folder came through a web browser or email, macOS marks it as downloaded. The first time
`start` runs tet-cli, macOS stops it. Allow it **only after step 3 of `INSTALL.md` printed `OK`**.

## What you see

`start` first prints one line saying it is checking that tet-cli runs, and that macOS may hold it or
stop it. It gives tet-cli 10 seconds to answer. Then one of two things happens.

If macOS holds tet-cli and it does not answer in those 10 seconds, Terminal prints:

    NOT DONE: tet-cli did not answer (macOS may be holding or blocking it the first time it runs): FIRST-RUN-ON-A-MAC.md says what to click; then run the same command again.

If macOS stops tet-cli at once, Terminal prints:

    NOT DONE: the key could not be made; nothing to undo. If macOS showed a window about tet-cli, FIRST-RUN-ON-A-MAC.md says what to click; then run start again. If it says the same, its own words are in ~/record/problem.txt: send us that file.

and macOS should open a window (we have not seen it ourselves; see the end of this page):

> **"tet-cli-macos-arm64" Not Opened**
> Apple could not verify "tet-cli-macos-arm64" is free of malware that may harm your Mac or compromise your privacy.

with the buttons **Done** and **Move to Trash**. Click **Done**. Do not click Move to Trash.

## The Settings way (macOS 15 and later; works on older ones too)

1. Open the Apple menu, **System Settings**, then **Privacy & Security** in the sidebar.
2. Scroll down to **Security**. There is a line: *"tet-cli-macos-arm64" was blocked to protect your Mac.*
3. Click **Open Anyway** beside it, and confirm with your password or Touch ID.
4. In Terminal, type the same `start` command again. macOS asks once more: click **Open Anyway**.

macOS keeps the line from step 2 for about an hour after it blocked the file. If it is gone, run `start`
again and go straight to Settings.

## The Finder way (macOS 14 and earlier only)

1. In Finder, open the folder `prep/demos/product-folder-v0` inside `tet-record-v0`.
2. Hold **Control** and click `tet-cli-macos-arm64`, then choose **Open**.
3. The window now has an **Open** button: click it. A Terminal window opens and closes; that is all it does.
4. Type the `start` command again.

On macOS 15 and later, Control-click and Open shows the same window as above, with no Open button. Use
the Settings way.

## After that

macOS remembers the choice for this file. A new copy of the folder asks again.

## What we have and have not seen

Seen on 2026-11-30, on macOS 26.3.1 (Apple silicon), on a copy of this tet-cli given the download mark by hand
(`xattr -w com.apple.quarantine`; a file built on the same Mac has no mark, so macOS never stops it there):
`spctl --assess` said `rejected`. What happened next differed between runs:

- In 3 of 3 runs on the same day, macOS killed tet-cli (exit 137) after 2 to 6 seconds, and `start` printed
  "the key could not be made". It did not end at once, as an earlier version of this page said.
- In 2 of 3 runs of an earlier check, tet-cli gave no answer at all and `start` waited 120 seconds in
  silence before it stopped. `start` now gives up after 10 seconds and prints "tet-cli did not answer".
  That 10-second stop was tested with a stand-in tet-cli that never answers, not with macOS holding it.

Once the mark was gone, the same `start` made the key.

Not seen: the window itself and the clicks in Settings. The window's wording and the steps are Apple's as
described for macOS 15; nobody has watched them happen with this file, and other versions word them differently.
