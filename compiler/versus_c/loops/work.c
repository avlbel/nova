#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#ifdef __cplusplus
#include <algorithm>
extern "C"
#endif
    size_t run(int op, void *input, size_t n, int32_t *dst) {
    const int32_t *x = (const int32_t *)input;
    const uint8_t *s = (const uint8_t *)input;
    size_t r = 0;
#ifdef __cplusplus
    switch (op) {
    case 0:
        return std::find(x, x + n, 17) - x;
    case 1:
        return std::count_if(x, x + n, [](int32_t v) { return v >= 0; });
    case 2:
        return std::copy_if(x, x + n, dst, [](int32_t v) { return v >= 0; }) - dst;
    case 3:
        std::transform(x, x + n, dst, [](int32_t v) {
            if (v > INT32_MAX - 7)
                abort();
            return v + 7;
        });
        return n;
    case 4:
        return n ? std::max(0, *std::max_element(x, x + n)) : 0;
    case 5:
        return std::find(s, s + n, 10) - s;
    default:
        return std::count(s, s + n, 10);
    }
#else
    switch (op) {
    case 0:
        while (r < n && x[r] != 17)
            ++r;
        break;
    case 1:
        for (size_t i = 0; i < n; ++i)
            r += x[i] >= 0;
        break;
    case 2:
        for (size_t i = 0; i < n; ++i)
            if (x[i] >= 0)
                dst[r++] = x[i];
        break;
    case 3:
        for (; r < n; ++r) {
            if (x[r] > INT32_MAX - 7)
                abort();
            dst[r] = x[r] + 7;
        }
        break;
    case 4: {
        int32_t best = 0;
        for (size_t i = 0; i < n; ++i)
            if (x[i] > best)
                best = x[i];
        return best;
    }
    case 5: {
        const uint8_t *p = memchr(s, 10, n);
        return p ? (size_t)(p - s) : n;
    }
    default:
        for (size_t i = 0; i < n; ++i)
            r += s[i] == 10;
        break;
    }
    return r;
#endif
}
