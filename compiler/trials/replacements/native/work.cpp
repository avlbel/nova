#include <cstddef>

extern "C" std::size_t fn_apply(std::size_t pack, std::size_t n, bool live) {
    std::size_t sum = 0, x = 0;
    for (std::size_t i = 0; i < n; ++i, pack /= 8) {
        const auto d = pack % 8;
        if constexpr (TASK == 1) {
            if (!d) live = false;
            else if (!live) {
                if (d == 4 && sum) --sum;
                live = d >= 5;
            } else {
                sum += d >= 5 ? 3 : 1;
                live = d < 6;
            }
        } else if constexpr (TASK == 2) {
            if (!live) live = d == 1;
            else if (d && d != 7) ++x;
            else {
                if (d == 7) {
                    live = x != 0;
                    if (x >= 2) sum += 2;
                }
                sum += x;
                x = 0;
            }
        } else if constexpr (TASK == 3) {
            if (!d || d == 7) {
                live = d == 7;
                x = 0;
            } else if (live && d == 3 && x) {
                sum -= x;
                x = 0;
            } else if (!live || d != 6) {
                x = !live ? d : d > 2 ? d - 2 : 1;
                sum += x;
            }
        } else if constexpr (TASK == 4) {
            if (!d) x = 0;
            else if (d == 7) live = !live;
            else if (d == 6) {
                if (live && x) { sum += x; live = false; }
                else sum = 0;
                x = 0;
            } else if (!x || (live && x > d)) x = d;
            else {
                sum += d + (live ? x : 0);
                x = 0;
            }
        }
    }
    if constexpr (TASK == 2) sum += x;
    if constexpr (TASK == 4) if (!live) sum += x;
    return sum;
}
