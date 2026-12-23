#!/usr/bin/env bash
# Check all six generation/compiler combinations against the same manifest.
set -euo pipefail
[[ $# == 3 && -f "$1/admission/cases" && -x "$1/step$3" ]] || exit 2
cd "$1/admission"
seen=0
ok=0
while read -r i label; do
    test "$i" = "$seen"
    status=0
    "../step$3" < "$i.nova" > current 2> error || status=$?
    if [[ -s error || ( $label == ok && ( $status != 0 || ! -s current ) ) ||
          ( $label != ok && ( $status != 2 || -s current ) ) ]]; then
        printf '%s step %s case %s expected %s got %s\n' "$2" "$3" "$i" "$label" "$status" >&2
        cat "$i.nova" error >&2
        exit 1
    fi
    if [[ $label == ok ]]; then
        if [[ $2 == gcc && $3 == 1 ]]; then
            cp current "$i.c"
        else
            cmp current "$i.c"
        fi
        ok=$((ok+1))
    fi
    seen=$((seen+1))
done < cases
test "$seen" = 198 && test "$ok" = 78 || exit 1
printf '%s step %s accepted %d refused %d\n' "$2" "$3" "$ok" "$((seen-ok))"
