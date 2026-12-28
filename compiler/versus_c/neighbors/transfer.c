
/* Input word order: case, n, m, cut, tag, source words, expected prefix. */
int main(void) {
    size_t words[5], count = 0, bytes;
    while ((bytes=fread(words, 1, sizeof words, stdin)) == sizeof words) {
        size_t n = words[1], m = words[2], used = n < m ? n : m;
        if (words[0] >= 12 || n > 257 || m > 258) return 1;
        size_t a[260], b[260], want[260], old[260];
        memset(a, 0x4d, sizeof a);
        memset(b, 0x6f, sizeof b);
        memcpy(want, b, sizeof b);
        if (fread(a+1, 8, n, stdin) != n || fread(want+1, 8, used, stdin) != used) return 2;
        memcpy(old, a, sizeof a);
        NStack s = {a+1,n,1,n}, d = {b+1,m,1,m};
        Array_0_usize src = {{&s,0,1},n,a+1}, out = {{&d,0,1},m,b+1};
        size_t result = fn_dispatch(words[0], &src, &out, words[4], words[3]);
        if (result != used || memcmp(a,old,sizeof a) || memcmp(b,want,sizeof b)
            || src.len != n || out.len != m || src.data != a+1 || out.data != b+1
            || s.top != n || d.top != m) {
            fprintf(stderr, "mismatch at %zu, variant %zu\n", count, words[0]);
            return 3;
        }
        ++count;
    }
    if (bytes || !feof(stdin) || ferror(stdin)) return 4;
    printf("%zu\n", count);
    return 0;
}
