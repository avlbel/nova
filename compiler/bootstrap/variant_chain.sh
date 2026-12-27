# Source from compiler/bootstrap. Stage a complete kit before publishing it.
b4_stage_variant() (
    local profile=$1 cc=$2 seed=$3 work=$4 prefix=${5:-}
    local first
    case "$profile" in
        discard|owner) first=1 ;;
        counter) first=2 ;;  # the new generator may transform its own source
        *) exit 2 ;;
    esac
    source "./${profile}_sources.sh"
    "${profile}_sources" "$work"
    if [[ -n $prefix ]]; then
        cmp "$prefix" "$work/prefix.h"
    fi
    cp native_check_driver.c emit_driver.c bridge.c probe_arrays.h emit_diagnostics.h c11.sh "$work/"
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
            "$seed" --diagnostics=json < "$module.nova" > "$module-$step.c"
            test -s "$module-$step.c"
            if ((step>first)); then cmp "$module-$first.c" "$module-$step.c"; fi
        done
    done
    cmp "step$((last-1))" "step$last"
    mkdir kit
    cat prefix.h "check-$last.c" > lexer.c
    "$cc" -std=c11 -O2 -pedantic-errors native_check_driver.c -o kit/check
    cp "step$last" kit/emit
    cp prefix.h c11.sh kit/
    cd kit
    sha256sum emit check prefix.h c11.sh > SHA256SUMS
)
