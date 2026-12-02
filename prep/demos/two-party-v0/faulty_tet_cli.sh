#!/bin/sh
# Test helper: runs $REAL_TET_CLI, except that call number $DIE_AT ("every": all calls) fails the way
# $DIE_HOW says. The call count is kept in $STUB_DIR/n. Used by the tool-fault tests.
n=$(( $(cat "$STUB_DIR/n" 2>/dev/null || echo 0) + 1 ))
echo "$n" > "$STUB_DIR/n"
if [ "$n" = "${DIE_AT:-0}" ] || [ "${DIE_AT:-0}" = every ]; then
  case "$DIE_HOW" in
    signal) kill -9 $$ ;;
    panic) echo "thread 'main' panicked" >&2; exit 101 ;;
    silent1) exit 1 ;;
    zero) exit 0 ;;
  esac
fi
exec "$REAL_TET_CLI" "$@"
