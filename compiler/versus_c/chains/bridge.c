#include <stddef.h>
#include <stdint.h>
#ifdef GOOSE
#include "go.h"
int64_t run(int op, int32_t *p, size_t n) { return compute(op, (sl_i32){p, n}); }
#else
#include "generated.h"
int64_t run(int op, int32_t *p, size_t n) {
    Array_0_i32 xs = {.len = n, .data = p};
    switch (op) {
    case 0:
        return fn_short(&xs);
    case 1:
        return fn_classic(&xs);
    case 2:
        return fn_compact(&xs);
    case 3:
        return fn_split(&xs);
    case 4:
        return fn_window(&xs);
    case 5:
        return fn_tally(&xs);
    case 6:
        return fn_highest(&xs);
    case 7:
        return fn_lowest(&xs);
    case 8:
        return fn_search(&xs);
    case 9:
        return fn_signed_sum(&xs);
    default:
        abort();
    }
}
#endif
