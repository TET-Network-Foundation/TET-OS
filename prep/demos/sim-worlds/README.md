Simulation: no robot moved. Design sketch: not a format.

# Sim worlds: a physics core, and the first world, Door 3

Local only, throwaway. There is no real robot, no real door and no real building. Test keys on a
made-up chain: made and kept in software, in this simulation. No real device holds them. Nothing is
sent anywhere.

## Status: not finished

The real simulator log is **not committed yet**. `simrun.py` has run on one machine (Linux x86_64,
Python 3.13, MuJoCo 4.0.1, drawing off-screen); two runs there wrote the same `sim.jsonl`, byte for
byte. That log was made before the last row of a run was tagged `"event": "run ends"`, so it is not the
one to pin. MuJoCo is not installed on the machine this was written on. `fixtures/door3-seed7/` does
not exist yet and the tests that read it fail. Until the log is made again, committed, and its sha256
pinned in `test_simworlds.py`, with the platform it was made on written here, this folder shows nothing.
The byte-for-byte repeat will be claimed only on that platform.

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
  saw; the `PageInBrowser` tests read that report. It installs nothing: it uses a `playwright-core`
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
TET_CLI=$PWD/target/debug/tet-cli bash prep/demos/sim-worlds/controls.sh            # each control must make its test fail
python3 -m http.server --bind 127.0.0.1 -d prep/demos 8000                           # then open /sim-worlds/page.html
# the page in a headless browser; SIM_WORLDS_RUN names a simrun.py output while no fixture is committed
PLAYWRIGHT_CORE=/path/to/node_modules/playwright-core TET_CLI=$PWD/target/debug/tet-cli \
  python3 -m unittest prep/demos/sim-worlds/test_simworlds.py -k PageInBrowser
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
