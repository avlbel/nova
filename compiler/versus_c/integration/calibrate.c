#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
#define restrict __restrict
extern "C"
#endif
void batch(size_t n, size_t *restrict xs, size_t *restrict dst) {
    size_t total=0, alerts=0;
#ifdef TWO_PASSES
    uint16_t values[1000000];
    for(size_t i=0;i<n;++i) values[i]=(uint16_t)(3*(xs[i]%1009)+7);
#endif
    for(size_t i=0;i<n;++i) {
#ifdef TWO_PASSES
        size_t k=values[i];
#else
        size_t k=3*(xs[i]%1009)+7;
#endif
        total+=k;
        alerts+=k>1700;
    }
    dst[0]=total+alerts;
}
