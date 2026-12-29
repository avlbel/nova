#!/usr/bin/env bash
# Private build only. Resolve the installer arguments in the caller's cwd.
set -euo pipefail
here=$(dirname -- "$(realpath -e -- "$0")")
root=$(dirname -- "$here")
parent=$(dirname -- "$root")
tmp=$(mktemp -d -- "${TMPDIR:-/tmp}/nova-dual.XXXXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
boot="$tmp/compiler/bootstrap"
mkdir -p -- "$boot"
# With an existing trusted seed the source bundle can omit all Python files.
shopt -s nullglob
cp -- "$root/"*.{nova,h,c,sh,py} "$boot/"
cp -- "$parent/"*01.h "$parent/"*01.py "$tmp/compiler/"
for group in "$parent/"*01; do
    [[ -d $group ]] || continue
    modules=("$group/"*.py)
    (( ${#modules[@]} )) || continue
    mkdir -- "$tmp/compiler/${group##*/}"
    cp -- "${modules[@]}" "$tmp/compiler/${group##*/}/"
done
cp -- "$here/owner_sources.sh" "$boot/"
# Restore the emitter matching this historical collector before invoking the seed.
emitter="$root/pair-stage/before.txt"
digest=$(sha256sum -- "$emitter")
[[ ${digest%% *} == f4d0d281be47551d22ec0214efcbb2b2eb7ab1a81c22f1c50a6fa762699e2b48 ]] || exit 2
cp -- "$emitter" "$boot/owner_emit.nova"
bash "$boot/build_b4.sh" "$@"
