#!/usr/bin/env bash
# Private A15 check and emit. Only build into a fresh experimental directory.
set -euo pipefail
[[ $# == 3 && ( $1 == gcc || $1 == clang ) ]] || exit 2
cc=$1
owner=$(realpath -e -- "$2")
mkdir -- "$3"
dest=$(realpath -e -- "$3")
cd "$(dirname -- "$0")"
here=$PWD
cd ../../bootstrap
(cd "$owner" && sha256sum --strict --quiet -c SHA256SUMS)
cmp c11.sh "$owner/c11.sh"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
source ./owner_sources.sh
owner_sources "$work"
cmp "$work/prefix.h" "$owner/prefix.h"
cp native_check_driver.c emit_driver.c bridge.c probe_arrays.h emit_diagnostics.h "$work/"
cp c11.sh "$work/prefix.h" "$dest/"
cd "$work"
for file in generator check; do
    awk -v fragment="$here/nested.nova" -v unit="$file" '
        /^fn signatures\(/ {
            while ((getline line < fragment)>0) print line
            close(fragment)
            inserted++
        }
        $0 == "                if t.form != 0 || t.atom == 0 || t.atom > 3 { return state(25, record.name) }" {
            print "                if t.form != 0 || t.atom == 0 || t.atom > 3 {"
            print "                    if !bounded_members(&heads, &types, h) { return state(25, record.name) }"
            print "                    break"
            print "                }"
            guard++
            next
        }
        $0 == "        if !type_c(&mut out, cap, types[i].atom) { return false }" {
            print "        if !declared_c(text, &tokens, types[i].atom, &mut out, cap) { return false }"
            types++
            next
        }
        { print }
        END {if (guard != 1 || inserted != 1 || types+0 != (unit=="generator")) exit 2}
    ' "$file.nova" > "$dest/$file.nova"
    test "$(wc -c < "$dest/$file.nova")" -le 131072
    "$owner/check" < "$dest/$file.nova"
    bash "$owner/c11.sh" --diagnostics=json < "$dest/$file.nova" > lexer.c
    cp lexer.c "$file.c"
    if [[ $file == generator ]]; then
        "$cc" -std=c11 -O2 -fPIC -DEMIT_RECORDS=1 -DEMIT_MODE=13 -I . emit_driver.c -o "$dest/emit"
    else
        "$cc" -std=c11 -O2 -pedantic-errors native_check_driver.c -o "$dest/check"
    fi
done
for file in generator check; do
    "$dest/check" < "$dest/$file.nova"
    bash "$dest/c11.sh" --diagnostics=json < "$dest/$file.nova" > lexer.c
    cmp "$file.c" lexer.c
    if [[ $file == generator ]]; then
        "$cc" -std=c11 -O2 -fPIC -DEMIT_RECORDS=1 -DEMIT_MODE=13 -I . emit_driver.c -o emit.next
        cmp emit.next "$dest/emit"
    else
        "$cc" -std=c11 -O2 -pedantic-errors native_check_driver.c -o check.next
        cmp check.next "$dest/check"
    fi
    "$dest/check" < "$file.nova"
    bash "$owner/c11.sh" --diagnostics=json < "$file.nova" > ordinary.c
    bash "$dest/c11.sh" --diagnostics=json < "$file.nova" | cmp ordinary.c -
done
cd "$dest"
sha256sum check emit c11.sh prefix.h check.nova generator.nova > SHA256SUMS
wc -c check emit check.nova generator.nova
cat SHA256SUMS
