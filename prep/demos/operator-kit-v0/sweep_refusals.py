#!/usr/bin/env python3
"""Refusal sweep: find every refusal in kit.py (and watch.py, where it exists) from the code, turn each one off
in a throwaway copy, run the tests and print every refusal whose deletion leaves the tests green.

    TET_CLI=/path/to/tet-cli python3 prep/demos/operator-kit-v0/sweep_refusals.py [--jobs N] [--state DIR]

A refusal is a `raise` of an exception, a `return` (not of None) of a reason, or an `.append`/`.extend`/
`.insert`/`print` call holding one. A reason is an f-string or a string with a space in it; a `return` also
refuses when it hands on a reason held in a variable: a non-empty list literal (`[why]`) or a pair
`(problems, None)`. Its guard is the nearest `if`, `elif` or typed `except`
around it in its function, or the conditional expression `a if c else b` with the reason on one side only.
Turning it off: the `if` test made False (True when the refusal is in its else), the `except` made to catch
nothing, the conditional expression replaced by its other side; a refusal with no guard in its function (always
taken, as in an onerror callback) is replaced by `pass`. Several refusals under one guard are one case.

1. The unbroken copy runs the whole suite once under a line trace (also inside every kit.py the tests start as a
   process), which records the tests that reach each refusal; a line run by a class's setUpClass counts for
   every test of that class. It must pass, or the sweep exits 2.
2. A refusal no test reaches is a survivor, without a run. Otherwise its guard is turned off and the tests that
   reach it run; if they all pass, it is a survivor.

With --state DIR a stopped sweep can be started again where it stopped: the traced run and each refusal's verdict
are kept in DIR under a hash of what they depend on (every file of the kit folder, TET_CLI's bytes; for a
verdict also the broken source and the tests run), and a kept one is reused and marked "(kept)". A changed file
changes the hash, so nothing stale is reused.

Exit 0 only with 0 survivors; 1 with any; 2 if the sweep could not run. A test that errors (raises) with a
refusal off counts as refusing it, as one that fails does; a named control (controls.py) asks more, a failure of
the test's own assertion. Known limits: a refusal reached only by a subprocess that drops the environment counts
as unreached, so it is reported, never hidden; a reason held in a variable and returned bare (`return why`) is
not found, nor one added through a call other than the four named.
"""

import ast
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
FILES = ("kit.py", "watch.py")
CALLS = ("append", "extend", "insert", "print")

# Run inside the copy: every test once, under a trace of the swept files; hits go to $SWEEP_OUT/<pid>.json.
# The same code is the copy's sitecustomize, so a kit.py a test starts as a process is traced too.
TRACER = r'''
import atexit, json, os, sys, threading
_files = set(os.environ["SWEEP_FILES"].split(os.pathsep))
_hits = {}
def _local(frame, event, arg):
    if event == "line":
        _hits.setdefault(os.environ.get("SWEEP_TEST", "?"), set()).add(
            (os.path.basename(frame.f_code.co_filename), frame.f_lineno))
    return _local
_seen = {}
def _global(frame, event, arg):
    fn = frame.f_code.co_filename
    if fn not in _seen:
        _seen[fn] = os.path.realpath(fn) in _files
    return _local if _seen[fn] else None
def _dump():
    with open(os.path.join(os.environ["SWEEP_OUT"], f"{os.getpid()}.json"), "w") as f:
        json.dump({t: sorted(v) for t, v in _hits.items()}, f)
if os.environ.get("SWEEP_OUT"):
    sys.settrace(_global); threading.settrace(_global); atexit.register(_dump)
'''
RUNNER = r'''
import os, sys, unittest
class Tagged(unittest.TextTestResult):  # names the running test for the tracer; class fixtures run as usual
    def startTest(self, test):
        os.environ["SWEEP_TEST"] = test.id().split(".", 1)[1]
        super().startTest(test)
names = sys.argv[2:]
suite = unittest.defaultTestLoader.loadTestsFromNames(names)
def each(s):
    for x in s:
        yield from each(x) if isinstance(x, unittest.TestSuite) else [x]
def tag_class_fixture(cls):  # a class fixture's lines count for every test of its class: "Class.*"
    real = cls.__dict__.get("setUpClass")
    def setUpClass(c):
        os.environ["SWEEP_TEST"] = c.__name__ + ".*"
        (real.__func__(c) if real else super(cls, c).setUpClass())
    cls.setUpClass = classmethod(setUpClass)
for c in {type(t) for t in each(suite)}:
    tag_class_fixture(c)
r = unittest.TextTestRunner(stream=sys.stderr, verbosity=0, resultclass=Tagged).run(suite)
sys.exit(0 if r.wasSuccessful() else 1)
'''


