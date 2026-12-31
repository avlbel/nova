#!/usr/bin/env bash
# A15.2 keeps the checker and adds a guarded alternative to the emitter.
# The historical build.sh and its ordinary behaviour stay byte-for-byte intact.
set -euo pipefail
dir=$(dirname -- "$(realpath -e -- "$0")")
script=$(awk -v code="$dir/chain.awk" -v wide="$dir/wide.awk" '
    /^        \/\^fn signatures/ {
        while ((getline line < code) > 0) print line
        close(code)
        while ((getline line < wide) > 0) print line
        close(wide)
        matches++
    }
    {print}
    END {if (matches != 1) exit 2}
' "$dir/build.sh")
bash -c "$script" "$dir/build.sh" "$@"
