#!/usr/bin/env bash
# Private experiment. Rebuild the overlap search only on staged sources.
set -euo pipefail
[[ $# == 1 && -n $1 && $1 != -* ]] || exit 2
mkdir -- "$1"
out=$(realpath -e -- "$1")
cd "$(dirname -- "$0")"
mkdir "$out/bootstrap"
cp ../runtime01.h "$out/"
cp ./*.sh ./*.nova ./*.c ./*.h "$out/bootstrap/"
awk '
    /^\/\/ Return the conflicting token plus one/ {
        while ((getline line < "loan_action.nova") > 0) {
            if (line ~ /^fn overlap_site\(/) action++
            print line
        }
        close("loan_action.nova")
        skip = 1
        method++
    }
    skip && /^}$/ { skip = 0; next }
    skip { next }
    /p.start = info\[base\].start/ {
        print
        print "            if mode >= 13 && nodes[base].kind == 4 { info[base].parent = i }"
        parent++
        next
    }
    { uses += sub(/overlap_site\(&nodes, &targets, /, "&\\&info, "); print }
    END { if (skip || action!=1 || method!=1 || parent!=1 || uses!=2) exit 2 }
' scalar.nova > "$out/bootstrap/scalar.nova"
awk '
    /answers.push\(row\)/ {
        print "                if row.kind == 15 { row.at = nodes[row.at].at }"
        convert++
    }
    {
        uses += sub(/overlap_site\(&nodes, &targets, /, "&\\&info, ")
        var += sub(/let row = local_body/, "var row = local_body")
        print
    }
    END { if (uses!=1 || var!=1 || convert!=1) exit 2 }
' locals.nova > "$out/bootstrap/locals.nova"
