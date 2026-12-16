#include <stddef.h>
#include <stdint.h>
#ifdef GOOSE
#include "go.h"
size_t run(int op, void *input, size_t n, int32_t *dst) {
    if (op == 4)
        return keepnums((sl_i32){input, n}, (sl_i32){dst, n});
    return runtext(op, (sl_u8){input, n});
}
#else
#include "generated.h"
#ifdef PACK256
#include "pack.h"
#endif
#ifdef COMPACT512
#include <immintrin.h>
// Manual ceiling for the numeric experiment only. Store exactly the selected prefix.
static size_t compress_nonnegative(Array_0_i32 *xs, Array_0_i32 *dst) {
    if (dst->len < xs->len)
        return fn_keep(xs, dst);
    size_t i = 0, used = 0;
    for (; xs->len - i >= 16; i += 16) {
        __m512i v = _mm512_loadu_si512(xs->data + i);
        __mmask16 m = _mm512_cmpge_epi32_mask(v, _mm512_setzero_si512());
        _mm512_mask_compressstoreu_epi32(dst->data + used, m, v);
        used += __builtin_popcount(m);
    }
    for (; i < xs->len; ++i)
        if (xs->data[i] >= 0)
            dst->data[used++] = xs->data[i];
    return used;
}
#endif
size_t run(int op, void *input, size_t n, int32_t *dst) {
    NString s = {input, n};
    if (op == 0)
        return fn_strings(s);
    if (op == 1)
        return fn_logs(s);
    if (op == 2)
        return fn_matches(s);
    if (op == 3)
        return fn_scalars(s);
    Array_0_i32 a = {.len = n, .data = input}, b = {.len = n, .data = dst};
#ifdef COMPACT512
    return compress_nonnegative(&a, &b);
#elif defined(PACK256)
    return pack_nonnegative(&a, &b);
#else
    return fn_keep(&a, &b);
#endif
}
#endif
