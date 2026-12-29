#!/usr/bin/env bash
# Build the bounded B4 library compiler. The optional executable must be trusted.
set -euo pipefail
usage() {
    echo 'usage: bash build_b4.sh [--profile base|owner|counter] [--array-shrink] [--with-series] [--split-steps] [--split-check] [--pack-columns] [--cc gcc|clang] [--seed FILE] DEST' >&2
    exit 2
}
cc=gcc
profile=
with_series=0
shrink=
steps=
checker=
columns=
seed=
while (( $# > 1 )); do
    case "$1" in
        --array-shrink)
            [[ -z $shrink ]] || usage
            shrink=on
            shift
            continue
            ;;
        --pack-columns)
            [[ -z $columns ]] || usage
            columns=columns
            shift
            continue
            ;;
        --split-check)
            [[ -z $checker ]] || usage
            checker=split
            shift
            continue
            ;;
        --split-steps)
            [[ -z $steps ]] || usage
            steps=split
            shift
            continue
            ;;
        --with-series)
            [[ $with_series == 0 ]] || usage
            with_series=1
            shift
            continue
            ;;
        --cc) cc=$2 ;;
        --profile)
            [[ -z $profile ]] || usage
            case "$2" in
                base|owner|counter) profile=$2 ;;
                *) usage ;;
            esac
            ;;
        --seed)
            [[ -f $2 && -x $2 ]] || usage
            seed=$(realpath -e -- "$2")
            ;;
        *) usage ;;
    esac
    shift 2
done
[[ $# == 1 && -n $1 && $1 != -* ]] || usage
[[ $cc == gcc || $cc == clang ]] || usage
[[ ( $with_series == 0 && -z $shrink && -z $steps && -z $checker && -z $columns ) || $profile == owner || $profile == counter ]] || usage
parent=$(realpath -e -- "$(dirname -- "$1")")
name=$(basename -- "$1")
dest="$parent/$name"
[[ -d $parent && ! -e $dest && ! -L $dest ]] || usage

cd "$(dirname -- "$0")"
work=$(mktemp -d -- "$parent/.nova-b4.XXXXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
if [[ ${profile:-base} != base ]]; then
    source ./variant_chain.sh
    if [[ -z $seed ]]; then
        # The base install is private until the requested profile converges.
        bash ./build_b4.sh --cc "$cc" "$work/base"
        b4_stage_variant "$profile" "$cc" "$work/base/emit" "$work" "$work/base/prefix.h" "$with_series" "$steps" "$columns" "$checker" "$shrink"
    else
        b4_stage_variant "$profile" "$cc" "$seed" "$work" "" "$with_series" "$steps" "$columns" "$checker" "$shrink"
    fi
    mv -Tn -- "$work/kit" "$dest"
    test ! -d "$work/kit"
    exit 0
fi
source ./b4_sources.sh
b4_collect_inputs "$work"
cp emit_driver.c bridge.c probe_arrays.h emit_diagnostics.h "$work/"
if [[ -z $seed ]]; then
    seed="$work/step1"
    python3 -S arithmetic_host.py "$seed" --cc "$cc" --places
fi
exe=$seed
for step in 1 2 3; do
    if ((step>1)); then
        cat "$work/prefix.h" "$work/generator-$((step-1)).c" > "$work/lexer.c"
        exe="$work/step$step"
        # Keep __FILE__ in assertions independent of the temporary directory.
        (cd "$work" && "$cc" -std=c11 -O2 -fPIC -DEMIT_RECORDS=1 -DEMIT_MODE=13 \
            -I . emit_driver.c -o "$exe")
    fi
    for module in parser generator; do
        output="$work/$module-$step.c"
        "$exe" < "$work/$module.nova" > "$output"
        test -s "$output"
        if ((step>1)); then
            cmp "$work/$module-1.c" "$output" >&2
        fi
    done
done
cmp "$work/step2" "$work/step3" >&2
mkdir "$work/kit"
cp "$work/step3" "$work/kit/emit"
cp "$work/prefix.h" c11.sh "$work/kit/"
(cd "$work/kit" && sha256sum emit prefix.h c11.sh > SHA256SUMS)
mv -Tn -- "$work/kit" "$dest"
test ! -d "$work/kit"
