#!/usr/bin/env bash
# Compare the owner sources with and without full comment lines.
set -euo pipefail
[[ $# == 4 ]] || exit 2
gcc_seed=$(realpath -e -- "$1")
clang_seed=$(realpath -e -- "$2")
gcc_owner=$(realpath -e -- "$3")
clang_owner=$(realpath -e -- "$4")
cd "$(dirname -- "$0")"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
source ./pack_owner.sh
source ./owner_sources.sh
owner_sources "$work"
cp native_check_driver.c emit_driver.c bridge.c probe_arrays.h emit_diagnostics.h "$work/"
(
    cd "$work"
    for module in check generator; do
        pack_owner "$module.nova" "$module-short.nova"
        original=$(wc -c < "$module.nova")
        packed=$(wc -c < "$module-short.nova")
        test "$packed" -lt "$original"
        test "$(wc -l < "$module.nova")" = "$(wc -l < "$module-short.nova")"
        echo "$module $original $packed"
        for cc in gcc clang; do
            seed=${cc}_seed
            owner=${cc}_owner
            "${!seed}/emit" --diagnostics=json < "$module.nova" > "$module-$cc.c"
            "${!seed}/emit" --diagnostics=json < "$module-short.nova" > short.c
            cmp "$module-$cc.c" short.c
            cmp "${!seed}/prefix.h" prefix.h
            cat prefix.h short.c > lexer.c
            if [[ "$module" == check ]]; then
                "$cc" -std=c11 -O2 -pedantic-errors native_check_driver.c -o result
                cmp "${!owner}/check" result
            else
                "$cc" -std=c11 -O2 -fPIC -DEMIT_RECORDS=1 -DEMIT_MODE=13 -I . emit_driver.c -o result
                cmp "${!owner}/emit" result
            fi
            sha256sum short.c result
        done
        cmp "$module-gcc.c" "$module-clang.c"
    done
)
