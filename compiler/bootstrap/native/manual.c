/* Manual C11 on a validated UTF-8 byte stream. One pass over quoted text. */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef struct { size_t f_start, f_end, f_line, f_column, f_kind; } Token;

static inline bool alpha(unsigned c) {
    return (c | 32u) - 'a' < 26u || c == '_';
}

static inline bool digit(unsigned c) { return c - '0' < 10u; }
static inline bool nl(unsigned c) { return c == '\n' || c == '\r'; }
static inline bool lead(unsigned c) { return (c & 192u) != 128; }

static bool pair(unsigned c, unsigned d) {
    return (d == '=' && (c == '=' || c == '!' || c == '<' || c == '>')) ||
           (d == c && (c == '|' || c == '&')) || (c == '-' && d == '>');
}

size_t scan(const uint8_t *s, size_t n, Token *out, size_t cap) {
    size_t i = 0, used = 0, row = 1, col = 1;
    ptrdiff_t depth = 0;
    bool unmatched = false;
    for (;;) {
        size_t start = i;
        if (i == n || nl(s[i])) {
            if (i != n && s[i++] == '\r' && i < n && s[i] == '\n') ++i;
            if (!depth) {
                if (used == cap) return SIZE_MAX;
                out[used++] = (Token){start, i, row, col, 1};
            }
            if (start == n) break;
            ++row;
            col = 1;
            unmatched = false;
            continue;
        }
        unsigned c = s[i++];
        if (c == ' ' || c == '\t') {
            ++col;
            continue;
        }
        if (c == '/' && i < n && s[i] == '/') {
            ++col;
            while (i < n && !nl(s[i])) col += lead(s[i++]);
            continue;
        }
        size_t at = col++;
        if (alpha(c)) {
            while (i < n && (alpha(s[i]) || digit(s[i]))) ++i;
            col += i - start - 1;
        } else if (digit(c)) {
            while (i < n && digit(s[i])) ++i;
            col += i - start - 1;
        } else if (c == '"' && !unmatched) {
            size_t j = i, endcol = col;
            bool escaped = false;
            unmatched = true;
            while (j < n && !nl(s[j])) {
                unsigned k = s[j++];
                endcol += lead(k);
                if (k == '"' && !escaped) {
                    unmatched = false;
                    i = j;
                    col = endcol;
                    break;
                }
                escaped = !escaped && k == '\\';
            }
        } else if (c >= 128) {
            while (i < n && !lead(s[i])) ++i;
        } else if (i < n && pair(c, s[i])) {
            ++i;
            ++col;
        } else {
            if (c == '(' || c == '[') ++depth;
            else if (c == ')' || c == ']') --depth;
        }
        if (used == cap) return SIZE_MAX;
        out[used++] = (Token){start, i, row, at, 0};
    }
    if (used == cap) return SIZE_MAX;
    out[used++] = (Token){n, n, 0, 0, 2};
    return used;
}
