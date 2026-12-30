/* B4 profile check only. No generator, scratch for C output or Python runtime. */
#include "probe_arrays.h"
#include "emit_diagnostics.h"
#ifdef NDEBUG
#error Assertions required in the research driver
#endif

enum { INPUT = 131072 };

static int check_input(NString text) {
    if (!valid_utf8(text.data, text.len)) return refusal("B4_INPUT", "utf8", NULL);
    ARRAY(tokens, Token, S_Token, text.len + 2);
    assert(fn_scan(text, &tokens, text.len + 2));
    const size_t n = tokens.len;
    ARRAY(codes, usize, size_t, n);
    ARRAY(slots, usize, size_t, n);
    ARRAY(heads, Header, S_Header, n);
    ARRAY(fields, Field, S_Field, n);
    ARRAY(local, usize, size_t, n);
    ARRAY(stmts, Stmt, S_Stmt, n);
    ARRAY(nodes, Expr, S_Expr, n);
    ARRAY(pending, Pending, S_Pending, n);
    ARRAY(types, Declared, S_Declared, n);
    ARRAY(targets, usize, size_t, n);
    ARRAY(work, Active, S_Active, n);
    ARRAY(ranges, CallRange, S_CallRange, n);
    ARRAY(calls, usize, size_t, n);
    ARRAY(events, Visit, S_Visit, 2 * n);
    ARRAY(answers, Projection, S_Projection, n);
    ARRAY(info, Inference, S_Inference, n);

    S_Step step = fn_profile_steps(text, &tokens, &codes, &slots, &heads, &fields,
                                   &local, &stmts, &nodes, &pending, &types, &targets,
                                   &work, &ranges, &calls, &events, &answers, &info);
    int status = fn_profile_accept(step, &heads, &answers)
        ? B4_CHECK_RESULT(text, &tokens, &heads, fields.len, &types) : explain(step, &tokens, &heads, &answers);

    RELEASE(info);
    RELEASE(answers);
    RELEASE(events);
    RELEASE(calls);
    RELEASE(ranges);
    RELEASE(work);
    RELEASE(targets);
    RELEASE(types);
    RELEASE(pending);
    RELEASE(nodes);
    RELEASE(stmts);
    RELEASE(local);
    RELEASE(fields);
    RELEASE(heads);
    RELEASE(slots);
    RELEASE(codes);
    RELEASE(tokens);
    return status;
}

#ifndef B4_SERIES
int main(int argc, char **argv) {
    (void)argv;
    if (argc != 1) return refusal("B4_INPUT", "arguments", NULL);
    static uint8_t input[INPUT + 1];
    size_t n = fread(input, 1, sizeof input, stdin);
    if (ferror(stdin)) return 1;
    if (n > INPUT) return refusal("B4_INPUT", "size", NULL);
    return check_input((NString){input, n});
}
#endif
