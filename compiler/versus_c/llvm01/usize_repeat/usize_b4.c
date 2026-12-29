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
/* C11 preamble for isolated definitions on the same ABI as the Python backend. */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

_Static_assert(sizeof(size_t) == 8, "LP64");
typedef struct {
    const uint8_t *data;
    size_t len;
} NString;

static inline bool text_equal(NString a, NString b) {
    return a.len == b.len && (!a.len || !memcmp(a.data, b.data, a.len));
}
/* Append to emit_runtime.h for the separate checked-expression experiment. */
#include <stdio.h>
#include <stdlib.h>

static _Noreturn void nv_stop(const char *site, const char *why) {
    fprintf(stderr, "%s: Nova trap: %s\n", site, why);
    abort();
}

static inline int32_t nv_signed(int32_t x, char op, int32_t y, const char *site) {
    int64_t z;
    switch (op) {
        case '+': z = (int64_t)x + y; break;
        case '-': z = (int64_t)x - y; break;
        case '*': z = (int64_t)x * y; break;
        case '/':
        case '%':
            if (!y) nv_stop(site, "zero divisor");
            if (x == INT32_MIN && y == -1) nv_stop(site, "overflow");
            return op == '/' ? x / y : x % y;
        default: abort();
    }
    if (z < INT32_MIN || z > INT32_MAX) nv_stop(site, "overflow");
    return (int32_t)z;
}

static inline size_t nv_unsigned(size_t x, char op, size_t y, const char *site) {
    switch (op) {
        case '+': if (x <= SIZE_MAX - y) return x + y; break;
        case '-': if (x >= y) return x - y; break;
        case '*': if (!y || x <= SIZE_MAX / y) return x * y; break;
        case '/':
        case '%':
            if (!y) nv_stop(site, "zero divisor");
            return op == '/' ? x / y : x % y;
        default: abort();
    }
    nv_stop(site, "overflow");
}
/* Append after arithmetic_runtime.h. The caller retains the live UTF-8 bytes. */
static inline size_t nv_length(NString s) {
    size_t count = 0;
    for (size_t i = 0; i < s.len; i++)
        count += (s.data[i] & 0xc0) != 0x80;
    return count;
}

static inline size_t nv_byte(NString s, size_t i, const char *site) {
    if (i >= s.len) nv_stop(site, "index out of range");
    return s.data[i];
}

static inline NString nv_view(NString s, size_t lo, size_t hi, const char *site) {
    if (lo > hi || hi > s.len) nv_stop(site, "string slice bounds");
    if ((lo < s.len && (s.data[lo] & 0xc0) == 0x80) ||
        (hi < s.len && (s.data[hi] & 0xc0) == 0x80))
        nv_stop(site, "UTF-8 boundary");
    return (NString){lo ? s.data + lo : s.data, hi - lo};
}
typedef struct {NFrame frame;size_t len;size_t *data;} Array_0_usize;
size_t fn_work(Array_0_usize *v3);
size_t fn_work(Array_0_usize *v3) {
size_t t0=0ULL;
size_t v17=t0;
size_t t1=0ULL;
size_t v24=t1;
for(;;){
size_t t2=v17;
size_t t4=v3->len;
bool t5=t2<t4;
if(!t5)break;
size_t t7=v17;
size_t t8=v3->data[index_of(t7,v3->len,"6:20")];
size_t v40=t8;
size_t t9=v40;
size_t t10=0ULL;
bool t11=t9>t10;
if(t11){
size_t t15=v40;
size_t t13=v24;
v3->data[index_of(t13,v3->len,"8:13")]=t15;
size_t t17=v24;
size_t t18=1ULL;
size_t t19=nv_unsigned(t17,'+',t18,"9:21");
v24=t19;
}
size_t t21=v17;
size_t t22=1ULL;
size_t t23=nv_unsigned(t21,'+',t22,"11:16");
v17=t23;
}
size_t t26=v24;
check(t26<=v3->len,"truncate","14:5");
v3->len=t26;
resize_frame(v3->frame,v3->len,"14:5");
size_t t28=v24;
return t28;
}
