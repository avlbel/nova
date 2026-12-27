#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "array_abi.h"
#ifdef GOOSE
#include "go.h"
#endif
#ifdef BLOOD
#include "out.h"
#endif

typedef Array_0_usize A;
#ifdef NOVA
extern size_t fn_run(A *, A *, size_t);
#define RUN(r) fn_run(&a, &b, r)
#else
extern size_t fn_run_plain(size_t *, size_t *, size_t, size_t);
#define RUN(r) fn_run_plain(src, dst, n, r)
#endif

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
    fclose(f);
    if (!peak) abort();
    return peak;
}

int main(int argc, char **argv) {
    size_t n, reps;
    if (fread(&n, 8, 1, stdin) != 1 || n > 32768 ||
        fread(&reps, 8, 1, stdin) != 1 || reps > 1048576) return 2;
    size_t bytes = (n+2)*8;
    size_t *raw = malloc(bytes), *out = malloc(bytes), *backup = malloc(n*8+8);
    if (!raw || !out || !backup || fread(backup, 8, n, stdin) != n || fgetc(stdin) != EOF) abort();
    size_t *src = raw+1, *dst = out+1;
    NStack frames[] = {{src, n, 1, n}, {dst, n, 1, n}};
    A a = {{&frames[0], 0, 1}, n, src}, b = {{&frames[1], 0, 1}, n, dst};
    const A prev[] = {a, b};
    const NStack before[] = {frames[0], frames[1]};
#ifdef GOOSE
    goose_init(argc, argv);
#endif
#ifdef BLOOD
    if (blood_thread_enter()) abort();
#endif
    uint64_t result[4] = {0, 0, 0, 0};
    for (int timed = 0; timed <= 1; ++timed) {
        memset(raw, 0x5a, bytes);
        memset(out, 0xa5, bytes);
        memcpy(src, backup, n*8);
        size_t r = timed ? reps : 5;
        uint64_t begin = stamp();
        size_t sum = RUN(r);
        uint64_t dt = stamp()-begin;
        if (raw[0] != UINT64_C(0x5a5a5a5a5a5a5a5a) || raw[n+1] != raw[0] ||
            out[0] != UINT64_C(0xa5a5a5a5a5a5a5a5) || out[n+1] != out[0] ||
            memcmp(&a, prev, sizeof a) || memcmp(&b, prev+1, sizeof b) ||
            memcmp(frames, before, sizeof frames)) abort();
        if (timed) {
            result[0] = dt;
            result[1] = high_water();
        }
        result[2+timed] = sum;
    }
#ifdef BLOOD
    blood_thread_leave();
#endif
#ifdef GOOSE
    goose_exit();
#endif
    if (fwrite(result, 8, 4, stdout) != 4 ||
        fwrite(src, 8, n, stdout) != n || fwrite(dst, 8, n, stdout) != n) abort();
    free(raw);
    free(out);
    free(backup);
    return 0;
}
