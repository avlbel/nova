/* Compile with -DQUEUE for queue and -DBLOOD for Blood.
   The Blood host registers its thread once, outside the timed section. */
#include "../common.h"
#ifdef BLOOD
#include "out.h"
#else
typedef struct { uint32_t key, version; } rows_Ticket;
#ifdef QUEUE
typedef struct { uint32_t id; rows_Ticket dep; uint32_t prev, next; } rows_Row;
extern size_t fn_width(size_t, size_t, rows_Row *, size_t, rows_Ticket *, size_t);
#else
typedef struct { uint32_t id; uint16_t x, energy; rows_Ticket leader; } rows_Row;
extern size_t fn_width(size_t, size_t, rows_Row *, size_t);
#endif
#endif

_Static_assert(sizeof(size_t) == 8 && sizeof(rows_Ticket) == 8, "LP64 tickets");
#ifdef QUEUE
_Static_assert(sizeof(rows_Row) == 20, "queue row");
#else
_Static_assert(sizeof(rows_Row) == 16, "world row");
#endif

size_t fn_run(size_t n, size_t seed, size_t w) {
    bounds(n, seed, w);
    rows_Row *p = reset(&rows, w, sizeof(rows_Row));
#ifdef QUEUE
    rows_Ticket *saved = reset(&marks, w, sizeof(rows_Ticket));
    size_t result = fn_width(n, seed, p, w, saved, w);
#else
    size_t result = fn_width(n, seed, p, w);
#endif
#ifdef BLOOD
    if (blood_last_trap_code()) abort();
#endif
    return result;
}
