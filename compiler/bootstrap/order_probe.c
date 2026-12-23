/* Test ABI for the call graph. Only the UTF-8 module and limits enter. */
#include "probe_arrays.h"

_Static_assert(sizeof(S_Visit)==2*sizeof(size_t), "event layout");
_Static_assert(sizeof(S_CallRange)==5*sizeof(size_t), "range layout");

int main(void) {
    size_t input[4];
    while (fread(input,1,sizeof(input),stdin)==sizeof(input)) {
        const size_t n=input[0],lim=input[1],edges=input[2],limit=input[3];
        assert(n<1u<<24 && lim<=n+2 && edges<=n+2 && limit<=n+2);
        uint8_t *bytes=storage(n,1);
        assert(fread(bytes,1,n,stdin)==n);
        NString text={bytes,n};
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
        assert(parsed.f_status==0);
        RELEASE(stack);
        ARRAY(targets, usize, size_t, size);
        ARRAY(work, Active, S_Active, size);
        S_Step b=fn_bind_names(text,&tokens,&codes,&heads,&fields,&slots,&local,
                               &stmts,&nodes,&targets,&work,size,size);
        assert(!b.f_status && targets.len==size);
        RELEASE(work);
        ARRAY(ranges, CallRange, S_CallRange, lim);
        ARRAY(calls, usize, size_t, edges);
        ARRAY(events, Visit, S_Visit, limit);
        for (size_t j=0; j<local.len; j++) local.data[j]=SIZE_MAX;
        S_CallBudget plan={lim,edges,limit};
        S_Step s=fn_call_ranges(text,&tokens,&heads,&targets,&local,&ranges,&calls,plan);
        if (!s.f_status) s=fn_visit_plan(&heads,&ranges,&calls,&events,plan.f_events);
        assert(s.f_at<size && !s.f_split && !s.f_first);
        size_t row[]={s.f_status,s.f_at,ranges.len,calls.len,events.len};
        assert(fwrite(row,sizeof(row),1,stdout)==1);
        if (!s.f_status) {
            assert(ranges.len==heads.len && events.len<=2*heads.len);
            assert(fwrite(ranges.data,sizeof(S_CallRange),ranges.len,stdout)==ranges.len);
            assert(fwrite(calls.data,sizeof(size_t),calls.len,stdout)==calls.len);
            assert(fwrite(events.data,sizeof(S_Visit),events.len,stdout)==events.len);
            if (events.len)
                assert(fn_visit_plan(&heads,&ranges,&calls,&events,limit).f_status==9);
            if (ranges.len)
                assert(fn_call_ranges(text,&tokens,&heads,&targets,&local,&ranges,&calls,
                                      plan).f_status==9);
        }
        RELEASE(events);
        RELEASE(calls);
        RELEASE(ranges);
        RELEASE(targets);
        RELEASE(nodes);
        RELEASE(stmts);
        RELEASE(local);
        RELEASE(fields);
        RELEASE(heads);
        RELEASE(slots);
        RELEASE(codes);
        RELEASE(tokens);
        free(bytes);
    }
    return ferror(stdin) || fflush(stdout);
}
