#include "common.h"
typedef struct {
    HEADER;
#ifdef MATCHED
    size_t x, energy;
#else
    uint16_t x, energy;
#endif
    Ticket leader;
} Row;
#include "links.h"

size_t fn_run(size_t n, size_t r, size_t w) {
    bounds(n, r, w);
    Row *p = reset(&rows, w, sizeof(Row));
    size_t hash = 0;
    for (size_t i = 0; i < n; ++i) {
        r = advance(r);
        uint32_t a = r % w, b = (r >> 15) % w;
        Row *actor = p + a;
        size_t score = 0;
        if (actor->id) {
            unsigned step = 1;
            if (valid(p, w, actor->leader))
                step = p[actor->leader.key].energy % 5 + 2;
            else
                actor->leader = ticket(p, b);
            actor->x = (actor->x + step) % 4096;
            score = (size_t)actor->id + actor->x + actor->energy * 4096;
            if (--actor->energy == 0) actor->id = 0;
        } else {
            actor->leader = ticket(p, b);
            actor->x = b % 4096;
            actor->energy = 7;
            BIRTH(*actor, i + 1);
        }
        hash = mix(hash, score);
    }
    return hash;
}
