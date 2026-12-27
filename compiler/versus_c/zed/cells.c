#include <stdint.h>
#include <stdlib.h>

// Foreign memory operations only. The driver caps n at 32768.
uint64_t get_cell(uint64_t *a, uint64_t i) {
    if (i >= 32768) abort();
    return a[i];
}

uint64_t put_cell(uint64_t *a, uint64_t i, uint64_t x) {
    if (i >= 32768) abort();
    a[i] = x;
    return 1;
}
