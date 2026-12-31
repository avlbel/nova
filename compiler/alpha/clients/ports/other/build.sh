#!/usr/bin/env bash
# Usage: LANG_IMPL=cpp|rust bash build.sh TASK OUTDIR
set -euo pipefail
[[ $# == 2 && $1 =~ ^[1-5]$ && -d $2 ]] || exit 2
out=$(realpath -e -- "$2")
src=$(dirname -- "$(realpath -e -- "$0")")
[[ ! -e $out/ready.o && ! -L $out/ready.o ]] || exit 2
cd "$src"
case "$LANG_IMPL" in
    cpp)
        g++ -std=c++20 -O2 -Wall -Wextra -pedantic-errors -DTASK="$1" \
            -c stream.cpp -o "$out/ready.o" ;;
    rust)
        rustc --edition=2021 --crate-name=blocks --crate-type=staticlib \
            -C opt-level=2 -C overflow-checks=yes -C panic=abort \
            --cfg "task=\"$1\"" stream.rs -o "$out/ready.o" ;;
    *) exit 2 ;;
esac
