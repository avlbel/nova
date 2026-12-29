#include <stdint.h>

// The cursor requires exactly six successful calls at the expected offsets.
uint64_t out_data(uint64_t *dst, uint64_t idx, uint64_t a, uint64_t b, uint64_t c, uint64_t d) {
    if (!dst || idx > 20 || idx % 4 || idx != dst[0]) return 0;
    if (a > 640000 || b > 640000 || c > 640000 || d > 640000) return 0;
    dst[idx+1] = a;
    dst[idx+2] = b;
    dst[idx+3] = c;
    if (idx != 20) dst[idx+4] = d;
    uint64_t count = idx == 20 ? 3 : 4;
    dst[0] += count;
    return count;
}
