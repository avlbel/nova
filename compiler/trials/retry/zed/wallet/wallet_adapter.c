#include "wallet.h"
#include <stdlib.h>
#include <string.h>

_Static_assert(_Generic((size_t)0, uint64_t: 1, default: 0), "need size_t = uint64_t");

void trial(size_t initial, size_t count, const size_t *ops, size_t *out) {
    if (initial > 10000 || count > 64) abort();
    size_t tail[128];
    if (count < 64) {
        if (count) memcpy(tail, ops, 2 * count * sizeof(*ops));
        memset(tail + 2 * count, 0, (128 - 2 * count) * sizeof(*ops));
        ops = tail;
    }
    uint64_t fields[24];
    fields[0] = 0;
    struct wallet_run_trial_result reply = wallet_run_trial(fields, initial, count, ARGUMENTS);
    if (reply.tag || reply.value != 23 || fields[0] != 23) abort();
    memcpy(out, fields + 1, 23 * sizeof(*out));
}
