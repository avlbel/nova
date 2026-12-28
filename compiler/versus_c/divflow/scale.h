/* Positive size_t divisor, x86-64 on compilers supporting unsigned 128 bits.
   This private experiment has a plain-C fallback. No signed operations. */
#if SIZE_MAX == UINT64_MAX && defined(__SIZEOF_INT128__) && defined(__GNUC__)
#define FLOW_WIDE 1
typedef struct {
    uint64_t factor, bias;
    unsigned shift;
} FlowScale;

static inline FlowScale flow_prepare(uint64_t d) {
    unsigned l = 63u - (unsigned)__builtin_clzll(d);
    uint64_t s = UINT64_C(1) << l;
    __uint128_t numerator = ((__uint128_t)s << 64) - 1;
    uint64_t a = (uint64_t)(numerator / d);
    uint64_t r = (uint64_t)(numerator % d);
    /* r < s iff e = r+1 <= s. The +1 case always fits. */
    return (FlowScale){a + (r >= s), r < s ? a : 0, l};
}

static inline uint64_t flow_q(uint64_t x, FlowScale p) {
    uint64_t hi = (uint64_t)(((__uint128_t)x*p.factor + p.bias) >> 64);
    return hi >> p.shift;
}

static inline uint64_t flow_mod(uint64_t x, uint64_t d, FlowScale p) {
    return x - flow_q(x, p)*d;
}
#endif
