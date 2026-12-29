#ifndef FLIGHT_H
#define FLIGHT_H
#include <stddef.h>

#ifdef NOVA_FLIGHT
typedef S_Flight Flight;
#else
typedef struct { size_t hour, miles; } Flight;
#endif

#ifdef __cplusplus
extern "C"
#endif
void aggregate(const Flight *rows, size_t n, size_t *totals);
#endif
