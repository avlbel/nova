#define _POSIX_C_SOURCE 200809L
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <time.h>
#include <sys/resource.h>

extern size_t ref(size_t, size_t, bool);
#ifdef GOOSE
#include "go.h"
#define fn_apply apply
#else
extern size_t fn_apply(size_t, size_t, bool);
#endif
enum { N = 74898, LOOPS = 8 };
typedef struct { uint16_t p; uint8_t n, live; } Input;
static Input xs[N];

static uint64_t now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return (uint64_t)t.tv_sec * 1000000000 + t.tv_nsec;
}

/* Goose exports its flag as uint8_t, not _Bool. Load a typed function
   pointer once, outside the clock. Do not rely on incompatible casts. */
#define SAMPLE(tag, func)                                                     \
static __typeof__(&func) volatile ptr_##tag = &func;                          \
__attribute__((noinline)) static uint64_t sample_##tag(size_t expected) {     \
    __typeof__(&func) f = ptr_##tag;                                          \
    size_t sum = 0;                                                           \
    uint64_t t = now();                                                       \
    for (int j=0; j<LOOPS; ++j) for (int i=0; i<N; ++i) {                     \
        Input x=xs[i];                                                        \
        sum += f(x.p, x.n, x.live);                                           \
    }                                                                         \
    uint64_t dt = now()-t;                                                    \
    if (sum != expected * LOOPS) abort();                                     \
    return dt;                                                                \
}
SAMPLE(c, ref)
SAMPLE(other, fn_apply)

int main(int argc, char **argv) {
#ifdef GOOSE
    goose_init(argc, argv);
#endif
    size_t count = 0, expected = 0;
    for (size_t n=0, size=1; n<=5; ++n, size*=8)
        for (size_t p=0; p<size; ++p) for (int f=0; f<2; ++f) {
            xs[count++] = (Input){p,n,f};
            size_t y = ref(p,n,f), z = fn_apply(p,n,f);
            if (z!=y || y>254) abort();
            if (argc==1) putchar((int)z);
            expected += y;
        }
    if (count != N) abort();
    if (argc>1) {
        uint32_t seed = (uint32_t)strtoul(argv[1],0,10);
        for (int i=N-1; i>0; --i) {
            seed = seed*1664525u+1013904223u;
            int j = (int)(((uint64_t)seed * (i+1)) >> 32);
            Input x = xs[i]; xs[i]=xs[j]; xs[j]=x;
        }
        for (int i=-6; i<48; ++i) {
            bool rev = i%2!=0;
            uint64_t a=rev?sample_other(expected):sample_c(expected);
            uint64_t b=rev?sample_c(expected):sample_other(expected);
            if (i>=0) printf("%d %lu %lu\n",rev,rev?b:a,rev?a:b);
        }
        struct rusage ru;
        if (getrusage(RUSAGE_SELF,&ru)) abort();
        printf("%zu %ld\n",expected,ru.ru_maxrss);
    }
#ifdef GOOSE
    goose_exit();
#endif
    return ferror(stdout) || fflush(stdout);
}
