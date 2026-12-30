/* Same decisions and update order as profile.nova on the byte domain. */
#include <stddef.h>

struct stats {
    size_t bytes, lines, line_len, max_line, last_line, empty_lines;
    size_t words, word_len, max_word, last_word;
    size_t digits, upper, lower, underscores, blanks, high;
};

static inline void extend_word(struct stats *s) {
    if (!s->word_len) ++s->words;
    ++s->word_len;
    if (s->word_len > s->max_word) s->max_word = s->word_len;
}

static inline void finish_word(struct stats *s) {
    size_t length = s->word_len;
    s->word_len = 0;
    if (length) s->last_word = length;
}

static inline void step(struct stats *s, size_t x) {
    ++s->bytes;
    if (x == 10) {
        size_t width = s->line_len;
        s->line_len = 0;
        ++s->lines;
        s->last_line = width;
        if (!width) ++s->empty_lines;
        finish_word(s);
        return;
    }
    ++s->line_len;
    if (s->line_len > s->max_line) s->max_line = s->line_len;
    if (x >= 97 && x <= 122) { ++s->lower; extend_word(s); return; }
    if (x >= 65 && x <= 90)  { ++s->upper; extend_word(s); return; }
    if (x >= 48 && x <= 57)  { ++s->digits; extend_word(s); return; }
    if (x == 95) { ++s->underscores; extend_word(s); return; }
    if (x == 32 || x == 9) ++s->blanks;
    if (x >= 128) ++s->high;
    finish_word(s);
}

void profile(const size_t *data, size_t n, size_t *out) {
    struct stats s = {0};
    for (size_t i = 0; i < n; ++i) step(&s, data[i]);
    out[0] = s.bytes;
    out[1] = s.lines;
    out[2] = s.line_len;
    out[3] = s.max_line;
    out[4] = s.last_line;
    out[5] = s.empty_lines;
    out[6] = s.words;
    out[7] = s.word_len;
    out[8] = s.max_word;
    out[9] = s.last_word;
    out[10] = s.digits;
    out[11] = s.upper;
    out[12] = s.lower;
    out[13] = s.underscores;
    out[14] = s.blanks;
    out[15] = s.high;
}
