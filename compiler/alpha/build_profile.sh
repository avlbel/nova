#!/usr/bin/env bash
# Build an additional checker with a trusted, ordinary owner kit. No Python.
set -euo pipefail

usage() {
    echo 'usage: bash build_profile.sh --cc gcc|clang OWNER NEW_CHECK' >&2
    exit 2
}
[[ $# == 4 && $1 == --cc && ( $2 == gcc || $2 == clang ) && -n $3 && -n $4 ]] || usage
cc=$2
kit=$(realpath -e -- "$3")
parent=$(realpath -e -- "$(dirname -- "$4")")
dest="$parent/$(basename -- "$4")"
[[ -d $parent && ! -e $dest && ! -L $dest ]] || usage
cd "$(dirname -- "$0")/../bootstrap"
work=$(mktemp -d -- "$parent/.nova-profile.XXXXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
(
    cd "$kit"
    parts=(emit check prefix.h c11.sh)
    if [[ -e check-series ]]; then parts+=(check-series); fi
    for part in "${parts[@]}" SHA256SUMS; do
        [[ -s $part && -f $part && ! -L $part ]] || exit 2
    done
    [[ -x emit && -x check ]]
    sha256sum "${parts[@]}" | cmp - SHA256SUMS >&2
)
cmp "$kit/c11.sh" c11.sh >&2
source ./owner_sources.sh
owner_sources "$work"
cmp "$kit/prefix.h" "$work/prefix.h" >&2
cp native_check_driver.c emit_driver.c bridge.c probe_arrays.h emit_diagnostics.h "$work/"
cat "$work/check.nova" ../alpha/stream_check.nova > "$work/profile.nova"
(
    cd "$work"
    # Require the ordinary owner fixed point, including its original checker.
    bash "$kit/c11.sh" --diagnostics=json < generator.nova > lexer.c
    "$cc" -std=c11 -O2 -fPIC -DEMIT_RECORDS=1 -DEMIT_MODE=13 -I . emit_driver.c -o emit
    cmp emit "$kit/emit" >&2
    bash "$kit/c11.sh" --diagnostics=json < check.nova > lexer.c
    "$cc" -std=c11 -O2 -pedantic-errors native_check_driver.c -o check
    cmp check "$kit/check" >&2
    ./check < profile.nova
    bash "$kit/c11.sh" --diagnostics=json < profile.nova > lexer.c
    "$cc" -std=c11 -O2 -pedantic-errors -DB4_STREAM native_check_driver.c -o profile
)
"$work/profile" < ../alpha/wc.nova
"$work/profile" < ../alpha/crlf.nova
# A valid ordinary library whose access rights have changed must be refused.
sed 's/data: &Array/data: \&mut Array/' ../alpha/wc.nova > "$work/bad"
"$work/check" < "$work/bad"
status=0
"$work/profile" < "$work/bad" > "$work/out" 2> "$work/error" || status=$?
[[ $status == 2 && ! -s $work/out ]]
grep -qF '"code":"E_STREAM","reason":"feed"' "$work/error"
ln -T -- "$work/profile" "$dest"
