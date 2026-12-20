#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#ifdef GOOSE
#include "go.h"
static void batch(size_t n, int32_t *a, size_t *out) {
    if (apply((sl_i32){a,n}, (sl_u64){out,1}) != (int64_t)n) abort();
}
#else
void batch(size_t n, int32_t *a, size_t *out);
#endif

static uint64_t stamp(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return t.tv_sec * UINT64_C(1000000000) + t.tv_nsec;
}

int main(int argc, char **argv) {
    if(argc!=3 || sizeof(size_t)!=8 || strtoull(argv[1],NULL,10)!=4) return 2;
    size_t h[4], reps=strtoull(argv[2],NULL,10);
    if(!reps || fread(h,8,4,stdin)!=4 || fgetc(stdin)!=EOF) return 2;
    size_t n=h[0], order=h[1], hist[251]={0}, out[5];
    if(n>1000000 || order>3 || h[2]>UINT32_MAX) abort();
    int32_t *a=calloc(n+1,sizeof(*a)), *backup=malloc((n+1)*sizeof(*a));
    if(!a || !backup) abort();
    uint32_t state=(uint32_t)h[2];
    for(size_t i=0;i<n;++i) {
        state = state*1664525u+1013904223u;
        uint32_t k=state%251;
        hist[k]++;
        a[order==1 ? n-i-1 : i]=(int32_t)k-125;
    }
    if(order==2){
        size_t pos=0;
        for(int k=0;k<251;k++)
            for(size_t j=0;j<hist[k];j++) a[pos++]=k-125;
        if(pos!=n) abort();
    }
    if(order==3){
        if(n>0)a[0]=INT32_MIN;
        if(n>1)a[1]=0;
        if(n>2)a[2]=INT32_MAX;
    }
    size_t checksum=0;
    for(size_t i=0;i<n;++i) checksum+=(i+1)*(uint32_t)a[i];
    if(checksum!=h[3]) abort();
    memcpy(backup,a,n*sizeof(*a));
    memset(out,255,sizeof(out));
#ifdef GOOSE
    goose_init(argc, argv);
#endif
    batch(n,a,out);
    uint64_t begin=stamp();
    for(size_t i=0;i<reps;++i) batch(n,a,out);
    uint64_t elapsed=stamp()-begin;
    if(memcmp(a,backup,n*sizeof(*a)) || a[n] || out[4]!=SIZE_MAX) abort();
    FILE *f=fopen("/proc/self/status","r");
    char line[256];
    size_t peak=0;
    if(!f) abort();
    while(fgets(line,sizeof line,f)) if(sscanf(line,"VmHWM: %zu",&peak)==1) break;
    fclose(f);
#ifdef GOOSE
    goose_exit();
#endif
    if(!peak || fwrite(out,8,4,stdout)!=4) abort();
    fprintf(stderr,"%llu %zu\n",(unsigned long long)elapsed,peak);
    free(a);
    free(backup);
    return 0;
}
