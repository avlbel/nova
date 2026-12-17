#include <stdint.h>
#include <stddef.h>

typedef struct { uint64_t prefix, digit; } Product;
static Product describe(uint64_t x) {
    uint64_t rest=x, sum=0;
    for (unsigned i=0; i<6; ++i) {
        sum += rest%10*3;
        rest /= 10;
        sum += rest%10;
        rest /= 10;
    }
    Product p={ x/1000000000%1000, (10-sum%10)%10 };
    return p;
}
#ifdef __cplusplus
extern "C"
#endif
uint64_t run(int both, uint64_t *xs, size_t n) {
    uint64_t sum=0;
    if (both) {
        for (size_t i=0; i<n; ++i) {
            Product p=describe(xs[i]);
            sum += p.prefix + p.digit;
        }
    } else {
        for (size_t i=0; i<n; ++i) sum += describe(xs[i]).prefix;
    }
    return sum;
}
