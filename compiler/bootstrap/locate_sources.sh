# Source from compiler/bootstrap. Apply hooks only to private build copies.
locate_sources() {
    local work=$1
    source ./discard_sources.sh
    discard_sources "$work"
    awk '
        /^fn local_body\(/ { body=1 }
        /^fn check_locals\(/ { body=0 }
        /^fn check_profile\(/ { profile=1 }
        body {
            sites += sub(/return verdict\(5, 0, 0, 0\)/, "return verdict(5, s.at, 0, 2)")
            lhs += sub(/return lhs }/, "return statement_stop(lhs, s) }")
            rhs += sub(/return decision }/, "return statement_stop(decision, s) }")
        }
        profile && /var ok = true/ {
            print "            var issue = verdict(5, 0, 0, 0)"
            init++
        }
        profile && /let s = stmts\[si\]/ {
            print "                let ready = ok"
            start++
        }
        profile && /if s.one != 0/ {
            print "                issue = shape_stop(issue, ready, ok, s)"
            save++
        }
        profile { done += sub(/answers.push\(verdict\(5, 0, 0, 0\)\)/, "answers.push(issue)") }
        { print }
        END {
            if (sites != 10 || lhs != 1 || rhs != 1 || init != 1 ||
                start != 1 || save != 1 || done != 1) exit 2
        }
    ' locals.nova > "$work/locals.nova"
    cat "$work/parser.nova" signature.nova projection.nova "$work/locals.nova" \
        "$work/scalar.nova" discard_call.nova locate.nova native_check.nova > "$work/locate.nova"
    awk '
        /size_t at = p.f_kind == 5/ {
            while ((getline s < "locate.inc") > 0) print s
            seen++
        }
        { print }
        END { if (seen != 1) exit 2 }
    ' emit_diagnostics.h > "$work/emit_diagnostics.h"
}
