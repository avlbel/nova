/* Direct handwritten C, shared source for byte and word controls. */
#if TASK == 3 || TASK == 4
static size_t decimal(item *p, uint64_t x) {
    item tmp[20];
    size_t k = 0;
    do {
        tmp[k++] = (item)('0' + x % 10);
        x /= 10;
    } while (x);
    for (size_t i = 0; i < k; ++i) p[i] = tmp[k - 1 - i];
    return k;
}
#endif

static size_t process(uint64_t *s, const item *src, size_t n, item *dst) {
    size_t k = 0;
#if TASK == 1
    int space = s[0] != 0;
    for (size_t i = 0; i < n; ++i) {
        const item c = src[i];
        int h = c == 9 || c == 32;
        if (!h || !space) dst[k++] = h ? 32 : c;
        space = h;
    }
    s[0] = space;
#elif TASK == 2
    int slash = s[0] != 0;
    for (size_t i = 0; i < n; ++i) {
        item c = src[i];
        if (slash) {
            if (c == 110) c = 10;
            else if (c == 116) c = 9;
            else if (c != 92) dst[k++] = 92;
            slash = 0;
        } else if (c == 92) {
            slash = 1;
            continue;
        }
        dst[k++] = c;
    }
    if (!n && slash) dst[k++] = 92;
    s[0] = slash;
#elif TASK == 3
    if (!n) {
        k = decimal(dst, s[0]);
        dst[k++] = 10;
    } else {
        uint64_t total = s[0] + (s[1] && s[2] == src[0]);
        for (size_t i = 1; i < n; ++i) total += src[i - 1] == src[i];
        s[0] = total;
        s[1] = 1;
        s[2] = src[n-1];
    }
#elif TASK == 4
    if (!n) {
        for (size_t i = 0; i < 3; ++i) {
            k += decimal(dst + k, s[i]);
            dst[k++] = i == 2 ? 10 : 32;
        }
    } else {
        uint64_t lf = 0, words = 0, inside = s[3];
        for (size_t i = 0; i < n; ++i) {
            const item c = src[i];
            lf += c == 10;
            const int next = c != 32 && (c < 9 || c > 13);
            words += next && !inside;
            inside = next;
        }
        s[0] += lf;
        s[1] += words;
        s[2] += n;
        s[3] = inside;
    }
#elif TASK == 5
    int pending = s[0] != 0;
    for (size_t i = 0; i < n; ++i) {
        const item c = src[i];
        if (pending && c != 10) dst[k++] = 13;
        pending = c == 13;
        if (!pending) dst[k++] = c;
    }
    if (!n && pending) dst[k++] = 13;
    s[0] = pending;
#else
#error Unknown task
#endif
    return k;
}
