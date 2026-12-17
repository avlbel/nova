#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C"
#endif
int64_t run(int32_t *p, size_t n) {
    int64_t total = 0;
    for (size_t i = 0; i < n; ++i) {
#ifdef MASKED
        total += p[i] >= 0 ? (uint32_t)p[i] + 7u : 0;
#else
        if (p[i] >= 0)
            total += (int64_t)p[i] + 7;
#endif
    }
    return total > INT32_MAX ? -1 : total;
}
