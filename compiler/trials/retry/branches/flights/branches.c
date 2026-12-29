#include "flight.h"

void aggregate(const Flight *rows, size_t n, size_t *totals) {
    for (size_t i = 0; i < n; ++i) {
        size_t h = (rows[i].hour + 5) % 24;
        size_t miles = rows[i].miles;
        if (miles < 500) {
            ++totals[h + 24];
        } else if (miles < 1000) {
            ++totals[h + 48];
        } else {
            ++totals[h + 72];
            totals[h] += miles;
        }
    }
}
