/* Separate AVX2 experiment. Count matching starts, including overlaps. */
#include <immintrin.h>
#include <stdint.h>
#include <string.h>

static size_t count4(const uint8_t *p, size_t n, const uint8_t *key) {
    size_t i = 0, count = 0;
    /* 32 starts, with 3 extra bytes needed by the last load. */
    for (; n - i >= 35; i += 32) {
        __m256i hits = _mm256_set1_epi8(-1);
        for (size_t j = 0; j < 4; ++j) {
            __m256i data = _mm256_loadu_si256((const __m256i *)(p+i+j));
            hits &= _mm256_cmpeq_epi8(data, _mm256_set1_epi8(key[j]));
        }
        count += __builtin_popcount((unsigned)_mm256_movemask_epi8(hits));
    }
    for (; n - i >= 4; ++i) count += memcmp(p+i, key, 4) == 0;
    return count;
}

size_t run(int op, void *input, size_t n, int32_t *dst) {
    (void)op;
    (void)dst;
    return count4(input, n, (const uint8_t *)"ERR ");
}
