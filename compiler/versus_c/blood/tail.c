#include "out.h"
#include <assert.h>
#include <stdint.h>
#include <string.h>

typedef uint64_t (*kernel)(const uint64_t *, size_t, uint64_t *, size_t);

static uint64_t expected(uint64_t x, kernel f) {
    if (f == branch) return x % 31 + 1 + 8 * (x % 113 == 17);
    uint64_t amount = (x & 65535) * ((x >> 16) & 511);
    uint64_t rebate = (x >> 25) & 511;
    if (amount <= rebate) return 0;
    return (107 * (amount - rebate) + 50) / 100;
}

static void check(kernel f) {
    uint64_t data[35], original[35], dst[36];
    for (size_t i = 0; i < 35; ++i)
        data[i] = i % 2 ? UINT64_MAX - i : (i << 16) + i;
    memcpy(original, data, sizeof data);
    for (size_t n = 0; n <= 33; ++n) {
        for (size_t m = 0; m <= 34; ++m) {
            memset(dst, 255, sizeof dst);
            uint64_t got = f(data + 1, n, dst + 1, m);
            int32_t code = blood_last_trap_code();
            assert(got == (m < n ? 0 : n));
            assert(code == (m < n ? 4 : 0));
            assert(memcmp(data, original, sizeof data) == 0);
            assert(dst[0] == UINT64_MAX);
            for (size_t i = 0; i < 35; ++i)
                assert(dst[i + 1] == (i < n && i < m ? expected(data[i + 1], f) : UINT64_MAX));
        }
    }
}

int main(void) {
    assert(blood_thread_enter() == 0);
    check(invoice);
    check(branch);
    blood_thread_leave();
}
