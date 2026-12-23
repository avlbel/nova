#!/usr/bin/env bash
# Run after building the seed. No Python or generated Python preamble here.
set -euo pipefail
if [[ $# != 1 || ! -x "$1" ]]; then
    echo "usage: bash repeat_whole.sh /path/to/emit" >&2
    exit 2
fi
seed=$(realpath "$1")
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
source ./b4_sources.sh
b4_collect_inputs "$work"

generate() {
    local compiler="$1" suffix="$2" module
    for module in parser generator; do
        "$compiler" < "$work/$module.nova" > "$work/$module-$suffix.c"
        test -s "$work/$module-$suffix.c"
        if [[ "$suffix" != seed ]]; then
            cmp "$work/$module-seed.c" "$work/$module-$suffix.c"
        fi
    done
}

generate "$seed" seed
last=seed
for compiler in gcc clang; do
    cat "$work/prefix.h" "$work/generator-$last.c" > "$work/lexer.c"
    "$compiler" -std=c11 -O2 -fPIC -DEMIT_RECORDS=1 -DEMIT_MODE=13 \
        -I "$work" emit_driver.c -o "$work/$compiler"
    generate "$work/$compiler" "$compiler"
    last="$compiler"
done
cd "$work"
sha256sum generator.nova parser.nova generator-*.c parser-*.c
