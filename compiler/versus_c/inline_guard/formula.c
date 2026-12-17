#include <stdint.h>
#include <stddef.h>

// Straight-line test inputs only. The driver bounds the plain sum and
// the affine result. No materialization, dynamic checks or stack opens.
int64_t run(int op, int32_t *p, size_t n) {
    (void)op;
    int32_t sum = 0;
    for (size_t j=0; j<n; ++j)
        sum += p[j];
    return (int64_t)sum * K + (int64_t)n * (K * (K+1) / 2);
}
