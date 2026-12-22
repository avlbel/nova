/* Replace only the dispatch and aggregation in the D119 driver. */
#include "direct.h"

#ifdef GOOSE
#define TIME_FIELD id_g
#define VALUE_FIELD stock_g
#else
#define TIME_FIELD f_id
#define VALUE_FIELD f_stock
#endif

#ifdef FILTER
extern size_t fn_work(Array_0_Item *);
#elif defined(PAIR)
extern S_Stats fn_work(Array_0_Item *);
#elif !defined(GOOSE)
extern Totals fn_work(Array_0_Item *);
#endif

static Totals aggregate(Array_0_Item *a) {
#ifdef FILTER
    Totals s = {fn_work(a), 0, 0};
    if (s.count != a->len || s.count > LIMIT) abort();
    for (size_t i = 0; i < s.count; ++i) {
        s.times += a->data[i].f_id;
        s.values += a->data[i].f_stock;
    }
    return s;
#elif defined(PAIR)
    S_Stats s = fn_work(a);
    return (Totals){s.f_count,
        (int64_t)s.f_time_high * RADIX + s.f_time_low,
        (int64_t)s.f_value_high * RADIX + s.f_value_low};
#elif defined(GOOSE)
    Stats_g s = apply((sl_Item_g){a->data,(int64_t)a->len});
    return (Totals){(size_t)s.count_g, s.times_g, s.values_g};
#else
    return fn_work(a);
#endif
}
