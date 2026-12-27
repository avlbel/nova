#ifdef ZED
#include "work.h"
static inline __attribute__((always_inline)) void batch(size_t n, size_t *a, size_t *out) {
#ifdef PER_WORD
    for (size_t i = 0; i < n; ++i) {
        struct work_fn_work_result r = work_fn_work(a[i]);
        if (r.tag != work_fn_work_result_ok) abort();
        out[i] = r.value;
    }
#else
    struct work_fn_work_result r = work_fn_work(a, out, n);
    if (r.tag != work_fn_work_result_ok || r.value != n) abort();
#endif
}
#elif defined(NOVA)
#include "array_abi.h"
size_t fn_work(Array_0_usize *, Array_0_usize *);
static inline __attribute__((always_inline)) void batch(size_t n, size_t *a, size_t *out) {
    Array_0_usize input = {{0}, n, a}, output = {{0}, n, out};
    if (fn_work(&input, &output) != n ||
        input.len != n || output.len != n ||
        input.data != a || output.data != out) abort();
}
#elif !defined(GOOSE)
void fn_work(size_t n, size_t *a, size_t *out);
#define batch fn_work
#endif
