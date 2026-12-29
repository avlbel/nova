/* Give the two fields their ABI names in this translation unit.
   Keep the generated S_Flight type for the array and for the C interface. */
#define f_hour hour
#define f_miles miles
#include "solution.h"
#undef f_miles
#undef f_hour
#define NOVA_FLIGHT
#include "flight.h"
_Static_assert(sizeof(Flight) == 16 && offsetof(Flight, hour) == 0 &&
               offsetof(Flight, miles) == 8, "Unexpected flight layout");
_Static_assert(_Generic(((Flight){0}).hour, size_t: 1, default: 0) &&
               _Generic(((Flight){0}).miles, size_t: 1, default: 0), "Unexpected field types");

void aggregate(const Flight *rows, size_t n, size_t *totals) {
    Array_0_Flight input = {.len=n, .data=(Flight *)rows};
    Array_0_usize output = {.len=96, .data=totals};
    fn_report(&input, &output);
}
