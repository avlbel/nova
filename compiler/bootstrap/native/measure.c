/* Separate translation unit without LTO. Read and consume outside kernel. */
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

typedef struct { size_t f_start, f_end, f_line, f_column, f_kind; } Token;
extern size_t scan(const uint8_t *, size_t, Token *, size_t);

static uint64_t ns(void) {
    struct timespec t;
    assert(clock_gettime(CLOCK_MONOTONIC, &t) == 0);
    return UINT64_C(1000000000) * t.tv_sec + t.tv_nsec;
}

static size_t high_water_kib(void) {
    FILE *f = fopen("/proc/self/status", "r");
    assert(f);
    size_t peak = 0;
    char line[256];
    while (fgets(line, sizeof(line), f))
        if (sscanf(line, "VmHWM: %zu", &peak) == 1) break;
    fclose(f);
    assert(peak);
    return peak;
}

int main(int argc, char **argv) {
    assert(argc == 4);
    size_t count = strtoull(argv[2], NULL, 10), reps = strtoull(argv[3], NULL, 10);
    uint64_t begin = ns();
    FILE *f = fopen(argv[1], "rb");
    assert(f && !fseek(f, 0, SEEK_END));
    long length = ftell(f);
    assert(length > 0 && length < (1<<24));
    size_t n = length;
    assert(count <= n+2 && reps && reps <= (1u<<28));
    rewind(f);
    uint8_t *input = malloc(n);
    Token *out = malloc(count*sizeof(Token));
    assert(input && out && fread(input, 1, n, f) == n);
    fclose(f);
    uint64_t loaded = ns();
    assert(scan(input, n, out, count) == count);
    uint64_t warm = ns();
    for (size_t r = 0; r < reps; ++r)
        assert(scan(input, n, out, count) == count);
    uint64_t elapsed = ns();
    uint64_t hash = UINT64_C(14695981039346656037);
    for (size_t i = 0; i < count; ++i) {
        Token t = out[i];
        size_t fields[] = {t.f_start, t.f_end, t.f_line, t.f_column, t.f_kind};
        for (size_t k = 0; k < 5; ++k)
            hash = (hash ^ fields[k]) * UINT64_C(1099511628211);
    }
    uint64_t end = ns();
    printf("%" PRIu64 " %" PRIu64 " %" PRIu64 " %" PRIu64 " %zu %016" PRIx64 "\n",
           loaded - begin, warm - loaded, elapsed - warm, end - elapsed, high_water_kib(), hash);
    free(out);
    free(input);
    return 0;
}
