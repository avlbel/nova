#include "../csv/scan.c"

typedef struct { size_t f_hour, f_miles; } Flight;
#ifdef __cplusplus
extern "C"
#endif
void aggregate(Flight *rows, size_t n, size_t *totals) {
    for (size_t i = 0; i < n; ++i) {
        if (rows[i].f_miles >= 1000)
            totals[rows[i].f_hour] += rows[i].f_miles;
    }
}
