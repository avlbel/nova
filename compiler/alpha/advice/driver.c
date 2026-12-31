/* A9 standalone probe. Original and candidate use disjoint check invocations. */
#define B4_STREAM 1
#include "probe_arrays.h"
#include "emit_diagnostics.h"
#ifdef NDEBUG
#error Assertions required in the research driver
#endif

enum { INPUT = 131072, MAX_EDITS = 8, PROPOSE = 3 };
static const char insert[] = "&mut ";
typedef struct {
    S_Token body;
    size_t count, at[MAX_EDITS];
} Advice;

/* A null destination means a silent second pass. Only acceptance matters. */
static int inspect(NString text, Advice *proposal) {
    if (!valid_utf8(text.data, text.len))
        return proposal ? refusal("B4_INPUT", "utf8", NULL) : 2;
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
    int status = 2;
    if (fn_profile_accept(step, &heads, &answers)) {
        S_Step stream = fn_stream_check(text, &tokens, &heads, fields.len, &types);
        status = proposal ? stream_result(stream, &tokens) : (stream.f_status ? 2 : 0);
    } else if (proposal) {
        if (!step.f_status) {
            ARRAY(edits, usize, size_t, MAX_EDITS);
            S_Step result = fn_advice_plan(text, &tokens, &heads, &fields, &types,
                                            &targets, &stmts, &nodes, &answers, &local, &edits, MAX_EDITS);
            if (result.f_status == 1 && result.f_at < n && edits.len && edits.len <= MAX_EDITS) {
                proposal->body = tokens.data[result.f_at];
                proposal->count = edits.len;
                memcpy(proposal->at, edits.data, edits.len * sizeof(size_t));
                status = PROPOSE;
            }
            RELEASE(edits);
        }
        if (status != PROPOSE) status = explain(step, &tokens, &heads, &answers);
    }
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

static bool checked(const Advice *a, NString text) {
    const size_t width = sizeof insert - 1;
    if (a->count > (INPUT - text.len) / width) return false;
    static uint8_t bytes[INPUT];
    size_t from = 0, dest = 0;
    for (size_t i = 0; i < a->count; ++i) {
        size_t at = a->at[i];
        if (at <= from || at >= text.len) return false;
        memcpy(bytes + dest, text.data + from, at - from);
        dest += at - from;
        memcpy(bytes + dest, insert, width);
        dest += width;
        from = at;
    }
    memcpy(bytes + dest, text.data + from, text.len - from);
    return inspect((NString){bytes, dest + (text.len - from)}, NULL) == 0;
}

static int suggest(const Advice *a) {
    const S_Token *t = &a->body;
    if (fprintf(stderr, "{\"code\":\"B4_PROFILE\",\"reason\":\"body\",\"pos\":\"%zu:%zu\","
                "\"span\":[%zu,%zu],\"suggest\":{\"insert\":\"&mut \",\"at\":[",
                t->f_line, t->f_column, t->f_start, t->f_end) < 0) return 1;
    for (size_t i = 0; i < a->count; ++i)
        if (fprintf(stderr, "%s%zu", i ? "," : "", a->at[i]) < 0) return 1;
    if (fputs("],\"checked\":true}}\n", stderr) < 0 || fflush(stderr)) return 1;
    return 2;
}

int main(int argc, char **argv) {
    (void)argv;
    if (argc != 1) return refusal("B4_INPUT", "arguments", NULL);
    static uint8_t bytes[INPUT + 1];
    size_t n = fread(bytes, 1, sizeof bytes, stdin);
    if (ferror(stdin)) return 1;
    if (n > INPUT) return refusal("B4_INPUT", "size", NULL);
    Advice proposal = {0};
    NString text = {bytes, n};
    int status = inspect(text, &proposal);
    if (status != PROPOSE) return status;
    if (!checked(&proposal, text)) return refusal("B4_PROFILE", "body", &proposal.body);
    return suggest(&proposal);
}
