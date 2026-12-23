#!/usr/bin/env bash
# Called in the private work area prepared by fixed_point.sh.
set -euo pipefail
[[ $# == 3 && -f "$1/diagnostics/cases" && -x "$1/step$3" ]] || exit 2
cd "$1/diagnostics"
seen=0
ok=0
while read -r i expected; do
    test "$i" = "$seen"
    status=0
    "../step$3" --diagnostics=json < "$i.nova" > current 2> error || status=$?
    if [[ $status != "$expected" ]] || ! cmp -s error "$i.json"; then
        printf '%s step %s case %s expected %s got %s\n' "$2" "$3" "$i" "$expected" "$status" >&2
        cat "$i.json" error >&2
        exit 1
    fi
    plain=0
    "../step$3" < "$i.nova" > baseline 2> silent || plain=$?
    test "$plain" = "$status"
    test ! -s silent
    cmp baseline current
    if [[ "$status" == 0 ]]; then
        test -s current
        if [[ $2 == gcc && $3 == 1 ]]; then
            cp current "$i.c"
        else
            cmp current "$i.c"
        fi
        ok=$((ok+1))
    else
        test ! -s current
    fi
    seen=$((seen+1))
done < cases
test "$seen" = 242
test "$ok" = 85
printf '%s step %s accepted %d diagnosed %d\n' "$2" "$3" "$ok" "$((seen-ok))"
