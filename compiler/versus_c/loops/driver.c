#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#ifdef GOOSE
#include "go.h"
#endif

size_t run(int op, void *input, size_t n, int32_t *dst);

static uint64_t now(void) {
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts))
        abort();
    return ts.tv_sec * 1000000000ull + ts.tv_nsec;
}

static size_t peak(void) {
    FILE *f = fopen("/proc/self/status", "r");
    char line[256];
    size_t kb = 0;
    if (!f)
        abort();
    while (fgets(line, sizeof line, f))
        if (sscanf(line, "VmHWM: %zu", &kb) == 1)
            break;
    fclose(f);
    if (!kb)
        abort();
    return kb;
}

int main(int argc, char **argv) {
    if (argc != 4 || sizeof(size_t) != 8)
        return 1;
    int op = atoi(argv[1]);
    size_t n = strtoul(argv[2], NULL, 10), reps = strtoul(argv[3], NULL, 10);
    if (op < 0 || op > 6 || n > 16000000)
        abort();
    size_t bytes = n * (op < 5 ? sizeof(int32_t) : 1);
    void *s = malloc(bytes ? bytes : 1);
    int32_t *dst = (op == 2 || op == 3) ? malloc(bytes ? bytes : 1) : NULL;
    if (!s || ((op == 2 || op == 3) && !dst) || fread(s, 1, bytes, stdin) != bytes)
        abort();
    if (dst)
        memset(dst, 0xa5, bytes);
#ifdef GOOSE
    goose_init(argc, argv);
#endif
    size_t r = run(op, s, n, dst);
    if (reps) {
        uint64_t begin = now();
        for (size_t j = 0; j < reps; ++j)
            if (run(op, s, n, dst) != r)
                abort();
        uint64_t elapsed = now() - begin;
        printf("%zu %zu %zu\n", elapsed, peak(), r);
    } else {
        fwrite(&r, 8, 1, stdout);
        if (dst)
            fwrite(dst, 1, bytes, stdout);
    }
#ifdef GOOSE
    goose_exit();
#endif
    free(s);
    free(dst);
}
