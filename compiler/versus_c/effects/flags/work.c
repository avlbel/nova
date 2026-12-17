#include <stdint.h>
#include <stddef.h>

typedef struct { uint64_t low, active; } Status;
static Status describe(uint64_t x) {
    uint64_t rest=x, sum=0;
    for (unsigned i=0; i<64; ++i) {
        sum += rest % 2;
        rest /= 2;
    }
    Status p={ x%256, sum };
    return p;
}
#ifdef __cplusplus
extern "C"
#endif
uint64_t run(int both, uint64_t *xs, size_t n) {
    uint64_t sum=0;
    if (both) {
        for (size_t i=0; i<n; ++i) {
            Status p=describe(xs[i]);
            sum += p.low + p.active;
        }
    } else {
        for (size_t i=0; i<n; ++i) sum += describe(xs[i]).low;
    }
    return sum;
}
