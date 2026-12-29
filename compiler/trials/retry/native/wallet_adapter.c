#include "out.h"
#include <stdlib.h>

void trial(size_t initial, size_t count, const size_t *ops, size_t *out) {
    run_trial(initial, ops, 2 * count, out, 23);
    if (blood_last_trap_code() != 0) abort();
}
