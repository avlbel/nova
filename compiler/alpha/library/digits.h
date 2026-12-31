/* Boundary tests against the generated function, in the same translation unit. */
#undef main
int main(int argc, char **argv) {
    size_t n, limit;
    if (argc != 3 || sscanf(argv[1], "%zu", &n) != 1 ||
        sscanf(argv[2], "%zu", &limit) != 1 || limit > 41 || !limit) return 7;
    size_t words[41] = {42};
    NStack dst = {.data = words, .capacity = limit};
    Array_0_usize out = {enter_frame(&dst), 1, words};
    resize_frame(out.frame, 1, "prefix");
    fn_decimal(n, &out);
    fn_decimal(n, &out);
    if (out.len != dst.top || out.len > limit || words[0] != 42) return 8;
    for (size_t i = 0; i < out.len; ++i) {
        if (words[i] > 255 || putchar((unsigned char)words[i]) == EOF) return 9;
    }
    leave_frame(&out.frame);
    return dst.top != 0;
}
