/* Shared only by the B3 test drivers, after generating lexer.c. */
#include "bridge.c"
#include <assert.h>

_Static_assert(sizeof(S_Field) == 3*sizeof(size_t), "field layout");

static void *storage(size_t count, size_t width) {
    void *p = calloc(count ? count : 1, width);
    assert(p);
    return p;
}

/* Only the opt-in Linux series host. Keep the original reservation size
   apart from the mutable stack and release after the last frame is gone. */
#ifdef B4_LOCAL_SCRATCH
#if !defined(B4_SERIES) || !defined(__linux__) || defined(NOVA_STATIC_STACKS)
#error Local scratch requires the Linux series driver
#endif
static void *module_storage(size_t count, size_t width, size_t *mapped) {
    assert(width && count <= SIZE_MAX / width);
    size_t bytes = count * width;
    *mapped = 0;
    if (bytes < 16384) return storage(count, width);
    NStack stack = {0};
    reserve_stack(&stack, NULL, count, width, "B4 scratch");
    *mapped = bytes;
    return stack.data;
}

static void module_release(void *data, size_t mapped) {
    if (!mapped) free(data);
    else if (munmap(data, mapped)) abort();
}

#define PROBE_STACK(name, type, count)                                     \
    size_t name##_mapped;                                                  \
    NStack name##_stack = {module_storage(count, sizeof(type),              \
                                           &name##_mapped), 0, 0, count}
#define PROBE_RELEASE(name) module_release(name##_stack.data, name##_mapped)
#else
#define PROBE_STACK(name, type, count)                                     \
    NStack name##_stack = {storage(count, sizeof(type)), 0, 0, count}
#define PROBE_RELEASE(name) free(name##_stack.data)
#endif

#define ARRAY(name, Tag, type, count)                                       \
    PROBE_STACK(name, type, count);                                         \
    Array_0_##Tag name = {enter_frame(&name##_stack), 0, name##_stack.data}

#define RELEASE(name)                                                      \
    do {                                                                   \
        assert(name.len == name##_stack.top && name.len <= name##_stack.capacity); \
        assert(name.data == name##_stack.data);                            \
        leave_frame(&name.frame);                                          \
        assert(!name##_stack.depth && !name##_stack.top);                  \
        PROBE_RELEASE(name);                                               \
    } while (0)

static inline bool valid_utf8(const uint8_t *p, size_t n) {
    for (size_t i = 0; i < n;) {
        unsigned b = p[i++];
        if (b < 128) continue;
        if (b < 194 || b > 244) return false;
        size_t k = b < 224 ? 1 : b < 240 ? 2 : 3;
        if (k > n-i) return false;
        if ((b == 224 && p[i] < 160) || (b == 237 && p[i] >= 160) ||
            (b == 240 && p[i] < 144) || (b == 244 && p[i] >= 144)) return false;
        while (k--) if ((p[i++] & 192) != 128) return false;
    }
    return true;
}
