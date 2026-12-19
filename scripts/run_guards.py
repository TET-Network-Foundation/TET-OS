#!/usr/bin/env python3
"""The census and the run behind scripts/run_guards.sh. Not meant to be started by hand.

    python3 scripts/run_guards.py ROOT CLI_REL

run_guards.sh checks the tree first (it must be the commit: no tracked change, no untracked file) and
works out CLI_REL, the tet-cli path relative to ROOT. This file then:

1. Census. Reads every workflow under .github/workflows that runs on a push or a pull request (or
   names no trigger at all) with a YAML parser, and takes every step that has a `run:`, however it
   is spelled. Each one is either run here or named in scripts/run_guards.census as excluded, with
   its reason, and printed. A step that cannot be run here as written (it installs, builds or
   reaches the network; it uses a CI expression; it names another shell) and is not excluded by name
   stops the run with exit 2. So does an entry in the census file that matches no step, and a total
   below the file's floor.
2. Freshness. A step handed TET_CLI needs a tet-cli built after the last commit that touched
   tet-cli or a crate it depends on (by path in Cargo.toml), or Cargo.lock; an older or missing
   binary is exit 2.
3. Run. Each step runs as CI runs it (bash --noprofile --norc -eo pipefail), from its
   working-directory, with the workflow's, job's and step's env, stdin closed, and stops at the
   first red one (exit 1). A command that is not found (exit 127) is exit 2. A green step whose
   output says it skipped part of itself is exit 2, unless that skip is named in the census file.

Exit codes: 0 every step that is not excluded ran green · 1 a step is red · 2 the run could not
check what CI checks. Never 0 otherwise.

Not judged: a step's `if:` (every step not excluded runs, as on a commit that changes code), a job's
`container:` or `services:`, `continue-on-error`, and what an action (`uses:`) does; actions are
counted and run only in CI. tet-cli's age is compared by file time with the commit time, so a
binary built after the commit from another tree passes.
"""
from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile

CANT, RED = 2, 1
TABLE = "scripts/run_guards.census"


def cant(msg: str) -> None:
    print(f"run_guards: {msg}", file=sys.stderr, flush=True)
    sys.exit(CANT)


try:
    import yaml
except ImportError:
    cant("python3 has no PyYAML, which reads the workflows (CI's shell job has it); install pyyaml")

if len(sys.argv) not in (3, 4) or sys.argv[3:] not in ([], ["--plan"]):
    cant("usage: run_guards.py ROOT CLI_REL [--plan] (start scripts/run_guards.sh instead)")
ROOT, CLI_REL = sys.argv[1], sys.argv[2]
PLAN = sys.argv[3:] == ["--plan"]  # print the census and "folder<TAB>step" per step to run; run nothing
WF_DIR = os.path.join(ROOT, ".github", "workflows")

# A step whose commands would install, build or reach the network is never run here unless it is
# excluded (or the line is dropped) by name in the census file. Judged by the command word of each
# segment of each line (split at ; & | ( ) $( and backquotes, after VAR=value words), comments left out.
UNSAFE_CMD = {"npx", "cargo", "wasm-pack", "rzup", "pip", "pip3", "curl", "wget", "apt", "apt-get", "brew",
              "ssh", "scp", "rsync"}
UNSAFE_SUB = {"npm": {"ci", "install", "i", "run", "exec"}, "docker": {"pull", "push", "build", "run", "login", "compose"},
              "git": {"push", "fetch", "pull", "clone", "ls-remote"}}


