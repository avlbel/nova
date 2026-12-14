#include <stddef.h>

size_t peak(size_t n, size_t seed) {
    size_t width = seed % 64 + 1;
    size_t ring[64], total = 0, best = 0;
    for (size_t i = 0; i < n; ++i) {
        size_t x = (i * 73 + seed) % 997;
        size_t slot = i % width;
        if (i >= width) total -= ring[slot];
        ring[slot] = x;
        total += x;
        if (i + 1 >= width && total > best) best = total;
    }
    return best;
}
