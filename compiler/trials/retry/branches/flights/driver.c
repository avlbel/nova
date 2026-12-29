#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "flight.h"

#ifdef NDEBUG
#error Enable assertions
#endif
_Static_assert(sizeof(size_t) == 8 && sizeof(Flight) == 16 &&
               offsetof(Flight, miles) == 8, "LP64 required");

#ifdef BLOOD
#include "out.h"
#endif
#ifdef GOOSE
void goose_init(int, char **);
void goose_exit(void);
#endif

static uint64_t now(void) {
    struct timespec tv;
    assert(clock_gettime(CLOCK_MONOTONIC, &tv) == 0);
    return 1000000000ULL * tv.tv_sec + tv.tv_nsec;
}

int main(int argc, char **argv) {
    assert(argc == 1 && argv[0]);
#ifdef GOOSE
    goose_init(argc, argv);
#endif
#ifdef BLOOD
    if (blood_thread_enter()) abort();
#endif
    do {
        size_t n, totals[96];
        assert(fread(&n, sizeof n, 1, stdin) == 1 && n <= 1048576);
        assert(fread(totals, sizeof totals, 1, stdin) == 1);
        Flight *rows = malloc(n ? n * sizeof *rows : 1);
        assert(rows && fread(rows, sizeof *rows, n, stdin) == n);
#ifdef CHECK_ROWS
        Flight *saved = malloc(n ? n * sizeof *rows : 1);
        assert(saved && memcpy(saved, rows, n * sizeof *rows) == saved);
#endif
        uint64_t start = now();
        aggregate(rows, n, totals);
        uint64_t elapsed = now() - start;
#ifdef CHECK_ROWS
        assert(!memcmp(saved, rows, n * sizeof *rows));
        free(saved);
#endif
        assert(fwrite(&elapsed, sizeof elapsed, 1, stdout) == 1);
        assert(fwrite(totals, sizeof totals, 1, stdout) == 1);
        free(rows);
        int c = getc(stdin);
        if (c == EOF) break;
        assert(ungetc(c, stdin) != EOF);
    } while (1);
    assert(feof(stdin) && !ferror(stdin) && !fflush(stdout));
#ifdef BLOOD
    blood_thread_leave();
#endif
#ifdef GOOSE
    goose_exit();
#endif
    return 0;
}
