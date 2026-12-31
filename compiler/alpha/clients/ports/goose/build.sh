#!/usr/bin/env bash
# Run with bash. Each task gets a fresh output directory from the caller.
set -euo pipefail
[[ $# == 2 && $1 =~ ^[1-5]$ && -d $2 ]] || exit 2
out=$(realpath -e -- "$2")
src=$(dirname -- "$(realpath -e -- "$0")")
cc=${CC:-gcc}
flags=(-O2)
if [[ ${SAN:-0} == 1 ]]; then
    flags=(-O1 -fno-pie -fsanitize=address,undefined -fno-sanitize-recover=all -fno-omit-frame-pointer)
    if [[ $cc == clang && -n ${CLANG_SAN_RESOURCE:-} ]]; then
        flags+=(-resource-dir "$CLANG_SAN_RESOURCE")
    fi
fi
cd "$out"
for name in blocks.goose bridge.c go.c go.h ready.o; do
    [[ ! -e $name && ! -L $name ]] || exit 2
done
sed "s/^const TASK = 1;$/const TASK = $1;/" "$src/blocks.goose" > blocks.goose
cp "$src/bridge.c" .
goose --offline --standalone --header go.h -o go.c blocks.goose
"$cc" -std=c11 "${flags[@]}" -c bridge.c -o ready.o
