#define _DEFAULT_SOURCE
#include "api.h"
#include <stdio.h>
#include <time.h>

static int dump;
static size_t calls;
static uint64_t now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return t.tv_sec * 1000000000ull + t.tv_nsec;
}
static size_t peak(void) {
    FILE *f = fopen("/proc/self/status", "r");
    char line[256];
    size_t result = 0;
    if (!f) abort();
    while (fgets(line, sizeof line, f))
        if (sscanf(line, "VmHWM: %zu", &result) == 1) break;
    fclose(f);
    if (!result) abort();
    return result;
}
static void emit(const void *p, size_t width, size_t n) {
    if (n && fwrite(p, width, n, stdout) != n) abort();
}

/* Separate translation unit, no LTO. All three arrays have to be live here. */
void publish(sl_u8 bytes, sl_u32 cuts, sl_u64 rows) {
    ++calls;
    if (cuts.len < 1 || cuts.data[0] || cuts.data[cuts.len-1] != bytes.len ||
        (rows.len ? rows.data[rows.len-1] : 0) != (uint64_t)cuts.len-1) abort();
    if (dump) {
        uint64_t header[] = {bytes.len, cuts.len, rows.len};
        emit(header, 8, 3);
        emit(bytes.data, 1, bytes.len);
        emit(cuts.data, 4, cuts.len);
        emit(rows.data, 8, rows.len);
    }
}

int main(int argc, char **argv) {
    if (argc != 2 || sizeof(size_t) != 8) return 1;
    unsigned reps = strtoul(argv[1], NULL, 10);
    dump = !reps;
    uint32_t n;
    if (fread(&n, 4, 1, stdin) != 1 || n > 8u*1024u*1024u) abort();
    sl_u8 input = {malloc(n+1), n};
    if (!input.data || fread(input.data, 1, n, stdin) != n) abort();
#ifdef GOOSE
    goose_init(argc, argv);
#endif
    uint64_t ok = parse(input);
    if (calls != ok) abort();
    if (reps && ok) {
        uint64_t t = now();
        for (unsigned k=0; k<reps; ++k)
            if (parse(input) != 1) abort();
        t = now()-t;
        if (calls != reps+1) abort();
        printf("%lu %zu\n", t, peak());
    }
#ifdef GOOSE
    goose_exit();
#endif
    free(input.data);
    return ok ? 0 : 2;
}
