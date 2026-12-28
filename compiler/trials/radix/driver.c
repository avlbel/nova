/* One process per interval. Header (n, repetitions), five expected values, then rows. */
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

_Static_assert(sizeof(size_t) == 8 && (WIDTH == 2 || WIDTH == 4), "row ABI");
extern void solve(const void *, size_t, int64_t *);
static const int64_t guard = INT64_C(0x5968778695a4b3c2);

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

static void check(const int64_t *out, const int64_t *expected, size_t i) {
    if (out[0] != guard || out[6] != guard || memcmp(out + 1, expected, 5 * sizeof *out)) {
        fprintf(stderr, "incorrect output at call %zu\n", i);
        abort();
    }
}

int main(int argc, char **argv) {
    size_t header[2];
    int64_t expected[5], out[33][7];
    if (fread(header, sizeof header, 1, stdin) != 1 ||
        fread(expected, sizeof expected, 1, stdin) != 1) return 2;
    const size_t n = header[0], reps = header[1];
    if (n > 131072 || (reps && reps != 32)) return 2;
    const size_t bytes = n * WIDTH * sizeof(int32_t);
    const size_t total = bytes + 2 * sizeof guard;
    unsigned char *raw = malloc(total), *copy = malloc(total);
    if (!raw || !copy) abort();
    void *rows = raw + sizeof guard;
    if (fread(rows, 1, bytes, stdin) != bytes || fgetc(stdin) != EOF || ferror(stdin)) return 2;
    memcpy(raw, &guard, sizeof guard);
    memcpy(raw + sizeof guard + bytes, &guard, sizeof guard);
    memcpy(copy, raw, total);
    for (size_t r = 0; r <= reps; ++r)
        for (size_t i = 0; i < 7; ++i) out[r][i] = guard;
#ifdef GOOSE
    goose_init(argc, argv);
#endif
#ifdef BLOOD
    if (blood_thread_enter()) abort();
#endif
    uint64_t report[2] = {0, 0};
    solve(rows, n, out[0] + 1);
    check(out[0], expected, 0);
    if (memcmp(raw, copy, total)) abort();
    if (reps) {
        const uint64_t before = stamp();
        for (size_t i = 1; i <= reps; ++i) solve(rows, n, out[i] + 1);
        report[0] = stamp() - before;
        if (memcmp(raw, copy, total)) abort();
        for (size_t i = 1; i <= reps; ++i) check(out[i], expected, i);
        report[1] = high_water();
    }
#ifdef BLOOD
    blood_thread_leave();
#endif
#ifdef GOOSE
    goose_exit();
#endif
    if (fwrite(report, sizeof report, 1, stdout) != 1) abort();
    free(copy);
    free(raw);
    return 0;
}
