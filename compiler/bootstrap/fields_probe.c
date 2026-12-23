/* B3. Only this test process assembles the three Nova passes via C. */
#include "bridge.c"
#include <assert.h>

_Static_assert(sizeof(S_Field) == 3*sizeof(size_t), "field layout");

static void *storage(size_t count, size_t width) {
    void *p = calloc(count ? count : 1, width);
    assert(p);
    return p;
}

#define ARRAY(name, Tag, type, count)                                       \
    NStack name##_stack = {storage(count, sizeof(type)), 0, 0, count};       \
    Array_0_##Tag name = {enter_frame(&name##_stack), 0, name##_stack.data}

#define RELEASE(name)                                                      \
    do {                                                                   \
        assert(name.len == name##_stack.top && name.len <= name##_stack.capacity); \
        assert(name.data == name##_stack.data);                            \
        leave_frame(&name.frame);                                          \
        assert(!name##_stack.depth && !name##_stack.top);                  \
        free(name##_stack.data);                                           \
    } while (0)

int main(void) {
    size_t input[4];
    while (fread(input, 1, sizeof(input), stdin) == sizeof(input)) {
        const size_t n=input[0], lists=input[1], limit=input[2], space=input[3];
        assert(n < (1<<24) && lists && lists <= n+2 && limit <= n+2 && space <= n+2);
        uint8_t *bytes = storage(n, 1);
        assert(fread(bytes, 1, n, stdin) == n);
        NString text = {bytes,n};
        ARRAY(tokens, Token, S_Token, n+2);
        assert(fn_scan(text, &tokens, n+2));
        const size_t size = tokens.len;
        ARRAY(codes, usize, size_t, size);
        ARRAY(slots, usize, size_t, size);
        assert(fn_index_names(text, &tokens, &codes, &slots, size, size));
        RELEASE(slots);
        ARRAY(fields, Field, S_Field, limit);
        ARRAY(marks, usize, size_t, space);
        size_t next = 0;
        for (size_t j=0; j<lists; ++j) {
            size_t args[2];
            assert(fread(args,sizeof(args),1,stdin)==1);
            const size_t start=args[0], record=args[1];
            assert(record<=1 && start>=next && start<size);
            const size_t previous=fields.len;
            S_Step s=fn_field_list(text,&tokens,&codes,record,start,&fields,&marks,limit,space);
            assert(s.f_at<size && s.f_status<=14 && s.f_status!=8 && fields.len>=previous && fields.len<=limit);
            assert(!s.f_status || j+1==lists);
            next=s.f_at;
            const size_t emitted=s.f_status ? 0 : fields.len-previous;
            size_t out[]={s.f_status,s.f_at,s.f_first,s.f_split,emitted};
            assert(fwrite(out,sizeof(out),1,stdout)==1);
            assert(fwrite(fields.data+previous,sizeof(S_Field),emitted,stdout)==emitted);
        }
        RELEASE(marks);
        RELEASE(fields);
        RELEASE(codes);
        RELEASE(tokens);
        free(bytes);
    }
    return ferror(stdin) || fflush(stdout);
}
