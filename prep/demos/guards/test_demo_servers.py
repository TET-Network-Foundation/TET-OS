#!/usr/bin/env python3
"""Every local demo server under prep/demos answers only its own loopback page.

The guard finds the servers by itself: it reads every program under prep/demos (a file whose name
ends in a script type, PROGRAM below, or that starts with "#!" or is executable), in any folder; only
a vendored file whose sha256 its folder's SHA256SUMS lists is left out. It picks out each one that
names a way to serve or listen (MARKERS below), or the shared rule, local_server. Each such file must
be one of:

  - local_server.py, the rule itself;
  - a server: it calls local_server.serve() or local_server.make_server(), its handler class is a
    local_server.Handler, and it builds no HTTPServer of its own. The guard starts it
    (python3 <file> --work <empty folder> --port 0), reads the address it prints, and asserts:
      * every socket the started Python process binds or listens on is that one address,
        127.0.0.1:<port> (the process records them; a second listener fails);
      * a plain request from its own page (Host 127.0.0.1:<port> or localhost:<port>) is answered;
      * another Host, a second Host, or no Host: refused, 403 "host";
      * a foreign Origin, Origin "null", or a second Origin: refused, 403 "origin";
      * each route in its STATE_PATHS, asked by any method but POST: refused, 405 "method";
      * a POST to a state route from its own page is not refused by the rule;
  - listed in NOT_SERVERS with the reason it is not one; a listed file that is gone or no longer
    names a marker fails the guard (the list cannot go stale), and a listed file other than a test
    harness may not name a listening call.

So a new server without the rule fails the guard, and so does a server whose rule is taken out.

Not judged: a server that no program under prep/demos names; sockets of the programs a server
starts (tet-cli); servers outside prep/demos; whether STATE_PATHS lists every route that changes state
(review reads that); a program on this machine that writes its own headers (a local program can
always talk to a local server).

    TET_CLI=... python3 prep/demos/guards/test_demo_servers.py
"""

import http.client
import json
import os
import re
import ast
import hashlib
import select
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
DEMOS = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(DEMOS))
PROGRAM = re.compile(r"\.(py|pyw|pyz|sh|bash|zsh|command|mjs|cjs|js|jsx|ts|mts|cts|tsx|rb|php|pl|lua|go|rs|c|cc|swift)$", re.I)
MARKERS = re.compile(r"local_server|http\.server|from\s+http\s+import|HTTPServer|TCPServer|UDPServer|socketserver"
                     r"|\bsocket\b|start_server|create_server|wsgiref|xmlrpc|aiohttp|flask|bottle|tornado|uvicorn"
                     r"|websockets|serve_forever|handle_request|\blisten\b|createServer|Deno\.serve|Bun\.serve"
                     r"|\bnc\b|\bncat\b|netcat|socat|\bphp\b|httpd|\bserve\b|-run\b", re.I)
LISTENING = re.compile(r"HTTPServer\(|TCPServer\(|serve_forever|\.listen\(|createServer|start_server|create_server"
                       r"|SOCK_STREAM|AF_INET|Deno\.serve|Bun\.serve|\bnc -l|socat")
