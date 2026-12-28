"""Fresh Linux process per call. Inspect successful path, not just its static guard."""
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

from paired import CCS, FLAGS, MODES, kernel, program, expected

HOST = r"""
#include <unistd.h>
#include <stdio.h>
static size_t touched(NStack *s, size_t width) {
    long page = sysconf(_SC_PAGESIZE);
    size_t bytes = s->capacity*width;
    if (page!=4096 || !s->data || s->depth || s->top) abort();
    size_t pages = (bytes+page-1)/page;
    unsigned char *seen = calloc(pages,1);
    if (!seen || mincore(s->data,bytes,seen)) abort();
    size_t used=0;
    for (size_t i=0; i<pages; ++i) used+=seen[i]&1;
    free(seen);
    return used*4;
}

static void dump(NStack *a, NStack *b, size_t cell, size_t mark) {
    if (!a->data && !b->data) return;
    if (a->capacity!=NOVA_LIMIT(Slot_Store_0_Job) || b->capacity!=NOVA_LIMIT(NLink))
        abort();
    printf(" %zu %zu %zu %zu",cell,mark,touched(a,cell),touched(b,mark));
}

int main(int argc, char **argv) {
    if (argc!=3) return 2;
    size_t n=strtoull(argv[1],0,10),w=strtoull(argv[2],0,10);
    printf("%zu",fn_run(n,42,w));
    dump(lanes_Store_0_Job, lanes_Array_ref_0_Job, sizeof(Slot_Store_0_Job), sizeof(NLink));
    // compact
    puts("");
}
"""


def main():
    for cc in CCS:
        for mode in MODES:
            text,layout = kernel(mode,program(mode))
            driver = HOST
            if layout:
                driver = driver.replace("// compact",
                    f"dump(lanes_{layout}_Store_0_Job, lanes_{layout}_Array_ref_0_Job,"
                    f" sizeof(Slot_{layout}_Store_0_Job), sizeof(NLocalLink));")
            with TemporaryDirectory() as work:
                app = Path(work)/"probe"
                sp.run([cc,"-std=c11",*FLAGS,"-D_DEFAULT_SOURCE","-x","c","-","-o",app],
                       input=text+driver,check=True,text=True)
                for w in (32,4096,16384,65536,65537):
                    active = mode if mode!="packed" or w<=65536 else "regular"
                    out = sp.check_output([app,"4096",str(w)],text=True)
                    word,cell,mark,rows,bookmarks = map(int,out.split())
                    assert word==expected("queue",4096,42,w)
                    assert (cell,mark)=={"regular":(64,12),"local":(32,8),
                                         "birth":(28,8),"packed":(24,8)}[active]
                    print(cc,mode,w,active,cell,mark,rows,bookmarks,rows+bookmarks)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("keep assertions")
    main()
