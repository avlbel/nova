#!/usr/bin/env bash
# Shared private bootstrap chain. Select one of two fixed source collectors.
profile=$1
shift
case "$profile" in
    discard|owner) ;;
    *) exit 2 ;;
esac
set -euo pipefail
usage() {
    echo "usage: bash build_${profile}.sh [--cc gcc|clang] KIT DEST" >&2
    exit 2
}
cc=gcc
if [[ $# == 4 && $1 == --cc ]]; then
    cc=$2
    shift 2
fi
[[ $# == 2 && -n $2 && $2 != -* ]] || usage
[[ $cc == gcc || $cc == clang ]] || usage
kit=$(realpath -e -- "$1")
[[ -f $kit/prefix.h && -x $kit/emit ]] || usage
parent=$(realpath -e -- "$(dirname -- "$2")")
name=$(basename -- "$2")
dest="$parent/$name"
[[ -d $parent && ! -e $dest && ! -L $dest ]] || usage
cd "$(dirname -- "$0")"
work=$(mktemp -d -- "$parent/.nova-$profile.XXXXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
source "./${profile}_sources.sh"
"${profile}_sources" "$work"
cmp "$kit/prefix.h" "$work/prefix.h"
cp native_check_driver.c emit_driver.c bridge.c probe_arrays.h emit_diagnostics.h c11.sh "$work/"
seed="$kit/emit"
(
    cd "$work"
    for step in 1 2 3; do
        if ((step>1)); then
            cat prefix.h "generator-$((step-1)).c" > lexer.c
            "$cc" -std=c11 -O2 -fPIC -DEMIT_RECORDS=1 -DEMIT_MODE=13 \
                -I . emit_driver.c -o "step$step"
            seed="./step$step"
        fi
        for module in check generator; do
            "$seed" --diagnostics=json < "$module.nova" > "$module-$step.c"
            test -s "$module-$step.c"
            if ((step>1)); then cmp "$module-1.c" "$module-$step.c"; fi
        done
    done
    cmp step2 step3
    mkdir kit
    cat prefix.h check-3.c > lexer.c
    "$cc" -std=c11 -O2 -pedantic-errors native_check_driver.c -o kit/check
    cp step3 kit/emit
    cp prefix.h c11.sh kit/
    cd kit
    sha256sum emit check prefix.h c11.sh > SHA256SUMS
)
mv -Tn -- "$work/kit" "$dest"
test ! -d "$work/kit"
