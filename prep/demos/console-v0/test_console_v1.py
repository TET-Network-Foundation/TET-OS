#!/usr/bin/env python3
"""The console v1: the job-record list, the filing and the key sheet, on real records.

Every record here is made by the real tools: a notebook (notebook.py init), the operator's record
(jobrecord.py make, signed through tet-cli) and the site's countersign (countersign_cli.mjs, the
countersign page's own code). The console is started as a user starts it (console.py --notebook ...).

  - each state is the checker's: countersigned, signed by us only, refused with the checker's own
    reasons, cannot be read; a record signed by another firm's key is refused for its operator; a record
    not countersigned AND with a changed log is refused, not "waiting"; a check that cannot run is
    "cannot be read";
  - the list is oldest first, counts the records waiting for the site, and names its bound;
  - filing moves only countersigned records, to filed/site-<16 hex of the site's key>/<YYYY-MM>/, keeps
    every file's bytes (SHA-256 before and after, computed by the test), prints each move, checks each
    record again at filing time, and never replaces a folder already filed;
  - the key sheet holds the notebook's two pin lines, today's date and the sentence to compare, and none
    of the words of the key file; the pages need this start's token; without --notebook the routes
    say so; a notebook folder without its pin is refused at start; the receiver's page has none of this.

    TET_CLI=path/to/tet-cli python3 prep/demos/console-v0/test_console_v1.py
"""

import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_console_v0 as v0  # noqa: E402  (its Console class starts console.py as a user does)
import fixtures  # noqa: E402

JOBRECORD = fixtures.JOBRECORD
LOG = b"t=0 start job J-7\nt=1 box 7 placed on shelf 3\nt=2 end job J-7\n"
CHANGED_LOG = "log: job.log in the folder is not the one signed: its SHA-256 differs"
OTHER_OPERATOR = "operator: the record names another operator than --pin-operator"
T_RJSCOPE = "This shows that the two keys signed exactly this record, and that the log in the folder is the one signed."
NOT_COUNTERSIGNED = "contact: not countersigned: no countersigned.json in the folder"


def sha_tree(d):
    out = {}
    for top, _, files in os.walk(d):
        for n in files:
            with open(os.path.join(top, n), "rb") as f:
                out[os.path.relpath(os.path.join(top, n), d)] = hashlib.sha256(f.read()).hexdigest()
    return out


def stamp(path, y, m, d):
    t = time.mktime((y, m, d, 12, 0, 0, 0, 0, -1))
    os.utime(path, (t, t))


