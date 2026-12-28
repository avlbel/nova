/* One package is eight independent calls, sharing only the immutable input. */
#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#ifdef GOOSE
#include "go.h"
#endif
#ifdef BLOOD
#include "out.h"
#endif

_Static_assert(sizeof(size_t) == 8, "LP64");
#define EACH(M) M(0) M(1) M(2) M(3) M(4) M(5) M(6) M(7)
#define DECLARE(i) extern size_t apply##i(size_t *, size_t *, size_t, size_t, size_t);
EACH(DECLARE)

static uint64_t stamp(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return t.tv_sec * UINT64_C(1000000000) + t.tv_nsec;
}

static size_t high_water(void) {
    FILE *f = fopen("/proc/self/status", "r");
    char line[256];
    size_t peak = 0;
    if (!f) abort();
    while (fgets(line, sizeof line, f))
        if (sscanf(line, "VmHWM: %zu", &peak) == 1) break;
    if (fclose(f) || !peak) abort();
    return peak;
}

static void package(size_t *xs, size_t **outputs, size_t n, size_t m, size_t limit) {
    size_t count = n < m ? n : m;
#define CALL(i) if (apply##i(xs, outputs[i], n, m, limit) != count) abort();
    EACH(CALL)
#undef CALL
}

int main(int argc, char **argv) {
    size_t header[4];
    if (fread(header, sizeof header, 1, stdin) != 1) return 2;
    size_t n = header[0], m = header[1], limit = header[2], reps = header[3];
    if (n > 4096 || m > 4096 || reps > 128) return 2;
    const size_t marker = UINT64_C(0xb1b2b3b4b5b6b7b8);
    size_t *raw = malloc(8*(n+2)), *backup = malloc(8*(n+2)), *out[8];
    if (!raw || !backup || fread(raw+1, 8, n, stdin) != n || fgetc(stdin) != EOF) abort();
    raw[0] = raw[n+1] = marker;
    memcpy(backup, raw, 8*(n+2));
    for (size_t i = 0; i < 8; ++i) {
        size_t *p = malloc(8*(m+2));
        if (!p) abort();
        p[0] = p[m+1] = marker+i;
        out[i] = p+1;
    }
#ifdef GOOSE
    goose_init(argc, argv);
#endif
#ifdef BLOOD
    if (blood_thread_enter()) abort();
#endif
    uint64_t report[2] = {0, 0};
    for (int timed = 0; timed <= (reps != 0); ++timed) {
        for (size_t i = 0; i < 8; ++i) memset(out[i], 255, 8*m);
        /* Zero repetitions select the untimed functional checks. */
        size_t rounds = timed ? reps : 1;
        uint64_t start = timed ? stamp() : 0;
        for (size_t r = 0; r < rounds; ++r) package(raw+1, out, n, m, limit);
        if (timed) report[0] = stamp()-start;
        if (memcmp(raw, backup, 8*(n+2))) abort();
        for (size_t i = 0; i < 8; ++i)
            if (out[i][-1] != marker+i || out[i][m] != marker+i) abort();
    }
    if (reps) report[1] = high_water();
#ifdef BLOOD
    blood_thread_leave();
#endif
#ifdef GOOSE
    goose_exit();
#endif
    if (fwrite(report, sizeof report, 1, stdout) != 1) abort();
    for (size_t i = 0; i < 8; ++i) {
        if (fwrite(out[i], 8, m, stdout) != m) abort();
        free(out[i]-1);
    }
    free(raw);
    free(backup);
    return 0;
}
