#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#ifdef GOOSE
#include "go.h"
static void batch(size_t len, size_t *a, size_t *out, size_t stride) {
    if (apply((sl_u64){a,len}, (sl_u64){out,len/3+2*stride}) != (int64_t)len) abort();
}
#else
void batch(size_t len, size_t *a, size_t *out, size_t stride);
#endif
extern void prepare(size_t, size_t *, size_t *) __attribute__((weak));

enum { PAGE = 4096, PAD = PAGE/8, MAX_GAP = 8 };
static const size_t marker = UINT64_C(0x5ba72c9de16f0834);

static uint64_t stamp(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return t.tv_sec * UINT64_C(1000000000) + t.tv_nsec;
}

static size_t *buffer(size_t words) {
    void *p;
    if (posix_memalign(&p, PAGE, words*sizeof(size_t))) abort();
    size_t *a = p;
    for (size_t j=0; j<words; ++j) a[j] = marker;
    return a;
}

static void guard(const size_t *a, const size_t *end) {
    while (a < end) if (*a++ != marker) abort();
}

int main(int argc, char **argv) {
    if (argc != 3 || sizeof(size_t) != 8) return 2;
    size_t len = strtoull(argv[1], NULL, 10), reps = strtoull(argv[2], NULL, 10);
    if (len > 32768 || len%3 || !reps) return 2;
    // The launcher gives the same executable a different name per layout.
    const char *path = strrchr(argv[0], '/');
    const char *name = path ? path+1 : argv[0];
    unsigned offset = 0, gap = 0;
    char extra;
    if (strcmp(name,"app") && (sscanf(name,"app_%1u_%1u%c",&offset,&gap,&extra) != 2
                               || offset > MAX_GAP || gap > MAX_GAP)) return 2;
    size_t n = len/3, stride = n+gap, words = PAD+len+2*MAX_GAP+1;
    size_t *src = buffer(words), *dst = buffer(words), *backup = buffer(len+1);
    size_t *a = src+PAD+offset, *out = dst+PAD;
    if (getenv("NOVA_LAYOUT_PROBE")) {
        printf("%zu %zu %zu %zu\n", (size_t)((uintptr_t)a % PAGE),
               (size_t)((uintptr_t)out % PAGE), (size_t)((uintptr_t)(out+stride) % PAGE),
               (size_t)((uintptr_t)(out+2*stride) % PAGE));
    }
    if (fread(a,8,len,stdin) != len || fgetc(stdin) != EOF) abort();
    memcpy(backup,a,len*8);
#ifdef GOOSE
    goose_init(argc, argv);
#endif
    if (prepare) prepare(len,a,out);
    else for (size_t j=0; j<n; ++j) out[j] = a[2*n+j];
    batch(len,a,out,stride);
    uint64_t begin = stamp();
    for (size_t j=0; j<reps; ++j) batch(len,a,out,stride);
    uint64_t elapsed = stamp()-begin;
    if (memcmp(a,backup,len*8)) abort();
    guard(src,a);
    guard(a+len,src+words);
    guard(dst,out);
    guard(out+n,out+stride);
    guard(out+stride+n,out+2*stride);
    guard(out+2*stride+n,dst+words);

    FILE *f = fopen("/proc/self/status","r");
    char line[256];
    size_t peak = 0;
    if (!f) abort();
    while (fgets(line,sizeof line,f)) if (sscanf(line,"VmHWM: %zu",&peak)==1) break;
    fclose(f);
#ifdef GOOSE
    goose_exit();
#endif
    if (!peak) abort();
    for (size_t j=0; j<3; ++j)
        if (fwrite(out+j*stride,8,n,stdout) != n) abort();
    fprintf(stderr,"%llu %zu\n",(unsigned long long)elapsed,peak);
    free(src);
    free(dst);
    free(backup);
    return 0;
}
