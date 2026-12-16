#include <stddef.h>
#include <stdint.h>
#include <string.h>
#ifdef __cplusplus
#include <algorithm>
#include <string_view>
#endif
#ifdef VECTOR
typedef struct {
    const uint8_t *data;
    size_t len;
} NString;
#include "scan01.h"
#endif
static int space(unsigned x) { return x == 32 || x == 9 || x == 10 || x == 13; }
static size_t strings(const uint8_t *s, size_t n) {
    size_t i = 0, result = 1;
    while (i < n && space(s[i]))
        ++i;
    if (i == n || s[i++] != '[')
        return 0;
    for (;;) {
        while (i < n && space(s[i]))
            ++i;
        if (i == n)
            return 0;
        if (result == 1 && s[i] == ']')
            break;
        if (s[i++] != '"')
            return 0;
        for (;;) {
#ifdef VECTOR
            i = scan_pair_below((NString){s, n}, i, 34, 92, 32);
#else
            while (i < n && s[i] != 34 && s[i] != 92 && s[i] >= 32)
                ++i;
#endif
            if (i == n || s[i] < 32)
                return 0;
            if (s[i++] == 34)
                break;
            if (i == n)
                return 0;
            unsigned e = s[i++];
            if (e == 117) {
                for (int j = 0; j < 4; ++j) {
                    if (i == n)
                        return 0;
                    unsigned h = s[i++];
                    if (!(h - 48 < 10 || h - 65 < 6 || h - 97 < 6))
                        return 0;
                }
            } else if (e != 34 && e != 92 && e != 47 && e != 98 && e != 102 && e != 110 &&
                       e != 114 && e != 116)
                return 0;
        }
        ++result;
        while (i < n && space(s[i]))
            ++i;
        if (i == n)
            return 0;
        if (s[i] == ']')
            break;
        if (s[i++] != ',')
            return 0;
    }
    ++i;
    while (i < n && space(s[i]))
        ++i;
    return i == n ? result : 0;
}

#ifdef __cplusplus
extern "C"
#endif
    size_t run(int op, void *input, size_t n, int32_t *dst) {
    const uint8_t *s = (const uint8_t *)input;
    size_t count = 0;
    if (op == 0)
        return strings(s, n);
    if (op == 4) {
        const int32_t *x = (const int32_t *)input;
#ifdef __cplusplus
        return std::copy_if(x, x + n, dst, [](int32_t v) { return v >= 0; }) - dst;
#else
        for (size_t j = 0; j < n; j++)
            if (x[j] >= 0)
                dst[count++] = x[j];
        return count;
#endif
    }
    if (op == 3) {
#ifdef VECTOR
        return scan_text_len((NString){s, n});
#else
        for (size_t j = 0; j < n; j++)
            count += (s[j] & 192) != 128;
#endif
        return count;
    }
    for (size_t i = 0; i < n;) {
        if (op == 1)
            count += n - i >= 4 && !memcmp(s + i, "ERR ", 4);
        int target = op == 1 ? 10 : 69;
#ifdef VECTOR
        i = scan_one((NString){s, n}, i, target);
        if (i == n)
            break;
#elif defined(__cplusplus)
        i = std::string_view((const char *)s, n).find((char)target, i);
        if (i == std::string_view::npos)
            break;
#else
        const uint8_t *p = (const uint8_t *)memchr(s + i, target, n - i);
        if (!p)
            break;
        i = p - s;
#endif
        if (op == 2)
            count += n - i >= 4 && !memcmp(s + i, "ERR ", 4);
        ++i;
    }
    return count;
}
