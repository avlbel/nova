#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
int64_t run(int op, int32_t *p, size_t n) {
    int64_t r = 0;
    int bad = 0, found = 0;
    if (op <= 3) {
        uint32_t d = op == 0 ? 0 : op == 1 ? 7 : 21;
        for (size_t i = 0; i < n; ++i)
            r += p[i] >= 0 ? (uint32_t)p[i] + d : 0;
    } else if (op == 4 || op == 5) {
        for (size_t i = 0; i < n; ++i) {
            int32_t x = p[i];
            bad |= x > INT32_MAX - 7;
            r += x >= -7 && x < 193 ? (op == 4 ? (int64_t)x + 14 : 1) : 0;
        }
    } else if (op == 6) {
        for (size_t i = 0; i < n; ++i) {
            int32_t x = p[i];
            bad |= x > INT32_MAX - 7;
            int64_t term = x >= 0 && x < 193 ? (int64_t)x + 7 : 0;
            r = term > r ? term : r;
        }
    } else if (op == 7) {
        for (size_t i = 0; i < n; ++i) {
            int64_t y = (int64_t)p[i] + 7;
            r = y < r ? y : r;
        }
    } else if (op == 8) {
        for (size_t i = 0; i < n; ++i) {
            int32_t x = p[i];
            bad |= x > INT32_MAX - 7;
            found |= x == 10;
            r += !found && x >= -7;
        }
    } else {
        for (size_t i = 0; i < n; ++i) {
            int32_t x = p[i];
            r += x < 200 ? (int64_t)x + 7 : 0;
            if (r < INT32_MIN || r > INT32_MAX)
                return INT64_MIN;
        }
    }
    return bad || r > INT32_MAX ? INT64_MIN : r;
}
#ifdef __cplusplus
}
#endif
