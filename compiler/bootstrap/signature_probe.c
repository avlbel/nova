/* Source and one limit only, whole parsed file to signature descriptors. */
#include "probe_arrays.h"

_Static_assert(sizeof(S_Declared)==2*sizeof(size_t), "B4 type layout");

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
        ARRAY(types, Declared, S_Declared, limit);
        S_Step s=fn_signatures(text,&tokens,&codes,&slots,&heads,&fields,&types,limit);
        assert(s.f_at<size && !s.f_split && !s.f_first && types.len<=limit);
        size_t used=s.f_status?0:types.len;
        size_t row[]={s.f_status,s.f_at,used};
        assert(fwrite(row,sizeof(row),1,stdout)==1);
        if (!s.f_status) {
            assert(used==heads.len+fields.len);
            assert(fwrite(types.data,sizeof(S_Declared),used,stdout)==used);
            if (used)
                assert(fn_signatures(text,&tokens,&codes,&slots,&heads,&fields,
                                     &types,limit).f_status==9);
        }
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
