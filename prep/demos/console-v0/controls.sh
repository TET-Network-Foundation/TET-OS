#!/usr/bin/env bash
# Negative controls for test_console_v0.py. For each control, a scratch copy of the console, the shared
# request rule (prep/demos/local_server.py) and the tools it runs, with ONE check taken out: each
# listed exact line (pairs joined by " §§ ") is replaced, and each must be found exactly once. Then the
# tests named for that check run on the copy, and each must FAIL on its assertion. Exits 0 only if
# every control failed as it must, 1 if any passed or failed for another reason, 2 if tet-cli is missing.
#
#   TET_CLI=path/to/tet-cli bash prep/demos/console-v0/controls.sh
#
# Not covered: the records-folder containment test after the name and link checks (os.path.commonpath
# in Console.resolve). No folder name that passes those two checks can lead outside, so no input
# reaches it; it stays as a second line, and the two checks before it each have a control here.
set -u
here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../../.." && pwd)"
export TET_CLI="${TET_CLI:-$repo/target/release/tet-cli}"
[ -x "$TET_CLI" ] || { echo "tet-cli not found: set TET_CLI"; exit 2; }
scratch="$(mktemp -d "${TMPDIR:-/tmp}/console-v0-controls.XXXXXX")"
trap 'rm -rf "$scratch"' EXIT
export PYTHONDONTWRITEBYTECODE=1

bad=0
n=0
# name | file (relative to the copy's root) | exact line(s) | replacement(s) | tests that must fail
while IFS='|' read -r name file old new tests; do
  [ -z "$name" ] && continue
  n=$((n + 1))
  root="$scratch/$name"
  mkdir -p "$root/prep/demos/robot-sim" "$root/tools"
  cp -R "$here" "$root/prep/demos/console-v0"
  cp "$repo/prep/demos/local_server.py" "$root/prep/demos/"
  cp -R "$repo/prep/demos/robot-sim/encounter" "$root/prep/demos/robot-sim/encounter"
  cp -R "$repo/tools/sign-in" "$repo/tools/machine-notebook" "$root/tools/"
  if ! python3 - "$root/$file" "$old" "$new" <<'PY'
import sys
p, olds, news = sys.argv[1], sys.argv[2].split(" §§ "), sys.argv[3].split(" §§ ")
if len(olds) != len(news):
    sys.exit("old and new lists differ in length")
lines = open(p).read().split("\n")
for old, new in zip(olds, news):
    hits = [i for i, ln in enumerate(lines) if ln == old]
    if len(hits) != 1:
        sys.exit(f"expected the line once, found it {len(hits)} times: {old.strip()}")
    lines[hits[0]] = new
open(p, "w").write("\n".join(lines))
PY
  then echo "control $name: could not apply"; bad=1; continue; fi
  for t in $tests; do
    out="$scratch/$name.${t//./_}.out"
    short="${t#*.}"
    if python3 "$root/prep/demos/console-v0/test_console_v0.py" "$t" >"$out" 2>&1; then
      echo "control $name: $t PASSED with the check removed (vacuous)"; bad=1
    elif grep -q "^FAIL: $short " "$out" && ! grep -q "^ERROR: " "$out"; then
      echo "control $name: $t FAILS as it must: $(grep -m1 '^AssertionError' "$out" | cut -c1-150)"
    else
      echo "control $name: $t failed, but not on its assertion:"; tail -5 "$out"; bad=1
    fi
  done
