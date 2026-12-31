#include "out.h"
#include <stdlib.h>

size_t process(uint64_t *state, const uint8_t *input, size_t n, uint8_t *output) {
    uint64_t count = blood_stream(state, 8, input, n, output, 8192);
    if (blood_last_trap_code() != 0) abort();
    return count;
}
