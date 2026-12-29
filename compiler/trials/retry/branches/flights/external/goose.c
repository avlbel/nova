#include "../flight.h"
#include "go.c"

_Static_assert(sizeof(Flight_g) == sizeof(Flight) &&
               offsetof(Flight_g, hour_g) == offsetof(Flight, hour) &&
               offsetof(Flight_g, miles_g) == offsetof(Flight, miles), "bad layout");

void aggregate(const Flight *rows, size_t n, size_t *totals) {
    // Goose exports a mutable-looking slice descriptor even for const data.
    report((sl_Flight_g){(Flight_g *)rows, (int64_t)n}, (sl_u64){totals, 96});
}
