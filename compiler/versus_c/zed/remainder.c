#include "remainder.h"
#include <inttypes.h>
#include <stdio.h>

int main(void) {
    const uint64_t x = UINT64_MAX - 16;
    const struct remainder_fn_work_result r = remainder_fn_work(x);
    printf("x=%" PRIu64 " tag=%" PRIu32 " got=%" PRIu64 " expected=%" PRIu64 "\n",
           x, r.tag, r.value, x % 31);
    return r.tag != remainder_fn_work_result_ok || r.value != x % 31;
}
