/* Private B4 probe. Send only the source and capacity bounds. */
#include "probe_arrays.h"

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
        RELEASE(stack);
        ARRAY(targets, usize, size_t, size);
        ARRAY(work, Active, S_Active, space);
        S_Step b=parsed;
        if (!parsed.f_status)
            b=fn_bind_names(text,&tokens,&codes,&heads,&fields,&slots,&local,
                            &stmts,&nodes,&targets,&work,size,space);
        ARRAY(roots, Origin, S_Origin, lim);
#ifdef CHECK_PRECEDENCE
        ARRAY(atoms, usize, size_t, lim);
        /* Codes 10 and 11 belong only to the probe, before ref_first. */
        S_RefDecision out={0};
        if (b.f_status) out.f_kind=parsed.f_status?10:11;
        else out=fn_ref_first(text,&tokens,&heads,&fields,&stmts,&nodes,
                              &targets,&roots,&atoms,lim);
        size_t row[]={out.f_kind,out.f_at,out.f_want,out.f_got};
        RELEASE(atoms);
#else
        assert(b.f_status==0);
        S_Origin out=fn_return_origin(text,&tokens,&heads,&fields,&stmts,&nodes,
                                      &targets,&roots,lim);
        size_t row[]={out.f_kind,out.f_name,out.f_at};
#endif
        assert(fwrite(row,sizeof(row),1,stdout)==1);
        RELEASE(roots);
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
