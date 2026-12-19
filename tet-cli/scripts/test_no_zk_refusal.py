#!/usr/bin/env python3
"""A tet-cli built without the `zk` feature refuses every `zk` subcommand, the same way each time.

    python3 tet-cli/scripts/test_no_zk_refusal.py --nozk <tet-cli built --no-default-features> \\
                                                   --default <tet-cli built with default features>

Both binaries are required: the second one is the control.

A build without `zk` has no RISC Zero crate in it, so it cannot check a receipt. What it must never
do is look as if it had: exit 0, send the file to a node, or take the dev mock path. For each `zk`
command line below this checks, on the no-zk binary:

  - stderr is exactly ONE fixed sentence (SENTENCE) and a newline, nothing else;
  - stdout is empty;
  - the exit code is exactly 3, and 3 is not what it uses for other failures (a usage error is 2,
    a node that answers 500 is 1);
  - it makes no connection to the node it was pointed at.

"No connection" is measured by a listener on 127.0.0.1 that the command line names as --node-url
and that counts what it accepts. So that a count of 0 means something, the same listener is first
shown to see this very binary: `node status` on the no-zk binary must reach it. Proxy variables are
taken out of the child's environment so that nothing can answer in the listener's place.

Control, on every run: the default binary, given the same MOCKJ1 file and the same listener, does
not print the sentence, does not exit 3, and does connect (it posts to /ledger/zk_verify). If the
checks above could not tell the two builds apart, this is where it shows.

Known limits: only connections to the named node are counted; a connection to any other address
would not be seen. The receipt files here are not real receipts: this test is about the refusal,
and the default build's verification of a real receipt is the zk-real workflow's job.
"""
import argparse
import os
import socket
import subprocess
import sys
import tempfile
import threading
import unittest

SENTENCE = (
    "tet-cli: this build has no zero-knowledge support (built without the `zk` feature); "
    "no `zk` subcommand can run."
)
NO_ZK_EXIT_CODE = 3
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
FIXTURE = os.path.join(ROOT, "tet-core", "src", "testdata", "agent_payload_envelopes.json")
ARGS = None


class Listener:
    """Counts connections on 127.0.0.1 and answers each with HTTP 500."""

    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.url = f"http://127.0.0.1:{self.sock.getsockname()[1]}"
        self.requests = []  # first line of each request
        self._stop = False
        self._t = threading.Thread(target=self._loop, daemon=True)
        self._t.start()

    def _loop(self):
        while not self._stop:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            if self._stop:  # close()'s own wake-up connection: not a request, not counted
                conn.close()
                return
            with conn:
                conn.settimeout(5)
                data = b""
                try:
                    while b"\r\n\r\n" not in data and len(data) < 65536:
                        chunk = conn.recv(4096)
                        if not chunk:
                            break
                        data += chunk
                    self.requests.append(data.split(b"\r\n", 1)[0].decode("latin-1"))
                    conn.sendall(
                        b"HTTP/1.1 500 Internal Server Error\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
                    )
                except OSError:
                    self.requests.append("(connection accepted, request not read)")

    def close(self):
        self._stop = True
        try:  # wake the accept() the thread is waiting in
            socket.create_connection(self.sock.getsockname(), timeout=2).close()
        except OSError:
            pass
        self._t.join(timeout=5)
        self.sock.close()


def chain_env():
    """The interop fixture's chain, as tet-cli/scripts/agent_cli_interop.sh sets it."""
    import json

    with open(FIXTURE, encoding="utf-8") as f:
        chain = json.load(f)["chain"]
    return {"TET_CHAIN_ID": chain["chain_id"], "TET_GENESIS_HASH": chain["genesis_hash"]}


def run(binary, argv, listener):
    env = {k: v for k, v in os.environ.items() if not k.lower().endswith("_proxy")}
    env.pop("TET_ADMIN_API_KEY", None)
    # Both builds get the same chain. The default build needs one to sign the envelope it posts:
    # without it, it stops before it reaches the node, and the control would show nothing.
    env.update(chain_env())
    return subprocess.run(
        [binary, "--node-url", listener.url] + argv,
        capture_output=True,
        stdin=subprocess.DEVNULL,
        env=env,
        timeout=120,
    )


