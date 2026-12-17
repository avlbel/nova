#include "../csv/bridge.c"

void aggregate(S_Flight *data, size_t n, size_t *out) {
    Array_0_Flight rows = {.data=data, .len=n};
    Array_0_usize totals = {.data=out, .len=24};
    fn_report(&rows, &totals);
}

void query(sl_u8 input, size_t *out) {
    Array_0_usize totals = {.data=out, .len=24};
    if (!fn_query((NString){input.data, input.len}, &totals)) abort();
}
