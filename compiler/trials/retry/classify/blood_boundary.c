#include "out.h"
#include <assert.h>
#include <string.h>
#include <stdint.h>

void profile_enter(void);
void profile_leave(void);

int main(void) {
    profile_enter();
    const uint64_t input[] = {'A', 'a', '\n','\n', '_', '7', 128, ' ', 'z'};
    const uint64_t expected[] = {9, 2, 5, 5, 0, 1, 3, 1, 2, 2, 1, 1, 2, 1, 1, 1};
    for (size_t n = 0; n < 18; ++n) {
        uint64_t out[19];
        memset(out, 0xff, sizeof out);
        blood_profile(input, 9, out + 1, n);
        int32_t code = blood_last_trap_code();
        assert(code == (n < 16 ? 4 : 0));
        assert(out[0] == UINT64_MAX);
        for (size_t i = 0; i < 18; ++i)
            assert(out[i + 1] == (i < n && i < 16 ? expected[i] : UINT64_MAX));
        blood_profile(NULL, 0, out, 16);
        assert(blood_last_trap_code() == 0);
        for (size_t i = 0; i < 16; ++i) assert(!out[i]);
    }
    profile_leave();
}
