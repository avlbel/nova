#ifndef REF_ANALYZE
#include "probe_arrays.h"
#define REF_ANALYZE(codes,...) fn_transfer_flow(__VA_ARGS__)
#define REF_KEEP_CODES 0
#define REF_REPORT(text,tokens,heads,...) fn_report_ref(text,tokens,__VA_ARGS__)
#endif
#ifdef NDEBUG
#error Assertions required in the research driver
#endif
enum { INPUT = 131072 };
#ifndef REF_OUTPUT
#define REF_OUTPUT (16 * INPUT + 512)
#endif
static int unknown(const char *reason) {
    if (printf("{\"unknown\":\"%s\"}\n",reason)<0 || fflush(stdout)) return 1;
    return 2;
}

static int forecast(NString text, size_t capacity) {
    const size_t n=text.len;
    if (!valid_utf8(text.data,n)) return unknown("utf8");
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
    S_Step parsed=fn_parse_file(text,&tokens,&codes,&heads,&fields,&slots,&local,
                                &stmts,&nodes,&stack,budget,cap);
    RELEASE(stack);
    ARRAY(targets, usize, size_t, size);
    ARRAY(work, Active, S_Active, size);
    S_Step bound=parsed;
    if (!parsed.f_status)
        bound=fn_bind_names(text,&tokens,&codes,&heads,&fields,&slots,&local,
                            &stmts,&nodes,&targets,&work,size,size);
    RELEASE(work);
    RELEASE(local);
    RELEASE(slots);
    if (!REF_KEEP_CODES) RELEASE(codes);
    const char *reason=parsed.f_status?"parse":"bind";
    int status=2;
    if (!bound.f_status) {
        ARRAY(roots, Origin, S_Origin, size);
        ARRAY(atoms, usize, size_t, size);
        ARRAY(frames, TransferBranch, S_TransferBranch, stmts.len);
        ARRAY(events, Transfer, S_Transfer, stmts.len);
        ARRAY(payload, usize, size_t, size);
        S_TransferBudget limits={size,stmts.len,stmts.len,16*size,size};
        S_RefDecision d=REF_ANALYZE(&codes,text,&tokens,&heads,&fields,&stmts,&nodes,
            &targets,&roots,&atoms,&frames,&events,&payload,limits);
        RELEASE(events);
        RELEASE(frames);
        RELEASE(roots);
        reason=d.f_kind==0?"profile":"limit";
        if (d.f_kind && d.f_kind!=9) {
            ARRAY(out, usize, size_t, capacity);
            if (REF_REPORT(text,&tokens,&heads,d,&payload,&atoms,&out,capacity)) {
                status=0;
                for (size_t i=0;i<out.len;i++) {
                    assert(out.data[i]<128);
                    if (putchar((int)out.data[i])==EOF) { status=1; break; }
                }
                if (fflush(stdout)) status=1;
            } else {
                reason="output";
            }
            RELEASE(out);
        }
        RELEASE(payload);
        RELEASE(atoms);
    }
    RELEASE(targets);
    RELEASE(nodes);
    RELEASE(stmts);
    RELEASE(fields);
    RELEASE(heads);
    RELEASE(tokens);
    if (REF_KEEP_CODES) RELEASE(codes);
    return status==2 ? unknown(reason) : status;
}

int main(int argc, char **argv) {
    (void)argv;
    if (argc!=1) return unknown("arguments");
    static uint8_t input[INPUT+1];
    size_t n=fread(input,1,sizeof input,stdin);
    if (ferror(stdin)) return 1;
    if (n>INPUT) return unknown("size");
    size_t capacity=16*n+512;
    if (capacity>REF_OUTPUT) capacity=REF_OUTPUT;
    return forecast((NString){input,n},capacity);
}
