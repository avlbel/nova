/* C control with the same reusable bump storage and u32 boundaries as Nova.
   This benchmark never holds two collections at once. */
#include "abi.h"
static uint8_t pool[8u * 1024u * 1024u];
static uint32_t cuts[200001];

uint64_t work(sl_u8 data, sl_u32 ends, sl_u32 queries, uint64_t scan) {
    size_t count = ends.len;
    if (count >= sizeof(cuts) / sizeof(*cuts) || (size_t)data.len > sizeof(pool))
        abort();
    uint32_t start = 0;
    for (size_t i = 0; i < count; i++) {
        uint32_t stop = ends.data[i];
        memcpy(pool + start, data.data + start, stop - start);
        cuts[i + 1] = stop;
        start = stop;
    }
    built(start + 4 * (count + 1));
    uint64_t hash = 0;
    if (scan)
        for (size_t i = 0; i < count; i++)
            hash = digest(pool + cuts[i], cuts[i + 1] - cuts[i], hash);
    for (int64_t j = 0; j < queries.len; j++) {
        uint32_t i = queries.data[j];
        if (i >= count) abort();
        hash = digest(pool + cuts[i], cuts[i + 1] - cuts[i], hash);
    }
    consumed();
    return hash;
}
