/* Separate Linux test. Count native mappings at each library boundary.
   Intercept only this translation unit, including its generated prefix. */
#define _DEFAULT_SOURCE
#include <sys/mman.h>
#include <stddef.h>

static void *track_map(void *, size_t, int, int, int, off_t);
static int track_unmap(void *, size_t);
#define mmap track_map
#define munmap track_unmap
#define main run_series
#include "series_check.c"
#undef main
#undef mmap
#undef munmap

static struct mapping { void *base; size_t length; } live[17];
static size_t depth, maps;
static bool fail_map, fail_unmap;

static void *track_map(void *hint, size_t n, int prot, int flags, int fd, off_t off) {
    assert(!hint && n >= 16384 && prot == (PROT_READ | PROT_WRITE));
    assert(flags == (MAP_PRIVATE | MAP_ANONYMOUS) && fd == -1 && !off);
    if (fail_map) return MAP_FAILED;
    void *base = mmap(hint, n, prot, flags, fd, off);
    assert(base && base != MAP_FAILED && depth < sizeof live / sizeof *live);
    live[depth++] = (struct mapping){base, n};
    maps++;
    return base;
}

static int track_unmap(void *base, size_t n) {
    assert(depth && live[depth-1].base == base && live[depth-1].length == n);
    if (fail_unmap) return -1;
    depth--;
    return munmap(base, n);
}

static void boundary(size_t count, size_t width, size_t expected) {
    size_t mapped = SIZE_MAX;
    unsigned char *p = module_storage(count, width, &mapped);
    assert(mapped == expected && depth == !!expected);
    assert((uintptr_t)p % _Alignof(max_align_t) == 0);
    size_t size = (count ? count : 1) * width;
    for (size_t i = 0; i < size; i++) assert(!p[i]);
    memset(p, 0xa5, size);
    module_release(p, mapped);
    assert(!depth);
}

int main(int argc, char **argv) {
    assert(argc >= 2);
    if (argc == 2) {
        size_t mapped = 0;
        if (!strcmp(argv[1], "overflow")) {
            module_storage(SIZE_MAX / 2 + 1, 2, &mapped);
        } else {
            fail_map = !strcmp(argv[1], "map");
            fail_unmap = !strcmp(argv[1], "unmap");
            void *p = module_storage(2048, 8, &mapped);
            module_release(p, mapped);
        }
        return 1; /* Expected SIGABRT. */
    }
    for (int repeat = 0; repeat < 2; repeat++) {
        boundary(0, 8, 0);
        boundary(16383, 1, 0);
        boundary(2048, 8, 16384);
        boundary(16385, 1, 16385);
    }
    assert(maps == 4);
    maps = 0;
    for (int i = 1; i < argc; i++) {
        series_error[0] = 0;
        int status = check_path(argv[i]);
        assert(!depth);
        printf("%d %zu\n", status, maps);
        maps = 0;
    }
    return 0;
}
