/* Private Linux test. Intercept only explicit requests in the check translation
   unit. Keep allocation order even after an address becomes reusable. */
#define _DEFAULT_SOURCE
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>

static struct request { void *base; size_t bytes; bool mapped; } logbook[17];
static size_t count, total, live, peak, process_peak;
static size_t tokens_seen, nodes_seen, heads_seen;
static bool graph;
static int log_fd;
static bool fail_map, fail_unmap;

static void record(void *base, size_t bytes, bool mapped) {
    assert(base && base != MAP_FAILED && bytes && bytes <= SIZE_MAX - total);
    assert(count < sizeof logbook / sizeof *logbook);
    for (size_t i = 0; i < count; ++i) assert(logbook[i].base != base);
    logbook[count++] = (struct request){base, bytes, mapped};
    total += bytes;
    live += bytes;
    if (live > peak) peak = live;
    if (live > process_peak) process_peak = live;
}

static void release(void *base, size_t mapped) {
    assert(base);
    for (size_t i = count; i; --i) {
        struct request *r = &logbook[i - 1];
        if (r->base == base) {
            assert(mapped == (r->mapped ? r->bytes : 0));
            assert(live >= r->bytes);
            live -= r->bytes;
            r->base = NULL;
            return;
        }
#ifndef SPLIT_CHECK
        /* The original series driver unmaps in reverse order. */
        assert(!mapped || !r->mapped || !r->base);
#endif
    }
    abort();
}

static void *meter_calloc(size_t n, size_t width) {
    assert(n && width && n <= SIZE_MAX / width);
    void *p = calloc(n, width);
    record(p, n * width, false);
    return p;
}

static void meter_free(void *p) {
    release(p, 0);
    free(p);
}

static void *meter_map(void *hint, size_t n, int prot, int flags, int fd, off_t off) {
    assert(!hint && n >= 16384 && prot == (PROT_READ | PROT_WRITE));
    assert(flags == (MAP_PRIVATE | MAP_ANONYMOUS) && fd == -1 && !off);
    if (fail_map) return MAP_FAILED;
    void *p = mmap(hint, n, prot, flags, fd, off);
    record(p, n, true);
    return p;
}

static int meter_unmap(void *p, size_t n) {
    assert(n);
    release(p, n);
    if (fail_unmap) return -1;
    return munmap(p, n);
}

/* Called just after profile_begin (B) or profile_steps (A). */
static void tables(size_t t, size_t n, size_t h, bool success) {
    assert(!tokens_seen && t);
    tokens_seen = t;
    nodes_seen = n;
    heads_seen = h;
#ifdef SPLIT_CHECK
    graph = success;
#else
    (void)success;
    graph = true;
#endif
}

static void module_done(void) {
    assert(!live);
    assert(dprintf(log_fd, "%zu %zu %zu %d %zu %zu %zu",
                   tokens_seen, nodes_seen, heads_seen, graph, count, total, peak) > 0);
    for (size_t i = 0; i < count; ++i) {
        struct request r = logbook[i];
        assert(!r.base);
        /* Negative lengths encode mmap. No rounding to the host page size. */
        assert(dprintf(log_fd, " %s%zu", r.mapped ? "-" : "", r.bytes) > 0);
    }
    assert(dprintf(log_fd, "\n") > 0);
    tokens_seen = nodes_seen = heads_seen = count = total = peak = 0;
    graph = false;
}

#define calloc meter_calloc
#define free meter_free
#define mmap meter_map
#define munmap meter_unmap
#define main check_main
#ifdef B4_LOCAL_SCRATCH
#include "series_check.c"
#else
#include "native_check_driver.c"
#endif
#undef main
#undef munmap
#undef mmap
#undef free
#undef calloc

_Static_assert(sizeof(S_Inference) == 48 && sizeof(S_Projection) == 32 &&
               sizeof(S_CallRange) == 40 && sizeof(S_Visit) == 16, "LP64 formula");

#ifdef B4_LOCAL_SCRATCH
static void boundary(size_t n, size_t width, size_t expected) {
    size_t mapped = SIZE_MAX, size = (n ? n : 1) * width;
    unsigned char *p = module_storage(n, width, &mapped);
    assert(mapped == expected && live == size && count == 1);
    assert(logbook[0].mapped == !!expected && logbook[0].base == p);
    assert((uintptr_t)p % _Alignof(max_align_t) == 0);
    for (size_t i = 0; i < size; ++i) assert(!p[i]);
    memset(p, 0xa5, size);
    module_release(p, mapped);
    assert(!live && !logbook[0].base);
    count = total = peak = 0;
}

static int probe(const char *test) {
    if (!strcmp(test, "boundary")) {
        for (int repeat = 0; repeat < 2; ++repeat) {
            boundary(0, 8, 0);
            boundary(16383, 1, 0);
            boundary(2048, 8, 16384);
            boundary(16385, 1, 16385);
        }
        return 0;
    }
    size_t mapped;
    if (!strcmp(test, "overflow")) {
        module_storage(SIZE_MAX / 2 + 1, 2, &mapped);
    } else {
        fail_map = !strcmp(test, "map");
        fail_unmap = !strcmp(test, "unmap");
        void *p = module_storage(2048, 8, &mapped);
        module_release(p, mapped);
    }
    return 1; /* Expected SIGABRT. */
}
#endif

int main(int argc, char **argv) {
#ifdef B4_LOCAL_SCRATCH
    const char *test = getenv("PROBE");
    if (test) return probe(test);
#endif
    const char *fd = getenv("ALLOC_FD");
    assert(fd && (log_fd = atoi(fd)) > 2);
    int status = check_main(argc, argv);
#ifndef B4_LOCAL_SCRATCH
    module_done();
#endif
    assert(!live && !count);
    assert(dprintf(log_fd, "%zu\n", process_peak) > 0);
    return status;
}
