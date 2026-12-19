#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

typedef size_t word;
typedef void mapping(size_t, word *, word *, word *);
_Static_assert(sizeof(word) == 8, "LP64");
#ifdef GOOSE
#include "generated.h"
#define MAP(name) \
    static void map_##name(size_t n, word *xs, word *ks, word *ys) { \
        if (goose_map_##name((sl_u64){xs,n}, (sl_u64){ks,n}, (sl_u64){ys,n}) != (int64_t)n) abort(); \
    }
#else
#define MAP(name) extern mapping map_##name;
#endif
MAP(popcount)
#ifndef PLAIN
MAP(leading_zeros)
MAP(trailing_zeros)
MAP(rotate_left)
MAP(rotate_right)
#endif

static mapping *const functions[] = {
    map_popcount,
#ifndef PLAIN
    map_leading_zeros, map_trailing_zeros, map_rotate_left, map_rotate_right
#endif
};

static uint64_t stamp(void) {
    struct timespec now;
    if (clock_gettime(CLOCK_MONOTONIC, &now)) abort();
    return now.tv_sec * UINT64_C(1000000000) + now.tv_nsec;
}

static size_t high_water(void) {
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

int main(int argc, char **argv) {
    if (argc != 4) return 2;
    size_t op = strtoul(argv[1], NULL, 10), n = strtoul(argv[2], NULL, 10);
    size_t reps = strtoul(argv[3], NULL, 10);
    if (op >= sizeof(functions)/sizeof(*functions) || n > 65539 || !reps) return 2;
    mapping *fn = functions[op];
    word *data[3], *model[3];
    size_t bytes = (n+2)*sizeof(word);
    for (int j=0; j<3; ++j) {
        data[j] = malloc(bytes);
        model[j] = malloc(bytes);
        if (!data[j] || !model[j]) abort();
        model[j][0] = 1234567;
        model[j][n+1] = SIZE_MAX - 987;
        if (fread(model[j]+1, sizeof(word), n, stdin) != n) abort();
        memcpy(data[j], model[j], bytes);
    }
    if (fgetc(stdin) != EOF) abort();
#ifdef GOOSE
    goose_init(argc, argv);
#endif
    uint64_t elapsed = 0;
    for (int phase=0; phase<2; ++phase) {
        for (size_t i=1; i<=n; ++i) data[2][i] = ~model[2][i];
        size_t count = phase ? reps : 1;
        uint64_t start = stamp();
        for (size_t j=0; j<count; ++j) fn(n, data[0]+1, data[1]+1, data[2]+1);
        elapsed = stamp() - start;
        for (int j=0; j<3; ++j)
            if (memcmp(data[j], model[j], bytes)) abort();
    }
    size_t peak = high_water();
#ifdef GOOSE
    goose_exit();
#endif
    printf("%llu %zu\n", (unsigned long long)elapsed, peak);
    for (int j=0; j<3; ++j) {
        free(data[j]);
        free(model[j]);
    }
    return 0;
}
