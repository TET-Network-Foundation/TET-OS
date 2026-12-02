#!/usr/bin/env python3
"""The record beside the job, end to end, with the real tools at every step.

    TET_CLI=<tet-cli> [PLAYWRIGHT_DIR=<node_modules/playwright>] python3 run_e2e.py <new folder>

The operator signs the kit's sample job log, the record goes to a second folder that stands for the site,
the site's contact countersigns it on the countersign page, both sides run the check, and the console is
asked about the record. Then the same run with one thing wrong at a time, each of which must be refused
for its own reason. Every step prints one line, `ok` or `FAIL` and why. Exit 0 only if every step did
what it says; 1 otherwise; 2 when the tools are not there.

With PLAYWRIGHT_DIR the contact uses countersign.html itself, in a headless browser with every network
request refused. Without it, countersign_cli.mjs runs the page's own code in node, and the line says so.

PF_CONTROL=log|key|twice leaves the wrong thing out of that one case, and PF_CONTROL=pins starts the console
without the pins kept outside the folder (negative controls only): that step must then FAIL. PF_CONTROL=inside
gives the operator's pin from outside the folder in the pin-inside case: its two steps must then FAIL.
PF_CONTROL=folder runs INSTALL's folder check in the repository for its wrong-folder case, PF_CONTROL=recordfolder
gives the record folder itself for its wrong-folder case, and PF_CONTROL=ownpin gives the operator's real pin for
the contact's-own-pin case: that one step must then FAIL.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", "..", ".."))
NOTEBOOK = os.path.join(ROOT, "tools", "machine-notebook", "notebook.py")
KIT = os.path.join(ROOT, "prep", "demos", "operator-kit-v0", "kit.py")
CS = os.path.join(ROOT, "prep", "demos", "two-party-v0", "countersign")
CONSOLE = os.path.join(ROOT, "prep", "demos", "console-v0", "console.py")
CHAIN = {"TET_CHAIN_ID": "product-folder-demo", "TET_GENESIS_HASH": "0x" + "0" * 64}
JOB = "J-0412"
SUMMARY = "job J-0412 tank inspection, log signed by the operator"
CONTROL = os.environ.get("PF_CONTROL", "")
failed = []


def say(ok, step, why=""):
    print(f"{'ok  ' if ok else 'FAIL'} {step}" + (f": {why}" if why and not ok else ""), flush=True)
    if not ok:
        failed.append(step)
    return ok


def run(argv, **kw):
    env = dict(os.environ, **CHAIN)
    return subprocess.run(argv, capture_output=True, text=True, env=env, timeout=600, **kw)


def init(d):
    r = run([sys.executable, NOTEBOOK, "init", "--dir", d])
    if r.returncode:
        raise SystemExit(f"FAIL notebook init {d}: {r.stderr.strip()}")
    return os.path.join(d, "device.key"), os.path.join(d, "device.pin")


def problems(out):
    """The problem lines jobrecord check prints between VERDICT and 'What a pass would show'."""
    m = re.search(r"^VERDICT: .*\n((?:  .*\n)*)", out, re.M)
    return [ln.strip() for ln in m.group(1).splitlines()] if m else None


def check(folder, op_pin, ct_pin, chain):
    return run([sys.executable, os.path.join(CS, "jobrecord.py"), "check", folder,
                "--pin-operator", op_pin, "--pin-contact", ct_pin, "--chain", chain])


def countersign(folder, key):
    if os.environ.get("PLAYWRIGHT_DIR"):
        return "on countersign.html in a browser, offline", run(["node", os.path.join(HERE, "countersign_in_page.mjs"), folder, key])
    return "with countersign_cli.mjs (the page's own code; the page was not opened)", \
        run(["node", os.path.join(CS, "countersign_cli.mjs"), folder, key])


def honest_verdict(r):
    return r.returncode == 0 and "VERDICT: both keys signed this record (the operator's and the contact's)" in r.stdout \
        and problems(r.stdout) == []


def console_step(site_folder, work, op_pin, ct_pin, chain):
    """Ask the console, on its receiver's page, about the countersigned folder, against the pins kept outside it."""
    p = subprocess.Popen([sys.executable, CONSOLE, "--work", os.path.join(work, "console"), "--port", "0",
                          "--tet-cli", os.environ["TET_CLI"], "--receive", site_folder]
                         + ([] if CONTROL == "pins" else ["--pin-operator", op_pin, "--pin-contact", ct_pin, "--chain", chain]),
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        line = p.stdout.readline()
        m = re.search(r"http://127\.0\.0\.1:(\d+)/\?t=(\S+)", line)
        if not m:
            return say(False, "console lists the record as countersigned", f"the console did not start: {line.strip()}")
        rq = urllib.request.Request(f"http://127.0.0.1:{m[1]}/api/receive/check", data=b"{}",
                                    headers={"X-Console-Token": m[2], "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(rq, timeout=600) as r:
                status, body = r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            status, body = e.code, e.read().decode()
        try:
            ans = json.loads(body)
        except ValueError:
            ans = {}
        ok = (status == 200 and isinstance(ans, dict) and ans.get("state") == "countersigned"
              and "FROM: the pins and the chain came from outside this folder" in (ans.get("lines") or []))
        return say(ok, "console lists the record as countersigned", "" if ok else f"the console answered {status} {body}")
    finally:
        p.terminate()
        p.wait(timeout=30)


def main(argv):
    if len(argv) != 1:
        print(__doc__.split("\n\n")[1].strip(), file=sys.stderr)
        return 2
    work = os.path.abspath(argv[0])
    cli = os.environ.get("TET_CLI", "")
    if not os.path.isfile(cli) or not shutil.which("node"):
        print("TET_CLI must name a tet-cli binary, and node must be on PATH", file=sys.stderr)
        return 2
    os.environ["TET_CLI"] = os.path.abspath(cli)
    os.makedirs(work)  # refuses a folder that exists

    # 0. INSTALL item 1's own line, run where a reader would be: the folder of this page, and the repository.
    line = next((ln.strip() for ln in open(os.path.join(HERE, "INSTALL.md")) if ln.strip().startswith("test -f ")), "")
    sh = shutil.which("zsh") or "/bin/sh"  # a Mac's Terminal runs zsh
    wrong = os.path.realpath(ROOT if CONTROL == "folder" else HERE)
    # Without an inherited PWD the shell names the folder by its real path, whatever link led here.
    no_pwd = {k: v for k, v in os.environ.items() if k != "PWD"}
    r = subprocess.run([sh, "-c", line], capture_output=True, text=True, cwd=wrong, timeout=30, env=no_pwd)
    want = f"wrong folder: be in the repository, the folder that holds prep and tools (this window is in {wrong})"
    say(line != "" and r.stdout.strip() == want, "wrong: INSTALL's folder check, run in this page's folder, names the "
        "folder to be in", f"{r.stdout.strip()[:300]!r}")
    r = subprocess.run([sh, "-c", line], capture_output=True, text=True, cwd=ROOT, timeout=30)
    say(line != "" and r.stdout.strip() == "right folder", "INSTALL's folder check, run in the repository, says right folder",
        f"{r.stdout.strip()[:300]!r}")
    op, site = os.path.join(work, "operator"), os.path.join(work, "site")
    for d in (op, site, os.path.join(site, "from-operator")):
        os.makedirs(d)

    # 1. The operator: the kit signs its sample job log in chunks and checks its own package.
    _, op_pin = init(os.path.join(op, "notebook"))
    _, robot_pin = init(os.path.join(op, "robot-J-0412"))
    pkg = os.path.join(op, "pkg-J-0412")
    r = run([sys.executable, KIT, "make", pkg, "--robot-dir", os.path.join(op, "robot-J-0412")])  # the operator alone
    m = re.search(r"job\.log SHA-256: ([0-9a-f]{64})", r.stdout)
    if not say(r.returncode == 0 and m is not None, "operator: kit make signs the sample job log", r.stderr.strip()):
        return 1
    r = run([sys.executable, KIT, "check", pkg, "--robot-pin", robot_pin, "--expect-job", JOB, "--expect-log-sha256", m[1]])
    say(r.returncode == 0 and r.stdout.startswith("VALID: signed by the operator only (the robot's key, from --robot-pin)"),
        "operator: kit check says VALID, signed by the operator only", r.stdout[:300])

    # 2. The operator turns the signed log into the record the site countersigns.
    rec = os.path.join(op, "out", JOB)
    r = run([sys.executable, os.path.join(CS, "jobrecord.py"), "make", os.path.join(op, "notebook"),
             os.path.join(pkg, "job.log"), "--summary", SUMMARY, "--out", rec])
    if not say(r.returncode == 0, "operator: jobrecord make writes the folder for the site", (r.stdout + r.stderr).strip()):
        return 1

    # 3. The record goes to the site; the operator's pin and chain go another way (here: a separate folder).
    pins = os.path.join(site, "pins")
    os.makedirs(pins)
    shutil.copy(op_pin, os.path.join(pins, "operator.pin"))
    shutil.copy(os.path.join(op, "notebook", "chain.json"), os.path.join(pins, "chain.json"))
    fresh = os.path.join(work, "as-sent")  # an untouched copy, for the wrong cases below
    shutil.copytree(rec, fresh)
    s_rec = os.path.join(site, "from-operator", JOB)
    shutil.copytree(rec, s_rec)
    say(True, "the folder is copied to the site")

    # 4. The site's contact makes a key file once and countersigns on the page.
    ct_key, ct_pin = init(os.path.join(site, "contact-key"))
    how, r = countersign(s_rec, ct_key)
    say(r.returncode == 0 and os.path.isfile(os.path.join(s_rec, "countersigned.json")),
        f"site: the contact countersigns {how}", (r.stdout + r.stderr).strip())

    # 5. Both sides check.
    r = check(s_rec, os.path.join(pins, "operator.pin"), ct_pin, os.path.join(pins, "chain.json"))
    say(honest_verdict(r), "site: jobrecord check says both keys signed", r.stdout[-400:] + r.stderr)
    shutil.copy(os.path.join(s_rec, "countersigned.json"), os.path.join(rec, "countersigned.json"))
    shutil.copy(ct_pin, os.path.join(op, "contact.pin"))  # the contact's pin, given another way
    r = check(rec, op_pin, os.path.join(op, "contact.pin"), os.path.join(op, "notebook", "chain.json"))
    say(honest_verdict(r), "operator: jobrecord check on the returned countersignature says both keys signed",
        r.stdout[-400:] + r.stderr)

    # 6. The console.
    console_step(s_rec, work, os.path.join(pins, "operator.pin"), ct_pin, os.path.join(pins, "chain.json"))

    # 7. One thing wrong at a time; each refused for its own reason and no other.
    a = os.path.join(work, "wrong-log")
    shutil.copytree(s_rec, a)
    if CONTROL != "log":
        lines = open(os.path.join(a, "job.log"), "rb").read().split(b"\n")
        lines[3] += b" (edited)"
        open(os.path.join(a, "job.log"), "wb").write(b"\n".join(lines))
    r = check(a, os.path.join(pins, "operator.pin"), ct_pin, os.path.join(pins, "chain.json"))
    want = ["log: job.log in the folder is not the one signed: its SHA-256 differs"]
    say(r.returncode == 1 and problems(r.stdout) == want, "wrong: a changed log line is refused for the log",
        f"exit {r.returncode}, problems {problems(r.stdout)}")

    b = os.path.join(work, "wrong-key")
    shutil.copytree(fresh, b)
    other_key, other_pin = init(os.path.join(work, "another-contact"))
    _, r = countersign(b, ct_key if CONTROL == "key" else other_key)
    say(r.returncode == 0, "wrong: the other key's countersignature is written", (r.stdout + r.stderr).strip())
    other = open(other_pin).read().split()
    r = check(b, os.path.join(pins, "operator.pin"), ct_pin, os.path.join(pins, "chain.json"))
    want = [f"contact: signed by {other[0]} {other[1]}, not --pin-contact"] if len(other) == 2 else None
    say(r.returncode == 1 and problems(r.stdout) == want, "wrong: a countersignature from another key is refused for the key",
        f"exit {r.returncode}, problems {problems(r.stdout)}")

    c = os.path.join(work, "sent-twice")
    shutil.copytree(s_rec if CONTROL != "twice" else fresh, c)
    before = open(os.path.join(c, "countersigned.json"), "rb").read() if CONTROL != "twice" else None
    _, r = countersign(c, ct_key)
    after = open(os.path.join(c, "countersigned.json"), "rb").read() if os.path.exists(os.path.join(c, "countersigned.json")) else None
    said = r.stderr
    say(r.returncode == 1 and "is already countersigned by" in said and "it is not signed twice" in said and before == after,
        "wrong: a record sent twice is refused, and its countersignature is not replaced",
        f"exit {r.returncode}, {said.strip()[:300]}")

    # The operator's pin travels inside the record folder (the folder vouching for itself): both refuse it.
    d = os.path.join(work, "pin-inside")
    shutil.copytree(s_rec, d)
    inside_pin = os.path.join(d, "operator.pin")
    shutil.copy(os.path.join(pins, "operator.pin"), inside_pin)
    given = os.path.join(pins, "operator.pin") if CONTROL == "inside" else inside_pin
    r = check(d, given, ct_pin, os.path.join(pins, "chain.json"))
    want = "NOT CHECKED: --pin-operator: is inside the folder being checked; give a copy kept outside it"
    say(r.returncode == 1 and r.stdout.strip() == want, "wrong: jobrecord check refuses an operator pin inside the folder",
        f"exit {r.returncode}, {r.stdout.strip()[:300]}")
    p = subprocess.Popen([sys.executable, CONSOLE, "--work", os.path.join(work, "console-inside"), "--port", "0",
                          "--tet-cli", os.environ["TET_CLI"], "--receive", d, "--pin-operator", given,
                          "--pin-contact", ct_pin, "--chain", os.path.join(pins, "chain.json")],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    said = p.stdout.readline().strip()  # the refusal, or the address line of a console that started
    try:
        code = p.wait(timeout=30)
    except subprocess.TimeoutExpired:  # it started: stop it, and the step fails on its exit code
        p.terminate()
        code = p.wait(timeout=30)
    want = f"{os.path.abspath(inside_pin)}: a pin or chain file given with --receive must be kept outside the folder it checks"
    say(code == 1 and said == want, "wrong: the console will not start with an operator pin inside the folder",
        f"exit {code}, {re.sub(r't=[^ ]+', 't=<token>', said)[:300]}")

    # The check given the folder above the record folder: it names the one it got and the one inside it.
    given = s_rec if CONTROL == "recordfolder" else os.path.dirname(s_rec)
    r = check(given, os.path.join(pins, "operator.pin"), ct_pin, os.path.join(pins, "chain.json"))
    want = ("NOT CHECKED: expected the record folder, the one that holds record.bin (as made by jobrecord.py make); "
            f"got {given}, which holds no record.bin; the record folder inside it is {s_rec}")
    say(r.returncode == 1 and r.stdout.strip() == want, "wrong: jobrecord check on the folder above the record names both",
        f"exit {r.returncode}, {r.stdout.strip()[:300]}")

    # The contact gives their own pin as the operator's: the pin is named, and no line claims a fact it did not check.
    given = os.path.join(pins, "operator.pin") if CONTROL == "ownpin" else ct_pin
    r = check(s_rec, given, ct_pin, os.path.join(pins, "chain.json"))
    rec_op, own = open(op_pin).read().split(), open(ct_pin).read().split()
    want = ["operator: the record names another operator than --pin-operator",
            f"operator: the record names {rec_op[0]} as its operator; this key is not the one you were given by the "
            f"operator ({own[0]} in --pin-operator): stop, ask them",
            f"operator: signed by {rec_op[0]}, not the pinned {own[0]}"]
    say(r.returncode == 1 and problems(r.stdout) == want, "wrong: the contact's own pin given as the operator's is "
        "named as the wrong pin", f"exit {r.returncode}, problems {problems(r.stdout)}")

    print(f"{len(failed)} step(s) failed: {', '.join(failed)}" if failed else "every step did what it says")
    print(f"folders kept in {work}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