def reason_in(node):
    return any(isinstance(n, ast.JoinedStr) or (isinstance(n, ast.Constant) and isinstance(n.value, str)
                                                 and " " in n.value) for n in ast.walk(node))


def held_reason(v):
    """A reason passed on in a variable: a non-empty list literal ([why]), or a (problems, None) pair whose
    problems are not a constant or an empty list."""
    if any(isinstance(n, ast.List) and n.elts for n in ast.walk(v)):
        return True
    return (isinstance(v, ast.Tuple) and len(v.elts) == 2 and isinstance(v.elts[1], ast.Constant)
            and v.elts[1].value is None and not isinstance(v.elts[0], ast.Constant)
            and not (isinstance(v.elts[0], ast.List) and not v.elts[0].elts))


def is_refusal(s):
    if isinstance(s, ast.Return):
        return s.value is not None and not (isinstance(s.value, ast.Constant) and s.value.value is None) \
            and (reason_in(s.value) or held_reason(s.value))
    if isinstance(s, ast.Raise):
        return s.exc is not None  # every raise of an exception refuses; a bare re-raise passes one on
    if isinstance(s, ast.Expr) and isinstance(s.value, ast.Call):
        f = s.value.func
        name = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else None
        return name in CALLS and reason_in(s.value)
    return False


def refusals(src):
    """[(guard key, (node, new text or None to delete a statement), refusal lines)]."""
    tree = ast.parse(src)
    parent = {c: p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}
    cases = {}

    def add(key, edit, line):
        cases.setdefault(key, (edit, []))[1].append(line)

    def one_sided(e):
        return isinstance(e, ast.IfExp) and reason_in(e.body) != reason_in(e.orelse)

    for s in ast.walk(tree):
        if not is_refusal(s) or any(one_sided(e) for e in ast.walk(s)):  # a one-sided a-if-c-else-b is its guard
            continue
        child, p = s, parent.get(s)
        while p is not None and not isinstance(p, (ast.FunctionDef, ast.Lambda, ast.Module)):
            if isinstance(p, ast.If) and child is not p.test:
                add(("if", p.test.lineno, p.test.col_offset), (p.test, "False" if child in p.body else "True"),
                    s.lineno)
                break
            if isinstance(p, ast.ExceptHandler) and p.type is not None:
                add(("except", p.lineno, p.col_offset), (p.type, "()"), s.lineno)
                break
            child, p = p, parent.get(p)
        else:  # no guard in its function: always taken, so the refusal itself is deleted
            add(("always", s.lineno, s.col_offset), (s, None), s.lineno)
    for e in ast.walk(tree):
        if one_sided(e):
            keep = e.orelse if reason_in(e.body) else e.body
            refusal = e.body if keep is e.orelse else e.orelse
            add(("ifexp", e.lineno, e.col_offset), (e, ast.get_source_segment(src, keep)), refusal.lineno)
    return sorted(cases.items())


