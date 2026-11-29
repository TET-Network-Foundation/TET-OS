"""The one request rule every demo page server under prep/demos uses.

A demo server is started with serve() and its handler is a subclass of Handler. Then, for every
request, before any route runs:

  - the server is bound to 127.0.0.1 only (serve() refuses any other address);
  - a request whose Host is not this server's own loopback name and port (127.0.0.1:<port> or
    localhost:<port>), or that carries more than one Host, is refused: 403 {"error": "host"};
  - a request that carries an Origin other than this server's own (http:// and the same Host), or
    more than one Origin, is refused: 403 {"error": "origin"};
  - a route that changes state (the handler's STATE_PATHS) refuses any method but POST:
    405 {"error": "method"}.

One reason each, checked in that order. prep/demos/guards/test_demo_servers.py finds every server
module under prep/demos by itself, starts it, and asserts each refusal by its reason.

What this judges: where a request says it comes from (its Host and Origin headers) and its method.
What it does not judge: who is at the keyboard, or any program on this machine that writes its own
headers; a local program can always talk to a local server.
"""

import http.server
import json

LOOPBACK = "127.0.0.1"


def refusal(method, path, headers, port, state_paths):
    """None when the request may be answered, else the one reason it is refused: host, origin, method."""
    hosts = headers.get_all("Host") or []
    allowed = (f"{LOOPBACK}:{port}", f"localhost:{port}")
    if len(hosts) != 1 or hosts[0] not in allowed:
        return "host"
    origins = headers.get_all("Origin") or []
    if len(origins) > 1 or (origins and origins[0] != "http://" + hosts[0]):
        return "origin"
    route = path.split("?", 1)[0]
    changes = any(route == p or (p.endswith("/") and route.startswith(p)) for p in state_paths)
    if changes and method != "POST":
        return "method"
    return None


class Handler(http.server.BaseHTTPRequestHandler):
    """Base handler: the rule runs on every request line, whatever its method, before any do_*."""

    # Routes that change state; a path ending in "/" covers every route under it.
    STATE_PATHS = ()

    def log_message(self, *a):
        pass

    def parse_request(self):
        if not super().parse_request():
            return False
        why = refusal(self.command, self.path, self.headers, self.server.server_address[1], self.STATE_PATHS)
        if why is None:
            return True
        body = json.dumps({"error": why}).encode()
        self.close_connection = True
        self.send_response(405 if why == "method" else 403)
        if why == "method":
            self.send_header("Allow", "POST")
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
        return False


def make_server(handler, port):
    """A server on 127.0.0.1:<port> (0 picks a free port) for a Handler subclass; nothing else is accepted."""
    if not (isinstance(handler, type) and issubclass(handler, Handler)):
        raise TypeError("a demo server's handler must be a local_server.Handler")
    return http.server.ThreadingHTTPServer((LOOPBACK, port), handler)


def serve(handler, port, note=""):
    """Bind, print the address actually bound (the guard reads this line), and serve until Ctrl-C."""
    srv = make_server(handler, port)
    host, bound = srv.server_address[:2]
    if host != LOOPBACK:
        raise SystemExit("a demo server binds 127.0.0.1 only")
    print(f"open http://{LOOPBACK}:{bound}/{note}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
