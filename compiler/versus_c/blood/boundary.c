#include "out.h"
#include <assert.h>
#include <stdint.h>
#include <string.h>

typedef uint64_t (*kernel)(const uint64_t *, size_t, uint64_t *, size_t);

static void check(kernel f, const uint64_t expected[3]) {
    uint64_t a[] = {65543, UINT64_MAX - 16, UINT64_MAX};
    uint64_t before[3];
    memcpy(before, a, sizeof a);
    for (size_t len = 0; len <= 4; ++len) {
        uint64_t dst[] = {45, 46, 47, 48, 49};
        uint64_t result = f(a, 3, dst, len);
        int32_t code = blood_last_trap_code();
        assert(result == (len < 3 ? 0 : 3));
        assert(code == (len < 3 ? 4 : 0));
        assert(memcmp(before, a, sizeof a) == 0);
        for (size_t i = 0; i < 5; ++i)
            assert(dst[i] == (i < len && i < 3 ? expected[i] : 45 + i));
        assert(f(NULL, 0, NULL, 0) == 0);
        assert(blood_last_trap_code() == 0);
    }
}

int main(void) {
    assert(blood_thread_enter() == 0);
    check(branch, (uint64_t[]){10, 31, 16});
    check(invoice, (uint64_t[]){7, 35823277, 35832025});
    blood_thread_leave();
}
