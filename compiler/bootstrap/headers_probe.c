/* B3. Supply text and limits only, then export indices for comparison. */
#include "probe_arrays.h"

_Static_assert(sizeof(S_Header)==6*sizeof(size_t), "header layout");

int main(void) {
    size_t input[4];
    while (fread(input,1,sizeof(input),stdin)==sizeof(input)) {
        const size_t n=input[0], h=input[1], f=input[2], space=input[3];
        assert(n < (1<<24) && h<=n+2 && f<=n+2 && space<=n+2);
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
        S_Budget budget={.f_headers=h,.f_fields=f,.f_space=space};
        S_Step s=fn_headers(text,&tokens,&codes,&heads,&fields,&slots,&local,budget);
        assert(s.f_at<size && s.f_status<=18 && s.f_status!=8);
        const size_t hc=s.f_status?0:heads.len, fc=s.f_status?0:fields.len;
        size_t out[]={s.f_status,s.f_at,s.f_first,s.f_split,hc,fc};
        assert(fwrite(out,sizeof(out),1,stdout)==1);
        assert(fwrite(heads.data,sizeof(S_Header),hc,stdout)==hc);
        assert(fwrite(fields.data,sizeof(S_Field),fc,stdout)==fc);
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
