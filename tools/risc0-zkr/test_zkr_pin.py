#!/usr/bin/env python3
"""The risc0 recursion zkr pin stays right, and every CI job that needs it fetches it.

Run from the repository root: python3 tools/risc0-zkr/test_zkr_pin.py   (no network)

scripts/ci/fetch_risc0_zkr.sh downloads the recursion zkr archive from the vendor's current host and
CI hands it to the build script of risc0-circuit-recursion through RECURSION_SRC_PATH. Three checks:

  1. The script's pinned sha256 equals SHA256_HASH in the build.rs of the risc0-circuit-recursion
     that Cargo.lock locks (found through `cargo metadata --locked`, so a version bump is followed),
     and that build.rs still reads RECURSION_SRC_PATH. A bump that changes the archive turns this red
     instead of leaving a pin the build script would ignore.
  2. Every job of every workflow that runs cargo on the workspace (a cargo build/test/clippy/check/...
     command with --workspace, or with no -p/--package/--manifest-path, which in this virtual
     workspace means every member, prover/host included) exports RECURSION_SRC_PATH from the script
     before its first such command.
  3. The script refuses an archive whose hash does not match: non-zero exit, nothing on stdout, and
     no file left at the cache path (driven offline through a file:// URL).

Known limits: Dockerfiles are not checked (today every one builds -p tet-core or tet-pqc-wasm, which
does not turn on the crate's "prove" feature, the only one that downloads); a -p on a continuation
line after a bare `cargo test \\` is not seen and counts as workspace (fails safe); jobs that build a
single package that itself needs "prove" (-p tet-prover-host) are not detected; the download from
the real host is not exercised here (CI's rust job does that on every run).
"""
import glob
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SCRIPT = "scripts/ci/fetch_risc0_zkr.sh"
# The path is taken in its own assignment so a failed fetch fails the step: `echo "X=$(...)"` exits 0
# whatever the fetch did, and an empty RECURSION_SRC_PATH sends the build script back to the old host.
EXPORT = re.compile(r'\bp=\$\(bash ' + re.escape(SCRIPT) + r'\) && echo "RECURSION_SRC_PATH=\$p" >> "\$GITHUB_ENV"')
CARGO = re.compile(r"\bcargo\s+(?:\+\S+\s+)?(?:build|test|clippy|check|doc|bench|run|nextest)\b(.*)")
SELECTS_ONE = re.compile(r"(?:^|\s)(?:-p|--package|--manifest-path)(?:\s|=)")


def script_pin():
    text = open(os.path.join(ROOT, SCRIPT)).read()
    pins = re.findall(r"^RISC0_ZKR_SHA256=([0-9a-f]{64})$", text, re.M)
    assert len(pins) == 1, f"{SCRIPT}: expected one RISC0_ZKR_SHA256=<64 hex> line, found {len(pins)}"
    return pins[0]


