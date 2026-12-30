/* Wire representation only. The compiler owns Step, Projection and Token.
   Include after probe_arrays.h. Strings are constants, never source text. */
static int refusal(const char *code, const char *reason, const S_Token *t) {
    char pos[64] = "null", span[64] = "null";
    if (t) {
        if (t->f_kind == 2) {
            strcpy(pos, "\"EOF\"");
        } else {
            snprintf(pos, sizeof pos, "\"%zu:%zu\"", t->f_line, t->f_column);
        }
        snprintf(span, sizeof span, "[%zu,%zu]", t->f_start, t->f_end);
    }
#define REFUSAL_JSON "{\"code\":\"%s\",\"reason\":\"%s\",\"pos\":%s,\"span\":%s}"
#ifdef B4_SERIES
    int n = snprintf(series_error, sizeof series_error, REFUSAL_JSON, code, reason, pos, span);
    if (n < 0 || (size_t)n >= sizeof series_error) return 1;
#else
    if (fprintf(stderr, REFUSAL_JSON "\n",
                code, reason, pos, span) < 0 || fflush(stderr)) return 1;
#endif
#undef REFUSAL_JSON
    return 2;
}

static int explain(S_Step step, const Array_0_Token *tokens,
                   const Array_0_Header *heads, const Array_0_Projection *answers) {
    /* Status 9 describes the caller's workspace, not a syntax error.
       Status 8 is reserved. The full parser does not use 18 (opaque body). */
    static const char *const syntax[] = {
        NULL, "name", "duplicate", "colon", "less", "greater", "newline", "comma",
        NULL, NULL, "bound", "empty", "unexpected_end", "dot", "right_bracket",
        "left_brace", "left_paren", "declaration", NULL, "assign", "right_paren",
        "string_literal", "chained_comparison", "assignment_or_call"
    };
    static const char *const body[] = {
        NULL, NULL, "unknown_variable", "unknown_field", "type_mismatch", "body",
        "shadow", "unknown_type", "unreachable", "missing_return", "integer_literal",
        "operands", "string_operator", "string_field", "record", "overlap"
    };
    size_t status = step.f_status;
    if (status) {
        if (status == 9) return refusal("B4_LIMIT", "workspace", NULL);
        bool range = status == 10 || status == 11;
        size_t at = range ? step.f_first : step.f_at;
        if (at >= tokens->len) return refusal("B4_INTERNAL", "location", NULL);
        const S_Token *t = &tokens->data[at];
        if (status == 24) return refusal("B4_PROFILE", "conditional_binding", t);
        if (status == 25) return refusal("B4_PROFILE", "signature", t);
        if (status == 26) return refusal("B4_CYCLE", "recursive_call", t);
        if (status >= sizeof syntax / sizeof syntax[0] || !syntax[status])
            return refusal("B4_INTERNAL", "status", NULL);
        return refusal(range ? "E_RANGE_TYPE" : "E_SYNTAX", syntax[status], t);
    }
    if (!heads->len) return refusal("B4_EMIT", "no_declarations", NULL);
    if (heads->len != answers->len) return refusal("B4_INTERNAL", "table", NULL);
    for (size_t i = 0; i < answers->len; ++i) {
        S_Projection p = answers->data[i];
        if (p.f_kind < 2) continue;
        if (p.f_kind >= sizeof body / sizeof body[0])
            return refusal("B4_INTERNAL", "projection", NULL);
        /* Kind 5 is inconclusive, including for invalid programs. Point at
           the declaration, never at the sentinel zero in the projection. */
        size_t at = p.f_kind == 5 ? heads->data[i].f_name : p.f_at;
        if (at >= tokens->len) return refusal("B4_INTERNAL", "location", NULL);
        if (p.f_kind == 15) return refusal("B4_BORROW", "overlap", &tokens->data[at]);
        return refusal(p.f_kind == 5 ? "B4_PROFILE" : "B4_CHECK",
                       body[p.f_kind], &tokens->data[at]);
    }
    /* The emitter has further restrictions beyond the output size. */
    return refusal("B4_EMIT", "generation", NULL);
}

/* The optional pass runs only on accepted declarations, before releasing
   the checked type table. The other builds do not need fn_stream_check. */
#ifdef B4_STREAM
static int stream_result(S_Step step, const Array_0_Token *tokens) {
    static const char *const reason[] = { NULL, "main", "State", "start", "feed", "finish" };
    if (step.f_status >= sizeof reason / sizeof *reason || step.f_at >= tokens->len)
        return refusal("B4_INTERNAL", "stream", NULL);
    if (!step.f_status) return 0;
    return refusal("E_STREAM", reason[step.f_status], &tokens->data[step.f_at]);
}
#define B4_CHECK_RESULT(text, ts, heads, count, types) \
    stream_result(fn_stream_check(text, ts, heads, count, types), ts)
#else
#define B4_CHECK_RESULT(...) 0
#endif
