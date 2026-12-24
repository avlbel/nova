#!/usr/bin/env bash
# Build the optional reference observer with a trusted, existing B4 kit.
set -euo pipefail
usage() {
    echo 'usage: bash build_refs.sh [--loans|--paths] [--cc gcc|clang] KIT DEST' >&2
    exit 2
}
extra=()
driver=refs_driver.c
if [[ ${1-} == --loans ]]; then
    extra=(loan.nova)
    driver=loan_driver.c
    shift
elif [[ ${1-} == --paths ]]; then
    extra=(loan.nova paths.nova rank.nova indexed.nova span.nova unit_moves.nova substitute.nova record_roots.nova report_paths.nova)
    driver=path_driver.c
    shift
fi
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
work=$(mktemp -d -- "$parent/.nova-refs.XXXXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
cat lexer.nova names.nova fields.nova headers.nova literals.nova expr.nova \
    program.nova bind.nova origin.nova precedence.nova flow.nova moves.nova report_ref.nova "${extra[@]}" |
    bash "$kit/c11.sh" --diagnostics=json > "$work/lexer.c"
cp refs_driver.c bridge.c probe_arrays.h "$work/"
if [[ $driver != refs_driver.c ]]; then cp "$driver" "$work/"; fi
(cd "$work" && "$cc" -std=c11 -O2 -pedantic-errors "$driver" -o refs)
ln -T -- "$work/refs" "$dest"
