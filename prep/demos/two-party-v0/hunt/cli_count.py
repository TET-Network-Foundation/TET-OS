"""Count tet-cli runs, not seconds: a bound on a check is a bound on how many times it runs tet-cli, which
does not change with the load of the machine the test runs on.

counting_cli(folder) writes a small script in `folder` that adds one line to a count file and then runs
the real tet-cli with the same arguments. Point TET_CLI at it (in os.environ for a check in this process,
in the child's environment for samples.py) and read runs() afterwards. Every run is counted, whichever
code path starts it: the script is the only tet-cli the check is given.
"""

import os
import shlex
import stat

import twoparty as tp


class Counter:
    def __init__(self, folder):
        real = os.path.abspath(tp.cli())
        if not (os.path.isfile(real) and os.access(real, os.X_OK)):
            raise RuntimeError("set TET_CLI to a tet-cli binary")
        self.count_file = os.path.join(folder, "tet-cli-runs")
        self.path = os.path.join(folder, "tet-cli-counted")
        with open(self.path, "w") as f:
            f.write("#!/bin/sh\n"
                    f"echo run >> {shlex.quote(self.count_file)}\n"
                    f"exec {shlex.quote(real)} \"$@\"\n")
        os.chmod(self.path, stat.S_IRWXU)
        open(self.count_file, "w").close()

    def runs(self):
        with open(self.count_file) as f:
            return len(f.read().splitlines())

    def reset(self):
        open(self.count_file, "w").close()


def counting_cli(folder):
    return Counter(folder)


# One check verifies the record's two signatures, then, in each of the two exports, one signature per
# entry and one per permit citation. Nothing else runs tet-cli.
MOST_RUNS = 2 + 2 * (tp.MAX_ENTRIES + tp.MAX_CITATIONS)
