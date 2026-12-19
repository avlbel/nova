#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#ifdef GOOSE
#include "go.h"
static void batch(size_t n, size_t *a, size_t *out) {
    if (apply((sl_u64){a,n}, (sl_u64){out,n}) != (int64_t)n) abort();
}
#else
void batch(size_t n, size_t *a, size_t *out);
#endif

static uint64_t stamp(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return t.tv_sec * UINT64_C(1000000000) + t.tv_nsec;
}

int main(int argc, char **argv) {
    if (argc != 3 || sizeof(size_t) != 8) return 2;
    size_t n = strtoull(argv[1], NULL, 10), reps = strtoull(argv[2], NULL, 10);
    if (n > 32768 || !reps) return 2;
    size_t *a = calloc(n+1, 8), *backup = malloc(8*(n+1)), *out = malloc(8*(n+1));
    if (!a || !backup || !out || fread(a,8,n,stdin) != n || fgetc(stdin) != EOF) abort();
    memcpy(backup,a,n*8);
    memset(out,255,(n+1)*8);
#ifdef GOOSE
    goose_init(argc, argv);
#endif
    batch(n,a,out);
    uint64_t begin = stamp();
    for (size_t j=0; j<reps; j++) batch(n,a,out);
    uint64_t elapsed = stamp()-begin;
    if (memcmp(a,backup,n*8) || a[n] || out[n] != SIZE_MAX) abort();
    FILE *f = fopen("/proc/self/status","r");
    char line[256];
    size_t peak = 0;
    if (!f) abort();
    while (fgets(line,sizeof line,f)) if (sscanf(line,"VmHWM: %zu",&peak)==1) break;
    fclose(f);
#ifdef GOOSE
    goose_exit();
#endif
    if (!peak || fwrite(out,8,n,stdout) != n) abort();
    fprintf(stderr,"%llu %zu\n",(unsigned long long)elapsed,peak);
    free(a);
    free(backup);
    free(out);
}
