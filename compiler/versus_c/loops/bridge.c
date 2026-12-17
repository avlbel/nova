#include <stddef.h>
#include <stdint.h>
#ifdef GOOSE
#include "go.h"
size_t run(int op, void *input, size_t n, int32_t *dst) {
    if (op >= 5)
        return text_op(op, (sl_u8){input, n});
    if (op == 2 || op == 3)
        return write_op(op, (sl_i32){input, n}, (sl_i32){dst, n});
    return read_op(op, (sl_i32){input, n});
}
#else
#include "generated.h"
#ifdef MANUAL
#include "../scan/pack.h"
#endif
size_t run(int op, void *input, size_t n, int32_t *dst) {
    Array_0_i32 xs = {.len = n, .data = input}, out = {.len = n, .data = dst};
    NString s = {input, n};
    switch (op) {
    case 0:
        return fn_first(&xs);
    case 1:
        return fn_count(&xs);
#ifdef MANUAL
    case 2:
        return pack_nonnegative(&xs, &out);
#else
    case 2:
        return fn_keep(&xs, &out);
#endif
    case 3:
        return fn_shift(&xs, &out);
    case 4:
        return fn_peak(&xs);
    case 5:
        return fn_newline(s);
    default:
        return fn_lines(s);
    }
}
#endif
