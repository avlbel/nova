/* Negative tests only. Never linked into the timed executable. */
#include "../flight.h"
#include <assert.h>
#include <stdint.h>
#ifdef BLOOD
#include "out.h"
#endif

int main(void) {
    size_t totals[96] = {0};
#ifdef BLOOD
    assert(blood_thread_enter() == 0);
    uint64_t row[] = {18, 1000};  // hour 23, writes cell 95 before the sum
    report(row, 2, totals, 95);
    int32_t code = blood_last_trap_code();
    assert(code == 4);
    for (size_t i = 0; i < 96; ++i) assert(!totals[i]);
    report(row, 2, totals, 96);
    code = blood_last_trap_code();
    assert(code == 0 && totals[95] == 1 && totals[23] == 1000);
    blood_thread_leave();
#else
    /* Only Zig ReleaseSafe. Deliberately violate the initial-value limit. */
    const Flight row = {18, 1000};
    totals[95] = SIZE_MAX;
    aggregate(&row, 1, totals);
#endif
}
