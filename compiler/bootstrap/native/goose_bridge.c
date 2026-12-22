#include <stddef.h>
#include "gs.h"

_Static_assert(sizeof(Token_g) == 5 * sizeof(size_t), "token layout");

__attribute__((constructor))
static void start(void) {
    static char name[] = "tokens";
    static char *args[] = {name, NULL};
    goose_init(1, args);
}

__attribute__((destructor))
static void finish(void) { goose_exit(); }

size_t scan(const uint8_t *p, size_t n, Token_g *tokens, size_t cap) {
    return (size_t)lex((sl_u8){(uint8_t *)p, n}, (sl_Token_g){tokens, cap});
}
