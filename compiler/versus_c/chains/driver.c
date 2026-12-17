#define _POSIX_C_SOURCE 200809L
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#ifdef GOOSE
#include "go.h"
#endif

int64_t run(int op, int32_t *p, size_t n);

static uint64_t now(void) {
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts))
        abort();
    return ts.tv_sec * 1000000000ull + ts.tv_nsec;
}

static size_t memory(const char *format) {
    FILE *f = fopen("/proc/self/status", "r");
    char line[256];
    size_t kb = 0;
    if (!f)
        abort();
    while (fgets(line, sizeof line, f))
        if (sscanf(line, format, &kb) == 1)
            break;
    fclose(f);
    if (!kb)
        abort();
    return kb;
}

int main(int argc, char **argv) {
    if (argc != 4 || sizeof(size_t) != 8)
        return 1;
    size_t n = strtoul(argv[1], NULL, 10), reps = strtoul(argv[2], NULL, 10);
    if (!reps || n > 2097152)
        abort();
    int32_t *xs = malloc((n ? n : 1) * sizeof(*xs));
    if (!xs || fread(xs, sizeof(*xs), n, stdin) != n)
        abort();
#ifdef GOOSE
    goose_init(argc, argv);
#endif
    int op = atoi(argv[3]);
    int64_t r = run(op, xs, n);
    uint64_t begin = now();
    for (size_t i = 0; i < reps; ++i)
        if (run(op, xs, n) != r)
            abort();
    uint64_t elapsed = now() - begin;
    printf("%" PRIu64 " %zu %zu %" PRId64 "\n", elapsed, memory("VmHWM: %zu"),
           memory("VmSize: %zu"), r);
#ifdef GOOSE
    goose_exit();
#endif
    free(xs);
}
