#!/usr/bin/env bash
# Private bounded snapshot shared by both compiler invocations.
set -euo pipefail

usage() {
    echo 'usage: nova-stream --check SOURCE | nova-stream [--capacity=N] (--emit-c | -o NEW_PROGRAM) SOURCE' >&2
    exit 2
}

capacity=()
if [[ ${1:-} =~ ^--capacity=([0-9]+)$ ]]; then
    capacity+=("${BASH_REMATCH[1]}")
    shift
fi
parent=${TMPDIR:-/tmp}
mode=${1:-}
case "$mode" in
    --check)
        [[ $# == 2 && ${#capacity[@]} == 0 ]] || usage ;;
    --emit-c)
        [[ $# == 2 ]] || usage ;;
    -o)
        [[ $# == 3 && -n $2 ]] || usage
        dest=$2
        if [[ -e $dest || -L $dest ]]; then
            echo "nova-stream: destination exists: $dest" >&2
            exit 2
        fi
        parent=$(dirname -- "$dest") ;;
    *) usage ;;
esac
source_file=${!#}
[[ -n $source_file ]] || usage
self=$(readlink -f -- "$0")
lib=${self%/*}/../lib
(
    cd "$lib"
    sha256sum check emit prefix.h stream01.h | cmp - SHA256SUMS >&2
)
work=$(mktemp -d -- "$parent/.nova-stream.XXXXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
# An additional byte makes oversize inputs visible to the checker.
head -c 131073 -- "$source_file" > "$work/source"
"$lib/check" < "$work/source"
if [[ $mode == --check ]]; then exit 0; fi
"$lib/emit" --diagnostics=json "${capacity[@]}" < "$work/source" > "$work/body"
{
    cat "$lib/prefix.h" "$work/body"
    printf '\n'
    cat "$lib/stream01.h"
} > "$work/unit.c"
if [[ $mode == --emit-c ]]; then
    cat "$work/unit.c"
else
    cc -std=c11 -O2 -pedantic-errors -x c - -o "$work/program" < "$work/unit.c"
    [[ -s $work/program && -x $work/program ]]
    ln -T -- "$work/program" "$dest"
fi
