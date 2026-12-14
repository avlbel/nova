#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <string.h>

typedef size_t Task(size_t, size_t);
extern Task fn_scan, fn_compact, fn_pair, fn_scratch, fn_pool;

static long long now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return t.tv_sec * 1000000000LL + t.tv_nsec;
}

static void memory(void) {
    FILE *f = fopen("/proc/self/status", "r");
    if (!f) abort();
    char line[256];
    long peak = 0, hwm = 0, rss = 0;
    while (fgets(line, sizeof line, f)) {
        sscanf(line, "VmPeak: %ld", &peak);
        sscanf(line, "VmHWM: %ld", &hwm);
        sscanf(line, "VmRSS: %ld", &rss);
    }
    fclose(f);
    if (!peak || !hwm || !rss) abort();
    printf(" %ld %ld %ld", hwm, peak, rss);
}

int main(int argc, char **argv) {
    if (argc != 3) return 1;
    Task *tasks[] = {fn_scan, fn_compact, fn_pair, fn_scratch, fn_pool};
    size_t sizes[] = {800000, 800000, 800000, 3125, 300000};
    unsigned k = atoi(argv[1]);
    if (k >= sizeof tasks / sizeof tasks[0]) return 1;
    Task *run = tasks[k];
    size_t n = sizes[k], seed = atoi(argv[2]);
    long long t = now();
    size_t first = run(n, seed);
    long long cold = now() - t;
    size_t digest = first;
    t = now();
    for (unsigned i = 1; i <= 20; ++i)
        digest = digest * 31 + run(n, seed + i);
    long long warm = now() - t;
    printf("%zu %zu %lld %lld", first, digest, cold, warm);
    memory();
    puts("");
}
