#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
#define restrict __restrict
extern "C"
#endif
void batch(size_t n, size_t *restrict xs, size_t *restrict dst) {
    size_t high=0,count=0,hash=0;
#ifdef TWO_PASSES
    uint8_t keys[1000000];
    for(size_t i=0;i<n;i++) keys[i]=(uint8_t)(xs[i]%251);
#endif
    for(size_t i=0;i<n;i++) {
#ifdef TWO_PASSES
        size_t k=keys[i];
#else
        size_t k=xs[i]%251;
#endif
        if(k>high) high=k;
        count+=k>=100;
#ifdef SIMPLE
        hash+=k;
#else
        hash=(hash*31+k)%1000003;
#endif
    }
    dst[0]=high+count+hash;
}
