#ifndef _DEFAULT_SOURCE
#define _DEFAULT_SOURCE
#endif
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>

// Same lifetime as the Nova stacks: reset on entry, retain backing after return.
typedef struct { void *data; size_t bytes; } Buffer;
static Buffer rows, marks;
static void *reset(Buffer *b, size_t count, size_t stride) {
    if (count > SIZE_MAX / stride) abort();
    size_t bytes = count * stride;
    if (b->bytes < bytes) {
        if (b->data && munmap(b->data, b->bytes)) abort();
        b->data = mmap(NULL, bytes, PROT_READ | PROT_WRITE,
                       MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
        if (b->data == MAP_FAILED) abort();
        b->bytes = bytes;
    }
    return memset(b->data, 0, bytes);
}
static void bounds(size_t n, size_t seed, size_t width) {
    if (!width || width > UINT32_MAX / 2 || n > UINT32_MAX || seed >= 2147483647) abort();
}
static inline size_t advance(size_t r) { return (r * 48271 + 1) % 2147483647; }
static inline size_t mix(size_t h, size_t x) { return (h * 65537 + x) % 1000000007; }

// Tickets survive deletion. Direct list links are repaired before reuse.
typedef struct { uint32_t key, version; } Ticket;
#ifdef MATCHED
typedef Ticket Link;
#define NIL ((Link){0})
#define HEADER uint32_t id, generation
#define SUB(h) ((h).key)
#define VERSION(row) ((row).generation)
#define BIRTH(row, number) do { (row).generation++; (row).id = (number); } while (0)
#else
typedef uint32_t Link;
#define NIL UINT32_MAX
#define HEADER uint32_t id
#define SUB(h) (h)
#define VERSION(row) ((row).id)
#define BIRTH(row, number) ((row).id = (number))
#endif