NOT_SERVERS = {
    "robot-sim/copy_cases.py": ("makes a Unix socket file as a test case for the folder checks; never listens", False),
    "robot-sim/encounter/encounter.py": ("names a socket only as a kind of file the checker refuses", False),
    "robot-sim/px4/fly_px4.py": ("receives PX4 SITL's MAVLink on a 127.0.0.1 port and refuses any other; serves no page", False),
    "robot-sim/px4/ulogsign.py": ("names a socket only as a kind of file the checker refuses", False),
    "robot-sim/controls.sh": ("copies the shared rule into its scratch copy; serves nothing", False),
    "agent-console/controls.sh": ("copies the shared rule into its scratch copy; serves nothing", False),
    "sign-in-with-tet/controls.sh": ("copies the shared rule into its scratch copy; serves nothing", False),
    "console-v0/controls.sh": ("copies the shared rule into its scratch copy; serves nothing", False),
    "console-v0/controls_v1.sh": ("copies the shared rule into its scratch copy; serves nothing", False),
    "two-party-v0/twoparty.py": ("names a socket only as a kind of file the checker refuses", False),
    "two-party-v0/test_samples.py": ("reads socket.gethostname() to look for this computer's name in samples; never listens", False),
    "two-party-v0/hunt/test_hunt_inputs.py": ("binds a Unix socket file as a test case for the input checks; never listens", False),
    "robot-sim/test_robotsim.py": ("test harness: starts robotsim's own handler on 127.0.0.1", True),
    "agent-console/test_console.py": ("test harness: starts console's own handler on 127.0.0.1", True),
    "console-v0/test_console_v0.py": ("test harness: starts console-v0's console.py and tries this computer's network address", True),
    "product-folder-v0/check_zip_names_nobody.py": ("reads socket.gethostname() to look for this computer's name in the zip; never listens", False),
    "product-folder-v0/test_check_zip_names_nobody.py": ("plants socket.gethostname() in a test zip; never listens", False),
    "product-folder-v0/tet_operator.py": ("names FIRST-RUN-ON-A-MAC.md, a page; serves nothing", False),
    "product-folder-v0/test_tet_operator.py": ("names FIRST-RUN-ON-A-MAC.md, a page; serves nothing", False),
    "product-folder-v0/make_firm_folder.sh": ("names FIRST-RUN-ON-A-MAC.md, a page; serves nothing", False),
    "guards/test_demo_servers.py":("this guard; it names the markers it looks for", True),
    "guards/controls_servers.sh": ("this guard's controls; it writes a server without the rule", True),
}
START_S = 240
# Loaded into each started server (PYTHONPATH): records every address a socket binds or listens on.
RECORDER = """
import os, socket
_log = os.environ["DEMO_GUARD_SOCKETS"]
def _note(kind, sock):
    try:
        addr = sock.getsockname()
    except OSError:
        addr = None
    with open(_log, "a") as f:
        f.write(repr((kind, int(sock.family), int(sock.type), addr)) + "\\n")
_bind, _listen = socket.socket.bind, socket.socket.listen
def bind(self, *a):
    r = _bind(self, *a)
    _note("bind", self)
    return r
def listen(self, *a):
    r = _listen(self, *a)
    _note("listen", self)
    return r
socket.socket.bind, socket.socket.listen = bind, listen
"""


def pinned_vendor(p):
    """True for a file under a vendor/ folder whose sha256 that folder's SHA256SUMS (at any level) lists."""
    parts = os.path.relpath(p, DEMOS).split(os.sep)
    if "vendor" not in parts:
        return False
    with open(p, "rb") as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    d = os.path.dirname(p)
    while len(os.path.relpath(d, DEMOS).split(os.sep)) >= parts.index("vendor") + 1 and d.startswith(DEMOS):
        sums = os.path.join(d, "SHA256SUMS")
        if os.path.isfile(sums):
            rel = os.path.relpath(p, d).replace(os.sep, "/")
            with open(sums, encoding="utf-8", errors="replace") as fh:
                for ln in fh:
                    f = ln.split()
                    if len(f) == 2 and f[0] == digest and f[1].lstrip("*").lstrip("./") == rel:
                        return True
        d = os.path.dirname(d)
    return False


def is_program(p, name):
    if PROGRAM.search(name) or os.access(p, os.X_OK):
        return True
    with open(p, "rb") as f:
        return f.read(2) == b"#!"


def tracked_files():
    for d, dirs, files in os.walk(DEMOS):
        dirs[:] = sorted(x for x in dirs if x != "__pycache__")
        for f in sorted(files):
            p = os.path.join(d, f)
            if os.path.isfile(p) and not os.path.islink(p) and is_program(p, f) and not pinned_vendor(p):
                yield os.path.relpath(p, DEMOS).replace(os.sep, "/")


def text(rel):
    with open(os.path.join(DEMOS, rel), "rb") as f:
        return f.read().decode("utf-8", "replace")


def found():
    return [rel for rel in tracked_files() if MARKERS.search(text(rel))]


def is_server(rel):
    """A Python file that calls local_server.serve() or local_server.make_server() (read as code, not text)."""
    if not rel.endswith(".py"):
        return False
    try:
        tree = ast.parse(text(rel))
    except SyntaxError:
        return False
    return any(isinstance(n, ast.Call) and ast.unparse(n.func) in ("local_server.serve", "local_server.make_server")
               for n in ast.walk(tree))


