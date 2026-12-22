#define _Static_assert static_assert
#include "direct.h"
#undef _Static_assert
#include <span>

extern "C" Totals fn_work(Array_0_Item *a) {
    std::span<const S_Item> rows(a->data, a->len);
    Totals s{};
    for (size_t i = 1; i < rows.size(); ++i) {
        const auto &prev = rows[i-1];
        if (prev.f_id > rows[i].f_id) {
            ++s.count;
            s.times += prev.f_id;
            s.values += prev.f_stock;
        }
    }
    return s;
}
