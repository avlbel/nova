// Appended to the generated module. For LLVM use its LP64 descriptor layout.
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>

#ifdef OBJECT
typedef struct { size_t f_id, f_leader; } S_Row;
typedef struct { void *stack; size_t mark, level; } Frame;
typedef struct { Frame frame; size_t len; S_Row *data; } Array_0_Row;
#define DECLARE(name) extern size_t fn_##name(Array_0_Row *, size_t, size_t)
DECLARE(alias);
DECLARE(change);
DECLARE(other);
DECLARE(two);
DECLARE(swap);
extern size_t fn_probe(void);
#endif

_Static_assert(sizeof(S_Row) == 16 && offsetof(S_Row, f_id) == 0 &&
               offsetof(S_Row, f_leader) == 8, "record");
_Static_assert(offsetof(Array_0_Row, len) == 24 &&
               offsetof(Array_0_Row, data) == 32, "descriptor");

int main(int argc, char **argv) {
    typedef size_t (*Action)(Array_0_Row *, size_t, size_t);
    static Action const run[] = {fn_alias, fn_change, fn_other, fn_two, fn_swap};
    if (argc != 5 || fn_probe() != 1) return 5;
    unsigned op = atoi(argv[1]);
    if (op >= sizeof(run) / sizeof(*run)) return 6;
    S_Row *data = mmap(NULL, 2 * sizeof(*data), PROT_READ | PROT_WRITE,
                       MAP_SHARED, atoi(argv[4]), 0);
    if (data == MAP_FAILED) return 7;
    Array_0_Row arr = {.len = 2, .data = data};
    size_t v = run[op](&arr, atoi(argv[2]), atoi(argv[3]));
    printf("%zu\n", v);
    return 0;
}
