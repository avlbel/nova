#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>
typedef struct { uint8_t *data; int64_t len; } sl_u8;
typedef struct { uint32_t *data; int64_t len; } sl_u32;
#ifdef __cplusplus
extern "C" {
#endif
uint64_t work(sl_u8,sl_u32,sl_u32,uint64_t);
void built(uint64_t);
void consumed(void);
#ifdef __cplusplus
}
#endif
static inline uint64_t digest(const uint8_t *p,size_t n,uint64_t hash) {
    uint64_t total=0;
    for(size_t i=0;i<n;i++) total+=p[i];
    return (hash*65537+total+n*257)%1000000007;
}
