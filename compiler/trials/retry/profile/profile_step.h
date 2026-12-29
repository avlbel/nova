#include <stddef.h>

typedef struct {
    unsigned char digit, upper, lower, underscore, blank, in_word;
} ByteInfo;

#define DIGIT {.digit = 1, .in_word = 1}
#define UPPER {.upper = 1, .in_word = 1}
#define LOWER {.lower = 1, .in_word = 1}
#define UNDERSCORE {.underscore = 1, .in_word = 1}
#define BLANK {.blank = 1}

/* Входные слова лежат в 0…255. Для прочих байтов все поля таблицы нулевые. */
static const ByteInfo category[256] = {
    [' '] = BLANK, ['\t'] = BLANK, ['_'] = UNDERSCORE,
    ['0'] = DIGIT, ['1'] = DIGIT, ['2'] = DIGIT, ['3'] = DIGIT, ['4'] = DIGIT,
    ['5'] = DIGIT, ['6'] = DIGIT, ['7'] = DIGIT, ['8'] = DIGIT, ['9'] = DIGIT,
    ['A'] = UPPER, ['B'] = UPPER, ['C'] = UPPER, ['D'] = UPPER, ['E'] = UPPER,
    ['F'] = UPPER, ['G'] = UPPER, ['H'] = UPPER, ['I'] = UPPER, ['J'] = UPPER,
    ['K'] = UPPER, ['L'] = UPPER, ['M'] = UPPER, ['N'] = UPPER, ['O'] = UPPER,
    ['P'] = UPPER, ['Q'] = UPPER, ['R'] = UPPER, ['S'] = UPPER, ['T'] = UPPER,
    ['U'] = UPPER, ['V'] = UPPER, ['W'] = UPPER, ['X'] = UPPER, ['Y'] = UPPER,
    ['Z'] = UPPER,
    ['a'] = LOWER, ['b'] = LOWER, ['c'] = LOWER, ['d'] = LOWER, ['e'] = LOWER,
    ['f'] = LOWER, ['g'] = LOWER, ['h'] = LOWER, ['i'] = LOWER, ['j'] = LOWER,
    ['k'] = LOWER, ['l'] = LOWER, ['m'] = LOWER, ['n'] = LOWER, ['o'] = LOWER,
    ['p'] = LOWER, ['q'] = LOWER, ['r'] = LOWER, ['s'] = LOWER, ['t'] = LOWER,
    ['u'] = LOWER, ['v'] = LOWER, ['w'] = LOWER, ['x'] = LOWER, ['y'] = LOWER,
    ['z'] = LOWER,
};
#undef DIGIT
#undef UPPER
#undef LOWER
#undef UNDERSCORE
#undef BLANK

typedef struct {
    size_t lines, width, max_width, last_width, empty_lines;
    size_t words, length, max_length, last_length;
    size_t in_word, digits, upper, lower, underscores, blanks, high;
} Stats;

#if STEP_BY_VALUE
static inline Stats step(Stats state, size_t byte) {
    Stats *s = &state;
#else
static inline void step(Stats *s, size_t byte) {
#endif
    const ByteInfo kind = category[byte];
    s->digits += kind.digit;
    s->upper += kind.upper;
    s->lower += kind.lower;
    s->underscores += kind.underscore;
    s->blanks += kind.blank;
    s->high += byte >> 7;

    if (byte == '\n') {
        ++s->lines;
        s->empty_lines += s->width == 0;
        if (s->width > s->max_width) s->max_width = s->width;
        s->last_width = s->width;
        s->width = 0;
    } else {
        ++s->width;
    }

    /* Переход 0→1 открывает слово, 1→0 закрывает его. Для size_t
       маска -in_word оставляет длину на символе слова и обнуляет на прочих. */
    const size_t in_word = kind.in_word;
    s->words += in_word > s->in_word;
    if (in_word < s->in_word) s->last_length = s->length;
    s->length = (s->length + 1) & -in_word;
    s->in_word = in_word;
    if (s->length > s->max_length) s->max_length = s->length;
#if STEP_BY_VALUE
    return state;
#endif
}

void profile(const size_t *data, size_t n, size_t *out) {
    Stats s = {0};
    for (size_t i = 0; i < n; ++i) {
#if STEP_BY_VALUE
        s = step(s, data[i]);
#else
        step(&s, data[i]);
#endif
    }
    out[0] = n;
    out[1] = s.lines;
    out[2] = s.width;
    out[3] = s.max_width > s.width ? s.max_width : s.width;
    out[4] = s.last_width;
    out[5] = s.empty_lines;
    out[6] = s.words;
    out[7] = s.length;
    out[8] = s.max_length;
    out[9] = s.last_length;
    out[10] = s.digits;
    out[11] = s.upper;
    out[12] = s.lower;
    out[13] = s.underscores;
    out[14] = s.blanks;
    out[15] = s.high;
}
