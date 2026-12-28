/* Included after the generated library, Linux x86-64. Only probe calls work. */
#include <inttypes.h>

static void show(S_Stats s) {
    int32_t h2 = 0, l2 = 0;
#ifdef TWO_SUMS
    h2 = s.f_h2;
    l2 = s.f_l2;
#endif
    printf("%zu %" PRId32 " %" PRId32 " %" PRId32 " %" PRId32 "\n",
           s.f_count, s.f_h1, s.f_l1, h2, l2);
}

int main(void) {
    uint32_t n, index;
    static S_Entry rows[NOVA_CAP + 1], copy[NOVA_CAP + 1];
    S_Entry replacement;
    while (fread(&n, sizeof n, 1, stdin) == 1) {
        if (n > NOVA_CAP + 1 || fread(&index, sizeof index, 1, stdin) != 1 ||
            (n && index >= n) || fread(rows, sizeof *rows, n, stdin) != n ||
            fread(&replacement, sizeof replacement, 1, stdin) != 1) return 1;
        memcpy(copy, rows, n * sizeof *rows);
        NStack st = {rows, n, 1, n};
        Array_0_Entry src = {{&st, 0, 1}, n, rows};
        S_Result out = fn_probe(&src, index, replacement);
        if (!out.f_intact || src.len != n || src.data != rows ||
            src.frame.stack != &st || src.frame.mark || src.frame.level != 1 ||
            st.data != rows || st.top != n || st.depth != 1 || st.capacity != n ||
            memcmp(rows, copy, n * sizeof *rows)) return 2;
        show(out.f_before);
        show(out.f_after);
        if (fflush(stdout)) return 3;
    }
    return ferror(stdin);
}
