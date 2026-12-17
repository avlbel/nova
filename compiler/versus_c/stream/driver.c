#define _POSIX_C_SOURCE 200809L
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

typedef struct { size_t f_hour, f_miles; } Flight;
size_t run(size_t size, void *data);
static uint64_t now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return t.tv_sec * UINT64_C(1000000000) + t.tv_nsec;
}
int main(int argc, char **argv) {
    if (argc != 4 || sizeof(size_t)!=8) return 1;
    size_t n=strtoull(argv[1],NULL,10), width=strtoull(argv[2],NULL,10);
    size_t expected=strtoull(argv[3],NULL,10);
    if(n>1000000 || width>2) abort();
    void *data=calloc(n*width+1,sizeof(size_t));
    if (!data) abort();
    uint32_t state=61;
    for (size_t i=0;width && i<n;i++) {
        state=state*1664525u+1013904223u;
        if(width==1) ((size_t *)data)[i]=state;
        else {
            ((Flight *)data)[i]=(Flight){(state>>16)%24,state%2501};
        }
    }
    if (run(n,data)!=expected) abort();
    const size_t reps=7;
    uint64_t start=now();
    for (size_t i=0;i<reps;i++) if (run(n,data)!=expected) abort();
    uint64_t elapsed=now()-start;
    FILE *f=fopen("/proc/self/status","r");
    if (!f) abort();
    size_t peak=0;
    char line[256];
    while(fgets(line,sizeof line,f)) if(sscanf(line,"VmHWM: %zu",&peak)==1) break;
    fclose(f);
    if (!peak) abort();
    printf("%" PRIu64 " %zu\n",elapsed/reps,peak);
    free(data);
}
