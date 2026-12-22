#define _Static_assert static_assert
#include "close.h"
#undef _Static_assert
#include <span>

extern "C" Closed fn_work(Array_0_Item *a) {
    std::span<const S_Item> rows(a->data, a->len);
    Closed s{};
    for (size_t i = 1; i < rows.size(); ++i) {
        const auto &prev = rows[i-1];
        if (prev.f_id != rows[i].f_id) {
            ++s.count;
            s.total += prev.f_stock;
        }
    }
    return s;
}
