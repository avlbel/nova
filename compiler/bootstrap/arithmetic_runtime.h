/* Append to emit_runtime.h for the separate checked-expression experiment. */
#include <stdio.h>
#include <stdlib.h>

static _Noreturn void nv_stop(const char *site, const char *why) {
    fprintf(stderr, "%s: Nova trap: %s\n", site, why);
    abort();
}

static inline int32_t nv_signed(int32_t x, char op, int32_t y, const char *site) {
    int64_t z;
    switch (op) {
        case '+': z = (int64_t)x + y; break;
        case '-': z = (int64_t)x - y; break;
        case '*': z = (int64_t)x * y; break;
        case '/':
        case '%':
            if (!y) nv_stop(site, "zero divisor");
            if (x == INT32_MIN && y == -1) nv_stop(site, "overflow");
            return op == '/' ? x / y : x % y;
        default: abort();
    }
    if (z < INT32_MIN || z > INT32_MAX) nv_stop(site, "overflow");
    return (int32_t)z;
}

static inline size_t nv_unsigned(size_t x, char op, size_t y, const char *site) {
    switch (op) {
        case '+': if (x <= SIZE_MAX - y) return x + y; break;
        case '-': if (x >= y) return x - y; break;
        case '*': if (!y || x <= SIZE_MAX / y) return x * y; break;
        case '/':
        case '%':
            if (!y) nv_stop(site, "zero divisor");
            return op == '/' ? x / y : x % y;
        default: abort();
    }
    nv_stop(site, "overflow");
}

