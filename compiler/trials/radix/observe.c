/* Appended to one Nova library. Input words are little-endian on Linux x86-64.
   Long probes have a constant payload and consecutive keys in the prefix. */
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef TWO_SUMS
_Static_assert(sizeof(S_Entry) == 16, "four input words");
#else
_Static_assert(sizeof(S_Entry) == 8, "two input words");
#endif

int main(void) {
    uint32_t n, prefix;
    if (setvbuf(stdout, NULL, _IOLBF, 0)) return 1;
    while (fread(&n, sizeof n, 1, stdin) == 1) {
        if (fread(&prefix, sizeof prefix, 1, stdin) != 1 ||
            prefix > n || n > (1u << 20)) return 2;
        S_Entry *rows = n ? malloc(n * sizeof *rows) : NULL;
        S_Entry *copy = n ? malloc(n * sizeof *copy) : NULL;
        if (n && (!rows || !copy)) return 3;
        if (prefix) {
            if (fread(rows, sizeof *rows, 1, stdin) != 1) return 4;
            for (uint32_t i = 1; i < prefix; ++i) {
                rows[i] = rows[0];
#ifdef TWO_SUMS
                rows[i].f_start = rows[i].f_end = (int32_t)i;
#else
                rows[i].f_shift = (int32_t)i;
#endif
            }
        }
        if (n > prefix && fread(rows + prefix, sizeof *rows, n - prefix, stdin) != n - prefix)
            return 5;
        if (n) memcpy(copy, rows, n * sizeof *rows);
        NStack st = {rows, n, 1, n};
        Array_0_Entry src = {{&st, 0, 1}, n, rows};
        S_Stats out = fn_work(&src);
        if (src.len != n || src.data != rows || src.frame.stack != &st ||
            src.frame.mark != 0 || src.frame.level != 1 || st.data != rows ||
            st.top != n || st.depth != 1 || st.capacity != n ||
            (n && memcmp(copy, rows, n * sizeof *rows))) return 6;
        int32_t h2 = 0, l2 = 0;
#ifdef TWO_SUMS
        h2 = out.f_h2;
        l2 = out.f_l2;
#endif
        printf("%zu %" PRId32 " %" PRId32 " %" PRId32 " %" PRId32 "\n",
               out.f_count, out.f_h1, out.f_l1, h2, l2);
        free(copy);
        free(rows);
    }
    return feof(stdin) && !ferror(stdin) ? 0 : 7;
}