@unittest.skipUnless(os.path.isfile(v0.TET_CLI) and shutil.which("node"), "set TET_CLI and put node on PATH")
class JobRecords(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.mkdtemp(prefix="console-v1-test-")
        cls.firm = fixtures.notebook_for_jobs(os.path.join(cls.t, "firm"))
        cls.site = fixtures.notebook_for_jobs(os.path.join(cls.t, "site"))
        cls.other = fixtures.notebook_for_jobs(os.path.join(cls.t, "other-firm"))
        cls.key = os.path.join(cls.site, "device.key")  # the site contact's key file: 12 words
        made = os.path.join(cls.t, "made")
        os.makedirs(made)
        cls.cs = fixtures.job_record(os.path.join(made, "cs"), cls.firm, LOG, "box 7 placed on shelf 3", cls.key)
        cls.ours = fixtures.job_record(os.path.join(made, "ours"), cls.firm, LOG, "box 8 placed on shelf 4")
        cls.alien = fixtures.job_record(os.path.join(made, "alien"), cls.other, LOG, "box 9 placed on shelf 5", cls.key)
        with open(os.path.join(cls.site, "device.pin")) as f:
            cls.site_ed = f.read().split()[0]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.t, ignore_errors=True)

    def setUp(self):
        self.tmp = tempfile.mkdtemp(dir=self.t)
        self.work = os.path.join(self.tmp, "work")
        self.records = os.path.join(self.work, "records")
        os.makedirs(self.records)
        self.c = None

    def tearDown(self):
        if self.c:
            self.c.stop()

    def start(self, *extra):
        self.c = v0.Console(self.work, ("--notebook", self.firm) + extra)
        return self.c

    def put(self, src, name, date=None):
        d = os.path.join(self.records, name)
        shutil.copytree(src, d)
        if date:
            stamp(os.path.join(d, "record.bin"), *date)
        return d

    def change_log(self, d):
        with open(os.path.join(d, "job.log"), "ab") as f:
            f.write(b"t=3 a line added later\n")

    def checker(self, d):
        """The checker's own problem lines, run here by the test, as the console runs it."""
        r = subprocess.run([sys.executable, JOBRECORD, "check", d, "--pin-operator", os.path.join(self.firm, "device.pin"),
                            "--chain", os.path.join(self.firm, "chain.json")], capture_output=True, text=True,
                           env=dict(os.environ, TET_CLI=v0.TET_CLI), timeout=300)
        lines = r.stdout.splitlines()
        if lines and lines[0].startswith("NOT CHECKED: "):
            return r.returncode, [lines[0][len("NOT CHECKED: "):]]
        i = next(i for i, ln in enumerate(lines) if ln.startswith("VERDICT: "))
        probs = []
        for ln in lines[i + 1:]:
            if not ln.startswith("  ") or ln.startswith("  - "):
                break
            probs.append(ln[2:])
        return r.returncode, probs

    def rows(self):
        st, j, _ = self.c.post("/api/jobs")
        self.assertEqual(st, 200, j)
        return j, {r["name"]: r for r in j["rows"]}

    # ── the list ─────────────────────────────────────────────────────────────────────────

    def test_each_state_is_the_checkers_own(self):
        self.put(self.cs, "a-countersigned")
        self.put(self.ours, "b-ours")
        bad = self.put(self.cs, "c-refused")
        self.change_log(bad)
        unread = self.put(self.ours, "d-unreadable")
        with open(os.path.join(unread, "record.bin"), "wb") as f:
            f.write(b"not a record")
        self.start()
        _, by = self.rows()
        self.assertEqual(by["a-countersigned"]["state"], "countersigned")
        self.assertEqual(by["a-countersigned"]["site"][0], self.site_ed)
        self.assertEqual(by["a-countersigned"]["summary"], "box 7 placed on shelf 3")
        self.assertEqual(by["b-ours"]["state"], "ours-only")
        self.assertEqual(by["c-refused"]["state"], "refused")
        self.assertEqual(by["c-refused"]["reasons"], [CHANGED_LOG])
        self.assertEqual(by["c-refused"]["reasons"], self.checker(bad)[1])
        self.assertEqual(by["d-unreadable"]["state"], "unreadable")
        rc, why = self.checker(unread)
        self.assertEqual((rc, by["d-unreadable"]["reasons"]), (1, why))

    def test_a_record_signed_by_another_firms_key_is_refused_for_its_operator(self):
        self.put(self.alien, "alien")
        self.start()
        _, by = self.rows()
        self.assertEqual(by["alien"]["state"], "refused")
        self.assertEqual(by["alien"]["reasons"][0], OTHER_OPERATOR)

    def test_not_countersigned_with_a_changed_log_is_refused_not_waiting(self):
        self.change_log(self.put(self.ours, "ours-changed"))
        self.start()
        j, by = self.rows()
        self.assertEqual(by["ours-changed"]["state"], "refused")
        self.assertEqual(by["ours-changed"]["reasons"], [NOT_COUNTERSIGNED, CHANGED_LOG])
        self.assertEqual(j["waiting"], 0)

    def test_a_check_that_cannot_run_is_cannot_be_read(self):
        self.put(self.cs, "cs")
        broken = os.path.join(self.tmp, "tet-cli-that-fails")
        with open(broken, "w") as f:
            f.write("#!/bin/sh\nexit 3\n")
        os.chmod(broken, 0o755)
        self.start("--tet-cli", broken)
        _, by = self.rows()
        self.assertEqual(by["cs"]["state"], "unreadable")
        self.assertTrue(by["cs"]["reasons"][0].startswith("the check could not run: "), by["cs"]["reasons"])

    def test_the_list_is_oldest_first_and_counts_the_records_waiting(self):
        self.put(self.ours, "w-newest", (2026, 9, 3))
        self.put(self.cs, "c-middle", (2026, 6, 1))
        self.put(self.ours, "w-oldest", (2026, 1, 20))
        self.put(self.ours, "w-second", (2026, 2, 5))
        self.start()
        j, _ = self.rows()
        self.assertEqual([r["name"] for r in j["rows"]], ["w-oldest", "w-second", "c-middle", "w-newest"])
        self.assertEqual([r["date"] for r in j["rows"]][:1], ["2026-01-20"])
        self.assertEqual(j["waiting"], 3)
        self.assertEqual((j["total"], j["max"]), (4, 200))

    def test_the_list_names_its_bound_and_keeps_the_oldest(self):
        import console as C
        self.put(self.ours, "newer", (2026, 5, 1))
        self.put(self.ours, "older", (2026, 4, 1))
        keep, C.MAX_JOBS = C.MAX_JOBS, 1
        try:
            con = C.Console(self.work, self.records, v0.TET_CLI, notebook=self.firm)
            j = con.jobs()
        finally:
            C.MAX_JOBS = keep
        self.assertEqual(([r["name"] for r in j["rows"]], j["total"], j["max"]), (["older"], 2, 1))

    # ── filing ───────────────────────────────────────────────────────────────────────────

    def test_filing_moves_only_countersigned_records_and_keeps_every_byte(self):
        cs = self.put(self.cs, "cs1")
        stamp(os.path.join(cs, "countersigned.json"), 2026, 3, 15)
        stay = {"ours": self.put(self.ours, "ours")}
        stay["refused"] = self.put(self.cs, "refused")
        self.change_log(stay["refused"])
        stay["alien"] = self.put(self.alien, "alien")
        before = {n: sha_tree(d) for n, d in dict(stay, cs1=cs).items()}
        self.start()
        st, j, _ = self.c.post("/api/jobs/file")
        self.assertEqual(st, 200, j)
        to = ["filed", "site-" + self.site_ed.split(":")[1][:16], "2026-03", "cs1"]
        self.assertEqual([(m["from"], m["to"], m["same"]) for m in j["moved"]], [(["cs1"], to, True)])
        self.assertFalse(os.path.exists(cs))
        self.assertEqual(sha_tree(os.path.join(self.records, *to)), before["cs1"])
        for n, d in stay.items():
            self.assertEqual(sha_tree(d), before[n], n)
        self.assertEqual(sorted(x["state"] for x in j["left"]), ["ours-only", "refused", "refused"])
        st, j2, _ = self.c.post("/api/jobs/file")
        self.assertEqual(j2["moved"], [])
        _, by = self.rows()
        self.assertEqual((by["cs1"]["state"], by["cs1"]["filed"], by["cs1"]["path"]), ("countersigned", True, to))
        self.c.stop()
        self.assertIn(f"filed cs1 -> {'/'.join(to)} (7 files, every SHA-256 the same)".encode(), self.c.out)

    def test_filing_checks_each_record_again_and_leaves_one_changed_since_the_list(self):
        cs = self.put(self.cs, "cs1")
        self.start()
        _, by = self.rows()
        self.assertEqual(by["cs1"]["state"], "countersigned")
        self.change_log(cs)
        st, j, _ = self.c.post("/api/jobs/file")
        self.assertEqual((st, j["moved"]), (200, []))
        # the record left carries the checker's own reason (its problem lines, run here by the test)
        self.assertEqual(j["left"], [{"path": ["cs1"], "state": "refused", "why": "; ".join(self.checker(cs)[1])}])
        self.assertTrue(os.path.isdir(cs))

    def test_filing_never_replaces_a_folder_already_filed(self):
        cs = self.put(self.cs, "cs1")
        stamp(os.path.join(cs, "countersigned.json"), 2026, 3, 15)
        there = os.path.join(self.records, "filed", "site-" + self.site_ed.split(":")[1][:16], "2026-03", "cs1")
        os.makedirs(there)  # an empty folder of the same name: a plain rename would replace it
        self.start()
        st, j, _ = self.c.post("/api/jobs/file")
        self.assertEqual((st, j["moved"]), (200, []))
        self.assertEqual(j["left"], [{"path": ["cs1"], "state": "countersigned", "why": "a folder of that name is already filed there"}])
        self.assertTrue(os.path.isfile(os.path.join(cs, "record.bin")))
        self.assertEqual(os.listdir(there), [])

    def site_dir(self):
        return "site-" + self.site_ed.split(":")[1][:16]

    def test_filing_never_follows_a_link_out_of_the_records_folder(self):
        cs = self.put(self.cs, "cs1")
        outside = os.path.join(self.tmp, "outside")
        os.makedirs(outside)
        os.symlink(outside, os.path.join(self.records, "filed"))
        self.start()
        st, j, _ = self.c.post("/api/jobs/file")
        self.assertEqual((st, j["moved"]), (200, []))
        self.assertEqual(j["left"], [{"path": ["cs1"], "state": "countersigned", "why": "records/filed is not a plain folder"}])
        self.assertEqual(os.listdir(outside), [])
        self.assertTrue(os.path.isfile(os.path.join(cs, "record.bin")))

    def test_filing_never_moves_a_record_into_another_record(self):
        cs = self.put(self.cs, "cs1")
        stamp(os.path.join(cs, "countersigned.json"), 2026, 3, 15)
        other = os.path.join(self.records, "filed", self.site_dir())
        os.makedirs(os.path.dirname(other))
        shutil.copytree(self.ours, other)  # a record folder sitting where the site folder would be
        before = sha_tree(other)
        self.start()
        st, j, _ = self.c.post("/api/jobs/file")
        self.assertEqual((st, j["moved"]), (200, []))
        self.assertEqual(j["left"], [{"path": ["cs1"], "state": "countersigned", "why": f"records/filed/{self.site_dir()} is a record folder; rename that folder, then file again"}])
        self.assertEqual(sha_tree(other), before)

    def test_a_record_named_like_the_filed_folder_is_never_written_into(self):
        top = self.put(self.cs, "Filed")
        self.put(self.cs, "cs1")
        before = sha_tree(top)
        self.start()
        st, j, _ = self.c.post("/api/jobs/file")
        self.assertEqual(st, 200, j)
        self.assertEqual(sorted(os.listdir(top)), sorted(os.listdir(self.cs)))
        self.assertEqual(sha_tree(top), before)
        self.assertNotIn(["Filed"], [m["from"] for m in j["moved"]])
        # on a volume that ignores case, records/Filed IS the filed folder: no record can be filed until it is
        # renamed, and each record names that reason; on one that does not, the other record is filed
        try:
            folds = os.path.samefile(top, os.path.join(self.records, "filed"))
        except OSError:
            folds = False
        if folds:
            self.assertEqual(j["left"], [{"path": ["cs1"], "state": "countersigned", "why": "records/filed is a record folder; rename that folder, then file again"}])
        else:
            self.assertEqual([m["from"] for m in j["moved"]], [["cs1"]])

    @unittest.skipIf(os.geteuid() == 0, "root can read a mode-000 folder")
    def test_a_record_holding_a_folder_that_cannot_be_read_stays(self):
        d = self.put(self.cs, "cs1")
        sub = os.path.join(d, "extra")
        os.makedirs(sub)
        open(os.path.join(sub, "note.txt"), "w").close()
        os.chmod(sub, 0)
        self.addCleanup(lambda: [os.chmod(os.path.join(top, n), 0o700) for top, ds, _ in os.walk(self.records)
                                 for n in ds if n == "extra"] or os.path.isdir(sub) and os.chmod(sub, 0o700))
        self.start()
        st, j, _ = self.c.post("/api/jobs/file")
        self.assertEqual((st, j["moved"]), (200, []))
        self.assertEqual(j["left"], [{"path": ["cs1"], "state": "countersigned", "why": "holds a folder that cannot be read (Permission denied); not filed"}])

    def test_a_record_holding_a_special_file_stays_and_filing_goes_on(self):
        odd = self.put(self.cs, "a-odd")
        os.mkfifo(os.path.join(odd, "pipe"))
        self.put(self.cs, "b-cs")
        self.start()
        st, j, _ = self.c.post("/api/jobs/file")
        self.assertEqual(st, 200, j)
        self.assertEqual(j["left"], [{"path": ["a-odd"], "state": "countersigned", "why": "holds pipe, which is not a plain file; not filed"}])
        self.assertEqual([m["from"] for m in j["moved"]], [["b-cs"]])
        self.assertTrue(os.path.isdir(odd))

    def test_filing_names_its_bound(self):
        import console as C
        self.put(self.ours, "a")
        self.put(self.ours, "b")
        keep, C.MAX_JOBS = C.MAX_JOBS, 1
        try:
            j = C.Console(self.work, self.records, v0.TET_CLI, notebook=self.firm).file_jobs()
        finally:
            C.MAX_JOBS = keep
        self.assertEqual((len(j["left"]), j["max"], j["not_reached"]), (1, 1, 1))

    # ── the key sheet and the pages ────────────────────────────────────────────────────────

    def test_the_key_sheet_holds_the_pin_lines_the_date_and_the_sentence_and_no_words(self):
        import console as C
        self.start()
        st, _, body = self.c.request("GET", f"/keysheet?t={self.c.token}")
        self.assertEqual(st, 200)
        text = body.decode()
        with open(os.path.join(self.firm, "device.pin")) as f:
            pin = f.read().split()
        self.assertIn(f"<pre class=sheet-keys>{pin[0]}\n{pin[1]}</pre>", text)
        self.assertIn(f"made on <b>{time.strftime('%Y-%m-%d')}</b>", text)
        self.assertIn(C.SHEET_SAY, text)
        self.assertNotIn("<script", text)
        with open(os.path.join(self.firm, "device.key")) as f:
            words = f.read().split()
        self.assertEqual(len(words), 12)
        low = text.lower()
        for i in range(len(words) - 2):
            self.assertFalse(" ".join(words[i:i + 3]).lower() in low, "three words of the key file in a row are on the sheet")
        # the sentence names the label the countersign page shows above the operator's key ids
        with open(os.path.join(os.path.dirname(JOBRECORD), "page.html")) as f:
            self.assertIn("<dt>Who signed it first</dt>", f.read())

    def test_the_job_pages_need_this_starts_token(self):
        self.start()
        for path in ("/office", "/keysheet"):
            st, _, body = self.c.request("GET", path)
            self.assertEqual((st, body), (200, v0_notice()), path)
        st, _, body = self.c.request("GET", f"/office?t={self.c.token}")
        self.assertEqual(st, 200)
        self.assertIn(b"Job records", body)
        for path in ("/api/jobs", "/api/jobs/file"):
            st, j, _ = self.c.post(path, token=False)
            self.assertEqual((st, j), (401, {"error": "token"}), path)

    def test_without_a_notebook_the_job_routes_say_so(self):
        self.put(self.cs, "cs1")
        self.c = v0.Console(self.work)
        for path in ("/api/jobs", "/api/jobs/file"):
            st, j, _ = self.c.post(path)
            self.assertEqual((st, (j or {}).get("error")), (409, "no-notebook"), path)
        st, _, body = self.c.request("GET", f"/keysheet?t={self.c.token}")
        self.assertEqual(st, 409)
        self.assertTrue(os.path.isdir(os.path.join(self.records, "cs1")))

    def test_a_notebook_folder_without_its_pin_is_refused_at_start(self):
        empty = os.path.join(self.tmp, "not-a-notebook")
        os.makedirs(empty)
        shutil.copyfile(os.path.join(self.firm, "chain.json"), os.path.join(empty, "chain.json"))
        p = subprocess.Popen([sys.executable, v0.CONSOLE, "--work", self.work, "--port", "0", "--notebook", empty],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=dict(os.environ, TET_CLI=v0.TET_CLI))
        try:
            _, err = p.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            p.kill()
            p.communicate()
            self.fail("the console started on a notebook folder that holds no device.pin")
        self.assertEqual(p.returncode, 1)
        self.assertIn("needs device.pin and chain.json", err)

    def test_the_receivers_page_has_no_job_routes(self):
        folder = os.path.join(self.tmp, "given")
        os.makedirs(folder)
        self.c = v0.Console(self.work, ("--receive", folder, "--notebook", self.firm))
        st, j, _ = self.c.post("/api/jobs/file")
        self.assertEqual((st, j), (404, {"error": "receive-only"}))
        st, _, _ = self.c.request("GET", f"/keysheet?t={self.c.token}")
        self.assertEqual(st, 404)

    # ── the receiver's page reads a job record (v1b) ─────────────────────────────────────

    def receive(self, src, *pins):
        given = os.path.join(self.tmp, "given", "J-7")
        shutil.copytree(src, given)
        self.c = v0.Console(os.path.join(self.tmp, "rwork"), ("--receive", given) + pins)
        st, j, _ = self.c.post("/api/receive/check")
        self.c.stop()
        self.c = None
        shutil.rmtree(os.path.dirname(given))
        return st, j

    def pins(self, operator):
        return ("--pin-operator", os.path.join(operator, "device.pin"), "--pin-contact", os.path.join(self.site, "device.pin"),
                "--chain", os.path.join(operator, "chain.json"))

    def test_the_receivers_page_reads_a_job_record_against_the_pins_given(self):
        st, j = self.receive(self.cs, *self.pins(self.firm))
        self.assertEqual(st, 200, j)
        self.assertEqual((j.get("kind"), j.get("state"), j.get("from"), (j.get("site") or [None])[0], j.get("reasons")),
                         ("job", "countersigned", ["FROM: the pins and the chain came from outside this folder"], self.site_ed, []))
        self.assertIn("VERDICT: both keys signed this record (the operator's and the contact's)", j["lines"])
        st, j = self.receive(self.ours, *self.pins(self.firm))
        self.assertEqual((st, j["state"]), (200, "ours-only"))
        # another firm's record, checked against the pins this receiver holds: refused for its operator
        st, j = self.receive(self.alien, *self.pins(self.firm))
        self.assertEqual((st, j["state"]), (200, "refused"))
        self.assertIn(OTHER_OPERATOR, j["reasons"])

    def test_without_pins_the_receivers_page_says_the_folder_vouches_for_its_own_keys(self):
        for src in (self.cs, self.alien):  # without outside pins another firm's record checks too: the checker's FROM line says so
            st, j = self.receive(src)
            self.assertEqual((st, j.get("kind"), j.get("state")), (200, "job", "countersigned"), j)
            # the console shows the checker's FROM line as the checker printed it, and no line of its own
            self.assertEqual(j.get("from"), [ln for ln in j["lines"] if ln.startswith("FROM:")], j)
            self.assertEqual(len(j["from"]), 1, j)
            self.assertTrue(j["from"][0].startswith("FROM: some of the pins and the chain came from this folder"), j)

    def receive_page(self, answer):
        """The receiver's page as app.js draws it: its own renderReceive, run in node on a stub page."""
        harness = r"""
const fs = require("fs"), vm = require("vm");
const card = {innerHTML:""};
const el = () => ({content:"tok", textContent:"", hidden:false, dataset:{}, value:"", checked:false, href:"",
  classList:{add(){}, remove(){}, toggle(){}}, addEventListener(){}, appendChild(){}});
const ctx = vm.createContext({document:{querySelector:s => s === "#card" ? card : el(), querySelectorAll:() => [],
  documentElement:{}, createElement:el, body:el(), addEventListener(){}}, localStorage:{getItem:() => "en", setItem(){}},
  fetch:() => new Promise(() => {}), window:{}, console});
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), ctx);
ctx.answer = JSON.parse(fs.readFileSync(0, "utf8"));
vm.runInContext("S.busy = false; S.fail = null; S.result = answer; renderReceive();", ctx);
process.stdout.write(card.innerHTML);
"""
        r = subprocess.run(["node", "-e", harness, os.path.join(HERE, "app.js")], input=json.dumps(answer),
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_the_receivers_page_shows_the_checkers_refusal_of_a_pin_with_a_second_name_in_the_folder(self):
        import html
        pins = os.path.join(self.tmp, "pins")
        os.makedirs(pins)
        for n, src in (("op", os.path.join(self.firm, "device.pin")), ("ct", os.path.join(self.site, "device.pin")),
                       ("chain.json", os.path.join(self.firm, "chain.json"))):
            shutil.copyfile(src, os.path.join(pins, n))
        # the contact's pin, kept outside the folder, with a second name inside it: at the top, and in a folder the
        # checker's walk cannot list. The console's start check looks only at the path given, so both reach the checker.
        for where in ("top", "hidden"):
            with self.subTest(where=where):
                given = os.path.join(self.tmp, "given-" + where, "J-7")
                shutil.copytree(self.cs, given)
                d = given if where == "top" else os.path.join(given, ".x")
                os.makedirs(d, exist_ok=True)
                ct = os.path.join(pins, "ct-" + where)  # one outside copy per case, so each has exactly two names
                shutil.copyfile(os.path.join(pins, "ct"), ct)
                os.link(ct, os.path.join(d, "contact.pin"))
                if where == "hidden":
                    os.chmod(d, 0)
                    self.addCleanup(os.chmod, d, 0o700)
                    if os.access(d, os.R_OK):
                        os.chmod(d, 0o700)
                        self.skipTest("running as a user who can read a mode-000 folder")
                argv = ("--pin-operator", os.path.join(pins, "op"), "--pin-contact", ct,
                        "--chain", os.path.join(pins, "chain.json"))
                r = subprocess.run([sys.executable, JOBRECORD, "check", given, *argv], capture_output=True, text=True,
                                   env=dict(os.environ, TET_CLI=v0.TET_CLI), timeout=300)
                want = {"top": "NOT CHECKED: --pin-contact: is inside the folder being checked; give a copy kept outside it",
                        "hidden": "NOT CHECKED: --pin-contact: has 2 names (a hard link), so its other name may be inside "
                                  "the folder; give a plain copy kept outside it"}[where]
                self.assertEqual((r.returncode, r.stdout.splitlines()), (1, [want]))  # the checker's own answer, run here
                self.c = v0.Console(os.path.join(self.tmp, "rwork"), ("--receive", given) + argv)
                st, j, _ = self.c.post("/api/receive/check")
                self.c.stop()
                self.c = None
                self.assertEqual((st, j.get("kind"), j.get("state"), j.get("reasons"), j.get("lines"), j.get("from")),
                                 (200, "job", "unreadable", [want[len("NOT CHECKED: "):]], [want], []), j)
                page = self.receive_page(j)
                self.assertIn('<div class="fail" role="alert" data-state="unreadable">', page)  # the refusal box, not the ok one
                self.assertNotIn("okbox", page)
                self.assertIn("This record could not be read.", page)
                self.assertIn(f'<span class="tool">{html.escape(want[len("NOT CHECKED: "):], quote=False)}</span>', page)
                self.assertNotIn("VALID", page)

    def office_rows(self, answer, lang="en"):
        """The job list as office.js draws it: its own draw, run in node on a stub page. Each row's cells' text."""
        harness = r"""
const fs = require("fs"), vm = require("vm");
const el = () => { const e = {content:"tok", textContent:"", hidden:false, dataset:{}, value:"", checked:false, href:"", kids:[],
  addEventListener(){}, appendChild(c){ e.kids.push(c); }}; return e; };
const tbody = el(), page = {};
const ctx = vm.createContext({document:{querySelector:s => s === "#jobs tbody" ? tbody : (page[s] ??= el()), querySelectorAll:() => [],
  documentElement:{}, createElement:el}, localStorage:{getItem:() => process.argv[2], setItem(){}}, fetch:() => new Promise(() => {}), window:{}, console});
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), ctx);
ctx.answer = JSON.parse(fs.readFileSync(0, "utf8"));
vm.runInContext("rows = answer; draw();", ctx);
const text = e => [e.textContent].concat(e.kids.map(text)).filter(Boolean).join(" | ");
process.stdout.write(JSON.stringify(tbody.kids.map(tr => [tr.dataset.state, text(tr)])));
"""
        r = subprocess.run(["node", "-e", harness, os.path.join(HERE, "office.js"), lang], input=json.dumps(answer),
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_only_a_record_the_checker_called_countersigned_is_drawn_as_showing_anything(self):
        import html
        unread = os.path.join(self.tmp, "unread")
        shutil.copytree(self.ours, unread)
        with open(os.path.join(unread, "record.bin"), "wb") as f:
            f.write(b"not a record")
        # the checker's own answers, through the console's receive check, for each of the four states
        answers = {}
        for want, src in (("countersigned", self.cs), ("ours-only", self.ours), ("refused", self.alien), ("unreadable", unread)):
            st, j = self.receive(src, *self.pins(self.firm))
            self.assertEqual((st, j.get("kind"), j.get("state")), (200, "job", want), j)
            answers[want] = j
        self.assertTrue(answers["refused"]["reasons"] and answers["unreadable"]["reasons"], answers)
        claim = T_RJSCOPE
        for state, j in answers.items():
            with self.subTest(page="app.js", state=state):
                page = self.receive_page(j)
                self.assertIn(f'data-state="{state}"', page)
                if state == "countersigned":
                    self.assertIn(claim, page)
                    self.assertIn('<div class="okbox" role="status"', page)
                    continue
                self.assertNotIn(claim, page)  # the sentence on what the record shows, under a record that shows nothing
                self.assertNotIn("data-scope", page)
                self.assertNotIn("okbox", page)
                self.assertNotIn('<span class="verdict">VALID', page)  # the checker's own lines may say NOT VALID
                for why in j["reasons"]:  # the checker's own line, as the checker gave it
                    self.assertIn(html.escape(why, quote=False), page)
        # the firm's list, office.js: the signed site key only on the row the checker called countersigned
        rows = [dict(j, path=["J-" + s], date="") for s, j in answers.items()]
        drawn = dict(self.office_rows(rows))
        self.assertEqual(sorted(drawn), sorted(answers))
        for state, text in drawn.items():
            with self.subTest(page="office.js", state=state):
                self.assertEqual("Site key (signed): " in text, state == "countersigned", text)
                self.assertEqual(text.startswith("Countersigned by the site"), state == "countersigned", text)
                for why in answers[state]["reasons"]:
                    self.assertIn(why, text)

    def test_the_job_list_calls_a_summary_agreed_only_when_the_checker_called_the_record_countersigned(self):
        unread = os.path.join(self.tmp, "unread")
        shutil.copytree(self.ours, unread)
        with open(os.path.join(unread, "record.bin"), "wb") as f:
            f.write(b"not a record")
        answers = {}
        for want, src in (("countersigned", self.cs), ("ours-only", self.ours), ("refused", self.alien), ("unreadable", unread)):
            st, j = self.receive(src, *self.pins(self.firm))
            self.assertEqual((st, j.get("kind"), j.get("state")), (200, "job", want), j)
            answers[want] = j
        # the checker printed a summary for the waiting and the refused record: the case the label must not call agreed
        for state, summary in (("countersigned", "box 7 placed on shelf 3"), ("ours-only", "box 8 placed on shelf 4"),
                               ("refused", "box 9 placed on shelf 5")):
            self.assertEqual(answers[state]["summary"], summary, answers[state])
        rows = [dict(j, path=["J-" + s], date="") for s, j in answers.items()]
        for lang, agreed, claims, head in (("en", "What was agreed: ", "What this file claims: ", "The record's summary"),
                                           ("ja", "合意した内容: ", "このファイルが主張している内容: ", "記録の要約")):
            drawn = dict(self.office_rows(rows, lang))
            self.assertEqual(sorted(drawn), sorted(answers))
            for state, text in drawn.items():
                with self.subTest(lang=lang, state=state):
                    summary = answers[state]["summary"]
                    self.assertEqual(agreed in text, state == "countersigned", text)
                    if state == "countersigned":
                        self.assertIn(agreed + summary, text)
                    elif summary:
                        self.assertIn(claims + summary, text)
                    else:
                        self.assertNotIn(claims, text)
        # the column's own heading states nothing about a record, in the page and in both languages of office.js
        with open(os.path.join(HERE, "office.html"), encoding="utf-8") as f:
            page = f.read()
        self.assertIn('<th data-t="thWhat">The record\'s summary</th>', page)
        with open(os.path.join(HERE, "office.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertIn('thWhat:"The record\'s summary"', js)
        self.assertIn('thWhat:"記録の要約"', js)

    # ── the firm's own labels (v1b) ──────────────────────────────────────────────────────

    def test_a_label_names_the_filing_folder_and_is_never_shown_as_the_signed_key(self):
        cs = self.put(self.cs, "cs1")
        stamp(os.path.join(cs, "countersigned.json"), 2026, 3, 15)
        before = sha_tree(cs)
        self.start()
        st, j, _ = self.c.post("/api/labels/set", {"key": self.site_ed, "label": "Harbour Bay 3"})
        self.assertEqual((st, j), (200, {"key": self.site_ed, "label": "Harbour Bay 3"}))
        self.assertEqual(os.stat(os.path.join(self.work, "labels.json")).st_mode & 0o777, 0o600)
        _, by = self.rows()
        self.assertEqual((by["cs1"]["site"][0], by["cs1"]["label"]), (self.site_ed, "Harbour Bay 3"))
        st, j, _ = self.c.post("/api/jobs/file")
        to = ["filed", "Harbour Bay 3", "2026-03", "cs1"]
        self.assertEqual([(m["to"], m["same"]) for m in j["moved"]], [(to, True)])
        self.assertEqual(sha_tree(os.path.join(self.records, *to)), before)

    def test_a_label_like_the_consoles_own_names_or_another_sites_is_refused(self):
        self.start()
        other = "tet-ed25519:" + "ab" * 32
        self.assertEqual(self.c.post("/api/labels/set", {"key": other, "label": "Harbour"})[0], 200)
        cases = [("site-" + self.site_ed[12:28], "label"), ("Site-x", "label"), ("filed", "label"), ("Filed", "label"),
                 ("a:b", "label"), (" x", "label"), (".x", "label"), ("a/b", "label"), ("x" * 65, "label"),
                 ("harbour", "label-taken"), ("HARBOUR", "label-taken")]
        for label, why in cases:
            st, j, _ = self.c.post("/api/labels/set", {"key": self.site_ed, "label": label})
            self.assertEqual((st, j.get("error")), (409 if why == "label-taken" else 400, why), label)
        st, j, _ = self.c.post("/api/labels/set", {"key": "tet-ed25519:12", "label": "x"})
        self.assertEqual((st, j.get("error")), (400, "key"))
        with open(os.path.join(self.work, "labels.json")) as f:
            self.assertEqual(json.load(f), {other: "Harbour"})

    def test_an_unreadable_labels_file_stops_filing_and_is_never_written_over(self):
        cs = self.put(self.cs, "cs1")
        path = os.path.join(self.work, "labels.json")
        with open(path, "w") as f:
            f.write("{not json")
        self.start()
        st, j, _ = self.c.post("/api/jobs/file")
        self.assertEqual((st, j.get("error")), (409, "labels"))
        self.assertTrue(os.path.isdir(cs))
        st, j, _ = self.c.post("/api/labels/set", {"key": self.site_ed, "label": "Harbour"})
        self.assertEqual((st, j.get("error")), (409, "labels"))
        with open(path) as f:
            self.assertEqual(f.read(), "{not json")

    # ── the key sheet: the firm's name as written, and Japanese (v1b) ────────────────────

    def sheet(self, query):
        st, _, body = self.c.request("GET", f"/keysheet?t={self.c.token}" + query)
        return st, body.decode()

    def test_the_key_sheet_prints_the_name_as_written_apart_from_the_key_ids(self):
        import console as C
        self.start()
        with open(os.path.join(self.firm, "device.pin")) as f:
            pin = f.read().split()
        st, text = self.sheet("&name=" + urllib.parse.quote("Kato & Sons <Ltd>"))
        self.assertEqual(st, 200)
        self.assertIn("<p class=sheet-holder>Name as written by the holder of this key: <b>Kato &amp; Sons &lt;Ltd&gt;</b>", text)
        self.assertIn(f"<pre class=sheet-keys>{pin[0]}\n{pin[1]}</pre>", text)
        self.assertLess(text.index("</pre>"), text.index("sheet-holder"))
        self.assertNotIn("sheet-holder", self.sheet("")[1])
        for bad in ("a%0Ab", "%20lead", "x" * 81):
            self.assertEqual(self.sheet("&name=" + bad)[0], 400, bad)
        st, ja = self.sheet("&lang=ja&name=" + urllib.parse.quote("加藤工業"))
        self.assertEqual(st, 200)
        self.assertIn("<html lang=ja>", ja)
        self.assertIn(C.SHEET_SAY_JA, ja)
        self.assertIn("この鍵を持つ者が書いた名前: <b>加藤工業</b>", ja)
        self.assertIn(f"<pre class=sheet-keys>{pin[0]}\n{pin[1]}</pre>", ja)
        # the Japanese sentence keeps the countersign page's own English label, which is what the page shows
        self.assertIn("「Who signed it first」", C.SHEET_SAY_JA)

    def test_every_sentence_of_the_job_pages_is_there_in_japanese_and_english(self):
        for name in ("office.js", "app.js"):
            with open(os.path.join(HERE, name)) as f:
                src = f.read()
            body = src[src.index("const T = "):]
            body = body[:min(i for i in (body.find("\nconst S = "), body.find("\nlet lang")) if i > 0)]
            r = subprocess.run(["node", "-e", body + "\nconst k = o => Object.keys(o).sort().join(',');"
                                "process.stdout.write(JSON.stringify([k(T.en), k(T.ja)]))"], capture_output=True, text=True, timeout=60)
            en, ja = json.loads(r.stdout)
            self.assertEqual(en, ja, name)
        with open(os.path.join(HERE, "office.js")) as f:
            src = f.read()
        self.assertIn("The record holds no place and no date, and a copy or a restore can change a file's date.", src)
        self.assertIn("記録には場所も日付もありません。写しや復元で、ファイルの日付が変わることがあります。", src)

    # ── round-1 review fixes (v1b) ───────────────────────────────────────────────────────

    def start_fails(self, *args):
        p = subprocess.Popen([sys.executable, v0.CONSOLE, "--work", os.path.join(self.tmp, "rw"), "--port", "0", *args],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=dict(os.environ, TET_CLI=v0.TET_CLI))
        try:
            _, err = p.communicate(timeout=30)
        except subprocess.TimeoutExpired:  # it started: stop this one console, by its own pid
            p.kill()
            p.communicate()
            return "started", ""
        return p.returncode, err

    def test_receive_pins_inside_the_folder_or_only_some_of_them_are_refused_at_start(self):
        given = os.path.join(self.tmp, "given", "J-7")
        shutil.copytree(self.cs, given)
        inside = os.path.join(given, "operator.pin")
        shutil.copyfile(os.path.join(self.firm, "device.pin"), inside)
        pins = dict(zip(self.pins(self.firm)[::2], self.pins(self.firm)[1::2]))
        rc, err = self.start_fails("--receive", given, "--pin-operator", inside, "--pin-contact", pins["--pin-contact"],
                                   "--chain", pins["--chain"])
        self.assertEqual(rc, 1)
        self.assertIn("must be kept outside the folder it checks", err)
        # on a volume that ignores case, the same folder under another spelling is still the folder
        variant = os.path.join(self.tmp, "given", "j-7", "operator.pin")
        if os.path.exists(variant):
            rc, err = self.start_fails("--receive", given, "--pin-operator", variant, "--pin-contact", pins["--pin-contact"],
                                       "--chain", pins["--chain"])
            self.assertEqual(rc, 1, "a pin inside the folder, spelled in other capitals, was taken as outside")
            self.assertIn("must be kept outside the folder it checks", err)
        rc, err = self.start_fails("--receive", given, "--pin-operator", pins["--pin-operator"])
        self.assertEqual(rc, 1)
        self.assertIn("go together: give all three, or none", err)

    def test_a_label_may_not_name_a_folder_already_filed_for_another_key(self):
        cs = self.put(self.cs, "cs1")
        self.start()
        other = "tet-ed25519:" + "cd" * 32
        self.assertEqual(self.c.post("/api/labels/set", {"key": self.site_ed, "label": "Acme"})[0], 200)
        self.assertEqual(len(self.c.post("/api/jobs/file")[1]["moved"]), 1)
        self.assertEqual(self.c.post("/api/labels/set", {"key": self.site_ed, "label": "Beta"})[0], 200)
        st, j, _ = self.c.post("/api/labels/set", {"key": other, "label": "acme"})
        self.assertEqual((st, j.get("error")), (409, "label-taken"))
        self.assertFalse(os.path.exists(cs))

    def test_a_labels_file_with_two_labels_that_fold_alike_is_unreadable(self):
        self.put(self.cs, "cs1")
        with open(os.path.join(self.work, "labels.json"), "w") as f:
            json.dump({self.site_ed: "Acme", "tet-ed25519:" + "cd" * 32: "acme"}, f)
        self.start()
        j, _ = self.rows()
        self.assertEqual(j["labels_readable"], False)
        st, j, _ = self.c.post("/api/jobs/file")
        self.assertEqual((st, j.get("error")), (409, "labels"))

    def test_invisible_or_direction_characters_are_refused_in_a_label_and_a_sheet_name(self):
        self.start()
        for label in ("filed\u200b", "Acme\u202eemca", "\ufeffAcme", "A\u00a0B", "Ac\u034fme", "A\u3164B", "A\ue000",
                      "Ac\u0080me", "Acme\u0085x", "Ac\u009bme"):
            st, j, _ = self.c.post("/api/labels/set", {"key": self.site_ed, "label": label})
            self.assertEqual((st, j.get("error")), (400, "label"), repr(label))
        for name in ("Kato\u202eLtd", "\u200b", "A\u2028B", "Ac\u0080me", "Acme\u0085x", "Ac\u009bme"):
            self.assertEqual(self.sheet("&name=" + urllib.parse.quote(name))[0], 400, repr(name))

    def test_a_hand_edited_label_never_files_two_keys_into_one_folder(self):
        site2 = fixtures.notebook_for_jobs(os.path.join(self.tmp, "site2"))
        with open(os.path.join(site2, "device.pin")) as f:
            k2 = f.read().split()[0]
        self.put(self.cs, "cs1")
        two = fixtures.job_record(os.path.join(self.tmp, "made-two"), self.firm, LOG, "box 7 placed on shelf 3",
                                  os.path.join(site2, "device.key"))
        self.start()
        self.assertEqual(self.c.post("/api/labels/set", {"key": self.site_ed, "label": "Acme"})[0], 200)
        self.assertEqual([m["from"] for m in self.c.post("/api/jobs/file")[1]["moved"]], [["cs1"]])
        self.put(self.cs, "cs3")  # the same key files into its own label's folder again
        self.assertEqual([(m["from"], m["to"][1]) for m in self.c.post("/api/jobs/file")[1]["moved"]], [(["cs3"], "Acme")])
        self.put(two, "cs2")
        with open(os.path.join(self.work, "labels.json"), "w") as f:  # edited by hand, past the API's own check
            json.dump({self.site_ed: "Beta", k2: "Acme"}, f)
        st, j, _ = self.c.post("/api/jobs/file")
        self.assertEqual((st, j["moved"]), (200, []))
        self.assertEqual([(x["path"], x.get("why", "").split(",")[0]) for x in j["left"]], [(["cs2"], "records/filed/Acme holds records of another site key")])
        self.assertEqual(sorted(os.listdir(os.path.join(self.records, "filed", "Acme", time.strftime("%Y-%m")))), ["cs1", "cs3"])
        with open(os.path.join(self.work, "labels.json"), "w") as f:
            json.dump({self.site_ed: "Beta", k2: "Gamma"}, f)
        st, j, _ = self.c.post("/api/jobs/file")
        self.assertEqual([m["to"][1] for m in j["moved"]], ["Gamma"])

    # ── v1c ──────────────────────────────────────────────────────────────────────────────

    def page_lines(self, answer, lang):
        """The filing press's answer as office.js shows it: its own filingLines, run in node on a stub page."""
        harness = r"""
const fs = require("fs"), vm = require("vm");
const [file, lang] = process.argv.slice(1);
const el = () => ({content:"tok", textContent:"", hidden:false, dataset:{}, value:"", checked:false, href:"",
  addEventListener(){}, appendChild(){}});
const ctx = vm.createContext({document:{querySelector:el, querySelectorAll:() => [], documentElement:{}, createElement:el},
  localStorage:{getItem:() => lang, setItem(){}}, fetch:() => new Promise(() => {}), window:{}, console});
vm.runInContext(fs.readFileSync(file, "utf8"), ctx);
process.stdout.write(JSON.stringify(ctx.filingLines(JSON.parse(fs.readFileSync(0, "utf8")))));
"""
        r = subprocess.run(["node", "-e", harness, os.path.join(HERE, "office.js"), lang], input=json.dumps(answer),
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_the_filing_press_shows_each_record_left_with_why_and_how_many_it_did_not_reach(self):
        import console as C
        cs = self.put(self.cs, "cs1")
        stamp(os.path.join(cs, "countersigned.json"), 2026, 3, 15)
        os.makedirs(os.path.join(self.records, "filed", self.site_dir(), "2026-03", "cs1"))  # cs1 is left: the name is taken
        self.put(self.cs, "cs2")
        self.put(self.ours, "ours1")
        self.put(self.ours, "ours2")
        keep, C.MAX_JOBS = C.MAX_JOBS, 3
        try:
            j = C.Console(self.work, self.records, v0.TET_CLI, notebook=self.firm).file_jobs()
        finally:
            C.MAX_JOBS = keep
        self.assertEqual((len(j["moved"]), len(j["left"]), j["not_reached"]), (1, 2, 1), j)
        en = self.page_lines(j, "en")
        self.assertEqual(len(en), 4, en)
        self.assertTrue(en[0].startswith("moved "), en)
        want = {"cs1": "left cs1: a folder of that name is already filed there",
                "ours1": "left ours1: Signed by us only: waiting for the site", "ours2": "left ours2: Signed by us only: waiting for the site"}
        self.assertEqual(en[1:3], [want[x["path"][-1]] for x in j["left"]])
        self.assertEqual(en[3], "not reached: 1 more records (at most 3 are checked in one press)")
        ja = self.page_lines(j, "ja")
        self.assertEqual([ln.split(" ")[0] for ln in ja], ["移動", "残した", "残した", "届かなかった:"], ja)
        # nothing moved is not "nothing to file" while a record was left
        self.assertEqual(self.page_lines({"moved": [], "left": [{"path": ["a"], "state": "ours-only"}], "not_reached": 0, "max": 3}, "en"),
                         ["left a: Signed by us only: waiting for the site"])
        self.assertEqual(self.page_lines({"moved": [], "left": [], "not_reached": 0, "max": 3}, "en"),
                         ["Nothing to file: there is no record outside filed/."])

    def test_a_folder_name_over_128_characters_is_named_for_its_length(self):
        self.put(self.ours, "M" * 129)
        self.put(self.ours, "L" * 128)
        for n in ("x\u2028moved a", "y\u0085"):  # a line break inside a name would let it pose as another line
            self.put(self.ours, n)
        self.start()
        _, by = self.rows()
        self.assertEqual((by["M" * 129]["state"], by["M" * 129]["reasons"]), ("unreadable", ["a folder name is longer than 128 characters"]))
        self.assertEqual(by["L" * 128]["state"], "ours-only")
        for n in ("x\u2028moved a", "y\u0085"):
            self.assertEqual((by[n]["state"], by[n]["reasons"]), ("unreadable", ["a folder name holds a control or line-breaking character"]), repr(n))
        # the filing press names the same reason for each record it leaves
        left = {tuple(x["path"]): x.get("why") for x in self.c.post("/api/jobs/file")[1]["left"]}
        self.assertEqual(left[("M" * 129,)], "a folder name is longer than 128 characters")
        self.assertIsNone(left[("L" * 128,)])

    def test_a_countersigned_file_gone_after_the_check_leaves_the_record_and_filing_goes_on(self):
        import console as C
        cs = self.put(self.cs, "cs1")
        self.put(self.cs, "cs2")
        con = C.Console(self.work, self.records, v0.TET_CLI, notebook=self.firm)
        check = con.check_job
        def check_then_remove(names, path):
            row = check(names, path)
            if names == ["cs1"]:
                os.remove(os.path.join(path, "countersigned.json"))
            return row
        con.check_job = check_then_remove
        try:
            j = con.file_jobs()
        except Exception as e:  # the press must name the record it left, not end
            self.fail(f"the filing press ended: {type(e).__name__}: {e}")
        self.assertEqual(j["left"], [{"path": ["cs1"], "state": "countersigned", "why": "its countersigned file went away after the check; not filed"}])
        self.assertEqual([m["from"] for m in j["moved"]], [["cs2"]])
        self.assertTrue(os.path.isfile(os.path.join(cs, "record.bin")))

    def test_a_site_key_file_that_cannot_be_written_whole_is_removed_and_the_label_still_files_later(self):
        import console as C
        self.put(self.cs, "cs1")
        with open(os.path.join(self.work, "labels.json"), "w") as f:
            json.dump({self.site_ed: "Acme"}, f)
        con = C.Console(self.work, self.records, v0.TET_CLI, notebook=self.firm)
        real = C.os.fdopen
        class Full:
            def __init__(self, fd): self.f = real(fd, "w")
            def __enter__(self): return self
            def __exit__(self, *a): self.f.close()
            def write(self, s): self.f.write(s[:3]); self.f.flush(); raise OSError(28, "No space left on device")
        C.os.fdopen = lambda fd, mode: Full(fd)
        try:
            j = con.file_jobs()
        finally:
            C.os.fdopen = real
        self.assertEqual((j["moved"], [x["path"] for x in j["left"]]), ([], [["cs1"]]), j)
        self.assertFalse(os.path.lexists(os.path.join(self.records, "filed", "Acme", ".site-key")))
        self.assertEqual([m["to"][1] for m in con.file_jobs()["moved"]], ["Acme"])


    def test_a_site_key_file_that_cannot_be_made_leaves_no_label_folder_and_the_label_still_files_later(self):
        import console as C
        self.put(self.cs, "cs1")
        with open(os.path.join(self.work, "labels.json"), "w") as f:
            json.dump({self.site_ed: "Acme"}, f)
        con = C.Console(self.work, self.records, v0.TET_CLI, notebook=self.firm)
        real = C.os.open
        def full(path, *a, **k):
            if os.path.basename(path) == C.SITE_KEY_NAME:
                raise OSError(28, "No space left on device")
            return real(path, *a, **k)
        C.os.open = full
        try:
            j = con.file_jobs()
        finally:
            C.os.open = real
        self.assertEqual((j["moved"], [x["path"] for x in j["left"]]), ([], [["cs1"]]), j)
        self.assertFalse(os.path.lexists(os.path.join(self.records, "filed", "Acme")))
        self.assertEqual([m["to"][1] for m in con.file_jobs()["moved"]], ["Acme"])


def v0_notice():
    import console as C
    return C.NOTICE


@unittest.skipUnless(os.path.isfile(v0.TET_CLI) and shutil.which("node"), "set TET_CLI and put node on PATH")
class CheckLists(v0.Base):
    """The tool's Shows list on the console's record and hand-over steps and on the receiver's page, as app.js draws
    it, on the real tools' answers: headed "Shows" only under VALID, "A pass would show" under INVALID."""

    def draw(self, code, answer, lang):
        harness = r"""
const fs = require("fs"), vm = require("vm");
const card = {innerHTML:""};
const el = () => ({content:"tok", textContent:"", hidden:false, dataset:{}, value:"", checked:false, href:"",
  classList:{add(){}, remove(){}, toggle(){}}, addEventListener(){}, appendChild(){}});
const ctx = vm.createContext({document:{querySelector:s => s === "#card" ? card : el(), querySelectorAll:() => [],
  documentElement:{}, createElement:el, body:el(), addEventListener(){}}, localStorage:{getItem:() => process.argv[3], setItem(){}},
  fetch:() => new Promise(() => {}), window:{}, console});
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), ctx);
ctx.answer = JSON.parse(fs.readFileSync(0, "utf8"));
const out = vm.runInContext("S.busy = false; S.fail = null; S.folder = 'f'; S.result = answer; " + process.argv[2], ctx);
process.stdout.write(typeof out === "string" ? out : card.innerHTML);
"""
        r = subprocess.run(["node", "-e", harness, os.path.join(HERE, "app.js"), code, lang], input=json.dumps(answer),
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def tamper_record(self, name):
        rec = os.path.join(self.records, name, "records", "2.json")
        with open(rec, "rb") as f:
            raw = f.read()
        self.assertIn(b"22", raw)
        with open(rec, "wb") as f:
            f.write(raw.replace(b"22", b"23", 1))

    def tamper_handover(self, d):
        enc = os.path.join(d, "aircraft-A", "encounters")
        target = os.path.join(enc, sorted(os.listdir(enc))[0], "seen.0.json")
        with open(target) as f:
            body = f.read()
        m = re.search(r'"alt_m"\s*:\s*(-?[0-9.]+)', body)
        self.assertIsNotNone(m)
        with open(target, "w") as f:
            f.write(body[:m.start(1)] + "999" + body[m.end(1):])

    def test_a_check_that_did_not_pass_heads_the_tools_list_as_what_a_pass_would_show(self):
        rec, ho = self.machine()[0], self.handover()[0]
        answers = {}
        for what, route, name, tamper in (("record", "/api/record/check", rec, lambda: self.tamper_record(rec)),
                                          ("handover", "/api/handover/check", ho,
                                           lambda: self.tamper_handover(os.path.join(self.records, ho)))):
            for verdict in ("VALID", "INVALID"):
                if verdict == "INVALID":
                    tamper()
                st, j, _ = self.c.post(route, {"path": [name]})
                self.assertEqual((st, j.get("verdict")), (200, verdict), j)
                self.assertTrue(j["shows"], j)  # the tool printed its Shows list in both cases: the case that matters
                answers[what, verdict] = j
        # the receiver's page, on a copy of the hand-over as given, checked by the real tool through --receive
        given = os.path.join(self.tmp, "given", "bay3")
        fixtures.handover(os.path.dirname(given), "bay3")
        for verdict in ("VALID", "INVALID"):
            if verdict == "INVALID":
                self.tamper_handover(given)
            c = v0.Console(os.path.join(self.tmp, "rwork-" + verdict), ("--receive", given))
            try:
                st, j, _ = c.post("/api/receive/check")
            finally:
                c.stop()
            self.assertEqual((st, j.get("verdict")), (200, verdict), j)
            answers["receive", verdict] = j
        words = {"en": ("<h2>Shows</h2>", "<h2>A pass would show</h2>", "What this check shows", "What a pass would show"),
                 "ja": ("<h2>分かること</h2>", "<h2>通れば分かること</h2>", "この確認で分かること", "確認が通れば分かること")}
        for (what, verdict), j in answers.items():
            p = "s4" if what == "record" else "s5"
            code = "renderReceive()" if what == "receive" else f'result("{p}ok", "{p}bad", "{p}again")'
            for lang, (shows, would, title, wtitle) in words.items():
                with self.subTest(page=what, verdict=verdict, lang=lang):
                    page = self.draw(code, j, lang)
                    ok = verdict == "VALID"
                    self.assertEqual(shows in page, ok, page)
                    self.assertEqual(would in page, not ok, page)
                    self.assertEqual(title in page, ok, page)
                    self.assertEqual(wtitle in page, not ok, page)
                    self.assertIn(html.escape(j["shows"][0], quote=False).replace("'", "&#39;"), page)  # the tool's own list, still drawn


if __name__ == "__main__":
    unittest.main()