done <<'EOF'
loopback|prep/demos/local_server.py|    return http.server.ThreadingHTTPServer((LOOPBACK, port), handler) §§     if host != LOOPBACK:|    return http.server.ThreadingHTTPServer(("0.0.0.0", port), handler) §§     if False:|Requests.test_answers_on_loopback_and_not_on_the_network_address
host|prep/demos/local_server.py|    if len(hosts) != 1 or hosts[0] not in allowed:|    if False:|Requests.test_another_host_is_refused_for_its_host
token-post|prep/demos/console-v0/console.py|            if not self.token_ok(self.headers.get("X-Console-Token")):|            if False:|Requests.test_a_missing_or_wrong_token_is_refused_for_its_token
token-compare|prep/demos/console-v0/console.py|            return isinstance(given, str) and hmac.compare_digest(given.encode(), console.token.encode())|            return isinstance(given, str)|Requests.test_a_missing_or_wrong_token_is_refused_for_its_token Requests.test_the_bare_page_without_the_token_holds_neither_the_token_nor_the_page
size|prep/demos/console-v0/console.py|            if n < 0 or n > MAX_BODY:|            if n < 0:|Requests.test_an_oversized_or_malformed_body_is_refused_for_its_size_or_body
body-type|prep/demos/console-v0/console.py|            if not isinstance(body, dict):|            if body is None:|Requests.test_an_oversized_or_malformed_body_is_refused_for_its_size_or_body
names|prep/demos/console-v0/console.py|            if not isinstance(n, str) or not NAME.fullmatch(n) or n in (".", "..") or n.startswith("."):|            if not isinstance(n, str):|Requests.test_a_folder_outside_the_records_folder_is_refused_for_its_path
links|prep/demos/console-v0/console.py|            if os.path.islink(p):|            if False:|Requests.test_a_folder_outside_the_records_folder_is_refused_for_its_path
list-shape|prep/demos/console-v0/console.py|        if not isinstance(names, list) or len(names) > MAX_DEPTH:|        if False:|Requests.test_a_folder_outside_the_records_folder_is_refused_for_its_path
mode|tools/sign-in/signin.py|        os.fchmod(fd, 0o600)|        os.fchmod(fd, 0o644)|Key.test_the_first_run_leaves_exactly_one_key_file_mode_0600
one-file|prep/demos/console-v0/console.py|            made = m.group(0)|            made = m.group(0); shutil.copyfile(self.key_path, os.path.join(self.work, "copy.txt"))|Key.test_the_first_run_leaves_exactly_one_key_file_mode_0600
no-replace|prep/demos/console-v0/console.py|            if os.path.lexists(self.key_path):|            if False:|Key.test_a_second_start_does_not_replace_the_key
lock|prep/demos/console-v0/console.py|        self.lock = threading.Lock()|        self.lock = type("NoLock", (), {"__enter__": lambda s: s, "__exit__": lambda s, *a: None})()|Key.test_two_requests_at_once_make_one_key
leak|prep/demos/console-v0/console.py|        return {"key": self.key_view(k) if (k and has_file) else None, "key_file_present": has_file,|        return {"key": self.key_view(k) if (k and has_file) else None, "key_file_present": open(self.key_path).read() if has_file else has_file,|Key.test_no_output_holds_the_phrase_over_every_route
earlier-result|prep/demos/console-v0/console.py|        return parse_verify(rc, out)|        return self.__dict__.setdefault("_last", parse_verify(rc, out))|Record.test_a_tampered_record_reads_invalid_with_the_tools_own_reason
handover-verdict|prep/demos/console-v0/console.py|    verdict = "VALID" if rc == 0 and any(ln.startswith("AGREE") for ln in rest) else "INVALID"|    verdict = "VALID"|Record.test_a_tampered_handover_reads_invalid
not-connected|prep/demos/console-v0/console.py|                return self.send_json(409, {"error": "not-connected"})|                return (open(os.path.join(console.work, "machine.json"), "w").close(), self.send_json(409, {"error": "not-connected"}))[1]|NotConnected.test_the_buttons_of_steps_not_connected_change_nothing
unreadable|prep/demos/console-v0/console.py|                return self.send_json(409, {"error": "unreadable", "detail": e.strerror or "cannot read that folder"})|                raise|Requests.test_an_unreadable_folder_is_refused_with_an_answer
list-cut|prep/demos/console-v0/console.py|        for n in sorted(os.listdir(p)):|        for n in sorted(os.listdir(p))[:MAX_LIST]:|Requests.test_the_folder_list_is_cut_after_filtering_and_says_so
length|prep/demos/console-v0/console.py|            if len(length) != 1 or not re.fullmatch(r"[0-9]{1,12}", length[0]) or self.headers.get("Transfer-Encoding"):|            if False:|Requests.test_an_oversized_or_malformed_body_is_refused_for_its_size_or_body
leftovers|prep/demos/console-v0/console.py|                if PRACTICE_TMP.fullmatch(n) and os.path.isdir(q) and not os.path.islink(q):|                if False:|Start.test_a_start_removes_only_what_a_killed_practice_step_left
leftovers-only|prep/demos/console-v0/console.py|        self.temp = os.path.join(self.work, TEMP_DIR)|        self.temp = self.work|Start.test_a_start_removes_only_what_a_killed_practice_step_left
surrogate|prep/demos/console-v0/console.py|                n.encode("utf-8")|                pass|Requests.test_a_folder_outside_the_records_folder_is_refused_for_its_path
EOF
echo "controls: $n"
exit $bad
