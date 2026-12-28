/* Same input/output ABI as D134. Header[1] == 0 exercises all calls without a timer. */
#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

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

static void check(const int64_t *out, const int64_t *expected) {
    if (out[0] != guard || out[6] != guard || memcmp(out + 1, expected, 5 * sizeof *out))
        abort();
}

int main(void) {
    size_t header[2];
    int64_t expected[5];
    if (fread(header, sizeof header, 1, stdin) != 1 ||
        fread(expected, sizeof expected, 1, stdin) != 1) return 2;
    const size_t n = header[0], timed = header[1] != 0;
    const size_t reps = n <= 33 ? 65536 : n <= 257 ? 8192 : n <= 1025 ? 2048 : 128;
    if (n > 131072 || (timed && reps != header[1])) return 2;
    const size_t bytes = n * WIDTH * sizeof(int32_t);
    const size_t total = bytes + 2 * sizeof guard;
    unsigned char *raw = malloc(total), *copy = malloc(total);
    int64_t (*out)[7] = malloc((reps + 1) * sizeof *out);
    if (!raw || !copy || !out) abort();
    void *rows = raw + sizeof guard;
    if (fread(rows, 1, bytes, stdin) != bytes || fgetc(stdin) != EOF || ferror(stdin)) return 2;
    memcpy(raw, &guard, sizeof guard);
    memcpy(raw + sizeof guard + bytes, &guard, sizeof guard);
    memcpy(copy, raw, total);
    for (size_t r = 0; r <= reps; ++r)
        for (size_t i = 0; i < 7; ++i) out[r][i] = guard;
    uint64_t report[2] = {0, 0};
    solve(rows, n, out[0] + 1);
    check(out[0], expected);
    if (memcmp(raw, copy, total)) abort();
    const uint64_t before = timed ? stamp() : 0;
    for (size_t i = 1; i <= reps; ++i) solve(rows, n, out[i] + 1);
    if (timed) report[0] = stamp() - before;
    if (memcmp(raw, copy, total)) abort();
    for (size_t i = 0; i <= reps; ++i) check(out[i], expected);
    if (timed) report[1] = high_water();
    if (fwrite(report, sizeof report, 1, stdout) != 1) abort();
    free(out);
    free(copy);
    free(raw);
    return 0;
}
