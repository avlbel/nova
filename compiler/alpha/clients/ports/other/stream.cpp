// C++20. A single statically selected task on the C driver's byte buffers.
#include <algorithm>
#include <charconv>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <span>

using std::size_t;
using std::uint8_t;
using std::uint64_t;
using State = std::span<uint64_t, 8>;
using Input = std::span<const uint8_t>;
using Output = std::span<uint8_t, 8192>;

static_assert(1 <= TASK && TASK <= 5);

static size_t decimal(uint64_t n, std::span<uint8_t> dst) {
    char digits[20];
    const auto [end, error] = std::to_chars(digits, digits + sizeof digits, n);
    if (error != std::errc{}) std::abort();
    std::copy(digits, end, dst.begin());
    return static_cast<size_t>(end - digits);
}

static size_t step(State state, Input src, Output dst) {
    size_t k = 0;
    if constexpr (TASK == 1) {
        bool space = state[0];
        for (auto c : src) {
            if (c == ' ' || c == '\t') {
                if (!space) dst[k++] = ' ';
                space = true;
            } else {
                dst[k++] = c;
                space = false;
            }
        }
        state[0] = space;
    } else if constexpr (TASK == 2) {
        bool escape = state[0];
        for (auto c : src) {
            if (escape) {
                switch (c) {
                    case 'n': dst[k++] = '\n'; break;
                    case 't': dst[k++] = '\t'; break;
                    case '\\': dst[k++] = '\\'; break;
                    default: dst[k++] = '\\'; dst[k++] = c;
                }
                escape = false;
            } else if (c == '\\') {
                escape = true;
            } else {
                dst[k++] = c;
            }
        }
        if (src.empty() && escape) dst[k++] = '\\';
        state[0] = escape;
    } else if constexpr (TASK == 3) {
        if (src.empty()) {
            k = decimal(state[0], dst);
            dst[k++] = '\n';
        } else {
            // Previous byte plus one, or zero at the beginning of the stream.
            size_t pairs = state[1] == uint64_t(src.front()) + 1;
            for (size_t i = 1; i < src.size(); ++i) pairs += src[i - 1] == src[i];
            state[0] += pairs;
            state[1] = uint64_t(src.back()) + 1;
        }
    } else if constexpr (TASK == 4) {
        if (src.empty()) {
            for (size_t i = 0; i < 3; ++i) {
                k += decimal(state[i], dst.subspan(k));
                dst[k++] = i == 2 ? '\n' : ' ';
            }
        } else {
            size_t lines = 0, words = 0;
            bool inside = state[3];
            for (auto c : src) {
                lines += c == '\n';
                const bool space = c == ' ' || (c >= 9 && c <= 13);
                words += !space && !inside;
                inside = !space;
            }
            state[0] += lines;
            state[1] += words;
            state[2] += src.size();
            state[3] = inside;
        }
    } else {
        bool pending = state[0];
        for (auto c : src) {
            if (pending && c != '\n') dst[k++] = '\r';
            pending = c == '\r';
            if (!pending) dst[k++] = c;
        }
        if (src.empty() && pending) dst[k++] = '\r';
        state[0] = pending;
    }
    return k;
}

// Exactly 8 state words and 8192 output slots. Up to 4096 input bytes.
// Only EOF has zero length. No two buffers overlap.
extern "C" size_t process(uint64_t *state, const uint8_t *input, size_t n, uint8_t *output) {
    return step(State(state, 8), Input(input, n), Output(output, 8192));
}