def unsafe(script: str) -> str | None:
    for line in script.split("\n"):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        for seg in re.split(r"\$\(|`|[;&|()]", line):
            words = seg.split()
            while words and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]):
                words.pop(0)
            while words and words[0] in ("env", "exec", "nice", "time", "timeout", "command", "sudo", "then", "do", "else", "!"):
                words.pop(0)
                while words and (words[0].startswith("-") or re.match(r"^([A-Za-z_][A-Za-z0-9_]*=|[0-9.]+[smhd]?$)", words[0])):
                    words.pop(0)
            if not words:
                continue
            cmd = os.path.basename(words[0])
            if cmd in UNSAFE_CMD:
                return seg.strip()
            if cmd in UNSAFE_SUB and len(words) > 1 and words[1] in UNSAFE_SUB[cmd]:
                if cmd == "docker" and words[1] == "compose" and "config" in words[2:]:
                    continue  # docker compose config only reads the files
                if cmd == "npm" and words[1] == "run" and len(words) > 2 and words[2] != "build":
                    continue
                return seg.strip()
            if re.match(r"^python[0-9.]*$", cmd) and words[1:3] == ["-m", "pip"]:
                return seg.strip()
    return None


EXPR = re.compile(r"\$\{\{\s*github\.workspace\s*\}\}")
# A line that says the step left part of itself out: `skip …`, `SKIP …`, unittest's
# `OK (skipped=2)` and `… skipped 'reason'`, jest's `1 skipped`.
SKIP = re.compile(r"^\s*(skip|skipped|skipping)\b|\bskipped=\d|\.\.\. skipped\b|\b\d+ skipped\b", re.I)


# A skip-ok line that ends in "only on <system>" excuses its skip only where platform.system() gives
# that name; elsewhere the skip stops the run as if the line were not there. The line must still name a
# real step everywhere, so it cannot go stale on the system where it is idle. Read at each use, never
# from the environment, so nothing a caller sets can make a Mac run take a Linux-only excuse.
ONLY_ON = re.compile(r"only on (Linux|Darwin|Windows)")


