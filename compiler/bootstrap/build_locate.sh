#!/usr/bin/env bash
# Build the experimental statement locator from an existing trusted B4 kit.
set -euo pipefail
usage() {
    echo 'usage: bash build_locate.sh [--cc gcc|clang] KIT DEST' >&2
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
work=$(mktemp -d -- "$parent/.nova-locate.XXXXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
source ./locate_sources.sh
locate_sources "$work"
bash "$kit/c11.sh" --diagnostics=json < "$work/locate.nova" > "$work/lexer.c"
cp native_check_driver.c bridge.c probe_arrays.h "$work/"
(cd "$work" && "$cc" -std=c11 -O2 -pedantic-errors native_check_driver.c -o check)
ln -T -- "$work/check" "$dest"
