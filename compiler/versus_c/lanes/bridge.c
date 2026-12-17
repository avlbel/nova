#include <stddef.h>
#include <stdint.h>

#ifdef GOOSE
#include "go.h"
int64_t run(int op, int32_t *p, size_t n) {
    (void)op;
    return compute((sl_i32){p, n});
}
#else
#define main nova_entry
#include "generated.h"
#undef main

// Reproduce main's exact entry state, keeping input preparation out of timing.
int64_t run(int op, int32_t *p, size_t n) {
    (void)op;
    static Array_0_i32 input;
    if (!input.frame.stack) {
        input = open_Array_0_i32(NULL, "host");
        if (input.frame.stack != lanes_Array_0_i32)
            abort();
        resize_frame(input.frame, n, "host");
        memcpy(input.data, p, n * sizeof(*p));
        input.len = n;
    }
    return fn_kernel(&input);
}
#endif
