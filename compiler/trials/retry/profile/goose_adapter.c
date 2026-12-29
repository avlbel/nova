#include <stddef.h>
#include <stdlib.h>
#include "go.h"

_Static_assert(_Generic((size_t)0, uint64_t: 1, default: 0), "need size_t = uint64_t");

void profile(const size_t *data, size_t n, size_t *out) {
    if (n > INT64_MAX) abort();
    /* Срез data в Goose только для чтения. В go.h нет const у поля data. */
    sl_u64 src = {(gs_u64 *)data, (int64_t)n};
    profile_slice(src, (sl_u64){out, 16});
}
