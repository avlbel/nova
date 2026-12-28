# Standalone experiment, on top of the original counter collector.
reset_count_sources() {
    local work=$1
    source ./counter_sources.sh
    counter_sources "$work"
    awk '
        /^            var wrap = true$/ {
            print "            if mode == 13 && depth < 64 && s.kind == 5 {"
            print "                let selected = reset_choice(text, &tokens, &stmts, &nodes, &info, &targets, s, j)"
            print "                if selected != 0 {"
            print "                    let slot = targets[nodes[end].at] - 1"
            print "                    if !reset_c(slot, end - 1, tokens[nodes[selected - 1].at], selected == stmts[j].two, &mut out, cap) { return false }"
            print "                    j = j + 2"
            print "                    continue"
            print "                }"
            print "            }"
            seen++
        }
        { print }
        END { if (seen != 1) exit 2 }
    ' "$work/counter_emit.nova" > "$work/reset_emit.nova"
    cat "$work/common.nova" "$work/reset_emit.nova" arithmetic.nova owner_emit.nova \
        counter.nova reset_count.nova > "$work/unpacked.nova"
    pack_owner "$work/unpacked.nova" "$work/generator.nova"
}