def apply(src, node, new):
    lines = src.splitlines(keepends=True)
    off = [0]
    for x in lines:
        off.append(off[-1] + len(x))

    def at(ln, col):  # ast columns count UTF-8 bytes
        return off[ln - 1] + len(lines[ln - 1].encode()[:col].decode())
    new = "pass" if new is None else f"({new})"
    return src[:at(node.lineno, node.col_offset)] + new + src[at(node.end_lineno, node.end_col_offset):]


def mirror(root, d, dst):
    """A throwaway tree like `root` with `d` copied and everything else linked: changing the copy of `d` changes
    nothing outside it."""
    src, out = root, dst
    for part in os.path.relpath(d, root).split(os.sep):
        os.makedirs(out, exist_ok=True)
        for n in os.listdir(src):
            if n != part:
                os.symlink(os.path.join(src, n), os.path.join(out, n))
        src, out = os.path.join(src, part), os.path.join(out, part)
    shutil.copytree(src, out, symlinks=True, ignore=shutil.ignore_patterns("__pycache__", ".*"))
    return out


def run(d, env, module, tests=()):
    return subprocess.run([sys.executable, "-c", RUNNER, module] + [f"{module}.{t}" for t in tests], cwd=d,
                          env=env, capture_output=True, text=True)


def digest(*parts):
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:32]


