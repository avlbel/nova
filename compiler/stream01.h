/* C11 host for checked Nova stream libraries. Append in the same translation
   unit. The caller must validate the Nova signature, including mutability. */
#include <limits.h>
_Static_assert(CHAR_BIT == 8, "Nova streams require octets");
#ifndef NOVA_STREAM_BLOCK
#define NOVA_STREAM_BLOCK 4096
#endif
#ifndef NOVA_STREAM_OUT
#define NOVA_STREAM_OUT 65536
#endif
_Static_assert(NOVA_STREAM_BLOCK >= 1 && NOVA_STREAM_BLOCK <= 4096, "stream input size");
_Static_assert(NOVA_STREAM_OUT >= 1 && NOVA_STREAM_OUT <= 65536, "stream output size");

/* Prototypes also guard against drift in the internal C representation. */
S_State fn_start(void);
S_State fn_feed(S_State, Array_0_usize *, Array_0_usize *);
size_t fn_finish(S_State, Array_0_usize *);

static int stream_error(const char *message) {
    fprintf(stderr, "Nova stream: %s\n", message);
    return 1;
}

static int stream_write(const Array_0_usize *out) {
    static unsigned char bytes[NOVA_STREAM_OUT];
    if (out->len != out->frame.stack->top || out->len > sizeof bytes)
        return stream_error("invalid output length");
    for (size_t i = 0; i < out->len; ++i) {
        if (out->data[i] > 255) return stream_error("expected byte in 0..255");
        bytes[i] = (unsigned char)out->data[i];
    }
    if (out->len && (fwrite(bytes, 1, out->len, stdout) != out->len ||
                     fflush(stdout) != 0 || ferror(stdout)))
        return stream_error("write failed");
    return 0;
}

int main(void) {
    static unsigned char bytes[NOVA_STREAM_BLOCK];
    static size_t input[NOVA_STREAM_BLOCK], output[NOVA_STREAM_OUT];
    const size_t limit = NOVA_LIMIT(size_t);
    if (!limit) return stream_error("empty stack");
    NStack src = {.data = input, .capacity = limit < NOVA_STREAM_BLOCK ? limit : NOVA_STREAM_BLOCK};
    NStack dst = {.data = output, .capacity = limit < NOVA_STREAM_OUT ? limit : NOVA_STREAM_OUT};
    S_State state = fn_start();
    for (;;) {
        const size_t n = fread(bytes, 1, src.capacity, stdin);
        if (ferror(stdin) || (n == 0 && !feof(stdin)))
            return stream_error("read failed");
        if (n == 0) break;
        Array_0_usize in = {enter_frame(&src), n, input};
        resize_frame(in.frame, n, "stream input");
        for (size_t i = 0; i < n; ++i) input[i] = bytes[i];
        Array_0_usize out = {enter_frame(&dst), 0, output};
        state = fn_feed(state, &in, &out);
        leave_frame(&in.frame);
        int failed = stream_write(&out);
        leave_frame(&out.frame);
        if (failed) return failed;
    }
    Array_0_usize out = {enter_frame(&dst), 0, output};
    size_t status = fn_finish(state, &out);
    int result = status > 125 ? stream_error("expected status in 0..125")
               : status ? (int)status : stream_write(&out);
    leave_frame(&out.frame);
    return result;
}
