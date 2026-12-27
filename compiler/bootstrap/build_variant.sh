#!/usr/bin/env bash
# Shared private bootstrap chain. Select a fixed source collector.
profile=$1
shift
case "$profile" in
    discard|owner) first=1 ;;
    counter) first=2 ;;  # the new generator may transform its own source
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
mv -Tn -- "$work/kit" "$dest"
test ! -d "$work/kit"
