/* B3. Compare complete postorder streams, not a hash of the operations. */
#include "probe_arrays.h"

_Static_assert(sizeof(S_Expr)==5*sizeof(size_t), "expression layout");

int main(void) {
    size_t input[4];
    while (fread(input,1,sizeof(input),stdin)==sizeof(input)) {
        const size_t n=input[0], calls=input[1], limit=input[2], levels=input[3];
        assert(n<(1<<24) && calls && calls<=n+2 && limit<=n+2 && levels<=n+2);
        uint8_t *bytes=storage(n,1);
        assert(fread(bytes,1,n,stdin)==n);
        NString text={bytes,n};
        ARRAY(tokens, Token, S_Token, n+2);
        assert(fn_scan(text,&tokens,n+2));
        const size_t size=tokens.len;
        ARRAY(codes, usize, size_t, size);
        ARRAY(slots, usize, size_t, size);
        assert(fn_index_names(text,&tokens,&codes,&slots,size,size));
        RELEASE(slots);
        ARRAY(nodes, Expr, S_Expr, limit);
        ARRAY(stack, Pending, S_Pending, levels);
        for (size_t j=0;j<calls;++j) {
            size_t args[2];
            assert(fread(args,sizeof(args),1,stdin)==1);
            const size_t start=args[0], condition=args[1], prev=nodes.len;
            assert(start<size && condition<=1);
            S_Step s=fn_expression(text,&tokens,&codes,start,condition,&nodes,&stack,limit,levels);
            assert(s.f_at<size && nodes.len>=prev && stack.len<=levels);
            assert(!s.f_status || j+1==calls);
            size_t count=s.f_status?0:nodes.len-prev;
            size_t row[]={s.f_status,s.f_at,s.f_first,s.f_split,count,stack.len};
            assert(fwrite(row,sizeof(row),1,stdout)==1);
            assert(fwrite(nodes.data+prev,sizeof(S_Expr),count,stdout)==count);
        }
        RELEASE(stack);
        RELEASE(nodes);
        RELEASE(codes);
        RELEASE(tokens);
        free(bytes);
    }
    return ferror(stdin) || fflush(stdout);
}
