#include <stddef.h>
#include "go.h"

_Static_assert(sizeof(size_t) == sizeof(uint64_t), "expected 64-bit size_t");

size_t trial(size_t n, size_t seed, size_t width) {
    return queue(n, seed, width);
}
