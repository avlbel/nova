/* C11 transport for this fixed, checked Nova module. No program under test
   is started. Three independent file streams may have different lengths. */
#include <limits.h>
_Static_assert(CHAR_BIT == 8, "eight-bit bytes required");
#ifndef EXAMPLE_BLOCK
#define EXAMPLE_BLOCK 4096
#endif
_Static_assert(EXAMPLE_BLOCK >= 1 && EXAMPLE_BLOCK <= 4096, "block size");
S_State fn_start(void);
S_State fn_compare(S_State, Array_0_usize *, Array_0_usize *, Array_0_usize *);
void fn_finish(S_State, Array_0_usize *);

static int example_error(const char *what) {
    fprintf(stderr, "example: %s\n", what);
    return 1;
}

static int fill_block(FILE *file, Array_0_usize *input, size_t count) {
    unsigned char bytes[EXAMPLE_BLOCK];
    size_t n = fread(bytes, 1, count, file);
    if (ferror(file) || (n < count && !feof(file))) return 1;
    resize_frame(input->frame, n, "example input");
    input->len = n;
    for (size_t i = 0; i < n; ++i) input->data[i] = bytes[i];
    return 0;
}

static int write_answer(S_State s) {
    size_t output[80];
    unsigned char bytes[80];
    size_t limit = NOVA_LIMIT(size_t);
    NStack dest = {.data = output, .capacity = limit < 80 ? limit : 80};
    Array_0_usize answer = {enter_frame(&dest), 0, output};
    fn_finish(s, &answer);
    if (answer.len > sizeof bytes || answer.len != dest.top)
        return example_error("output length");
    for (size_t i = 0; i < answer.len; ++i) {
        if (output[i] > 255) return example_error("output byte");
        bytes[i] = (unsigned char)output[i];
    }
    leave_frame(&answer.frame);
    if (fwrite(bytes, 1, answer.len, stdout) != answer.len ||
        fflush(stdout) != 0 || ferror(stdout)) return example_error("write");
    return 0;
}

int main(int argc, char **argv) {
    if (argc != 4) return example_error("expected three paths");
    const size_t limit = NOVA_LIMIT(size_t);
    if (!limit) return example_error("empty stack");
    const size_t count = limit < EXAMPLE_BLOCK ? limit : EXAMPLE_BLOCK;
    static size_t words[3][EXAMPLE_BLOCK];
    FILE *files[3];
    NStack stacks[3] = {0};
    for (size_t i = 0; i < 3; ++i) {
        files[i] = fopen(argv[i+1], "rb");
        if (!files[i]) {
            for (size_t j = 0; j < i; ++j) fclose(files[j]);
            return example_error("open");
        }
        stacks[i].data = words[i];
        stacks[i].capacity = count;
    }
    S_State state = fn_start();
    int failed = 0;
    for (;;) {
        Array_0_usize blocks[3];
        size_t used = 0;
        for (size_t i = 0; i < 3; ++i) {
            blocks[i] = (Array_0_usize){enter_frame(&stacks[i]), 0, words[i]};
            failed |= fill_block(files[i], &blocks[i], count);
            used += blocks[i].len;
        }
        if (!failed && used)
            state = fn_compare(state, &blocks[0], &blocks[1], &blocks[2]);
        for (size_t i = 0; i < 3; ++i) leave_frame(&blocks[i].frame);
        if (failed || !used) break;
    }
    for (size_t i = 0; i < 3; ++i) failed |= fclose(files[i]) != 0;
    if (failed) return example_error("read");
    return write_answer(state);
}
