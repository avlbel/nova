#include <stddef.h>
#include <stdlib.h>
#include "go.h"

_Static_assert(_Generic((size_t)0, uint64_t: 1, default: 0), "need size_t = uint64_t");

void trial(size_t initial, size_t count, const size_t *ops, size_t *out) {
    if (count > INT64_MAX / 2) abort();
    /* The generated slice type omits const. Goose only reads ops. */
    sl_u64 events = {(gs_u64 *)ops, (int64_t)(count * 2)};
    wallet(initial, events, (sl_u64){out, 23});
}
