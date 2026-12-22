/* Research ABI only. Source bytes are valid UTF-8. Include the C11 generated
   from lexer.nova so a mismatch of the Nova signature fails at build time. */
#include <stddef.h>
#include "lexer.c"

_Static_assert(sizeof(size_t) == 8 && sizeof(S_Token) == 5 * sizeof(size_t), "LP64");
_Static_assert(offsetof(S_Token, f_start) == 0 &&
               offsetof(S_Token, f_end) == 8 &&
               offsetof(S_Token, f_line) == 16 &&
               offsetof(S_Token, f_column) == 24 &&
               offsetof(S_Token, f_kind) == 32, "Token layout");

size_t scan(const uint8_t *src, size_t n, S_Token *out, size_t capacity) {
    if ((!src && n) || (!out && capacity) || n > SIZE_MAX - 2 ||
        capacity > SIZE_MAX / sizeof(S_Token)) return SIZE_MAX;
    NStack stack = {out, 0, 0, capacity};
    Array_0_Token tokens = {enter_frame(&stack), 0, out};
    bool ok = fn_scan((NString){src, n}, &tokens, capacity);
    if (tokens.data != out || tokens.frame.stack != &stack ||
        tokens.frame.mark || tokens.frame.level != 1 || stack.depth != 1 ||
        stack.data != out || stack.capacity != capacity || tokens.len != stack.top ||
        tokens.len > capacity || (!ok && tokens.len != capacity)) abort();
    size_t written = tokens.len;
    leave_frame(&tokens.frame);
    if (stack.top || stack.depth) abort();
    return ok ? written : SIZE_MAX;
}
