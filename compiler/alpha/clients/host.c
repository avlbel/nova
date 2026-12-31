/* Linux x86-64, binary streams. One invocation on empty input flushes the state. */
#include <limits.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#ifndef BLOCK
#define BLOCK 4096
#endif
_Static_assert(CHAR_BIT == 8 && sizeof(size_t) == 8, "LP64");
_Static_assert(BLOCK > 0 && BLOCK <= 4096, "block size");
#ifdef WORDS
typedef uint64_t item;
#else
typedef uint8_t item;
#endif

#ifdef GOOSE
void goose_init(int, char **);
void goose_exit(void);
#endif
#ifdef MANUAL
#include "manual.c"
#else
size_t process(uint64_t *, const item *, size_t, item *);
#endif

static int copy_stream(void) {
    uint64_t state[8] = {0};
    static uint8_t input[4096], output[8192];
#ifdef WORDS
    static item expanded[4096], wide[8192];
#endif
    for (;;) {
        const size_t n = fread(input, 1, BLOCK, stdin);
        if (ferror(stdin) || (!n && !feof(stdin))) return 1;
#ifdef WORDS
        for (size_t i = 0; i < n; ++i) expanded[i] = input[i];
        const size_t k = process(state, expanded, n, wide);
#else
        const size_t k = process(state, input, n, output);
#endif
        if (k > 4097) abort();
#ifdef WORDS
        for (size_t i = 0; i < k; ++i) {
            if (wide[i] > 255) abort();
            output[i] = (uint8_t)wide[i];
        }
#endif
        if (k && (fwrite(output, 1, k, stdout) != k || fflush(stdout) || ferror(stdout)))
            return 1;
        if (!n) return 0;
    }
}

int main(int argc, char **argv) {
#ifdef GOOSE
    goose_init(argc, argv);
#else
    (void)argc;
    (void)argv;
#endif
    int code = copy_stream();
#ifdef GOOSE
    goose_exit();
#endif
    return code;
}
