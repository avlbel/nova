#!/usr/bin/env bash
# Inject three guarded substitutions into A15's private source assembly.
# The historical build.sh and its ordinary behaviour stay byte-for-byte intact.
set -euo pipefail
dir=$(dirname -- "$(realpath -e -- "$0")")
script=$(awk -v code="$dir/chain.awk" '
    function include_part(path,    line, status, count) {
        while ((status = getline line < path) > 0) {
            if (line ~ /[^[:space:]]/) count++
            print line
        }
        close(path)
        if (status != 0 || !count) exit 2
    }
    /^        \/\^fn signatures/ {
        include_part(code)
        matches++
    }
    {print}
    END {if (matches != 1) exit 2}
' "$dir/build.sh")
bash -c "$script" "$dir/build.sh" "$@"
