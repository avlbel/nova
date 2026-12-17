#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

// The driver bounds n <= 128 and inputs to [-128,127]. Even for eight
// rounds and 20 arrays the absolute sum is below 3,100,000.
static int32_t batch(const int32_t *xs, size_t n, int sign) {
    int32_t buf[K][128];
#ifdef SHARED
    for (int j = 0; j < K; ++j)
        for (size_t i = 0; i < n; ++i)
            buf[j][i] = xs[i] + (j + 1);
#else
    for (size_t i = 0; i < n; ++i)
        for (int j = 0; j < K; ++j)
            buf[j][i] = xs[i] + sign * (j + 1);
#endif
    int32_t sum = 0;
    for (size_t i = n; i > 0; --i)
        for (int j = 0; j < K; ++j)
            sum += buf[j][i - 1];
    return sum;
}
#ifdef __cplusplus
extern "C" {
#endif
int64_t run(int op, int32_t *p, size_t n) {
    (void)op;
    if (n > 128)
        abort();
#ifdef NESTED
    int32_t outer[128];
    memcpy(outer, p, n * sizeof(*p));
    p = outer;
#endif
    int32_t sum = 0;
    for (int t = 0; t < ROUNDS; ++t) {
#ifdef BRANCHES
        int sign = t % 2 ? -1 : 1;
#else
        int sign = 1;
#endif
        sum += batch(p, n, sign);
    }
    return sum;
}
#ifdef __cplusplus
}
#endif
