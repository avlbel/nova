#define _POSIX_C_SOURCE 200809L
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

void prepare(int mode, int32_t *p, size_t n);
void finish(int32_t *p, size_t n);
int32_t invoke(int mode, int32_t *p, size_t n);

static uint64_t now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t))
        abort();
    return t.tv_sec * 1000000000ull + t.tv_nsec;
}

int main(int argc, char **argv) {
    if (argc != 4)
        return 1;
    size_t n = strtoul(argv[1], NULL, 10), reps = strtoul(argv[2], NULL, 10);
    int mode = atoi(argv[3]);
    if (!n || n > 4096 || !reps || mode < 0 || mode > 6)
        abort();
    int32_t *p = malloc(n * sizeof(*p));
    if (!p || fread(p, sizeof(*p), n, stdin) != n)
        abort();
    prepare(mode, p, n);
    if (mode)
        (void)invoke(mode, p, n);
    uint64_t start = now();
    int64_t total = 0;
    for (size_t j = 0; j < reps; ++j)
        total += invoke(mode, p, n);
    uint64_t elapsed = now() - start;
    finish(p, n);
    printf("%" PRIu64 " %" PRId64 "\n", elapsed, total);
    free(p);
}
