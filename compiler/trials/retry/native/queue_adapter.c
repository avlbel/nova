#include "out.h"
#include <stdlib.h>

size_t trial(size_t n, size_t seed, size_t width) {
    size_t hash = run_trial(n, seed, width);
    if (blood_last_trap_code() != 0) abort();
    return hash;
}
