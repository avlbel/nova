/* During an append-only exclusive borrow, cuts[0..len) holds field starts.
   The latest end lives in used until the next push or function exit. */
typedef struct {
    uint8_t *data;
    uint32_t *cuts;
    size_t len, used, capacity, slots;
} NTextWriter;

static inline bool text_writable(const Array_0_String *a) {
    NFrame b = a->bytes, c = a->frame;
    return b.stack && c.stack && b.level == b.stack->depth &&
           c.level == c.stack->depth && b.stack->capacity <= UINT32_MAX;
}

static inline NTextWriter text_begin(const Array_0_String *a) {
    return (NTextWriter){a->data, a->cuts, a->len, a->cuts[a->len],
        a->bytes.stack->capacity - a->bytes.mark,
        a->frame.stack->capacity - a->frame.mark - 1};
}

static inline void text_finish(Array_0_String *a, NTextWriter w) {
    a->len = w.len;
    a->cuts[w.len] = (uint32_t)w.used;
    a->frame.stack->top = a->frame.mark + w.len + 1;
    a->bytes.stack->top = a->bytes.mark + w.used;
}

/* Constant-width copies at both ends stay within the checked interval.
   The two stores may overlap each other. Input and output are disjoint. */
static inline void text_copy(uint8_t *d, const uint8_t *s, size_t n) {
    if (n < 4) {
        if (n) {
            d[0] = s[0];
            d[n / 2] = s[n / 2];
            d[n - 1] = s[n - 1];
        }
    } else if (n > 8) {
        memcpy(d, s, n);
    } else {
        memcpy(d, s, 4);
        memcpy(d + n - 4, s + n - 4, 4);
    }
}

static inline void write_bytes(NTextWriter *w, NString s, const char *site) {
    /* capacity fits u32, so the same check protects the offset addition. */
    check(s.len <= w->capacity - w->used, "stack capacity", site);
    text_copy(w->data + w->used, s.data, s.len);
    w->used += s.len;
}

static inline void write_push(NTextWriter *w, NString s, const char *site) {
    check(w->len < w->slots, "stack capacity", site);
    w->cuts[w->len++] = (uint32_t)w->used;
    write_bytes(w, s, site);
}

static inline void write_append_last(NTextWriter *w, NString s, const char *site) {
    check(w->len != 0, "append_last on empty array", site);
    write_bytes(w, s, site);
}
