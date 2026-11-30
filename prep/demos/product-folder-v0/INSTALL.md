# Steps

Each step says whose it is, and what the screen shows when it worked. A line starting `NOT DONE:` says
what is wrong and what to do; fix that one thing and type the same command again. When the line names
`~/record/problem.txt`, that file holds the words of the tool underneath: send it to us.

**1. Open Terminal in this folder (operator).** Unzip the folder anywhere in your home folder. In Finder, right-click
the folder `tet-record-v0` and choose **New Terminal at Folder** (or open Terminal and type `cd `, drag
the folder into the window, press Return). Then paste this line and press Return:

       test -f tools/machine-notebook/notebook.py && echo "right folder" || echo "wrong folder: be in tet-record-v0, the folder that holds prep and tools (this window is in $PWD)"

   It prints `right folder`.

**2. Check the computer (operator, optional).** `bash prep/demos/product-folder-v0/check-my-computer.sh`
prints `there:` or `missing:` for each thing needed (node 20 or later among them), and how to get what is missing.

**3. Check tet-cli, once (operator).**

       cd prep/demos/product-folder-v0 && bash check-download.sh tet-cli-macos-arm64 SHA256SUMS; cd -

   It prints `OK: tet-cli-macos-arm64 matches the SHA-256 in SHA256SUMS`. That file came in this zip, so this
   shows only that the zip arrived whole: compare the SHA-256 it prints with the one we gave you
   another way (by message, not inside this zip). Do not go on after `NOT OK`.

**4. Start (operator, once).** `python3 prep/demos/product-folder-v0/tet_operator.py start`
   The first time, macOS stops tet-cli: follow `FIRST-RUN-ON-A-MAC.md`, then type it again. It prints
   `made your key in ~/record/operator-key` and your pin, two lines. Give the contact your pin
   (the file `~/record/operator-key/device.pin`). For their own check (step 8) they also need
   `~/record/operator-key/chain.json`; start says so too.

**5. Record (operator).** `python3 prep/demos/product-folder-v0/tet_operator.py record <log file>`
   (drag the log file into the window to type its path). Any file up to 64 MiB is taken and signed as its
   bytes; with `--own-log`, text, CSV, JSON lines and PX4 ULog are also read by their shape, and anything
   else (MCAP included) is signed as bytes only. It asks for the job, the robot and the site,
   then prints `made …/to-send/<log>.record` and says to send that whole folder.

**6. Send (operator).** Zip that folder and email it, or use a USB stick.

**7. Countersign (contact).** Unzip it and open `countersign.html` in your browser. Under 1 choose every
   other file in the folder. Under 2 press **Make a key** and save both `device.key` (secret, keep it)
   and `device.pin`. Compare the operator's pin the page shows with the one you were given. Under 3
   press **Countersign**, and save `countersigned.json`. Send it and your `device.pin` back.

**8. Check (contact, optional).** Under 4 in the same page, choose the folder's files, the operator's
   pin and chain file you were given, and your own `device.pin`; press **Check**.

**9. Check (operator).** Put `countersigned.json` into the record folder, then:

       python3 prep/demos/product-folder-v0/tet_operator.py check ~/record/to-send/<log>.record --contact-pin <their device.pin>

   It prints the verdict, where the pins came from, and what the record does not show.

If a step prints something this page does not explain, send us that line. Nothing was sent anywhere.
