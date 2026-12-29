#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#ifdef NDEBUG
#error Enable assertions
#endif
_Static_assert(sizeof(size_t) == 8, "LP64");
void profile(const size_t *data, size_t n, size_t *out);
#ifdef GOOSE
void goose_init(int, char **);
void goose_exit(void);
#endif

static uint64_t now(void) {
#ifdef VERIFY
    return 0;
#else
    struct timespec t;
    assert(clock_gettime(CLOCK_MONOTONIC, &t) == 0);
    return 1000000000ULL * t.tv_sec + t.tv_nsec;
#endif
}

int main(int argc, char **argv) {
    assert(argc == 1 && argv[0]);
#ifdef GOOSE
    goose_init(argc, argv);
#endif
    do {
        size_t n;
        assert(fread(&n, sizeof n, 1, stdin) == 1 && n <= 524288);
        size_t *input = malloc((n ? n : 1) * sizeof *input);
        assert(input && fread(input, sizeof *input, n, stdin) == n);
        size_t out[4][16];
        memset(out, 0xff, sizeof out);
#ifdef VERIFY
        size_t *saved = malloc((n ? n : 1) * sizeof *saved);
        assert(saved && memcpy(saved, input, n * sizeof *input) == saved);
#endif
        uint64_t start = now();
        for (size_t i = 0; i < 4; ++i) {
            profile(input, n, out[i]);
#ifdef VERIFY
            assert(memcmp(saved, input, n * sizeof *input) == 0);
#endif
        }
        uint64_t elapsed = now() - start;
#ifdef VERIFY
        free(saved);
        elapsed = 1;
#endif
        assert(fwrite(&elapsed, sizeof elapsed, 1, stdout) == 1);
        assert(fwrite(out, sizeof out, 1, stdout) == 1);
        free(input);
        int c = getc(stdin);
        if (c == EOF) break;
        assert(ungetc(c, stdin) != EOF);
    } while (1);
    assert(feof(stdin) && !ferror(stdin) && !fflush(stdout));
#ifdef GOOSE
    goose_exit();
#endif
    return 0;
}
