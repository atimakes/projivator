#!/bin/bash
set -eu
if (($#)); then
    echo 'Usage: bash tests/run_m7_verification.sh' >&2
    exit 1
fi
dir=${BASH_SOURCE[0]%/*}
[[ $dir != "${BASH_SOURCE[0]}" ]] || dir=.
exec /bin/bash "$dir/verify.sh" --full
