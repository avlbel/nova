/* B3. Only source and budgets enter this process. No offsets or token hints. */
#include "probe_arrays.h"

_Static_assert(sizeof(S_Header)==6*sizeof(size_t), "header layout");
_Static_assert(sizeof(S_Stmt)==8*sizeof(size_t), "statement layout");
_Static_assert(sizeof(S_Expr)==5*sizeof(size_t), "expression layout");
_Static_assert(sizeof(S_Pending)==6*sizeof(size_t), "frame layout");

int main(void) {
    size_t input[7];
    while (fread(input,1,sizeof(input),stdin)==sizeof(input)) {
        const size_t n=input[0],h=input[1],f=input[2],m=input[3];
        const size_t e=input[4],d=input[5],space=input[6];
        assert(n<1u<<24);
        for (size_t j=1;j<7;++j) assert(input[j]<=n+2);
        uint8_t *bytes=storage(n,1);
        assert(fread(bytes,1,n,stdin)==n);
        NString text={bytes,n};
        ARRAY(tokens, Token, S_Token, n+2);
        assert(fn_scan(text,&tokens,n+2));
        const size_t size=tokens.len;
        ARRAY(codes, usize, size_t, size);
        ARRAY(slots, usize, size_t, size);
        assert(fn_index_names(text,&tokens,&codes,&slots,size,size));
        ARRAY(heads, Header, S_Header, h);
        ARRAY(fields, Field, S_Field, f);
        ARRAY(local, usize, size_t, space);
        ARRAY(stmts, Stmt, S_Stmt, m);
        ARRAY(nodes, Expr, S_Expr, e);
        ARRAY(stack, Pending, S_Pending, d);
        S_Budget budget={.f_headers=h,.f_fields=f,.f_space=space};
        S_BodyBudget cap={.f_statements=m,.f_nodes=e,.f_levels=d};
        S_Step s=fn_parse_file(text,&tokens,&codes,&heads,&fields,&slots,&local,
                               &stmts,&nodes,&stack,budget,cap);
        assert(s.f_at<size && stack.len<=d);
        size_t row[]={s.f_status,s.f_at,s.f_first,s.f_split,0,0,0,0,stack.len};
        if (!s.f_status) {
            row[4]=heads.len;
            row[5]=fields.len;
            row[6]=stmts.len;
            row[7]=nodes.len;
        }
        assert(fwrite(row,sizeof(row),1,stdout)==1);
        assert(fwrite(heads.data,sizeof(S_Header),row[4],stdout)==row[4]);
        assert(fwrite(fields.data,sizeof(S_Field),row[5],stdout)==row[5]);
        assert(fwrite(stmts.data,sizeof(S_Stmt),row[6],stdout)==row[6]);
        assert(fwrite(nodes.data,sizeof(S_Expr),row[7],stdout)==row[7]);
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
