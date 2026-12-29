# Apply only to the assembled, private owner or counter inputs.
array_sources() {
    local work=$1 profile=$2 emitter
    case $profile in
        owner) emitter="$work/emit.nova" ;;
        counter) emitter="$work/counter_emit.nova" ;;
        *) return 2 ;;
    esac
    awk '
        /^fn push_shape\(/ {
            print "fn array_shape(nodes: &Array<Expr>,"
            shape++
            next
        }
        /if !spells.*nodes\[begin \+ 1\].data.*"push"/ { name++; next }
        /if mode >= 12 && push_shape/ {
            print "            let method = array_method(text, &tokens, &nodes, ni, end, mode)"
            print "            if method != 0 {"
            body++
            next
        }
        /if link == 0 \|\| local\[link - 1\] <= marker/ {
            print
            print "                if method != 6 && local[link - 1] != marker + 2 { return verdict(5, 0, 0, 0) }"
            type++
            next
        }
        /info\[end\] = Inference .*rank: 6/ {
            sub(/rank: 6/, "rank: method")
            code++
        }
        /if mode >= 12 && s.kind == 10 && push_shape/ {
            print "                        if s.kind == 10 && array_method(text, &tokens, &nodes, ni, s.one, mode) != 0 {"
            stmt++
            next
        }
        { print }
        END {
            if (shape!=1 || name!=1 || body!=1 || type!=1 || code!=1 || stmt!=1) exit 2
        }
    ' "$work/common.nova" > "$work/array.nova" || return 2
    cat "$work/array.nova" array_method.nova > "$work/common.nova"
    cat "$work/common.nova" native_check.nova > "$work/check.nova"
    awk '
        /let push = mode >= 12 && s.kind == 10/ {
            print "            let method = mode >= 12 && s.kind == 10 && nodes[end - 1].kind == 11 && info[end - 1].rank >= 6 && info[end - 1].rank <= 8"
            test++
            next
        }
        /if push \{/ { sub(/if push /,"if method "); branches++ }
        /if link == 0 \|\| !push_c/ {
            print "                    if link == 0 { return false }"
            print "                    if info[end].rank == 6 {"
            print "                        if !push_c(tokens[nodes[end].at], link - 1, end - 1, &mut out, cap) { return false }"
            print "                    } else {"
            print "                        if !shrink_c(tokens[nodes[end].at], link - 1, end - 1, info[end].rank, &mut out, cap) { return false }"
            print "                    }"
            change++
            next
        }
        { print }
        END { if (test!=1 || branches!=2 || change!=1) exit 2 }
    ' "$emitter" > "$work/array_body.nova" || return 2
    cat "$work/common.nova" "$work/array_body.nova" arithmetic.nova owner_emit.nova array_emit.nova \
        > "$work/array_generator.nova"
    if [[ $profile == counter ]]; then
        cat counter.nova >> "$work/array_generator.nova"
    fi
    pack_owner "$work/array_generator.nova" "$work/generator.nova"
}
