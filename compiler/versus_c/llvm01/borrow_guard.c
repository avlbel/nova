/* The descriptor, live stack record and elements are read-only during a call.
   There is no readable byte after the initialized prefix. */
#define _DEFAULT_SOURCE
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include "array_abi.h"

typedef Array_0_usize A;
#ifdef EXTRA_READS
#include "extra_reads.h"
#else
extern size_t fn_length(A *), fn_item(A *, size_t), fn_last(A *);
extern bool fn_right(size_t, A *), fn_left(A *, size_t);
extern size_t fn_twice(A *, size_t), fn_before(A *, size_t, size_t);
extern size_t fn_after(A *, size_t, size_t), fn_inside(A *, size_t, size_t);
extern size_t fn_first(A *, size_t, size_t), fn_through(A *, size_t);
extern size_t fn_scan(A *, size_t), fn_observe(A *);

static size_t read_one(size_t op, A *a, size_t i, size_t d) {
    switch (op) {
    case 0: return fn_length(a);
    case 1: return fn_item(a, i);
    case 2: return fn_last(a);
    case 3: return fn_right(i, a);
    case 4: return fn_left(a, i);
    case 5: return fn_twice(a, i);
    case 6: return fn_before(a, i, d);
    case 7: return fn_after(a, i, d);
    case 8: return fn_inside(a, i, d);
    case 9: return fn_first(a, i, d);
    case 10: return fn_through(a, i);
    case 11: return fn_scan(a, i);
    case 12: return fn_observe(a);
    default: exit(8);
    }
}

#endif

int main(void) {
    const size_t page = (size_t)sysconf(_SC_PAGESIZE);
    if (page < 4096) return 2;
    unsigned char *p = mmap(NULL, 4*page, PROT_NONE,
                            MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (p == MAP_FAILED) return 3;
    NStack *stack = (NStack *)p;
    A *a = (A *)(p + page - sizeof(A));
    size_t op, i, d, n, empty;
    while (scanf("%zu%zu%zu%zu%zu", &op, &i, &d, &empty, &n) == 5) {
        if (n > page/sizeof(size_t) ||
            mprotect(p, page, PROT_READ | PROT_WRITE) ||
            mprotect(p + 2*page, page, PROT_READ | PROT_WRITE)) return 4;
        size_t *data = !n && empty ? NULL : (size_t *)(p + 3*page - sizeof(size_t)*n);
        for (size_t j=0; j<n; j++) if (scanf("%zu", &data[j]) != 1) return 5;
        *stack = (NStack){data, n, 2, n};
        *a = (A){{stack, 0, 2}, n, data};
        if (mprotect(p, page, PROT_READ) || mprotect(p + 2*page, page, PROT_READ))
            return 6;
        printf("%zu\n", read_one(op, a, i, d));
    }
    return !feof(stdin) || munmap(p, 4*page) ? 7 : 0;
}
