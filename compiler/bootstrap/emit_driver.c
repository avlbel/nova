/* Single bounded stdin module. The Nova library owns all compiler decisions.
   Publish nothing on refusal. Host input contract is UTF-8, LP64. */
#include "probe_arrays.h"
#include <errno.h>
#include "emit_diagnostics.h"
#ifdef NDEBUG
#error Assertions required in the research driver
#endif

#ifndef EMIT_MODE
#define EMIT_MODE 0
#endif

#ifndef EMIT_RECORDS
#define EMIT_RECORDS 0
#endif

enum { INPUT = EMIT_MODE >= 12 ? 131072 : 65536, OUTPUT = 32 * INPUT + 256 };

static bool valid_utf8(const uint8_t *p, size_t n) {
    for (size_t i = 0; i < n;) {
        unsigned b = p[i++];
        if (b < 128) continue;
        if (b < 194 || b > 244) return false;
        size_t k = b < 224 ? 1 : b < 240 ? 2 : 3;
        if (k > n-i) return false;
        if ((b == 224 && p[i] < 160) || (b == 237 && p[i] >= 160) ||
            (b == 240 && p[i] < 144) || (b == 244 && p[i] >= 144)) return false;
        while (k--) if ((p[i++] & 192) != 128) return false;
    }
    return true;
}

static int compile(NString text, size_t capacity, bool diagnostics) {
    int code = 2;
    const size_t n = text.len;
    if (!valid_utf8(text.data,n))
        return diagnostics ? refusal("B4_INPUT", "utf8", NULL) : code;
    ARRAY(tokens, Token, S_Token, n+2);
    assert(fn_scan(text,&tokens,n+2));
    const size_t size=tokens.len;
    ARRAY(codes, usize, size_t, size);
    ARRAY(slots, usize, size_t, size);
    assert(fn_index_names(text,&tokens,&codes,&slots,size,size));
    ARRAY(heads, Header, S_Header, size);
    ARRAY(fields, Field, S_Field, size);
    ARRAY(local, usize, size_t, size);
    ARRAY(stmts, Stmt, S_Stmt, size);
    ARRAY(nodes, Expr, S_Expr, size);
    ARRAY(stack, Pending, S_Pending, size);
    S_Budget budget={size,size,size};
    S_BodyBudget cap={size,size,size};
    S_Step s=fn_parse_file(text,&tokens,&codes,&heads,&fields,&slots,&local,
                           &stmts,&nodes,&stack,budget,cap);
    ARRAY(types, Declared, S_Declared, size);
    ARRAY(targets, usize, size_t, size);
    ARRAY(work, Active, S_Active, size);
    ARRAY(info, Inference, S_Inference, nodes.len);
    ARRAY(answers, Projection, S_Projection, heads.len);
    ARRAY(scratch, usize, size_t, n);
    ARRAY(out, usize, size_t, capacity);
    if (!s.f_status) s=fn_signatures(text,&tokens,&codes,&slots,&heads,&fields,&types,size);
    if (!s.f_status) s=fn_bind_names(text,&tokens,&codes,&heads,&fields,&slots,&local,
                                     &stmts,&nodes,&targets,&work,size,size);
    if (!s.f_status && EMIT_MODE >= 5) {
        ARRAY(ranges, CallRange, S_CallRange, heads.len);
        ARRAY(calls, usize, size_t, size);
        ARRAY(events, Visit, S_Visit, 2 * heads.len);
        S_CallBudget plan={heads.len,size,2 * heads.len};
        s=fn_call_ranges(text,&tokens,&heads,&targets,&local,&ranges,&calls,plan);
        if (!s.f_status) s=fn_visit_plan(&heads,&ranges,&calls,&events,plan.f_events);
        if (!s.f_status && s.f_at) s.f_status=26; /* cycle, including calls in a skipped arm */
        RELEASE(events);
        RELEASE(calls);
        RELEASE(ranges);
    }
    if (!s.f_status) s=fn_check_profile(text,&tokens,&codes,&slots,&heads,&fields,
                                       &stmts,&nodes,&targets,&types,&local,&answers,
                                       heads.len,true,&info,nodes.len,EMIT_RECORDS,EMIT_MODE);
    if (!s.f_status && fn_emit_module(text,&tokens,&heads,&fields,&stmts,&nodes,&targets,
                                 &types,&local,&answers,&info,&scratch,n,&out,capacity,EMIT_RECORDS,EMIT_MODE)) {
        code=0;
        for (size_t i=0; i<out.len; i++) {
            assert(out.data[i]<128);
            if (putchar((int)out.data[i]) == EOF) { code=1; break; }
        }
        if (fflush(stdout)) code=1;
    }
    if (diagnostics && code==2) code=explain(s,&tokens,&heads,&answers);
    RELEASE(out);
    RELEASE(scratch);
    RELEASE(answers);
    RELEASE(info);
    RELEASE(work);
    RELEASE(targets);
    RELEASE(types);
    RELEASE(stack);
    RELEASE(nodes);
    RELEASE(stmts);
    RELEASE(local);
    RELEASE(fields);
    RELEASE(heads);
    RELEASE(slots);
    RELEASE(codes);
    RELEASE(tokens);
    return code;
}

int main(int argc, char **argv) {
    static uint8_t input[INPUT+1];
    size_t n=fread(input,1,sizeof input,stdin);
    if (ferror(stdin)) return 1;
    bool diagnostics=EMIT_MODE==13 && argc>=2 && !strcmp(argv[1],"--diagnostics=json");
    if (n>INPUT) return diagnostics ? refusal("B4_INPUT","size",NULL) : 2;
    if (diagnostics) { --argc; ++argv; }
    if (argc>2) return diagnostics ? refusal("B4_INPUT","arguments",NULL) : 2;
    size_t limit=32*n+256;
    if (argc==2) {
        char *end;
        errno=0;
        limit=strtoul(argv[1],&end,10);
        if (errno || *end || end==argv[1] || limit>OUTPUT)
            return diagnostics ? refusal("B4_INPUT","arguments",NULL) : 2;
    }
    return compile((NString){input,n},limit,diagnostics);
}
