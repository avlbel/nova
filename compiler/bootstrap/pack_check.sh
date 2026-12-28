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
        raw=$module.nova
        if [[ $module == generator ]]; then raw=owner-raw.nova; fi
        pack_owner "$raw" "$module-short.nova"
        if [[ $module == generator ]]; then cmp generator.nova "$module-short.nova"; fi
        original=$(wc -c < "$raw")
        packed=$(wc -c < "$module-short.nova")
        test "$packed" -lt "$original"
        test "$packed" -le 131072
        test "$(wc -l < "$raw")" = "$(wc -l < "$module-short.nova")"
        echo "$module $original $packed"
        for cc in gcc clang; do
            seed=${cc}_seed
            owner=${cc}_owner
            if ((original <= 131072)); then
                "${!seed}/emit" --diagnostics=json < "$raw" > "$module-$cc.c"
            else
                # Beyond the input limit, compare against a second representation
                # with comment lines preserved as // and any remaining bytes as padding.
                status=0
                "${!seed}/emit" --diagnostics=json < "$raw" > denied.c 2> reason || status=$?
                test "$status" = 2 && test ! -s denied.c || exit 1
                printf '%s\n' '{"code":"B4_INPUT","reason":"size","pos":null,"span":null}' | cmp - reason
                awk -v room="$((131072 - packed))" '
                    /^[[:blank:]]*\/\// {
                        if (room >= 2) { print "//"; room -= 2 } else { print "" }
                        next
                    }
                    {print}
                ' "$raw" > probe.nova
                free=$((131072 - $(wc -c < probe.nova)))
                test "$free" -ge 0
                printf '%*s' "$free" '' >> probe.nova
                "${!seed}/emit" --diagnostics=json < probe.nova > "$module-$cc.c"
            fi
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
