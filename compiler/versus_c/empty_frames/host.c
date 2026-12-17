#include "generated.h"

// Prepared states are identical for every Nova implementation. Occupied
// lanes hold live data so accidental writes can be detected after timing.
static Array_0_i32 held[24];
static unsigned step;

void prepare(int mode, int32_t *p, size_t n) {
    int count = mode == 1 ? 1 : mode == 2 ? 8 : mode == 3 ? 24 : 0;
    for (int j = 0; j < count; ++j) {
        held[j] = open_Array_0_i32(NULL, "host");
        resize_frame(held[j].frame, n, "host");
        held[j].len = n;
        memcpy(held[j].data, p, n * sizeof(*p));
    }
    if (mode == 2)
        for (int j = 0; j < count; j += 2)
            leave_frame(&held[j].frame);
}

void finish(int32_t *p, size_t n) {
    for (size_t j = 0; j < 24; ++j) {
        if (!held[j].frame.stack)
            continue;
        if (held[j].len != n || memcmp(held[j].data, p, n * sizeof(*p)))
            abort();
        leave_frame(&held[j].frame);
    }
    for (size_t j = 0; j < sizeof(lanes_Array_0_i32) / sizeof(NStack); ++j)
        if (lanes_Array_0_i32[j].depth || lanes_Array_0_i32[j].top)
            abort();
}

int32_t invoke(int mode, int32_t *p, size_t n) {
    Array_0_i32 xs = {.len = n, .data = p};
    if (mode >= 1 && mode <= 3)
        return fn_split(&held[mode == 2 ? 1 : 0]);
    if (mode == 4 || mode == 5) {
        Array_0_i32 a = open_Array_0_i32(NULL, "fresh");
        resize_frame(a.frame, n, "fresh");
        a.len = n;
        memcpy(a.data, p, n * sizeof(*p));
        int32_t r = mode == 4 ? fn_split(&a) : a.data[0];
        leave_frame(&a.frame);
        return r;
    }
    if (mode == 6 && (++step & 1u))
        return fn_compact(&xs);
    return fn_split(&xs);
}
