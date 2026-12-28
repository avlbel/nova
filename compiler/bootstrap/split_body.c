/* Private replacement for compile() in the two-phase B4 experiment. */
#if EMIT_MODE != 13 || EMIT_RECORDS != 1
#error The shared profile requires the record-aware mode 13 driver
#endif

static int compile(NString text, size_t capacity, bool diagnostics) {
    int code = 2;
    if (!valid_utf8(text.data, text.len))
        return diagnostics ? refusal("B4_INPUT", "utf8", NULL) : code;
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

    S_Step step = fn_profile_begin(text, &tokens, &codes, &slots, &heads, &fields,
                                   &local, &stmts, &nodes, &pending, &types, &targets, &work);
    RELEASE(work);
    RELEASE(pending);

    /* Retain descriptors for the common diagnostic path, even on failure. */
    ARRAY(info, Inference, S_Inference, nodes.len);
    ARRAY(answers, Projection, S_Projection, heads.len);
    if (!step.f_status) {
        ARRAY(ranges, CallRange, S_CallRange, heads.len);
        ARRAY(calls, usize, size_t, n);
        ARRAY(events, Visit, S_Visit, 2 * heads.len);
        step = fn_profile_finish(text, &tokens, &codes, &slots, &heads, &fields,
                                 &local, &stmts, &nodes, &types, &targets,
                                 &ranges, &calls, &events, &answers, &info);
        RELEASE(events);
        RELEASE(calls);
        RELEASE(ranges);
    }
    RELEASE(slots);
    RELEASE(codes);

    if (fn_profile_accept(step, &heads, &answers)) {
        ARRAY(scratch, usize, size_t, text.len);
        ARRAY(out, usize, size_t, capacity);
        if (fn_emit_module(text, &tokens, &heads, &fields, &stmts, &nodes, &targets,
                           &types, &local, &answers, &info, &scratch, text.len, &out,
                           capacity, EMIT_RECORDS, EMIT_MODE)) {
            code = 0;
            for (size_t i = 0; i < out.len; ++i) {
                assert(out.data[i] < 128);
                if (putchar((int)out.data[i]) == EOF) { code = 1; break; }
            }
            if (fflush(stdout)) code = 1;
        }
        RELEASE(out);
        RELEASE(scratch);
    }
    if (diagnostics && code == 2) code = explain(step, &tokens, &heads, &answers);
    RELEASE(answers);
    RELEASE(info);
    RELEASE(targets);
    RELEASE(types);
    RELEASE(nodes);
    RELEASE(stmts);
    RELEASE(local);
    RELEASE(fields);
    RELEASE(heads);
    RELEASE(tokens);
    return code;
}
