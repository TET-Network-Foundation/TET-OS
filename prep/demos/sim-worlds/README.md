Simulation: no robot moved. Design sketch: not a format.

# Sim worlds: a physics core and one world, Door 3

Local only, throwaway. There is no real robot, no real door and no real building. Test keys on a
made-up chain: made and kept in software, in this simulation. No real device holds them. Nothing is
sent anywhere.

## Status: the log is committed and pinned

`fixtures/door3-seed7/` holds one run of the Door 3 world, made in two places:

- `sim.jsonl` (the simulator's log, 485,485 bytes, 903 lines) and `geoms.json` were written by
  `simrun.py --world door3 --seed 7` on Linux x86_64 with Python 3.13.18 and MuJoCo 4.0.1, drawing
  off-screen. Two runs there wrote the same `sim.jsonl`, byte for byte, and the same `geoms.json`. The
  byte-for-byte repeat is claimed only on that platform.
- `permit.json` and `record/` were made on a Mac, without the simulator, by `permit.py --out`: the same
  two requests at door 3 (one recorded, then one refused), through the same two notebooks. The
  log holds no key id, signature, record hash or permit id, only the words of each event
  (`ask 1: door 3 opens`, `ask 2: door 3 stays closed, request refused`), so nothing in it has to agree
  with this material.

The permit's material does not repeat: every run makes a new permit id and new test keys. Only the log
is pinned: its sha256 is `PINNED_LOG_SHA256` in `test_simworlds.py`. The record material is not pinned;
it is checked again every time the page is built (below).

`record/` holds what a third party needs to check the permit's record again, and nothing more: the
accepted record's bytes (`accepted.record.bin`), both sides' full signatures (`accepted.sig.D.json`,
`accepted.sig.R.json`), both pins as held outside the notebooks (`D.pin`, `R.pin`), both notebooks'
exports (`export-D/`, `export-R/`, made by `notebook.py export`, which leaves the device key out), and
the refused second record with its two signatures (`refused.*`). A test walks the folder and fails if a
file holds the text "PRIVATE KEY" or "TET_MNEMONIC", or is named `device.key`, `device.head` or
`device.keyid`; that is all it looks for.

Where the tests ran: on the Linux machine, 25 tests of the version before the log was committed,
all ok (Fixture, Permit, Page, seven PageInBrowser tests, and the Simulator test). Everything added
since, including the record checks, ran only on a Mac (Python 3.14) without MuJoCo. The Simulator test
(there is one), which runs the simulator again and compares the log with the committed one, ran only on
the Linux machine, before `simrun.py` was changed to write `record/`; the lines that write the log were
not changed. On the Mac it is skipped, and says why: MuJoCo is not installed there. CI runs none of these
tests.

## What it is

One core and one world.

- `worlds/door3.xml`: a MuJoCo model built from plain shapes, to scale. Hallway B, 12 m by 2 m, with
  three doors; door 3 hangs on a hinge and has an actuator (a position servo with a force limit). R-2, a
  delivery robot on two driven wheels (differential drive) and two ball casters, with a tray that tilts.
  A parcel on the tray. R-2 is our own plain design.
- `simrun.py`: loads the world, runs the episode with a fixed time step (0.002 s) and a fixed seed, and
  writes the simulator's log, `sim.jsonl`. Line 1 is a header: the model file's sha256, the time step,
  the seed and the MuJoCo version. Then a row every 0.05 s of simulation time: seconds since the start of
  the run, R-2's position and heading, every joint's angle, velocity and actuator force, every contact
  with its normal force, and the parcel's position. A row where something happened carries `event`; so
  does the last row, written when the episode stops, off the 0.05 s grid (`"event": "run ends"`).
- `permit.py`: the one-time permit. Two notebooks: R (R-2, the operator's side) and D (door 3's
  controller, the building's side). D holds one permit, "open door 3 once". The record is made, checked
  and signed by both sides with the two-party sketch in `../two-party-v0`, brought in unchanged, with the
  same calls the home permit scene makes. In the simulation the door's actuator gets its target only when
  D's notebook wrote that record. A second request with the same permit is refused by D's notebook.
- `simsign.py`: signs the log in chunks of about one second through the machine notebook, and checks a
  copy offline. It is the PX4 demo's signer and checker (`../robot-sim/px4/ulogsign.py`), imported and
  reused: the notebook call, the private copy of the folder checked, the record reads and the reading of
  `notebook.py verify` are that file's. Only the cutting differs (at line boundaries, not ULog messages)
  and the record line's unit (`simlog-chunk`, same grammar as `ulog-chunk`). The check says VALID or
  INVALID, and for each chunk `checked` or `refused` with its reason.
- `build.py`: signs the log with R-2's log notebook, a new test key made for that build (so the log is
  signed when the page is built, not while the simulator ran), checks it, and checks three damaged copies
  (one sample changed; the middle chunk dropped; two chunks swapped). Then it runs the two-party sketch's
  own check (`twoparty.check`, through `notebook.py` and tet-cli) on `record/`, and writes that check's
  verdict lines and problems, and the seals of the signatures it has just checked, into
  `out/door3.json`. Nothing the run stored about a check is copied. The page's box for that check shows
  only the check's lines and fields read from the signed record bytes: its summary, its permit and which
  party holds it, and each party's seals under the letter the record gives that party. The run's own
  labels (its names for the pin files, the second request's refusal text) sit outside the box, marked as
  not covered; `permit.json`'s request text is not shown. With material missing, the box says "not
  checked here" and what is missing, and "What the check judges" does not name the record's signatures.
- `page.html`: a 3D view of hallway B with the three.js vendored in `../robot-sim/px4/vendor/three`,
  replaying only rows that the check marked checked, and panels with every number. The view's motion
  and the simulator's numbers in the replay panel come only from checked chunks and the chunk rows are
  the log check's own result; the shapes in the view, and where they sit before they move, come from the
  run's `geoms.json`, which no check on the page covers; the permit row's record number comes from the check of the permit's record, not from the
  log. The page says this in its first section, and the record box links to the pins line. Three buttons show
  the damaged copies and which chunk reads INVALID and why. Three camera buttons: the hallway close, a
  view that follows R-2, and a fixed view at door 3. The panel keeps the last event, with its time, until
  the next one.
- `page_check.mjs`: opens the page in a headless Chromium, served on 127.0.0.1 only, and reports what it
  saw (script errors, console errors, requests that leave 127.0.0.1, and a coarse picture of each
  camera view, so the test can tell that the three views differ); the `PageInBrowser` tests read that report. It installs nothing: it uses a `playwright-core`
  already on the machine (`PLAYWRIGHT_CORE`) and that one's cached full Chromium. Without one, those
  tests skip and say why. CI does not run them.

## The episode

R-2 drives along hallway B to door 3, turns to face it, and asks. Both sides sign the record with the
permit; the door opens; R-2 drives into room 3, tilts its tray so the parcel slides off, and backs out.
The door closes. R-2 asks again with the same permit: refused, and the door stays shut. R-2 drives away.

## Run

What a clone can run **without MuJoCo** (needs a tet-cli build):

```sh
RISC0_SKIP_BUILD=1 cargo build -p tet-cli
TET_CLI=$PWD/target/debug/tet-cli python3 prep/demos/sim-worlds/test_simworlds.py   # the Simulator test skips without MuJoCo
TET_CLI=$PWD/target/debug/tet-cli python3 prep/demos/sim-worlds/build.py            # writes out/door3.json from the committed run
TET_CLI=$PWD/target/debug/tet-cli python3 prep/demos/sim-worlds/permit.py --out /tmp/door3-permit   # new record material, no simulator
python3 -m http.server --bind 127.0.0.1 -d prep/demos 8000                           # then open /sim-worlds/page.html
# the page in a headless browser; SIM_WORLDS_RUN names another simrun.py output to build it from
PLAYWRIGHT_CORE=/path/to/node_modules/playwright-core TET_CLI=$PWD/target/debug/tet-cli \
  python3 -m unittest prep/demos/sim-worlds/test_simworlds.py -k PageInBrowser
# each control must make its test fail; the browser controls need PLAYWRIGHT_CORE (exit 3 without it)
PLAYWRIGHT_CORE=/path/to/node_modules/playwright-core TET_CLI=$PWD/target/debug/tet-cli \
  bash prep/demos/sim-worlds/controls.sh
```

What **needs MuJoCo** (a private environment, nothing system-wide):

```sh
python3 -m venv .venv-sim && .venv-sim/bin/pip install mujoco numpy pillow
TET_CLI=$PWD/target/debug/tet-cli .venv-sim/bin/python prep/demos/sim-worlds/simrun.py --world door3 --seed 7 --out /tmp/door3-run
TET_CLI=$PWD/target/debug/tet-cli .venv-sim/bin/python prep/demos/sim-worlds/test_simworlds.py    # the Simulator test runs here
```

Two runs on the Linux machine above, with the same seed, model and MuJoCo version, wrote the same log
byte for byte; that is all that is claimed. On other machines or versions it is not promised: floating
point may differ, and then the Simulator test fails while the committed log still checks. The permit's
material is new on every run.

## What the check judges

- Whether each chunk of the simulator's log was signed by the test key made for this build, whose pin
  is set aside before anything is checked, and whether each chunk's bytes are the signed ones, in the
  order of the log it is given. Neither the page nor `out/door3.json` names that key; the key and its
  pin are not kept after the build.
- Both signatures on the record, both halves of each, over its bytes, and, when both are valid and the
  export of the party the record names as the permit's holder is given, how many entries of that
  export, as given, cite the permit: checked again by `build.py` each time the page is built, on
  `record/`. The summary the page quotes is the one in the record's bytes; the page calls it signed only
  when both signatures are valid.

## What it does not judge

- The numbers are a simulator's; they say nothing about a real machine.
- Whether the simulator computed what the log says: the check judges who signed the bytes, not how they
  were made. Whoever holds the log notebook's key could sign another log.
- When it happened: only the order inside each log. No date is judged.
- Whether the log is complete at its end.
- Who holds a key. The check does not judge people or organisations.
- Whose keys these are. The pins both checks use are supplied with this demo, next to what they check:
  the record's two pins are in `record/` beside its signatures, and the log's pin is made by the same
  build that signs the log. The check trusts the keys it was given. Anyone can make new keys, a new
  record and new pins (`permit.py --out`) and the page would read "valid".
- Whether the permit was used a second time. The count is read from the holder's export as the holder
  gave it; that export is the holder's own and could leave an entry out, so a second use would not be
  seen. The refused second request is the run's notebook's text; no check here covers it.
- This is not a safety function. It plays no part in stopping or moving anything.