class NoZkRefusal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = cls.tmp.name
        cls.mockj1 = os.path.join(d, "mockj1.receipt")
        cls.mockzc1 = os.path.join(d, "mockzc1.receipt")
        cls.binary = os.path.join(d, "binary.receipt")
        cls.missing = os.path.join(d, "no-such-file.receipt")
        with open(cls.mockj1, "w", encoding="utf-8") as f:
            f.write("MOCKJ1:AAAA\n")
        with open(cls.mockzc1, "w", encoding="utf-8") as f:
            f.write("MOCKZC1:AAAA\n")
        with open(cls.binary, "wb") as f:
            f.write(bytes(range(256)) * 4)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.listener = Listener()
        self.addCleanup(self.listener.close)

    def zk_command_lines(self):
        return {
            "zk dummy": ["zk", "dummy"],
            "zk verify, bytes that are no receipt": ["zk", "verify", self.binary],
            "zk verify, a MOCKJ1 file": ["zk", "verify", self.mockj1],
            "zk verify, a MOCKZC1 file": ["zk", "verify", self.mockzc1],
            "zk verify, a file that does not exist": ["zk", "verify", self.missing],
            "zk verify with --task-id and --mine": [
                "zk", "verify", self.mockj1, "--task-id", "ab" * 32, "--mine",
            ],
        }

    def test_the_listener_sees_the_no_zk_binary_when_it_does_connect(self):
        # Without this, "0 connections" below could be a listener that sees nothing.
        r = run(ARGS.nozk, ["node", "status"], self.listener)
        self.assertEqual(len(self.listener.requests), 1, self.listener.requests)
        self.assertTrue(self.listener.requests[0].startswith("GET /ledger/state "), self.listener.requests)
        # ...and a node failure is exit 1, not the refusal's code.
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertNotIn(SENTENCE.encode(), r.stderr)

    def test_a_usage_error_is_not_the_refusal_code(self):
        r = run(ARGS.nozk, ["zk", "verify"], self.listener)  # the receipt path is missing
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertNotIn(SENTENCE.encode(), r.stderr)
        self.assertEqual(self.listener.requests, [])

    def test_every_zk_subcommand_is_refused_with_the_sentence(self):
        for name, argv in self.zk_command_lines().items():
            with self.subTest(case=name):
                before = len(self.listener.requests)
                r = run(ARGS.nozk, argv, self.listener)
                self.assertEqual(r.stderr, (SENTENCE + "\n").encode("utf-8"))
                self.assertEqual(r.stdout, b"")
                self.assertEqual(r.returncode, NO_ZK_EXIT_CODE)
                self.assertEqual(self.listener.requests[before:], [], "it connected to the node")

    def test_control_the_default_binary_does_not_refuse(self):
        r = run(ARGS.default, ["zk", "verify", self.mockj1], self.listener)
        self.assertNotIn(SENTENCE.encode(), r.stderr)
        self.assertNotIn(SENTENCE.encode(), r.stdout)
        self.assertNotEqual(r.returncode, NO_ZK_EXIT_CODE)
        self.assertEqual(len(self.listener.requests), 1, self.listener.requests)
        self.assertTrue(
            self.listener.requests[0].startswith("POST /ledger/zk_verify "), self.listener.requests
        )
        # The node here answers 500, and the default build reports that as its own failure.
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn(b"zk verify HTTP 500", r.stderr)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--nozk", required=True, help="tet-cli built with --no-default-features")
    ap.add_argument("--default", required=True, help="tet-cli built with default features (the control)")
    ARGS = ap.parse_args()
    for p in (ARGS.nozk, ARGS.default):
        if not os.path.isfile(p):
            print(f"no tet-cli at {p}", file=sys.stderr)
            sys.exit(2)
    ARGS.nozk, ARGS.default = os.path.abspath(ARGS.nozk), os.path.abspath(ARGS.default)
    if os.path.samefile(ARGS.nozk, ARGS.default):
        print("--nozk and --default name the same file; the control needs the other build", file=sys.stderr)
        sys.exit(2)
    result = unittest.main(argv=[sys.argv[0]], exit=False).result
    sys.exit(0 if result.wasSuccessful() else 1)
