#include "direct.h"

#ifdef GOOSE
#define TIME_FIELD id_g
#define VALUE_FIELD stock_g
static Totals aggregate(Array_0_Item *a) {
    return (Totals){(size_t)apply((sl_Item_g){a->data,(int64_t)a->len}),0,0};
}
#else
#define TIME_FIELD f_id
#define VALUE_FIELD f_stock
extern size_t fn_work(Array_0_Item *);
static Totals aggregate(Array_0_Item *a) {
    return (Totals){fn_work(a),0,0};
}
#endif
