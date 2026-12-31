/* Compile with generated C, as in Wallet. C supplies three slices, no byte copy. */
#include "go.c"
#include <stddef.h>

size_t process(uint64_t *state, const uint8_t *input, size_t n, uint8_t *output) {
    /* The generated sl_u8 type drops const. Goose receives const u8[:]. */
    return (size_t)process_bytes((sl_u64){state, 8}, (sl_u8){(uint8_t *)input, (int64_t)n},
                                 (sl_u8){output, 8192});
}
