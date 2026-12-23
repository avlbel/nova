/* Shared only by the B3 test drivers, after generating lexer.c. */
#include "bridge.c"
#include <assert.h>

_Static_assert(sizeof(S_Field) == 3*sizeof(size_t), "field layout");

static void *storage(size_t count, size_t width) {
    void *p = calloc(count ? count : 1, width);
    assert(p);
    return p;
}

#define ARRAY(name, Tag, type, count)                                       \
    NStack name##_stack = {storage(count, sizeof(type)), 0, 0, count};       \
    Array_0_##Tag name = {enter_frame(&name##_stack), 0, name##_stack.data}

#define RELEASE(name)                                                      \
    do {                                                                   \
        assert(name.len == name##_stack.top && name.len <= name##_stack.capacity); \
        assert(name.data == name##_stack.data);                            \
        leave_frame(&name.frame);                                          \
        assert(!name##_stack.depth && !name##_stack.top);                  \
        free(name##_stack.data);                                           \
    } while (0)
