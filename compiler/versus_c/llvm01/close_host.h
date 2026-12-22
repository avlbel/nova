#include "close.h"
typedef struct { size_t count; int64_t times, values; } Totals;

#ifdef GOOSE
#define TIME_FIELD id_g
#define VALUE_FIELD stock_g
#else
#define TIME_FIELD f_id
#define VALUE_FIELD f_stock
#ifdef PAIR
extern S_Stats fn_work(Array_0_Item *);
#else
extern Closed fn_work(Array_0_Item *);
#endif
#endif

static Totals aggregate(Array_0_Item *a) {
#ifdef PAIR
    S_Stats s = fn_work(a);
    return (Totals){s.f_count, (int64_t)s.f_time_high * 2097152 + s.f_time_low, 0};
#elif defined(GOOSE)
    Stats_g s = apply((sl_Item_g){a->data,(int64_t)a->len});
    return (Totals){(size_t)s.count_g, s.total_g, 0};
#else
    Closed s = fn_work(a);
    return (Totals){s.count, s.total, 0};
#endif
}
