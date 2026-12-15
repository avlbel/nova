#include <time.h>
#include <unistd.h>

static size_t pages(void *ptr, size_t bytes) {
    if (!ptr) abort();
    size_t page = sysconf(_SC_PAGESIZE);
    unsigned char *vec = calloc((bytes + page - 1) / page, 1);
    if (!vec || mincore(ptr, bytes, vec)) abort();
    size_t total = 0;
    for (size_t j = 0; j < bytes; j += page) total += (vec[j / page] & 1) * page;
    free(vec);
    return total;
}

static long long now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return t.tv_sec * 1000000000LL + t.tv_nsec;
}

int main(int argc, char **argv) {
    if (argc != 4) return 1;
    size_t n = atoi(argv[1]), seed = atoi(argv[2]), width = atoi(argv[3]);
    size_t warm = fn_run(500000, 99, width);
    long long t = now();
    size_t hash = fn_run(n, seed, width);
    long long elapsed = now() - t;
    size_t resident = ROW_PAGES;
#ifdef QUEUE
    resident += MARK_PAGES;
#endif
    printf("%lld %zu %zu %zu %zu\n", elapsed, hash, warm, CELL_BYTES, resident);
}
