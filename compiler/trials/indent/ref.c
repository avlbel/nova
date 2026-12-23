#include <stdbool.h>
#include <stddef.h>

size_t ref(size_t p, size_t n, bool mode) {
    size_t sum = 0;
#if TASK == 2 || TASK == 3 || TASK == 4
    size_t x = 0;
#endif
    for (size_t i = 0; i < n; ++i, p /= 8) {
        size_t d = p % 8;
#if TASK == 1
        if (!d) mode = false;
        else if (!mode) {
            if (d == 4 && sum) --sum;
            mode = d >= 5;
        } else {
            sum += d >= 5 ? 3 : 1;
            mode = d < 6;
        }
#elif TASK == 2
        if (!mode) mode = d == 1;
        else if (d != 7 && d) ++x;
        else {
            if (d == 7) {
                mode = x != 0;
                if (x >= 2) sum += 2;
            }
            sum += x;
            x = 0;
        }
#elif TASK == 3
        if (!d || d == 7) {
            mode = d == 7;
            x = 0;
        } else if (mode && d == 3 && x) {
            sum -= x;
            x = 0;
        } else if (!mode || d != 6) {
            x = !mode ? d : d > 2 ? d - 2 : 1;
            sum += x;
        }
#elif TASK == 4
        if (!d) x = 0;
        else if (d == 7) mode = !mode;
        else if (d == 6) {
            if (mode && x) { sum += x; mode = false; }
            else sum = 0;
            x = 0;
        } else if (!x || (mode && x > d)) x = d;
        else {
            sum += d + (mode ? x : 0);
            x = 0;
        }
#else
#error "missing TASK"
#endif
    }
#if TASK == 2
    sum += x;
#elif TASK == 4
    if (!mode) sum += x;
#endif
    return sum;
}
