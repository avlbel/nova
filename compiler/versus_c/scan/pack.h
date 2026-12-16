#include <immintrin.h>
// Manual AVX2 control. One eight-byte permutation for each sign mask.
static size_t pack_nonnegative(Array_0_i32 *xs, Array_0_i32 *dst) {
    if (dst->len < xs->len)
        return fn_keep(xs, dst);
    static const uint8_t offsets[256][8] = {
#include "lanes.inc"
    };
    size_t i = 0, used = 0;
    for (; xs->len - i >= 8; i += 8) {
        __m256i v = _mm256_loadu_si256((const __m256i *)(xs->data + i));
        unsigned m = 255u ^ (unsigned)_mm256_movemask_ps(_mm256_castsi256_ps(v));
        if (m == 0)
            continue;
        if (m == 255) {
            _mm256_storeu_si256((__m256i *)(dst->data + used), v);
            used += 8;
            continue;
        }
        __m128i selected = _mm_loadl_epi64((const __m128i *)offsets[m]);
        __m256i compact = _mm256_permutevar8x32_epi32(v, _mm256_cvtepu8_epi32(selected));
        int count = __builtin_popcount(m);
        __m256i store = _mm256_cmpgt_epi32(_mm256_set1_epi32(count),
                                           _mm256_setr_epi32(0, 1, 2, 3, 4, 5, 6, 7));
        _mm256_maskstore_epi32(dst->data + used, store, compact);
        used += count;
    }
    for (; i < xs->len; ++i)
        if (xs->data[i] >= 0)
            dst->data[used++] = xs->data[i];
    return used;
}
