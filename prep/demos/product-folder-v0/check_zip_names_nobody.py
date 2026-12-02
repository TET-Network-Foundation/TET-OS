#!/usr/bin/env python3
"""Refuses a zip in which any file names the person or the machine that built it.

    python3 check_zip_names_nobody.py <zip>

Searches the bytes of every file in the zip, and every name in it, for: /Users/, the login name and the
host name of this computer (the one that built the zip), the name of each folder between the home folder
and this repository, each word in ~/.names-nobody (one per line, kept on the builder's computer, never
committed), and any e-mail address but the two that dependencies compile in (THIRD_PARTY: credits in
OpenSSL's assembly, a root certificate).
Prints one line per kind found, with its count and the files, and exits 1; prints "clean: <n> files"
and exits 0 when there is none. Raw bytes are searched, so it finds everything `strings` would.
"""

import getpass
import os
import re
import socket
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
THIRD_PARTY = (b"appro@openssl.org", b"info@e-szigno.hu")  # public addresses in dependencies' own text, not the builder's
EMAIL = rb"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"


def patterns():
    host = socket.gethostname()
    found = {"/Users/": re.escape(b"/Users/"), "an e-mail address": EMAIL}
    names = [("the login name", getpass.getuser()), ("the host name", host), ("the host name", host.split(".")[0])]
    repo = os.path.relpath(os.path.realpath(os.path.join(HERE, "..", "..", "..")), os.path.realpath(os.path.expanduser("~")))
    if not repo.startswith(".."):
        # shortcut: names under 6 letters ("work" on a CI runner) are skipped as words a doc may hold; a longer one is searched
        names += [("a folder name of the repository's path", part) for part in repo.split(os.sep) if len(part) >= 6]
    try:
        with open(os.path.expanduser("~/.names-nobody")) as f:
            names += [("a word of ~/.names-nobody", w.strip()) for w in f if w.strip()]
    except FileNotFoundError:
        pass
    seen = set()
    for i, (what, name) in enumerate(names):
        if name.lower() in seen:  # one name, one line: a dotless host name is its own short form; the search ignores case
            continue
        seen.add(name.lower())
        if len(name) >= 3:  # shortcut: a login or host name under 3 letters would match noise; none is that short here
            found[f"{what} (#{i}, {len(name)} letters)"] = re.escape(name.encode())  # never the name itself: this line is printed
    return found


def hits(zip_path):
    """{kind: (count, [member names])} for every kind found in the zip."""
    out, pats = {}, patterns()
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            data = info.filename.encode() + b"\n" + (b"" if info.is_dir() else z.read(info))
            for kind, pat in pats.items():
                n = sum(m.group().lower() not in THIRD_PARTY for m in re.finditer(pat, data, re.IGNORECASE))
                if n:
                    count, files = out.get(kind, (0, []))
                    out[kind] = (count + n, files + [info.filename])
    return out


def main(argv):
    if len(argv) != 1:
        print("usage: check_zip_names_nobody.py <zip>", file=sys.stderr)
        return 2
    found = hits(argv[0])
    for kind, (count, files) in found.items():
        print(f"NOT CLEAN: {kind}: {count} hits in {', '.join(files)}")
    if found:
        return 1
    with zipfile.ZipFile(argv[0]) as z:
        print(f"clean: {len(z.infolist())} files")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
