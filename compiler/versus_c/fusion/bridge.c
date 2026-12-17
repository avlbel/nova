#include <stddef.h>
#include <stdint.h>
#ifdef GOOSE
#include "go.h"
int64_t run(int32_t *p, size_t n) {
#ifdef MASKED
    return masked((sl_i32){p, n});
#else
    return compute((sl_i32){p, n});
#endif
}
#else
#include "generated.h"
int64_t run(int32_t *p, size_t n) {
    Array_0_i32 xs = {.len = n, .data = p};
#ifdef IR3
    // Throughput control for n <= capacity. Materialize in two independent lanes.
    Array_0_i32 a = open_Array_0_i32(NULL, "filter");
    resize_frame(a.frame, n, "input");
    a.len = n;
    a.len = fn_pack_into(&xs, &a);
    resize_frame(a.frame, a.len, "selected");
    Array_0_i32 b = open_Array_0_i32(NULL, "map");
    resize_frame(b.frame, a.len, "mapped");
    b.len = a.len;
    fn_add_into(&a, &b);
#ifdef WIDE
    // Nonnegative outputs allow a single final check even without fusion.
    int64_t r = 0;
    for (size_t i = 0; i < b.len; ++i)
        r += b.data[i];
    if (r > INT32_MAX)
        r = -1;
#else
    int32_t r = fn_sum(&b);
#endif
    leave_frame(&b.frame);
    leave_frame(&a.frame);
    return r;
#else
    return fn_pipeline(&xs);
#endif
}
#endif
