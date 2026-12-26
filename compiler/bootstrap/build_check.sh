#!/usr/bin/env bash
# Build the standalone B4 profile checker from an existing trusted B4 kit.
set -euo pipefail
usage() {
    echo 'usage: bash build_check.sh [--cc gcc|clang] KIT DEST' >&2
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
[[ -f $kit/c11.sh && -x $kit/emit ]] || usage
parent=$(realpath -e -- "$(dirname -- "$2")")
name=$(basename -- "$2")
dest="$parent/$name"
[[ -d $parent && ! -e $dest && ! -L $dest ]] || usage
cd "$(dirname -- "$0")"
work=$(mktemp -d -- "$parent/.nova-check.XXXXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
cat lexer.nova names.nova fields.nova headers.nova literals.nova expr.nova \
    program.nova bind.nova order.nova signature.nova projection.nova locals.nova \
    scalar.nova native_check.nova |
    bash "$kit/c11.sh" --diagnostics=json > "$work/lexer.c"
cp native_check_driver.c bridge.c probe_arrays.h emit_diagnostics.h "$work/"
(cd "$work" && "$cc" -std=c11 -O2 -pedantic-errors native_check_driver.c -o check)
ln -T -- "$work/check" "$dest"
