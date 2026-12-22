#include "close.h"

Closed fn_work(Array_0_Item *a) {
    const S_Item *p = a->data;
    Closed s = {0};
    for (size_t i = 1; i < a->len; ++i) {
        if (p[i-1].f_id != p[i].f_id) {
            ++s.count;
            s.total += p[i-1].f_stock;
        }
    }
    return s;
}
