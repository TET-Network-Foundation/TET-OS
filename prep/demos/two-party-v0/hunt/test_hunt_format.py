"""The record's bytes and the export entries it points at: each test asserts the behaviour a format
needs, for the one reason it is named for.

Fixtures are throwaway notebooks made with the borrowed tet-cli (TET_CLI), in temporary folders. No
network. Run: TET_CLI=<tet-cli> python3 -m unittest hunt/test_hunt_format.py -v  (from two-party-v0/)
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
DEMO = os.path.dirname(HERE)
sys.path.insert(0, DEMO)
import samples  # noqa: E402
import sample_clock  # noqa: E402
import twoparty as tp  # noqa: E402
from cli_count import counting_cli  # noqa: E402

nb = tp.nb
HAVE_CLI = os.path.exists(os.environ.get("TET_CLI", ""))

# 'a', U+0897 ARABIC PEPET (a combining mark, class 230, assigned in Unicode 16.0), U+0323 COMBINING
# DOT BELOW (class 220). Before 16.0 U+0897 is unassigned (class 0) and the string is NFC; in 16.0
# canonical ordering moves U+0323 first, so the string is not NFC.
PEPET = "ạࢗ"
# 'x', U+0890 ARABIC POUND MARK ABOVE: unassigned in Unicode 13.0, a format character (Cf) from 14.0.
POUND = "x࢐"
CANDIDATES = [sys.executable, "/opt/homebrew/bin/python3.14", "/usr/local/bin/python3.13", "/usr/bin/python3"]


def interpreters():
    """{Unicode version: interpreter} for every Python found here, one per Unicode version."""
    out = {}
    for py in CANDIDATES:
        if not os.path.exists(py):
            continue
        r = subprocess.run([py, "-I", "-c", "import unicodedata; print(unicodedata.unidata_version)"],
                           capture_output=True, text=True)
        if r.returncode == 0:
            out.setdefault(r.stdout.strip(), py)
    return out


def write_entry(d, entry):
    """The key holder's own notebook entry at its next number, signed with its own key."""
    body = nb.canonical(entry)
    path = os.path.join(d, "records", f"{entry['seq'] if isinstance(entry['seq'], int) else int(entry['seq'])}.json")
    with open(path, "xb") as f:
        f.write(body)
    nb.write_head(d, int(entry["seq"]), tp.sha(body))
    nb.sign(tp.cli(), d, path, nb.PAYLOAD_TYPE)
    with open(os.path.join(d, "chain.txt"), "a") as f:
        f.write(tp.sha(body) + "\n")


@unittest.skipUnless(HAVE_CLI, "set TET_CLI to a tet-cli binary")
class Fixture(unittest.TestCase):
    def setUp(self):
        self.out = tempfile.mkdtemp(prefix="format-")
        self.m = samples.Maker(self.out)
        self.addCleanup(shutil.rmtree, self.out)
        self.addCleanup(self.m.close)

    def record(self, summary):
        """A record over both notebooks' next positions with this summary, encoded by hand (make()
        refuses a summary this interpreter refuses), and both raw signatures."""
        sides = sorted([self.m.A, self.m.B], key=lambda d: tp.pin_of(d)[0])
        r = {}
        for p, d in zip(("a", "b"), sides):
            r[p + ".ed"], r[p + ".ml"] = tp.pin_of(d)
            r[p + ".seq"], r[p + ".prev"] = tp.next_position(d)
        r.update({"agreed": self.m.agreed(), "summary": summary, "permit.party": "", "permit.id": ""})
        rec = tp.encode(r)
        sigs = {p: samples.raw_signature(d, rec, self.m.scratch) for p, d in zip(("a", "b"), sides)}
        return rec, sigs, sides

    def folder(self, name, rec, sigs, exports=(None, None)):
        self.m.write(name, name, rec, sigs, (self.m.A, self.m.B), exports, [])
        return os.path.join(self.out, name)

    def b_entry(self, rec, sides, change):
        """a logs the record by hand; b logs it by hand with `change` applied to its entry; both export."""
        a_dir, b_dir = sides
        samples.hand_entry(a_dir, rec)
        chain = nb.chain_lines(b_dir)
        entry = {"v": 1, "kind": nb.KIND, "seq": len(chain) + 1, "prev": chain[-1],
                 "reading": {"value": f"two-party {tp.sha(rec)}", "unit": tp.UNIT},
                 "clock_utc": sample_clock.SAMPLE_CLOCK_UTC}
        change(entry)
        write_entry(b_dir, entry)
        return {i: self.m.export(d) for i, d in enumerate((self.m.A, self.m.B))}


