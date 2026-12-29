#!/usr/bin/env bash
# Compare staged source sizes before optional column packing.
set -euo pipefail
[[ $# == 2 ]] || exit 2
out=$(realpath -e "$1")
dest=$(realpath -e "$2")
cd "$out"
for profile in base discard owner counter; do
    work=$dest/$profile
    mkdir "$work"
    if [[ $profile == base ]]; then
        source ./b4_sources.sh
        b4_collect_inputs "$work"
    else
        source "./${profile}_sources.sh"
        "${profile}_sources" "$work"
    fi
    printf '%s %s\n' "$profile" "$(wc -c < "$work/generator.nova")"
    if [[ $profile == owner || $profile == counter ]]; then
        source ./array_sources.sh
        array_sources "$work" "$profile"
        printf '%s-shrink %s %s\n' "$profile" "$(wc -c < "$work/generator.nova")" "$(wc -c < "$work/check.nova")"
        cp native_check_driver.c emit_driver.c "$work/"
        source ./split_sources.sh
        split_sources "$work"
        source ./check_split_sources.sh
        check_split_sources "$work" split
        printf '%s-shrink-split %s %s\n' "$profile" "$(wc -c < "$work/generator.nova")" "$(wc -c < "$work/check.nova")"
    fi
done
