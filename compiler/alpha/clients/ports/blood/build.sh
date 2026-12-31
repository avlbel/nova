#!/usr/bin/env bash
# Produce one relocatable object including the checked C adapter, for Linux x86-64.
set -euo pipefail
[[ $# == 2 && -d $2 ]] || { echo 'usage: bash build.sh TASK OUTDIR' >&2; exit 2; }
case $1 in
    1) op=spaces ;;
    2) op=unescape ;;
    3) op=neighbors ;;
    4) op=words ;;
    5) op=crlf ;;
    *) echo 'TASK must be 1..5' >&2; exit 2 ;;
esac
out=$(realpath -e -- "$2")
src=$(dirname -- "$(realpath -e -- "$0")")
tmp=$(mktemp -d -- "$out/.blood-stream.XXXXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
unset BLOOD_CACHE_DIR
export HOME=$tmp TMPDIR=$tmp XDG_CACHE_HOME=$tmp/cache BLOOD_OFFLINE=1
mkdir "$tmp/fixture"
cd "$tmp/fixture"
cp "$src/package.blood" .
sed "s/^    neighbors(mut s, src, mut dst)$/    $op(mut s, src, mut dst)/" "$src/lib.blood" > lib.blood
blood --db "$tmp/db" build fixture --offline --release --emit staticlib --emit-header out.h -o stream.a
"${CC:-cc}" -std=c11 -O2 -Wall -Wextra -Werror -I . -c "$src/adapter.c" -o adapter.o
"${CC:-cc}" -r adapter.o stream.a -o stream.o
ln -T -- stream.o "$out/ready.o"
