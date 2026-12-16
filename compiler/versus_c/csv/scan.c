/* Compile as C with input-sized buffers, or C++ with std::vector. */
#include "api.h"
#ifdef __cplusplus
#include <vector>
struct Output {
    std::vector<uint8_t> data;
    std::vector<uint32_t> cuts{0};
    std::vector<uint64_t> rows;
};
static void append(Output *o, uint8_t *p, size_t n) {
    o->data.insert(o->data.end(), p, p+n);
}
static void field(Output *o) { o->cuts.push_back(o->data.size()); }
static void row(Output *o) { o->rows.push_back(o->cuts.size()-1); }
#else
typedef struct { sl_u8 data; sl_u32 cuts; sl_u64 rows; } Output;
static void append(Output *o, uint8_t *p, size_t n) {
    memcpy(o->data.data + o->data.len, p, n);
    o->data.len += n;
}
static void field(Output *o) { o->cuts.data[o->cuts.len++] = o->data.len; }
static void row(Output *o) { o->rows.data[o->rows.len++] = o->cuts.len-1; }
#endif

static int decode(uint8_t *s, size_t n, Output *out) {
    size_t i = 0;
    while (i < n) {
        if (s[i] != '\n' && s[i] != '\r') {
            for (;;) {
                if (i < n && s[i] == '"') {
                    ++i;
                    for (;;) {
                        size_t start = i;
                        while (i < n && s[i] != '"') ++i;
                        if (i == n) return 0;
                        append(out, s+start, i-start);
                        ++i;
                        if (i == n || s[i] != '"') break;
                        append(out, s+i, 1);
                        ++i;
                    }
                } else {
                    size_t start = i;
                    while (i < n && s[i] != ',' && s[i] != '\n' && s[i] != '\r') {
                        if (s[i] == '"') return 0;
                        ++i;
                    }
                    append(out, s+start, i-start);
                }
                field(out);
                if (i == n || s[i] != ',') break;
                ++i;
            }
        }
        row(out);
        if (i < n) {
            uint8_t b = s[i++];
            if (b != '\r' && b != '\n') return 0;
            if (b == '\r' && i < n && s[i] == '\n') ++i;
        }
    }
    return 1;
}

uint64_t parse(sl_u8 input) {
#ifdef __cplusplus
    Output o;
    if (!decode(input.data, input.len, &o)) return 0;
    publish({o.data.data(), (int64_t)o.data.size()},
            {o.cuts.data(), (int64_t)o.cuts.size()},
            {o.rows.data(), (int64_t)o.rows.size()});
    return 1;
#else
    /* At most n bytes, n+1 fields (all commas), n records. */
    size_t n = input.len;
    Output o = {{malloc(n+1), 0}, {malloc((n+2)*4), 1}, {malloc((n+1)*8), 0}};
    if (!o.data.data || !o.cuts.data || !o.rows.data) abort();
    o.cuts.data[0] = 0;
    int ok = decode(input.data, n, &o);
    if (ok) publish(o.data, o.cuts, o.rows);
    free(o.data.data);
    free(o.cuts.data);
    free(o.rows.data);
    return ok;
#endif
}