def locked_build_rs():
    out = subprocess.run(
        ["cargo", "metadata", "--locked", "--format-version", "1"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert out.returncode == 0, f"cargo metadata failed: {out.stderr[-400:]}"
    pkgs = [p for p in json.loads(out.stdout)["packages"] if p["name"] == "risc0-circuit-recursion"]
    assert len(pkgs) == 1, f"expected one locked risc0-circuit-recursion, found {len(pkgs)}"
    path = os.path.join(os.path.dirname(pkgs[0]["manifest_path"]), "build.rs")
    assert os.path.isfile(path), f"{path} missing (run cargo fetch)"
    return pkgs[0]["version"], open(path).read()


def test_pin_matches_the_locked_build_script():
    version, build_rs = locked_build_rs()
    want = re.findall(r'const SHA256_HASH: &str = "([0-9a-f]{64})";', build_rs)
    assert len(want) == 1, f"risc0-circuit-recursion {version} build.rs: no single SHA256_HASH const"
    assert 'env::var("RECURSION_SRC_PATH")' in build_rs, (
        f"risc0-circuit-recursion {version} build.rs no longer reads RECURSION_SRC_PATH")
    pin = script_pin()
    assert pin == want[0], (
        f"{SCRIPT} pins {pin}, but risc0-circuit-recursion {version} expects {want[0]}")


def jobs(path):
    """(job name, [(line number, line)]) for each job under the top-level `jobs:` key."""
    out, cur, in_jobs = [], None, False
    for n, line in enumerate(open(path), 1):
        if re.match(r"^\S", line):
            in_jobs = line.startswith("jobs:")
            cur = None
            continue
        m = re.match(r"^  ([A-Za-z0-9_-]+):\s*$", line)
        if in_jobs and m:
            cur = (m.group(1), [])
            out.append(cur)
        elif cur is not None:
            cur[1].append((n, line.rstrip("\n")))
    return out


def workspace_cargo_lines(lines):
    found = []
    for n, line in lines:
        s = line.strip()
        if s.startswith("#") or re.match(r"^-?\s*name:", s):
            continue
        m = CARGO.search(s)
        if m and ("--workspace" in m.group(1) or not SELECTS_ONE.search(m.group(1))):
            found.append(n)
    return found


def missing_fetch(workflow_dir):
    """Jobs that run cargo on the workspace without exporting the zkr path first; and how many ran it."""
    bad, seen = [], 0
    for wf in sorted(glob.glob(os.path.join(workflow_dir, "*.yml"))):
        for name, lines in jobs(wf):
            ws = workspace_cargo_lines(lines)
            if not ws:
                continue
            seen += 1
            exports = [n for n, line in lines if EXPORT.search(line) and not line.strip().startswith("#")]
            if not exports or min(exports) > ws[0]:
                bad.append(f"{os.path.basename(wf)} job {name}: cargo on the workspace at line {ws[0]} "
                           f"without exporting RECURSION_SRC_PATH from {SCRIPT} before it")
    return bad, seen


def test_every_workspace_cargo_job_fetches_the_zkr():
    bad, seen = missing_fetch(os.path.join(ROOT, ".github", "workflows"))
    # ci.yml's rust job and nightly.yml's nightly job both run `cargo test --workspace`; fewer than
    # two means the detector stopped seeing them, which would make this check pass on nothing.
    assert seen >= 2, f"found only {seen} workflow jobs that run cargo on the workspace"
    assert not bad, "\n".join(bad)


def test_detector_flags_a_job_without_the_fetch():
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, "x.yml"), "w") as f:
            f.write("on: push\njobs:\n  a:\n    steps:\n      - run: cargo test -p tet-core\n"
                    "  b:\n    steps:\n      - run: cargo clippy -- -D warnings\n"
                    "  c:\n    steps:\n      - run: cargo test --workspace\n"
                    f'      - run: p=$(bash {SCRIPT}) && echo "RECURSION_SRC_PATH=$p" >> "$GITHUB_ENV"\n'
                    "  d:\n    steps:\n"
                    f'      - run: echo "RECURSION_SRC_PATH=$(bash {SCRIPT})" >> "$GITHUB_ENV"\n'
                    "      - run: cargo test --workspace\n")
        bad, seen = missing_fetch(d)
    # c fetches after its cargo line; d uses the form that hides a failed fetch.
    assert seen == 3, f"expected jobs b, c and d to count as workspace, got {seen}"
    assert [b.split(":")[0] for b in bad] == ["x.yml job b", "x.yml job c", "x.yml job d"], bad


def test_script_refuses_a_wrong_archive():
    with tempfile.TemporaryDirectory() as d:
        bogus = os.path.join(d, "bogus.zip")
        with open(bogus, "wb") as f:
            f.write(b"not the recursion zkr")
        cache = os.path.join(d, "cache")
        env = dict(os.environ, RISC0_ZKR_URL="file://" + bogus, RISC0_ZKR_CACHE=cache)
        r = subprocess.run(["bash", os.path.join(ROOT, SCRIPT)], env=env, capture_output=True, text=True)
        assert r.returncode != 0, "the script accepted an archive with the wrong sha256"
        assert r.stdout == "", f"the script printed a path for a refused archive: {r.stdout!r}"
        assert "REFUSED" in r.stderr, f"expected the hash refusal, got: {r.stderr[-300:]!r}"
        assert os.listdir(cache) == [], f"files left in the cache after a refusal: {os.listdir(cache)}"


if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"ok   {name}")
            except AssertionError as e:
                fails += 1
                print(f"FAIL {name}: {e}")
    sys.exit(1 if fails else 0)
