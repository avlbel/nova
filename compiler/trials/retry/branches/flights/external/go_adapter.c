#include "go_report.h"

void aggregate(const Flight *rows, size_t n, size_t *totals) {
    go_report((Flight *)rows, n, totals);
}