def state_paths(rel):
    """STATE_PATHS of the module's local_server.Handler subclass(es), read from its source."""
    out, handlers = [], 0
    for node in ast.walk(ast.parse(text(rel))):
        if isinstance(node, ast.ClassDef) and any(ast.unparse(b) == "local_server.Handler" for b in node.bases):
            handlers += 1
            for st in node.body:
                if isinstance(st, ast.Assign) and any(getattr(t, "id", None) == "STATE_PATHS" for t in st.targets):
                    out += list(ast.literal_eval(st.value))
    return handlers, out


def servers():
    return [rel for rel in found() if rel != "local_server.py" and is_server(rel)]


class Discovery(unittest.TestCase):
    def test_every_file_that_can_serve_is_a_ruled_server_or_listed(self):
        hits = found()
        print(f"\nfiles naming a way to serve or listen: {len(hits)}", file=sys.stderr)
        for rel in hits:
            kind = "rule" if rel == "local_server.py" else "server" if is_server(rel) else "listed" if rel in NOT_SERVERS else "UNRULED"
            print(f"  {kind:8} {rel}", file=sys.stderr)
        unruled = [r for r in hits if r != "local_server.py" and not is_server(r) and r not in NOT_SERVERS]
        self.assertEqual(unruled, [], "a file under prep/demos can serve or listen without local_server's rule")

    def test_servers_are_found(self):
        # three today (the robot and drone page, the PX4 replay, the agent console); a scan that
        # finds none has measured nothing
        self.assertGreaterEqual(len(servers()), 3, f"servers found: {servers()}")

    def test_the_not_a_server_list_is_not_stale(self):
        hits = set(found())
        for rel, (why, harness) in NOT_SERVERS.items():
            self.assertIn(rel, hits, f"{rel} is listed as not a server ({why}) but is gone or names no marker")
            if not harness:
                self.assertIsNone(LISTENING.search(text(rel)), f"{rel} is listed as not a server ({why}) but names a listening call")

    def test_each_server_uses_the_rule_and_builds_no_server_of_its_own(self):
        for rel in servers():
            src = text(rel)
            handlers, paths = state_paths(rel)
            self.assertGreaterEqual(handlers, 1, f"{rel}: no local_server.Handler subclass")
            self.assertIsNone(re.search(r"HTTPServer\(|TCPServer\(|\.bind\(", src), f"{rel}: builds a server of its own")
            if "def do_POST" in src or "def do_PUT" in src or "def do_DELETE" in src:
                self.assertTrue(paths, f"{rel}: has a route that takes a write but lists no STATE_PATHS")


def raw(port, method, path, headers, version="HTTP/1.1"):
    """One request with exactly these headers (none added); returns (status, error reason or None)."""
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=120)
    c._http_vsn_str = version
    try:
        c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        for k, v in headers:
            c.putheader(k, v)
        c.putheader("Content-Length", "0")
        c.endheaders()
        r = c.getresponse()
        body = r.read()
        try:
            err = json.loads(body).get("error") if body else None
        except (ValueError, AttributeError):
            err = None
        return r.status, err
    finally:
        c.close()


class Server:
    def __init__(self, rel):
        self.rel = rel
        self.work = tempfile.mkdtemp(prefix="demo-server-guard-")
        with open(os.path.join(self.work, "sitecustomize.py"), "w") as f:
            f.write(RECORDER)
        self.sockets = os.path.join(self.work, "sockets.log")
        # The server runs in its own scratch folder, so a relative TET_CLI (CI's) or the default
        # target/release/tet-cli is made absolute here, from the folder the guard was started in.
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUNBUFFERED="1", DEMO_GUARD_SOCKETS=self.sockets,
                   TET_CLI=os.path.abspath(os.environ.get("TET_CLI") or os.path.join("target", "release", "tet-cli")),
                   PYTHONPATH=os.pathsep.join([self.work] + [x for x in [os.environ.get("PYTHONPATH")] if x]))
        self.p = subprocess.Popen([sys.executable, os.path.join(DEMOS, rel), "--work", os.path.join(self.work, "w"), "--port", "0"],
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, cwd=self.work)
        self.port, seen, end = None, b"", time.time() + START_S
        while self.port is None and time.time() < end and self.p.poll() is None:
            r, _, _ = select.select([self.p.stdout], [], [], 1)
            if r:
                line = self.p.stdout.readline()
                seen += line
                m = re.match(rb"open http://127\.0\.0\.1:(\d+)/", line)
                if m:
                    self.port = int(m.group(1))
        if self.port is None:
            self.stop()
            raise AssertionError(f"{rel}: did not print its address within {START_S} s; output: {seen[-600:].decode('utf-8', 'replace')}")

    def bound(self):
        """Every (kind, family, type, address) the process recorded; AF_UNIX entries aside."""
        if not os.path.exists(self.sockets):
            return []
        with open(self.sockets) as f:
            return [e for e in (ast.literal_eval(ln) for ln in f if ln.strip()) if e[1] != socket.AF_UNIX]

    def stop(self):
        if self.p.poll() is None:
            self.p.terminate()
            try:
                self.p.wait(10)
            except subprocess.TimeoutExpired:
                self.p.kill()
                self.p.wait()
        self.p.stdout.close()
        shutil.rmtree(self.work, ignore_errors=True)


