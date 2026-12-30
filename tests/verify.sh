#!/bin/bash
set -eu
export PATH=/usr/bin:/bin
unset CDPATH BASH_ENV ENV
umask 077
if ! command -v python3 >/dev/null; then
    echo 'BLOCKED: Python 3 required' >&2
    exit 2
fi
dir=${BASH_SOURCE[0]%/*}
[[ $dir != "${BASH_SOURCE[0]}" ]] || dir=.
exec python3 -IB "$dir/verification.py" "$@"