def read_table() -> tuple[int | None, list[list[str]]]:
    path = os.path.join(ROOT, TABLE)
    if not os.path.isfile(path):
        cant(f"no {TABLE}: it names every CI step this run leaves out, and why")
    floor, entries = None, []
    want = {"exclude": (5,), "drop": (6,), "skip-ok": (6, 7)}  # a skip-ok line may end in "only on <system>"
    with open(path, encoding="utf-8") as f:
        for n, raw in enumerate(f, 1):
            line = raw.rstrip("\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            parts = line.split("\t")
            if parts[0] == "floor" and len(parts) == 2 and parts[1].isdigit():
                floor = int(parts[1], 10)
            elif parts[0] in want and len(parts) in want[parts[0]] and all(p.strip() for p in parts):
                if len(parts) == 7 and not ONLY_ON.fullmatch(parts[6]):
                    cant(f"{TABLE} line {n}: its last field {parts[6]!r} is not \"only on Linux\", \"only on Darwin\" or \"only on Windows\"")
                entries.append(parts + [str(n)])
            else:
                cant(f"{TABLE} line {n} is not a floor, exclude, drop or skip-ok line with its tab-separated fields")
    if floor is None:
        cant(f"{TABLE} has no floor line (the least number of run steps the workflows must have)")
    return floor, entries


def triggers(doc: dict) -> bool:
    on = doc.get(True, doc.get("on"))  # YAML 1.1 reads a bare `on` key as True
    if on is None:
        return True  # no trigger named: counted, never assumed away
    if isinstance(on, str):
        on = [on]
    return any(t in ("push", "pull_request") for t in on)


def as_env(d, where: str) -> dict:
    if d is None:
        return {}
    if not isinstance(d, dict):
        cant(f"{where}: env is not a map")
    out = {}
    for k, v in d.items():
        out[str(k)] = ("true" if v else "false") if isinstance(v, bool) else str(v)
    return out


def run_defaults(d) -> dict:
    if isinstance(d, dict) and isinstance(d.get("defaults"), dict) and isinstance(d["defaults"].get("run"), dict):
        return d["defaults"]["run"]
    return {}


def census() -> tuple[list[dict], int]:
    floor, entries = read_table()
    if not os.path.isdir(WF_DIR):
        cant(f"no {WF_DIR}")
    files = sorted(f for f in os.listdir(WF_DIR) if f.endswith((".yml", ".yaml")))
    steps, actions, seen, n_wf = [], 0, {}, 0
    for fname in files:
        path = os.path.join(WF_DIR, fname)
        try:
            with open(path, encoding="utf-8") as f:
                doc = yaml.safe_load(f)
        except (yaml.YAMLError, UnicodeDecodeError) as exc:
            cant(f"{fname} does not parse: {exc}")
        if doc is None:
            continue
        if not isinstance(doc, dict):
            cant(f"{fname} is not a workflow (not a map)")
        if not triggers(doc):
            continue
        n_wf += 1
        jobs = doc.get("jobs") or {}
        if not isinstance(jobs, dict):
            cant(f"{fname}: jobs is not a map")
        for jname, job in jobs.items():
            jname = str(jname)
            if not isinstance(job, dict):
                cant(f"{fname}:{jname} is not a map")
            if "uses" in job:
                actions += 1
            for i, s in enumerate(job.get("steps") or [], 1):
                if not isinstance(s, dict):
                    cant(f"{fname}:{jname} step {i} is not a map")
                if "run" not in s:
                    actions += 1
                    continue
                run = s["run"] if isinstance(s["run"], str) else str(s["run"])
                name = s.get("name")
                key = name.strip() if isinstance(name, str) and name.strip() else "run: " + run.strip().split("\n")[0].strip()
                ident = (fname, jname, key)
                if ident in seen:
                    cant(f"{fname}:{jname} has two steps named {key!r} (steps {seen[ident]} and {i}); the census cannot tell them apart")
                seen[ident] = i
                wd = s.get("working-directory") or run_defaults(job).get("working-directory") or run_defaults(doc).get("working-directory") or "."
                shell = s.get("shell") or run_defaults(job).get("shell") or run_defaults(doc).get("shell")
                env = {}
                for d, where in ((doc.get("env"), fname), (job.get("env"), f"{fname}:{jname}"), (s.get("env"), f"{fname}:{jname}: {key}")):
                    env.update(as_env(d, where))
                single = "\n" not in run.strip()
                steps.append({"wf": fname, "job": jname, "key": key, "run": run, "wd": str(wd), "shell": shell,
                              "env": env, "label": run.strip() if single else key, "excluded": None,
                              "drops": [], "allow": []})
    total = len(steps)
    by_id = {(s["wf"], s["job"], s["key"]): s for s in steps}
    for e in entries:
        kind, wf, job, key, *rest = e[:-1]
        s = by_id.get((wf, job, key))
        if s is None:
            cant(f"{TABLE} line {e[-1]} ({kind}) names {wf}:{job}: {key!r}, which is not a run step of a push workflow; remove or fix the line")
        if kind == "exclude":
            s["excluded"] = rest[0]
        elif kind == "drop":
            s["drops"].append((rest[0], rest[1], e[-1]))
        else:
            try:
                pat = re.compile(rest[0])  # checked on every system, also where the line is idle
            except re.error as exc:
                cant(f"{TABLE} line {e[-1]}: bad pattern: {exc}")
            if len(rest) == 3 and ONLY_ON.fullmatch(rest[2]).group(1) != platform.system():
                continue  # this system does not take the excuse; the step's skip stops the run here
            s["allow"].append((pat, rest[1] if len(rest) == 2 else f"{rest[1]}; {rest[2]}"))
    print(f"run_guards: census: {n_wf} push workflows, {total} run steps, {actions} action steps (CI only)")
    if total < floor:
        cant(f"census found {total} run steps, fewer than the floor of {floor} in {TABLE}: a workflow or step went missing, or was not read")
    planned, problems = [], []
    for s in steps:
        where = f"{s['wf']}:{s['job']}: {s['key']}"
        if s["excluded"]:
            print(f"excl {where}  ({s['excluded']})")
            if PLAN:
                print(f"excluded\t{s['wd']}\t{s['label']}")
            continue
        lines = s["run"].split("\n")
        for text, reason, ln in s["drops"]:
            if not any(ln_.strip() == text for ln_ in lines):
                cant(f"{TABLE} line {ln} drops {text!r} from {where}, which has no such line")
            lines = [ln_ for ln_ in lines if ln_.strip() != text]
            print(f"drop {where}: the line {text!r}  ({reason})")
        script = "\n".join(lines)
        env = {k: EXPR.sub(ROOT, v) for k, v in s["env"].items()}
        wd = EXPR.sub(ROOT, s["wd"])
        if "TET_CLI" in env:
            env["TET_CLI"] = os.path.join(ROOT, CLI_REL) if os.path.isabs(env["TET_CLI"]) else CLI_REL
        why = None
        if s["shell"] not in (None, "bash"):
            why = f"it runs under shell {s['shell']!r}"
        elif "${{" in script or "${{" in wd or any("${{" in v for v in env.values()):
            why = "it uses a CI expression this run cannot evaluate"
        elif unsafe(script):
            why = f"it would install, build or reach the network ({unsafe(script)!r})"
        if why:
            problems.append(f"  {where}: {why}")
            continue
        planned.append({"label": s["label"], "where": where, "wd": wd, "script": script, "env": env,
                        "allow": s["allow"], "cli": "TET_CLI" in env})
    if problems:
        print("run_guards: steps this run cannot run as written and the census does not exclude by name:", file=sys.stderr)
        print("\n".join(problems), file=sys.stderr)
        cant(f"exclude each by name in {TABLE} with its reason (or drop the one line that cannot run here)")
    return planned, total


# A literal include_str!/include_bytes! (the only kind a counted file may hold: any other form stops
# the run, since the file it reads could not be named here).
INCLUDE_ANY = re.compile(r"\binclude_(?:str|bytes)!\s*[([{]")
INCLUDE_LIT = re.compile(r"\binclude_(?:str|bytes)!\s*\(\s*\"([^\"\\]*)\"\s*\)")
MOD_DECL = re.compile(r"(#\[cfg\(test\)\]\s*)?(?:pub(?:\([^)]*\))?\s+)?\bmod\s+(\w+)\s*;")


def tet_cli_sources() -> list[str]:
    """The paths whose change reaches tet-cli's build, and nothing else (a script under tet-cli/ or a
    crate's README does not). For tet-cli and every crate it uses by path, transitively:
      - a crate with a build.rs: its whole folder (a build script may read any file in it), and the
        manifests inside it are followed for path dependencies too (methods/guest);
      - any other crate: its Cargo.toml and src/;
      - every file a counted .rs file names in include_str!/include_bytes!, wherever it is, except in
        a file declared only as `#[cfg(test)] mod name;` (a release build never reads it: tet-core's
        tests.rs reads the README; test_env.rs is also a plain `pub mod` of lib.rs, so it counts);
    and the workspace's Cargo.toml, Cargo.lock, .cargo/ and rust-toolchain(.toml)."""
    try:
        import tomllib
    except ImportError:
        cant("python3 is older than 3.11 (no tomllib): cannot tell which commits build tet-cli")

    def path_deps(manifest: str) -> list[str]:
        with open(os.path.join(ROOT, manifest), "rb") as f:
            m = tomllib.load(f)
        tables = [m.get("dependencies", {}), m.get("build-dependencies", {})]
        tables += [t.get("dependencies", {}) for t in m.get("target", {}).values() if isinstance(t, dict)]
        return [os.path.normpath(os.path.join(os.path.dirname(manifest), v["path"]))
                for t in tables for v in t.values() if isinstance(v, dict) and "path" in v]

    def tracked(*paths: str) -> list[str]:
        try:
            return subprocess.run(["git", "-C", ROOT, "ls-files", "-z", "--", *paths], capture_output=True,
                                  text=True, check=True).stdout.split("\0")[:-1]
        except (subprocess.CalledProcessError, OSError) as exc:
            cant(f"git ls-files failed ({exc}): cannot tell which files build tet-cli")

    todo, seen, counted = ["tet-cli"], [], set()
    while todo:
        d = os.path.normpath(todo.pop())
        if d in seen:
            continue
        if not os.path.isfile(os.path.join(ROOT, d, "Cargo.toml")):
            cant(f"{d}/Cargo.toml is missing: cannot tell which commits build tet-cli")
        seen.append(d)
        if os.path.isfile(os.path.join(ROOT, d, "build.rs")):
            counted.add(d)
            todo += [dep for f in tracked(d) if os.path.basename(f) == "Cargo.toml" for dep in path_deps(f)]
        else:
            counted.update((f"{d}/Cargo.toml", f"{d}/src"))
            todo += path_deps(f"{d}/Cargo.toml")
    texts = {}
    for f in tracked(*sorted(counted)):
        if f.endswith(".rs"):
            with open(os.path.join(ROOT, f), encoding="utf-8", errors="replace") as fh:
                texts[f] = fh.read()
    test_only, plain = set(), set()  # a file declared without cfg(test) anywhere (lib.rs) is not test-only
    for f, text in texts.items():
        stem = os.path.splitext(os.path.basename(f))[0]
        here = os.path.dirname(f) if stem in ("main", "lib", "mod") else os.path.join(os.path.dirname(f), stem)
        for cfg_test, name in MOD_DECL.findall(text):
            (test_only if cfg_test else plain).update((os.path.join(here, f"{name}.rs"), os.path.join(here, name, "mod.rs")))
    test_only -= plain
    for f, text in texts.items():
        if f in test_only:
            continue
        lits = INCLUDE_LIT.findall(text)
        if len(lits) != len(INCLUDE_ANY.findall(text)):
            cant(f"{f} has an include_str!/include_bytes! whose file is not a plain string: cannot tell which files build tet-cli")
        for lit in lits:
            inc = os.path.normpath(os.path.join(os.path.dirname(f), lit))
            if inc == ".." or inc.startswith("../") or os.path.isabs(inc):
                cant(f"{f} includes {lit}, outside the repository: cannot tell which commits build tet-cli")
            if not any(inc == c or inc.startswith(c + "/") for c in counted):
                counted.add(inc)
    return sorted(counted) + ["Cargo.lock", "Cargo.toml", ".cargo", "rust-toolchain", "rust-toolchain.toml"]


def check_cli_age() -> None:
    binary = os.path.join(ROOT, CLI_REL)
    if not os.path.isfile(binary):
        cant(f"{CLI_REL} does not exist; build tet-cli (cargo build --release -p tet-cli) before the steps that use it")
    paths = tet_cli_sources()
    try:
        out = subprocess.run(["git", "-C", ROOT, "log", "-1", "--format=%ct %h", "--", *paths],
                             capture_output=True, text=True, check=True).stdout.split()
    except (subprocess.CalledProcessError, OSError) as exc:
        cant(f"git log failed ({exc}): cannot tell whether {CLI_REL} is older than its sources")
    if out and int(os.stat(binary).st_mtime) < int(out[0], 10):
        cant(f"{CLI_REL} was built before commit {out[1]}, which changed {' '.join(paths)}; "
             "rebuild it, or the steps would check an older tet-cli than this commit's")


def from_list(path: str) -> list[dict]:
    print("run_guards: TET_GUARDS_LIST is set (tests only): running its lines instead of the workflows' steps")
    with open(path, encoding="utf-8") as f:
        rows = [ln.rstrip("\n") for ln in f if ln.strip()]
    planned = []
    for n, row in enumerate(rows, 1):
        if "\t" not in row:
            cant(f"TET_GUARDS_LIST line {n} has no tab between folder and command")
        d, cmd = row.split("\t", 1)
        env = {"TET_CLI": CLI_REL} if d == "." else {}
        planned.append({"label": cmd, "where": cmd, "wd": d, "script": cmd, "env": env, "allow": [], "cli": False})
    return planned


def run(planned: list[dict], excluded: int) -> None:
    if not planned:
        cant("found no guard steps to run")
    if any(p["cli"] for p in planned):
        check_cli_age()
    tmp = tempfile.mkdtemp(prefix="run_guards.")
    runner_temp = os.path.join(tmp, "runner_temp")
    os.mkdir(runner_temp)
    base = dict(os.environ)
    for k in ("TET_CLI", "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
              "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR"):
        base.pop(k, None)
    base.update(PYTHONDONTWRITEBYTECODE="1", RUNNER_TEMP=runner_temp, GITHUB_WORKSPACE=ROOT)
    ran = 0
    try:
        for i, p in enumerate(planned):
            cwd = p["wd"] if os.path.isabs(p["wd"]) else os.path.join(ROOT, p["wd"])
            if not os.path.isdir(cwd):
                cant(f"{p['where']}: its folder {p['wd']} does not exist")
            script = os.path.join(tmp, f"step-{i}.sh")
            with open(script, "w", encoding="utf-8") as f:
                f.write(p["script"] + "\n")
            log = os.path.join(tmp, f"step-{i}.log")
            with open(log, "wb") as out:
                rc = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", script], cwd=cwd,
                                    env={**base, **p["env"]}, stdin=subprocess.DEVNULL, stdout=out,
                                    stderr=subprocess.STDOUT).returncode
            with open(log, "rb") as f:
                text = f.read().decode("utf-8", "replace").splitlines()
            if rc != 0:
                print(f"RED  {p['label']}  (exit {rc})")
                for ln in [t for t in text if re.match(r"(FAIL|ERROR|Error|error)", t)][:8]:
                    print(f"     {ln}")
                for ln in text[-5:]:
                    print(f"     | {ln}")
                # The tail above may not name what failed: the step's whole log outlives the run.
                fd, kept = tempfile.mkstemp(prefix=f"run_guards.red-step-{i}.", suffix=".log")
                os.close(fd)
                shutil.copyfile(log, kept)
                print(f"run_guards: the red step's whole log ({len(text)} lines) is kept at {kept}")
                if rc == 127:
                    print(f"run_guards: STOPPED: a command was not found (exit 127), so this step was not checked ({ran} green before it). Do not push.")
                    sys.exit(CANT)
                print(f"run_guards: STOPPED at the first red guard ({ran} green before it). Nothing after it was run. Do not push.")
                sys.exit(RED)
            skips = [t for t in text if SKIP.search(t)]
            named = []
            for t in skips:
                reason = next((r for pat, r in p["allow"] if pat.search(t)), None)
                if reason is None:
                    print(f"SKIP {p['label']}  (exit 0, but it left part of its check out)")
                    print(f"     | {t.strip()}")
                    print(f"run_guards: STOPPED: a step that skips is not green ({ran} green before it). Make it run here in full,"
                          f" or name the skip in {TABLE} with its reason. Do not push.")
                    sys.exit(CANT)
                named.append((t.strip(), reason))
            ran += 1
            print(f"ok   {p['label']}")
            for t, reason in named:
                print(f"     skip named in the census: {t}  ({reason})")
    finally:
        subprocess.run(["rm", "-rf", tmp], check=False)
    tail = f" ({excluded} excluded by name above: CI runs them)" if excluded else ""
    print(f"run_guards: all {ran} guards green{tail}")
    sys.exit(0)


planned, total = census()
excluded = total - len(planned)
if PLAN:
    for p in planned:
        print(f"plan\t{p['wd']}\t{p['label']}")
        for pat, _ in p["allow"]:
            print(f"skip-ok\t{p['label']}\t{pat.pattern}")  # the skips this system excuses for the step
    sys.exit(0)
if os.environ.get("TET_GUARDS_LIST"):
    planned = from_list(os.environ["TET_GUARDS_LIST"])
run(planned, excluded)
