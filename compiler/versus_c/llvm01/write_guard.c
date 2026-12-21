/* The child owns the complete data page only for one call at a time.
   Its parent can inspect the most recent page even after SIGABRT. */
#define _DEFAULT_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include "array_abi.h"

typedef Array_0_usize A;
extern size_t fn_bump(A *), fn_store(A *,size_t,size_t), fn_reindex(A *,size_t);
extern size_t fn_repeat(A *,size_t), fn_chain(A *,size_t,size_t);
extern size_t fn_optional(A *,size_t,size_t), fn_revise(A *), fn_dest(A *,size_t,size_t);

static size_t invoke(size_t op, A *a, size_t i, size_t j) {
    switch (op) {
    case 0: return fn_bump(a);
    case 1: return fn_store(a,i,j);
    case 2: return fn_reindex(a,i);
    case 3: return fn_repeat(a,i);
    case 4: return fn_chain(a,i,j);
    case 5: return fn_optional(a,i,j);
    case 6: return fn_revise(a);
    case 7: return fn_dest(a,i,j);
    default: exit(9);
    }
}

int main(int argc, char **argv) {
    size_t page = (size_t)sysconf(_SC_PAGESIZE);
    if (argc != 2 || page < 4096) return 2;
    unsigned char *p = mmap(NULL, 4*page, PROT_NONE, MAP_SHARED, atoi(argv[1]), 0);
    if (p == MAP_FAILED || mprotect(p+2*page,page,PROT_READ|PROT_WRITE)) return 3;
    NStack *stack = (NStack *)p;
    A *a = (A *)(p+page-sizeof(A));
    size_t op, i, j, side, n;
    while (scanf("%zu%zu%zu%zu%zu",&op,&i,&j,&side,&n)==5) {
        if (n>page/sizeof(size_t) || side>2 || (side==2 && n)) return 4;
        if (mprotect(p,page,PROT_READ|PROT_WRITE)) return 5;
        memset(p+2*page,0xa5,page);
        size_t *data = side==2 ? NULL : (size_t *)(p+2*page);
        if (side==1) data += page/sizeof(size_t)-n;
        for (size_t k=0;k<n;++k) if (scanf("%zu",data+k)!=1) return 6;
        *stack=(NStack){data,n,2,n};
        *a=(A){{stack,0,2},n,data};
        if (mprotect(p,page,PROT_READ)) return 7;
        size_t result=invoke(op,a,i,j);
        if (fwrite(&result,sizeof result,1,stdout)!=1 ||
            fwrite(p+2*page,page,1,stdout)!=1) return 8;
    }
    return !feof(stdin) || munmap(p,page*4) ? 10 : 0;
}
