#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#ifndef NOVA_CAP
#define NOVA_CAP 4096
#endif
_Static_assert(NOVA_CAP > 0 && NOVA_CAP <= UINT32_MAX, "invalid capacity");
typedef struct { uint32_t owner, slot, generation; } NLink;
static uint32_t serial;
static void check(bool valid, const char *why, const char *site) {
    if (!valid) {
        fprintf(stderr, "%s: Nova trap: %s\n", site, why);
        abort();
    }
}
static inline uint32_t fresh(const char *site) {
    check(serial != UINT32_MAX, "identity exhausted", site);
    return ++serial;
}
static inline int32_t narrow(int64_t x, const char *site) {
    check(x >= INT32_MIN && x <= INT32_MAX, "overflow", site);
    return (int32_t)x;
}
static inline size_t index_of(size_t i, size_t n, const char *site) {
    check(i < n, "index out of range", site);
    return i;
}
