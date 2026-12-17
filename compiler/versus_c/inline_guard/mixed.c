// Called from the existing driver. Run one entire shuffled batch per call.
#define main nova_entry
#include "generated.h"
#undef main

int64_t run(int op, int32_t *p, size_t n) {
    (void)op;
    static Array_0_i32 input;
    if (!input.frame.stack) {
        input = open_Array_0_i32(NULL, "host");
        if (input.frame.stack != lanes_Array_0_i32 || n != 100 * 128)
            abort();
        resize_frame(input.frame, n, "host");
        memcpy(input.data, p, n * sizeof(*p));
        input.len = n;
    }
    int64_t total = 0;
    for (size_t j=0; j<100; ++j) {
        Array_0_i32 view = input;
        view.data += 128*j;
        view.len = 128;
        int32_t value = fn_kernel(&view);
        if (value != EXPECTED) abort();
        total += value;
    }
    return total;
}
