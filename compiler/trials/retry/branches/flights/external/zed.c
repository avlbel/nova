#include "../flight.h"
#include "report.h"
#include <stdlib.h>

_Static_assert(_Generic((size_t)0, uint64_t: 1, default: 0), "need size_t = uint64_t");

void aggregate(const Flight *rows, size_t n, size_t *totals) {
    struct report_run_result r = report_run((uint64_t *)rows, totals, n);
    if (r.tag != report_run_result_ok || r.value != n) abort();
}
