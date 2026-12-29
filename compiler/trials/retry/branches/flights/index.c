#include "flight.h"

void aggregate(const Flight *rows, size_t n, size_t *totals) {
    for (size_t i = 0; i < n; ++i) {
        size_t h = (rows[i].hour + 5) % 24;
        size_t miles = rows[i].miles;
        size_t group = (miles >= 500) + (miles >= 1000);
        ++totals[h + 24 * (1 + group)];
        if (miles >= 1000) totals[h] += miles;
    }
}
