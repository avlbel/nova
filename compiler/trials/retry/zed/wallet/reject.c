/* Replace the Zed export for independent rejection and tail-padding controls. */
#include "wallet.h"
#include <assert.h>

void trial(size_t, size_t, const size_t *, size_t *);
uint64_t out_data(uint64_t *, uint64_t, uint64_t, uint64_t, uint64_t, uint64_t);

static char mode;
struct wallet_run_trial_result wallet_run_trial(uint64_t *dst, uint64_t initialcash,
                                                uint64_t count, PARAMETERS) {
    uint64_t words[] = {WORDS};
    assert(initialcash == 100);
    for (size_t i = 0; i < 128; ++i) assert(words[i] == (i < 2 * count ? i+1 : 0));
    assert(dst[0] == 0);
    assert(out_data(dst, 4, 0, 0, 0, 0) == 0);
    assert(out_data(dst, 0, 0, 640001, 0, 0) == 0);
    for (uint64_t n = 0; n < 24; n += 4) {
        assert(out_data(dst, n, n, n+1, n+2, n+3) == (n == 20 ? 3 : 4));
        assert(out_data(dst, n, 9, 9, 9, 9) == 0);
    }
    assert(dst[0] == 23);
    if (mode == 'c') dst[0] = 22;
    return (struct wallet_run_trial_result){
        .tag = (mode == 't' ? wallet_run_trial_result_invalidArgument : wallet_run_trial_result_ok),
        .value = mode == 's' ? 22 : 23,
    };
}

int main(int argc, char **argv) {
    mode = argc > 1 ? argv[1][0] : 'a';
    size_t buf[25] = {0}, ops[128];
    buf[24] = buf[0] = SIZE_MAX;
    for (size_t i = 0; i < 128; ++i) ops[i] = i+1;
    for (size_t count = 0; count <= 64; ++count) {
        trial(100, count, count ? ops : NULL, buf+1);
        assert(buf[0] == SIZE_MAX && buf[24] == SIZE_MAX);
        for (size_t i = 0; i < 23; ++i) assert(buf[i+1] == i);
    }
    if (mode == 'l') trial(100, 65, ops, buf+1);
    return 0;
}
