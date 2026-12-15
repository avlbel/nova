#define _DEFAULT_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#ifdef GOOSE
#include "work.h"
#else
#include "abi.h"
#endif

static uint64_t mid, done, bytes;
static uint64_t now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC,&t)) abort();
    return t.tv_sec*1000000000ull+t.tv_nsec;
}
void built(uint64_t size) { mid=now(); bytes=size; }
void consumed(void) { done=now(); }

static size_t peak(void) {
    FILE *f=fopen("/proc/self/status","r");
    char line[256];
    size_t result=0;
    if(!f) abort();
    while(fgets(line,sizeof line,f))
        if(sscanf(line,"VmHWM: %zu",&result)==1) break;
    fclose(f);
    if(!result) abort();
    return result;
}
static void *load(size_t count,size_t size) {
    void *p=calloc(count+1,size);
    if(!p || fread(p,size,count,stdin)!=count) abort();
    return p;
}

int main(int argc, char **argv){
    if(argc!=3) return 1;
    unsigned reps=atoi(argv[1]);
    int scan=atoi(argv[2]);
    uint32_t h[3];
    if(fread(h,4,3,stdin)!=3 || h[0]>16777216 || h[1]>200000 || h[2]>2048) abort();
    sl_u8 data={load(h[0],1),h[0]};
    sl_u32 ends={load(h[1],4),h[1]}, queries={load(h[2],4),h[2]};
    uint32_t off=0;
    for(uint32_t i=0;i<h[1];i++) {
        if(ends.data[i]<off || ends.data[i]>h[0]) abort();
        off=ends.data[i];
    }
    if(off!=h[0]) abort();
    for(uint32_t i=0;i<h[2];i++) if(queries.data[i]>=h[1]) abort();
#ifdef GOOSE
    goose_init(argc,argv);
#endif
    uint64_t check=work(data,ends,queries,scan);
    uint64_t build=0,read=0,total=0;
    for(unsigned i=0;i<reps;i++) {
        uint64_t start=now();
        uint64_t result=work(data,ends,queries,scan);
        uint64_t stop=now();
        if(result!=check || mid<start || done<mid || stop<done) abort();
        build+=mid-start;
        read+=done-mid;
        total+=stop-start;
    }
    printf("%lu %lu %lu %lu %lu %zu\n",check,bytes,build,read,total,peak());
#ifdef GOOSE
    goose_exit();
#endif
    free(data.data); free(ends.data); free(queries.data);
}
