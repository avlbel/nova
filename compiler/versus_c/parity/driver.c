#define _POSIX_C_SOURCE 200809L
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#ifdef GOOSE
#include "go.h"
#endif

uint64_t run(uint64_t *,size_t,uint64_t *,size_t);
static uint64_t now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return t.tv_sec * 1000000000ull + t.tv_nsec;
}

int main(int argc, char **argv) {
    if (argc != 2 || sizeof(size_t)!=8) return 1;
    FILE *f=fopen(argv[1],"rb");
    uint64_t n, m, expected;
    if (!f || fread(&n,8,1,f)!=1 || n>1000000 || fread(&m,8,1,f)!=1 ||
        m>65536 || fread(&expected,8,1,f)!=1) abort();
    uint64_t *events=malloc(n*8), *weights=malloc(m*8);
    if (!events || !weights || fread(events,8,n,f)!=n || fread(weights,8,m,f)!=m) abort();
    fclose(f);
#ifdef GOOSE
    goose_init(argc,argv);
#endif
    if (run(events,n,weights,m)!=expected) abort();
    int reps=n<100000 ? 96 : 5;
    uint64_t start=now();
    for (int i=0; i<reps; ++i)
        if (run(events,n,weights,m)!=expected) abort();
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
    /* Read back both borrowed buffers outside time and the peak sample. */
    f=fopen(argv[1],"rb");
    if (!f || fseek(f,24,SEEK_SET)) abort();
    uint64_t block[1024];
    for(size_t start=0;start<n+m;start+=1024){
        size_t count=n+m-start<1024 ? n+m-start : 1024;
        if(fread(block,8,count,f)!=count) abort();
        for(size_t j=0;j<count;j++){
            size_t i=start+j;
            if(block[j]!=(i<n ? events[i] : weights[i-n])) abort();
        }
    }
    if(fgetc(f)!=EOF) abort();
    fclose(f);
    free(events);
    free(weights);
#ifdef GOOSE
    goose_exit();
#endif
    return 0;
}
