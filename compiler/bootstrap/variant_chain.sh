# Source from compiler/bootstrap. Stage a complete kit before publishing it.
b4_stage_variant() (
    local profile=$1 cc=$2 seed=$3 work=$4 prefix=${5:-}
    local first with_series=${6:-0}
    local shrink=${10:-}
    local -a extra=()
    case "$profile" in
        discard|owner) first=1 ;;
        counter|reset_count) first=2 ;;  # the new generator may transform its own source
        *) exit 2 ;;
    esac
    source "./${profile}_sources.sh"
    "${profile}_sources" "$work"
    if [[ $shrink == on ]]; then
        source ./array_sources.sh
        array_sources "$work" "$profile"
    fi
    if [[ -n $prefix ]]; then
        cmp "$prefix" "$work/prefix.h"
    fi
    cp native_check_driver.c emit_driver.c bridge.c probe_arrays.h emit_diagnostics.h c11.sh "$work/"
    if [[ $with_series == 1 ]]; then
        cp series_check.c "$work/"
        extra=(check-series)
    fi
    if [[ ${7:-} == unified ]]; then
        source ./unify_sources.sh
        unify_sources "$work"
    elif [[ ${7:-} == split ]]; then
        source ./split_sources.sh
        split_sources "$work"
    fi
    if [[ ${9:-} == split ]]; then
        source ./check_split_sources.sh
        check_split_sources "$work" "${7:-}" || return 2
    fi
    if [[ ${8:-} == columns ]]; then
        source ./column_pack.sh
    fi
    cd "$work"
    last=$((first+2))
    for ((step=1;step<=last;step++)); do
        if ((step>1)); then
            cat prefix.h "generator-$((step-1)).c" > lexer.c
            "$cc" -std=c11 -O2 -fPIC -DEMIT_RECORDS=1 -DEMIT_MODE=13 \
                -I . emit_driver.c -o "step$step"
            seed="./step$step"
        fi
        for module in check generator; do
            # Keep the original error order. Never pack check or a user module.
            if [[ $step == 1 && $module == generator && ${8:-} == columns ]]; then
                mv generator.nova unaligned.nova
                column_pack "$seed" "$work/unaligned.nova" "$work/columns" > generator.nova || exit $?
            fi
            "$seed" --diagnostics=json < "$module.nova" > "$module-$step.c"
            test -s "$module-$step.c"
            if [[ $step == 1 && $module == generator && ${8:-} == columns ]]; then
                cmp columns/packed.c generator-1.c >&2
            fi
            if ((step>first)); then cmp "$module-$first.c" "$module-$step.c"; fi
        done
    done
    cmp "step$((last-1))" "step$last"
    mkdir kit
    cat prefix.h "check-$last.c" > lexer.c
    "$cc" -std=c11 -O2 -pedantic-errors native_check_driver.c -o kit/check
    if [[ $with_series == 1 ]]; then
        # Same verified check-$last.c, short ordered replies, per-module mappings.
        "$cc" -std=c11 -O2 -pedantic-errors -DB4_LOCAL_SCRATCH -DB4_BRIEF series_check.c -o kit/check-series
        test -x kit/check-series
    fi
    cp "step$last" kit/emit
    cp prefix.h c11.sh kit/
    cd kit
    sha256sum emit check prefix.h c11.sh "${extra[@]}" > SHA256SUMS
)
