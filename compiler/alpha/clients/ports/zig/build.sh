#!/usr/bin/env bash
# OUTDIR is a fresh, existing, private directory belonging to this build.
set -euo pipefail
mode=${ZIG_MODE:-ReleaseSafe}
[[ $# == 2 && $1 =~ ^[1-5]$ && -d $2 ]] || exit 2
[[ $mode == ReleaseSafe || $mode == ReleaseFast ]] || exit 2
src="$(dirname -- "$0")/stream.zig"
sed "s/^const task = 1;$/const task = $1;/" "$src" > "$2/selected.zig"
grep -Fxq "const task = $1;" "$2/selected.zig"
cd "$2"
zig build-obj selected.zig -O "$mode" -lc -fPIC -fstrip -fllvm \
    -femit-bin=ready.o --cache-dir cache --global-cache-dir global
