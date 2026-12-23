# Source from compiler/bootstrap. Keep the order identical in all B5 chains.
b4_collect_inputs() {
    local work=$1
    cat lexer.nova names.nova fields.nova headers.nova literals.nova expr.nova \
        program.nova bind.nova order.nova > "$work/parser.nova"
    cat "$work/parser.nova" signature.nova projection.nova locals.nova scalar.nova \
        emit.nova arithmetic.nova > "$work/generator.nova"
    cat ../runtime01.h emit_runtime.h arithmetic_runtime.h views_runtime.h > "$work/prefix.h"
}
