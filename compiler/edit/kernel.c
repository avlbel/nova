#include <stddef.h>

size_t kernel(size_t *a, size_t *b, size_t n, size_t seed) {
    for (size_t i = 0; i < n; ++i) {
        a[i] = (i + seed) % 251;
        b[i] = (i + seed) % 127;
    }
    size_t sum = 0;
    for (size_t i = 0; i < n; ++i)
        sum += a[i] * b[n - i - 1];
    return sum;
}
