#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
#define restrict __restrict
extern "C"
#endif
void batch(size_t n, int32_t *restrict xs, size_t *restrict dst) {
    size_t low=0;
#ifdef CORRECTION
    for(size_t i=0;i<n;i++) low+=xs[i]<0;
    dst[0]=2*low-(n>0 && xs[0]<0)-(n>1 && xs[1]<0);
#else
    size_t later=0;
    for(size_t i=0;i<n;i++) {
        low+=xs[i]<0;
        later+=(i>1 && xs[i]<0);
    }
    dst[0]=low+later;
#endif
}
