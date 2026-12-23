/* C11 preamble for isolated definitions on the same ABI as the Python backend. */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

_Static_assert(sizeof(size_t) == 8, "LP64");
typedef struct {
    const uint8_t *data;
    size_t len;
} NString;

static inline bool text_equal(NString a, NString b) {
    return a.len == b.len && (!a.len || !memcmp(a.data, b.data, a.len));
}
