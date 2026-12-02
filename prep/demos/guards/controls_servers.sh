#!/usr/bin/env bash
# Negative controls for test_demo_servers.py, each on a copy of prep/demos outside the repo. Each must
# make the guard FAIL by its own assertion, naming the server:
#   rule_out_of_one  the PX4 replay's handler skips local_server's rule (its parse_request goes straight
#                    to the standard library's); only that server may be named, the other two still pass
#                    test_each_server_answers_its_own_page_and_refuses_each_request_for_its_reason
#   new_server       a new module, robot-sim/dummy_server.py, serves with the standard library's server
#                    and no rule; test_every_file_that_can_serve_is_a_ruled_server_or_listed must name it
#   second_listener  the PX4 replay also serves its handler on 0.0.0.0 at a second port; the same
#                    test must name it for listening on more than its one address
#   listed_listens   console-v0/controls.sh, listed as not a server, gains a line that starts a server;
#                    test_the_not_a_server_list_is_not_stale must name it for its listening call
# Exits 0 only if all four controls failed as they must, 1 if any did not, 2 if tet-cli is missing.
#
#   TET_CLI=path/to/tet-cli bash prep/demos/guards/controls_servers.sh
set -u
here="$(cd "$(dirname "$0")" && pwd)"
demos="$(cd "$here/.." && pwd)"
repo="$(cd "$demos/../.." && pwd)"
export TET_CLI="${TET_CLI:-$repo/target/release/tet-cli}"
[ -x "$TET_CLI" ] || { echo "tet-cli not found: set TET_CLI"; exit 2; }
scratch="$(mktemp -d "${TMPDIR:-/tmp}/server-controls.XXXXXX")"
trap 'rm -rf "$scratch"' EXIT
bad=0

copy() {  # a fresh copy that keeps the repo layout, so the demos still find tools/machine-notebook
  local c="$scratch/$1"
  mkdir -p "$c/prep" "$c/tools"
  rsync -a --exclude __pycache__ "$demos/" "$c/prep/demos/"
  ln -s "$repo/tools/machine-notebook" "$c/tools/machine-notebook"
  ln -s "$repo/tools/sign-in" "$c/tools/sign-in"  # signin_demo.py imports the sign-in prototype
  echo "$c/prep/demos"
}

edit() {  # replace exactly one occurrence, or fail the control
  python3 - "$@" <<'PY'
import sys
p, old, new = sys.argv[1:4]
s = open(p).read()
if s.count(old) != 1:
    sys.exit(f"control text found {s.count(old)} times in {p}")
open(p, "w").write(s.replace(old, new))
PY
}

# rule_out_of_one
d="$(copy rule_out_of_one)"
edit "$d/robot-sim/px4/demo.py" '        STATE_PATHS = ("/reset", "/tamper/")
' '        STATE_PATHS = ("/reset", "/tamper/")

        def parse_request(self):  # control: the rule taken out
            return local_server.http.server.BaseHTTPRequestHandler.parse_request(self)
' || bad=1
out="$(python3 "$d/guards/test_demo_servers.py" EachServer 2>&1)"; rc=$?
named="$(printf '%s\n' "$out" | grep -c "^FAIL: .*(server='robot-sim/px4/demo.py')")"
others="$(printf '%s\n' "$out" | grep -E "^(FAIL|ERROR): " | grep -vc "(server='robot-sim/px4/demo.py')")"
if [ "$rc" -ne 0 ] && [ "$named" -eq 1 ] && [ "$others" -eq 0 ] && printf '%s\n' "$out" | grep -q "robot-sim/px4/demo.py: Host \[('Host', 'attacker.example:[0-9]*')\] must be refused for its Host"; then
  echo "control rule_out_of_one: FAILED as it must, naming robot-sim/px4/demo.py only"
else
  echo "control rule_out_of_one: did NOT fail as it must (exit $rc, named $named, others $others)"; printf '%s\n' "$out" | tail -20; bad=1
fi

# second_listener
d="$(copy second_listener)"
edit "$d/robot-sim/px4/demo.py" '    local_server.serve(H, port)
' '    import threading  # control: a second listener
    lo = local_server.make_server(H, port)
    threading.Thread(target=type(lo)(("0.0.0.0", 0), H).serve_forever, daemon=True).start()
    print(f"open http://127.0.0.1:{lo.server_address[1]}/", flush=True)
    lo.serve_forever()
' || bad=1
out="$(python3 "$d/guards/test_demo_servers.py" EachServer 2>&1)"; rc=$?
named="$(printf '%s\n' "$out" | grep -c "^FAIL: .*(server='robot-sim/px4/demo.py')")"
others="$(printf '%s\n' "$out" | grep -E "^(FAIL|ERROR): " | grep -vc "(server='robot-sim/px4/demo.py')")"
if [ "$rc" -ne 0 ] && [ "$named" -eq 1 ] && [ "$others" -eq 0 ] && printf '%s\n' "$out" | grep -q "robot-sim/px4/demo.py: binds or listens on more than its one address"; then
  echo "control second_listener: FAILED as it must, naming robot-sim/px4/demo.py only"
else
  echo "control second_listener: did NOT fail as it must (exit $rc, named $named, others $others)"; printf '%s\n' "$out" | tail -20; bad=1
fi

# new_server
d="$(copy new_server)"
cat > "$d/robot-sim/dummy_server.py" <<'PY'
import http.server
http.server.ThreadingHTTPServer(("127.0.0.1", 0), http.server.SimpleHTTPRequestHandler).serve_forever()
PY
out="$(python3 "$d/guards/test_demo_servers.py" Discovery.test_every_file_that_can_serve_is_a_ruled_server_or_listed 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && printf '%s\n' "$out" | grep -q "^AssertionError: Lists differ: \['robot-sim/dummy_server.py'\] != \[\]"; then
  echo "control new_server: FAILED as it must, naming robot-sim/dummy_server.py"
else
  echo "control new_server: did NOT fail as it must (exit $rc)"; printf '%s\n' "$out" | tail -20; bad=1
fi

# listed_listens
d="$(copy listed_listens)"
printf '%s\n' "python3 -c 'import http.server; http.server.ThreadingHTTPServer((\"0.0.0.0\", 0), http.server.SimpleHTTPRequestHandler).serve_forever()'" >> "$d/console-v0/controls.sh"
out="$(python3 "$d/guards/test_demo_servers.py" Discovery.test_the_not_a_server_list_is_not_stale 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && printf '%s\n' "$out" | grep -q "^AssertionError: .*console-v0/controls.sh is listed as not a server .* but names a listening call"; then
  echo "control listed_listens: FAILED as it must, naming console-v0/controls.sh"
else
  echo "control listed_listens: did NOT fail as it must (exit $rc)"; printf '%s\n' "$out" | tail -20; bad=1
fi

exit $bad
