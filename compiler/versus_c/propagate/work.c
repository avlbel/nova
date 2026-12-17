#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#ifdef __cplusplus
#include <vector>
#endif

#ifndef CELL
#define CELL uint64_t
#endif

static uint64_t channel(uint64_t code) { return code % CHANNELS; }
static uint64_t slot(uint64_t x) { return x * 3; }
static uint64_t encode(uint64_t code) { return slot(channel(code)) + 1; }

#ifdef __cplusplus
extern "C"
#endif
uint64_t run(uint64_t *events, size_t n, uint64_t *weights, size_t m) {
    if (m < 3*CHANNELS-1) return 0;
#ifdef DIRECT
    uint64_t result=0;
    for (size_t i=0; i<n; ++i) result+=weights[encode(events[i])];
    return result;
#else
#ifdef __cplusplus
    std::vector<CELL> ids;
    ids.reserve(n);
    for (size_t i=0; i<n; ++i) ids.push_back((CELL)encode(events[i]));
#else
    CELL *ids = (CELL *)malloc(n * sizeof(CELL));
    if (n && !ids) abort();
    for (size_t i=0; i<n; ++i) ids[i]=(CELL)encode(events[i]);
#endif
    uint64_t sum=0;
    for (size_t i=0; i<n; ++i) sum+=weights[ids[i]];
#ifndef __cplusplus
    free(ids);
#endif
    return sum;
#endif
}
