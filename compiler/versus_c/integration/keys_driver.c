#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#ifdef GOOSE
#include "go.h"
static void batch(size_t n, size_t *a, size_t *out) {
    if (apply((sl_u64){a,n}, (sl_u64){out,1}) != (int64_t)n) abort();
}
#else
void batch(size_t n, size_t *a, size_t *out);
#endif

static uint64_t stamp(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return t.tv_sec * UINT64_C(1000000000) + t.tv_nsec;
}

/* The four input words specify the full data, including an independent
   positional checksum. Expansion and checking are outside the timed loop. */
static void fill(size_t *a, size_t *backup, size_t n, size_t order, uint32_t state) {
    size_t offsets[252]={0};
    for(size_t i=0;i<n;++i) {
        state = state*1664525u+1013904223u;
        backup[i]=(order==3 && i<4) ? (size_t[]){SIZE_MAX,0,1,SIZE_MAX-1}[i] : state;
        ++offsets[backup[i]%251+1];
    }
    for(size_t i=1;i<=251;++i) offsets[i]+=offsets[i-1];
    for(size_t i=0;i<n;++i) {
        size_t at=order==1 ? n-i-1 : order==2 ? offsets[backup[i]%251]++ : i;
        a[at]=backup[i];
    }
    memcpy(backup,a,n*sizeof(size_t));
}

int main(int argc, char **argv) {
    if(argc!=3 || sizeof(size_t)!=8 || strtoull(argv[1],NULL,10)!=4) return 2;
    size_t h[4], reps=strtoull(argv[2],NULL,10);
    if(!reps || fread(h,8,4,stdin)!=4 || fgetc(stdin)!=EOF) return 2;
    size_t n=h[0];
    if(n>1000000 || h[1]>3 || h[2]>UINT32_MAX) abort();
    size_t *a=calloc(n+1,8), *backup=malloc((n+1)*8), out[5];
    if(!a || !backup) abort();
    fill(a,backup,n,h[1],(uint32_t)h[2]);
    size_t checksum=0;
    for(size_t i=0;i<n;++i) checksum+=(i+1)*a[i];
    if(checksum!=h[3]) abort();
    memset(out,255,sizeof(out));
#ifdef GOOSE
    goose_init(argc, argv);
#endif
    batch(n,a,out);
    uint64_t begin=stamp();
    for(size_t i=0;i<reps;++i) batch(n,a,out);
    uint64_t elapsed=stamp()-begin;
    if(memcmp(a,backup,n*8) || a[n] || out[4]!=SIZE_MAX) abort();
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
