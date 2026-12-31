#!/usr/bin/env bash
# A9. Build a pair of checkers with a trusted owner and the same C compiler.
set -euo pipefail

usage() {
    echo 'usage: bash build.sh --cc gcc|clang OWNER NEW_DIRECTORY' >&2
    exit 2
}
[[ $# == 4 && $1 == --cc && ( $2 == gcc || $2 == clang ) && -n $3 && -n $4 ]] || usage
cc=$2
kit=$(realpath -e -- "$3")
parent=$(realpath -e -- "$(dirname -- "$4")")
dest="$parent/$(basename -- "$4")"
[[ -d $parent && ! -e $dest && ! -L $dest ]] || usage
cd "$(dirname -- "$0")/../../bootstrap"
work=$(mktemp -d -- "$parent/.nova-advice.XXXXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
mkdir "$work/pair"
# This verifies the manifest and the ordinary check and emit fixed points.
bash ../alpha/build_profile.sh --cc "$cc" "$kit" "$work/pair/check"
source ./owner_sources.sh
owner_sources "$work"
cp probe_arrays.h emit_diagnostics.h bridge.c ../alpha/advice/driver.c "$work/"
cat "$work/check.nova" ../alpha/stream_check.nova ../alpha/advice/advice.nova > "$work/profile.nova"
(
    cd "$work"
    "$kit/check" < profile.nova
    bash "$kit/c11.sh" --diagnostics=json < profile.nova > lexer.c
    "$cc" -std=c11 -O2 -pedantic-errors driver.c -o pair/suggest
)
"$work/pair/suggest" < ../alpha/wc.nova
"$work/pair/suggest" < ../alpha/crlf.nova
status=0
"$work/pair/suggest" < ../alpha/advice/loan.nova > "$work/out" 2> "$work/error" || status=$?
[[ $status == 2 && ! -s $work/out ]]
grep -qF '"suggest":{"insert":"&mut ","at":[' "$work/error"
grep -qF '],"checked":true}' "$work/error"
mv -Tn -- "$work/pair" "$dest"
[[ ! -e $work/pair ]]
