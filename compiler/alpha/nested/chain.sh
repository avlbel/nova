#!/usr/bin/env bash
# Inject three guarded substitutions into A15's private source assembly.
# The historical build.sh and its ordinary behaviour stay byte-for-byte intact.
set -euo pipefail
dir=$(dirname -- "$(realpath -e -- "$0")")
script=$(awk -v code="$dir/chain.awk" '
    /^        \/\^fn signatures/ {
        while ((getline line < code) > 0) print line
        close(code)
        matches++
    }
    {print}
    END {if (matches != 1) exit 2}
' "$dir/build.sh")
bash -c "$script" "$dir/build.sh" "$@"
