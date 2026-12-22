/* Shared Linux x86-64 host. A record is (signed timestamp, signed value). */
#define _POSIX_C_SOURCE 200809L
#include <inttypes.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include "compact_abi.h"

enum { LIMIT = 262144, TEXT_BYTES = 32 * LIMIT };
enum { IO = 3, FORMAT = 4, RANGE = 5, CAPACITY = 6 };

#ifdef GOOSE
#define TIME_FIELD id_g
#define VALUE_FIELD stock_g
static size_t filter(Array_0_Item *a) {
    return finish(a, (size_t)apply((sl_Item_g){a->data, (int64_t)a->len}));
}
#else
#define TIME_FIELD f_id
#define VALUE_FIELD f_stock
extern size_t fn_work(Array_0_Item *);
#define filter fn_work
#endif

static uint64_t stamp(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return t.tv_sec * UINT64_C(1000000000) + t.tv_nsec;
}

static int number(const char **src, const char *end, char delimiter, int32_t *out) {
    const char *p = *src;
    int negative = p < end && *p == '-';
    p += negative;
    if (p == end || *p < '0' || *p > '9') return FORMAT;
    uint32_t v = 0;
    do {
        unsigned digit = *p++ - '0';
        if (v > 214748364u || (v == 214748364u && digit > 7u + negative)) return RANGE;
        v = 10 * v + digit;
    } while (p < end && *p >= '0' && *p <= '9');
    if (p == end || *p++ != delimiter) return FORMAT;
    *out = negative ? -(int64_t)v : (int64_t)v;
    *src = p;
    return 0;
}

static int load(FILE *f, int text, S_Item *rows, size_t *n) {
    if (!text) {
        size_t bytes = fread(rows, 1, (LIMIT + 1) * sizeof(*rows), f);
        if (ferror(f)) return IO;
        if (bytes > LIMIT * sizeof(*rows)) return CAPACITY;
        if (bytes % sizeof(*rows)) return FORMAT;
        *n = bytes / sizeof(*rows);
        return 0;
    }
    char *buf = malloc(TEXT_BYTES + 1);
    if (!buf) return IO;
    size_t bytes = fread(buf, 1, TEXT_BYTES + 1, f);
    int status = ferror(f) ? IO : bytes > TEXT_BYTES ? CAPACITY : 0;
    const char *p = buf, *end = buf + bytes;
    while (!status && p < end) {
        if (*n == LIMIT) { status = CAPACITY; break; }
        S_Item *row = &rows[*n];
        status = number(&p, end, '\t', &row->TIME_FIELD);
        if (!status) status = number(&p, end, '\n', &row->VALUE_FIELD);
        if (!status) ++*n;
    }
    free(buf);
    return status;
}

int main(int argc, char **argv) {
    if ((argc != 3 && argc != 4) || (strcmp(argv[1], "bin") && strcmp(argv[1], "tsv")))
        return 2;
#ifdef GOOSE
    goose_init(argc, argv);
#endif
    FILE *f = fopen(argv[2], "rb");
    if (!f) return IO;
    S_Item *rows = malloc((LIMIT + 1) * sizeof(*rows));
    size_t n = 0;
    int status = rows ? load(f, !strcmp(argv[1], "tsv"), rows, &n) : IO;
    if (fclose(f) && !status) status = IO;
    if (status) { free(rows); return status; }

    NStack stack = {rows, n, 1, LIMIT};
    Array_0_Item a = {{&stack, 0, 1}, n, rows};
    uint64_t start = stamp();
    size_t count = filter(&a);
    uint64_t ns = stamp() - start;
    if (count > n || count != a.len || count != stack.top || a.data != rows ||
        a.frame.stack != &stack || a.frame.mark || a.frame.level != 1 ||
        stack.data != rows || stack.capacity != LIMIT || stack.depth != 1) abort();
    int64_t times = 0, values = 0;
    for (size_t i = 0; i < count; ++i) {
        times += rows[i].TIME_FIELD;
        values += rows[i].VALUE_FIELD;
    }
    printf("%zu %" PRId64 " %" PRId64 " %" PRIu64 "\n", count, times, values, ns);
    if (argc == 4 && fwrite(rows, sizeof(*rows), n, stdout) != n) abort();
    free(rows);
    return fflush(stdout) ? IO : 0;
}
