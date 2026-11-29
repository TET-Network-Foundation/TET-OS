#!/usr/bin/env python3
"""Folders for the console's checks, made by the real tools, for its tests and its browser check only.

The console itself makes no record and no hand-over: it checks the folders a machine or an operator put
in its records folder. This file plays that machine, with notebook.py and encounter.py as they are and
a throwaway key made for each folder (and removed with its temp folder; only the pin is kept).

    python3 fixtures.py RECORDS_FOLDER    # writes RECORDS_FOLDER/machine-1 (+ .pin) and handover-1
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
NOTEBOOK = os.path.join(ROOT, "tools", "machine-notebook", "notebook.py")
ENCOUNTER = os.path.join(ROOT, "prep", "demos", "robot-sim", "encounter", "encounter.py")
# a chain id for these folders only (the notebook signs for a chain id; this one belongs to no chain)
TEST_CHAIN = {"TET_CHAIN_ID": "tet-console-test",
              "TET_GENESIS_HASH": hashlib.sha256(b"tet console test chain").hexdigest()}


def tet_cli():
    return os.path.abspath(os.environ.get("TET_CLI") or os.path.join(ROOT, "target", "release", "tet-cli"))


def run(argv, extra=None, stdin=None):
    env = {k: v for k, v in os.environ.items() if k != "TET_MNEMONIC"}
    env.update(PYTHONDONTWRITEBYTECODE="1", **(extra or {}))
    r = subprocess.run([sys.executable] + argv, input=stdin, capture_output=True, text=True, env=env, timeout=300)
    if r.returncode != 0:
        raise RuntimeError(f"{os.path.basename(argv[0])} {argv[1:3]}: {(r.stderr.strip().splitlines() or ['no answer'])[-1]}")
    return r.stdout


def machine_record(records, name, values=(21, 22, 21)):
    """records/<name>/ (notebook.py export) and records/<name>.pin, as a machine hands them over."""
    cli = tet_cli()
    tmp = tempfile.mkdtemp(prefix="console-fixture-")
    try:
        d = os.path.join(tmp, "device")
        run([NOTEBOOK, "--tet-cli", cli, "init", "--dir", d], TEST_CHAIN)
        for v in values:
            run([NOTEBOOK, "--tet-cli", cli, "record", "--dir", d, "--source", "stdin-json"], TEST_CHAIN,
                json.dumps({"value": v, "unit": "celsius"}))
        run([NOTEBOOK, "--tet-cli", cli, "export", "--dir", d, "--out", os.path.join(records, name)], TEST_CHAIN)
        shutil.copyfile(os.path.join(d, "device.pin"), os.path.join(records, name + ".pin"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)  # the throwaway key goes with it
    return os.path.join(records, name)


def handover(records, name):
    """records/<name>/: the two logs of one encounter.py run and registry/, without the machines' keys."""
    tmp = tempfile.mkdtemp(prefix="console-fixture-")
    try:
        run([ENCOUNTER, "run", "--work", tmp], {"TET_CLI": tet_cli()})
        out = os.path.join(records, name)
        os.makedirs(out)
        for n in sorted(os.listdir(tmp)):
            if n.startswith("aircraft-") or n == "registry":
                shutil.copytree(os.path.join(tmp, n), os.path.join(out, n), symlinks=True,
                                ignore=shutil.ignore_patterns("device.key"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__.strip().splitlines()[-1].strip())
    os.makedirs(sys.argv[1], exist_ok=True)
    machine_record(sys.argv[1], "machine-1")
    handover(sys.argv[1], "handover-1")
