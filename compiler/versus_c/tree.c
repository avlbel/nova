#include "common.h"
typedef struct {
#ifdef MATCHED
    HEADER;
#endif
    Link parent;
} Row;
#ifdef MATCHED
#include "links.h"
#endif

size_t fn_run(size_t n, size_t r, size_t w) {
    bounds(n, r, w);
    Row *p = reset(&rows, w, sizeof(Row));
    for (uint32_t k = 0; k < w; ++k) {
#ifdef MATCHED
        BIRTH(p[k], k + 1);
        p[k].parent = k ? link_to(p, (k - 1) / 2) : NIL;
#else
        p[k].parent = k ? (k - 1) / 2 : NIL;
#endif
    }
    size_t hash = 0;
    for (size_t i = 0; i < n; ++i) {
        r = advance(r);
        uint32_t a = r % w;
#ifdef MATCHED
        if (a && (r >> 16) % 4 == 0) p[a].parent = link_to(p, r / w % a);
        for (Link h = link_to(p, a); present(p, w, h); h = p[h.key].parent)
            hash = mix(hash, p[h.key].id);
#else
        if (a && (r >> 16) % 4 == 0) p[a].parent = r / w % a;
        for (uint32_t k = a; k != NIL; k = p[k].parent)
            hash = mix(hash, k + 1);
#endif
    }
    return hash;
}
