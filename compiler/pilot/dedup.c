#include <stddef.h>

size_t dedup(size_t n, size_t seed) {
    size_t last[257] = {0};
    size_t ttl = 100 + seed % 300, sum = 0;
    for (size_t i = 0; i < n; ++i) {
        size_t key = (i * 37 + i / 7 + seed) % 257;
        if (!last[key] || i + 1 - last[key] >= ttl) {
            last[key] = i + 1;
            sum += (i + 1) * (key + 1);
        }
    }
    return sum;
}
