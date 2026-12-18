#include <stdint.h>
#include <stddef.h>

#if defined(NOVA)
#include "generated.h"
#elif defined(GOOSE)
#include "go.h"
#else
typedef struct { size_t key, value; } Cell;
#endif

#ifdef __cplusplus
extern "C"
#endif
size_t run(size_t n, void *data) {
#ifdef GOOSE
#if defined(SIGN) || defined(RANGE)
    return count_rows((sl_i32){data,n});
#elif defined(CELLS)
    return count_rows((sl_Cell_g){data,n});
#elif defined(FLIGHTS)
    uint64_t totals[24]={0};
    report((sl_Flight_g){data,n}, (sl_u64){totals,24});
    size_t result=0;
    for(size_t i=0;i<24;i++) result+=(i+1)*totals[i];
    return result;
#elif defined(SCAN) || defined(SCRATCH)
    return compute(n);
#else
    return report((sl_u64){data,n});
#endif
#elif defined(NOVA)
#if defined(SIGN) || defined(RANGE)
    Array_0_i32 xs={.data=data,.len=n};
#elif defined(WIDE)
    Array_0_usize xs={.data=data,.len=n};
#else
    Array_0_Cell xs={.data=data,.len=n};
#endif
    return fn_count(&xs);
#else
    size_t result=0;
    for(size_t i=0;i<n;i++) {
#if defined(SIGN)
        result+=((int32_t *)data)[i]>0;
#elif defined(RANGE)
        int32_t x=((int32_t *)data)[i];
        result+=x>=0 && x<7;
#elif defined(WIDE)
        size_t x=((size_t *)data)[i];
        result+=x>=4 && x<11;
#else
        Cell x=((Cell *)data)[i];
        result+=x.key>=4 && x.value>=8;
#endif
    }
    return result;
#endif
}
