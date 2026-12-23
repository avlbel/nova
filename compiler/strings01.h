/* UTF-8 is validated at literal construction or guaranteed by the caller.
   A view never owns bytes. Array<String> owns both LIFO frames together. */
typedef struct {
    const uint8_t *data;
    size_t len;
} NString;

static inline bool text_equal(NString a, NString b) {
    return a.len == b.len && (!a.len || !memcmp(a.data, b.data, a.len));
}

static inline bool text_boundary(NString s, size_t i) {
    return i == s.len || (s.data[i] & 0xc0) != 0x80;
}

/* Valid UTF-8 has exactly one non-continuation byte per scalar value. */
static inline size_t text_len(NString s) {
    size_t count = 0;
    for (size_t i = 0; i < s.len; ++i)
        count += text_boundary(s, i);
    return count;
}

static inline NString text_slice_bytes(NString s, size_t lo, size_t hi, const char *site) {
    check(lo <= hi && hi <= s.len, "string slice bounds", site);
    check(text_boundary(s, lo) && text_boundary(s, hi), "UTF-8 boundary", site);
    /* An empty external view can have a null base. Even +0 requires an array. */
    return (NString){lo ? s.data + lo : s.data, hi - lo};
}

/* Walk the prefix only once, remembering the start of the selected range. */
static inline NString text_slice(NString s, size_t lo, size_t hi, const char *site) {
    check(lo <= hi && hi <= s.len, "string slice bounds", site);
    size_t start = 0, pos = 0;
    for (size_t n = 0; n < hi; ++n) {
        check(pos < s.len, "string slice bounds", site);
        do { ++pos; } while (!text_boundary(s, pos));
        if (n + 1 == lo) start = pos;
    }
    return (NString){start ? s.data + start : s.data, pos - start};
}

typedef struct {
    NFrame frame, bytes;
    size_t len;
    uint32_t *cuts;
    uint8_t *data;
} Array_0_String;

#if NOVA_TEXT_LANES
_Static_assert(NOVA_LIMIT(uint8_t) > 0 && NOVA_LIMIT(uint8_t) <= UINT32_MAX &&
               NOVA_LIMIT(uint32_t) > 0 && NOVA_LIMIT(uint32_t) < SIZE_MAX / 4,
               "invalid string stack capacity");
static NStack text_cuts[NOVA_TEXT_LANES], text_bytes[NOVA_TEXT_LANES];

static inline Array_0_String open_Array_0_String(Array_0_String *parent, const char *site) {
    NStack *cuts, *bytes;
    if (parent) {
        cuts = parent->frame.stack;
        bytes = parent->bytes.stack;
    } else {
        size_t i = 0;
        while (i < NOVA_TEXT_LANES && text_cuts[i].depth) ++i;
        check(i < NOVA_TEXT_LANES, "no free string stack", site);
        cuts = &text_cuts[i];
        bytes = &text_bytes[i];
        {
            NOVA_STORAGE(uint32_t, NOVA_TEXT_LANES, NOVA_LIMIT(uint32_t) + 1)
            reserve_stack(cuts, NOVA_BASE(i), NOVA_LIMIT(uint32_t) + 1, sizeof(uint32_t), site);
        }
        {
            NOVA_STORAGE(uint8_t, NOVA_TEXT_LANES, NOVA_LIMIT(uint8_t))
            reserve_stack(bytes, NOVA_BASE(i), NOVA_LIMIT(uint8_t), 1, site);
        }
    }
    Array_0_String a = {0};
    a.frame = enter_frame(cuts);
    a.bytes = enter_frame(bytes);
    resize_frame(a.frame, 1, site);
    a.cuts = (uint32_t *)cuts->data + a.frame.mark;
    a.data = (uint8_t *)bytes->data + a.bytes.mark;
    a.cuts[0] = 0;
    return a;
}
#endif

static inline void text_close(Array_0_String *a) {
    if (!a->frame.stack) return; /* moved */
    leave_frame(&a->bytes);
    leave_frame(&a->frame);
}

/* Index already checked by the expression lowering. */
static inline NString text_at(const Array_0_String *a, size_t i) {
    return (NString){a->data + a->cuts[i], a->cuts[i+1] - a->cuts[i]};
}

static inline uint32_t text_append_bytes(Array_0_String *a, NString s, const char *site) {
    size_t start = a->cuts[a->len];
    check(s.len <= UINT32_MAX - start, "string offset overflow", site);
    size_t end = start + s.len;
    resize_frame(a->bytes, end, site);
    /* Even self-append only reads bytes before the current end. */
    if (s.len) memcpy(a->data + start, s.data, s.len);
    return (uint32_t)end;
}

static inline void text_push(Array_0_String *a, NString s, const char *site) {
    resize_frame(a->frame, a->len + 2, site);
    uint32_t end = text_append_bytes(a, s, site);
    a->cuts[++a->len] = end;
}

static inline void text_append_last(Array_0_String *a, NString s, const char *site) {
    check(a->len != 0, "append_last on empty array", site);
    a->cuts[a->len] = text_append_bytes(a, s, site);
}

static inline void text_truncate(Array_0_String *a, size_t n, const char *site) {
    check(n <= a->len, "truncate", site);
    resize_frame(a->bytes, a->cuts[n], site);
    resize_frame(a->frame, n + 1, site);
    a->len = n;
}

static inline void text_remove(Array_0_String *a, size_t i, const char *site) {
    check(i < a->len, "remove", site);
    uint32_t start = a->cuts[i], end = a->cuts[i+1];
    memmove(a->data + start, a->data + end, a->cuts[a->len] - end);
    for (size_t j = i + 1; j < a->len; ++j)
        a->cuts[j] = a->cuts[j+1] - (end - start);
    text_truncate(a, a->len - 1, site);
}

/* The checker keeps the source disjoint and alive through index evaluation. */
static inline void text_replace(Array_0_String *a, size_t i, NString s, const char *site) {
    check(i < a->len, "index out of range", site);
    uint32_t start = a->cuts[i], end = a->cuts[i+1];
    size_t tail = a->cuts[a->len] - end;
    check(s.len <= UINT32_MAX - start - tail, "string offset overflow", site);
    size_t next = start + s.len;
    if (next != end) {
        if (next > end) resize_frame(a->bytes, next + tail, site);
        memmove(a->data + next, a->data + end, tail);
        for (size_t j = i + 1; j <= a->len; ++j)
            a->cuts[j] = (uint32_t)(next + (a->cuts[j] - end));
        if (next < end) resize_frame(a->bytes, next + tail, site);
    }
    if (s.len) memcpy(a->data + start, s.data, s.len);
}
