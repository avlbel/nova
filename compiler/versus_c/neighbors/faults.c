/* Appended to a single Nova library. MAP_SHARED keeps writes visible on abort. */
#include <sys/mman.h>
#include <unistd.h>

_Static_assert(sizeof(size_t) == 8, "64-bit words required");

int main(int argc, char **argv) {
    size_t head[3];
    long bytes = sysconf(_SC_PAGESIZE);
    if (argc != 2 || bytes < 4096 || fread(head, sizeof head, 1, stdin) != 1) return 2;
    size_t page = (size_t)bytes;
    unsigned char *p = mmap(NULL, 7*page, PROT_NONE, MAP_SHARED, atoi(argv[1]), 0);
    if (p == MAP_FAILED) return 3;
    /* Guard, descriptors, guard, source, guard, destination, guard. */
    if (mprotect(p+page, page, PROT_READ|PROT_WRITE) ||
        mprotect(p+3*page, page, PROT_READ) ||
        mprotect(p+5*page, page, PROT_READ|PROT_WRITE)) return 4;
    NStack *stack = (NStack *)(p+page);
    Array_0_usize *a = (Array_0_usize *)(p+2*page-2*sizeof *a);
    for (size_t i = 0; i < 2; ++i) {
        size_t n = head[i];
        if (n > page / sizeof(size_t)) return 5;
        size_t *data = n ? (size_t *)(p+(4+2*i)*page-n*sizeof(size_t)) : NULL;
        stack[i] = (NStack){data, n, 1, n};
        a[i] = (Array_0_usize){{stack+i, 0, 1}, n, data};
    }
    if (mprotect(p+page, page, PROT_READ)) return 6;
    size_t result = fn_CALL(a, a+1, head[2]);
    return fwrite(&result, sizeof result, 1, stdout) != 1 || munmap(p, 7*page);
}
