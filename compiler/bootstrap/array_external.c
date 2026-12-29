/* Two disjoint caller-owned stacks. Keep both descriptors and their data on abort. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include "types.h"

typedef struct {
    NStack stack;
    A a;
} Descriptor;

typedef struct {
    Descriptor live, before;
    size_t data[6];
} Slot;

_Static_assert(sizeof(size_t) == 8 && sizeof(Descriptor) == 72 &&
               sizeof(Slot) == 192, "Linux LP64");

extern size_t fn_probe(A *, A *, size_t, size_t);

static void init(Slot *s, size_t length, size_t first, size_t mode) {
    size_t data[] = {81, 82, first, 9, 11, 83};
    memcpy(s->data, data, sizeof data);
    s->live.stack = (NStack){s->data, 2 + length, mode == 1 ? 3 : 2, 6};
    s->live.a = (A){{mode == 2 ? NULL : &s->live.stack, 2, 2}, length, s->data + 2};
    s->before = s->live;
}

int main(int argc, char **argv) {
    size_t args[5];
    if (argc != 2 || fread(args, sizeof args, 1, stdin) != 1) return 2;
    size_t op = args[0], mode = args[1], ny = args[2], y = args[3], d = args[4];
    if (op > 1 || mode > 2 || ny > 1) return 3;
    Slot *s = mmap(NULL, 2 * sizeof(Slot), PROT_READ | PROT_WRITE,
                   MAP_SHARED, atoi(argv[1]), 0);
    if (s == MAP_FAILED) return 4;
    init(&s[0], 3, 7, mode);
    init(&s[1], ny, y, 0);
    size_t result = fn_probe(&s[0].live.a, &s[1].live.a, op, d);
    printf("%zu\n", result);
    return munmap(s, 2 * sizeof(Slot)) ? 5 : 0;
}
