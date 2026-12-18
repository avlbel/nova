#define _POSIX_C_SOURCE 200809L
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#ifdef GOOSE
#include "go.h"
#endif

size_t run(size_t n, void *data);

static uint64_t now(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return t.tv_sec * UINT64_C(1000000000) + t.tv_nsec;
}

int main(int argc, char **argv) {
    if (argc != 6 || sizeof(size_t) != 8) return 1;
    size_t n = strtoull(argv[2], NULL, 10);
    size_t expected = strtoull(argv[3], NULL, 10);
    size_t reps = strtoull(argv[4], NULL, 10);
    size_t bytes = strtoull(argv[5], NULL, 10);
    if (bytes > 16000000 || n > 1000000 || !reps) abort();
    unsigned char *data = malloc(bytes+8);
    FILE *f = fopen(argv[1], "rb");
    if (!data || !f || fread(data, 1, bytes, f) != bytes || fgetc(f) != EOF) abort();
    fclose(f);
#ifdef GOOSE
    goose_init(argc, argv);
#endif
    if (run(n, data) != expected) abort();
    uint64_t start = now();
    for (size_t i=0; i<reps; i++) if (run(n, data) != expected) abort();
    uint64_t elapsed = now() - start;
    f = fopen("/proc/self/status", "r");
    if (!f) abort();
    size_t peak = 0;
    char line[256];
    while (fgets(line, sizeof line, f)) if (sscanf(line, "VmHWM: %zu", &peak)==1) break;
    fclose(f);
    if (!peak) abort();
    printf("%" PRIu64 " %zu\n", elapsed, peak);
#ifdef GOOSE
    goose_exit();
#endif
    /* Verify the borrowed input outside both the timer and the peak sample. */
    f = fopen(argv[1], "rb");
    if (!f) abort();
    unsigned char block[1024];
    for (size_t i=0; i<bytes; ) {
        size_t len = bytes-i < 1024 ? bytes-i : 1024;
        if (fread(block, sizeof(*block), len, f) != len) abort();
        for (size_t j=0; j<len; ++j) if (block[j] != data[i+j]) abort();
        i += len;
    }
    fclose(f);
    free(data);
}
