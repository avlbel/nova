#include <stdint.h>
#include <stddef.h>
#ifdef GOOSE
#include "go.h"
uint64_t run(int both, uint64_t *xs, size_t n) {
    return report(both, (sl_u64){xs,n});
}
#else
#include "generated.h"
uint64_t run(int both, uint64_t *xs, size_t n) {
    Array_0_usize input = {.len=n, .data=(size_t *)xs};
    return both ? fn_both(&input) : fn_prefixes(&input);
}
#endif
