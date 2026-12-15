#!/bin/sh
# Cross-platform verification gate wrapper for POSIX.
# All orchestration and logging live in verify.py so Windows and Linux run the
# same logic; pass arguments straight through.

set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)

if command -v python3 >/dev/null 2>&1; then
    py=python3
elif command -v python >/dev/null 2>&1; then
    py=python
else
    echo "Python 3.11+ is required but neither python3 nor python was found on PATH." >&2
    exit 2
fi

exec "$py" "$here/verify.py" "$@"
