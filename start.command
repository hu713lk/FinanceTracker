#!/bin/sh
cd "$(dirname "$0")" || exit 1
if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' >/dev/null 2>&1; then
    echo "Python 3 is required: https://www.python.org/downloads/"
    echo "Install version 3.9 or newer, then try again."
    printf 'Press Enter to close. '
    read -r _
    exit 1
fi
exec python3 server.py --open
