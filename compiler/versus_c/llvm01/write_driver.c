/* One in-place transformation per external call. No data generation in the interval. */
#define _POSIX_C_SOURCE 200809L
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "array_abi.h"

#ifdef GOOSE
#include "go.h"
#define RUN() apply((sl_u64){a.data, (int64_t)a.len})
#else
extern size_t fn_work(Array_0_usize *);
#define RUN() fn_work(&a)
#endif

static uint64_t stamp(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return t.tv_sec * UINT64_C(1000000000) + t.tv_nsec;
}

int main(int argc, char **argv) {
    if (argc != 3) return 2;
    size_t n = strtoull(argv[1], NULL, 10), reps = strtoull(argv[2], NULL, 10);
    if (n > 1048576 || !reps) return 3;
    size_t width = (n+2)*sizeof(size_t);
    size_t *raw = malloc(width), *copy = malloc(width);
    if (!raw || !copy || fread(raw+1,sizeof(size_t),n,stdin)!=n || fgetc(stdin)!=EOF)
        return 4;
    raw[0] = SIZE_MAX;
    raw[n+1] = SIZE_MAX-1;
    memcpy(copy,raw,width);
    NStack stack = {raw+1,n,1,n};
    Array_0_usize a = {{&stack,0,1},n,raw+1};
    unsigned char frame[sizeof(a)], state[sizeof(stack)];
    memcpy(frame,&a,sizeof(a));
    memcpy(state,&stack,sizeof(stack));
#ifdef GOOSE
    goose_init(argc, argv);
#endif
    /* Check one call separately and undo it before the even timed batch. */
    size_t *once = malloc(width);
    if (!once || (reps & 1) || RUN()!=n) return 8;
    memcpy(once,raw,width);
    if (once[0]!=SIZE_MAX || once[n+1]!=SIZE_MAX-1 ||
        memcmp(frame,&a,sizeof(a)) || memcmp(state,&stack,sizeof(stack))) return 9;
    if (RUN()!=n || memcmp(copy,raw,width) || memcmp(frame,&a,sizeof(a)) ||
        memcmp(state,&stack,sizeof(stack))) return 10;
    uint64_t begin = stamp();
    for (size_t j=0; j<reps; j++) if (RUN()!=n) abort();
    uint64_t elapsed = stamp()-begin;
#ifdef GOOSE
    goose_exit();
#endif
    if (memcmp(copy,raw,width) || memcmp(frame,&a,sizeof(a)) ||
        memcmp(state,&stack,sizeof(stack))) return 5;
    FILE *f = fopen("/proc/self/status","r");
    char line[256];
    size_t peak = 0;
    if (!f) return 6;
    while (fgets(line,sizeof line,f)) if (sscanf(line,"VmHWM: %zu",&peak)==1) break;
    fclose(f);
    if (!peak) return 7;
    if (fwrite(&elapsed,sizeof elapsed,1,stdout)!=1 ||
        fwrite(&peak,sizeof peak,1,stdout)!=1 ||
        fwrite(once+1,sizeof(size_t),n,stdout)!=n) return 11;
    free(once);
    free(copy);
    free(raw);
}
