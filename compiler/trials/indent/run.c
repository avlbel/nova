#define _POSIX_C_SOURCE 200809L
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <time.h>
#include <sys/resource.h>

extern size_t fn_apply(size_t, size_t, bool);
extern size_t ref(size_t, size_t, bool);
enum { N = 74898, LOOPS = 2 };
typedef struct { uint16_t p; uint8_t n, live; } Input;
static Input xs[N];
static uint64_t now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return (uint64_t)t.tv_sec * 1000000000 + t.tv_nsec;
}
typedef size_t (*Fun)(size_t,size_t,bool);
static uint64_t sample(Fun f, size_t expected) {
    size_t sum = 0;
    uint64_t t = now();
    for (int j=0; j<LOOPS; ++j) for (int i=0; i<N; ++i) {
        Input x=xs[i];
        sum += f(x.p, x.n, x.live);
    }
    uint64_t dt = now()-t;
    if (sum != expected * LOOPS) abort();
    return dt;
}
int main(int argc, char **argv) {
    size_t count = 0, expected = 0;
    for (size_t n=0, size=1; n<=5; ++n, size*=8)
        for (size_t p=0; p<size; ++p) for (int f=0; f<2; ++f) {
            xs[count++] = (Input){p,n,f};
            size_t y = ref(p,n,f), z = fn_apply(p,n,f);
            if (argc==1) {
                putchar((int)y);
                putchar(z>254 ? 255 : (int)z);
            } else if (z!=y) abort();
            expected += y;
        }
    if (count != N) abort();
    if (argc==1) return 0;
    uint32_t seed = (uint32_t)strtoul(argv[1],0,10);
    for (int i=N-1; i>0; --i) {
        seed = seed*1664525u+1013904223u;
        int j = (int)(((uint64_t)seed * (i+1)) >> 32);
        Input x = xs[i]; xs[i]=xs[j]; xs[j]=x;
    }
    for (int i=-6; i<48; ++i) {
        bool rev = i%2!=0;
        uint64_t a=sample(rev?fn_apply:ref,expected);
        uint64_t b=sample(rev?ref:fn_apply,expected);
        if (i>=0) printf("%d %lu %lu\n",rev,rev?b:a,rev?a:b);
    }
    struct rusage ru;
    if (getrusage(RUSAGE_SELF,&ru)) abort();
    printf("%zu %ld\n",expected,ru.ru_maxrss);
}
