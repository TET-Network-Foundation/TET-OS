#!/usr/bin/env python3
"""Every test_hunt_*.py file in this folder, as one command, so the CI step is one file the guard runner
reads (scripts/run_guards.sh takes `python3 <path>/test_<name>.py`, not `-m unittest discover`).

    TET_CLI=target/debug/tet-cli python3 prep/demos/two-party-v0/hunt/test_hunt.py
"""

import os
import sys
import unittest

if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    suite = unittest.defaultTestLoader.discover(here, pattern="test_hunt_*.py", top_level_dir=here)
    sys.exit(0 if unittest.TextTestRunner(verbosity=1).run(suite).wasSuccessful() else 1)
