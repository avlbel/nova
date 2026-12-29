#!/usr/bin/env bash
# Run with LC_ALL=C and the series_install.py TOOLS-only PATH.
set -euo pipefail
if (( $# != 3 )); then echo 'expected reference-cwd, candidate-cwd, fresh-output' >&2; exit 2; fi
if command -v python3 || command -v python || command -v git; then exit 2; fi
ref=$(realpath -e "$1")
candidate=$(realpath -e "$2")
mkdir -- "$3"
dest=$(realpath -e "$3")
[[ ! -e "$candidate/owner-locals.input" ]]
cmp "$ref/locals.nova" "$candidate/locals.nova"
for mode in base discard owner counter reset_count; do
    for side in ref candidate; do
        dir="$dest/$mode $side"
        mkdir -- "$dir"
        (
            cd "${!side}"
            if [[ $mode == base ]]; then
                source ./b4_sources.sh
                b4_collect_inputs "$dir"
            else
                source "./${mode}_sources.sh"
                "${mode}_sources" "$dir"
            fi
        )
    done
    files=( "$dest/$mode ref/"* )
    copies=( "$dest/$mode candidate/"* )
    [[ ${#files[@]} == ${#copies[@]} ]]
    for item in "${files[@]}"; do
        cmp "$item" "$dest/$mode candidate/${item##*/}"
    done
    printf '%s %s files equal\n' "$mode" "${#files[@]}"
    (
        cd "$dest/$mode candidate"
        if [[ $mode != base ]]; then sha256sum check.nova; fi
        sha256sum generator.nova
    )
done
