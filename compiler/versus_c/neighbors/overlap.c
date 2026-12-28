/* A separate translation unit. ENTRY is the module's actual fn_edgeN or fn_runN. */
#include <stdio.h>
#include <string.h>
#include "../llvm01/array_abi.h"

extern size_t ENTRY(Array_0_usize *, Array_0_usize *, size_t);

static int unchanged(const Array_0_usize *a, const NStack *s, size_t *data, size_t n) {
    return a->data == data && a->len == n && a->frame.stack == s &&
           a->frame.mark == 0 && a->frame.level == 1 &&
           s->data == data && s->top == n && s->capacity == n && s->depth == 1;
}

static int equal(char block, size_t n, const size_t *got, const size_t *want) {
    for (size_t j = 0; j < n; ++j) {
        if (got[j] != want[j]) {
            fprintf(stderr, "%c[%zu] got=%zu expected=%zu\n", block, j, got[j], want[j]);
            return 0;
        }
    }
    return 1;
}

static int probe(size_t n, size_t m, size_t k, size_t x, size_t y) {
    if (n > 512 || m > 513 || x > 515 || y > 515 || (!x != !y)) return 2;
    /* Positive offsets share one allocation, with a sentinel at each end.
       Two zero offsets use distinct arrays of exactly the advertised sizes.
       Only a zero length can receive a null pointer. */
    size_t end = x+n > y+m ? x+n : y+m;
    size_t na = x ? end+1 : (n ? n : 1);
    size_t nb = y || !m ? 1 : m;
    size_t a[na], b[nb], want_a[na], want_b[nb];
    size_t *src = x || n ? a+x : NULL;
    size_t *dst = y ? a+y : (m ? b : NULL);
    size_t used = n < m ? n : m;
    memset(a, 0x18, sizeof a);
    memset(b, 0xf6, sizeof b);
    if (n && fread(src, sizeof(size_t), n, stdin) != n) return 3;
    memcpy(want_a, a, sizeof a);
    memcpy(want_b, b, sizeof b);
    size_t *want = y ? want_a+y : want_b;
    if (used && fread(want, sizeof(size_t), used, stdin) != used) return 3;

    NStack s = {src, n, 1, n}, d = {dst, m, 1, m};
    Array_0_usize input = {{&s, 0, 1}, n, src}, output = {{&d, 0, 1}, m, dst};
    size_t got = ENTRY(&input, &output, k);
    if (got != used) {
        fprintf(stderr, "returned=%zu expected=%zu\n", got, used);
        return 4;
    }
    if (!unchanged(&input, &s, src, n) || !unchanged(&output, &d, dst, m)) return 5;
    if (!equal('a', na, a, want_a) || !equal('b', nb, b, want_b)) return 6;
    return 0;
}

int main(void) {
    size_t count = 0, header[5], bytes;
    while ((bytes = fread(header, 1, sizeof header, stdin)) == sizeof header) {
        int rc = probe(header[0], header[1], header[2], header[3], header[4]);
        if (rc) {
            fprintf(stderr, "case=%zu n=%zu m=%zu k=%zu x=%zu y=%zu\n",
                    count, header[0], header[1], header[2], header[3], header[4]);
            return rc;
        }
        ++count;
    }
    if (bytes || !feof(stdin) || ferror(stdin)) return 7;
    printf("%zu\n", count);
    return 0;
}
