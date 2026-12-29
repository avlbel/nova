#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include "queue.h"

size_t trial(size_t n, size_t seed, size_t width) {
    if (n > 5000000 || seed >= 2147483647 || !width || width > 4096) abort();
    struct queue_run_trial_result r = queue_run_trial(n, seed, width);
    if (r.tag || r.value >= 1000000007) abort();
    return r.value;
}
