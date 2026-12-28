/* One process per module. Count only explicit calls in this translation unit.
   Include the generated code from the same private directory as the driver. */
#define _DEFAULT_SOURCE
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

static struct { void *base; size_t bytes; } allocations[32];
static size_t requests, tokens_seen, requested, outstanding, high;

static void *meter_calloc(size_t count, size_t width) {
    assert(requests < sizeof allocations / sizeof allocations[0]);
    assert(count && width && count <= (SIZE_MAX-requested) / width);
    void *p = calloc(count, width);
    assert(p);
    /* Both drivers allocate token storage first and codes[tokens.len] second. */
    if (!requests) assert(width == 40);
    if (requests == 1) {
        assert(width == 8);
        tokens_seen = count;
    }
    allocations[requests].base = p;
    allocations[requests++].bytes = count * width;
    requested += count * width;
    outstanding += count * width;
    if (outstanding > high) high = outstanding;
    return p;
}

static void meter_free(void *p) {
    for (size_t i = 0; i < requests; ++i) {
        if (p && allocations[i].base == p) {
            outstanding -= allocations[i].bytes;
            allocations[i].base = NULL;
            free(p);
            return;
        }
    }
    abort();
}

#define calloc meter_calloc
#define free meter_free
#define main emit_main
#include "emit_driver.c"
#undef main
#undef free
#undef calloc

_Static_assert(sizeof(S_Inference)==48 && sizeof(S_Projection)==32 &&
               sizeof(S_CallRange)==40 && sizeof(S_Visit)==16, "check LP64 formula");

int main(int argc, char **argv) {
    int rc = emit_main(argc, argv);
    assert(!outstanding);
    const char *fd = getenv("ALLOC_FD");
    assert(fd && atoi(fd) > 2);
    assert(dprintf(atoi(fd), "%zu %zu %zu %zu\n", tokens_seen, requests, requested, high) > 0);
    const char *shapes = getenv("SHAPES");
    if (shapes && *shapes == '1') {
        for (size_t i = 0; i < requests; ++i)
            assert(dprintf(atoi(fd), "%zu\n", allocations[i].bytes) > 0);
    }
    return rc;
}
