#include "../flight.h"
#include <stdint.h>
#include <stdlib.h>

// Zed 0.9 exports pointers. The caller guarantees n <= 1048576 and i < n.
uint64_t flight_hour(const uint64_t *rows, uint64_t i) {
    return ((const Flight *)rows)[i].hour;
}

uint64_t flight_miles(const uint64_t *rows, uint64_t i) {
    return ((const Flight *)rows)[i].miles;
}

uint64_t get_total(const uint64_t *out, uint64_t k) {
    if (k >= 96) abort();
    return out[k];
}

uint64_t put_total(uint64_t *out, uint64_t k, uint64_t x) {
    if (k >= 96) abort();
    out[k] = x;
    return 1;
}
