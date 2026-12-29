#include "../flight.h"
#include "out.h"
#include <stdlib.h>

_Static_assert(_Generic((size_t)0, uint64_t: 1, default: 0), "need size_t = uint64_t");

void aggregate(const Flight *rows, size_t n, size_t *totals) {
    report((const uint64_t *)rows, 2 * n, totals, 96);
    if (blood_last_trap_code() != 0) abort();
}
