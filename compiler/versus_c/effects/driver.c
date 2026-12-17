#define _POSIX_C_SOURCE 200809L
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <string.h>
#ifdef GOOSE
#include "go.h"
#endif

uint64_t run(int, uint64_t *, size_t);
static uint64_t now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return t.tv_sec * 1000000000ull + t.tv_nsec;
}

int main(int argc, char **argv) {
    if (argc != 3 || sizeof(size_t)!=8) return 1;
    FILE *f=fopen(argv[1],"rb");
    uint64_t n, expected[2];
    if (!f || fread(&n,8,1,f)!=1 || n>1000000 || fread(expected,8,2,f)!=2) abort();
    uint64_t *xs=malloc(n*sizeof *xs);
    if (!xs || fread(xs,8,n,f)!=n) abort();
    fclose(f);
#ifdef GOOSE
    goose_init(argc,argv);
#endif
    int both=atoi(argv[2]);
    int reps=both ? 4 : 12;
    if ((both!=0 && both!=1) || run(both,xs,n)!=expected[both]) abort();
    uint64_t start=now();
    for (int i=0; i<reps; ++i)
        if (run(both,xs,n)!=expected[both]) abort();
    uint64_t elapsed=now()-start;
    char line[256];
    size_t kb=0;
    f=fopen("/proc/self/status","r");
    if (!f) abort();
    while (fgets(line,sizeof line,f))
        if (sscanf(line,"VmHWM: %zu",&kb)==1) break;
    fclose(f);
    if (!kb) abort();
    printf("%d %" PRIu64 " %zu\n",reps,elapsed,kb);
    free(xs);
#ifdef GOOSE
    goose_exit();
#endif
}
