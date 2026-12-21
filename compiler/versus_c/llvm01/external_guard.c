/* Run the library on a live descriptor. Preserve both pages on abort. */
#define _DEFAULT_SOURCE
#include <sys/mman.h>
#include <unistd.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "types.h"

typedef struct {
    NStack stack;
    A a;
} State;
_Static_assert(sizeof(Cell) == 8 && sizeof(State)==72 &&
    sizeof(NFrame)==24 && offsetof(NFrame, stack)==0 &&
    offsetof(NFrame, mark)==8 && offsetof(NFrame, level)==16 &&
    offsetof(NStack, data)==0 && offsetof(NStack, top)==8 &&
    offsetof(NStack, depth)==16 && offsetof(NStack, capacity)==24 &&
    offsetof(State, a)==32 && offsetof(A, frame)==0 &&
    offsetof(A, len)==24 && offsetof(A, data)==32, "descriptor layout");

extern size_t fn_work(A *a, size_t op, size_t i, size_t j);

int main(int argc, char **argv) {
    size_t page = (size_t)sysconf(_SC_PAGESIZE);
    if (argc != 2 || page < 4096) return 2;
    unsigned char *p = mmap(NULL, 4*page, PROT_NONE, MAP_SHARED, atoi(argv[1]), 0);
    if (p == MAP_FAILED || mprotect(p,page,PROT_READ|PROT_WRITE) ||
        mprotect(p+2*page,page,PROT_READ|PROT_WRITE)) return 3;
    State *s = (State *)p;
    size_t arg[8];
    while (fread(arg,1,sizeof arg,stdin)==sizeof arg) {
        size_t op=arg[0], i=arg[1], j=arg[2], side=arg[3];
        size_t n=arg[4], mark=arg[5], capacity=arg[6], mode=arg[7];
        if (capacity>page/sizeof(Cell) || mark>capacity || n>capacity-mark ||
            mode>2 || side>1) return 4;
        memset(p,0x5a,page);
        memset(p+2*page,0xa5,page);
        Cell *base=(Cell *)(p+2*page);
        if (side) base += page/sizeof(Cell)-capacity;
#ifdef SHIFT4
        _Static_assert(_Alignof(Cell)==4, "test the natural alignment");
        if (capacity>=page/sizeof(Cell)) return 11;
        base=(Cell *)((unsigned char *)base+(side ? -4 : 4));
#endif
        if (fread(base+mark,sizeof(Cell),n,stdin)!=n) return 5;
        s->stack=(NStack){base,mark+n,mode==1 ? 3 : 2,capacity};
        s->a=(A){{mode==2 ? NULL : &s->stack,mark,2},n,base+mark};
        memcpy(p+sizeof(State),p,sizeof(State));
        size_t result=fn_work(&s->a,op,i,j);
        if (fwrite(&result,sizeof result,1,stdout)!=1 ||
            fwrite(p,2*sizeof(State),1,stdout)!=1 ||
            fwrite(p+2*page,page,1,stdout)!=1) return 6;
    }
    return !feof(stdin) || munmap(p,page*4) ? 7 : 0;
}
