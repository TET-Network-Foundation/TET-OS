#!/usr/bin/env python3
"""check_zip_names_nobody.py on zips made here: each kind it looks for is planted on its own, in a file's
bytes or in a file's name, and refused with its count; a zip without them passes.

    python3 -m unittest test_check_zip_names_nobody
"""

import getpass
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(HERE, "check_zip_names_nobody.py")


class NamesNobody(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="zip-names-")
        self.addCleanup(shutil.rmtree, self.tmp)

    def check(self, files, env=None):
        z = os.path.join(self.tmp, f"{len(os.listdir(self.tmp))}.zip")
        with zipfile.ZipFile(z, "w") as f:
            for name, data in files.items():
                f.writestr(name, data)
        return subprocess.run([sys.executable, TOOL, z], capture_output=True, text=True, timeout=60, env=env)

    def test_a_clean_zip_passes(self):
        r = self.check({"a/tet-cli": b"\x00/rustc/abc/library/core/src/panic.rs\x00/cargo/registry/x.rs appro@openssl.org0",
                        "a/START-HERE.md": b"open Terminal in this folder"})
        self.assertEqual((r.returncode, r.stdout), (0, "clean: 2 files\n"))

    def test_each_kind_is_refused_with_its_count(self):
        login, host = getpass.getuser(), socket.gethostname()
        for kind, data in (("/Users/", b"/Users/x/a.rs /Users/x/b.rs"), ("an e-mail address", b"by someone@example.org."),
                           ("the login name", b"\x00" + login.encode() + b"\x00" + login.upper().encode()),
                           ("the host name", host.split(".")[0].encode())):
            with self.subTest(kind=kind):
                r = self.check({"a/tet-cli": data, "a/clean.md": b"nothing"})
                self.assertEqual(r.returncode, 1, r.stdout)
                n = 2 if kind in ("/Users/", "the login name") else 1
                line = [ln for ln in r.stdout.splitlines() if ln.startswith(f"NOT CLEAN: {kind}")]
                self.assertEqual(len(line), 1, r.stdout)
                self.assertTrue(line[0].endswith(f": {n} hits in a/tet-cli"), line[0])
                self.assertNotIn(login, r.stdout)  # the count and the file, never the name it found

    def test_a_name_in_a_file_name_is_refused(self):
        r = self.check({"x/Users/notes.md": b"nothing"})
        self.assertEqual(r.returncode, 1)
        self.assertIn("NOT CLEAN: /Users/: 1 hits in x/Users/notes.md", r.stdout)

    def test_a_folder_name_of_the_repositorys_path_is_refused(self):
        repo = os.path.relpath(os.path.realpath(os.path.join(HERE, "..", "..", "..")), os.path.realpath(os.path.expanduser("~")))
        parts = [p for p in repo.split(os.sep) if len(p) >= 6 and not repo.startswith("..")]
        if not parts:
            self.skipTest("the repository is not below the home folder here")
        r = self.check({"a/tet-cli": b"\x00src/" + parts[-1].encode() + b"/x.rs\x00"})
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("NOT CLEAN: a folder name of the repository's path", r.stdout)
        self.assertNotIn(parts[-1], r.stdout)

    def test_a_word_of_the_builders_own_list_is_refused(self):
        home = os.path.join(self.tmp, "home")
        os.makedirs(home)
        with open(os.path.join(home, ".names-nobody"), "w") as f:
            f.write("\nplanted-word\n\n")
        r = self.check({"a/START-HERE.md": b"see ~/planted-word/notes"}, env={**os.environ, "HOME": home})
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("NOT CLEAN: a word of ~/.names-nobody", r.stdout)
        self.assertNotIn("planted-word", r.stdout)

    def names_found(self, login, host, data):
        """In-process, with this computer's login and host name replaced: (host-name keys, NOT CLEAN kinds for data)."""
        sys.path.insert(0, HERE)
        self.addCleanup(sys.path.remove, HERE)
        import check_zip_names_nobody as tool
        z = os.path.join(self.tmp, "names.zip")
        with zipfile.ZipFile(z, "w") as f:
            f.writestr("a/tet-cli", data)
        with mock.patch("getpass.getuser", return_value=login), mock.patch("socket.gethostname", return_value=host):
            keys = [k for k in tool.patterns() if k.startswith(("the host name", "the login name"))]
            return keys, sorted(k for k in tool.hits(z) if k.startswith(("the host name", "the login name")))

    def test_a_dotless_host_name_is_searched_and_reported_once(self):
        keys, found = self.names_found("qzlogin", "qzhostname", b"\x00qzhostname\x00")
        self.assertEqual(keys, ["the login name (#0, 7 letters)", "the host name (#1, 10 letters)"])
        self.assertEqual(found, ["the host name (#1, 10 letters)"])

    def test_a_dotted_host_name_is_searched_whole_and_short(self):
        keys, found = self.names_found("qzlogin", "qzhostname.local", b"\x00qzhostname.local\x00")
        self.assertEqual(keys, ["the login name (#0, 7 letters)", "the host name (#1, 16 letters)", "the host name (#2, 10 letters)"])
        self.assertEqual(found, ["the host name (#1, 16 letters)", "the host name (#2, 10 letters)"])

    def test_a_login_name_equal_to_the_short_host_name_is_reported_once(self):
        keys, found = self.names_found("qzhostname", "QZHOSTNAME.local", b"\x00qzhostname\x00")
        self.assertEqual(keys, ["the login name (#0, 10 letters)", "the host name (#1, 16 letters)"])
        self.assertEqual(found, ["the login name (#0, 10 letters)"])

    def test_only_the_two_third_party_addresses_pass_and_only_whole(self):
        for addr in (b"xappro@openssl.org", b"appro@openssl.org.example.com", b"info@e-szigno.hu.example.com"):
            with self.subTest(addr=addr):
                self.assertEqual(self.check({"a": b" " + addr + b" "}).returncode, 1)
        self.assertEqual(self.check({"a": b"\x10info@e-szigno.hu0\x1d appro@openssl.org>"}).returncode, 0)


if __name__ == "__main__":
    unittest.main()
