/* Fresh, independent arrays in each timed batch. Check every byte after it. */
#define _POSIX_C_SOURCE 200809L
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "compact_abi.h"

static uint64_t stamp(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return t.tv_sec * UINT64_C(1000000000) + t.tv_nsec;
}

#ifdef GOOSE
static inline size_t run(Array_0_Item *a) {
    return finish(a, (size_t)apply((sl_Item_g){a->data,(int64_t)a->len}));
}
#else
extern size_t fn_work(Array_0_Item *);
#define run fn_work
#endif

int main(int argc, char **argv) {
    if (argc != 3) return 2;
    size_t n=strtoull(argv[1],NULL,10), reps=strtoull(argv[2],NULL,10);
    if (n>1048576 || !reps || reps>1048576) return 3;
    size_t stride=n+2, batch=262144/stride;
    if (!batch) batch=1;
    if (batch>4096) batch=4096;
    if (batch>reps) batch=reps;
    size_t bytes=stride*sizeof(S_Item);
    S_Item *raw=malloc(batch*bytes), *source=malloc(bytes), *want=malloc(bytes);
    NStack *stack=malloc(batch*sizeof(*stack));
    Array_0_Item *a=malloc(batch*sizeof(*a));
    size_t *returns=malloc(batch*sizeof(*returns));
    if (!raw || !source || !want || !stack || !a || !returns) return 4;
    memset(source,0x55,bytes);
    if (fread(source+1,sizeof(*source),n,stdin)!=n || fgetc(stdin)!=EOF) return 5;
    memset(source+n+1,0x77,sizeof(*source));
    memcpy(want,source,bytes);
    size_t kept=0;
    for (size_t i=1;i<=n;++i) {
        if (STOCK(source[i])>0) want[1+kept++]=source[i];
    }
#ifdef GOOSE
    goose_init(argc, argv);
#endif
    uint64_t elapsed=0;
    size_t done=0;
    for (int warm=1; warm || done<reps; warm=0) {
        size_t k=batch<reps-done ? batch : reps-done;
        for (size_t j=0;j<k;++j) {
            S_Item *p=raw+stride*j;
            memcpy(p,source,bytes);
            stack[j]=(NStack){p,1+n,2,1+n};
            a[j]=(Array_0_Item){{stack+j,1,2},n,p+1};
        }
        uint64_t t=stamp();
        for (size_t j=0;j<k;++j) returns[j]=run(a+j);
        t=stamp()-t;
        if (!warm) { elapsed+=t; done+=k; }
        for (size_t j=0;j<k;++j) {
            S_Item *p=raw+stride*j;
            if (returns[j]!=kept || a[j].len!=kept || stack[j].top!=1+kept ||
                a[j].frame.stack!=stack+j || a[j].data!=p+1 || a[j].frame.mark!=1 ||
                a[j].frame.level!=2 || stack[j].depth!=2 || stack[j].capacity!=1+n ||
                stack[j].data!=p || memcmp(p,want,bytes)) return 6;
        }
    }
#ifdef GOOSE
    goose_exit();
#endif
    FILE *f=fopen("/proc/self/status","r");
    char line[256];
    size_t peak=0;
    if (!f) return 7;
    while (fgets(line,sizeof line,f)) if (sscanf(line,"VmHWM: %zu",&peak)==1) break;
    fclose(f);
    if (!peak || !elapsed || fwrite(&elapsed,sizeof elapsed,1,stdout)!=1 ||
        fwrite(&peak,sizeof peak,1,stdout)!=1 ||
        fwrite(&kept,sizeof kept,1,stdout)!=1 ||
        fwrite(raw+1,sizeof(*raw),n,stdout)!=n) return 8;
    free(raw);
    free(source);
    free(want);
    free(stack);
    free(a);
    free(returns);
    return 0;
}
