#!/bin/sh
set -eu
root=$(cd "$(dirname "$0")" && pwd -P)

command -v git >/dev/null 2>&1 || { echo "Falta git." >&2; exit 1; }
command -v python3 >/dev/null 2>&1 || { echo "Falta Python 3.9 o posterior." >&2; exit 1; }
python3 -I -c 'import sys; sys.exit(sys.version_info < (3, 9))' || {
    echo "Se necesita Python 3.9 o posterior." >&2; exit 1; }

exec python3 -I "$root/installer/harness.py" "$@"
