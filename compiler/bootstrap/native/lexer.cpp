// Manual C++20. Keep a view of one physical line and consume prefixes.
#include <cstdint>
#include <span>
#include <string_view>

using std::size_t;
using Text = std::string_view;
struct Token { size_t start, end, line, column, kind; };

static bool initial(unsigned char c) {
    return c == '_' || ('a' <= c && c <= 'z') || ('A' <= c && c <= 'Z');
}

static bool digit(unsigned char c) { return c >= '0' && c <= '9'; }
static bool tail(unsigned char c) { return (c & 0xc0) == 0x80; }
static size_t width(Text t) {
    size_t n = 0;
    for (unsigned char c : t) n += !tail(c);
    return n;
}

static size_t token(Text t, bool &quoted, std::ptrdiff_t &level) {
    unsigned char c = t.front();
    size_t k = 1;
    if (initial(c)) {
        while (k < t.size() && (initial(t[k]) || digit(t[k]))) ++k;
    } else if (digit(c)) {
        while (k < t.size() && digit(t[k])) ++k;
    } else if (c == '"' && quoted) {
        while (k < t.size()) {
            if (t[k] == '"') return k + 1;
            k += t[k] == '\\' ? 2 : 1;
        }
        quoted = false;
        return 1;
    } else if (c >= 128) {
        while (k < t.size() && tail(t[k])) ++k;
    } else if (c == '(' || c == '[') {
        ++level;
    } else if (c == ')' || c == ']') {
        --level;
    } else if (t.size() >= 2 && ((t[1] == '=' && Text("!=<>").find(c) != Text::npos) ||
               t.starts_with("->") || t.starts_with("||") || t.starts_with("&&"))) {
        return 2;
    }
    return k;
}

extern "C" size_t scan(const uint8_t *bytes, size_t n, Token *dst, size_t cap) {
    Text input(reinterpret_cast<const char *>(bytes), n);
    std::span<Token> out(dst, cap);
    size_t row = 1, used = 0;
    std::ptrdiff_t level = 0;
    for (;;) {
        Text rest = input.substr(0, input.find_first_of("\r\n"));
        size_t pos = n - input.size(), col = 1;
        input.remove_prefix(rest.size());
        bool quoted = true;
        while (!rest.empty()) {
            if (rest.starts_with("//")) {
                col += width(rest);
                pos += rest.size();
                break;
            }
            size_t len = 1, count = 1;
            char c = rest.front();
            if (c != ' ' && c != '\t') {
                len = token(rest, quoted, level);
                if (used == out.size()) return SIZE_MAX;
                out[used++] = {pos, pos + len, row, col, 0};
                count = c == '"' ? width(rest.substr(0, len)) : static_cast<unsigned char>(c) >= 128 ? 1 : len;
            }
            pos += len;
            col += count;
            rest.remove_prefix(len);
        }
        size_t sep = input.empty() ? 0 : input.starts_with("\r\n") ? 2 : 1;
        if (!level) {
            if (used == out.size()) return SIZE_MAX;
            out[used++] = {pos, pos + sep, row, col, 1};
        }
        if (!sep) break;
        input.remove_prefix(sep);
        ++row;
    }
    if (used == out.size()) return SIZE_MAX;
    out[used++] = {n, n, 0, 0, 2};
    return used;
}
