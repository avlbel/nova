#if defined(__linux__) && !defined(_DEFAULT_SOURCE)
#define _DEFAULT_SOURCE
#endif
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
typedef struct { uint32_t owner, slot, generation; } NLink;
static uint32_t serial;
static void check(bool valid, const char *why, const char *site) {
    if (!valid) {
        fprintf(stderr, "%s: Nova trap: %s\n", site, why);
        abort();
    }
}
static inline uint32_t fresh(const char *site) {
    check(serial != UINT32_MAX, "identity exhausted", site);
    return ++serial;
}
static inline int32_t narrow(int64_t x, const char *site) {
    check(x >= INT32_MIN && x <= INT32_MAX, "overflow", site);
    return (int32_t)x;
}
static inline size_t index_of(size_t i, size_t n, const char *site) {
    check(i < n, "index out of range", site);
    return i;
}

/* Each lane is a data stack, independent of the C call stack. On Linux
   reserve virtual address space lazily. The portable backend uses BSS. */
#if defined(__linux__) && !defined(NOVA_STATIC_STACKS)
#include <sys/mman.h>
#define NOVA_STORAGE(cell, count, limit)
#define NOVA_BASE(i) NULL
#else
#define NOVA_STORAGE(cell, count, limit) static cell storage[count][limit];
#define NOVA_BASE(i) storage[i]
#endif

#ifndef NOVA_STACK_BYTES
#define NOVA_STACK_BYTES (8u * 1024u * 1024u)
#endif
#ifdef NOVA_CAP
#define NOVA_LIMIT(cell) NOVA_CAP
#else
#define NOVA_LIMIT(cell) (NOVA_STACK_BYTES / sizeof(cell))
#endif

typedef struct {
    void *data;
    size_t top, depth, capacity;
} NStack;

typedef struct {
    NStack *stack;
    size_t mark, level;
} NFrame;

static inline void reserve_stack(NStack *s, void *backing, size_t count,
                                 size_t width, const char *site) {
    if (s->data) return;
    check(count && count <= SIZE_MAX / width, "stack size", site);
#if defined(__linux__) && !defined(NOVA_STATIC_STACKS)
    backing = mmap(NULL, count * width, PROT_READ | PROT_WRITE,
                   MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    check(backing != MAP_FAILED, "stack reservation failed", site);
#endif
    check(backing != NULL, "no data stack", site);
    s->data = backing;
    s->capacity = count;
}

static inline NFrame enter_frame(NStack *s) {
    return (NFrame){s, s->top, ++s->depth};
}
static inline void resize_frame(NFrame f, size_t length, const char *site) {
    check(f.stack && f.level == f.stack->depth, "covered stack frame", site);
    check(length <= f.stack->capacity - f.mark, "stack capacity", site);
    f.stack->top = f.mark + length;
}
static inline void leave_frame(NFrame *f) {
    if (!f->stack) return; /* moved */
    resize_frame(*f, 0, "scope exit");
    --f->stack->depth;
    f->stack = NULL;
}
