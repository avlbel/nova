#include "direct.h"

#ifdef PAIR
static void add(int32_t *high, int32_t *low, int32_t x) {
    *high += x / RADIX;
    *low += x % RADIX;
    *high += *low / RADIX;
    *low %= RADIX;
}

S_Stats fn_work(Array_0_Item *a) {
    const S_Item *p = a->data;
    S_Stats s = {0};
    for (size_t i = 0; i + 1 < a->len; ++i) {
        S_Item row = p[i];
        if (row.f_id > p[i+1].f_id) {
            ++s.f_count;
            add(&s.f_time_high, &s.f_time_low, row.f_id);
            add(&s.f_value_high, &s.f_value_low, row.f_stock);
        }
    }
    return s;
}
#else

/* Keep the same select body and finalization in both call controls. */
#if defined(CALL) || defined(TWO)
#ifdef CALL
__attribute__((noinline,noclone))
#else
__attribute__((always_inline)) inline
#endif
static size_t select_rows(Array_0_Item *a) {
    S_Item *p = a->data;
    size_t write = 0;
    for (size_t i = 0; i + 1 < a->len; ++i)
        if (p[i].f_id > p[i+1].f_id) p[write++] = p[i];
    return finish(a,write);
}
#endif

Totals fn_work(Array_0_Item *a) {
    S_Item *p = a->data;
    Totals s = {0};
#if defined(CALL) || defined(TWO)
    s.count = select_rows(a);
    for (size_t i = 0; i < s.count; ++i) {
        s.times += p[i].f_id;
        s.values += p[i].f_stock;
    }
#else
    for (size_t i = 0; i + 1 < a->len; ++i) {
        S_Item row = p[i];
#ifdef MASK
        int64_t m = row.f_id > p[i+1].f_id;
        s.count += m;
        s.times += m * row.f_id;
        s.values += m * row.f_stock;
#else
        if (row.f_id > p[i+1].f_id) {
#ifdef KEEP
            p[s.count] = row;
#endif
            ++s.count;
            s.times += row.f_id;
            s.values += row.f_stock;
        }
#endif
    }
#ifdef KEEP
    finish(a,s.count);
#endif
#endif
    return s;
}
#endif
