/* Bounded binary protocol for differential tests on little-endian Linux LP64. */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct { size_t f_start, f_end, f_line, f_column, f_kind; } Token;
extern size_t scan(const uint8_t *, size_t, Token *, size_t);

int main(void) {
    size_t pair[2];
    while (fread(pair, 1, sizeof(pair), stdin) == sizeof(pair)) {
        const size_t n = pair[0], cap = pair[1];
        assert(n <= 16*1024*1024 && cap <= n+2);
        uint8_t *p = malloc(n+2), *copy = malloc(n+2);
        Token *out = malloc((cap+2)*sizeof(*out));
        assert(out && p && copy);
        p[0] = 0xff;
        p[n+1] = 0x7f;
        assert(fread(p+1, 1, n, stdin) == n);
        memcpy(copy, p, n+2);
        Token guard = {1, 7, 0x12345678, 42, 900};
        out[0] = out[cap+1] = guard;
        size_t used = scan(p+1, n, out+1, cap);
        assert(used == SIZE_MAX || used <= cap);
        assert(!memcmp(copy, p, n+2));
        assert(!memcmp(out, &guard, sizeof(guard)));
        assert(!memcmp(out+cap+1, &guard, sizeof(guard)));
        assert(fwrite(&used, sizeof(used), 1, stdout) == 1);
        size_t written = used == SIZE_MAX ? cap : used;
        assert(fwrite(out+1, sizeof(*out), written, stdout) == written);
        free(out);
        free(copy);
        free(p);
    }
    return ferror(stdin) || fflush(stdout);
}
