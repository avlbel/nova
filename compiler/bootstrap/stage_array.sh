#!/usr/bin/env bash
# Private trial only. Stage a copy, never rewrite the live builder or the kit.
set -euo pipefail
[[ $# == 1 && -n $1 && $1 != -* ]] || exit 2
mkdir -- "$1"
out=$(realpath -e -- "$1")
cd "$(dirname -- "$0")"
mkdir "$out/bootstrap"
cp ../runtime01.h "$out/"
cp ./*.sh ./*.nova ./*.c ./*.h "$out/bootstrap/"
awk '
    { print }
    /^    "\$\{profile\}_sources" "\$work"$/ {
        print "    source ./array_sources.sh"
        print "    array_sources \"$work\" \"$profile\""
        seen++
    }
    END { if (seen!=1) exit 2 }
' variant_chain.sh > "$out/bootstrap/variant_chain.sh"
