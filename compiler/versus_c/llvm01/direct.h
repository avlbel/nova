#ifndef DIRECT_H
#define DIRECT_H
#include "compact_abi.h"

typedef struct { size_t count; int64_t times, values; } Totals;
typedef struct {
    size_t f_count;
    int32_t f_time_high, f_time_low, f_value_high, f_value_low;
} S_Stats;
#define RADIX 1048576
#endif
