#!/usr/bin/env bash
# Verify private field profiles using two fresh B4 generators and cross-seeding.
set -euo pipefail
cd "$(dirname "$0")"
case "${1:-}" in
    result|value|array|method|record|direct) profile=$1 ;;
    *) echo "usage: bash profile_kit.sh result|value|array|method|record|direct" >&2; exit 2 ;;
esac
test "$#" = 1 || exit 2
out=$(mktemp -d)
trap 'rm -rf -- "$out"' EXIT
python3 -S -c 'from importlib import import_module
import sys
sys.stdout.write(import_module(sys.argv[1] + "_cli").module())' "$profile" > "$out/module.nova"
python3 -S "${profile}_host.py" "$out/host" > "$out/host.log"
for cc in gcc clang; do
    bash build_b4.sh --cc "$cc" "$out/$cc"
done
for cc in gcc clang; do
    other=gcc
    if [ "$cc" = gcc ]; then other=clang; fi
    bash build_b4.sh --cc "$cc" --seed "$out/$other/emit" "$out/$cc-cross"
    cmp "$out/$cc/emit" "$out/$cc-cross/emit"
    cmp "$out/$cc/SHA256SUMS" "$out/$cc-cross/SHA256SUMS"
    for kit in "$cc" "$cc-cross"; do
        (cd "$out/$kit" && sha256sum --quiet --strict -c SHA256SUMS)
        bash "$out/$kit/c11.sh" --diagnostics=json < "$out/module.nova" > "$out/$kit.c"
        cmp "$out/host/parser.c" "$out/$kit.c"
        status=0
        bash "$out/$kit/c11.sh" --diagnostics=json --capacity=0 < "$out/module.nova" \
            > "$out/$kit.raw" 2> "$out/$kit.err" || status=$?
        test "$status" = 2 && test ! -s "$out/$kit.raw" && test -s "$out/$kit.err" || exit 1
        cmp "$out/gcc.err" "$out/$kit.err"
    done
done
python3 -S -c 'import json, sys
assert json.load(sys.stdin)["code"] == "B4_EMIT"' < "$out/gcc.err"
cat "$out/gcc.err"
(cd "$out" && wc -c module.nova gcc.c && sha256sum module.nova gcc.c gcc/emit clang/emit)
for mode in regular sanitize; do
    args=()
    if [ "$mode" = sanitize ]; then args=(--sanitize); fi
    python3 -S "${profile}_fields.py" --kits "$out/gcc" "$out/clang" "${args[@]}" > "$out/$mode.probes"
    grep '^C ' "$out/$mode.probes"
    tail -n +3 "$out/$mode.probes" | cmp - <(sed '$d' "diagnostic-results/${profile}-fields.txt")
done
