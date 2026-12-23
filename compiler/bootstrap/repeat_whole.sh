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
cat lexer.nova names.nova fields.nova headers.nova literals.nova expr.nova \
    program.nova bind.nova order.nova > "$work/parser.nova"
cat "$work/parser.nova" signature.nova projection.nova locals.nova scalar.nova \
    emit.nova arithmetic.nova > "$work/generator.nova"
cat ../runtime01.h emit_runtime.h arithmetic_runtime.h views_runtime.h > "$work/prefix.h"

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
