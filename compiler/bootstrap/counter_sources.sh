# The new lowering only runs after a complete type check and ordered condition.
counter_sources() {
    local work=$1
    source ./owner_sources.sh
    source ./pack_owner.sh
    owner_sources "$work"
    awk '
        /^            var wrap = true$/ {
            print "            if mode == 13 && depth < 64 && guarded_increment(text, &tokens, &stmts, &nodes, &info, &targets, s, j) {"
            print "                let slot = targets[nodes[end].at] - 1"
            print "                if !increment_c(slot, end - 1, tokens[nodes[end + 3].at], &mut out, cap) { return false }"
            print "                j = j + 1"
            print "                continue"
            print "            }"
            seen++
        }
        { print }
        END { if (seen != 1) exit 2 }
    ' "$work/emit.nova" > "$work/counter_emit.nova"
    cat "$work/common.nova" "$work/counter_emit.nova" arithmetic.nova owner_emit.nova counter.nova \
        > "$work/unpacked.nova"
    pack_owner "$work/unpacked.nova" "$work/generator.nova"
}
