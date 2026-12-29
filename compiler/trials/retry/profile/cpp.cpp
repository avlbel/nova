#include <algorithm>
#include <array>
#include <cstddef>
#include <span>

namespace {
using std::size_t;

enum Kind : unsigned char {
    other, newline, blank, high, digit, upper, lower, underscore, kind_count
};

struct Category {
    Kind kind;
    unsigned char word;
};

constexpr auto categories = [] {
    std::array<Kind, 256> kinds{};
    kinds['\n'] = newline;
    kinds[' '] = kinds['\t'] = blank;
    kinds['_'] = underscore;
    for (size_t i = '0'; i <= '9'; ++i) kinds[i] = digit;
    for (size_t i = 'A'; i <= 'Z'; ++i) kinds[i] = upper;
    for (size_t i = 'a'; i <= 'z'; ++i) kinds[i] = lower;
    for (size_t i = 128; i < kinds.size(); ++i) kinds[i] = high;
    std::array<Category, 256> table{};
    for (size_t i = 0; i < table.size(); ++i) {
        const auto kind = kinds[i];
        table[i] = {kind, kind >= digit};
    }
    return table;
}();

struct Stats {
    size_t width{}, max_width{}, last_width{}, empty_lines{};
    size_t words{}, length{}, max_length{}, last_length{};
    size_t in_word{};

    void step(Category category) {
        if (category.kind == newline) {
            empty_lines += width == 0;
            last_width = width;
            max_width = std::max(max_width, width);
            width = 0;
        } else {
            ++width;
        }

        const size_t next = category.word;
        words += in_word < next;
        if (in_word > next) last_length = length;
        length = (length + 1) & -next;
        max_length = std::max(max_length, length);
        in_word = next;
    }
};
}

extern "C" void profile(const std::size_t *data, std::size_t n, std::size_t *out) {
    Stats s{};
    std::array<std::size_t, kind_count> counts{};
    for (const auto byte : std::span{data, n}) {
        const auto category = categories[byte];
        ++counts[category.kind];
        s.step(category);
    }
    const std::array result{
        n, counts[newline], s.width, std::max(s.width, s.max_width),
        s.last_width, s.empty_lines, s.words, s.length, s.max_length,
        s.last_length, counts[digit], counts[upper], counts[lower],
        counts[underscore], counts[blank], counts[high]
    };
    std::ranges::copy(result, out);
}
