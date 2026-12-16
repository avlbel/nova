#if defined(__AVX2__) && (defined(__GNUC__) || defined(__clang__))
#define NOVA_SCAN_AVX2 1
#include <immintrin.h>

typedef struct {
    size_t end;
    uint32_t bits;
} NMatches;

/* A mask is private to one loop and one immutable input. */
static inline size_t scan_four(NString s, size_t i, NMatches *cache,
                               int a, int b, int c, int d) {
#ifndef NOVA_SCAN_RELOAD
    if (i < cache->end && cache->end - i <= 32) {
        uint32_t hits = cache->bits >> (32 - (cache->end - i));
        if (hits) return i + __builtin_ctz(hits);
        i = cache->end;
    }
#endif
    while (i < s.len && s.len - i >= 32) {
        __m256i x = _mm256_loadu_si256((const __m256i *)(s.data + i));
        __m256i ab = _mm256_cmpeq_epi8(x, _mm256_set1_epi8(a)) |
                     _mm256_cmpeq_epi8(x, _mm256_set1_epi8(b));
        __m256i cd = _mm256_cmpeq_epi8(x, _mm256_set1_epi8(c)) |
                     _mm256_cmpeq_epi8(x, _mm256_set1_epi8(d));
        uint32_t hits = (uint32_t)_mm256_movemask_epi8(ab | cd);
        if (hits) {
            *cache = (NMatches){i + 32, hits};
            return i + __builtin_ctz(hits);
        }
        i += 32;
    }
    while (i < s.len) {
        uint8_t x = s.data[i];
        if (x == a || x == b || x == c || x == d) break;
        ++i;
    }
    return i;
}

static inline size_t scan_one(NString s, size_t i, uint8_t c) {
    if (i >= s.len) return i;
#ifndef NOVA_SCAN_NO_PREFIX
    if (s.len - i >= 8) {
        #pragma GCC unroll 8
        for (size_t j = 0; j < 8; ++j) {
            if (s.data[i] == c) return i;
            ++i;
        }
    }
#endif
    while (s.len - i >= 32) {
        __m256i x = _mm256_loadu_si256((const __m256i *)(s.data + i));
        __m256i eq = _mm256_cmpeq_epi8(x, _mm256_set1_epi8(c));
        uint32_t hits = (uint32_t)_mm256_movemask_epi8(eq);
        if (hits) return i + __builtin_ctz(hits);
        i += 32;
    }
    while (i < s.len && s.data[i] != c) ++i;
    return i;
}
#endif
