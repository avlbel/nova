/* C11 equivalent of Nova 0.1's current Array<usize> descriptor, Linux LP64. */
#ifndef NOVA_ARRAY_DEFINED
#include <stddef.h>
#include <stdbool.h>
typedef struct {
    void *data;
    size_t top, depth, capacity;
} NStack;
typedef struct {
    NStack *stack;
    size_t mark, level;
} NFrame;
typedef struct {
    NFrame frame;
    size_t len;
    size_t *data;
} Array_0_usize;
#endif

_Static_assert(sizeof(void *) == 8 && sizeof(size_t) == 8, "LP64");
_Static_assert(sizeof(NFrame) == 24 && offsetof(NFrame, stack) == 0 &&
               offsetof(NFrame, mark) == 8 && offsetof(NFrame, level) == 16,
               "Nova frame layout mismatch");
_Static_assert(sizeof(Array_0_usize) == 40 && _Alignof(Array_0_usize) == 8 &&
               offsetof(Array_0_usize, frame) == 0 &&
               offsetof(Array_0_usize, len) == 24 &&
               offsetof(Array_0_usize, data) == 32, "Nova array layout mismatch");
