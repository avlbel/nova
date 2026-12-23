/* B4 test driver. Input is source text and allocation limits, no tree hints. */
#include "probe_arrays.h"

_Static_assert(sizeof(S_Active) == 2*sizeof(size_t), "workspace layout");

int main(void) {
    size_t input[3];
    while (fread(input,1,sizeof(input),stdin)==sizeof(input)) {
        const size_t n=input[0],lim=input[1],space=input[2];
        assert(n<1u<<24 && lim<=n+2 && space<=n+2);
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
        ARRAY(targets, usize, size_t, lim);
        ARRAY(work, Active, S_Active, space);
        for (size_t j=0; j<local.len; j++) local.data[j]=SIZE_MAX;
        S_Step b=fn_bind_names(text,&tokens,&codes,&heads,&fields,&slots,&local,
                               &stmts,&nodes,&targets,&work,lim,space);
        assert(b.f_at<size && !b.f_split && !b.f_first);
        size_t used=b.f_status?0:targets.len;
        size_t row[]={b.f_status,b.f_at,used,work.len};
        assert(fwrite(row,sizeof(row),1,stdout)==1);
        assert(fwrite(targets.data,sizeof(size_t),used,stdout)==used);
        if (!b.f_status) {
            assert(used==size);
            for (size_t j=0; j<local.len; j++) assert(!local.data[j]);
            S_Step retry=fn_bind_names(text,&tokens,&codes,&heads,&fields,&slots,
                                       &local,&stmts,&nodes,&targets,&work,lim,space);
            assert(retry.f_status==9);
        }
        RELEASE(work);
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
