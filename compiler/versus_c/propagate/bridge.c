#include <stdint.h>
#include <stddef.h>
#ifdef GOOSE
#include "go.h"
#else
#include "generated.h"
#endif

uint64_t run(uint64_t *events, size_t n, uint64_t *weights, size_t m) {
#ifdef GOOSE
    return report((sl_u64){events,n}, (sl_u64){weights,m});
#else
    Array_0_usize xs={.len=n,.data=events}, table={.len=m,.data=weights};
    return fn_report(&xs,&table);
#endif
}