def file_digest(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def kept(state, key, make):
    """make() once per key; with a state folder its JSON result is kept there and reused: (result, was kept)."""
    path = state and os.path.join(state, key + ".json")
    if path and os.path.exists(path):
        with open(path) as f:
            return json.load(f), True
    v = make()
    if path and v is not None:
        with open(path + ".tmp", "w") as f:
            json.dump(v, f)
        os.replace(path + ".tmp", path)  # a sweep stopped mid-write leaves no half result
    return v, False


def sweep(root, d, module, jobs, state=None):
    files = [f for f in FILES if os.path.exists(os.path.join(d, f))]
    for f in FILES:
        print(f"{f}: {'swept' if f in files else 'not in this tree'}")
    srcs = {f: open(os.path.join(d, f), encoding="utf-8").read() for f in files}
    found = {f: refusals(s) for f, s in srcs.items()}
    with tempfile.TemporaryDirectory(prefix="sweep-refusals-") as t:
        site, hits_dir = os.path.join(t, "site"), os.path.join(t, "hits")
        os.makedirs(site)
        os.makedirs(hits_dir)
        with open(os.path.join(site, "sitecustomize.py"), "w") as fh:
            fh.write(TRACER)
        clean = mirror(root, d, os.path.join(t, "clean"))
        env = {**os.environ, "PYTHONPATH": os.pathsep.join([site] + os.environ.get("PYTHONPATH", "").split(os.pathsep)),
               "SWEEP_OUT": hits_dir, "SWEEP_FILES": os.pathsep.join(os.path.realpath(os.path.join(clean, f)) for f in files)}
        if "TET_CLI" in env:  # relative to where this was started, as the demos take it
            env["TET_CLI"] = os.path.abspath(env["TET_CLI"])
        tree = digest(module, [(n, file_digest(os.path.join(d, n))) for n in sorted(os.listdir(d))
                               if os.path.isfile(os.path.join(d, n))],
                      file_digest(env["TET_CLI"]) if os.path.isfile(env.get("TET_CLI", "")) else None)
        got, was_kept = kept(state, "trace-" + tree, lambda: trace(clean, env, module, jobs, hits_dir))
        if got is None:
            return 2
        names, reach = got[0], {(f, ln): set(v) for f, ln, v in got[1]}
        print(f"{len(names)} tests pass in the unbroken copy, traced" + (" (kept)" if was_kept else ""))

        work = []
        for f in files:
            for key, ((node, new), lines) in found[f]:
                tests = sorted(set().union(*(reach.get((f, ln), set()) for ln in lines)))
                work.append((f, key, apply(srcs[f], node, new), lines, tests))
        print(f"{len(work)} refusal guards found")

        def one(item):
            f, key, broken, lines, tests = item
            where = f"{f}:{key[1]} ({key[0]}; refusal line {', '.join(map(str, sorted(set(lines))))})"
            verdict, was_kept = kept(state, "verdict-" + digest(tree, f, broken, tests), lambda: judge(f, broken, tests))
            return where, verdict + (" (kept)" if was_kept else "")

        def judge(f, broken, tests):
            if not tests:
                return "SURVIVES: no test reaches it"
            with tempfile.TemporaryDirectory(dir=t) as m:
                copy = mirror(root, d, os.path.join(m, "repo"))
                with open(os.path.join(copy, f), "w", encoding="utf-8") as fh:
                    fh.write(broken)
                r = subprocess.run([sys.executable, "-m", "unittest", "-f"] + [f"{module}.{x}" for x in tests],
                                   cwd=copy, env={k: v for k, v in env.items() if not k.startswith("SWEEP_")
                                                  and k != "PYTHONPATH"} | {"PYTHONPATH": os.environ.get("PYTHONPATH", "")},
                                   capture_output=True, text=True)
            if r.returncode == 0:
                return f"SURVIVES: its {len(tests)} test(s) still pass with it off"
            kind = "FAIL" if "FAIL:" in r.stderr else "ERROR"
            return f"refused by a test ({kind}; {len(tests)} test(s) reach it)"

        survivors = 0
        with ThreadPoolExecutor(jobs) as ex:
            for where, verdict in ex.map(one, work):
                print(f"{where}: {verdict}", flush=True)
                survivors += verdict.startswith("SURVIVES")
    print(f"{survivors} survivors")
    return 1 if survivors else 0


def trace(clean, env, module, jobs, hits_dir):
    """List the tests and run them all once, traced, in the unbroken copy: [names, [[file, line, tests]...]]."""
    listed = subprocess.run([sys.executable, "-c", "import sys, unittest\n"
                             "def each(s):\n    for x in s:\n"
                             "        yield from each(x) if isinstance(x, unittest.TestSuite) else [x]\n"
                             "print('\\n'.join(x.id().split('.', 1)[1] for x in "
                             "each(unittest.defaultTestLoader.loadTestsFromName(sys.argv[1]))))", module],
                            cwd=clean, capture_output=True, text=True)
    names = listed.stdout.split()
    of_class = {}
    for n in names:
        of_class.setdefault(n.split(".")[0] + ".*", set()).add(n)
    if listed.returncode != 0 or not names:
        print("the tests could not be listed:\n" + listed.stderr[-2000:])
        return None
    with ThreadPoolExecutor(jobs) as ex:
        res = list(ex.map(lambda k: run(clean, env, module, names[k::jobs]), range(jobs)))
    if any(r.returncode for r in res):
        print("the unbroken copy does not pass the suite:\n" + "".join(r.stderr[-2000:] for r in res))
        return None
    reach = {}
    for fn in os.listdir(hits_dir):
        for test, lines in json.load(open(os.path.join(hits_dir, fn))).items():
            for f, ln in lines:
                reach.setdefault((f, ln), set()).update(of_class.get(test, {test}))
    return [names, [[f, ln, sorted(v)] for (f, ln), v in reach.items()]]


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    jobs, root, d, module, state = 1, REPO, HERE, "test_kit", None
    while argv:
        flag, val, argv = argv[0], argv[1] if len(argv) > 1 else None, argv[2:]
        if flag == "--jobs" and val and val.isdigit() and int(val) > 0:
            jobs = int(val)
        elif flag == "--dir" and val:  # for its own test: another kit folder, its repo root and test module
            d = os.path.abspath(val)
        elif flag == "--state" and val:
            state = os.path.abspath(val)
            os.makedirs(state, exist_ok=True)
        elif flag == "--root" and val:
            root = os.path.abspath(val)
        elif flag == "--module" and val:
            module = val
        else:
            print(__doc__.split("\n\n")[1])
            return 2
    return sweep(root, d, module, jobs, state)


if __name__ == "__main__":
    sys.exit(main())
