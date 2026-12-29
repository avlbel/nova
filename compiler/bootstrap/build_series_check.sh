#!/usr/bin/env bash
# Standalone experiment. KIT is a trusted owner or counter installation.
set -euo pipefail
usage() {
    echo 'usage: bash build_series_check.sh [--array-shrink] [--split-check] [--local] [--brief] [--cc gcc|clang] KIT DEST' >&2
    exit 2
}
cc=gcc
flags=()
checker=
shrink=
if [[ $# -gt 2 && $1 == --array-shrink ]]; then
    shrink=on
    shift
fi
if [[ $# -gt 2 && $1 == --split-check ]]; then
    checker=split
    shift
fi
if [[ $# -gt 2 && $1 == --local ]]; then
    flags=(-DB4_LOCAL_SCRATCH)
    shift
fi
if [[ $# -gt 2 && $1 == --brief ]]; then
    flags+=(-DB4_BRIEF)
    shift
fi
if [[ $# == 4 && $1 == --cc ]]; then
    cc=$2
    shift 2
fi
[[ $# == 2 && $1 != --split-check && $1 != --array-shrink && -n $2 && $2 != -* ]] || usage
[[ $cc == gcc || $cc == clang ]] || usage
kit=$(realpath -e -- "$1")
[[ -x $kit/emit && -x $kit/check && -f $kit/prefix.h ]] || usage
parent=$(realpath -e -- "$(dirname -- "$2")")
name=$(basename -- "$2")
dest="$parent/$name"
[[ -d $parent && ! -e $dest && ! -L $dest ]] || usage
cd "$(dirname -- "$0")"
work=$(mktemp -d -- "$parent/.nova-series.XXXXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
source ./owner_sources.sh
# Both profiles share the checker source. The chosen emit compiles it.
owner_sources "$work"
if [[ $shrink == on ]]; then
    source ./array_sources.sh
    array_sources "$work" owner
fi
cmp "$kit/prefix.h" "$work/prefix.h" >&2
cp native_check_driver.c series_check.c bridge.c probe_arrays.h emit_diagnostics.h "$work/"
if [[ $checker == split ]]; then
    source ./check_split_sources.sh
    check_split_sources "$work"
fi
(
    cd "$work"
    "$kit/emit" --diagnostics=json < check.nova > body.c
    cat prefix.h body.c > lexer.c
    "$cc" -std=c11 -O2 -pedantic-errors native_check_driver.c -o single
    cmp "$kit/check" single >&2
    "$cc" -std=c11 -O2 -pedantic-errors "${flags[@]}" series_check.c -o series
)
ln -T -- "$work/series" "$dest"
