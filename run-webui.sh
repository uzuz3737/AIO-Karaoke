#!/bin/sh

# Run from the checkout, even when the launcher was invoked elsewhere.
cd -- "$(dirname -- "$0")" || exit 1

for interpreter in python3.12 python3.11 python3 python; do
    if command -v "$interpreter" >/dev/null 2>&1 &&
        "$interpreter" -c 'import sys; sys.exit(sys.version_info < (3, 11))' >/dev/null 2>&1; then
        exec "$interpreter" karaoke.py launch --open "$@"
    fi
done

printf '%s\n' 'Python 3.11 or newer is required. Install Python 3.12, then run this launcher again.' >&2
exit 1
