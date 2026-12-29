# Compose owner and derived B4 profiles. Leave the base and discard sources unchanged.
owner_sources() {
    local work=$1
    source ./discard_sources.sh
    source ./pack_owner.sh
    discard_sources "$work"
    awk '
        $0 == "    let updates = mode >= 3" {
            print "    var bound: usize = 0"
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
            print "                if owner_count == 2 && row.kind != 1 { row = verdict(5, 0, 0, 0) }"
            print "                if row.kind == 15 {"
            print "                    if row.detail != 0 {"
            print "                        if !examined {"
            print "                            bound = first_forward(&targets)"
            print "                            examined = true"
            print "                        }"
            print "                        if head.end <= bound { row.at = row.detail - 1 }"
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
        $0 == "            if ok {" {
            print "            if owner_count == 2 && (si - start > 256 || ni - first > 256) { ok = false }"
            quota++
        }
        /var ok = true/ {
            print "            var owner_count: usize = 0"
            print "            var previous_owner = start"
            count++
        }
        /if !scalar_shape.*statement,/ {
            print "                        if owner_init(text, &tokens, &nodes, s, ni, mode) {"
            print "                            if owner_count >= 2 || (owner_count == 1 && (si - start >= 256 || ni - first >= 256 || !owner_pair(&stmts, start, previous_owner, si))) { ok = false }"
            print "                            owner_count = owner_count + 1"
            print "                            previous_owner = si"
            print "                        } else {"
            print "    " $0
            print "                        }"
            shape++
            next
        }
        { print }
        END { if (type != 1 || count != 1 || shape != 1 || quota != 1) exit 2 }
    ' locals.nova > "$work/locals.nova" || return
    awk '
        /^    var j: usize = 0/ {
            print "    if !owner_storage(&nodes, &local, &mut out, cap) { return false }"
            print "    var serial: usize = 0"
            storage++
        }
        /^        var parent: usize = 0/ {
            print "        var scope: usize = 0"
            print "        var paired = false"
            init++
        }
        /if j == outer.finish/ {
            print "                if scope == parent + 1 && (j == outer.finish || j == outer.other) {"
            print "                    if !owner_close(paired, &mut out, cap) { return false }"
            print "                    scope = 0"
            print "                    paired = false"
            print "                }"
            close_scope++
        }
        /if s.kind == 7 \|\| s.kind == 8/ {
            print
            print "                    if scope != 0 && owner_exits(&stmts, &local, parent, scope) {"
            print "                        if !owner_close(paired, &mut out, cap) { return false }"
            print "                    }"
            loops++
            next
        }
        /if s.one == 0/ {
            print "            if s.kind == 1 && nodes[s.one - 1].kind == 7 {"
            print "                paired = scope != 0"
            print "                scope = parent + 1"
            print "                if !owner_open(serial, s.at + 1, tokens[s.at], paired, &mut out, cap) { return false }"
            print "                serial = serial + 1"
            print "                continue"
            print "            }"
            print
            print "                if scope != 0 && !owner_close(paired, &mut out, cap) { return false }"
            open_scope++
            next
        }
        /if !append_c.*"return "/ {
            print "                    if scope != 0 && !owner_close(paired, &mut out, cap) { return false }"
            result++
        }
        /^        if !append_c.*"}/ {
            print "        if scope != 0 && !owner_close(paired, &mut out, cap) { return false }"
            finish++
        }
        { print }
        END { if (storage != 1 || init != 1 || close_scope != 1 || loops != 1 ||
                  open_scope != 1 || result != 1 || finish != 1) exit 2 }
    ' emit.nova > "$work/emit.nova"
    cat "$work/parser.nova" signature.nova projection.nova "$work/locals.nova" \
        "$work/scalar.nova" discard_call.nova owner.nova > "$work/common.nova"
    # Keep the source coordinates of the accepted B4 self-inputs stable.
    {
        printf '\n'
        cat first_forward.nova || return
        printf '\n'
        cat dual_site.nova || return
        cat <<'NOVA' || return

// Statements are in preorder. An enclosing block of the first declaration
// must contain both in the same arm. A block beginning between them must
// have finished by the second declaration. At most one scan per function.
fn owner_pair(stmts: &Array<Stmt>, start: usize, first: usize, second: usize) -> bool {
    var i = start
    while i < second {
        let s = stmts[i]
        if i < first {
            if first < s.finish && second >= s.finish { return false }
            if first < s.other && second >= s.other { return false }
        } else {
            if i > first && second < s.finish { return false }
        }
        i = i + 1
    }
    return true
}
NOVA
    } >> "$work/common.nova" || return
    cat "$work/common.nova" native_check.nova > "$work/check.nova"
    cat "$work/common.nova" "$work/emit.nova" arithmetic.nova owner_emit.nova > "$work/owner-raw.nova"
    # Preserve code coordinates in the private seed input. The checker stays unmodified.
    pack_owner "$work/owner-raw.nova" "$work/generator.nova"
}
