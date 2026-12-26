# Source from compiler/bootstrap. Keep the historical scalar.nova unchanged.
discard_sources() {
    local work=$1
    source ./b4_sources.sh
    b4_collect_inputs "$work"
    awk '
        $0 == "    if !infer { info[i].need = want + 1 }" {
            print "    if !infer && !discard_call(&nodes, &info, i, want, tokens.len + 5, mode) {"
            print "        info[i].need = want + 1"
            print "    }"
            seen++
            next
        }
        { print }
        END { if (seen != 1) exit 2 }
    ' scalar.nova > "$work/scalar.nova"
    cat "$work/parser.nova" signature.nova projection.nova locals.nova \
        "$work/scalar.nova" discard_call.nova > "$work/common.nova"
    cat "$work/common.nova" native_check.nova > "$work/check.nova"
    cat "$work/common.nova" emit.nova arithmetic.nova > "$work/generator.nova"
}
