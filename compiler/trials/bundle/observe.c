/* Appended to a single checked library. Compare every observable word outside timers. */
#include <stdio.h>
#include <string.h>
int main(void) {
    size_t i = 0, head[3];
    size_t a[520], b[520], old[520], want[520];
    while (fread(head, sizeof head, 1, stdin) == 1) {
        size_t n = head[0], m = head[1], k = head[2], size = n < m ? n : m;
        if (n > 512 || m > 512) return 4;
        memset(a, 0x18, sizeof a);
        memset(b, 0xf6, sizeof b);
        memcpy(want, b, sizeof b);
        if (fread(a+1, 8, n, stdin) != n || fread(want+1, 8, size, stdin) != size) return 5;
        memcpy(old, a, sizeof a);
        NStack s = {a+1,n,1,n}, d = {b+1,m,1,m};
        Array_0_usize src = {{&s,0,1},n,a+1}, out = {{&d,0,1},m,b+1};
        size_t result = fn_CALL(&src, &out, k);
        if (result != size || memcmp(a, old, sizeof a) || memcmp(b, want, sizeof b) ||
            src.len != n || src.data != a+1 || out.len != m || out.data != b+1 ||
            src.frame.stack != &s || out.frame.stack != &d ||
            s.data != a+1 || d.data != b+1 || s.top != n || d.top != m ||
            s.depth != 1 || d.depth != 1 || s.capacity != n || d.capacity != m) {
            printf("%zu\n", i);
            return 3;
        }
        ++i;
    }
    printf("%zu\n", i);
    return feof(stdin) && !ferror(stdin) ? 0 : 6;
}
