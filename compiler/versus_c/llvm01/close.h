#ifndef CLOSE_H
#define CLOSE_H
#include "compact_abi.h"

typedef struct { size_t count; int64_t total; } Closed;
typedef struct { size_t f_count; int32_t f_time_high, f_time_low; } S_Stats;
_Static_assert(sizeof(Closed)==16 && sizeof(S_Stats)==16, "LP64");
#endif
