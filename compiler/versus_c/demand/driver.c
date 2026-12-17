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
    size_t n, expected[2][32];
    if (!f || fread(&n,8,1,f)!=1 || n>8*1024*1024 ||
        fread(expected,8,64,f)!=64) abort();
    uint8_t *input = malloc(n+1);
    if (!input || fread(input,1,n,f)!=n) abort();
    fclose(f);
    int which = atoi(argv[2]);
    if (which != 0 && which != 1) abort();
#ifdef MANUAL
    if (which) abort();
    bool (*query)(NString, Array_0_usize *) = fn_projected;
#else
    bool (*query)(NString, Array_0_usize *) = which ? fn_daily : fn_query;
#endif
    uint64_t start = 0;
    for (int i=0; i<=4; ++i) {
        size_t out[32] = {0};
        Array_0_usize totals = {.len=32,.data=out};
        if (!query((NString){input,n},&totals) || memcmp(out,expected[which],sizeof out)) abort();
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
