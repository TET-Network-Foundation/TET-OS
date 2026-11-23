Simulation: no robot moved. Design sketch: not a format.

# Sim worlds: a physics core, and the first world, Door 3

Local only, throwaway. There is no real robot, no real door and no real building. Test keys on a
made-up chain: made and kept in software, in this simulation. No real device holds them. Nothing is
sent anywhere.

## Status: the log is committed and pinned

`fixtures/door3-seed7/` holds the three files of one run of `simrun.py --world door3 --seed 7`:
`sim.jsonl` (the simulator's log, 485,485 bytes, 903 lines), `geoms.json` and `permit.json`. The run
was made on Linux x86_64 with Python 3.13.18 and MuJoCo 4.0.1, drawing off-screen. Two runs there wrote
the same `sim.jsonl`, byte for byte, and the same `geoms.json`. The byte-for-byte repeat is claimed only
on that platform.

`permit.json` does not repeat: every run makes a new permit id and new test keys, so its records and
signatures differ from run to run. The committed one is the one that belongs to this run of the log.
Only the log is pinned: its sha256 is `PINNED_LOG_SHA256` in `test_simworlds.py`.

Where the tests ran: on the Linux machine, 25 tests of the version before the log was committed,
all ok (Fixture, Permit, Page, seven PageInBrowser tests, and Simulator). The two browser tests added
since (no console error; the three camera views differ) and the pin, as committed, ran only on a Mac
(Python 3.14) without MuJoCo. The Simulator test, which runs the simulator again and compares the log
with the committed one, ran only on the Linux machine. On the Mac it is skipped, and says why: MuJoCo is
not installed there. CI runs none of these tests.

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
- `build.py`: signs the log with R-2's log notebook, checks it, and checks three damaged copies (one
  sample changed; the middle chunk dropped; two chunks swapped). Writes `out/door3.json` for the page.
- `page.html`: a 3D view of hallway B with the three.js vendored in `../robot-sim/px4/vendor/three`,
  replaying only rows that the check marked checked, and panels with every number. Three buttons show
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
TET_CLI=$PWD/target/debug/tet-cli python3 prep/demos/sim-worlds/test_simworlds.py   # Simulator tests skip without MuJoCo
TET_CLI=$PWD/target/debug/tet-cli python3 prep/demos/sim-worlds/build.py            # writes out/door3.json from the committed log
python3 -m http.server --bind 127.0.0.1 -d prep/demos 8000                           # then open /sim-worlds/page.html
# the page in a headless browser; SIM_WORLDS_RUN names another simrun.py output to build it from
PLAYWRIGHT_CORE=/path/to/node_modules/playwright-core TET_CLI=$PWD/target/debug/tet-cli \
  python3 -m unittest prep/demos/sim-worlds/test_simworlds.py -k PageInBrowser
# each control must make its test fail; the two browser controls need PLAYWRIGHT_CORE (exit 3 without it)
PLAYWRIGHT_CORE=/path/to/node_modules/playwright-core TET_CLI=$PWD/target/debug/tet-cli \
  bash prep/demos/sim-worlds/controls.sh
```

What **needs MuJoCo** (a private environment, nothing system-wide):

```sh
python3 -m venv .venv-sim && .venv-sim/bin/pip install mujoco numpy pillow
TET_CLI=$PWD/target/debug/tet-cli .venv-sim/bin/python prep/demos/sim-worlds/simrun.py --world door3 --seed 7 --out /tmp/door3-run
TET_CLI=$PWD/target/debug/tet-cli .venv-sim/bin/python prep/demos/sim-worlds/test_simworlds.py    # the Simulator test runs here
```

A run is the same bit for bit on one machine with the same seed, model and MuJoCo version. Across
machines or versions it is not promised: floating point may differ, and then the Simulator test fails
while the committed log still checks.

## What the check judges

- Which key signed which chunk of the simulator's log, and whether each chunk's bytes are the signed
  ones, in the order of the log it is given.
- Both signatures on the record "open door 3 once", and a second use of the permit inside D's log.

## What it does not judge

- The numbers are a simulator's; they say nothing about a real machine.
- Whether the simulator computed what the log says: the check judges who signed the bytes, not how they
  were made. Whoever holds the log notebook's key could sign another log.
- When it happened: only the order inside each log. No date is judged.
- Whether the log is complete at its end.
- Who holds a key. The check does not judge people or organisations.
- This is not a safety function. It plays no part in stopping or moving anything.
