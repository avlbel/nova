#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <time.h>
#include <string.h>

_Static_assert(sizeof(size_t)==8,"LP64");
#ifdef GOOSE
#include "work.h"
#elif defined(ZED)
#include "work.h"
static size_t fn_run(size_t n, size_t r, size_t w) {
    struct work_fn_run_result out = work_fn_run(n, r, w);
    if (out.tag != work_fn_run_result_ok) abort();
    return out.value;
}
#else
#ifdef BLOOD
#include "out.h"
#endif
extern size_t CALL(size_t, size_t, size_t);
#endif

static uint64_t now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;
}

static size_t peak(void) {
    FILE *f = fopen("/proc/self/status", "r");
    if (!f) abort();
    char line[256];
    size_t kb = 0;
    while (fgets(line, sizeof line, f))
        if (sscanf(line, "VmHWM: %zu kB", &kb)==1) break;
    fclose(f);
    if (!kb) abort();
    return kb;
}

static void domain(size_t n, size_t r, size_t w) {
    if (n>65536 || r>=2147483647 || w>1024 || (!w && n)) abort();
#ifndef NOVA
    if (!w) abort();
#endif
}

int main(int argc, char **argv) {
#ifdef GOOSE
    goose_init(argc, argv);
#elif defined(BLOOD)
    if (blood_thread_enter()) abort();
#endif
    if (argc==1) {
        size_t n,r,w;
        while (scanf("%zu%zu%zu", &n, &r, &w)==3) {
            domain(n,r,w);
            printf("%zu\n", (size_t)CALL(n,r,w));
        }
        if (!feof(stdin)) abort();
    } else {
        if (argc!=5) abort();
        size_t n=strtoull(argv[1],0,10), r=strtoull(argv[2],0,10);
        size_t w=strtoull(argv[3],0,10), reps=strtoull(argv[4],0,10);
        domain(n,r,w);
        if (!reps || reps>131072) abort();
        size_t first=CALL(n,r,w), sum=0;
        uint64_t begin=now();
        for (size_t i=0; i<reps; ++i) sum+=CALL(n,r,w);
        uint64_t duration=now()-begin;
        if (!duration || sum!=first*reps) abort();
        printf("%zu %zu %zu\n",(size_t)duration,first,peak());
    }
#ifdef GOOSE
    goose_exit();
#elif defined(BLOOD)
    blood_thread_leave();
#endif
    return 0;
}
