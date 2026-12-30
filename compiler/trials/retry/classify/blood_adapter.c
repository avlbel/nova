#include "out.h"
#include <stdlib.h>

void profile_enter(void) {
    if (blood_thread_enter() != 0) abort();
}

void profile_leave(void) {
    blood_thread_leave();
}

void profile(const size_t *data, size_t n, size_t *out) {
    blood_profile(data, n, out, 16);
    if (blood_last_trap_code() != 0) abort();
}
