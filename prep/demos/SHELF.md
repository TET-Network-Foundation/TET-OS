# Demo shelf

Local demos, each runnable from an empty folder with one command. None is the product, and none
contacts a network.

Videos are kept outside git and fetched separately; each demo's stills are committed.

| Demo | What it shows | One command | Video (outside git) |
|---|---|---|---|
| [robot-sim](robot-sim/README.md) | a simulated drone and a simulated robot write signed logs; a second folder checks each; the drone's two scenarios come from [CASES.md](robot-sim/CASES.md) | `python3 <repo>/prep/demos/robot-sim/robotsim.py --work .` | `robot-sim/demo-drone.webm` (91 s), `robot-sim/demo-robot.webm` (91 s) |
| [agent-console](agent-console/README.md) | agent keys, one-time permits and an outside check, on one screen (EN, 日本語) | `python3 <repo>/prep/demos/agent-console/console.py --work .` | `agent-console/demo.webm` (61 s) |
| [operator-kit-v0](operator-kit-v0/README.md) | a made-up robot job log signed in one-second chunks, a hand-over record both sides sign, one folder a stranger checks with no key against each side's pin given from outside; the keys stay in their own 0600 files; not anchored on any chain yet | README, "Five minutes": `notebook.py init` makes the two keys, then `kit.py make pkg --robot-dir … --customer-key …` and `kit.py check pkg --robot-pin … --customer-pin …` | none |
| [sign-in-with-tet](sign-in-with-tet/README.md) | a prototype (design not reviewed, test keys): a site's challenge signed by a TET key, and each refusal (replay, expiry, another site, one wrong signature half, another key) for its own reason | `python3 <repo>/prep/demos/sign-in-with-tet/signin_demo.py --work .` | none yet |
