#!/usr/bin/env python3
"""The worst case of one check at the bounds, measured: two exports each holding MAX_ENTRIES entries, of
which MAX_CITATIONS cite a permit, so that every signature the check may verify is verified. Prints the
number of tet-cli runs, the time the check took and the load average. It measures; it asserts nothing
about the time, which depends on what else the machine runs: the tests hold the check to the count.
Run it when the machine is quiet. Throwaway keys in a temporary folder; nothing kept.

    TET_CLI=/path/to/tet-cli python3 prep/demos/two-party-v0/bounds.py
"""

import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import samples  # noqa: E402
import twoparty as tp  # noqa: E402

nb = tp.nb


def main():
    out = os.path.join(samples.tempfile.mkdtemp(prefix="two-party-bounds-"), "set")
    os.makedirs(out)
    m = samples.Maker(out)
    try:
        A, B = m.A, m.B
        pids = {d: samples.notebook("permit", "--dir", d, "--action", "hand-over", "--expires-seq", "99") for d in (A, B)}
        rec, sigs = m.signed(A, B, "bounds: box 1 handed over")
        tp.append(A, rec, sigs, tp.pin_of(B))
        tp.append(B, rec, sigs, tp.pin_of(A))
        for d in (A, B):
            cited = 0
            while len(nb.chain_lines(d)) < tp.MAX_ENTRIES:
                cite = cited < tp.MAX_CITATIONS
                samples.hand_entry(d, b"filler %d" % len(nb.chain_lines(d)), permit=pids[d] if cite else None)
                cited += cite
        exports = {i: m.export(d) for i, d in enumerate((A, B))}
        pins = [tp.pin_of(A), tp.pin_of(B)]
        runs = [0]
        real = nb.run_cli

        def counted(*a, **k):
            runs[0] += 1
            return real(*a, **k)

        nb.run_cli = counted
        load_before = os.getloadavg()
        t0 = time.monotonic()
        problems, _ = tp.check(rec, sigs, pins, nb.chain_env(A), exports)
        took = time.monotonic() - t0
        nb.run_cli = real
        n = [len(os.listdir(os.path.join(e, "records"))) // 2 for e in exports.values()]
        load = os.getloadavg()
        print(f"entries per export: {n}; tet-cli runs: {runs[0]}; check took {took:.1f} s; "
              f"load average before {load_before[0]:.2f}, after {load[0]:.2f} (1 min); "
              f"problems: {len(problems)} (later citations of one permit are refused, after being verified)")
        return 0
    finally:
        m.close()
        samples.shutil.rmtree(os.path.dirname(out))


if __name__ == "__main__":
    sys.exit(main())