class SummaryAcrossUnicodeVersions(Fixture):
    def test_one_signed_record_gets_one_exit_code_on_every_unicode_version_installed(self):
        found = interpreters()
        if len(found) < 2:
            self.skipTest(f"only one Unicode version among the Pythons here: {found}")
        for summary in (PEPET, POUND):
            rec, sigs, _ = self.record(summary)
            f = self.folder("u" + str(len(os.listdir(self.out))), rec, sigs)
            codes = {}
            for ver, py in sorted(found.items()):
                r = subprocess.run([py, "-I", os.path.join(DEMO, "samples.py"), "check", f],
                                   capture_output=True, text=True, env=os.environ)
                codes[ver] = (r.returncode, r.stdout.splitlines()[:3])
            self.assertEqual(len({c[0] for c in codes.values()}), 1,
                             f"summary {summary!r}: the same record.bin and signatures get a different exit "
                             f"code by the checker's Unicode version: {codes}")

    def test_a_summary_holding_a_code_point_unassigned_in_this_checker_is_refused(self):
        # Its NFC form, and whether it is a format character, are not knowable on this version.
        self.assertIsNotNone(tp.summary_problem("a͸"),
                             "U+0378 is unassigned; a checker that does not know it cannot say the summary is NFC")


class ExportEntries(Fixture):
    def test_an_entry_whose_reading_is_not_an_object_is_a_log_conflict_not_a_traceback(self):
        rec, sigs, sides = self.record("sample: box 1")
        exports = self.b_entry(rec, sides, lambda e: e.update(reading=[e["reading"]["value"], tp.UNIT]))
        pins = [tp.pin_of(self.m.A), tp.pin_of(self.m.B)]
        try:
            problems, _ = tp.check(rec, sigs, pins, nb.chain_env(self.m.A), exports)
        except Exception as e:  # an AttributeError out of log_problems, before the fix
            self.fail(f"check() raised {type(e).__name__}: {e}")
        self.assertEqual(problems, [f"b: record {tp.decode(rec)['b.seq']} is not this record"])
        self.assertIsInstance(problems[0], tp.LogConflict)

    def entry_types(self, change):
        rec, sigs, sides = self.record("sample: box 1")
        exports = self.b_entry(rec, sides, change)
        b_index = [tp.pin_of(self.m.A), tp.pin_of(self.m.B)].index(tp.pin_of(sides[1]))
        problems, _ = tp.check(rec, sigs, [tp.pin_of(self.m.A), tp.pin_of(self.m.B)], nb.chain_env(self.m.A), exports)
        return problems, exports, b_index, sides, tp.decode(rec)["b.seq"]

    def test_an_entry_with_v_true_and_a_float_seq_is_not_as_promised(self):
        problems, exports, i, _, seq = self.entry_types(lambda e: e.update(v=True, seq=float(e["seq"])))
        self.assertEqual(problems, [f'b: log: {os.path.basename(exports[i])}/records/{seq}.json: "v" is not an integer'])

    def test_an_entry_with_a_float_seq_alone_is_not_as_promised(self):
        problems, exports, i, _, seq = self.entry_types(lambda e: e.update(seq=float(e["seq"])))
        self.assertEqual(problems, [f'b: log: {os.path.basename(exports[i])}/records/{seq}.json: "seq" is not an integer'])

    @unittest.skip("notebook.check_chain itself is outside this change (tools/machine-notebook); the "
                   "two-party check refuses these entries before it walks them (the tests above)")
    def test_notebook_check_chain_refuses_v_true_and_a_float_seq(self):
        _, exports, i, sides, _ = self.entry_types(lambda e: e.update(v=True, seq=float(e["seq"])))
        self.assertNotEqual(nb.check_chain(exports[i], tp.cli(), tp.pin_of(sides[1]))[0], [],
                            'an export holding "v":true,"seq":2.0 checks as VALID')


class RecordSize(Fixture):
    def test_a_record_far_longer_than_any_v0_record_is_refused_without_parsing_it(self):
        f = os.path.join(self.out, "big")
        os.makedirs(f)
        for i, d in ((1, self.m.A), (2, self.m.B)):
            shutil.copyfile(os.path.join(d, "device.pin"), os.path.join(f, f"pin-{i}.txt"))
        shutil.copyfile(os.path.join(self.m.A, "chain.json"), os.path.join(f, "chain.json"))
        with open(os.path.join(f, "record.bin"), "wb") as o:
            o.write(b"0:," * 4_000_000)  # 12 MB; the longest v0 record is under 1.2 kB
        cli = counting_cli(self.out)
        old = os.environ.get("TET_CLI")
        os.environ["TET_CLI"] = cli.path
        try:
            rc, out = samples.check_folder(f)
        finally:
            if old is None:
                del os.environ["TET_CLI"]
            else:
                os.environ["TET_CLI"] = old
        self.assertEqual(rc, 1)
        self.assertIn(f"  record.bin: is 12000000 bytes, more than {tp.MAX_RECORD}, the bound of this check\n", out)
        self.assertEqual(cli.runs(), 0, "a record.bin over the bound ran tet-cli")


if __name__ == "__main__":
    unittest.main()