class EachServer(unittest.TestCase):
    """One server at a time, each started as a user starts it; every message names the server."""

    @classmethod
    def setUpClass(cls):
        cls.list = servers()
        print(f"\nservers found and started: {', '.join(cls.list)}", file=sys.stderr)

    def each(self, check):
        for rel in self.list:
            with self.subTest(server=rel):
                s = Server(rel)
                self.current = s
                try:
                    check(rel, s.port, state_paths(rel)[1])
                    seen = s.bound()  # read after the probes too, so a listener opened late is seen
                    self.assertTrue(seen, f"{rel}: its sockets were not recorded")
                    others = [e for e in seen if e[3] != ("127.0.0.1", s.port)]
                    self.assertEqual(others, [], f"{rel}: binds or listens on more than its one address 127.0.0.1:{s.port}")
                finally:
                    s.stop()

    def test_each_server_answers_its_own_page_and_refuses_each_request_for_its_reason(self):
        def check(rel, port, paths):
            others = [e for e in self.current.bound() if e[3] != ("127.0.0.1", port)]
            self.assertEqual(others, [], f"{rel}: binds or listens on more than its one address 127.0.0.1:{port}")
            own = f"127.0.0.1:{port}"
            for host in (own, f"localhost:{port}"):
                self.assertEqual(raw(port, "GET", "/", [("Host", host)]), (200, None), f"{rel}: its own page, Host {host}")
            for hs in ([("Host", f"attacker.example:{port}")], [("Host", f"127.0.0.1:{port + 1}")], [("Host", "127.0.0.1")],
                       [("Host", own), ("Host", "attacker.example")], []):
                v = "HTTP/1.0" if not hs else "HTTP/1.1"
                self.assertEqual(raw(port, "GET", "/", hs, v), (403, "host"), f"{rel}: Host {hs} must be refused for its Host")
            for origin in ("http://attacker.example", "null", f"https://{own}", f"http://localhost:{port}"):
                self.assertEqual(raw(port, "GET", "/", [("Host", own), ("Origin", origin)]), (403, "origin"),
                                 f"{rel}: Origin {origin} must be refused for its Origin")
            self.assertEqual(raw(port, "GET", "/", [("Host", own), ("Origin", f"http://{own}"), ("Origin", "http://attacker.example")]),
                             (403, "origin"), f"{rel}: a second Origin must be refused for its Origin")
            self.assertTrue(paths, f"{rel}: lists no STATE_PATHS")
            for p in paths:
                route = p + "reset" if p.endswith("/") else p
                self.assertEqual(raw(port, "POST", route, [("Host", own), ("Origin", "http://attacker.example")]), (403, "origin"),
                                 f"{rel}: POST {route} from another site must be refused for its Origin")
                for m in ("GET", "HEAD", "PUT", "DELETE", "OPTIONS"):
                    st, err = raw(port, m, route, [("Host", own)])
                    self.assertEqual(st, 405, f"{rel}: {m} {route} must be refused for its method")
                    if m != "HEAD":
                        self.assertEqual(err, "method", f"{rel}: {m} {route} must be refused for its method")
                st, err = raw(port, "POST", route, [("Host", own), ("Origin", f"http://{own}")])
                self.assertNotIn(err, ("host", "origin", "method"), f"{rel}: POST {route} from its own page refused by the rule")
                self.assertNotIn(st, (403, 405), f"{rel}: POST {route} from its own page refused by the rule")
        self.each(check)


if __name__ == "__main__":
    if not os.path.exists(os.environ.get("TET_CLI") or os.path.join(ROOT, "target", "release", "tet-cli")):
        sys.exit("tet-cli not found: set TET_CLI")
    unittest.main(verbosity=2)
