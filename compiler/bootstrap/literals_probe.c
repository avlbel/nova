/* B3. Test every quote token in each complete B1 stream. */
#include "probe_arrays.h"

int main(void) {
    size_t n;
    while (fread(&n,1,sizeof(n),stdin)==sizeof(n)) {
        assert(n < (1<<24));
        uint8_t *bytes=storage(n+1,1);
        assert(fread(bytes,1,n,stdin)==n);
        NString text={bytes,n};
        ARRAY(tokens, Token, S_Token, n+2);
        assert(fn_scan(text,&tokens,n+2));
        for (size_t i=0;i<tokens.len;++i) {
            S_Token t=tokens.data[i];
            if (t.f_kind || bytes[t.f_start]!=34) continue;
            S_LiteralSize s=fn_literal_size(text,t);
            assert(s.f_bytes<=t.f_end-t.f_start && (s.f_valid || !s.f_bytes));
            size_t cap=s.f_bytes+1;
            ARRAY(out, usize, size_t, cap);
            out.data[0]=256;
            out.len=out_stack.top=1;
            assert(!fn_literal_into(text,t,&out,cap-1));
            assert(out.len==1 && out_stack.top==1 && out.data[0]==256);
            assert(fn_literal_into(text,t,&out,cap)==s.f_valid);
            assert(out.len==cap && out.data[0]==256);
            size_t row[]={i,t.f_line,t.f_column,s.f_valid,s.f_bytes};
            assert(fwrite(row,sizeof(row),1,stdout)==1);
            for (size_t j=1;j<out.len;++j) assert(out.data[j]<256);
            assert(fwrite(out.data+1,sizeof(size_t),s.f_bytes,stdout)==s.f_bytes);
            RELEASE(out);
        }
        RELEASE(tokens);
        free(bytes);
    }
    return ferror(stdin) || fflush(stdout);
}
