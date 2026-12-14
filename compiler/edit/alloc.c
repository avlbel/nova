#include "../runtime01.h"
#include <time.h>
#include <sys/resource.h>

extern size_t kernel(size_t *, size_t *, size_t, size_t);

static size_t *buffer(int mode, int i, size_t n, NFrame *frame) {
    static NStack stacks[2];
    static size_t *cache[2];
    if (mode == 2) {
        NStack *s = &stacks[i];
        reserve_stack(s, NULL, NOVA_LIMIT(size_t), sizeof(size_t), "reserve");
        *frame = enter_frame(s);
        resize_frame(*frame, n, "reserve");
        return (size_t *)s->data + frame->mark;
    }
    if (mode == 1 && cache[i]) return cache[i];
    size_t *p = malloc(n * sizeof(size_t));
    if (!p) abort();
    if (mode == 1) cache[i] = p;
    return p;
}

static size_t run(int mode, size_t n, size_t seed) {
    NFrame fa, fb;
    size_t *a = buffer(mode, 0, n, &fa);
    size_t *b = buffer(mode, 1, n, &fb);
    size_t result = kernel(a, b, n, seed);
    if (mode == 2) {
        leave_frame(&fb);
        leave_frame(&fa);
    } else if (mode == 0) {
        free(b);
        free(a);
    }
    return result;
}

static long long now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return t.tv_sec * 1000000000LL + t.tv_nsec;
}

int main(int argc, char **argv) {
    if (argc != 4) return 1;
    int mode = atoi(argv[1]);
    size_t n = atoi(argv[2]), reps = atoi(argv[3]);
    if (mode < 0 || mode > 2 || !n || n > 800000 || reps > 1000000) return 1;
    long long t = now();
    size_t digest = run(mode, n, 0);
    long long first = now() - t;
    struct rusage before, after;
    if (getrusage(RUSAGE_SELF, &before)) abort();
    t = now();
    for (size_t i = 1; i <= reps; ++i)
        digest = digest * 31 + run(mode, n, i);
    long long elapsed = now() - t;
    if (getrusage(RUSAGE_SELF, &after)) abort();
    printf("%lld %lld %zu %ld\n", first, elapsed, digest,
           after.ru_minflt - before.ru_minflt);
}
