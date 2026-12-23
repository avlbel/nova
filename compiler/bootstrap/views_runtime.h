/* Append after arithmetic_runtime.h. The caller retains the live UTF-8 bytes. */
static inline size_t nv_length(NString s) {
    size_t count = 0;
    for (size_t i = 0; i < s.len; i++)
        count += (s.data[i] & 0xc0) != 0x80;
    return count;
}

static inline size_t nv_byte(NString s, size_t i, const char *site) {
    if (i >= s.len) nv_stop(site, "index out of range");
    return s.data[i];
}

static inline NString nv_view(NString s, size_t lo, size_t hi, const char *site) {
    if (lo > hi || hi > s.len) nv_stop(site, "string slice bounds");
    if ((lo < s.len && (s.data[lo] & 0xc0) == 0x80) ||
        (hi < s.len && (s.data[hi] & 0xc0) == 0x80))
        nv_stop(site, "UTF-8 boundary");
    return (NString){lo ? s.data + lo : s.data, hi - lo};
}
