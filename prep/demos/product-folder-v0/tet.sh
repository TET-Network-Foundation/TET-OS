#!/bin/sh
# The operator's one command: bash <this file> start | record <log file> | check <record folder>. tet_operator.py has the rest.
#
# Ctrl-C is ignored from here until tet_operator.py's first lines take it over. A Python started with Ctrl-C ignored
# installs no handler of its own, so Ctrl-C during Python's startup cannot print Python's traceback; a Ctrl-C in
# those first milliseconds is not acted on, and the command runs to its own end. Ctrl-C before the trap ends the
# shell, quietly. Programs tet_operator.py starts later get Ctrl-C back as usual: its own handler is reset on exec.
trap '' INT
exec python3 "$(dirname "$0")/tet_operator.py" "$@"
