#include "generated.h"
#include <time.h>

static uint64_t now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return t.tv_sec * 1000000000ull + t.tv_nsec;
}

int main(int argc, char **argv) {
    if (argc != 3 || sizeof(size_t) != 8) return 1;
    FILE *f = fopen(argv[1],"rb");
    size_t n, count, expected[24];
    if (!f || fread(&n,8,1,f)!=1 || n>8*1024*1024 ||
        fread(&count,8,1,f)!=1 || count>40000 ||
        fread(expected,8,24,f)!=24) abort();
    uint8_t *input = malloc(n+1);
    if (!input || fread(input,1,n,f)!=n) abort();
    fclose(f);
    bool (*query)(NString, Array_0_usize *) = atoi(argv[2]) ? fn_projected : fn_query;
    uint64_t start = 0;
    for (int i=0; i<=4; ++i) {
        size_t out[24] = {0};
        Array_0_usize totals = {.len=24,.data=out};
        if (!query((NString){input,n},&totals) || memcmp(out,expected,sizeof out)) abort();
        if (!i) start = now();
    }
    uint64_t elapsed = now()-start;
    char line[256];
    size_t kb = 0;
    f = fopen("/proc/self/status","r");
    if (!f) abort();
    while (fgets(line,sizeof line,f))
        if (sscanf(line,"VmHWM: %zu",&kb)==1) break;
    fclose(f);
    printf("%lu %zu\n",elapsed,kb);
    free(input);
}
