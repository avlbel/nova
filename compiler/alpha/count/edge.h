/* Same module as the generated library. Exercise counts close to SIZE_MAX. */
#undef main
int main(int argc, char **argv) {
    if (argc != 5) return 7;
    size_t input[32] = {0}, output[32] = {0}, n = 0;
    int c;
    while ((c = getchar()) != EOF) {
        if (n == 32) return 8;
        input[n++] = (unsigned char)c;
    }
    S_State state = fn_start();
#ifdef LAST
    state.COUNT = SIZE_MAX - strtoul(argv[1], NULL, 10);
    state.LAST = strtoul(argv[2], NULL, 10);
#else
    state.f_lines = SIZE_MAX - strtoul(argv[1], NULL, 10);
    state.f_words = SIZE_MAX - strtoul(argv[2], NULL, 10);
    state.f_bytes = SIZE_MAX - strtoul(argv[3], NULL, 10);
    state.f_inside = strtoul(argv[4], NULL, 10) != 0;
#endif
    NStack src = {.data = input, .capacity = 32};
    NStack dst = {.data = output, .capacity = 32};
    Array_0_usize in = {enter_frame(&src), n, input};
    resize_frame(in.frame, n, "stream input");
    Array_0_usize out = {enter_frame(&dst), 0, output};
    state = fn_feed(state, &in, &out);
    leave_frame(&in.frame);
    leave_frame(&out.frame);
    if (out.len) return 9;
#ifdef LAST
    printf("%zu %zu\n", state.COUNT, state.LAST);
#else
    printf("%zu %zu %zu %d\n", state.f_lines, state.f_words, state.f_bytes, state.f_inside);
#endif
    return 0;
}
