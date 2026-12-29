# Apply the experiment only to temporary copies of the stable profile.
owner_sources() {
    local work=$1
    source ./discard_sources.sh
    source ./pack_owner.sh
    discard_sources "$work"
    awk '
        $0 == "    let updates = mode >= 3" {
            print "    var ordered = false"
            print "    var examined = false"
            updates++
        }
        $0 == "                if lhs.kind != 1 { return lhs }" {
            print "                if lhs.kind == 15 && mode == 13 && extended {"
            print "                    if s.one < ni + 3 || s.one - ni > 256 { return lhs }"
            print "                    if info[s.one - 1].start != ni || info[s.one - 2].start != ni + 1 { return lhs }"
            print "                    var rejected = lhs"
            print "                    rejected.detail = dual_site(text, &tokens, &nodes, &targets, &local, &heads,"
            print "                                                &fields, &types, h, ni, s.one, s.two)"
            print "                    return rejected"
            print "                }"
            lhs++
        }
        $0 == "                if row.kind == 15 { row.at = nodes[row.at].at }" {
            print "                if row.kind == 15 {"
            print "                    if row.detail != 0 {"
            print "                        if !examined {"
            print "                            ordered = receiver_order(&targets)"
            print "                            examined = true"
            print "                        }"
            print "                        if ordered { row.at = row.detail - 1 }"
            print "                    }"
            print "                    row.detail = 0"
            print "                    row.at = nodes[row.at].at"
            print "                }"
            position++
            next
        }
        END { if (updates != 1 || lhs != 1 || position != 1) exit 2 }
        /if targets\[s.at \+ 1\] != s.at \+ 2/ {
            print
            print "            if owner_init(text, &tokens, &nodes, s, ni, mode) {"
            print "                local[s.at + 1] = 2 * (tokens.len + 5) + 2"
            print "                ni = s.one"
            print "                exits = false"
            print "                continue"
            print "            }"
            type++
            next
        }
        /var ok = true/ {
            print "            var seen_owner = false"
            count++
        }
        /if !scalar_shape.*statement,/ {
            print "                        if owner_init(text, &tokens, &nodes, s, ni, mode) {"
            print "                            if seen_owner { ok = false }"
            print "                            seen_owner = true"
            print "                        } else {"
            print "    " $0
            print "                        }"
            shape++
            next
        }
        { print }
        END { if (type != 1 || count != 1 || shape != 1) exit 2 }
    ' locals.nova > "$work/locals.nova" || return
    awk '
        /^    var j: usize = 0/ {
            print "    if !owner_storage(&nodes, &local, &mut out, cap) { return false }"
            print "    var serial: usize = 0"
            storage++
        }
        /^        var parent: usize = 0/ {
            print "        var scope: usize = 0"
            init++
        }
        /if j == outer.finish/ {
            print "                if scope == parent + 1 && (j == outer.finish || j == outer.other) {"
            print "                    if !owner_close(&mut out, cap) { return false }"
            print "                    scope = 0"
            print "                }"
            close_scope++
        }
        /if s.kind == 7 \|\| s.kind == 8/ {
            print
            print "                    if scope != 0 && owner_exits(&stmts, &local, parent, scope) {"
            print "                        if !owner_close(&mut out, cap) { return false }"
            print "                    }"
            loops++
            next
        }
        /if s.one == 0/ {
            print "            if s.kind == 1 && nodes[s.one - 1].kind == 7 {"
            print "                scope = parent + 1"
            print "                if !owner_open(serial, s.at + 1, tokens[s.at], &mut out, cap) { return false }"
            print "                serial = serial + 1"
            print "                continue"
            print "            }"
            print
            print "                if scope != 0 && !owner_close(&mut out, cap) { return false }"
            open_scope++
            next
        }
        /if !append_c.*"return "/ {
            print "                    if scope != 0 && !owner_close(&mut out, cap) { return false }"
            result++
        }
        /^        if !append_c.*"}/ {
            print "        if scope != 0 && !owner_close(&mut out, cap) { return false }"
            finish++
        }
        { print }
        END { if (storage != 1 || init != 1 || close_scope != 1 || loops != 1 ||
                  open_scope != 1 || result != 1 || finish != 1) exit 2 }
    ' emit.nova > "$work/emit.nova"
    cat "$work/parser.nova" signature.nova projection.nova "$work/locals.nova" \
        "$work/scalar.nova" discard_call.nova owner.nova > "$work/common.nova"
    # Share only the dependency-order guard, never the nested receiver experiment.
    awk '
        BEGIN { print "" }
        /^\/\/ The prefix consists/ { boundary++ }
        !boundary {
            if (/^fn /) functions++
            if (/^fn receiver_order\(/) guard++
            print
        }
        END { if (boundary != 1 || functions != 1 || guard != 1) exit 2 }
    ' receiver_path.nova >> "$work/common.nova" || return
    cat dual_site.nova >> "$work/common.nova" || return
    cat "$work/common.nova" native_check.nova > "$work/check.nova"
    cat "$work/common.nova" "$work/emit.nova" arithmetic.nova owner_emit.nova > "$work/owner-raw.nova"
    # Preserve code coordinates in the private seed input. The checker stays unmodified.
    pack_owner "$work/owner-raw.nova" "$work/generator.nova"
}
