/* Each active page has two inaccessible neighbours. The caller retains
   a shared mapping of the output even after a trap in the child. */
#define _DEFAULT_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include "array_abi.h"

typedef Array_0_usize A;
extern size_t fn_work(A *, size_t, A *, size_t, size_t);

static A view(unsigned char *base, size_t page, size_t side, size_t n, NStack *stack) {
    if (side > 2 || n > page / sizeof(size_t) || (side == 2 && n)) exit(4);
    memset(base, 0xa5, page);
    size_t *data = side == 2 ? NULL : (size_t *)base;
    if (side == 1) data += page / sizeof(size_t) - n;
    if (n && fread(data, sizeof(size_t), n, stdin) != n) exit(5);
    *stack = (NStack){data, n, 1, n};
    return (A){{stack, 0, 1}, n, data};
}

int main(int argc, char **argv) {
    size_t page = (size_t)sysconf(_SC_PAGESIZE);
    if (argc != 2 || page < 4096) return 2;
    unsigned char *p = mmap(NULL, 7*page, PROT_NONE, MAP_SHARED, atoi(argv[1]), 0);
    if (p == MAP_FAILED || mprotect(p+5*page, page, PROT_READ|PROT_WRITE)) return 3;
    NStack *stacks = (NStack *)(p+page);
    A *a = (A *)(p+2*page-2*sizeof(A));
    size_t arg[7];
    while (fread(arg, 1, sizeof arg, stdin) == sizeof arg) {
        if (mprotect(p+page, page, PROT_READ|PROT_WRITE) ||
            mprotect(p+3*page, page, PROT_READ|PROT_WRITE)) return 6;
        a[0] = view(p+3*page, page, arg[3], arg[5], stacks);
        a[1] = view(p+5*page, page, arg[4], arg[6], stacks+1);
        if (mprotect(p+page, page, PROT_READ) ||
            mprotect(p+3*page, page, PROT_READ)) return 7;
        size_t result = fn_work(a, arg[0], a+1, arg[1], arg[2]);
        if (fwrite(&result, sizeof result, 1, stdout) != 1 ||
            fwrite(p+5*page, page, 1, stdout) != 1) return 8;
    }
    return !feof(stdin) || munmap(p, 7*page) ? 9 : 0;
}
