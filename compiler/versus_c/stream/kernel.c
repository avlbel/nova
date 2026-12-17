// One-pass native controls. The generated inputs keep all arithmetic in range.
#include <stddef.h>
#ifdef NOVA
#include "generated.h"
#endif
#ifdef __cplusplus
extern "C"
#endif
size_t run(size_t n, void *data) {
#if defined(FLIGHTS)
    size_t totals[24]={0};
#ifdef NOVA
    Array_0_Flight rows={.data=(S_Flight *)data,.len=n};
    Array_0_usize buckets={.data=totals,.len=24};
    fn_report(&rows,&buckets);
#else
    typedef struct { size_t f_hour, f_miles; } Flight;
    Flight *rows=(Flight *)data;
    for(size_t i=0;i<n;i++)
        if(rows[i].f_miles>=1000) totals[rows[i].f_hour]+=rows[i].f_miles;
#endif
    size_t answer=0;
    for(size_t i=0;i<24;i++) answer+=(i+1)*totals[i];
    return answer;
#elif defined(SUMMARY) || defined(SIMPLE)
#ifdef NOVA
    Array_0_usize events={.data=data,.len=n};
    return fn_summary(&events);
#else
    size_t high=0,count=0,hash=0;
    for(size_t i=0;i<n;i++) {
        size_t k=((size_t *)data)[i]%251;
        if (k>high) high=k;
        count+=k>=100;
#ifdef SIMPLE
        hash+=k;
#else
        hash=(hash*31+k)%1000003;
#endif
    }
    return high+count+hash;
#endif
#elif defined(SCAN)
#ifdef NOVA
    return fn_scan(n,61);
#else
    size_t sum=0;
    for(size_t i=0;i<n;i++) sum+=(i+61)%251;
    return sum;
#endif
#elif defined(SCRATCH)
#ifdef NOVA
    return fn_scratch(n,61);
#else
    size_t sum=0;
    for(size_t i=0;i<n;i++)
        for(size_t j=0;j<256;j++) sum+=(i+j+61)%251;
    return sum;
#endif
#endif
}
