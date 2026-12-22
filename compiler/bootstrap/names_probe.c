/* Internal B2 protocol. The generated lexer.c contains lexer.nova + names.nova. */
#include "bridge.c"
#include <assert.h>

static void check_frame(NStack *s, Array_0_usize *a, size_t *data, size_t cap) {
    assert(a->data == data && s->data == data && a->len <= cap);
    assert(a->frame.stack == s && !a->frame.mark && a->frame.level == 1);
    assert(s->capacity == cap && s->top == a->len && s->depth == 1);
    assert(data[-1] == SIZE_MAX && data[cap] == SIZE_MAX);
    for (size_t j = a->len; j < cap; ++j) assert(data[j] == SIZE_MAX);
    leave_frame(&a->frame);
    assert(!s->top && !s->depth);
}

static size_t *area(size_t n) {
    size_t *p = malloc((n + 2)*sizeof(*p));
    assert(p);
    for (size_t i = 0; i < n+2; ++i) p[i] = SIZE_MAX;
    return p+1;
}

int main(void) {
    size_t request[3];
    while (fread(request, 1, sizeof(request), stdin) == sizeof(request)) {
        const size_t n = request[0], limit = request[1], buckets = request[2];
        assert(n < (1<<24) && limit <= n+2 && buckets <= n+2);
        uint8_t *text = malloc(n+1), *copy = malloc(n+1);
        assert(text && copy && fread(text, 1, n, stdin) == n);
        text[n] = 0xff;
        memcpy(copy, text, n+1);

        S_Token *data = malloc((n+2)*sizeof(*data));
        assert(data);
        size_t used = scan(text, n, data, n+2);
        assert(used > 0 && used <= n+2);
        S_Token *snapshot = malloc(used*sizeof(*data));
        assert(snapshot);
        memcpy(snapshot, data, used*sizeof(*data));

        size_t *out = area(limit), *table = area(buckets);
        NStack ts = {data, 0, 0, used}, cs = {out, 0, 0, limit}, bs = {table, 0, 0, buckets};
        Array_0_Token tokens = {enter_frame(&ts), used, data};
        resize_frame(tokens.frame, used, "tokens");
        Array_0_usize codes = {enter_frame(&cs), 0, out};
        Array_0_usize slots = {enter_frame(&bs), 0, table};
        bool ok = fn_index_names((NString){text,n}, &tokens, &codes, &slots, limit, buckets);
        assert(tokens.data == data && tokens.len == used && ts.top == used);
        assert(!memcmp(text, copy, n+1) && !memcmp(data, snapshot, used*sizeof(*data)));
        assert(codes.len <= used && (ok == (codes.len == used)));
        assert(slots.len == (limit < used ? 0 : buckets));

        /* Each entry denotes exactly one first occurrence. */
        uint8_t *seen = calloc(used, 1);
        assert(seen);
        for (size_t i = 0; i < slots.len; ++i) {
            size_t id = table[i];
            if (id) {
                assert(id <= codes.len && !seen[id-1] && out[id-1] == id);
                seen[id-1] = 1;
            }
        }
        for (size_t i = 0; i < codes.len; ++i) {
            assert(!out[i] || (out[i] <= i+1 && seen[out[i]-1]));
        }
        size_t reply[] = {used, ok, codes.len};
        assert(fwrite(reply, sizeof(reply), 1, stdout) == 1);
        assert(fwrite(out, sizeof(*out), codes.len, stdout) == codes.len);
        check_frame(&bs, &slots, table, buckets);
        check_frame(&cs, &codes, out, limit);
        leave_frame(&tokens.frame);
        assert(!ts.top && !ts.depth);
        free(seen);
        free(table-1);
        free(out-1);
        free(snapshot);
        free(data);
        free(copy);
        free(text);
    }
    return ferror(stdin) || fflush(stdout);
}
