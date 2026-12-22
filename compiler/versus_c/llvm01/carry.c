/* Same signed digits as the Nova variants. Valid for the D119 driver limit. */
#include "direct.h"

#ifdef THIRD
typedef struct { int32_t h, l, m; } Sum;
#else
typedef struct { int32_t h, l; } Sum;
#endif

static inline void add(Sum *s, int32_t x) {
    s->h += x / RADIX;
#ifdef THIRD
    s->m += x / 1024 % 1024;
    s->l += x % 1024;
#else
    s->l += x % RADIX;
#endif
}

static inline void normalize(Sum *s) {
#ifdef THIRD
    s->h += s->m / 1024;
    s->l += s->m % 1024 * 1024;
#endif
    s->h += s->l / RADIX;
    s->l %= RADIX;
}

S_Stats fn_work(Array_0_Item *a) {
    const S_Item *p = a->data;
    Sum t = {0}, v = {0};
    size_t count = 0;
    for (size_t i = 0; i + 1 < a->len; ++i) {
        S_Item row = p[i];
        if (row.f_id > p[i+1].f_id) {
            ++count;
            add(&t, row.f_id);
            add(&v, row.f_stock);
#ifndef THIRD
            if (count % 1024 == 0) {
                normalize(&t);
                normalize(&v);
            }
#endif
        }
    }
    normalize(&t);
    normalize(&v);
    return (S_Stats){count, t.h, t.l, v.h, v.l};
}
