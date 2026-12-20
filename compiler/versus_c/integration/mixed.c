#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
#define restrict __restrict
extern "C"
#endif
void batch(size_t len, size_t *restrict xs, size_t *restrict dst) {
    size_t steps=xs[0], seed=xs[1], width=xs[2], n=len-197;
    uint32_t parents[4096];
    parents[0]=0;
    for (size_t i=1;i<width;++i) parents[i]=(uint32_t)((i+1)/2);
    size_t hash=0;
    for (size_t i=0;i<steps;++i) {
        seed=(seed*48271+1)%2147483647;
        size_t a=seed%width;
        if (a && (seed>>16)%4==0) parents[a]=(uint32_t)(1+seed/width%a);
        for (size_t id=a+1;id;id=parents[id-1])
            hash=(hash*65537+id)%1000000007;
    }
    const size_t *weights=xs+3, *events=xs+197;
    size_t sum=0;
#ifdef TWO_PASSES
    uint8_t ids[32768];
    for (size_t i=0;i<n;++i) ids[i]=(uint8_t)(events[i]%65*3+1);
    for (size_t i=0;i<n;++i) sum+=weights[ids[i]];
#else
    for (size_t i=0;i<n;++i) sum+=weights[events[i]%65*3+1];
#endif
    dst[0]=hash;
    dst[1]=sum;
}
