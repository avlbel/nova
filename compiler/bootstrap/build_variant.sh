#!/usr/bin/env bash
# Shared private bootstrap chain. Select a fixed source collector.
profile=$1
shift
case "$profile" in
    discard|owner|counter|reset_count) ;;
    *) exit 2 ;;
esac
set -euo pipefail
usage() {
    echo "usage: bash build_${profile}.sh [--cc gcc|clang] KIT DEST" >&2
    exit 2
}
cc=gcc
if [[ $# == 4 && $1 == --cc ]]; then
    cc=$2
    shift 2
fi
[[ $# == 2 && -n $2 && $2 != -* ]] || usage
[[ $cc == gcc || $cc == clang ]] || usage
kit=$(realpath -e -- "$1")
[[ -f $kit/prefix.h && -x $kit/emit ]] || usage
parent=$(realpath -e -- "$(dirname -- "$2")")
name=$(basename -- "$2")
dest="$parent/$name"
[[ -d $parent && ! -e $dest && ! -L $dest ]] || usage
cd "$(dirname -- "$0")"
work=$(mktemp -d -- "$parent/.nova-$profile.XXXXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
source ./variant_chain.sh
b4_stage_variant "$profile" "$cc" "$kit/emit" "$work" "$kit/prefix.h"
mv -Tn -- "$work/kit" "$dest"
test ! -d "$work/kit"
