#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>

#ifdef NOVA
#include "generated.h"
#else
static size_t fee(size_t x) {
    if (x % 113 == 17) return x % 31 + 9;
    return x % 31 + 1;
}
#endif

#ifdef __cplusplus
extern "C"
#endif
size_t run(size_t n, void *data) {
#ifdef NOVA
    Array_0_usize events = {.data=data, .len=n};
    return fn_summary(&events);
#else
    const size_t *events = (const size_t *)data;
    size_t total = 0;
    for (size_t i = 0; i < n; ++i) {
        size_t x = events[i];
        size_t v = fee(x);
        size_t y = v + v;
#ifdef CHECKED
        if (total > SIZE_MAX - y) abort();
#endif
        total += y;
    }
    return total;
#endif
}
