#include "common.h"
typedef struct {
    HEADER;
#ifdef MATCHED
    size_t value;
#else
    uint32_t value;
#endif
    Link prev, next;
} Row;
#include "links.h"

size_t fn_run(size_t n, size_t r, size_t w) {
    bounds(n, r, w);
    size_t count = 2 * w, used = 0, hash = 0;
    Row *p = reset(&rows, count, sizeof(Row));
    Link head = NIL, tail = NIL;
    for (size_t i = 0; i < n; ++i) {
        r = advance(r);
        uint32_t k = r % count;
        Row *e = p + k;
        size_t score = 0;
        if (e->id) {
            score = (size_t)e->value + e->id;
            if (present(p, count, e->prev)) p[SUB(e->prev)].next = e->next;
            else head = e->next;
            if (present(p, count, e->next)) p[SUB(e->next)].prev = e->prev;
            else tail = e->prev;
        } else {
            if (used == w) {
                if (!present(p, count, tail)) abort();
                score = SUB(tail);
                p[score].id = 0;
                tail = p[score].prev;
                if (present(p, count, tail)) p[SUB(tail)].next = NIL;
                else head = NIL;
            } else ++used;
            BIRTH(*e, i + 1);
            e->value = ((size_t)k * 97 + 11) % 65521;
        }
        e->prev = NIL;
        e->next = head;
        Link h = link_to(p, k);
        if (present(p, count, head)) p[SUB(head)].prev = h;
        else tail = h;
        head = h;
        hash = mix(hash, score);
    }
    return hash;
}
