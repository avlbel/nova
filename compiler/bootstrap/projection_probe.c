/* Source and one limit only, whole parsed file to return decisions. */
#include "probe_arrays.h"

_Static_assert(sizeof(S_Projection)==4*sizeof(size_t), "B4 decision layout");

int main(void) {
    size_t input[2];
    while (fread(input,1,sizeof(input),stdin)==sizeof(input)) {
        const size_t n=input[0],limit=input[1];
        assert(n<1u<<24 && limit<=n+2);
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
        assert(!parsed.f_status);
        ARRAY(types, Declared, S_Declared, size);
        S_Step s=fn_signatures(text,&tokens,&codes,&slots,&heads,&fields,&types,size);
        ARRAY(targets, usize, size_t, size);
        ARRAY(work, Active, S_Active, size);
        if (!s.f_status) s=fn_bind_names(text,&tokens,&codes,&heads,&fields,&slots,&local,
                                         &stmts,&nodes,&targets,&work,size,size);
#ifdef LOCAL_PROBE
        _Static_assert(sizeof(S_Inference)==6*sizeof(size_t), "B4 scalar row");
        size_t space=LOCAL_PROBE ? nodes.len : 0;
        ARRAY(info, Inference, S_Inference, space);
#endif
        ARRAY(answers, Projection, S_Projection, limit);
        if (!s.f_status) {
            for (size_t j=0; j<local.len; j++) local.data[j]=SIZE_MAX;
#ifdef LOCAL_PROBE
#if LOCAL_PROBE == 2
#define DECIDE fn_check_values(text,&tokens,&codes,&slots,&heads,&fields, \
                               &stmts,&nodes,&targets,&types,&local,&answers,limit, \
                               true,&info,space,true)
#else
#define DECIDE fn_check_locals(text,&tokens,&codes,&slots,&heads,&fields, \
                               &stmts,&nodes,&targets,&types,&local,&answers,limit, \
                               LOCAL_PROBE,&info,space)
#endif
            if (space && limit>=heads.len) {
                space--;
                assert(DECIDE.f_status==9 && !answers.len && !info.len);
                space++;
            }
            if (heads.len && limit>=heads.len) {
                size_t len=local.len;
                local.len=len-1;
                assert(DECIDE.f_status==9 && !answers.len);
                local.len=len;
            }
#else
#define DECIDE fn_check_returns(&tokens,&codes,&heads,&fields,&stmts,&nodes, \
                                &targets,&types,&local,&answers,limit)
#endif
            s=DECIDE;
        }
        assert(s.f_at<size && !s.f_split && !s.f_first && answers.len<=limit);
        size_t used=s.f_status?0:answers.len;
        size_t row[]={s.f_status,used};
        assert(fwrite(row,sizeof(row),1,stdout)==1);
        if (!s.f_status) {
            assert(used==heads.len && s.f_at+1==size);
            assert(fwrite(answers.data,sizeof(S_Projection),used,stdout)==used);
#if defined(LOCAL_PROBE) && LOCAL_PROBE
            int ok=1;
            for (size_t i=0; i<used; ++i) if (answers.data[i].f_kind>1) ok=0;
            if (ok) {
                assert(fwrite(&info.len,sizeof(size_t),1,stdout)==1);
                for (size_t i=0; i<info.len; ++i)
                    assert(fwrite(&info.data[i].f_atom,sizeof(size_t),1,stdout)==1);
            }
#endif
            if (used)
                assert(DECIDE.f_status==9);
        }
#ifdef LOCAL_PROBE
        if (!s.f_status) assert(info.len==space);
        RELEASE(info);
#endif
        RELEASE(answers);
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
        free(bytes);
    }
    return ferror(stdin) || fflush(stdout);
}
